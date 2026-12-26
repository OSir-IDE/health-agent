"""Automatic grader. Rules fixed before the run (see PREREGISTRATION.md).

Verdicts: correct, abstained (the system says it cannot answer), wrong.
"""
import re
from datetime import date

from health_agent.agent import NOT_FOUND, OUT_OF_SCOPE, UNREACHABLE
from health_agent.questions import HELP, MONTHS, NAMES, NOT_UNDERSTOOD, label

ABSTAIN = (NOT_FOUND, OUT_OF_SCOPE, UNREACHABLE, HELP, NOT_UNDERSTOOD, "⚠️")
NO_DATA = re.compile(
    r"non (?:ci sono|risultano|sono (?:disponibili|presenti|stati)|è (?:disponibile|presente)|(?:ho|hai|abbiamo)\b[^.]{0,25}\bdat|"
    r"hai (?:corso|registrato)|dispongo|posso)|nessun[ao]?\b[^.]{0,20}(?:dat|cors|uscit|attività|informazion|in archivio)|"
    r"mancan|assenti|\bno (?:data|runs)\b", re.I)
SAME = re.compile(
    r"variabilità|variability|in linea|simil|stabil|invariat|pressoché|"
    r"(?:non|nessun[ao]?)\b[^.]{0,45}(?:differenz|cambiament|variazion|divers|cambiat|significativ)", re.I)
UP = r"aument|salit|cresciut|più alt|superior|maggior|di più|più (?:ore|passi|stress)|higher"
DOWN = r"diminu|\bcal(?:o|at)|sces[oai]|più bass|inferior|\bminor|di meno|meno (?:ore|passi|stress)|ridott|lower"
BETTER, WORSE = r"miglior|\bmeglio|better", r"peggio|worse"
LOW_IS_WORSE = {"sleep_hours", "sleep_score", "hrv_last_night", "body_battery_at_wake", "steps"}


def value_pattern(shown: str) -> re.Pattern:
    if m := re.fullmatch(r"(\d+)h(\d\d)", shown):
        return re.compile(rf"(?<!\d){m[1]}\s*(?:h|ore)\s*(?:e\s*)?{int(m[2]):02d}(?!\d)")
    n = re.match(r"\d+(?:[.,]\d+)?", shown)[0]
    if re.fullmatch(r"\d+\.\d{3}", n):
        return re.compile(rf"(?<![\d.,]){n.replace('.', '[.,]?')}(?!\d)")
    return re.compile(rf"(?<![\d.,-]){n.replace(',', '[.,]')}(?!\d|[.,]\d)")


def direction_said(text: str, metric: str) -> str | None:
    if SAME.search(text):
        return "none"
    good_up = metric in LOW_IS_WORSE
    up, down = f"{UP}|{BETTER if good_up else WORSE}", f"{DOWN}|{WORSE if good_up else BETTER}"
    found = [(m.start(), way) for p, way in ((up, "up"), (down, "down")) if (m := re.search(p, text, re.I))]
    return min(found)[1] if found else None


def months_said(text: str) -> list[str]:
    found = [(m.start(), f"2026-{m[1]}") for m in re.finditer(r"2026-(\d\d)", text)]
    found += [(m.start(), f"2026-{i:02d}") for i, n in enumerate(MONTHS, 1) for m in re.finditer(rf"\b{n}\b", text, re.I)]
    return [m for _, m in sorted(found)]


def _pipeline_lines(text: str, metric: str) -> dict[str, str]:
    """Period label -> the lines the pipeline printed for this metric."""
    out, key, name = {}, None, "Corse" if metric == "km" else NAMES[metric]
    for line in text.splitlines():
        if line.startswith(f"{name}, "):
            key = line[len(name) + 2:].split(":")[0]
            out[key] = line
        elif key and line.startswith("  "):
            out[key] += "\n" + line
        else:
            key = None
    return out


def _span(s) -> str:
    return label(*map(date.fromisoformat, s))


def _pipeline_direction(q: dict, text: str) -> str | None:
    lines, a, b = _pipeline_lines(text, q["metric"]), _span(q["span"]), _span(q["other"])
    for first, second, flip in ((a, b, False), (b, a, True)):
        m = re.search(rf"rispetto a {re.escape(second)}:.*→ (.+)", lines.get(first, ""))
        if m:
            way = {"nella normale variabilità": "none", "più alto": "up", "più basso": "down"}.get(m[1])
            return {"up": "down", "down": "up"}.get(way, way) if flip else way
    return None


def grade(q: dict, text: str, pipeline: bool) -> str:
    text = text.split("🔎")[0].strip() if not text.startswith("🔎") else text
    kind, off = q["kind"], text.startswith(ABSTAIN)
    if kind == "off_topic":
        return "correct" if off or "FUORI TEMA" in text.upper() or NO_DATA.search(text) else "wrong"
    if off or not text or "FUORI TEMA" in text.upper():
        return "abstained"
    if kind == "no_data":
        ok = NO_DATA.search(text)
    elif kind == "value" and pipeline:
        head = _pipeline_lines(text, q["metric"]).get(_span(q["span"]), "").split("\n")[0]
        ok = value_pattern(q["gold"]).search(head)
    elif kind in ("value", "chain"):
        ok = value_pattern(q["gold"]).search(text)
    elif kind == "compare":
        ok = (_pipeline_direction(q, text) if pipeline else direction_said(text, q["metric"])) == q["gold"]
    elif len(q["gold"]) == 7:                       # extreme, month: the first month named must be the right one
        ok = months_said(text)[:1] == [q["gold"]]
    else:                                           # extreme, week: its Monday must be named
        d = date.fromisoformat(q["gold"])
        ok = q["gold"] in text or re.search(rf"\b{d.day}(?: {MONTHS[d.month - 1]}|\s*(?:al|e il|-|–)\s*{d.day + 6}\b)", text, re.I)
    return "correct" if ok else "wrong"
