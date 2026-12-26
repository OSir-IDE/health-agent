"""Right answers, computed straight from the tables. On purpose it does not import the agent's tools."""
from datetime import date, timedelta

import pandas as pd

DAYTIME = {"stress_avg", "steps"}                  # stored on the following morning's row


def values(history: pd.DataFrame, metric: str, start: str, end: str) -> pd.Series:
    day = pd.to_datetime(history["date"])
    if metric in DAYTIME:
        day = day - pd.Timedelta(days=1)
    return history.loc[(day >= start) & (day <= end), metric].dropna().astype(float)


def in_span(runs: pd.DataFrame, start: str, end: str) -> pd.DataFrame:
    return runs[(runs["date"] >= start) & (runs["date"] <= end)]


def direction(a: pd.Series, b: pd.Series) -> str:
    """up / down / none. 'none' when the gap is within two standard errors (the project's own definition)."""
    gap = a.mean() - b.mean()
    noise = 2 * (a.var() / len(a) + b.var() / len(b)) ** 0.5
    return "none" if abs(gap) <= noise else "up" if gap > 0 else "down"


def month(ym: str) -> tuple[str, str]:
    first = pd.Period(ym, "M")
    return str(first.start_time.date()), str(first.end_time.date())


COMPLETE = [f"2026-{m:02d}" for m in range(5, 12)]  # April and December are partial


def best_month(score, months=COMPLETE, highest=True) -> str:
    return (max if highest else min)(months, key=score)


def weeks(ym: str) -> list[tuple[str, str]]:
    """Monday-Sunday weeks that fall entirely inside the month."""
    start, end = map(date.fromisoformat, month(ym))
    d = start + timedelta(days=-start.weekday() % 7)
    out = []
    while d + timedelta(days=6) <= end:
        out.append((str(d), str(d + timedelta(days=6))))
        d += timedelta(days=7)
    return out
