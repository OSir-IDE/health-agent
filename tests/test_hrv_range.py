"""Test della doppia finestra (health_agent/hrv_range.py): storici sintetici, seme fisso, nessun dato reale."""
from datetime import date, timedelta

import numpy as np
import pandas as pd

from health_agent import hrv_range


def make_hist(values, col="hrv_last_night"):
    d0 = date(2026, 1, 1)
    return pd.DataFrame({"date": [str(d0 + timedelta(days=i)) for i in range(len(values))], col: values})


def test_slow_drift_seen_by_band_not_by_daily_z():
    rng = np.random.default_rng(1)
    center = np.r_[np.full(70, 60.0), 60 - 0.2 * np.arange(1, 43)]     # -8 ms in 6 settimane
    df = hrv_range.replay(make_hist(center + rng.normal(0, 3, len(center))))
    assert (df["band_0.5"].tail(7) == "peggio").all()
    assert df["alert_daily"].tail(14).sum() < 7          # il metodo attuale lo vede solo a tratti
    s = hrv_range.summarize(df)
    assert s["bands"][0.5]["only_band"] > s["bands"][0.5]["only_daily"]


def test_stable_period_fewer_alarms_with_band():
    rng = np.random.default_rng(2)
    df = hrv_range.replay(make_hist(60 + rng.normal(0, 3, 150)))
    s = hrv_range.summarize(df)
    assert s["bands"][1.0]["counts"]["peggio"] < s["alert_daily"]


def test_isolated_bad_night_alerts_daily_but_not_wide_band():
    v = np.array([57.0, 63.0] * 50)                       # deterministico: media 60, dev.std ~3
    v[85] = 48                                            # una notte -20%
    row = hrv_range.replay(make_hist(v)).iloc[85]
    assert row["alert_daily"] and row["z_daily"] < -3
    assert row["band_1.0"] == "normale"
    assert -1.0 < row["z_week"] < -0.5                    # ma con ±0.5 la settimana esce già: da misurare


def test_no_band_without_enough_history():
    df = hrv_range.replay(make_hist(60 + np.random.default_rng(3).normal(0, 3, 30)))
    assert df["band_0.5"].isna().all() and df["z_week"].isna().all()
    assert df["z_daily"].notna().any()                    # il metodo attuale resta valutabile
    assert hrv_range.summarize(df)["bands"][0.5]["eval"] == 0


def test_resting_hr_worse_is_high():
    rng = np.random.default_rng(4)
    center = np.r_[np.full(70, 50.0), 50 + 0.15 * np.arange(1, 43)]
    df = hrv_range.replay(make_hist(center + rng.normal(0, 2, len(center)), "resting_hr"), "resting_hr")
    assert (df["band_0.5"].tail(7) == "peggio").all()


def test_missing_values_and_raw_scale():
    v = list(60 + np.random.default_rng(5).normal(0, 3, 90))
    v[80] = None
    v[81] = "n/d"
    hist = make_hist(v)
    df = hrv_range.replay(hist, log=False)
    assert pd.isna(df.loc[80, "z_daily"]) and not df.loc[80, "alert_daily"]
    assert df.loc[81, "band_0.5"] in hrv_range.STATES      # 5 giorni validi su 7 bastano
    assert 55 < df.loc[89, "long_mean"] < 65


def test_episodes_groups_consecutive_days():
    df = make_hist([0] * 6)
    eps = hrv_range.episodes(df, pd.Series([True, True, False, True, False, True]))
    assert [e["days"] for e in eps] == [2, 1, 1]
    assert eps[0]["start"] == "2026-01-01" and eps[-1]["end"] == "2026-01-06"


# --- integrazione nel report ---------------------------------------------------
from health_agent.nodes import analysis, notifier, recommendation   # noqa: E402


def _report_state(tmp_path, n_days, drift=True):
    rng = np.random.default_rng(1)
    hrv = np.full(n_days, 60.0)
    if drift:
        hrv[-42:] -= 0.2 * np.arange(1, 43)
    hist = make_hist((hrv + rng.normal(0, 3, n_days)).round())
    hist["resting_hr"] = (50 + rng.normal(0, 2, n_days)).round()
    hist["sleep_hours"] = 7.5
    path = tmp_path / "history.csv"
    hist.to_csv(path, index=False)
    today = hist.iloc[-1].to_dict()
    state = {"history_path": str(path), "daily_record": today, "run_date": today["date"]}
    state.update(analysis.analysis_node(state))
    return state


def test_report_flags_slow_hrv_drop(tmp_path):
    state = _report_state(tmp_path, 112)
    assert state["ranges"]["hrv_last_night"]["state"] == "peggio"
    assert state["ranges"]["resting_hr"]["state"] != "peggio"
    ins = [i for i in state["insights"] if i["type"] == "range"]
    assert [i["metric"] for i in ins] == ["hrv_last_night"]
    assert "sotto il tuo normale degli ultimi 60 giorni" in ins[0]["description"]

    recs = recommendation.rule_recommendations(state)
    assert recommendation.RANGE["hrv_last_night"] in recs
    assert recommendation.TREND["hrv_last_night"] not in recs         # niente doppione con la tendenza
    assert "📉 HRV: media degli ultimi 7 giorni" in notifier.build_message({**state, "recommendations": recs})


def test_report_without_enough_history_shows_no_range(tmp_path):
    state = _report_state(tmp_path, 30, drift=False)
    assert state["ranges"] == {}
    assert not any(i["type"] == "range" for i in state["insights"])


def test_report_stable_history_no_range_alert(tmp_path):
    state = _report_state(tmp_path, 112, drift=False)
    assert set(state["ranges"]) == {"hrv_last_night", "resting_hr"}
    assert not any(i["type"] == "range" for i in state["insights"])
