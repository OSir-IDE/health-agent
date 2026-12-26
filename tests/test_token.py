"""Il token del bot non deve mai comparire in errori, registri o messaggi. Token inventato, nessuna rete vera."""
import pytest
import requests

import runlog
from health_agent import telegram_logs as t
from health_agent.nodes import ingestion

TOKEN = "123456789:AAEinventato-di_sana_pianta0000000"


@pytest.fixture(autouse=True)
def env(monkeypatch, tmp_path):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", TOKEN)
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "5")
    monkeypatch.setenv("LISTEN_LOCK_PATH", str(tmp_path / "a.lock"))
    monkeypatch.setenv("RUN_LOG_PATH", str(tmp_path / "run.log"))


def unreachable(monkeypatch):
    """Errore vero di requests: una porta locale chiusa, con il token nell'indirizzo."""
    monkeypatch.setattr(t, "API", "http://127.0.0.1:9/bot{token}/{method}")


def no_network(monkeypatch):
    """Come sopra ma simulato: su Windows una porta chiusa costa 2 secondi a chiamata."""
    def respond(url, **kw):
        raise requests.ConnectionError(OSError(f"Max retries exceeded with url: {url}"))
    monkeypatch.setattr(t.requests, "get", respond)
    monkeypatch.setattr(t.requests, "post", respond)


def refused(monkeypatch):
    def respond(url, **kw):
        r = requests.Response()
        r.status_code, r.url, r.reason = 404, url, "Not Found"
        return r
    monkeypatch.setattr(t.requests, "get", respond)
    monkeypatch.setattr(t.requests, "post", respond)


@pytest.mark.parametrize("failure", [no_network, refused])
def test_every_telegram_call_hides_the_token(monkeypatch, tmp_path, failure):
    failure(monkeypatch)
    monkeypatch.setattr(t.feedback, "stored_keyboard", lambda day, kind: (1, {}))
    png = tmp_path / "x.png"
    png.write_bytes(b"x")
    for call in (lambda: t.process_updates(TOKEN, "5"), lambda: t.send_message("ciao"), lambda: t.send_photo(str(png)),
                 lambda: t.refresh_keyboard(TOKEN, "5", "2026-12-22", "news")):
        with pytest.raises(requests.RequestException) as err:
            call()
        assert "bot***" in str(err.value) and "AAE" not in str(err.value)
        if failure is refused:
            assert isinstance(err.value, requests.HTTPError) and err.value.response.status_code == 404


def test_report_errors_and_log_are_clean(monkeypatch, tmp_path):
    unreachable(monkeypatch)
    sample = tmp_path / "s.json"
    sample.write_text("{}")
    errors = ingestion.ingestion_node({"run_date": "2026-12-22", "sample_path": str(sample)})["errors"]
    assert any(e.startswith("comandi_bot") for e in errors) and "AAE" not in " ".join(errors)
    runlog.log("sync", f"errore /bot{TOKEN}/getUpdates e {TOKEN}")
    assert "AAE" not in (tmp_path / "run.log").read_text(encoding="utf-8")
