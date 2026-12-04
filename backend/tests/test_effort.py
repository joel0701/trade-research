"""Effort: set on a model, overridden by a team member, and for its own run by a skill."""
import json

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from app.agents import loop
from app.db import engine
from app.llm import openai_loop
from app.llm.effort import InvalidEffort, normalize, pick
from app.main import app
from app.seed import ensure_models
from tests.test_orchestrator import FakeClient
from tests.test_vendors import FakeOpenAI


def send(c, sid, text):
    with c.stream("POST", f"/api/sessions/{sid}/messages", json={"text": text}) as r:
        assert r.status_code == 200, r.read()
        return [json.loads(line[6:]) for line in r.iter_lines() if line.startswith("data: ")]


def effort(call):
    return (call.get("output_config") or {}).get("effort")


def lead_effort(call):
    """The effort a Lead call runs at: the last per-message effort change (models that take one), else the top level."""
    changes = [m["output_config"]["effort"] for m in call["messages"]
               if m["role"] == "system" and m.get("output_config")]
    return changes[-1] if changes else effort(call)


def lead_efforts(fake):
    return [lead_effort(k) for k in fake.calls if "Your team" in k["system"]]


def specialist_efforts(fake):
    return [effort(k) for k in fake.calls if "Your team" not in k["system"]]


@pytest.fixture
def fake_snapshot(monkeypatch):
    async def snap(ticker):
        return json.dumps({"ticker": ticker, "close": 100})
    from app.tools import python_tools
    monkeypatch.setattr(python_tools.PYTHON_TOOLS["technical_snapshot"], "fn", snap)


def role(c, slug):
    return next(r for r in c.get("/api/team").json() if r["slug"] == slug)


def test_normalize():
    assert normalize("High") == "high" and normalize(" xhigh ") == "xhigh"
    assert normalize(None) is None and normalize("") is None
    with pytest.raises(InvalidEffort):
        normalize("turbo")
    assert pick(None, "", "medium", "high") == "medium" and pick(None) is None


def test_model_effort_is_used_when_nothing_overrides_it(monkeypatch, fake_snapshot):
    fake = FakeClient()
    monkeypatch.setattr(loop, "client", lambda: fake)
    with TestClient(app) as c:
        sid = c.post("/api/sessions", json={}).json()["id"]
        send(c, sid, "How does NVDA look?")
        assert set(lead_efforts(fake)) == {"high"}            # Lead on Opus: the model's "high"
        assert set(specialist_efforts(fake)) == {"medium"}    # Technical Analyst on Sonnet: "medium"
        runs = {r["role_slug"]: r for r in c.get(f"/api/sessions/{sid}/runs").json()}
        assert runs["lead"]["effort"] == "high" and runs["technical_analyst"]["effort"] == "medium"


def test_team_member_effort_overrides_the_model(monkeypatch, fake_snapshot):
    fake = FakeClient()
    monkeypatch.setattr(loop, "client", lambda: fake)
    with TestClient(app) as c:
        lead, tech = role(c, "lead"), role(c, "technical_analyst")
        assert c.put(f"/api/team/{lead['id']}", json={"effort": "Medium"}).json()["effort"] == "medium"
        c.put(f"/api/team/{tech['id']}", json={"effort": "low"})
        try:
            sid = c.post("/api/sessions", json={}).json()["id"]
            send(c, sid, "How does NVDA look?")
            assert set(lead_efforts(fake)) == {"medium"}
            assert set(specialist_efforts(fake)) == {"low"}
        finally:
            c.put(f"/api/team/{lead['id']}", json={"effort": None})
            c.put(f"/api/team/{tech['id']}", json={"effort": None})


def test_skill_effort_for_its_run_only(monkeypatch, fake_snapshot):
    """Skill beats the Lead's setting for the skill's run; follow-ups go back to the Lead's."""
    fake = FakeClient()
    monkeypatch.setattr(loop, "client", lambda: fake)
    with TestClient(app) as c:
        lead = role(c, "lead")
        skill = next(s for s in c.get("/api/skills").json() if s["slug"] == "full_analysis")
        c.put(f"/api/team/{lead['id']}", json={"effort": "medium"})
        c.put(f"/api/skills/{skill['id']}", json={"effort": "max"})
        try:
            r = c.post(f"/api/skills/{skill['id']}/run", json={"params": {"ticker": "AAPL"}}).json()
            send(c, r["session_id"], r["prompt"])
            n = len(lead_efforts(fake))
            assert set(lead_efforts(fake)) == {"max"}
            assert set(specialist_efforts(fake)) == {"medium"}  # specialists keep their own setting
            send(c, r["session_id"], "And the risks?")
            assert set(lead_efforts(fake)[n:]) == {"medium"}
        finally:
            c.put(f"/api/team/{lead['id']}", json={"effort": None})
            c.put(f"/api/skills/{skill['id']}", json={"effort": None})


def test_no_effort_anywhere_sends_none(monkeypatch, fake_snapshot):
    """No hidden default: a model without an effort uses the vendor's own default."""
    fake = FakeClient()
    monkeypatch.setattr(loop, "client", lambda: fake)
    with TestClient(app) as c:
        opus = next(t for t in c.get("/api/tools").json() if t["slug"] == "opus")
        r = c.put(f"/api/tools/{opus['id']}", json={"config": {**opus["config"], "effort": ""}})
        assert r.status_code == 200 and r.json()["config"]["effort"] is None
        try:
            sid = c.post("/api/sessions", json={}).json()["id"]
            send(c, sid, "How does NVDA look?")
            lead_calls = [k for k in fake.calls if "Your team" in k["system"]]
            assert lead_calls and all("output_config" not in k for k in lead_calls)
            # Cleared on purpose: startup doesn't fill the built-in "high" back in.
            with Session(engine) as db:
                ensure_models(db)
            assert next(t for t in c.get("/api/tools").json() if t["slug"] == "opus")["config"]["effort"] is None
        finally:
            c.put(f"/api/tools/{opus['id']}", json={"config": opus["config"]})


def test_invalid_effort_is_refused():
    with TestClient(app) as c:
        lead = role(c, "lead")
        r = c.put(f"/api/team/{lead['id']}", json={"effort": "turbo"})
        assert r.status_code == 422 and "low, medium, high, xhigh, max" in r.json()["detail"]
        opus = next(t for t in c.get("/api/tools").json() if t["slug"] == "opus")
        r = c.put(f"/api/tools/{opus['id']}", json={"config": {**opus["config"], "effort": "extreme"}})
        assert r.status_code == 422
        assert c.post("/api/skills", json={"slug": "bad_effort", "name": "x", "prompt_template": "x",
                                           "effort": "lots"}).status_code == 422


def test_models_report_effort_and_support(monkeypatch):
    with TestClient(app) as c:
        m = {x["slug"]: x for x in c.get("/api/models").json()}
        assert m["opus"]["effort"] == "high" and m["opus"]["effort_support"] == "full"
        assert m["haiku"]["effort"] == "low"
        assert m["gpt"]["effort_support"] == "mapped" and m["grok"]["effort_support"] == "none"
        assert m["default_mid"]["effort"] == "medium"  # a default reports its model's (Sonnet)


def test_openai_gets_nearest_reasoning_effort(monkeypatch, fake_snapshot):
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    gpt, claude = FakeOpenAI(), FakeClient()
    monkeypatch.setattr(openai_loop, "openai_client", lambda provider: gpt)
    monkeypatch.setattr(loop, "client", lambda: claude)
    with TestClient(app) as c:
        tools = {t["slug"]: t for t in c.get("/api/tools").json()}
        lead = role(c, "lead")
        sid = c.post("/api/sessions", json={"lead_model_tool_id": tools["gpt"]["id"]}).json()["id"]
        send(c, sid, "How does NVDA look?")
        assert "reasoning_effort" not in gpt.calls[0]  # nothing set: the vendor's default
        c.put(f"/api/team/{lead['id']}", json={"effort": "xhigh"})
        try:
            gpt.calls.clear()
            send(c, sid, "And the risks?")
            assert gpt.calls[0]["reasoning_effort"] == "high"  # xhigh -> OpenAI's highest
        finally:
            c.put(f"/api/team/{lead['id']}", json={"effort": None})
