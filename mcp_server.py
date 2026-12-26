"""Server MCP con i quattro strumenti di health_agent/tools.py (trasporto stdio).

  python mcp_server.py           # dati inventati (predefinito)
  python mcp_server.py --real    # i tuoi dati: ciò che gli strumenti restituiscono arriva al client collegato.
                                 # Con un client nel cloud (es. Claude) quei valori escono dal PC.
"""
import argparse
import os
import sys
from pathlib import Path
from typing import Annotated, Any, Literal

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from health_agent import tools

ROOT = Path(__file__).resolve().parent
Metric = Annotated[
    Literal["sleep_hours", "sleep_score", "hrv_last_night", "resting_hr", "body_battery_at_wake", "stress_avg", "steps"],
    Field(description="sleep_hours = how long; sleep_score = sleep quality; hrv_last_night = HRV; resting_hr = resting heart "
                      "rate; body_battery_at_wake = energy at wake-up; stress_avg = stress; steps = daily steps")]
Period = Annotated[str, Field(description=(
    "One of: today, yesterday, last_N_days (e.g. last_14_days), this_week, last_week, this_month, last_month, all, "
    "a month name for the most recent one (e.g. november), a month (2026-11), a day (2026-11-03), a range (2026-11-03/2026-11-10 or 2026-10/2026-11)"))]
GroupBy = Annotated[Literal["none", "week", "month"], Field(description="Split the period and find the highest and lowest group")]
READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=False)


def build_server(store: tools.Store) -> MCPServer:
    source = "Synthetic demo data, not a real person." if store.synthetic else "Real personal health data."
    server = MCPServer("health-data", log_level="ERROR", instructions=(
        f"Sleep, recovery and running data from a watch. {source} Today is {store.today:%A} {store.today}. "
        "All numbers are computed by the tools. Not medical advice."))

    def call(fn, *args) -> dict[str, Any]:
        try:
            return fn(store, *args)
        except tools.ToolInputError as e:
            raise ToolError(str(e)) from e

    @server.tool(annotations=READ_ONLY)
    def get_metric(metric: Metric, period: Period, group_by: GroupBy = "none") -> dict[str, Any]:
        """Average, minimum and maximum of one health metric in a period. With group_by, also each week or month
        and which one is highest and lowest."""
        return call(tools.get_metric, metric, period, group_by)

    @server.tool(annotations=READ_ONLY)
    def compare_periods(metric: Metric, period: Period, other_period: Annotated[str, Field(
            description="Same formats as period, or 'previous' for the period just before")] = "previous") -> dict[str, Any]:
        """Compare one health metric between two periods and say whether the difference is more than normal variability.
        Use this for any 'better or worse than' question."""
        return call(tools.compare_periods, metric, period, other_period)

    @server.tool(annotations=READ_ONLY)
    def get_runs(period: Period, group_by: GroupBy = "none") -> dict[str, Any]:
        """Running: number of runs, distance, pace, heart rate and longest run in a period. With group_by, also each week or
        month and which one has the most distance or runs."""
        return call(tools.get_runs, period, group_by)

    @server.tool(annotations=READ_ONLY)
    def get_normal_range(metric: Literal["hrv_last_night", "resting_hr"]) -> dict[str, Any]:
        """Is HRV or resting heart rate normal now? Last 7 days against the usual range of the 60 days before."""
        return call(tools.get_normal_range, metric)

    return server


def load_store(real: bool) -> tools.Store:
    if not real:
        return tools.Store.demo()
    from dotenv import load_dotenv
    os.chdir(ROOT)                       # i client MCP avviano il server da cartelle qualsiasi
    load_dotenv(override=True)
    path = os.getenv("HISTORY_PATH", "data/history.csv")
    if not os.path.exists(path):
        sys.exit("Storico non trovato: controlla HISTORY_PATH nel .env")
    return tools.Store.real(path)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Server MCP dei dati di salute (stdio)")
    p.add_argument("--real", action="store_true", help="usa i tuoi dati invece di quelli inventati")
    build_server(load_store(p.parse_args().real)).run("stdio")
