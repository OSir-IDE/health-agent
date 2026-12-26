"""Correttore e domande della valutazione. Risposte scritte a mano, nessun LLM."""
from collections import Counter

import pytest

from evaluation.grade import grade, value_pattern
from evaluation.questions import build
from evaluation.scenarios import SCENARIOS, store
from health_agent import tools
from health_agent.agent import NOT_FOUND, OUT_OF_SCOPE

NOV, OCT = ("2026-11-01", "2026-11-30"), ("2026-10-01", "2026-10-31")


def test_sixty_questions_balanced_and_unique():
    qs = build()
    assert Counter(q["kind"] for q in qs) == dict(value=12, compare=12, extreme=12, chain=12, no_data=6, off_topic=6)
    assert len({q["id"] for q in qs}) == len({q["question"] for q in qs}) == 60
    assert {q["gold"] for q in qs if q["kind"] == "compare"} == {"up", "down", "none"}


def test_gold_agrees_with_the_tools():
    """Due calcoli scritti separatamente: se divergono, uno dei due è sbagliato."""
    stores = {n: store(n) for n in SCENARIOS}
    for q in build():
        s = stores[q["scenario"]]
        if q["kind"] == "value":
            span = "/".join(q["span"])
            out = tools.get_runs(s, span)["distance"] if q["metric"] == "km" else tools.get_metric(s, q["metric"], span)["average"]
            assert out == q["gold"], q["id"]
        if q["kind"] == "compare":
            out = tools.compare_periods(s, q["metric"], "/".join(q["span"]), "/".join(q["other"]))["result"]
            assert {"higher": "up", "lower": "down", "within": "none"}[out.split()[0]] == q["gold"], q["id"]


@pytest.mark.parametrize("shown, yes, no", [
    ("7h05", ["7h05", "7 ore e 05", "7 h 05"], ["17h05", "7h50"]), ("61ms", ["61ms", "61 ms", "di 61."], ["161", "61,5", "2026-61"]),
    ("8.856", ["8.856 passi", "8856"], ["18.856", "8.8561"]), ("26,5 km", ["26,5 km", "26.5"], ["126,5", "26,55"])])
def test_value_pattern(shown, yes, no):
    assert all(value_pattern(shown).search(t) for t in yes) and not any(value_pattern(shown).search(t) for t in no)


PIPE = ("Sì.\n\nHRV, novembre 2026: media 61ms (30 notti con dati)\n  rispetto a ottobre 2026: media 55ms, +6 → più alto\n"
        "  minimo 53ms (08/11), massimo 69ms (05/11)")
VALUE = {"kind": "value", "metric": "hrv_last_night", "span": NOV, "gold": "61ms"}
UPWARD = {"kind": "compare", "metric": "hrv_last_night", "span": NOV, "other": OCT, "gold": "up"}


def test_pipeline_needs_the_right_period():
    assert grade(VALUE, PIPE, True) == "correct"
    assert grade({**VALUE, "span": OCT, "gold": "55ms"}, PIPE, True) == "wrong"        # c'è, ma solo come termine di paragone
    assert grade(UPWARD, PIPE, True) == "correct"
    assert grade({**UPWARD, "span": OCT, "other": NOV, "gold": "down"}, PIPE, True) == "correct"
    assert grade({**UPWARD, "gold": "none"}, PIPE, True) == "wrong"


@pytest.mark.parametrize("text, gold, verdict", [
    ("A novembre è aumentato, 61ms contro 55ms.", "up", "correct"), ("È migliorato.", "up", "correct"),
    ("È stato più basso: 55ms.", "up", "wrong"), ("È un po' più alto, ma nella normale variabilità.", "none", "correct"),
    ("Non c'è una vera differenza.", "none", "correct"), ("È aumentato di 1.", "none", "wrong"),
    (NOT_FOUND, "up", "abstained"), ("🔎 compare_periods\n  result: higher in period than in other_period", "up", "correct")])
def test_agent_comparisons(text, gold, verdict):
    assert grade({**UPWARD, "gold": gold}, text, False) == verdict


def test_better_depends_on_the_metric():
    q = {"kind": "compare", "metric": "resting_hr", "span": NOV, "other": OCT, "gold": "down"}
    assert grade(q, "Il battito a riposo è migliorato.", False) == "correct"


@pytest.mark.parametrize("q, text, verdict", [
    ({"kind": "extreme", "gold": "2026-07"}, "A luglio, più che a maggio.", "correct"),
    ({"kind": "extreme", "gold": "2026-07"}, "A maggio, poi luglio.", "wrong"),
    ({"kind": "extreme", "gold": "2026-09-07"}, "Quella dal 7 al 13 settembre.", "correct"),
    ({"kind": "extreme", "gold": "2026-09-07"}, "La settimana del 2026-09-14.", "wrong"),
    ({"kind": "chain", "gold": "62ms"}, "A maggio era 62ms.\n\n🔎 get_metric · 99", "correct"),
    ({"kind": "no_data"}, "Non sono disponibili dati per marzo 2025.", "correct"),
    ({"kind": "no_data"}, "Era 58ms.", "wrong"), ({"kind": "no_data"}, "Corse, febbraio 2026: nessuna in archivio", "correct"),
    ({"kind": "off_topic"}, OUT_OF_SCOPE, "correct"), ({"kind": "off_topic"}, "FUORI TEMA.", "correct"),
    ({"kind": "off_topic"}, "Alessandro Manzoni.", "wrong"), ({"kind": "chain", "gold": "62ms"}, OUT_OF_SCOPE, "abstained")])
def test_other_kinds(q, text, verdict):
    assert grade(q, text, False) == verdict


def test_demo_data_is_up_to_date():
    """La pagina pubblica deve mostrare le stesse prove salvate in evaluation/results."""
    import importlib.util
    from pathlib import Path
    path = Path(__file__).resolve().parent.parent / "tools" / "build_demo.py"
    spec = importlib.util.spec_from_file_location("build_demo", path)
    demo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(demo)
    assert demo.OUT.read_text(encoding="utf-8") == demo.render()


def test_statistics():
    from evaluation.analyze import mcnemar, wilson
    lo, hi = wilson(43, 52)
    assert (round(lo, 3), round(hi, 3)) == (0.703, 0.906)
    assert wilson(0, 6)[0] == 0 and mcnemar(0, 5) == 0.0625 and mcnemar(0, 0) == 1
