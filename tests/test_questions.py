"""Domande libere: periodi, calcoli, controlli sul commento e memoria. Dati inventati, nessuna chiamata a Ollama."""
import json
from datetime import date, timedelta

import pandas as pd
import pytest

from health_agent import questions as q, running

TODAY = date(2026, 12, 22)          # martedì
NONE = {"tipo": "nessuno"}


def query(period, metrics=("sleep_hours",), topic="salute", versus=NONE):
    return {"argomento": topic, "metriche": list(metrics), "periodo": period, "confronto": versus}


@pytest.fixture
def history(tmp_path):
    """Ottobre a 8 ore, da novembre in poi 7 (±0,1); i passi della riga D sono quelli del giorno prima."""
    days = pd.date_range("2026-09-25", "2026-12-22")
    df = pd.DataFrame({"date": days.strftime("%Y-%m-%d"),
                       "sleep_hours": [(8 if d.month < 11 else 7) + (0.1 if i % 2 else -0.1) for i, d in enumerate(days)],
                       "steps": [d.day * 100 for d in days]})
    p = tmp_path / "h.csv"
    df.to_csv(p, index=False)
    return str(p)


def wire(monkeypatch, queries, text="Hai dormito meno del solito."):
    """Finto Ollama: prima chiamata la richiesta, seconda il commento. Ritorna i messaggi ricevuti."""
    seen, queue = [], list(queries)

    def fake(system, user, schema, temperature, max_tokens):
        seen.append(json.loads(user))
        return queue.pop(0) if schema is q.QUERY_SCHEMA else {"testo": text}
    monkeypatch.setattr(q, "_ask", fake)
    return seen


@pytest.mark.parametrize("period, start, end", [
    ({"tipo": "oggi"}, "2026-12-22", "2026-12-22"),
    ({"tipo": "ultimi_giorni", "giorni": 14}, "2026-12-09", "2026-12-22"),
    ({"tipo": "ultimi_giorni"}, "2026-12-09", "2026-12-22"),                     # "ultimamente"
    ({"tipo": "questa_settimana"}, "2026-12-21", "2026-12-22"),
    ({"tipo": "settimana_scorsa"}, "2026-12-14", "2026-12-20"),
    ({"tipo": "mese_scorso"}, "2026-11-01", "2026-11-30"),
    ({"tipo": "mese", "mese": 11}, "2026-11-01", "2026-11-30"),
    ({"tipo": "mese", "mese": 11, "anno": 2024}, "2026-11-01", "2026-11-30"),    # anno mai detto: ignorato
    ({"tipo": "mese", "mese": 12}, "2026-12-01", "2026-12-22"),
    ({"tipo": "giorno", "giorno": 30, "mese": 12}, "2025-12-30", "2025-12-30"),
    ({"tipo": "intervallo", "giorno": 28, "mese": 12, "giorno_fine": 3, "mese_fine": 1}, "2025-12-28", "2026-01-03"),
    ({"tipo": "intervallo", "mese": 9, "giorno_fine": 30, "mese_fine": 9}, "2026-09-01", "2026-09-30"),
    ({"tipo": "intervallo", "mese": 9, "mese_fine": 10}, "2026-09-01", "2026-10-31"),
])
def test_periods_are_resolved_by_code(period, start, end):
    assert q.resolve(period, TODAY) == (date.fromisoformat(start), date.fromisoformat(end))


def test_period_edge_cases():
    assert q.resolve({"tipo": "mese", "mese": 11, "anno": 2025}, TODAY, "e a novembre 2025?")[0] == date(2025, 11, 1)
    for bad in ({"tipo": "mese"}, {"tipo": "mese", "mese": 13}, {"tipo": "giorno", "giorno": 31, "mese": 2}, NONE, {}):
        assert q.resolve(bad, TODAY) is None
    assert q.previous(date(2026, 11, 1), date(2026, 11, 30)) == (date(2026, 10, 1), date(2026, 10, 31))
    assert q.previous(date(2026, 12, 9), date(2026, 12, 22)) == (date(2026, 11, 25), date(2026, 12, 8))


def test_answer_has_comment_and_numbers(monkeypatch, history):
    wire(monkeypatch, [query({"tipo": "mese", "mese": 11})], "A novembre hai dormito di meno.")
    text, outcome = q.answer("come ho dormito a novembre?", q.Conversation(), history, TODAY)
    assert outcome == "ok" and text.startswith("A novembre hai dormito di meno.")
    assert "novembre 2026: media 7h00 (30 notti con dati)" in text
    assert "rispetto a ottobre 2026: media 8h00, -60m → più basso" in text


def test_day_metrics_belong_to_the_day_before(history):
    s = q._values(pd.read_csv(history), "steps", date(2026, 12, 21), date(2026, 12, 21))
    assert list(s) == [2200]                                   # la riga del 22 dicembre


@pytest.mark.parametrize("bad", ["Hai dormito 7 ore.", "Hai dormito sette ore in media.", "Il sonno è aumentato.", "Un leggero aumento del sonno.",
                                 "Hai dormito meglio.", "Potresti avere una malattia.", ""])
def test_bad_comment_falls_back_to_numbers(monkeypatch, history, bad):
    wire(monkeypatch, [query({"tipo": "mese", "mese": 11})], bad)
    text, outcome = q.answer("come ho dormito a novembre?", q.Conversation(), history, TODAY)
    assert outcome.startswith("solo numeri") and text.startswith("Sonno, novembre 2026")


def test_small_differences_have_no_direction():
    a, b = pd.Series([7.0, 7.4, 6.8, 7.2, 7.1, 7.3]), pd.Series([7.1, 7.5, 6.9, 7.2, 7.0, 7.4])
    assert q.verdict(a, b) == ("nella normale variabilità", "")
    assert q.verdict(a[:3], b)[1] == "" and "pochi" in q.verdict(a[:3], b)[0]


def test_memory_keeps_three_turns_and_expires(monkeypatch, history):
    now = {"t": 0.0}
    chat = q.Conversation(clock=lambda: now["t"])
    seen = wire(monkeypatch, [query({"tipo": "mese", "mese": 11})] * 6)
    for i in range(5):
        q.answer(f"domanda {i} " + "x" * 2000, chat, history, TODAY)
    asked = [s for s in seen if "scambi_precedenti" in s]
    assert [len(s["scambi_precedenti"]) for s in asked] == [0, 1, 2, 3, 3]
    assert asked[-1]["scambi_precedenti"][0]["domanda"].startswith("domanda 1")
    assert max(len(json.dumps(s)) for s in seen) < 5000        # il contesto resta piccolo quanto si vuole insistere
    now["t"] = q.MEMORY_MINUTES * 60 + 1
    q.answer("nuova", chat, history, TODAY)
    assert [s for s in seen if "scambi_precedenti" in s][-1]["scambi_precedenti"] == []


def test_off_topic_and_unclear_period_never_reach_the_data(monkeypatch):
    wire(monkeypatch, [query(NONE, [], "altro"), query({"tipo": "mese", "mese": 13})])
    chat = q.Conversation()
    assert q.answer("che farmaco prendo?", chat, "assente.csv", TODAY) == (q.HELP, "fuori tema")
    assert q.answer("e a boh?", chat, "assente.csv", TODAY)[0] == q.NOT_UNDERSTOOD
    assert chat.turns() == []


def test_missing_history_says_no_data(monkeypatch):
    wire(monkeypatch, [query({"tipo": "oggi"})])
    assert q.answer("come ho dormito?", q.Conversation(), "assente.csv", TODAY)[1] == "nessun dato"


def test_runs(monkeypatch):
    runs = pd.DataFrame([{"date": d, "km": km, "minutes": km * 6.0, "avg_hr": 150.0} for d, km in
                         [("2026-10-10", 5.0), ("2026-11-05", 6.0), ("2026-11-20", 9.0)]])
    lines, ways = q.run_facts(runs, (date(2026, 11, 1), date(2026, 11, 30)), (date(2026, 10, 1), date(2026, 10, 31)))
    assert "2 uscite, 15,0 km, passo medio 6:00/km" in lines[0] and "9,0 km (20/11)" in lines[1] and ways == {"su"}
    one = (date(2026, 11, 5), date(2026, 11, 5))
    assert q.run_facts(runs, one, q.previous(*one))[1] == set()      # un giorno contro sette: nessun confronto
    empty = pd.DataFrame(columns=running.COLUMNS)
    assert "nessuna in archivio" in q.run_facts(empty, one, one)[0][0]


def test_truncated_answer_is_rejected(monkeypatch):
    class R:
        def raise_for_status(self): pass
        def json(self): return {"done_reason": "length", "message": {"content": '{"testo": "a met'}}
    monkeypatch.setattr(q.requests, "post", lambda *a, **k: R())
    with pytest.raises(q.Unusable):
        q.comment("x", ["y"], set())
