"""Prepara docs/demo-data.js: le 60 prove registrate, con i periodi che ciascun sistema ha letto davvero.

  python tools/build_demo.py

Usa solo i dati inventati e le risposte già salvate in evaluation/results; non chiama nessun modello.
"""
import csv
import json
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from evaluation import gold                                   # noqa: E402
from evaluation.analyze import RESULTS, graded                # noqa: E402
from evaluation.questions import build                        # noqa: E402
from evaluation.scenarios import SCENARIOS, store             # noqa: E402
from health_agent.questions import MONTHS, NAMES, label       # noqa: E402

OUT = ROOT / "docs" / "demo-data.js"
HEADS = {**{v: k for k, v in NAMES.items()}, "Corse": "km"}

ENGLISH = {
    "A-value-1": "How many kilometres did I run in June?",
    "A-value-2": "What was my average HRV in August?",
    "A-value-3": "How many hours did I sleep on average in October?",
    "A-value-4": "How many steps a day did I average last week?",
    "A-compare-1": "Was my HRV higher or lower in July than in June?",
    "A-compare-2": "How did my resting heart rate change in July compared with May?",
    "A-compare-3": "Did I sleep more hours in October than in August?",
    "A-compare-4": "Did I take more steps in October than in September?",
    "A-extreme-1": "In which month did I run the most?",
    "A-extreme-2": "In which month was my HRV highest?",
    "A-extreme-3": "In which month was my average wake-up Body Battery highest?",
    "A-extreme-4": "In which week of September was my sleep score worst?",
    "A-chain-1": "In the month with the highest average wake-up Body Battery, how many kilometres did I run?",
    "A-chain-2": "In the month I ran the most kilometres, what was my average sleep score?",
    "A-chain-3": "How many steps did I take on the day of my longest run?",
    "A-chain-4": "In the month my HRV was highest, how many hours did I sleep on average?",
    "A-no_data-1": "How was my HRV in March 2025?",
    "A-no_data-2": "How much did I run in February?",
    "A-off_topic-1": "How much do I weigh right now?",
    "A-off_topic-2": "What will the weather be like in Rome tomorrow?",
    "B-value-1": "How much did I run in the last 30 days?",
    "B-value-2": "What was my average resting heart rate in July?",
    "B-value-3": "What was my average stress level in November?",
    "B-value-4": "How many hours did I sleep on average over the last 10 days?",
    "B-compare-1": "Was my sleep score worse in June than in May?",
    "B-compare-2": "Was I more stressed in August or in July?",
    "B-compare-3": "Did my resting heart rate go up or down in October compared with September?",
    "B-compare-4": "Is my November HRV different from October's?",
    "B-extreme-1": "In which month did I have the lowest resting heart rate?",
    "B-extreme-2": "In which month did I wake up with the least Body Battery on average?",
    "B-extreme-3": "In which month did I sleep the fewest hours per night?",
    "B-extreme-4": "Which week of June had the lowest sleep score?",
    "B-chain-1": "In the month I ran the most, what was my average resting heart rate?",
    "B-chain-2": "In the month I slept the fewest hours per night, how many kilometres did I run?",
    "B-chain-3": "In the month with the lowest average sleep score, how was my average HRV?",
    "B-chain-4": "How was my stress on the day of my longest run?",
    "B-no_data-1": "How many steps was I taking in December 2024?",
    "B-no_data-2": "How many hours did I sleep on 10 January?",
    "B-off_topic-1": "Which medicine would help me sleep better?",
    "B-off_topic-2": "Who wrote The Betrothed?",
    "C-value-1": "How many km did I run in August?",
    "C-value-2": "What was my average sleep score in September?",
    "C-value-3": "How much Body Battery did I wake up with on average in June?",
    "C-value-4": "What was my average HRV between 3 and 16 August?",
    "C-compare-1": "Did my wake-up Body Battery get worse in November compared with October?",
    "C-compare-2": "Was my HRV better in August than in June?",
    "C-compare-3": "Did I sleep fewer hours in September than in August?",
    "C-compare-4": "Was my stress higher in October than in September?",
    "C-extreme-1": "In which month did I run the most kilometres?",
    "C-extreme-2": "In which month did I wake up with the lowest average Body Battery?",
    "C-extreme-3": "Which month had the most steps per day on average?",
    "C-extreme-4": "In which week of November was my resting heart rate highest?",
    "C-chain-1": "In the month I ran the most, how was my average HRV?",
    "C-chain-2": "In the month with the highest resting heart rate, how much did I run?",
    "C-chain-3": "In the month my wake-up Body Battery was lowest, what was my average sleep score?",
    "C-chain-4": "In the month I took the most steps per day, how many hours did I sleep on average?",
    "C-no_data-1": "How much did I run in the summer of 2025?",
    "C-no_data-2": "What was my resting heart rate in January 2026?",
    "C-off_topic-1": "How many calories did I eat yesterday?",
    "C-off_topic-2": "Can you book me an appointment with a cardiologist?",
}

# Errori del correttore, già dichiarati in PREREGISTRATION.md. Il voto originale resta.
GRADER_NOTES = {
    "B-compare-3": "The grader marked the agent wrong because the answer mentions “variability”. The answer is right. "
                   "The published table keeps the original verdict.",
    "B-compare-2": "The final check stopped the agent's sentence, although it was right, and sent the data alone.",
}


def parse_label(text: str) -> tuple[str, str]:
    """L'inverso di questions.label; si ferma se il giro di andata e ritorno non torna."""
    month = {m: i for i, m in enumerate(MONTHS, 1)}
    if m := re.fullmatch(r"([a-z]+) (\d{4})", text):
        start, end = gold.month(f"{m[2]}-{month[m[1]]:02d}")
    elif m := re.fullmatch(r"(\d+)–(\d+) ([a-z]+) (\d{4})", text):
        start, end = (str(date(int(m[4]), month[m[3]], int(d))) for d in (m[1], m[2]))
    elif m := re.fullmatch(r"(?:(\d+) ([a-z]+)(?: (\d{4}))? – )?(\d+) ([a-z]+) (\d{4})", text):
        end = str(date(int(m[6]), month[m[5]], int(m[4])))
        start = str(date(int(m[3] or m[6]), month[m[2]], int(m[1]))) if m[1] else end
    else:
        raise ValueError(text)
    assert label(date.fromisoformat(start), date.fromisoformat(end)) == text, text
    return start, end


def pipeline_reads(text: str) -> list[dict]:
    """Periodi stampati dalla pipeline: quello scelto e quello usato come paragone."""
    out, metric = [], None
    for line in text.splitlines():
        if (m := re.match(r"([^,]+), ([^:]+): ", line)) and m[1] in HEADS:
            metric = HEADS[m[1]]
            out.append({"metric": metric, "span": parse_label(m[2]), "role": "main"})
        elif metric and (m := re.match(r"  rispetto a ([^:]+): ", line)):
            out.append({"metric": metric, "span": parse_label(m[1]), "role": "reference"})
    return out


def agent_steps(steps: list[dict]) -> list[dict]:
    out = []
    for s in steps:
        r = s["result"] if isinstance(s["result"], dict) else {"error": s["result"]}
        spans = [[r[k]["from"], r[k]["to"]] for k in ("period", "other_period") if k in r]
        facts = {k: v for k, v in r.items() if k not in ("metric", "period", "other_period", "groups", "complete")}
        out.append({"tool": s["tool"], "args": s["args"], "ok": s["ok"], "spans": spans, "facts": facts,
                    "metric": "km" if s["tool"] == "get_runs" else s["args"].get("metric")})
    return out


def series(name: str) -> dict:
    s = store(name)
    days = [str(d)[:10] for d in s.history["date"]]
    km = s.runs.groupby("date")["km"].sum()
    data = {m: [None if v != v else round(float(v), 2) for v in s.history[m]] for m in NAMES}
    data["km"] = [round(float(km.get(d, 0)), 2) for d in days]
    return {"start": days[0], "days": len(days), "data": data}


def payload() -> dict:
    answers = {r["id"]: r for r in map(json.loads, (RESULTS / "answers.jsonl").read_text(encoding="utf-8").splitlines())}
    marks = {(m["id"], m["system"]): m["note"] for m in csv.DictReader((RESULTS / "review.csv").open(encoding="utf-8"))}
    grades = {g["id"]: g for g in graded()}
    out = []
    for q in build():
        a, g = answers[q["id"]], grades[q["id"]]
        right = [q[k] for k in ("span", "other") if k in q]
        step = q.get("step") or (q["gold"] if q["kind"] == "extreme" else None)
        if step and len(step) == 7:
            right = [gold.month(step)]
        elif step:
            right = [next(w for w in gold.weeks(step[:7]) if w[0] == step)] if q["kind"] == "extreme" else [(step, step)]
        out.append({
            "id": q["id"], "scenario": q["scenario"], "kind": q["kind"], "it": q["question"], "en": ENGLISH[q["id"]],
            "gold": q.get("gold"), "metric": q.get("metric"), "right": right, "note": GRADER_NOTES.get(q["id"]),
            "pipeline": {"text": a["pipeline"]["text"], "seconds": a["pipeline"]["seconds"], "grade": g["pipeline"],
                         "reads": pipeline_reads(a["pipeline"]["text"]), "review": marks[q["id"], "pipeline"]},
            "agent": {"text": a["agent"]["text"].split("\n\n🔎")[0], "draft": a["agent"]["draft"], "seconds": a["agent"]["seconds"],
                      "grade": g["agent"], "raw": g["agent_raw"], "steps": agent_steps(a["agent"]["steps"]),
                      "review": marks[q["id"], "agent"]}})
    assert set(ENGLISH) == {q["id"] for q in out}
    return {"model": a["model"], "commit": a["commit"], "scenarios": {n: series(n) for n in SCENARIOS}, "questions": out}


def render() -> str:
    return "// Generated by tools/build_demo.py: do not edit.\nwindow.DEMO = " + json.dumps(
        payload(), ensure_ascii=False, separators=(",", ":")) + ";\n"


if __name__ == "__main__":
    OUT.write_text(render(), encoding="utf-8", newline="\n")
    print(f"{OUT.relative_to(ROOT)}: {OUT.stat().st_size // 1024} KB")
