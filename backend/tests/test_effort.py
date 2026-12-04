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


def test_lead_plans_at_medium_and_raises_the_final_analysis(monkeypatch, fake_snapshot):
    """The built-in Lead: Opus · Medium to plan and consult, High once the specialists have reported."""
    fake = FakeClient()
    monkeypatch.setattr(loop, "client", lambda: fake)
    with TestClient(app) as c:
        sid = c.post("/api/sessions", json={}).json()["id"]
        send(c, sid, "How does NVDA look?")
        assert lead_efforts(fake) == ["medium", "high"]       # plan + consult, then the final analysis
        assert set(specialist_efforts(fake)) == {"medium"}    # Technical Analyst on Sonnet: "medium"
        runs = {r["role_slug"]: r for r in c.get(f"/api/sessions/{sid}/runs").json()}
        assert runs["lead"]["effort"] == "medium → high" and runs["technical_analyst"]["effort"] == "medium"
        # Same model, and the raise is a message added at the end: the cached conversation stays valid.
        first, final = [k for k in fake.calls if "Your team" in k["system"]]
        assert first["model"] == final["model"] and first["output_config"] == final["output_config"]
        assert final["messages"][:len(first["messages"])] == first["messages"]
        # The next question goes back to Medium (and up again for its final analysis).
        n = len(lead_efforts(fake))
        send(c, sid, "And the risks?")
        assert lead_efforts(fake)[n:] == ["medium", "high"]


def test_final_analysis_is_not_raised_without_specialists_or_below_the_plan(monkeypatch, fake_snapshot):
    from tests.test_orchestrator import msg

    class Direct(FakeClient):  # the Lead answers without consulting anyone
        def respond(self, kw):
            return msg([{"type": "text", "text": "NVDA is fine."}], "end_turn")

    fake = Direct()
    monkeypatch.setattr(loop, "client", lambda: fake)
    with TestClient(app) as c:
        sid = c.post("/api/sessions", json={}).json()["id"]
        send(c, sid, "Quick one: what's NVDA's ticker?")
        assert lead_efforts(fake) == ["medium"]
        runs = {r["role_slug"]: r for r in c.get(f"/api/sessions/{sid}/runs").json()}
        assert runs["lead"]["effort"] == "medium"
    from app.llm.choices import final_level
    opus = {"provider": "anthropic", "model_id": "claude-opus-5-5"}
    assert final_level(opus, "medium", "high") == "high"
    assert final_level(opus, "max", "high") is None              # already above: no raise
    assert final_level({"provider": "anthropic", "model_id": "claude-haiku-4-5"}, "medium", "high") is None


def test_final_effort_is_checked_against_the_model():
    with TestClient(app) as c:
        models = {m["slug"]: m for m in c.get("/api/models").json()}
        lead = role(c, "lead")
        assert lead["final_effort"] == "high"
        assert models["opus"]["message_effort"] is True and models["gpt"]["message_effort"] is False
        r = c.put(f"/api/team/{lead['id']}", json={"model_tool_id": models["gpt"]["id"], "effort": "low",
                                                   "final_effort": "max"})
        assert r.status_code == 422 and "low, medium, high" in r.json()["detail"]
        assert c.put(f"/api/team/{lead['id']}", json={"final_effort": "auto"}).status_code == 422
        assert c.put(f"/api/team/{lead['id']}", json={"final_effort": "High"}).json()["final_effort"] == "high"


def test_team_member_picks_model_and_effort(monkeypatch, fake_snapshot):
    """A member's model + effort is one choice: a model at one of its levels."""
    fake = FakeClient()
    monkeypatch.setattr(loop, "client", lambda: fake)
    with TestClient(app) as c:
        models = {m["slug"]: m for m in c.get("/api/models").json()}
        lead, tech = role(c, "lead"), role(c, "technical_analyst")
        r = c.put(f"/api/team/{lead['id']}", json={"model_tool_id": models["opus"]["id"], "effort": "Medium",
                                                   "final_effort": None})
        assert r.status_code == 200 and r.json()["effort"] == "medium"
        c.put(f"/api/team/{tech['id']}", json={"model_tool_id": models["sonnet"]["id"], "effort": "low"})
        try:
            sid = c.post("/api/sessions", json={}).json()["id"]
            send(c, sid, "How does NVDA look?")
            assert set(lead_efforts(fake)) == {"medium"}
            assert set(specialist_efforts(fake)) == {"low"}
        finally:
            c.put(f"/api/team/{lead['id']}", json={"model_tool_id": lead["model_tool_id"], "effort": lead["effort"],
                                                   "final_effort": lead["final_effort"]})
            c.put(f"/api/team/{tech['id']}", json={"model_tool_id": tech["model_tool_id"], "effort": tech["effort"]})


def test_a_default_carries_its_own_effort(monkeypatch, fake_snapshot):
    """Members on a default follow its model and effort; changing the default in Settings changes them."""
    fake = FakeClient()
    monkeypatch.setattr(loop, "client", lambda: fake)
    with TestClient(app) as c:
        tech = role(c, "technical_analyst")
        models = {m["slug"]: m for m in c.get("/api/models").json()}
        assert tech["model_tool_id"] == models["default_mid"]["id"] and tech["effort"] is None
        assert models["default_mid"]["effort"] == "medium" and models["default_mid"]["efforts"] == []
        # An effort on a default is refused: the default has its own.
        assert c.put(f"/api/team/{tech['id']}", json={"effort": "high"}).status_code == 422
        assert c.put("/api/profile", json={"model_mid_effort": "high"}).status_code == 200
        try:
            sid = c.post("/api/sessions", json={}).json()["id"]
            send(c, sid, "How does NVDA look?")
            assert set(specialist_efforts(fake)) == {"high"}
            assert c.get("/api/models").json() and next(
                m for m in c.get("/api/models").json() if m["slug"] == "default_mid")["effort"] == "high"
            # A level the default's model doesn't take is refused.
            assert c.put("/api/profile", json={"model_mid_effort": "turbo"}).status_code == 422
        finally:
            c.put("/api/profile", json={"model_mid_effort": "medium"})


def test_skill_effort_for_its_run_only(monkeypatch, fake_snapshot):
    """A skill's model + effort runs its answer; follow-ups go back to the Lead's choice."""
    fake = FakeClient()
    monkeypatch.setattr(loop, "client", lambda: fake)
    with TestClient(app) as c:
        models = {m["slug"]: m for m in c.get("/api/models").json()}
        skill = next(s for s in c.get("/api/skills").json() if s["slug"] == "full_analysis")
        r = c.put(f"/api/skills/{skill['id']}", json={"lead_model_tool_id": models["opus"]["id"], "effort": "max"})
        assert r.status_code == 200
        try:
            r = c.post(f"/api/skills/{skill['id']}/run", json={"params": {"ticker": "AAPL"}}).json()
            send(c, r["session_id"], r["prompt"])
            n = len(lead_efforts(fake))
            assert set(lead_efforts(fake)) == {"max"}  # already above the Lead's final level: no raise
            assert set(specialist_efforts(fake)) == {"medium"}  # specialists keep their own choice
            send(c, r["session_id"], "And the risks?")
            assert lead_efforts(fake)[n:] == ["medium", "high"]  # the Lead: Opus · Medium, final analysis High
        finally:
            c.put(f"/api/skills/{skill['id']}", json={"lead_model_tool_id": skill["lead_model_tool_id"],
                                                       "effort": skill["effort"]})


def test_research_picker_sets_model_and_effort(monkeypatch, fake_snapshot):
    fake = FakeClient()
    monkeypatch.setattr(loop, "client", lambda: fake)
    with TestClient(app) as c:
        models = {m["slug"]: m for m in c.get("/api/models").json()}
        sid = c.post("/api/sessions", json={"lead_model_tool_id": models["sonnet"]["id"], "lead_effort": "low"}).json()["id"]
        send(c, sid, "How does NVDA look?")
        lead = [k for k in fake.calls if "Your team" in k["system"]]
        assert {k["model"] for k in lead} == {"claude-sonnet-5-5"} and lead_efforts(fake) == ["low", "high"]
        r = c.patch(f"/api/sessions/{sid}", json={"lead_model_tool_id": models["sonnet"]["id"], "lead_effort": "auto"})
        assert r.status_code == 200 and r.json()["lead_effort"] == "auto"
        # An effort the model doesn't take is refused (GPT takes low/medium/high).
        assert c.patch(f"/api/sessions/{sid}", json={"lead_model_tool_id": models["gpt"]["id"],
                                                     "lead_effort": "xhigh"}).status_code == 422


def test_no_effort_anywhere_sends_none(monkeypatch, fake_snapshot):
    """No hidden default: a model without an effort uses the vendor's own default."""
    fake = FakeClient()
    monkeypatch.setattr(loop, "client", lambda: fake)
    with TestClient(app) as c:
        opus = next(t for t in c.get("/api/tools").json() if t["slug"] == "opus")
        r = c.put(f"/api/tools/{opus['id']}", json={"config": {**opus["config"], "effort": ""}})
        assert r.status_code == 200 and r.json()["config"]["effort"] is None
        c.put("/api/profile", json={"model_high_effort": None})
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
            c.put("/api/profile", json={"model_high_effort": "high"})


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


def test_openai_gets_its_reasoning_effort(monkeypatch, fake_snapshot):
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    gpt, claude = FakeOpenAI(), FakeClient()
    monkeypatch.setattr(openai_loop, "openai_client", lambda provider: gpt)
    monkeypatch.setattr(loop, "client", lambda: claude)
    with TestClient(app) as c:
        tools = {t["slug"]: t for t in c.get("/api/tools").json()}
        sid = c.post("/api/sessions", json={"lead_model_tool_id": tools["gpt"]["id"]}).json()["id"]
        send(c, sid, "How does NVDA look?")
        assert "reasoning_effort" not in gpt.calls[0]  # no level chosen and none set on the model
        c.patch(f"/api/sessions/{sid}", json={"lead_model_tool_id": tools["gpt"]["id"], "lead_effort": "high"})
        gpt.calls.clear()
        send(c, sid, "And the risks?")
        assert gpt.calls[0]["reasoning_effort"] == "high"


def test_models_offer_curated_levels():
    from app.llm.choices import fit, supported_efforts
    with TestClient(app) as c:
        m = {x["slug"]: x for x in c.get("/api/models").json()}
        assert m["haiku"]["efforts_supported"] == ["low", "medium", "high", "xhigh", "max"]
        assert m["haiku"]["efforts"] == ["low", "medium"] and m["opus"]["efforts"] == ["medium", "high", "max"]
        assert m["gpt"]["efforts"] == ["low", "medium", "high"] and m["grok"]["efforts"] == []
        # Only levels the model takes can be offered.
        haiku = next(t for t in c.get("/api/tools").json() if t["slug"] == "haiku")
        r = c.put(f"/api/tools/{haiku['id']}", json={"config": {**haiku["config"], "efforts": ["low", "high", "medium"]}})
        assert r.status_code == 200 and r.json()["config"]["efforts"] == ["low", "medium", "high"]
        c.put(f"/api/tools/{haiku['id']}", json={"config": haiku["config"]})
    # Older Claude models take fewer levels; a level a model lacks becomes the nearest it takes.
    assert supported_efforts({"provider": "anthropic", "model_id": "claude-sonnet-4-6"}) == ["low", "medium", "high", "max"]
    assert supported_efforts({"provider": "anthropic", "model_id": "claude-haiku-4-5"}) == []
    assert fit({"provider": "anthropic", "model_id": "claude-sonnet-4-6"}, "xhigh") == "max"
    assert fit({"provider": "openai", "model_id": "gpt-5"}, "max") == "high"


def test_built_in_team_choices():
    with TestClient(app) as c:
        m = {x["id"]: x["slug"] for x in c.get("/api/models").json()}
        team = {r["slug"]: (m[r["model_tool_id"]], r["effort"]) for r in c.get("/api/team").json()}
        assert team["lead"] == ("opus", "medium") and team["sector_mapper"] == ("default_low", None)
        assert next(r for r in c.get("/api/team").json() if r["slug"] == "lead")["final_effort"] == "high"
        assert team["research_agent"] == ("sonnet", "high") and team["news_analyst"] == ("sonnet", "low")
        assert team["finance_analyst"] == ("default_mid", None)
