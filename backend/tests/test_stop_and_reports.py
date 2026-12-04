"""Stopping a question, specialist report links, and cache times set per data source."""
import asyncio
import json

from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.agents import loop
from app.db import engine
from app.main import app
from app.models import Tool
from app.seed import ensure_cache_settings
from app.tools.python_tools import cache_seconds
from tests.test_orchestrator import FakeClient, FakeStream


class SlowSpecialist(FakeClient):
    """Like FakeClient, but the specialist's tool call takes a long time (long enough to stop it)."""

    def __init__(self):
        super().__init__()
        outer = self

        class Messages:
            def stream(self, **kw):
                outer.calls.append(kw)
                if "Your team" not in kw["system"]:
                    return SlowStream(outer.respond(kw))
                return FakeStream(outer.respond(kw))

        self.beta = type("B", (), {"messages": Messages()})()


class SlowStream(FakeStream):
    async def __aenter__(self):
        await asyncio.sleep(30)
        return self


def test_stop_ends_the_turn_and_keeps_what_finished(monkeypatch):
    fake = SlowSpecialist()
    monkeypatch.setattr(loop, "client", lambda: fake)
    with TestClient(app) as c:
        sid = c.post("/api/sessions", json={}).json()["id"]
        assert c.post(f"/api/sessions/{sid}/stop").json() == {"stopped": False}  # nothing running
        events = []
        with c.stream("POST", f"/api/sessions/{sid}/messages", json={"text": "How does NVDA look?"}) as r:
            for line in r.iter_lines():
                if not line.startswith("data: "):
                    continue
                e = json.loads(line[6:])
                events.append(e)
                if e["type"] == "specialist_start":
                    assert c.post(f"/api/sessions/{sid}/stop").json() == {"stopped": True}
        assert events[-1]["type"] == "stopped"
        chat = c.get(f"/api/sessions/{sid}").json()
        assert chat["running"] is False
        assert chat["messages"][-1]["role"] == "notice" and chat["messages"][-1]["notice"]["kind"] == "stopped"
        runs = c.get(f"/api/sessions/{sid}/runs").json()
        assert runs and all(r["status"] == "error" and r["error"] == "Stopped by you." for r in runs)

        # The session works again; the stopped question's leftovers aren't sent to the model.
        fake2 = FakeClient()
        monkeypatch.setattr(loop, "client", lambda: fake2)
        with c.stream("POST", f"/api/sessions/{sid}/messages", json={"text": "And AMD?"}) as r:
            assert json.loads([x for x in r.iter_lines() if x.startswith("data: ")][-1][6:])["type"] == "done"
        lead = next(k for k in fake2.calls if "Your team" in k["system"])
        assert not any(b.get("type") == "tool_use" for m in lead["messages"] if m["role"] == "assistant"
                       for b in m["content"] if isinstance(b, dict))


def test_specialist_report_link(monkeypatch):
    fake = FakeClient()
    monkeypatch.setattr(loop, "client", lambda: fake)

    async def snap(ticker):
        return json.dumps({"ticker": ticker, "close": 100})
    from app.tools import python_tools
    monkeypatch.setattr(python_tools.PYTHON_TOOLS["technical_snapshot"], "fn", snap)
    with TestClient(app) as c:
        sid = c.post("/api/sessions", json={}).json()["id"]
        with c.stream("POST", f"/api/sessions/{sid}/messages", json={"text": "How does NVDA look?"}) as r:
            list(r.iter_lines())
        spec = next(r for r in c.get(f"/api/sessions/{sid}/runs").json() if r["role_slug"] == "technical_analyst")
        rep = c.get(f"/api/sessions/{sid}/runs/{spec['id']}").json()
        assert rep["role_name"] == "Technical Analyst" and rep["output"] == "Above 50 and 200 day averages."
        assert rep["session_title"] == "How does NVDA look?"
        md = c.get(f"/api/sessions/{sid}/runs/{spec['id']}/report.md")
        assert md.headers["content-type"].startswith("text/markdown")
        assert "technical-analyst-report" in md.headers["content-disposition"]
        assert "# Technical Analyst report" in md.text and "Above 50 and 200 day averages." in md.text
        other = c.post("/api/sessions", json={}).json()["id"]
        assert c.get(f"/api/sessions/{other}/runs/{spec['id']}").status_code == 404  # not this session's run


def test_cache_time_is_a_data_source_setting():
    assert cache_seconds({"function": "options_chain"}) == 60  # not set: the function's starting value
    assert cache_seconds({"function": "options_chain", "cache_seconds": 5}) == 5
    assert cache_seconds({"function": "options_chain", "cache_seconds": 0}) == 0
    assert cache_seconds({"function": "options_chain", "cache_seconds": None}) == 0
    with TestClient(app) as c:
        tools = {t["slug"]: t for t in c.get("/api/tools").json()}
        fund = tools["fundamentals"]
        assert fund["config"]["cache_seconds"] == 3600  # written into the config at startup
        funcs = {f["name"]: f for f in c.get("/api/python-functions").json()}
        assert funcs["fundamentals"]["default_cache_seconds"] == 3600
        r = c.put(f"/api/tools/{fund['id']}", json={"config": {**fund["config"], "cache_seconds": "120"}})
        assert r.status_code == 200 and r.json()["config"]["cache_seconds"] == 120
        assert c.put(f"/api/tools/{fund['id']}",
                     json={"config": {**fund["config"], "cache_seconds": -5}}).status_code == 422
        # A value you set is never replaced at startup.
        with Session(engine) as db:
            ensure_cache_settings(db)
            assert db.exec(select(Tool).where(Tool.slug == "fundamentals")).one().config["cache_seconds"] == 120
        c.put(f"/api/tools/{fund['id']}", json={"config": fund["config"]})
