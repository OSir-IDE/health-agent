"""Domande all'agente da terminale. Il server MCP parte come processo separato; Telegram non è coinvolto.

  python ask.py "nel mese in cui ho corso di più, com'era il mio HRV?"     # dati inventati
  python ask.py --passi "..."                                              # mostra anche ogni chiamata
  python ask.py --real "..."                                               # i tuoi dati, con il modello locale
"""
import argparse
import asyncio
import sys
from pathlib import Path

from dotenv import load_dotenv
from mcp import StdioServerParameters

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    root = Path(__file__).resolve().parent
    load_dotenv(root / ".env", override=True)
    p = argparse.ArgumentParser()
    p.add_argument("domanda")
    p.add_argument("--real", action="store_true", help="usa i tuoi dati invece di quelli inventati")
    p.add_argument("--passi", action="store_true", help="mostra gli strumenti chiamati, i tempi e l'esito")
    a = p.parse_args()

    from health_agent.agent import ask
    server = StdioServerParameters(command=sys.executable, args=[str(root / "mcp_server.py"), *(["--real"] if a.real else [])])
    r = asyncio.run(ask(a.domanda, server))
    if a.passi:
        for i, s in enumerate(r.steps, 1):
            print(f"{i}. {s.tool}({', '.join(f'{k}={v}' for k, v in s.args.items())}) {'ok' if s.ok else s.result} [{s.ms} ms]")
        print(f"esito: {r.outcome}; {r.model_calls} chiamate al modello, {r.seconds} s\n")
    print(r.text)
