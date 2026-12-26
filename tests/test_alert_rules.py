"""Test del confronto fra regole d'avviso: storici inventati, seme fisso, nessun dato reale."""
import numpy as np
import pandas as pd
import pytest

from health_agent import alert_rules as ar
from health_agent import hrv_range

SPEC = {"sleep_hours": (7.8, .7), "sleep_score": (80, 7), "hrv_last_night": (60, 6), "resting_hr": (52, 2),
        "body_battery_at_wake": (75, 10), "stress_avg": (30, 6), "steps": (9000, 2500)}


def make_hist(n=150, seed=0):
    rng = np.random.default_rng(seed)
    h = pd.DataFrame({m: rng.normal(mu, s, n) for m, (mu, s) in SPEC.items()})
    h["date"] = pd.date_range("2026-01-01", periods=n).strftime("%Y-%m-%d")
    return h


def test_current_rule_matches_the_bot():
    """La regola 'attuale' coincide, metrica per metrica, con quella già verificata in hrv_range.replay."""
    h = make_hist()
    h.loc[[20, 21, 70], "hrv_last_night"] = np.nan
    expected = np.logical_or.reduce([hrv_range.replay(h, m)["alert_daily"].astype(bool) for m in SPEC])
    assert list(ar.replay(ar.values(h))["attuale"]) == list(expected)


def test_agreement_needs_two_recovery_signals():
    h = make_hist()
    calm = {m: mu for m, (mu, _) in SPEC.items()}
    for col, v in calm.items():
        h.loc[[100, 110, 120], col] = v
    h.loc[100, "hrv_last_night"] = 35                                   # un solo segnale, forte
    h.loc[110, ["hrv_last_night", "resting_hr"]] = [51, 55]             # due segnali moderati (circa 1,5 dev.std)
    h.loc[120, ["body_battery_at_wake", "stress_avg", "steps"]] = [30, 60, 0]   # non sono segnali di recupero
    r = ar.replay(ar.values(h))
    assert list(r.loc[[100, 110, 120], "concordi"]) == [False, True, False]
    assert r.loc[100, "60gg_2"] and r.loc[[100, 110], "combinata"].all()


def test_short_history_is_not_evaluable():
    x = ar.values(make_hist(30))
    assert not ar.replay(x)["ok"].any()
    assert len(ar.simulate(x, 3)["caso"]) == 0


def test_simulation_on_pure_noise_and_injected_dip():
    s = ar.simulate(ar.values(make_hist()), 60)
    noise = dict(zip(ar.RULES, s["caso"].mean(axis=0)))
    assert noise["attuale"] > 0.6 and noise["60gg_2"] < 0.3 and noise["concordi"] < 0.25
    assert (s["calo_ampio"].mean(axis=0) >= s["nessun_calo"].mean(axis=0)).all()


def test_periods():
    ps = ar.parse_periods("2026-01-03:2026-01-05, 2026-01-09")
    assert ps == [("2026-01-03", "2026-01-05"), ("2026-01-09", "2026-01-09")]
    assert int(ar.in_periods(make_hist(20)["date"], ps).sum()) == 4
    with pytest.raises(ValueError):
        ar.parse_periods("2026-01-05:2026-01-03")
