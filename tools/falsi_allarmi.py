"""Quanti avvisi sono falsi? Regola attuale e quattro alternative, rigiocate sul tuo storico. Non tocca il report.

Esegui:  .venv\\Scripts\\python tools/falsi_allarmi.py [--periodi 2026-11-03:2026-11-10,2026-12-01]

Con --periodi indichi i giorni che ricordi come difficili (malattia, viaggi, stress): scrivili PRIMA di guardare
il risultato, altrimenti la memoria si adatta agli avvisi. Le regole sono descritte in health_agent/alert_rules.py.
"""
import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import numpy as np                                     # noqa: E402
import pandas as pd                                    # noqa: E402
from dotenv import load_dotenv                         # noqa: E402

from health_agent import alert_rules as ar             # noqa: E402
from health_agent.hrv_range import MIN_LONG, episodes  # noqa: E402

NAMES = {"attuale": "attuale (7 gg, soglia 1)", "60gg_1.5": "60 gg, soglia 1,5", "60gg_2": "60 gg, soglia 2",
         "concordi": "2 segnali concordi", "combinata": "soglia 2 o 2 concordi"}


def _table(head: list[str], rows: list[list[str]]) -> None:
    print(f"  {'regola':<26}" + "".join(f"{h:>16}" for h in head))
    for name, *cells in rows:
        print(f"  {name:<26}" + "".join(f"{c:>16}" for c in cells))


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--periodi", type=ar.parse_periods, default=[], help="giorni difficili: inizio:fine,inizio:fine")
    p.add_argument("--storico", help="file storico da usare al posto di HISTORY_PATH (es. uno inventato)")
    p.add_argument("--rimescolamenti", type=int, default=300)
    a = p.parse_args()
    if a.rimescolamenti < 1:
        p.error("--rimescolamenti deve essere almeno 1")

    load_dotenv(override=True)
    path = Path(a.storico or os.getenv("HISTORY_PATH", "data/history.csv"))
    if not path.exists():
        sys.exit(f"Storico non trovato: {path}")
    hist = pd.read_csv(path, dtype={"date": str}).sort_values("date").reset_index(drop=True)
    x = ar.values(hist)
    r = ar.replay(x)
    r["date"] = hist["date"]
    ok = r["ok"]
    if not ok.any():
        sys.exit(f"Nessun giorno valutabile: servono almeno {MIN_LONG} giorni validi prima del giorno da giudicare.")
    days = r[ok]
    print(f"{len(hist)} giorni nello storico, {len(days)} valutabili da tutte le regole "
          f"(dal {days['date'].iat[0]} al {days['date'].iat[-1]}).")
    if len(days) < 60:
        print("Meno di 60 giorni valutabili: prendi le percentuali come indicative.")

    sim = ar.simulate(x, a.rimescolamenti)
    lo, hi = np.percentile(sim["caso"], [2.5, 97.5], axis=0)
    print("\n1) GIORNI CON ALMENO UN AVVISO\n"
          "   'per caso' = stessi giorni in ordine casuale: lì ogni avviso è falso. Se il valore vero sta\n"
          "   dentro l'intervallo, gli avvisi non si distinguono dal caso.")
    _table(["sul tuo storico", "per caso", "intervallo 95%"],
           [[NAMES[k], f"{days[k].mean():.0%} ({int(days[k].sum())})", f"{sim['caso'][:, i].mean():.0%}",
             f"{lo[i]:.0%}-{hi[i]:.0%}"] for i, k in enumerate(ar.RULES)])

    print("\n2) QUANTI PROBLEMI VERI PERDEREBBE\n"
          "   Episodio inventato di 3 giorni (peggioramento di 1,5 dev.std) dentro giorni rimescolati:\n"
          "   quante volte arriva almeno un avviso. Conta la distanza da 'nessun calo'.")
    _table(["nessun calo", "cala tutto", "cala solo HRV"],
           [[NAMES[k]] + [f"{sim[c][:, i].mean():.0%}" for c in ("nessun_calo", "calo_ampio", "calo_hrv")]
            for i, k in enumerate(ar.RULES)])

    if a.periodi:
        hard = ar.in_periods(days["date"], a.periodi)
        print(f"\n3) I TUOI PERIODI DIFFICILI ({int(hard.sum())} giorni valutabili dentro, {int((~hard).sum())} fuori)")
        if hard.any() and not hard.all():
            _table(["avvisi dentro", "avvisi fuori"],
                   [[NAMES[k], f"{days.loc[hard, k].mean():.0%}", f"{days.loc[~hard, k].mean():.0%}"] for k in ar.RULES])
        else:
            print("  Confronto impossibile: servono giorni valutabili sia dentro sia fuori dai periodi.")

    print("\nPERIODI SEGNALATI (ultimi 10 per regola)")
    for k in ar.RULES:
        eps = episodes(r, r[k] & ok)
        text = ", ".join(e["start"] + (f" a {e['end']}" if e["days"] > 1 else "") for e in eps[-10:])
        print(f"  {NAMES[k]}: {text or 'nessuno'}")

    print("\nLimiti: i giorni vicini si somigliano, quindi il confronto col caso è approssimato; le regole sono state\n"
          "scelte prima di vedere questi dati, ma se ne scegli una da qui va ricontrollata sui mesi successivi.")


if __name__ == "__main__":
    main()
