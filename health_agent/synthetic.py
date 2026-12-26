"""Dati Garmin inventati, sempre uguali a parità di seme: servono a provare e valutare l'agente senza dati veri.

I valori non sono presi da nessuna persona. Dentro ci sono andamenti noti (più corsa a novembre, una settimana
difficile a ottobre) e qualche giorno mancante, così le risposte giuste si possono calcolare.
"""
from datetime import date, timedelta

import numpy as np
import pandas as pd

from .running import COLUMNS

TODAY = date(2026, 12, 20)                          # domenica: "oggi" per i dati inventati
DAYS = 240
SEED = 7
RUNS_PER_WEEK = {9: 3, 10: 2, 11: 4, 12: 3}         # negli altri mesi 2
HARD_WEEK = (date(2026, 10, 12), date(2026, 10, 18))


def history(seed: int = SEED, peak: int = 11, hard_week: tuple[date, date] = HARD_WEEK) -> pd.DataFrame:
    """Stesse colonne di data/history.csv: una riga per mattina (stress e passi sono del giorno prima).

    peak: mese con HRV più alto e battito più basso; hard_week: settimana difficile.
    """
    rng = np.random.default_rng(seed)
    rows = []
    for i in range(DAYS):
        d = TODAY - timedelta(days=DAYS - 1 - i)
        hard = hard_week[0] <= d <= hard_week[1]
        rows.append({
            "date": d.isoformat(),
            "sleep_hours": round(7.3 + 0.4 * (d.weekday() >= 5) - 1.2 * hard + rng.normal(0, 0.55), 2),
            "sleep_score": round(77 - 14 * hard + rng.normal(0, 6)),
            "hrv_last_night": round(58 + 4 * (d.month == peak) - 12 * hard + rng.normal(0, 4)),
            "resting_hr": round(56 - 2 * (d.month == peak) + 5 * hard + rng.normal(0, 1.5)),
            "body_battery_at_wake": round(min(100, 78 - 20 * hard + rng.normal(0, 8))),
            "stress_avg": round(31 + 12 * hard + rng.normal(0, 4)),
            "steps": round(max(1500, 9000 + rng.normal(0, 2200))),
        })
    df = pd.DataFrame(rows)
    missing = rng.choice(DAYS - 7, size=9, replace=False)          # orologio non indossato
    df.loc[missing, df.columns[1:]] = np.nan
    return df


def runs(seed: int = SEED, per_week: dict[int, int] = RUNS_PER_WEEK,
         hard_week: tuple[date, date] = HARD_WEEK) -> pd.DataFrame:
    """Stesse colonne di data/runs.csv. per_week: uscite a settimana per mese (se manca, 2)."""
    rng = np.random.default_rng(seed + 1)
    rows, start = [], TODAY - timedelta(days=DAYS - 1)
    monday = start - timedelta(days=start.weekday())
    while monday <= TODAY:
        if not hard_week[0] <= monday <= hard_week[1]:
            n = per_week.get(monday.month, 2)
            for wd in sorted(rng.choice(7, size=n, replace=False)):
                d = monday + timedelta(days=int(wd))
                if not start <= d <= TODAY:
                    continue
                km = round(float(rng.uniform(5, 9) + (4 if wd == 6 else 0)), 2)
                hr = round(float(rng.normal(150, 7)))
                rows.append({"activity_id": 1000 + len(rows), "date": d.isoformat(), "name": "Corsa inventata",
                             "type": "running", "km": km, "minutes": round(km * float(rng.normal(5.7, 0.2)), 1),
                             "avg_hr": hr, "max_hr": hr + 18, "elev_gain": round(float(rng.uniform(10, 90)))})
        monday += timedelta(days=7)
    return pd.DataFrame(rows).reindex(columns=COLUMNS)
