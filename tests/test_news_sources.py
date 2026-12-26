"""Test su fonti e testate del giornale: date in italiano, conteggio testate, articolo principale. Nessuna rete."""
import json
from collections import Counter
from datetime import datetime, timezone

from health_agent import news
from health_agent.nodes import news as news_node

NOW = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)


def art(source, outlet=None, agency=False, general=True, lang="it", title="Vertice Ue sul bilancio", hour=10):
    return {"title": title, "link": f"https://{source}.it/{hour}", "source": source, "outlet": outlet or source,
            "agency": agency, "general": general, "lang": lang, "summary": "Testo della notizia.",
            "published": datetime(2026, 12, 7, hour, tzinfo=timezone.utc)}


def test_italian_dates():
    assert news._italian_date("lun, 07 dic 2026 10:09:31 +0100") == datetime(2026, 12, 7, 9, 9, 31, tzinfo=timezone.utc)
    assert news._italian_date("mar, 03 mar 2026 09:00:00 GMT") == datetime(2026, 3, 3, 9, 0, tzinfo=timezone.utc)
    assert news._italian_date("07 dic 2026 10:00") == datetime(2026, 12, 7, 9, 0, tzinfo=timezone.utc)   # senza fuso: ora italiana
    assert news._italian_date("Mon, 07 Dec 2026 10:00:00 GMT") is None                  # quelle le legge feedparser
    assert news._italian_date(None) is None and news._italian_date("ieri") is None


def test_outlets_counted_once_and_not_by_first_word():
    group = [art("The Guardian", "Guardian", lang="en"), art("Guardian Tech", "Guardian", lang="en"),
             art("Il Messaggero"), art("Il Sole 24 Ore"), art("The Verge", lang="en")]
    s = news.score_story(list(range(len(group))), group, [], [], NOW)
    assert s["n_sources"] == 4 and s["n_sources_it"] == 2
    assert s["outlets"] == ["Guardian", "Il Messaggero", "Il Sole 24 Ore", "The Verge"]


def test_lead_prefers_agency_even_if_older():
    group = [art("Repubblica", hour=11), art("ANSA Economia", "ANSA", agency=True, general=False, hour=8),
             art("Il Messaggero", hour=11)]
    s = news.score_story([0, 1, 2], group, [], [], NOW)
    assert s["lead"]["source"] == "ANSA Economia"


def test_meta_line_names_other_outlets():
    group = [art("ANSA", agency=True), art("Repubblica"), art("TGCom24")]
    s = news.score_story([0, 1, 2], group, [], [], NOW)
    line = "\n".join(news_node._item(1, s, None, "", True))
    assert "ANSA · ripresa anche da Repubblica, TGCom24" in line


def test_sources_file_is_consistent():
    sources = json.loads((news.CONTENT / "news_sources.json").read_text(encoding="utf-8"))
    names = [s["name"] for s in sources]
    assert len(names) == len(set(names))
    assert all(s["lang"] in ("it", "en") and s["url"].startswith("https://") for s in sources)
    outlets = {s.get("outlet", s["name"]) for s in sources}
    assert max(Counter(s.get("outlet", s["name"]) for s in sources if not s.get("agency")).values()) <= 2   # nessuna testata domina
    assert len(outlets) >= 14
