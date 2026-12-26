"""Three synthetic histories never used while developing the agent (development used seed 7)."""
from datetime import date

from health_agent import synthetic
from health_agent.tools import Store

TODAY = synthetic.TODAY
SCENARIOS = {
    "A": dict(seed=101, peak=7, per_week={5: 3, 7: 4}, hard=(date(2026, 9, 7), date(2026, 9, 13))),
    "B": dict(seed=202, peak=9, per_week={8: 3, 9: 4}, hard=(date(2026, 6, 15), date(2026, 6, 21))),
    "C": dict(seed=303, peak=5, per_week={5: 4, 10: 3}, hard=(date(2026, 11, 9), date(2026, 11, 15))),
}


def store(name: str) -> Store:
    s = SCENARIOS[name]
    return Store(synthetic.history(s["seed"], s["peak"], s["hard"]), synthetic.runs(s["seed"], s["per_week"], s["hard"]), TODAY)
