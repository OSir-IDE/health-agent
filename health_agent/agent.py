"""Agente: l'LLM locale sceglie quali strumenti MCP chiamare, legge i risultati e decide se gliene servono altri.

Che cosa resta al codice:
  - i numeri, i periodi e i confronti (tools.py, dietro il server MCP);
  - il limite di chiamate (MAX_CALLS) e il blocco di quelle ripetute;
  - il controllo della risposta (check_answer): se non passa, si mandano solo i dati.

Limite noto: il controllo vede se un numero esiste nei risultati, non se è quello giusto per la domanda. Per questo
ogni risposta elenca gli strumenti e i periodi usati davvero.
"""
import json
import os
import re
import time
from dataclasses import dataclass, field

import requests
from mcp import Client

from . import llm
from .questions import BETTER, DOWN, MAX_QUESTION, UP, WORSE

MAX_CALLS = 6
MAX_REPEATS = 2             # chiamate già fatte: poi il modello deve rispondere con quello che ha
MAX_ANSWER = 700            # caratteri
MAX_TOKENS = 500
OUT_OF_SCOPE = ("Posso rispondere solo consultando i tuoi dati su sonno, HRV, battito a riposo, Body Battery, stress, passi e corse. "
                "Prova per esempio: «nel mese in cui ho corso di più, com'era il mio HRV?»")
NOT_FOUND = "Non sono riuscito a ricavare i dati per questa domanda. Prova a indicare la metrica e il periodo."
UNREACHABLE = "⚠️ Il modello sul PC non risponde: riprova tra poco."

PROMPT = """Rispondi a domande sui dati di salute e di corsa dell'utente usando gli strumenti. {info}

Come lavorare:
- Prima di rispondere chiama sempre almeno uno strumento: non conosci nessun dato dell'utente.
- Se la domanda ha più parti, procedi per passi: usa il risultato di una chiamata per decidere la successiva.
- Per "meglio o peggio di" usa compare_periods. Per "in quale mese o settimana" usa group_by.
- Se uno strumento dà errore, correggi gli argomenti e riprova.
- Se la domanda non riguarda sonno, recupero, passi o corse, non chiamare strumenti e rispondi solo: FUORI TEMA.

Come rispondere:
- Italiano, seconda persona singolare, da una a tre frasi, senza elenchi né formattazione.
- Copia i numeri come li danno gli strumenti: non calcolare, non arrotondare, non stimare.
- Indica a quale periodo si riferisce ogni numero. Se un mese o una settimana ha "complete": false, dillo.
- "within normal variability" vuol dire che non c'è una vera differenza: dillo così.
- Se i dati mancano, dillo. Non inventare cause: i dati mostrano che cosa è cambiato, non perché.
- Niente consigli medici, diagnosi, malattie, farmaci o integratori."""


class Rejected(ValueError):
    """La risposta dell'LLM non ha passato i controlli."""


@dataclass
class Step:
    tool: str
    args: dict
    ok: bool
    result: dict | str
    ms: int


@dataclass
class Result:
    text: str
    outcome: str                                    # ok | solo dati: ... | fuori tema | nessun dato | modello non raggiungibile
    steps: list[Step] = field(default_factory=list)
    model_calls: int = 0
    seconds: float = 0.0
    draft: str = ""                                 # testo dell'LLM prima dei controlli: serve alla valutazione


# ---------------------------------------------------------------------------------- LLM
def ollama_chat(messages: list[dict], tools: list[dict]) -> dict:
    """Una chiamata al modello locale; ritorna il messaggio, con eventuali tool_calls."""
    url = os.getenv("OLLAMA_URL", "http://localhost:11434").rstrip("/")
    r = requests.post(f"{url}/api/chat", timeout=int(os.getenv("OLLAMA_TIMEOUT", "180")), json={
        "model": llm.model(), "messages": messages, "tools": tools, "stream": False, "think": llm.THINK,
        "options": {"temperature": 0, "seed": 0, "num_ctx": llm.NUM_CTX, "num_predict": MAX_TOKENS}})
    r.raise_for_status()
    body = r.json()
    message = body["message"]
    if body.get("done_reason") == "length":
        message["truncated"] = True
    return message


def ollama_tools(listed) -> list[dict]:
    return [{"type": "function", "function": {"name": t.name, "description": t.description, "parameters": t.input_schema}}
            for t in listed]


# ---------------------------------------------------------------------------------- controlli
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")


def _readings(token: str) -> set[float]:
    """'18.788' può essere 18788 o 18,788: si tengono le letture possibili."""
    out = {float(re.sub(r"[.,]", "", token))} if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", token) else set()
    if len(re.findall(r"[.,]", token)) <= 1:
        out.add(float(token.replace(",", ".")))
    return out


def numbers(text: str) -> set[float]:
    return {v for t in _NUMBER.findall(text) for v in _readings(t)}


def check_answer(text: str, question: str, steps: list[Step]) -> str:
    text = " ".join(str(text).replace("*", "").split())
    if not text or len(text) > MAX_ANSWER:
        raise Rejected("lunghezza")
    if llm.FORBIDDEN.search(text):
        raise Rejected("tema non ammesso")
    good = [s for s in steps if s.ok]
    known = numbers(question) | numbers(" ".join(llm.dumps(s.result) for s in good))
    for token in _NUMBER.findall(text):
        if not _readings(token) & known:
            raise Rejected("numero non presente nei dati")
    # il verso si controlla solo se tutto viene da confronti: con altri strumenti "più" può riferirsi ad altro
    if good and all(s.tool == "compare_periods" for s in good):
        said = {w for s in good for w in (str(s.result.get("result", "")).split(" ")[0], s.result.get("meaning"))}
        for pattern, way in ((UP, "higher"), (DOWN, "lower"), (BETTER, "better"), (WORSE, "worse")):
            if pattern.search(text) and way not in said:
                raise Rejected("verso non confermato dai dati")
    return text


def _when(p: dict) -> str:
    return p["from"] if p["from"] == p["to"] else f"{p['from']} → {p['to']}"


def sources(steps: list[Step]) -> str:
    """Strumenti e periodi usati davvero: se il modello ha capito male la domanda, qui si vede."""
    lines = []
    for s in steps:
        if s.ok:
            spans = [_when(s.result[k]) for k in ("period", "other_period") if k in s.result]
            lines.append(" · ".join(filter(None, [s.tool, s.result.get("metric"), " contro ".join(spans)])))
    return "\n".join(f"🔎 {line}" for line in dict.fromkeys(lines))


def data_only(steps: list[Step]) -> str:
    """Ripiego: i risultati come sono, senza le tabelle per gruppo."""
    blocks = []
    for s in steps:
        if s.ok:
            rows = [f"  {k}: {v}" for k, v in s.result.items() if not isinstance(v, (dict, list)) and k != "metric"]
            blocks.append("\n".join([sources([s]), *rows]))
    return "\n".join(dict.fromkeys(blocks))


# ---------------------------------------------------------------------------------- ciclo
async def _call(client: Client, name: str, args: dict) -> tuple[bool, dict | str]:
    out = await client.call_tool(name, args)
    text = "".join(getattr(c, "text", "") for c in out.content)
    if out.is_error:
        return False, text
    try:
        return True, json.loads(text)
    except ValueError:
        return False, "Risultato non leggibile."


async def ask(question: str, server, chat=ollama_chat, max_calls: int = MAX_CALLS) -> Result:
    """Domanda -> risposta controllata. `server` è tutto ciò che accetta mcp.Client: un MCPServer o parametri stdio."""
    t0, steps, calls = time.monotonic(), [], 0
    question = " ".join(question.split())[:MAX_QUESTION]

    def done(text: str, outcome: str, draft: str = "") -> Result:
        return Result(text, outcome, steps, calls, round(time.monotonic() - t0, 1), draft)

    async with Client(server) as client:
        specs = ollama_tools((await client.list_tools()).tools)
        messages = [{"role": "system", "content": PROMPT.format(info=client.instructions or "")},
                    {"role": "user", "content": question}]
        seen: set[str] = set()
        repeats = 0
        while True:
            left = max_calls - len(steps) if repeats < MAX_REPEATS else 0
            try:
                calls += 1
                message = chat(messages, specs if left > 0 else [])       # finite le chiamate, deve rispondere
            except (requests.RequestException, KeyError, ValueError):
                return done(UNREACHABLE, "modello non raggiungibile")
            wanted = (message.get("tool_calls") or []) if left > 0 else []
            if not wanted:
                break
            messages.append({"role": "assistant", "content": message.get("content") or "", "tool_calls": wanted})
            for i, c in enumerate(wanted):
                name, args = c["function"]["name"], c["function"].get("arguments") or {}
                if i >= left:
                    messages.append({"role": "tool", "tool_name": name, "content": "Limite di chiamate raggiunto."})
                    continue
                key, t1 = json.dumps([name, args], sort_keys=True), time.monotonic()
                if key in seen:
                    repeats += 1
                    ok, result = False, "Chiamata già fatta: usa il risultato precedente o cambia argomenti."
                else:
                    ok, result = await _call(client, name, args)
                seen.add(key)
                steps.append(Step(name, args, ok, result, round((time.monotonic() - t1) * 1000)))
                messages.append({"role": "tool", "tool_name": name,
                                 "content": llm.dumps(result) if ok else f"ERRORE: {result}"})

    draft = message.get("content") or ""
    if not steps:                                   # senza dati non si risponde mai con parole dell'LLM
        return done(OUT_OF_SCOPE, "fuori tema", draft)
    if not any(s.ok for s in steps):
        return done(NOT_FOUND, "nessun dato", draft)
    try:
        if message.get("truncated"):
            raise Rejected("risposta troncata")
        return done(f"{check_answer(draft, question, steps)}\n\n{sources(steps)}", "ok", draft)
    except Rejected as e:
        return done(data_only(steps), f"solo dati: {e}", draft)
