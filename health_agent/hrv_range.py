"""Doppia finestra per le metriche notturne: media breve contro fascia normale lunga.

Usata dal report tramite current() (nodes/analysis.py, fascia ±1 misurata sui dati reali a dicembre 2026)
e dallo strumento di misura tools/hrv_doppia_finestra.py tramite replay()/summarize(). Rigioca lo storico giorno per giorno e confronta due metodi:

  - attuale: z-score del singolo giorno contro i 7 giorni precedenti, come in nodes/analysis.py
    (allarme se nel verso peggiore oltre Z_ALERT);
  - doppia finestra (Plews/Altini): media degli ultimi 7 giorni (oggi compreso) contro una fascia
    normale = media ± k·dev.std dei 60 giorni precedenti, di default su scala logaritmica.

Le finestre contano righe dello storico (un giorno per riga), come fa analysis.py.
Il CV (coefficiente di variazione) è calcolato sui valori grezzi della finestra breve.
"""
import numpy as np
import pandas as pd

from .nodes.analysis import BASELINE_DAYS, METRICS, MIN_VALID, Z_ALERT

SHORT_DAYS = 7
LONG_DAYS = 60
MIN_SHORT = 5     # giorni validi minimi nella finestra breve
MIN_LONG = 40     # giorni validi minimi nella finestra lunga: sotto, nessuna fascia (meglio nessun numero)
BAND_KS = (0.5, 1.0)
STATES = ("peggio", "normale", "meglio")


def _numeric(hist: pd.DataFrame, col: str) -> pd.Series:
    if col not in hist:
        return pd.Series(np.nan, index=hist.index, dtype=float)
    return pd.to_numeric(hist[col], errors="coerce").astype(float)


def replay(hist: pd.DataFrame, col: str = "hrv_last_night", short: int = SHORT_DAYS, long: int = LONG_DAYS,
           ks=BAND_KS, log: bool = True, min_short: int = MIN_SHORT, min_long: int = MIN_LONG) -> pd.DataFrame:
    """Una riga per giorno dello storico con i due metodi affiancati.

    Colonne: date, value, z_daily, alert_daily, short_mean, long_mean, long_low/long_high (fascia con k
    più stretto, in unità originali), z_week (scarto della media breve in dev.std della lunga, orientato
    come la metrica), cv_short (%), band_<k> (peggio/normale/meglio, None se non valutabile).
    """
    worse = METRICS[col][0] if col in METRICS else "low"
    sign = 1.0 if worse == "low" else -1.0          # good > 0 = meglio
    hist = hist.sort_values("date").reset_index(drop=True)
    raw = _numeric(hist, col)
    x = np.log(raw.where(raw > 0)) if log else raw
    back = np.exp if log else (lambda v: v)
    k_min = min(ks)

    rows = []
    for i in range(len(hist)):
        r = {"date": hist.at[i, "date"], "value": raw.iat[i], "z_daily": None, "alert_daily": False,
             "short_mean": None, "long_mean": None, "long_low": None, "long_high": None,
             "z_week": None, "cv_short": None, **{f"band_{k}": None for k in ks}}

        # Metodo attuale (stessa logica di analysis_node)
        today = raw.iat[i]
        base = raw.iloc[max(0, i - BASELINE_DAYS):i].dropna()
        if pd.notna(today) and len(base) >= MIN_VALID and base.std():
            z = float((today - base.mean()) / base.std())
            r["z_daily"] = z
            r["alert_daily"] = sign * z <= -Z_ALERT

        # Doppia finestra
        sw = x.iloc[max(0, i - short + 1):i + 1].dropna()
        lw = x.iloc[max(0, i - long):i].dropna()
        raw_sw = raw.iloc[max(0, i - short + 1):i + 1].dropna()
        if len(raw_sw) >= min_short and raw_sw.mean():
            r["cv_short"] = float(raw_sw.std() / raw_sw.mean() * 100)
        if len(sw) >= min_short and len(lw) >= min_long and lw.std():
            m, s, sm = lw.mean(), lw.std(), sw.mean()
            good = sign * (sm - m) / s
            r.update(short_mean=float(back(sm)), long_mean=float(back(m)),
                     long_low=float(back(m - k_min * s)), long_high=float(back(m + k_min * s)),
                     z_week=float(good))
            for k in ks:
                r[f"band_{k}"] = "peggio" if good < -k else "meglio" if good > k else "normale"
        rows.append(r)
    return pd.DataFrame(rows)


def current(hist: pd.DataFrame, col: str, k: float, short: int = SHORT_DAYS, long: int = LONG_DAYS,
            log: bool = True) -> dict | None:
    """Stato della doppia finestra per l'ultimo giorno dello storico, o None se non valutabile.

    Ritorna state (peggio/normale/meglio), short_mean, low/high (fascia ±k), long_mean, cv_short.
    """
    if hist.empty:
        return None
    tail = hist.sort_values("date").tail(long + short)
    last = replay(tail, col, short=short, long=long, ks=(k,), log=log).iloc[-1]
    if last[f"band_{k}"] is None or pd.isna(last[f"band_{k}"]):
        return None
    return {"date": last["date"], "state": last[f"band_{k}"], "short_mean": last["short_mean"],
            "low": last["long_low"], "high": last["long_high"], "long_mean": last["long_mean"],
            "cv_short": None if pd.isna(last["cv_short"]) else last["cv_short"]}


def episodes(df: pd.DataFrame, mask: pd.Series) -> list[dict]:
    """Tratti di giorni consecutivi (righe) in cui mask è vero: inizio, fine, durata."""
    out, start = [], None
    flags = list(mask.fillna(False).astype(bool))
    for i, f in enumerate(flags + [False]):
        if f and start is None:
            start = i
        elif not f and start is not None:
            out.append({"start": df["date"].iat[start], "end": df["date"].iat[i - 1], "days": i - start})
            start = None
    return out


def summarize(df: pd.DataFrame, ks=BAND_KS) -> dict:
    """Conteggi per confrontare i metodi sui giorni in cui entrambi sono valutabili."""
    daily_ok = df["z_daily"].notna()
    out = {"days": len(df), "eval_daily": int(daily_ok.sum()),
           "alert_daily": int(df["alert_daily"].sum()), "bands": {}}
    for k in ks:
        col = f"band_{k}"
        band_ok = df[col].notna()
        both = daily_ok & band_ok
        worse = df[col] == "peggio"
        a = df["alert_daily"]
        out["bands"][k] = {
            "eval": int(band_ok.sum()),
            "counts": {s: int((df[col] == s).sum()) for s in STATES},
            "both_eval": int(both.sum()),
            "both": int((both & a & worse).sum()),
            "only_daily": int((both & a & ~worse).sum()),    # notte isolata?
            "only_band": int((both & ~a & worse).sum()),     # calo lento che il metodo attuale non vede?
            "neither": int((both & ~a & ~worse).sum()),
            "episodes": episodes(df, worse),
        }
    out["daily_episodes"] = episodes(df, df["alert_daily"])
    return out
