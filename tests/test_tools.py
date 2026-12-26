"""Strumenti dell'agente su dati inventati: periodi, calcoli e confronti. Nessun LLM."""
from datetime import date

import pandas as pd
import pytest

from health_agent import synthetic, tools as t

TODAY, FIRST = date(2026, 12, 20), date(2026, 4, 25)


@pytest.fixture(scope="module")
def store():
    return t.Store.demo()


@pytest.mark.parametrize("text, start, end", [
    ("today", "2026-12-20", "2026-12-20"), ("yesterday", "2026-12-19", "2026-12-19"),
    ("last_14_days", "2026-12-07", "2026-12-20"), ("this_week", "2026-12-14", "2026-12-20"),
    ("last_week", "2026-12-07", "2026-12-13"), ("this month", "2026-12-01", "2026-12-20"),
    ("last_month", "2026-11-01", "2026-11-30"), ("all", "2026-04-25", "2026-12-20"),
    ("November", "2026-11-01", "2026-11-30"), ("ottobre", "2026-10-01", "2026-10-31"),
    ("2026-11", "2026-11-01", "2026-11-30"), ("2026-12", "2026-12-01", "2026-12-20"),
    ("2026-11-03", "2026-11-03", "2026-11-03"), ("2026-11-28/2026-12-03", "2026-11-28", "2026-12-03"),
    ("2026-06/2026-07", "2026-06-01", "2026-07-31"),
])
def test_periods(text, start, end):
    assert t.parse_period(text, TODAY, FIRST) == (date.fromisoformat(start), date.fromisoformat(end))


@pytest.mark.parametrize("text", ["", "boh", "2027-01", "2026-13", "2026-02-30", "2026-11-10/2026-11-03", "last_0_days"])
def test_bad_periods_explain_the_format(text):
    with pytest.raises(t.ToolInputError, match="last_14_days"):
        t.parse_period(text, TODAY, FIRST)


def test_synthetic_data_is_reproducible_and_never_in_the_future():
    pd.testing.assert_frame_equal(synthetic.history(), synthetic.history())
    pd.testing.assert_frame_equal(synthetic.runs(), synthetic.runs())
    assert synthetic.history()["date"].max() == synthetic.TODAY.isoformat()
    assert synthetic.runs()["date"].max() <= synthetic.TODAY.isoformat()


def test_metric_matches_a_direct_computation(store):
    h = store.history[store.history["date"].str.startswith("2026-11")]
    out = t.get_metric(store, "hrv_last_night", "november")
    assert out["average"] == f"{h['hrv_last_night'].mean():.0f}ms"
    assert out["days_with_data"] == h["hrv_last_night"].count()


def test_steps_belong_to_the_day_before(store):
    row = store.history[store.history["date"] == "2026-11-04"].iloc[0]
    assert t.get_metric(store, "steps", "2026-11-03")["average"] == f"{row['steps']:,.0f}".replace(",", ".")


def test_groups_mark_partial_months_and_pick_the_extremes(store):
    out = t.get_runs(store, "all", "month")
    km = store.runs.groupby(store.runs["date"].str[:7])["km"].sum()
    assert out["group_with_most_distance"] == km.idxmax() == "2026-11"
    assert {g["group"]: g["complete"] for g in out["groups"]}["2026-12"] is False
    hrv = t.get_metric(store, "hrv_last_night", "all", "month")
    assert (hrv["highest_group"], hrv["lowest_group"]) == ("2026-11", "2026-10")
    assert t.get_runs(store, "2026-11-28/2026-12-08", "week")["groups"][0]["group"] == "week of 2026-11-23"


def test_comparison_says_when_there_is_no_real_difference(store):
    real = t.compare_periods(store, "hrv_last_night", "november", "october")
    assert real["result"].startswith("higher") and real["meaning"] == "better"
    hard = t.compare_periods(store, "resting_hr", "2026-10-12/2026-10-18", "september")
    assert hard["result"].startswith("higher") and hard["meaning"] == "worse"
    flat = t.compare_periods(store, "steps", "june", "july")
    assert flat["result"] == "within normal variability" and "meaning" not in flat


def test_missing_data_and_bad_requests(store):
    assert "note" in t.get_metric(store, "sleep_hours", "2025-01")
    assert "note" in t.get_runs(store, "2025-01")
    empty = t.Store(store.history.head(20), store.runs, TODAY)
    assert "not enough data" in t.get_normal_range(empty, "resting_hr")["note"]
    with pytest.raises(t.ToolInputError, match="Unknown metric"):
        t.get_metric(store, "peso", "all")
    with pytest.raises(t.ToolInputError, match="same"):
        t.compare_periods(store, "steps", "november", "2026-11")
    normal = t.get_normal_range(store, "resting_hr")
    assert normal["state"] == "normal" and normal["period"] == {"from": "2026-12-14", "to": "2026-12-20"}
