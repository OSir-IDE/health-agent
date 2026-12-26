"""Grades the saved answers and writes results/grades.csv and results/summary.md.

  python -m evaluation.analyze
"""
import csv
import json
from math import comb, sqrt
from pathlib import Path
from statistics import median

from .grade import grade
from .questions import build

RESULTS = Path(__file__).parent / "results"
SYSTEMS = {"pipeline": "Pipeline", "agent_raw": "Agent, no check", "agent": "Agent, with check"}
KINDS = {"value": "Single value", "compare": "Comparison", "no_data": "No data", "off_topic": "Off topic",
         "extreme": "Extreme (which month)", "chain": "Two-step chain"}
SHARED = ("value", "compare", "no_data", "off_topic")


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    p, d = k / n, 1 + z * z / n
    half = z * sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return max(0.0, (p + z * z / (2 * n) - half) / d), min(1.0, (p + z * z / (2 * n) + half) / d)


def mcnemar(b: int, c: int) -> float:
    n = b + c
    return min(1.0, 2 * sum(comb(n, i) for i in range(min(b, c) + 1)) / 2 ** n) if n else 1.0


def graded() -> list[dict]:
    lines = (RESULTS / "answers.jsonl").read_text(encoding="utf-8").splitlines()
    answers = {r["id"]: r for r in map(json.loads, lines)}
    out = []
    for q in build():
        r = answers[q["id"]]
        out.append({"id": q["id"], "kind": q["kind"], "question": q["question"], "step": q.get("step", ""), "gold": q.get("gold", ""),
                    "pipeline": grade(q, r["pipeline"]["text"], True), "agent_raw": grade(q, r["agent"]["draft"], False),
                    "agent": grade(q, r["agent"]["text"], False), "pipeline_s": r["pipeline"]["seconds"], "agent_s": r["agent"]["seconds"],
                    "agent_model_calls": r["agent"]["model_calls"], "agent_outcome": r["agent"]["outcome"]})
    return out


def main() -> None:
    rows = graded()
    with (RESULTS / "grades.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, rows[0], lineterminator="\n")
        w.writeheader()
        w.writerows(rows)

    md = ["| Question type | n | " + " | ".join(SYSTEMS.values()) + " |", "|---|---|" + "---|" * len(SYSTEMS)]
    for kind, name in KINDS.items():
        sub, cells = [r for r in rows if r["kind"] == kind], []
        for s in SYSTEMS:
            k, away = sum(r[s] == "correct" for r in sub), sum(r[s] == "abstained" for r in sub)
            lo, hi = wilson(k, len(sub))
            cells.append(f"{k} [{lo:.0%}–{hi:.0%}]" + (f", {away} abstained" if away else ""))
        md.append(f"| {name} | {len(sub)} | " + " | ".join(cells) + " |")
    shared = [r for r in rows if r["kind"] in SHARED]
    b = sum(r["agent"] == "correct" != r["pipeline"] for r in shared)
    c = sum(r["pipeline"] == "correct" != r["agent"] for r in shared)
    md += ["", f"Shared types ({len(shared)} questions): only the agent right {b}, only the pipeline right {c}, "
               f"exact McNemar p = {mcnemar(b, c):.3f}.",
           f"Median time per question: pipeline {median(r['pipeline_s'] for r in rows):.1f} s, agent {median(r['agent_s'] for r in rows):.1f} s; "
           f"median model calls of the agent: {median(r['agent_model_calls'] for r in rows):g}.",
           f"Drafts stopped by the check: {sum(r['agent_outcome'].startswith('solo dati') for r in rows)}."]
    review = RESULTS / "review.csv"
    if review.exists():
        marks = list(csv.DictReader(review.open(encoding="utf-8")))
        md += ["", "| Description errors (LLM review) | Texts | E1 wrong label | E2 untested difference | E3 unsupported | Texts with an error |",
               "|---|---|---|---|---|---|"]
        for s in ("pipeline", "agent"):
            sub = [m for m in marks if m["system"] == s]
            per = [sum(e in m["errors"].split() for m in sub) for e in ("E1", "E2", "E3")]
            md.append(f"| {SYSTEMS[s]} | {len(sub)} | {per[0]} | {per[1]} | {per[2]} | {sum(bool(m['errors']) for m in sub)} |")
    text = "\n".join(md) + "\n"
    (RESULTS / "summary.md").write_text(text, encoding="utf-8", newline="\n")
    print(text)


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    main()
