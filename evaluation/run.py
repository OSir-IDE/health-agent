"""Runs every question once through the fixed pipeline and the agent. Resumable; writes one JSON line per question.

  python -m evaluation.run              # needs Ollama; refuses to start if the code differs from the frozen commit
"""
import argparse
import asyncio
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import requests

import mcp_server
from health_agent import agent, llm, questions as pipeline
from health_agent.tools import Store

from .questions import build
from .scenarios import SCENARIOS, TODAY, store

OUT = Path(__file__).parent / "results" / "answers.jsonl"
FROZEN = ["health_agent", "mcp_server.py", "evaluation"]
RETRIES = 2                                         # only when the model cannot be reached


def git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout.strip()


def run_pipeline(text: str, history: str) -> dict:
    for _ in range(RETRIES + 1):
        t0 = time.monotonic()
        answer, outcome = pipeline.answer(text, pipeline.Conversation(), history, TODAY)
        if not outcome.startswith("interpretazione fallita: Conn") and "Timeout" not in outcome:
            break
    return {"text": answer, "outcome": outcome, "seconds": round(time.monotonic() - t0, 1)}


def run_agent(text: str, server) -> dict:
    for _ in range(RETRIES + 1):
        r = asyncio.run(agent.ask(text, server))
        if r.outcome != "modello non raggiungibile":
            break
    return {"text": r.text, "draft": r.draft, "outcome": r.outcome, "seconds": r.seconds, "model_calls": r.model_calls,
            "steps": [vars(s) for s in r.steps]}


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--dev", action="store_true", help="four development questions on the demo data, nothing saved")
    a = p.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    url = os.getenv("OLLAMA_URL", "http://localhost:11434").rstrip("/")
    if a.dev:
        items = [{"id": f"dev-{i}", "scenario": "dev", "question": t} for i, t in enumerate((
            "Com'era il mio HRV a novembre?", "A novembre ho dormito più che a ottobre?",
            "In quale mese ho corso di più?", "Quanto ho corso a gennaio 2025?"), 1)]
        stores = {"dev": Store.demo()}
    else:
        if git("status", "--porcelain", "--", *FROZEN, ":!evaluation/results"):
            sys.exit("Uncommitted changes in the frozen code: commit or undo them first.")
        items, stores = build(), {n: store(n) for n in SCENARIOS}
    done = {json.loads(line)["id"] for line in OUT.read_text(encoding="utf-8").splitlines()} if OUT.exists() and not a.dev else set()
    tags = {m["name"]: m["digest"][:12] for m in requests.get(f"{url}/api/tags", timeout=10).json()["models"]}
    meta = {"commit": git("rev-parse", "--short", "HEAD"), "model": llm.model(), "digest": tags.get(llm.model()),
            "ollama": requests.get(f"{url}/api/version", timeout=10).json()["version"]}
    print(meta, flush=True)
    asyncio.run(agent.ask("Quanti passi ho fatto ieri?", mcp_server.build_server(Store.demo())))       # warm-up, not recorded

    with tempfile.TemporaryDirectory() as tmp:
        for i, q in enumerate(items):
            if q["id"] in done:
                continue
            s = stores[q["scenario"]]
            history = Path(tmp) / f"{q['scenario']}.csv"
            s.history.to_csv(history, index=False)
            s.runs.to_csv(Path(tmp) / "runs.csv", index=False)
            os.environ["RUNS_PATH"] = str(Path(tmp) / "runs.csv")
            jobs = [("pipeline", lambda: run_pipeline(q["question"], str(history))),
                    ("agent", lambda: run_agent(q["question"], mcp_server.build_server(s)))]
            row = {"id": q["id"], "question": q["question"], **meta}
            for name, job in jobs if i % 2 else jobs[::-1]:              # alternate the order
                row[name] = job()
            if a.dev:
                print(json.dumps(row, ensure_ascii=False, indent=1))
                continue
            with OUT.open("a", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
            print(f"{i + 1}/{len(items)} {q['id']} pipeline {row['pipeline']['seconds']}s, agent {row['agent']['seconds']}s", flush=True)


if __name__ == "__main__":
    main()
