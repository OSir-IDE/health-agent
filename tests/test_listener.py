"""Ascolto continuo: un solo lettore, domande vecchie, errori senza token nel registro. Nessuna rete."""
import pytest
import requests

from health_agent import listener, telegram_logs
from health_agent.nodes import ingestion
from health_agent.questions import Conversation


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("LISTEN_LOCK_PATH", str(tmp_path / "a.lock"))
    monkeypatch.setenv("LLM_ENABLED", "true")
    monkeypatch.setattr(listener, "_typing", lambda: None)


def updates(monkeypatch, *qs):
    monkeypatch.setattr(telegram_logs, "sync_and_confirm",
                        lambda timeout=0: {"votes": [], "added": [], "places": [], "questions": list(qs)})


def test_only_one_reader(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "T")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "5")
    monkeypatch.setattr(ingestion, "process_updates", lambda t, c: {"added": ["letto"]})
    assert not listener.active() and ingestion.fetch_telegram_commands() == {"added": ["letto"]}
    f = listener.acquire()
    assert listener.active() and listener.acquire() is None
    assert ingestion.fetch_telegram_commands() == {}            # il report non legge mentre l'ascolto è acceso
    f.close()
    assert not listener.active()


def test_step_answers_new_questions_and_skips_old_ones(monkeypatch):
    sent, logs = [], []
    updates(monkeypatch, {"text": "vecchia", "ts": 1}, {"text": "nuova", "ts": 9000})
    monkeypatch.setattr(telegram_logs, "send_message", sent.append)
    monkeypatch.setattr(listener.questions, "answer", lambda t, c, h: (f"risposta a {t}", "ok"))
    listener.step(Conversation(), "h.csv", logs.append, now=lambda: 10000)
    assert sent == [listener.OLD, "risposta a nuova"]
    assert "nuova" not in " ".join(logs)                        # la domanda non finisce nel registro


def test_a_broken_question_does_not_stop_the_listener(monkeypatch):
    sent, logs = [], []
    updates(monkeypatch, {"text": "a", "ts": None}, {"text": "b", "ts": None})
    monkeypatch.setattr(telegram_logs, "send_message", sent.append)

    def answer(t, c, h):
        if t == "a":
            raise RuntimeError("dettagli privati")
        return "ok b", "ok"
    monkeypatch.setattr(listener.questions, "answer", answer)
    listener.step(Conversation(), "h.csv", logs.append)
    assert sent[1] == "ok b" and "storto" in sent[0] and "privati" not in " ".join(logs + sent)


def test_commands_and_switch(monkeypatch):
    chat = Conversation()
    chat.add("x", {})
    assert listener.reply("/dimentica", chat, "h")[0].startswith("Fatto") and chat.turns() == []
    assert listener.reply("/start", chat, "h")[1] == "aiuto"
    monkeypatch.setenv("LLM_ENABLED", "false")
    assert listener.reply("come ho dormito?", chat, "h")[1] == "modello spento"


def test_network_errors_back_off_and_hide_the_token(monkeypatch):
    waits, logs = [], []

    def down(timeout=0):
        raise requests.ConnectionError("https://api.telegram.org/botSEGRETO/getUpdates")
    monkeypatch.setattr(telegram_logs, "sync_and_confirm", down)

    def sleep(s):
        waits.append(s)
        if len(waits) == 12:
            raise KeyboardInterrupt
    with pytest.raises(KeyboardInterrupt):
        listener.run("h.csv", logs.append, sleep=sleep)
    assert waits[:3] == [5, 10, 20] and max(waits) == listener.MAX_WAIT
    assert len(logs) == 1 and "SEGRETO" not in logs[0]
