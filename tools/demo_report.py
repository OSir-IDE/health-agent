"""Report del mattino su dati inventati, per l'immagine del README (docs/health_report_synthetic.png).

  python tools/demo_report.py uscita.html

Usa il grafo vero con un Garmin e un meteo finti: nessuna rete, nessun invio, nessun dato personale.
La pagina prodotta va poi fotografata a 540 punti di larghezza, scala 2.
"""
import os
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from health_agent import synthetic                        # noqa: E402
from health_agent.graph import build_graph                # noqa: E402
from health_agent.nodes import extras, ingestion          # noqa: E402

DAY = date(2026, 10, 14)                                  # mercoledì della settimana difficile inventata
HISTORY = synthetic.history().set_index("date")

PAGE = """<!doctype html><html lang="it"><meta charset="utf-8"><title>Report su dati inventati</title><style>
body {{ margin: 0; width: 540px; background: #17212b; color: #f3f6f8; font: 23.5px/1.24 Roboto, "Segoe UI", sans-serif; }}
.pill {{ display: table; margin: 8px auto 12px; padding: 5px 14px; border-radius: 20px; background: #2f3f4f; font-size: 19px; font-weight: 600; }}
.msg {{ margin: 0 26px 20px 16px; padding: 14px 16px; border-radius: 22px; background: #22303c; white-space: pre-wrap; overflow-wrap: anywhere; }}
b {{ font-weight: 600; }} i {{ color: #c3ced6; }}
pre {{ margin: 5px 0; padding: 12px 14px; border-left: 4px solid #fff; border-radius: 6px; background: #3b4751;
  font: 19px/1.2 "Roboto Mono", Consolas, "DejaVu Sans Mono", monospace; }}
</style><div class="pill">Synthetic data</div><div class="msg">{message}</div></html>
"""


class FakeGarmin:
    """Risponde come Garmin, con i valori inventati. Le colonne di stress e passi sono già del giorno prima."""

    def _row(self, d, shift=0):
        return HISTORY.loc[str(date.fromisoformat(d) + timedelta(days=shift))]

    def get_sleep_data(self, d):
        r = self._row(d)
        s = r.sleep_hours * 3600
        return {"dailySleepDTO": {"sleepTimeSeconds": s, "deepSleepSeconds": s * .16, "remSleepSeconds": s * .2,
                                  "sleepScores": {"overall": {"value": int(r.sleep_score)}}}, "restingHeartRate": int(r.resting_hr)}

    def get_hrv_data(self, d):
        week = HISTORY.loc[str(date.fromisoformat(d) - timedelta(days=6)):d, "hrv_last_night"]
        return {"hrvSummary": {"lastNightAvg": int(self._row(d).hrv_last_night), "weeklyAvg": round(week.mean()), "status": "UNBALANCED"}}

    def get_stats(self, d):
        day = self._row(d, 1)
        return {"bodyBatteryAtWakeTime": int(self._row(d).body_battery_at_wake), "averageStressLevel": int(day.stress_avg),
                "totalSteps": int(day.steps), "bodyBatteryHighestValue": 71, "bodyBatteryLowestValue": 18,
                "moderateIntensityMinutes": 22, "vigorousIntensityMinutes": 0}

    def get_body_battery(self, a, b):
        return [{"charged": 45, "drained": 58}]

    def get_activities_by_date(self, start, end, *a, **k):
        r = synthetic.runs()
        return [{"activityId": x.activity_id, "startTimeLocal": f"{x.date} 07:00:00", "activityName": x.name_,
                 "activityType": {"typeKey": "running"}, "distance": x.km * 1000, "duration": x.minutes * 60,
                 "averageHR": x.avg_hr, "maxHR": x.max_hr}
                for x in r[(r.date >= start) & (r.date <= end)].rename(columns={"name": "name_"}).itertuples()]


def forecast(day, place):
    return {"daily": {"temperature_2m_min": [12], "temperature_2m_max": [21], "weather_code": [2], "precipitation_probability_max": [20],
                      "sunrise": [f"{day}T07:20"], "sunset": [f"{day}T18:30"]},
            "hourly": {"time": [f"{day}T{h:02d}:00" for h in range(24)], "uv_index": [3 if 11 <= h <= 15 else 0 for h in range(24)],
                       "apparent_temperature": [12 + max(0, 9 - abs(h - 15)) for h in range(24)],
                       "precipitation_probability": [20 if h >= 18 else 5 for h in range(24)]}}


def message() -> str:
    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        os.environ.update({"NEWS_ENABLED": "false", "LLM_ENABLED": "false", "WEEKLY_ENABLED": "false", "RUNNING_ENABLED": "true",
                           "WEATHER_CITY": "di esempio", "LOCATION_PATH": str(t / "l.json"), "RUNS_PATH": str(t / "runs.csv"),
                           "FEEDBACK_DB": str(t / "f.sqlite"), "QUOTES_LOG_PATH": str(t / "q.csv"),
                           "SUGGESTIONS_LOG_PATH": str(t / "s.csv"), "USER_SUGGESTIONS_PATH": str(t / "u.json")})
        ingestion.get_api = FakeGarmin
        ingestion.fetch_telegram_commands = lambda: {}
        extras.fetch_forecast = forecast
        HISTORY.loc[:str(DAY - timedelta(days=1))].reset_index().to_csv(t / "history.csv", index=False)
        out = build_graph().invoke({"run_date": str(DAY), "dry_run": True, "history_path": str(t / "history.csv"), "errors": []})
    if out["errors"]:
        raise SystemExit(f"Report con errori: {out['errors']}")
    return out["message"]


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    Path(sys.argv[1]).write_text(PAGE.format(message=message().replace("</pre>\n", "</pre>")), encoding="utf-8")
