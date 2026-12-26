"""Chiamate a Ollama: modello dal .env e ragionamento spento ovunque, altrimenti Gemma 4 supera il tempo massimo."""
import json

from health_agent import llm


def test_every_call_disables_thinking_and_uses_the_configured_model(monkeypatch):
    monkeypatch.setenv("OLLAMA_MODEL", "modello-di-prova")
    seen = []
    testo = " ".join(["parola"] * 60) + " [1]."
    answer = json.dumps({"sintesi": "ok", "consigli": ["cammina"], "testo": testo})

    class R:
        def raise_for_status(self): pass
        def json(self): return {"message": {"content": answer}}

    def post(url, json=None, timeout=None):
        seen.append((json["model"], json["think"]))
        return R()

    monkeypatch.setattr(llm.requests, "post", post)
    llm.ask_llm({})
    llm.write_narrative([{"titolo": "t", "testo": "parola"}], {})
    monkeypatch.setattr(llm.json, "loads", lambda s: {"sintesi": []})
    llm.summarize_news([{"title": "t", "summary": ""}])
    assert seen == [("modello-di-prova", False)] * 3
