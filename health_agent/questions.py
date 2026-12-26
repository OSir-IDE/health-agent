"""Domande libere su sonno, recupero, passi e corse: "come ho dormito a novembre?", poi "e a ottobre?".

Tre passi, e i fatti restano sempre al codice:
  1. interpret  l'LLM traduce la domanda in una richiesta strutturata (metriche e tipo di periodo, mai date o valori)
  2. facts      il codice risolve le date, calcola e scrive i numeri
  3. comment    l'LLM commenta in una o due frasi SENZA cifre; se il testo non passa i controlli si mandano solo i numeri

Ogni risposta dice quale periodo è stato usato: se il passo 1 ha capito male, si vede.

Il contesto non si riempie mai: ogni chiamata riparte da zero, con al massimo gli ultimi MAX_TURNS scambi
(entro MEMORY_MINUTES) accorciati. La memoria sta solo in RAM, non viene scritta da nessuna parte.
"""
import calendar
import json
import os
import re
import time
from collections import deque
from datetime import date, timedelta

import numpy as np
import pandas as pd
import requests

from . import llm, running
from .nodes.analysis import METRICS, MIN_VALID, SLEEP_FLOOR_DEFAULT
from .nodes.notifier import DEFAULT_FMT, FORMAT

MAX_TURNS = 3
MEMORY_MINUTES = 15
MAX_QUESTION = 500                 # caratteri: oltre, la domanda viene tagliata
MAX_METRICS = 4
RECENT_DAYS = 14                   # "ultimamente", "di recente"
MONTHS = ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre",
          "ottobre", "novembre", "dicembre"]
NAMES = {"sleep_hours": "Sonno", "sleep_score": "Punteggio sonno", "hrv_last_night": "HRV",
         "resting_hr": "FC a riposo", "body_battery_at_wake": "Body Battery al risveglio",
         "stress_avg": "Stress", "steps": "Passi"}
KINDS = ["nessuno", "oggi", "ieri", "ultimi_giorni", "questa_settimana", "settimana_scorsa", "questo_mese",
         "mese_scorso", "mese", "giorno", "intervallo"]
HELP = ("Posso rispondere su sonno, HRV, battito a riposo, Body Battery, stress, passi e corse. Per esempio:\n"
        "• come ho dormito a novembre?\n• e a ottobre?\n• quanto ho corso questo mese?\n• com'è l'HRV negli ultimi 14 giorni?")
NOT_UNDERSTOOD = "Non ho capito quale periodo intendi. Prova con «a novembre», «la settimana scorsa» o «negli ultimi 14 giorni»."

_PERIOD = {
    "type": "object",
    "properties": {"tipo": {"type": "string", "enum": KINDS},
                   **{k: {"type": "integer"} for k in ("giorni", "giorno", "mese", "anno", "giorno_fine", "mese_fine")}},
    "required": ["tipo"],
}
QUERY_SCHEMA = {
    "type": "object",
    "properties": {"argomento": {"type": "string", "enum": ["salute", "corsa", "altro"]},
                   "metriche": {"type": "array", "items": {"type": "string", "enum": list(METRICS)}, "maxItems": MAX_METRICS},
                   "periodo": _PERIOD, "confronto": _PERIOD},
    "required": ["argomento", "metriche", "periodo", "confronto"],
}
QUERY_PROMPT = """Traduci la domanda di un utente sui dati del suo orologio in una richiesta JSON. Non rispondere alla domanda.

argomento: "salute" (sonno, HRV, battito, stress, passi, recupero), "corsa" (corse, chilometri, passo di corsa), "altro" (tutto il resto,
compresi farmaci, malattie, notizie, meteo).
metriche (solo per "salute"): sleep_hours = quanto ha dormito; sleep_score = qualità del sonno; hrv_last_night = HRV o variabilità;
resting_hr = battito a riposo; body_battery_at_wake = energia al risveglio; stress_avg = stress; steps = passi, movimento.
"Come ho dormito" = sleep_hours e sleep_score. "Come sto", "recupero" = sleep_hours, hrv_last_night, resting_hr.
periodo.tipo: "oggi" (anche stanotte, ieri notte, stamattina), "ieri", "ultimi_giorni" (con giorni), "questa_settimana", "settimana_scorsa",
"questo_mese", "mese_scorso", "mese" (con mese 1-12, e anno solo se detto), "giorno" (con giorno e mese), "intervallo" (con giorno, mese,
giorno_fine, mese_fine), "nessuno" se non è indicato.
confronto: solo se la domanda nomina un secondo periodo con cui confrontare; altrimenti tipo "nessuno".
"Dormo più di ottobre?" = periodo "questo_mese", confronto "mese" 10. Un mese intero è sempre tipo "mese", mai "intervallo".
Se la domanda continua la precedente ("e a ottobre?", "e l'HRV?"), riprendi dalla richiesta precedente ciò che non è cambiato."""

TEXT_SCHEMA = {"type": "object", "properties": {"testo": {"type": "string"}}, "required": ["testo"]}
TEXT_PROMPT = """Commenti per un ragazzo italiano dati già calcolati, rispondendo alla sua domanda in una o due frasi brevi (al massimo 40 parole).

Regole:
- NON scrivere cifre né quantità a parole: i numeri compaiono già sotto il tuo testo.
- Usa solo i dati forniti e rispetta il giudizio scritto accanto a ogni confronto. Se dice "nella normale variabilità", di' che è in linea.
- Non inventare cause: se chiede perché, di' che i dati mostrano solo che cosa è cambiato.
- Niente consigli medici, diagnosi, malattie, farmaci o integratori.
- Italiano, seconda persona singolare, tono diretto e amichevole."""

COUNT_WORDS = re.compile(r"\b(?:due|tre|quattro|cinque|sei|sette|otto|nove|dieci|undici|dodici|quindici|venti\w*|trenta\w*|"
                         r"quaranta\w*|cinquanta\w*|cento|mille|mila|metà|doppio|triplo)\s+(?:e\s+mezz[ao]\s+)?"
                         r"(?:ore|notti|giorni|minuti|chilometri|km|passi|corse|uscite|volte|settimane|punti|battiti|per\s+cento)\b", re.I)
UP = re.compile(r"\b(?:aument\w*|salit\w*|cresciut\w*|più\s+alt\w+|di\s+più|in\s+(?:aumento|crescita|salita)|superior\w+)\b", re.I)
BETTER = re.compile(r"\b(?:meglio|miglior\w*)\b", re.I)
WORSE = re.compile(r"\b(?:peggio|peggior\w*)\b", re.I)
DOWN = re.compile(r"\b(?:diminu\w*|cal(?:o|at\w*)|sces\w+|più\s+bass\w+|di\s+meno|in\s+(?:calo|diminuzione|discesa)|inferior\w+|ridott\w+)\b", re.I)


class Unusable(ValueError):
    """Risposta dell'LLM troncata o non valida."""


# ---------------------------------------------------------------------------------- LLM
def _ask(system: str, user: str, schema: dict, temperature: float, max_tokens: int) -> dict:
    url = os.getenv("OLLAMA_URL", "http://localhost:11434").rstrip("/")
    r = requests.post(f"{url}/api/chat", timeout=int(os.getenv("OLLAMA_TIMEOUT", "180")), json={
        "model": llm.model(), "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "format": schema, "stream": False, "think": llm.THINK,
        "options": {"temperature": temperature, "num_ctx": llm.NUM_CTX, "num_predict": max_tokens}})
    r.raise_for_status()
    body = r.json()
    if body.get("done_reason") == "length":            # finito lo spazio: mai mandare una frase a metà
        raise Unusable("risposta troncata")
    try:
        out = json.loads(body["message"]["content"])
    except ValueError as e:
        raise Unusable("JSON non valido") from e
    if not isinstance(out, dict):
        raise Unusable("JSON non valido")
    return out


def interpret(question: str, turns: list[dict], today: date) -> dict:
    """Domanda -> richiesta strutturata. Gli scambi precedenti servono solo a capire i seguiti."""
    user = llm.dumps({"oggi": f"{running.WEEKDAYS[today.weekday()]} {_day(today)}",
                      "scambi_precedenti": [{"domanda": t["question"], "richiesta": t["query"]} for t in turns],
                      "domanda": question})
    return _ask(QUERY_PROMPT, user, QUERY_SCHEMA, 0.0, 300)


def check_comment(text: str, directions: set[str]) -> str:
    """Il commento passa solo se non contiene quantità, temi vietati o un verso contrario a tutti i dati."""
    text = " ".join(str(text).split())
    if not text or len(text) > 400:
        raise Unusable("lunghezza del commento")
    if re.search(r"\d", text) or COUNT_WORDS.search(text):
        raise Unusable("quantità nel commento")
    if llm.FORBIDDEN.search(text):
        raise Unusable("tema non ammesso")
    for pattern, way in ((UP, "su"), (DOWN, "giù"), (BETTER, "meglio"), (WORSE, "peggio")):
        if pattern.search(text) and way not in directions:
            raise Unusable("verso non confermato dai dati")
    return text


def comment(question: str, lines: list[str], directions: set[str]) -> str:
    out = _ask(TEXT_PROMPT, llm.dumps({"domanda": question, "dati": lines}), TEXT_SCHEMA, 0.3, 200)
    return check_comment(out.get("testo", ""), directions)


# ---------------------------------------------------------------------------------- periodi
def _day(d: date) -> str:
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}"


def _month(year: int, month: int) -> tuple[date, date]:
    return date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])


def _recent(day: int, month: int, today: date) -> date:
    """Il 15 dicembre più recente, mai nel futuro."""
    d = date(today.year, month, day)
    return d if d <= today else date(today.year - 1, month, day)


def resolve(p: dict, today: date, text: str = "") -> tuple[date, date] | None:
    """Periodo -> (inizio, fine) inclusi, o None se manca o non ha senso. L'anno vale solo se compare nel testo."""
    kind = p.get("tipo")
    monday = today - timedelta(days=today.weekday())
    try:
        if kind == "oggi":
            return today, today
        if kind == "ieri":
            return today - timedelta(days=1), today - timedelta(days=1)
        if kind == "ultimi_giorni" and 1 <= int(p.get("giorni") or RECENT_DAYS) <= 3650:
            return today - timedelta(days=int(p.get("giorni") or RECENT_DAYS) - 1), today
        if kind == "questa_settimana":
            return monday, today
        if kind == "settimana_scorsa":
            return monday - timedelta(days=7), monday - timedelta(days=1)
        if kind == "questo_mese":
            return today.replace(day=1), today
        if kind == "mese_scorso":
            last = today.replace(day=1) - timedelta(days=1)
            return last.replace(day=1), last
        if kind == "mese":
            month, year = int(p["mese"]), p.get("anno")
            if not (year and str(year) in text):
                year = today.year if month <= today.month else today.year - 1
            start, end = _month(int(year), month)
            return (start, min(end, today)) if start <= today else None
        if kind == "giorno":
            d = _recent(int(p["giorno"]), int(p["mese"]), today)
            return d, d
        if kind == "intervallo":
            start = _recent(int(p.get("giorno") or 1), int(p["mese"]), today)      # senza giorni: mesi interi
            last = int(p.get("mese_fine") or p["mese"])
            end = date(start.year, last, int(p.get("giorno_fine") or calendar.monthrange(start.year, last)[1]))
            if end < start:                                    # a cavallo dell'anno
                end = end.replace(year=end.year + 1)
            return start, min(end, today)
    except (KeyError, TypeError, ValueError):
        return None
    return None


def previous(start: date, end: date) -> tuple[date, date]:
    """Termine di paragone predefinito: il mese prima per un mese intero, i 7 giorni prima per un giorno solo,
    altrimenti lo stesso numero di giorni subito prima."""
    if (start, end) == _month(start.year, start.month):
        last = start - timedelta(days=1)
        return last.replace(day=1), last
    n = 7 if start == end else (end - start).days + 1
    return start - timedelta(days=n), start - timedelta(days=1)


def label(start: date, end: date) -> str:
    if start == end:
        return _day(start)
    if (start, end) == _month(start.year, start.month):
        return f"{MONTHS[start.month - 1]} {start.year}"
    if (start.year, start.month) == (end.year, end.month):
        return f"{start.day}–{_day(end)}"
    return f"{start.day} {MONTHS[start.month - 1]}{'' if start.year == end.year else f' {start.year}'} – {_day(end)}"


# ---------------------------------------------------------------------------------- calcoli
def _values(hist: pd.DataFrame, col: str, start: date, end: date) -> pd.Series:
    """Valori del periodo, con la data del giorno a cui si riferiscono.

    Una riga dello storico è una MATTINA: la notte appena finita e la giornata del giorno prima. Stress e passi
    vanno quindi riportati indietro di un giorno.
    """
    if col not in hist or hist.empty:
        return pd.Series(dtype=float)
    days = pd.to_datetime(hist["date"]).dt.date
    if METRICS[col][2] == "giorno":
        days = days.map(lambda d: d - timedelta(days=1))
    s = pd.Series(pd.to_numeric(hist[col], errors="coerce").to_numpy(float), index=list(days))
    return s[[start <= d <= end for d in s.index]].dropna()


def verdict(a: pd.Series, b: pd.Series) -> tuple[str, str]:
    """(testo, verso). Il verso c'è solo se la differenza supera 2 errori standard, o 1 dev.std per un giorno solo."""
    if len(b) < MIN_VALID or (1 < len(a) < MIN_VALID):
        return "troppo pochi giorni per un confronto", ""
    delta = float(a.mean() - b.mean())
    noise = float(b.std()) if len(a) == 1 else 2 * float(np.sqrt(a.var() / len(a) + b.var() / len(b)))
    if abs(delta) <= noise or delta == 0:
        return "nella normale variabilità", ""
    return ("più alto", "su") if delta > 0 else ("più basso", "giù")


def health_facts(hist: pd.DataFrame, metrics: list[str], span, other) -> tuple[list[str], set[str]]:
    lines, directions = [], set()
    for col in metrics:
        a, b = _values(hist, col, *span), _values(hist, col, *other)
        fmt, dfmt = FORMAT.get(col, DEFAULT_FMT)
        unit = ("notte", "notti") if METRICS[col][2] == "notte" else ("giorno", "giorni")
        if a.empty:
            lines.append(f"{NAMES[col]}, {label(*span)}: nessun dato")
            continue
        single = span[0] == span[1]
        head = f"{NAMES[col]}, {label(*span)}: {'' if single else 'media '}{fmt(a.mean())}"
        lines.append(head if single else f"{head} ({len(a)} {unit[len(a) != 1]} con dati)")
        if len(b):
            text, way = verdict(a, b)
            if way:
                directions |= {way, "peggio" if (way == "giù") == (METRICS[col][0] == "low") else "meglio"}
            lines.append(f"  rispetto a {label(*other)}: media {fmt(b.mean())}, {dfmt(a.mean() - b.mean())} → {text}")
        if len(a) >= 3:
            lines.append(f"  minimo {fmt(a.min())} ({a.idxmin():%d/%m}), massimo {fmt(a.max())} ({a.idxmax():%d/%m})")
        if col == "sleep_hours" and not single:
            floor = float(os.getenv("SLEEP_MIN_HOURS", SLEEP_FLOOR_DEFAULT))
            lines.append(f"  notti sotto le {floor:g} ore: {int((a < floor).sum())} su {len(a)}")
    return lines, directions


def run_facts(runs: pd.DataFrame, span, other) -> tuple[list[str], set[str]]:
    def part(s, e):
        return runs[(runs["date"] >= str(s)) & (runs["date"] <= str(e))]
    a, b = part(*span), part(*other)
    if a.empty:
        lines = [f"Corse, {label(*span)}: nessuna in archivio"]
    else:
        t, longest = running._totals(a), a.loc[a["km"].astype(float).idxmax()]
        lines = [f"Corse, {label(*span)}: {t['n']} {'uscita' if t['n'] == 1 else 'uscite'}, {running._km(t['km'])}, "
                 f"passo medio {t['pace']}" + (f", FC media {t['avg_hr']:.0f}" if t["avg_hr"] else "")]
        if t["n"] > 1:
            lines.append(f"  la più lunga: {running._km(float(longest['km']))} ({date.fromisoformat(longest['date']):%d/%m})")
    days = [(e - s).days + 1 for s, e in (span, other)]
    if abs(days[0] - days[1]) > 3:                 # i chilometri si confrontano solo fra periodi di durata simile
        return lines, set()
    prev = running._totals(b)
    lines.append(f"  rispetto a {label(*other)}: {prev['n']} {'uscita' if prev['n'] == 1 else 'uscite'}, {running._km(prev['km'])}")
    delta = float(a["km"].sum()) - prev["km"]
    return lines, {"su"} if delta > 0 else {"giù"} if delta < 0 else set()


# ---------------------------------------------------------------------------------- conversazione
class Conversation:
    """Gli ultimi MAX_TURNS scambi, dimenticati dopo MEMORY_MINUTES minuti di silenzio."""

    def __init__(self, clock=time.monotonic):
        self._turns, self._clock, self._last = deque(maxlen=MAX_TURNS), clock, None

    def turns(self) -> list[dict]:
        if self._last is not None and self._clock() - self._last > MEMORY_MINUTES * 60:
            self._turns.clear()
        return list(self._turns)

    def add(self, question: str, query: dict) -> None:
        self._turns.append({"question": question, "query": query})
        self._last = self._clock()

    def clear(self) -> None:
        self._turns.clear()


def answer(question: str, chat: Conversation, history_path: str, today: date | None = None) -> tuple[str, str]:
    """(risposta, esito per il log). L'esito non contiene mai la domanda né i dati."""
    today = today or date.today()
    question = " ".join(question.split())[:MAX_QUESTION]
    turns = chat.turns()
    try:
        query = interpret(question, turns, today)
    except (requests.RequestException, Unusable, KeyError) as e:
        return "⚠️ Il modello sul PC non risponde: riprova tra poco.", f"interpretazione fallita: {type(e).__name__}"

    topic = query.get("argomento")
    metrics = [m for m in dict.fromkeys(query.get("metriche") or []) if m in METRICS][:MAX_METRICS]
    if topic not in ("salute", "corsa") or (topic == "salute" and not metrics):
        return HELP, "fuori tema"
    asked = " ".join([t["question"] for t in turns] + [question])
    period = query.get("periodo") or {}
    span = resolve({"tipo": "ultimi_giorni", "giorni": 7} if period.get("tipo") in (None, "nessuno") else period, today, asked)
    if not span:
        return NOT_UNDERSTOOD, "periodo non capito"
    other = resolve(query.get("confronto") or {}, today, asked)
    if not other or other == span:
        other = previous(*span)

    if topic == "corsa":
        lines, directions = run_facts(running.load_runs(), span, other)
    else:
        hist = pd.read_csv(history_path, dtype={"date": str}) if os.path.exists(history_path) else pd.DataFrame()
        lines, directions = health_facts(hist, metrics, span, other)
    chat.add(question, query)
    numbers = "\n".join(lines)
    if all(line.endswith("nessun dato") for line in lines):
        return numbers, "nessun dato"
    try:
        return f"{comment(question, lines, directions)}\n\n{numbers}", "ok"
    except Unusable as e:
        return numbers, f"solo numeri: {e}"
    except (requests.RequestException, KeyError) as e:
        return numbers, f"solo numeri: {type(e).__name__}"
