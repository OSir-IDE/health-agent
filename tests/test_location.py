"""Luogo del meteo: posizione Telegram, #meteo e ritorno a casa. Nessuna chiamata di rete vera."""
import json
from datetime import date, datetime

import pytest
import requests

from health_agent import location, telegram_logs, weather

HOME = {"lat": 41.89, "lon": 12.49, "name": "Roma"}
MILANO = {"name": "Milano", "admin1": "Lombardia", "country": "Italia", "latitude": 45.46427, "longitude": 9.18951}
SENT = datetime(2026, 12, 18, 20, 0).timestamp()          # venerdì sera


@pytest.fixture(autouse=True)
def place(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCATION_PATH", str(tmp_path / "location.json"))
    for k, v in {"WEATHER_LAT": "41.89", "WEATHER_LON": "12.49", "WEATHER_CITY": "Roma"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(location, "geocode", lambda name: MILANO if name.casefold() == "milano" else None)


def text(t):
    return {"update_id": 1, "message": {"chat": {"id": 5}, "date": SENT, "text": t}}


def gps(lat, lon, key="message", uid=1, **extra):
    return {"update_id": uid, key: {"chat": {"id": 5}, "date": SENT, "location": {"latitude": lat, "longitude": lon, **extra}}}


def test_home_when_nothing_saved_or_file_broken():
    assert location.current("2026-12-19") == HOME
    location.path().write_text("[]", encoding="utf-8")
    assert location.current("2026-12-19") == HOME


def test_single_position_is_rounded_and_stays():
    assert "posizione" in location.handle_update(gps(45.464271, 9.189512))
    assert json.loads(location.path().read_text(encoding="utf-8")) == {
        "lat": 45.46, "lon": 9.19, "name": location.GPS_NAME, "until": None}
    assert location.current("2027-03-01")["lat"] == 45.46


def test_live_position_updates_silently():
    assert "tempo reale" in location.handle_update(gps(45.0, 9.0, live_period=3600))
    assert location.handle_update(gps(44.5, 11.34, key="edited_message", live_period=3600)) is None
    assert location.current("2026-12-19")["lat"] == 44.5


def test_city_with_expiry_then_home():
    assert location.handle_update(text("#meteo Milano 3g")) == \
        "📍 Meteo impostato su Milano, Lombardia, Italia fino al 21/12 compreso"
    assert location.current("2026-12-21")["name"] == "Milano"
    assert location.current("2026-12-22") == HOME


def test_city_without_expiry_and_casa():
    location.handle_update(text("#METEO milano"))
    assert location.current("2027-03-01")["name"] == "Milano"
    assert "Roma" in location.handle_update(text("#meteo casa"))
    assert location.current("2026-12-19") == HOME


def test_wrong_commands_leave_the_place_untouched(monkeypatch):
    location.handle_update(text("#meteo Milano"))
    assert "non trovata" in location.handle_update(text("#meteo Xyzzy"))
    assert location.handle_update(text("#meteo")) == location.USAGE
    assert location.handle_update(text("ciao")) is None
    assert location.handle_update(text("#meteorologia Milano")) is None

    def down(name):
        raise requests.ConnectionError("giù")
    monkeypatch.setattr(location, "geocode", down)
    assert "rimanda" in location.handle_update(text("#meteo Torino"))
    assert location.current("2026-12-19")["name"] == "Milano"


def test_updates_are_read_in_pages_and_other_chats_ignored(monkeypatch):
    """Una posizione in tempo reale supera i 100 aggiornamenti: deve vincere l'ultimo, non il centesimo."""
    queue = [gps(40 + i / 100, 9.0, key="edited_message", uid=i, live_period=3600) for i in range(1, 151)]
    stranger = gps(10.0, 10.0, uid=151)
    stranger["message"]["chat"]["id"] = 999
    queue.append(stranger)

    class R:
        def __init__(self, data): self.data = data
        def raise_for_status(self): pass
        def json(self): return {"result": self.data}

    monkeypatch.setattr(telegram_logs.requests, "get", lambda url, params=None, timeout=None: R(
        [u for u in queue if u["update_id"] >= params.get("offset", 0)][:100]))
    assert telegram_logs.process_updates("T", "5") == {"added": [], "votes": [], "places": [], "questions": []}
    assert location.current("2026-12-19")["lat"] == 41.5


def test_task_round_confirms_the_place(monkeypatch):
    sent = []
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "T")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "5")
    monkeypatch.setattr(telegram_logs, "process_updates", lambda t, c, timeout=0: {"added": [], "votes": [], "places": ["📍 ok"]})
    monkeypatch.setattr(telegram_logs, "send_message", sent.append)
    telegram_logs.sync_and_confirm()
    assert sent == ["📍 ok"]


def test_forecast_uses_the_place_and_its_timezone():
    seen = {}

    class R:
        status_code = 200
        def raise_for_status(self): pass
        def json(self): return {}

    def get(url, params=None, timeout=None):
        seen.update(params)
        return R()

    weather.fetch_forecast("2026-12-19", {"lat": 35.68, "lon": 139.69}, _get=get)
    assert (seen["latitude"], seen["longitude"], seen["timezone"]) == (35.68, 139.69, "auto")
    weather.fetch_forecast("2026-12-19", _get=get)
    assert seen["latitude"] == 41.89


def test_report_shows_place_and_notes(monkeypatch):
    from health_agent.nodes import extras, notifier
    location.save(45.46, 9.19, "Milano <b>")
    hours = [f"2026-12-19T{h:02d}:00" for h in range(24)]
    fc = {"daily": {"temperature_2m_min": [2], "temperature_2m_max": [9], "weather_code": [0],
                    "precipitation_probability_max": [0], "sunrise": ["2026-12-19T08:00"], "sunset": ["2026-12-19T16:40"]},
          "hourly": {"time": hours, "apparent_temperature": [5] * 24, "precipitation_probability": [0] * 24, "uv_index": [0] * 24}}
    monkeypatch.setattr(extras, "fetch_forecast", lambda day, place: fc if place["lat"] == 45.46 else None)
    monkeypatch.setattr(extras, "pick_quote", lambda s: None)
    monkeypatch.setattr(extras, "pick_suggestion", lambda s, w: None)
    state = {"run_date": "2026-12-19", "place_notes": ["📍 Meteo impostato su Milano"]}
    state.update(extras.extras_node(state))
    msg = notifier.build_message(state)
    assert "METEO MILANO &lt;B&gt;" in msg and "📍 Meteo impostato su Milano" in msg


def test_ingestion_passes_notes_and_survives_errors(monkeypatch):
    from health_agent.nodes import ingestion
    monkeypatch.setenv("RUNNING_ENABLED", "false")
    monkeypatch.setattr(ingestion, "get_api", lambda: (_ for _ in ()).throw(RuntimeError("spento")))
    monkeypatch.setattr(ingestion, "fetch_telegram_commands", lambda: {"added": [], "votes": [], "places": ["📍 ok"]})
    assert ingestion.ingestion_node({"run_date": str(date(2026, 12, 19))})["place_notes"] == ["📍 ok"]
    monkeypatch.setattr(ingestion, "fetch_telegram_commands", lambda: {})
    assert ingestion.ingestion_node({"run_date": "2026-12-19"})["place_notes"] == []
