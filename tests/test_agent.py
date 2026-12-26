"""Ciclo dell'agente con un LLM finto: concatenazione, errori, limiti e controlli sulla risposta."""
import asyncio
import subprocess
import sys
from pathlib import Path
from typing import get_args

import pytest
import requests
from mcp import Client, StdioServerParameters

import mcp_server
from health_agent import agent, tools
from health_agent.nodes.analysis import METRICS


@pytest.fixture(scope="module")
def server():
    return mcp_server.build_server(tools.Store.demo())


def call(name, **args):
    return {"content": "", "tool_calls": [{"function": {"name": name, "arguments": args}}]}


def run(server, script, question="com'era il mio HRV?", **kw):
    """script: messaggi del modello, in ordine. Ritorna (risultato, conversazioni viste dal modello)."""
    seen, queue = [], list(script)

    def chat(messages, specs):
        seen.append((list(messages), specs))
        out = queue.pop(0)
        if isinstance(out, Exception):
            raise out
        return {"content": out} if isinstance(out, str) else out
    return asyncio.run(agent.ask(question, server, chat, **kw)), seen


HRV = call("get_metric", metric="hrv_last_night", period="2026-11")
MOST = call("get_runs", period="all", group_by="month")


def test_two_tools_in_a_chain(server):
    r, seen = run(server, [MOST, HRV, "Hai corso di più a novembre 2026: 118,6 km, con un HRV medio di 61ms."])
    assert r.outcome == "ok" and [s.tool for s in r.steps] == ["get_runs", "get_metric"]
    assert "2026-11" in seen[1][0][-1]["content"]                          # il secondo passo vede il risultato del primo
    assert "get_metric · hrv_last_night · 2026-11-01 → 2026-11-30" in r.text


@pytest.mark.parametrize("text, why", [
    ("Il tuo HRV medio era 73ms.", "numero"), ("Era 61ms, il 12% in più.", "numero"),
    ("Era 61ms, forse una malattia.", "tema"), ("", "lunghezza"), ("Era alto. " * 100, "lunghezza"),
    ({"content": "Era 61ms e", "truncated": True}, "troncata")])
def test_bad_answers_become_data_only(server, text, why):
    r, _ = run(server, [HRV, text])
    assert r.outcome.startswith("solo dati") and why in r.outcome
    assert "average: 61ms" in r.text and "malattia" not in r.text and "73" not in r.text


def test_direction_must_match_the_comparison(server):
    versus = call("compare_periods", metric="hrv_last_night", period="november", other_period="october")
    assert run(server, [versus, "A novembre è aumentato: 61ms contro 55ms."])[0].outcome == "ok"
    assert "verso" in run(server, [versus, "A novembre è diminuito: 61ms contro 55ms."])[0].outcome


@pytest.mark.parametrize("text, values", [("18.788 passi", {18788, 18.788}), ("92,3 km", {92.3}), ("7h05", {7, 5}),
                                          ("2026-11", {2026, 11}), ("nessuno", set())])
def test_numbers(text, values):
    assert agent.numbers(text) == values


def test_errors_go_back_to_the_model(server):
    r, seen = run(server, [call("get_metric", metric="hrv_last_night", period="inverno"), HRV, "Era 61ms a novembre."])
    assert r.outcome == "ok" and [s.ok for s in r.steps] == [False, True]
    assert "last_14_days" in seen[1][0][-1]["content"]


def test_unknown_tool_and_wrong_arguments_do_not_crash(server):
    r, _ = run(server, [call("delete_all"), call("get_metric", metric="peso", period="all"), "Non lo so."])
    assert r.outcome == "nessun dato" and r.text == agent.NOT_FOUND


def test_repeated_calls_and_limit(server):
    r, seen = run(server, [HRV, HRV, HRV, "Era 61ms."])
    assert [s.ok for s in r.steps] == [True, False, False] and r.outcome == "ok"
    assert seen[-1][1] == []                                               # finite le chiamate: nessuno strumento offerto
    many = {"content": "", "tool_calls": MOST["tool_calls"] + HRV["tool_calls"]}
    assert len(run(server, [many, "Fatto."], max_calls=1)[0].steps) == 1


def test_without_tools_the_model_text_is_never_shown(server):
    r, _ = run(server, ["Hai dormito benissimo."])
    assert r.outcome == "fuori tema" and r.text == agent.OUT_OF_SCOPE


def test_model_unreachable(server):
    assert run(server, [requests.ConnectionError()])[0].outcome == "modello non raggiungibile"


def test_server_contract(server):
    async def listed():
        async with Client(server) as c:
            return (await c.list_tools()).tools, c.instructions
    found, info = asyncio.run(listed())
    assert {x.name for x in found} == {"get_metric", "compare_periods", "get_runs", "get_normal_range"}
    assert all(x.annotations.read_only_hint for x in found)
    assert "Synthetic" in info and "2026-12-20" in info
    assert get_args(get_args(mcp_server.Metric)[0]) == tuple(METRICS)


def test_real_stdio_process():
    """Il server come lo avvia un client MCP: processo separato, da un'altra cartella."""
    root = Path(mcp_server.__file__).resolve().parent

    async def go():
        params = StdioServerParameters(command=sys.executable, args=[str(root / "mcp_server.py")], cwd=str(root.parent))
        async with Client(params) as c:
            return await agent._call(c, "get_metric", {"metric": "hrv_last_night", "period": "2026-11"})
    ok, out = asyncio.run(go())
    assert ok and out["average"] == "61ms"


@pytest.mark.parametrize("module", ["health_agent.questions", "health_agent.listener", "health_agent.agent", "health_agent.tools"])
def test_each_module_can_be_imported_first(module):
    root = Path(mcp_server.__file__).resolve().parent
    subprocess.run([sys.executable, "-c", f"import {module}"], cwd=root, check=True, timeout=60)
