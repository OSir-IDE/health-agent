"""Ascolto continuo del bot: risponde su Telegram a comandi e domande finché resta aperto.

  python listen.py --prova       # prova da terminale: legge i dati, non contatta Telegram
  python listen.py               # ascolto vero (Ctrl+C per fermarlo)
"""
import argparse
import os
import sys
import time

from dotenv import load_dotenv

if __name__ == "__main__":
    for stream in (sys.stdout, sys.stdin):
        if stream and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    load_dotenv(override=True)
    # registro separato: due processi che riscrivono lo stesso file si perderebbero delle righe
    os.environ["RUN_LOG_PATH"] = os.getenv("LISTEN_LOG_PATH", "data/ascolto.log")
    p = argparse.ArgumentParser()
    p.add_argument("--prova", action="store_true", help="domande da terminale, senza Telegram")
    p.add_argument("--storico", help="storico da usare al posto di HISTORY_PATH (es. uno inventato)")
    args = p.parse_args()

    from health_agent import listener
    from runlog import log
    history_path = args.storico or os.getenv("HISTORY_PATH", "data/history.csv")
    if args.prova:
        listener.try_out(history_path)
        raise SystemExit
    if not os.getenv("TELEGRAM_BOT_TOKEN") or not os.getenv("TELEGRAM_CHAT_ID"):
        sys.exit("Mancano TELEGRAM_BOT_TOKEN o TELEGRAM_CHAT_ID nel .env")

    lock = None
    for _ in range(5):                        # un giro del task può tenere il file per un istante mentre controlla
        lock = listener.acquire()
        if lock:
            break
        time.sleep(0.5)
    if not lock:
        sys.exit("L'ascolto è già acceso.")
    log("ascolto", "acceso")
    print("In ascolto. Ctrl+C per fermare.")
    try:
        listener.run(history_path, lambda m: log("ascolto", m))
    except KeyboardInterrupt:
        log("ascolto", "spento")
    finally:
        lock.close()
