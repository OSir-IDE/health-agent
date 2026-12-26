"""I quattro strumenti dell'agente: funzioni pure che calcolano, senza LLM e senza MCP (v. mcp_server.py).

Il codice risolve i periodi e fa tutti i conti, anche "qual è il mese con più chilometri": il modello sceglie solo
quale strumento chiamare. Ogni risultato dice quale periodo è stato usato davvero.
"""
import re
from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np
import pandas as pd

from . import hrv_range, running, synthetic
from .nodes.analysis import METRICS, RANGE_K, RANGE_METRICS
from .nodes.notifier import DEFAULT_FMT, FORMAT
from .questions import MONTHS, _month, _values, previous, resolve, verdict

MONTHS_EN = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
             "november", "december"]
NAMED = {"today": "oggi", "yesterday": "ieri", "this_week": "questa_settimana", "last_week": "settimana_scorsa",
         "this_month": "questo_mese", "last_month": "mese_scorso"}
PERIOD_HELP = ("Period not valid. Use: today, yesterday, last_14_days, this_week, last_week, this_month, last_month, all, "
               "a month (november or 2026-11), a day (2026-11-03) or a range (2026-11-03/2026-11-10 or 2026-10/2026-11). "
               "It cannot start in the future.")
MAX_GROUPS = 40
WAYS = {"su": "higher", "giù": "lower"}
VERDICTS = {"nella normale variabilità": "within normal variability",
            "troppo pochi giorni per un confronto": "too few days to compare"}


class ToolInputError(ValueError):
    """Richiesta non valida: il messaggio torna al modello, che può correggersi."""


@dataclass
class Store:
    history: pd.DataFrame
    runs: pd.DataFrame
    today: date
    synthetic: bool = True

    @classmethod
    def demo(cls) -> "Store":
        return cls(synthetic.history(), synthetic.runs(), synthetic.TODAY)

    @classmethod
    def real(cls, history_path: str) -> "Store":
        return cls(pd.read_csv(history_path, dtype={"date": str}), running.load_runs(), date.today(), synthetic=False)


# ---------------------------------------------------------------------------------- periodi
def _iso(t: str) -> tuple[date, date]:
    """'2026-11' o '2026-11-03' -> (inizio, fine)."""
    if m := re.fullmatch(r"(\d{4})-(\d{2})", t):
        return _month(int(m[1]), int(m[2]))
    return date.fromisoformat(t), date.fromisoformat(t)


def parse_period(text: str, today: date, first: date) -> tuple[date, date]:
    """Testo -> (inizio, fine) inclusi, mai oltre oggi. `first` è il primo giorno in archivio, usato da 'all'."""
    t = str(text).strip().lower().replace(" ", "_")
    span = None
    if t == "all":
        span = first, today
    elif t in NAMED:
        span = resolve({"tipo": NAMED[t]}, today)
    elif m := re.fullmatch(r"last_(\d{1,4})_days", t):
        span = resolve({"tipo": "ultimi_giorni", "giorni": int(m[1])}, today) if int(m[1]) else None
    elif t in MONTHS or t in MONTHS_EN:
        month = (MONTHS if t in MONTHS else MONTHS_EN).index(t) + 1
        span = resolve({"tipo": "mese", "mese": month}, today)
    else:
        try:
            a, _, b = t.partition("/")
            span = _iso(a)[0], _iso(b or a)[1]
        except ValueError:
            span = None
    if not span or span[0] > today or span[1] < span[0]:
        raise ToolInputError(PERIOD_HELP)
    return span[0], min(span[1], today)


def _first(store: Store) -> date:
    days = [str(df["date"].min()) for df in (store.history, store.runs) if len(df)]
    return date.fromisoformat(min(days)) if days else store.today


def _groups(start: date, end: date, by: str) -> list[tuple[str, date, date, bool]]:
    """Mesi o settimane (lunedì-domenica) dentro il periodo: (nome, inizio, fine, completo?)."""
    out, d = [], start
    while d <= end:
        if by == "month":
            a, b = _month(d.year, d.month)
            name = f"{d:%Y-%m}"
        else:
            a = d - timedelta(days=d.weekday())
            b = a + timedelta(days=6)
            name = f"week of {a}"
        out.append((name, max(a, start), min(b, end), a >= start and b <= end))
        d = b + timedelta(days=1)
    if len(out) > MAX_GROUPS:
        raise ToolInputError(f"Too many groups ({len(out)}): use a shorter period or group_by month.")
    return out


def _span(start: date, end: date) -> dict:
    return {"from": start.isoformat(), "to": end.isoformat()}


def _fmt(metric: str):
    return FORMAT.get(metric, DEFAULT_FMT)


def _check(metric: str, allowed) -> None:
    if metric not in allowed:
        raise ToolInputError(f"Unknown metric. Use one of: {', '.join(allowed)}.")


# ---------------------------------------------------------------------------------- strumenti
def get_metric(store: Store, metric: str, period: str, group_by: str = "none") -> dict:
    _check(metric, METRICS)
    start, end = parse_period(period, store.today, _first(store))
    fmt = _fmt(metric)[0]
    s = _values(store.history, metric, start, end)
    out = {"metric": metric, "period": _span(start, end), "days_with_data": len(s)}
    if s.empty:
        return {**out, "note": "no data in this period"}
    out |= {"average": fmt(s.mean()), "min": fmt(s.min()), "min_date": str(s.idxmin()),
            "max": fmt(s.max()), "max_date": str(s.idxmax())}
    if group_by != "none":
        rows = []
        for name, a, b, full in _groups(start, end, group_by):
            g = _values(store.history, metric, a, b)
            rows.append((name, float(g.mean()) if len(g) else np.nan, len(g), full))
        valid = [r for r in rows if r[2]]
        out["groups"] = [{"group": n, "average": fmt(v), "days_with_data": k, "complete": full} for n, v, k, full in valid]
        out["highest_group"] = max(valid, key=lambda r: r[1])[0]
        out["lowest_group"] = min(valid, key=lambda r: r[1])[0]
    return out


def compare_periods(store: Store, metric: str, period: str, other_period: str = "previous") -> dict:
    _check(metric, METRICS)
    first = _first(store)
    span = parse_period(period, store.today, first)
    other = previous(*span) if other_period == "previous" else parse_period(other_period, store.today, first)
    if span == other:
        raise ToolInputError("The two periods are the same: choose two different periods.")
    fmt, dfmt = _fmt(metric)
    a, b = (_values(store.history, metric, *p) for p in (span, other))
    out = {"metric": metric, "period": _span(*span), "other_period": _span(*other),
           "days_with_data": len(a), "other_days_with_data": len(b)}
    if a.empty or b.empty:
        return {**out, "note": "no data in at least one period"}
    text, way = verdict(a, b)
    out |= {"average": fmt(a.mean()), "other_average": fmt(b.mean()), "difference": dfmt(a.mean() - b.mean()),
            "result": f"{WAYS[way]} in period than in other_period" if way else VERDICTS[text]}
    if way:
        out["meaning"] = "worse" if (way == "giù") == (METRICS[metric][0] == "low") else "better"
    return out


def _run_totals(w: pd.DataFrame) -> dict:
    t = running._totals(w)
    out = {"runs": t["n"], "distance": running._km(t["km"])}
    if t["n"]:
        out["pace"] = t["pace"]
        if t["avg_hr"]:
            out["average_hr"] = f"{t['avg_hr']:.0f}bpm"
    return out


def get_runs(store: Store, period: str, group_by: str = "none") -> dict:
    start, end = parse_period(period, store.today, _first(store))

    def part(a: date, b: date) -> pd.DataFrame:
        return store.runs[(store.runs["date"] >= str(a)) & (store.runs["date"] <= str(b))]
    w = part(start, end)
    out = {"period": _span(start, end), **_run_totals(w)}
    if w.empty:
        return {**out, "note": "no runs in this period"}
    longest = w.loc[w["km"].astype(float).idxmax()]
    out |= {"longest_run": running._km(float(longest["km"])), "longest_run_date": longest["date"]}
    if group_by != "none":
        rows = [(name, part(a, b), full) for name, a, b, full in _groups(start, end, group_by)]
        out["groups"] = [{"group": n, **_run_totals(g), "complete": full} for n, g, full in rows]
        out["group_with_most_distance"] = max(rows, key=lambda r: r[1]["km"].sum())[0]
        out["group_with_most_runs"] = max(rows, key=lambda r: len(r[1]))[0]
    return out


def get_normal_range(store: Store, metric: str) -> dict:
    _check(metric, RANGE_METRICS)
    r = hrv_range.current(store.history, metric, RANGE_K)
    if not r:
        return {"metric": metric, "note": f"not enough data: {hrv_range.MIN_LONG} valid days are needed"}
    fmt, last = _fmt(metric)[0], date.fromisoformat(r["date"])
    return {"metric": metric, "period": _span(last - timedelta(days=hrv_range.SHORT_DAYS - 1), last),
            "last_7_days_average": fmt(r["short_mean"]),
            "normal_low": fmt(r["low"]), "normal_high": fmt(r["high"]), "normal_range_days": hrv_range.LONG_DAYS,
            "state": {"peggio": "worse than normal", "normale": "normal", "meglio": "better than normal"}[r["state"]]}
