"""Regole d'avviso a confronto, rigiocate sullo storico. Usata solo da tools/falsi_allarmi.py: non tocca il report.

Regole (z orientato: negativo = peggio del solito):
  attuale     almeno una delle 7 metriche oltre 1 dev.std, contro i 7 giorni prima (come analysis_node)
  60gg_1.5    come sopra, ma contro i 60 giorni prima e oltre 1,5 dev.std
  60gg_2      idem, oltre 2 dev.std
  concordi    almeno 2 segnali di recupero su 3 (sonno, HRV, FC a riposo) oltre 1 dev.std sui 60 giorni
  combinata   60gg_2 oppure concordi

In 'concordi' non votano Body Battery e stress (Garmin li ricava anche da HRV e battito: conterebbero due volte
lo stesso segnale) né i passi (dicono quanto ti sei mosso, non come hai recuperato).
"""
import numpy as np
import pandas as pd

from .hrv_range import LONG_DAYS, MIN_LONG
from .nodes.analysis import BASELINE_DAYS, METRICS, MIN_VALID, Z_ALERT

RULES = ("attuale", "60gg_1.5", "60gg_2", "concordi", "combinata")
SIGNALS = {"sonno": ["sleep_hours", "sleep_score"], "HRV": ["hrv_last_night"], "FC riposo": ["resting_hr"]}
CORE = ["sleep_hours", "hrv_last_night", "resting_hr"]
SIGN = pd.Series({m: 1.0 if v[0] == "low" else -1.0 for m, v in METRICS.items()})
DIP_DAYS = 3


def values(hist: pd.DataFrame) -> pd.DataFrame:
    """Le 7 metriche in ordine di data, orientate (più alto = meglio)."""
    hist = hist.sort_values("date").reset_index(drop=True)
    x = pd.DataFrame({m: pd.to_numeric(hist[m], errors="coerce") if m in hist else np.nan for m in METRICS},
                     index=hist.index, dtype=float)
    return x * SIGN


def _z(x: pd.DataFrame, days: int, min_valid: int) -> pd.DataFrame:
    past = x.shift(1).rolling(days, min_periods=min_valid)
    std = past.std()
    return (x - past.mean()) / std.where(std > 1e-9)


def replay(x: pd.DataFrame) -> pd.DataFrame:
    """Una riga per giorno: una colonna vero/falso per regola, più 'ok' (giorno valutabile da tutte le regole)."""
    z7, z60 = _z(x, BASELINE_DAYS, MIN_VALID), _z(x, LONG_DAYS, MIN_LONG)
    votes = sum((z60[cols] <= -1).any(axis=1).astype(int) for cols in SIGNALS.values())
    out = pd.DataFrame({"attuale": (z7 <= -Z_ALERT).any(axis=1),
                        "60gg_1.5": (z60 <= -1.5).any(axis=1),
                        "60gg_2": (z60 <= -2).any(axis=1),
                        "concordi": votes >= 2})
    out["combinata"] = out["60gg_2"] | out["concordi"]
    out["ok"] = z7[CORE].notna().all(axis=1) & z60[CORE].notna().all(axis=1)
    return out


def _rates(r: pd.DataFrame) -> np.ndarray:
    return r.loc[r["ok"], list(RULES)].mean().to_numpy(float)


def simulate(x: pd.DataFrame, n: int = 300, dip: float = 1.5, seed: int = 0) -> dict[str, np.ndarray]:
    """Che cosa farebbero le regole su giorni rimescolati a caso (stessi valori, nessun periodo vero).

    Ritorna, una riga per rimescolamento e una colonna per regola:
      caso         quota di giorni con avviso: sono tutti falsi, perché l'ordine è casuale
      calo_ampio   episodio inventato di 3 giorni (HRV, FC a riposo e sonno peggiorano di `dip` dev.std): visto?
      calo_hrv     lo stesso, ma cala solo l'HRV
      nessun_calo  gli stessi 3 giorni senza episodio: quante volte la regola avvisa comunque
    """
    rng = np.random.default_rng(seed)
    sd = x.std()
    wide = [c for cols in SIGNALS.values() for c in cols]
    out = {k: [] for k in ("caso", "nessun_calo", "calo_ampio", "calo_hrv")}
    for _ in range(n):
        s = x.iloc[rng.permutation(len(x))].reset_index(drop=True)
        r = replay(s)
        ok = np.flatnonzero(r["ok"])
        if not len(ok):
            continue
        out["caso"].append(_rates(r))
        start = min(int(rng.choice(ok)), len(s) - DIP_DAYS)
        rows = list(range(start, start + DIP_DAYS))
        out["nessun_calo"].append(r.loc[rows, list(RULES)].any().to_numpy(float))
        for key, cols in (("calo_ampio", wide), ("calo_hrv", ["hrv_last_night"])):
            d = s.copy()
            d.loc[rows, cols] = d.loc[rows, cols] - dip * sd[cols]
            out[key].append(replay(d).loc[rows, list(RULES)].any().to_numpy(float))
    return {k: np.array(v) for k, v in out.items()}


def parse_periods(text: str) -> list[tuple[str, str]]:
    """'2026-11-03:2026-11-10,2026-12-01' -> [(inizio, fine), ...]"""
    out = []
    for part in filter(None, (p.strip() for p in text.split(","))):
        a, _, b = part.partition(":")
        a, b = (str(pd.Timestamp(v).date()) for v in (a, b or a))
        if b < a:
            raise ValueError(f"periodo al contrario: {part}")
        out.append((a, b))
    return out


def in_periods(dates: pd.Series, periods: list[tuple[str, str]]) -> pd.Series:
    mask = pd.Series(False, index=dates.index)
    for a, b in periods:
        mask |= dates.between(a, b)
    return mask
