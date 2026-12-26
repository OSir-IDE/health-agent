"""Ascolto continuo di Telegram: risponde in pochi secondi a comandi e domande (avvio: listen.py nella cartella principale).

Un file bloccato dal sistema operativo dice agli altri giri che l'ascolto è acceso. Il blocco cade da solo se il
programma si chiude o va in errore: i giri orari tornano allora a leggere Telegram come prima.
"""
from __future__ import annotations        # evita un import circolare con questions, usato solo nelle annotazioni

import os
import time
from datetime import datetime
from pathlib import Path

import requests

from . import llm, questions, telegram_logs

POLL_SECONDS = 50              # attesa di una chiamata a Telegram: ritorna appena arriva qualcosa
MAX_AGE = 3600                 # una domanda più vecchia di un'ora ("stanotte", "oggi") non avrebbe più lo stesso senso
MAX_WAIT = 300                 # pausa massima dopo errori ripetuti
OLD = "Ho trovato domande arrivate mentre ero spento: se ti servono ancora, rimandale."
COMMANDS = "Comandi: #meteo Città [3g] · #film Titolo · #libro Titolo · /dimentica (azzera la conversazione)\n\n"


# ---------------------------------------------------------------------------------- un solo ascolto alla volta
def lock_path() -> Path:
    return Path(os.getenv("LISTEN_LOCK_PATH", "data/ascolto.lock"))


def acquire():
    """File bloccato in esclusiva (da tenere aperto), o None se l'ascolto è già acceso."""
    p = lock_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    f = open(p, "a+")
    try:
        f.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return f
    except OSError:
        f.close()
        return None


def active() -> bool:
    if not lock_path().exists():
        return False
    f = acquire()
    if f:
        f.close()
    return f is None


# ---------------------------------------------------------------------------------- risposte
def _typing() -> None:
    """'sta scrivendo…': solo una cortesia, se fallisce si va avanti."""
    try:
        requests.post(telegram_logs.API.format(token=os.getenv("TELEGRAM_BOT_TOKEN"), method="sendChatAction"),
                      json={"chat_id": os.getenv("TELEGRAM_CHAT_ID"), "action": "typing"}, timeout=5)
    except requests.RequestException:
        pass


def reply(text: str, chat: questions.Conversation, history_path: str) -> tuple[str, str]:
    """(risposta, esito per il registro) a un messaggio che non è un comando già gestito."""
    if text.lower().startswith("/dimentica"):
        chat.clear()
        return "Fatto: ripartiamo da zero.", "conversazione azzerata"
    if text.startswith(("/", "#")):
        return COMMANDS + questions.HELP, "aiuto"
    if not llm.enabled():
        return "Le domande libere sono spente (LLM_ENABLED=false). I comandi funzionano.", "modello spento"
    return questions.answer(text, chat, history_path)


def describe(e: Exception) -> str:
    """Solo il tipo di errore: il testo di requests contiene l'indirizzo, e quindi il token del bot."""
    code = getattr(getattr(e, "response", None), "status_code", None)
    return type(e).__name__ + (f" {code}" if code else "")


def _send(text: str, sleep) -> None:
    try:
        telegram_logs.send_message(text)
    except requests.RequestException:
        sleep(3)
        telegram_logs.send_message(text)


def step(chat: questions.Conversation, history_path: str, log, now=time.time, sleep=time.sleep) -> None:
    """Una lettura di Telegram e le relative risposte."""
    res = telegram_logs.sync_and_confirm(POLL_SECONDS)
    if res["votes"] or res["added"] or res["places"]:
        log(f"{len(res['votes'])} voti, {len(res['added'])} comandi, {len(res['places'])} posizioni")
    fresh = [q for q in res["questions"] if not q["ts"] or now() - q["ts"] <= MAX_AGE]
    if len(fresh) < len(res["questions"]):
        _send(OLD, sleep)
    for q in fresh:
        start = time.monotonic()
        _typing()
        try:
            text, outcome = reply(q["text"], chat, history_path)
        except Exception as e:                    # una domanda che va storta non deve spegnere l'ascolto
            text, outcome = "⚠️ Qualcosa è andato storto con questa domanda.", f"errore {describe(e)}"
        try:
            _send(text, sleep)
        except requests.RequestException as e:
            outcome += f", invio fallito ({describe(e)})"
        log(f"domanda: {outcome}, {time.monotonic() - start:.0f}s")


def run(history_path: str, log, sleep=time.sleep) -> None:
    """Ascolta finché non viene chiuso. Con la rete assente riprova a intervalli crescenti, senza riempire il registro."""
    chat, failures = questions.Conversation(), 0
    while True:
        try:
            step(chat, history_path, log, sleep=sleep)
            if failures:
                log(f"Telegram risponde di nuovo dopo {failures} tentativi")
            failures = 0
        except Exception as e:
            failures += 1
            if failures == 1:
                log(f"lettura fallita: {describe(e)}, riprovo")
            sleep(min(5 * 2 ** (failures - 1), MAX_WAIT) if failures < 10 else MAX_WAIT)


def try_out(history_path: str) -> None:
    """Prova da terminale: nessun contatto con Telegram."""
    chat = questions.Conversation()
    print("Prova dell'ascolto: scrivi una domanda, riga vuota per uscire. Niente passa da Telegram.\n")
    while True:
        try:
            text = input("> ").strip()
        except EOFError:
            return
        if not text:
            return
        start = datetime.now()
        text, outcome = reply(text, chat, history_path)
        print(f"\n{text}\n\n[{outcome}, {(datetime.now() - start).total_seconds():.0f}s]\n")
