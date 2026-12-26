"""Dove chiedere il meteo: la posizione mandata su Telegram o, in mancanza, la città di casa (WEATHER_* nel .env).

Tre modi per cambiarla, vince sempre l'ultimo messaggio ricevuto:
  posizione (📎)           singola o in tempo reale: solo coordinate, il nome del luogo non è noto
  #meteo Milano [3g]       cerca la città su Open-Meteo; con "3g" scade da sola dopo 3 giorni
  #meteo casa              torna alla città del .env

Si salva solo l'ultimo punto, mai uno storico, arrotondato a 2 decimali (circa 1 km): per il meteo basta.
"""
import json
import os
import re
from datetime import date, datetime, timedelta
from pathlib import Path

import requests

GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
COMMAND = re.compile(r"^#meteo\b\s*(.*)$", re.IGNORECASE | re.DOTALL)
DAYS = re.compile(r"\s+([1-9]\d?)\s*(?:g|gg|giorno|giorni)$", re.IGNORECASE)
GPS_NAME = "la tua posizione"
USAGE = "❓ Formato: #meteo Milano · #meteo Milano 3g · #meteo casa"


def path() -> Path:
    return Path(os.getenv("LOCATION_PATH", "data/location.json"))


def home() -> dict:
    return {"lat": float(os.getenv("WEATHER_LAT", "41.89")), "lon": float(os.getenv("WEATHER_LON", "12.49")),
            "name": os.getenv("WEATHER_CITY", "Roma")}


def current(day: str) -> dict:
    """Il luogo valido per il giorno indicato: {"lat", "lon", "name"}. Scaduto, assente o illeggibile -> casa."""
    try:
        p = json.loads(path().read_text(encoding="utf-8"))
        if p.get("until") and day > p["until"]:
            return home()
        return {"lat": float(p["lat"]), "lon": float(p["lon"]), "name": str(p["name"])}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return home()


def save(lat: float, lon: float, name: str, until: str | None = None) -> None:
    p = path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"lat": round(lat, 2), "lon": round(lon, 2), "name": name, "until": until},
                            ensure_ascii=False), encoding="utf-8")


def geocode(name: str) -> dict | None:
    """Primo risultato di Open-Meteo per il nome della città, o None se non esiste."""
    r = requests.get(GEOCODING_URL, params={"name": name, "count": 1, "language": "it"}, timeout=10)
    r.raise_for_status()
    results = r.json().get("results") or []
    return results[0] if results else None


def _handle_command(argument: str, sent_on: date) -> str:
    m = DAYS.search(argument)
    until = str(sent_on + timedelta(days=int(m[1]))) if m else None
    name = (argument[:m.start()] if m else argument).strip()
    if not name:
        return USAGE
    if name.casefold() == "casa":
        path().unlink(missing_ok=True)
        return f"🏠 Meteo di nuovo su {home()['name']}"
    try:
        found = geocode(name)
    except requests.RequestException:
        return f"⚠️ Ricerca di «{name[:60]}» non riuscita: rimanda il comando più tardi"
    if not found:
        return f"❓ Città non trovata: {name[:60]}"
    save(found["latitude"], found["longitude"], found["name"], until)
    # luogo per esteso: ci sono città omonime (Milano è anche in Texas)
    place = ", ".join(dict.fromkeys(x for x in (found["name"], found.get("admin1"), found.get("country")) if x))
    return f"📍 Meteo impostato su {place}" + (f" fino al {date.fromisoformat(until):%d/%m} compreso" if until else "")


def handle_update(update: dict) -> str | None:
    """Applica un aggiornamento Telegram. Ritorna la conferma da mostrare, o None se non c'è niente da dire.

    Gli spostamenti di una posizione in tempo reale arrivano come edited_message: si salvano in silenzio.
    """
    edited = update.get("edited_message") or {}
    msg = update.get("message") or edited
    loc = msg.get("location")
    if loc:
        save(loc["latitude"], loc["longitude"], GPS_NAME)
        if edited:
            return None
        return "📍 Meteo: seguo la tua posizione in tempo reale" if loc.get("live_period") else \
            "📍 Meteo impostato sulla posizione che hai mandato"
    m = COMMAND.match((msg.get("text") or "").strip())
    if edited or not m:
        return None
    sent_on = datetime.fromtimestamp(msg["date"]).date() if msg.get("date") else date.today()
    return _handle_command(m[1].strip(), sent_on)
