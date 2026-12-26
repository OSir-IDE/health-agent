"""Doppia finestra contro z-score giornaliero, rigiocati sul tuo storico. Non tocca il report.

Esegui:  .venv\\Scripts\\python tools/hrv_doppia_finestra.py [--metrica hrv_last_night] [--lunga 60]
                                                           [--no-log] [--csv data/hrv_doppia_finestra.csv]

Stampa quanti allarmi dà ciascun metodo, dove sono in disaccordo e i periodi segnalati, da confrontare con
quello che ricordi (malattie, settimane pesanti, viaggi). Metriche utili: hrv_last_night, resting_hr.
"""
import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pandas as pd                                    # noqa: E402
from dotenv import load_dotenv                         # noqa: E402

from health_agent import hrv_range                     # noqa: E402
from health_agent.nodes.analysis import METRICS        # noqa: E402


def _fmt_eps(eps: list[dict], limit: int = 15) -> str:
    if not eps:
        return "    nessuno"
    lines = [f"    {e['start']} → {e['end']}  ({e['days']} {'giorno' if e['days'] == 1 else 'giorni'})"
             for e in sorted(eps, key=lambda e: e["start"])[-limit:]]
    if len(eps) > limit:
        lines.insert(0, f"    … {len(eps) - limit} più vecchi non mostrati")
    return "\n".join(lines)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--metrica", default="hrv_last_night", choices=sorted(METRICS))
    p.add_argument("--breve", type=int, default=hrv_range.SHORT_DAYS)
    p.add_argument("--lunga", type=int, default=hrv_range.LONG_DAYS)
    p.add_argument("--no-log", action="store_true", help="fascia sui valori grezzi invece che sul logaritmo")
    p.add_argument("--storico", help="file storico da usare al posto di HISTORY_PATH (es. uno sintetico)")
    p.add_argument("--csv", help="salva il dettaglio giorno per giorno (mettilo in data/: contiene dati di salute)")
    a = p.parse_args()

    load_dotenv(override=True)
    path = Path(a.storico or os.getenv("HISTORY_PATH", "data/history.csv"))
    if not path.exists():
        sys.exit(f"Storico non trovato: {path}")
    hist = pd.read_csv(path, dtype={"date": str})
    min_long = max(10, round(a.lunga * 2 / 3))
    df = hrv_range.replay(hist, a.metrica, short=a.breve, long=a.lunga, log=not a.no_log, min_long=min_long)
    s = hrv_range.summarize(df)
    label = METRICS[a.metrica][1]

    valid = df["value"].notna()
    print(f"{label} ({a.metrica}): {len(df)} righe, {int(valid.sum())} con valore, "
          f"dal {df['date'].iat[0]} al {df['date'].iat[-1]}")
    print(f"Finestre: breve {a.breve} giorni, lunga {a.lunga} (fascia solo con ≥{min_long} giorni validi), "
          f"scala {'grezza' if a.no_log else 'logaritmica'}.\n")

    print("METODO ATTUALE (z-score del giorno contro i 7 precedenti)")
    print(f"  giorni valutabili {s['eval_daily']}, allarmi {s['alert_daily']}"
          + (f" ({s['alert_daily'] / s['eval_daily']:.0%})" if s["eval_daily"] else ""))
    print("  periodi di allarme (più recenti):")
    print(_fmt_eps(s["daily_episodes"]))

    for k, b in s["bands"].items():
        print(f"\nDOPPIA FINESTRA, fascia ±{k} dev.std")
        if not b["eval"]:
            print(f"  nessun giorno valutabile: servono almeno {min_long} giorni validi prima della finestra breve.")
            continue
        c = b["counts"]
        print(f"  giorni valutabili {b['eval']}: peggio {c['peggio']} ({c['peggio'] / b['eval']:.0%}), "
              f"normale {c['normale']}, meglio {c['meglio']}")
        if b["both_eval"]:
            print(f"  sui {b['both_eval']} giorni valutabili da entrambi:")
            print(f"    allarme in entrambi                 {b['both']:>4}")
            print(f"    solo z giornaliero (notte isolata?) {b['only_daily']:>4}")
            print(f"    solo fascia (calo lento?)           {b['only_band']:>4}")
            print(f"    nessuno dei due                     {b['neither']:>4}")
        print("  periodi fuori dalla fascia nel verso peggiore (più recenti):")
        print(_fmt_eps(b["episodes"]))

    last = df[df["z_week"].notna()].tail(1)
    if not last.empty:
        r = last.iloc[0]
        cv = f", CV 7gg {r['cv_short']:.1f}%" if pd.notna(r["cv_short"]) else ""
        print(f"\nUltimo giorno valutabile {r['date']}: media 7gg {r['short_mean']:.1f}, "
              f"fascia ±{min(s['bands'])} {r['long_low']:.1f}–{r['long_high']:.1f} "
              f"(media {a.lunga}gg {r['long_mean']:.1f}){cv}")

    if a.csv:
        out = Path(a.csv)
        out.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(out, index=False)
        print(f"\nDettaglio salvato in {out}")


if __name__ == "__main__":
    main()
