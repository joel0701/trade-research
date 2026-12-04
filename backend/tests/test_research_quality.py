"""Faster, better-grounded research: tool cache, the date and market clock, the specialist report format,
a Lead system prompt that stays cached, Auto effort per question, and the Strategy Optimizer building
on the rest of the team's findings."""
import asyncio
import json
from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.agents import loop
from app.db import engine
from app.llm.convert import to_claude_messages, to_openai_messages
from app.llm.effort import auto_effort
from app.main import app
from app.market_time import ET, market_clock
from app.models import Message, Role
from app.seed import OLD_ROLE_PROMPTS, ensure_role_prompts
from app.tools import cache
from tests.test_orchestrator import FakeClient, msg


def send(c, sid, text):
    with c.stream("POST", f"/api/sessions/{sid}/messages", json={"text": text}) as r:
        assert r.status_code == 200, r.read()
        return [json.loads(line[6:]) for line in r.iter_lines() if line.startswith("data: ")]


def role(c, slug):
    return next(r for r in c.get("/api/team").json() if r["slug"] == slug)


@pytest.fixture
def fake_snapshot(monkeypatch):
    calls = []

    async def snap(ticker):
        calls.append(ticker)
        return json.dumps({"ticker": ticker, "close": 100})
    from app.tools import python_tools
    monkeypatch.setattr(python_tools.PYTHON_TOOLS["technical_snapshot"], "fn", snap)
    return calls


# --- Tool cache ---------------------------------------------------------------------------------

def test_cache_reuses_results_within_ttl(monkeypatch):
    calls = []

    async def fetch(ticker):
        calls.append(ticker)
        return f"data {len(calls)}"

    async def go():
        a = await cache.cached("t", fetch, {"ticker": "nvda"}, 60)
        b = await cache.cached("t", fetch, {"ticker": " NVDA"}, 60)   # same symbol, other spelling
        c = await cache.cached("t", fetch, {"ticker": "AMD"}, 60)
        d = await cache.cached("t", fetch, {"ticker": "NVDA"}, 0)     # no ttl: always fetched
        return a, b, c, d

    a, b, c, d = asyncio.run(go())
    assert a == b == "data 1" and c == "data 2" and d == "data 3" and len(calls) == 3

    # Expired: fetched again.
    t = cache.time.monotonic()
    monkeypatch.setattr(cache.time, "monotonic", lambda: t + 61)
    assert asyncio.run(cache.cached("t", fetch, {"ticker": "NVDA"}, 60)) == "data 4"


def test_cache_shares_one_fetch_between_concurrent_calls():
    calls = []

    async def fetch(ticker):
        calls.append(ticker)
        await asyncio.sleep(0.05)
        return "chain"

    async def go():
        return await asyncio.gather(*(cache.cached("t", fetch, {"ticker": "SPY"}, 60) for _ in range(5)))

    assert asyncio.run(go()) == ["chain"] * 5 and calls == ["SPY"]


def test_cache_keeps_no_errors():
    calls = []

    async def fetch(ticker):
        calls.append(ticker)
        if len(calls) == 1:
            raise RuntimeError("rate limited")
        return "ok"

    with pytest.raises(RuntimeError):
        asyncio.run(cache.cached("t", fetch, {"ticker": "SPY"}, 60))
    assert asyncio.run(cache.cached("t", fetch, {"ticker": "SPY"}, 60)) == "ok" and len(calls) == 2


def test_specialists_share_a_cached_tool_result(monkeypatch, fake_snapshot):
    """Two questions in a row fetch NVDA's snapshot once (a follow-up within the tool's time limit)."""
    fake = FakeClient()
    monkeypatch.setattr(loop, "client", lambda: fake)
    with TestClient(app) as c:
        sid = c.post("/api/sessions", json={}).json()["id"]
        send(c, sid, "How does NVDA look?")
        send(c, sid, "And the trend again?")
        assert fake_snapshot == ["NVDA"]


# --- Date and market clock ----------------------------------------------------------------------

def test_market_clock():
    open_ = market_clock(datetime(2026, 12, 4, 10, 32, tzinfo=ET))
    assert open_.startswith("Friday 2026-12-04, 10:32 ET") and "open" in open_ and "previous session" not in open_
    weekend = market_clock(datetime(2026, 12, 5, 12, 0, tzinfo=ET))
    assert "Saturday" in weekend and "previous session" in weekend


def test_specialists_get_the_clock_and_report_format(monkeypatch, fake_snapshot):
    fake = FakeClient()
    monkeypatch.setattr(loop, "client", lambda: fake)
    with TestClient(app) as c:
        sid = c.post("/api/sessions", json={}).json()["id"]
        send(c, sid, "How does NVDA look?")
    spec = next(k for k in fake.calls if "Your team" not in k["system"])
    assert "Now: " in spec["system"] and " ET." in spec["system"]
    assert "## Findings" in spec["system"] and "## Gaps and conflicts" in spec["system"]


# --- The Lead's system prompt stays cached; per-question notes are system messages ----------------

def test_lead_system_prompt_is_the_same_every_turn(monkeypatch, fake_snapshot):
    fake = FakeClient()
    monkeypatch.setattr(loop, "client", lambda: fake)
    with TestClient(app) as c:
        sid = c.post("/api/sessions", json={}).json()["id"]
        send(c, sid, "How does NVDA look?")
        send(c, sid, "And the risks?")
    leads = [k for k in fake.calls if "Your team" in k["system"]]
    assert len({k["system"] for k in leads}) == 1
    assert "Current date and time" not in leads[0]["system"]
    last = leads[-1]["messages"]
    notes = [m for m in last if m["role"] == "system" and m["content"]]
    assert len(notes) == 2 and all("Current date and time:" in json.dumps(m["content"]) for m in notes)
    # Each note follows its question (and the earlier one is still there, word for word: the cache holds).
    first_note = next(m for m in leads[0]["messages"] if m["role"] == "system" and m["content"])
    assert notes[0] == first_note
    for i, m in enumerate(last):
        if m["role"] == "system" and m["content"]:
            assert last[i - 1]["role"] == "user"


def test_system_notes_fold_into_the_question_for_older_models():
    messages = [{"role": "user", "content": [{"type": "text", "text": "q"}]},
                {"role": "system", "content": [{"type": "text", "text": "Current date and time: x"}]},
                {"role": "system", "content": [{"type": "effort_change", "effort": "high"}]},
                {"role": "assistant", "content": [{"type": "text", "text": "a"}]}]
    sent, effort = to_claude_messages(messages, "claude-opus-5-5")
    assert [m["role"] for m in sent] == ["user", "system", "system", "assistant"] and effort
    assert sent[2] == {"role": "system", "content": [], "output_config": {"effort": "high"}}

    sent, effort = to_claude_messages(messages, "claude-sonnet-5")  # no mid-conversation system messages
    assert [m["role"] for m in sent] == ["user", "assistant"] and not effort
    assert "Current date and time: x" in json.dumps(sent[0]["content"])

    sent = to_openai_messages("sys", messages)
    assert [m["role"] for m in sent] == ["system", "user", "assistant"]
    assert "Current date and time: x" in json.dumps(sent[1]["content"])


def test_failed_turn_leaves_no_orphan_note():
    from app.agents.orchestrator import repair_history
    h = [{"role": "user", "content": [{"type": "text", "text": "q"}]},
         {"role": "system", "content": [{"type": "text", "text": "note"}]}]
    assert repair_history(h) == h[:1]


# --- Auto effort --------------------------------------------------------------------------------

def test_auto_effort_levels():
    assert auto_effort("How does NVDA look?")[0] == "medium"
    assert auto_effort("and why?", follow_up=True)[0] == "low"
    assert auto_effort("What about AMD?", follow_up=True)[0] == "medium"  # names a ticker: a new topic
    level, why = auto_effort("Compare NVDA, AMD, AVGO and TSM and recommend an options strategy for the best one")
    assert level == "high" and "tickers" in why


def test_auto_is_for_the_lead_only():
    with TestClient(app) as c:
        tech = role(c, "technical_analyst")
        r = c.put(f"/api/team/{tech['id']}", json={"effort": "auto"})
        assert r.status_code == 422 and "Lead" in r.json()["detail"]


def test_auto_lead_effort_changes_per_question(monkeypatch, fake_snapshot):
    fake = FakeClient()
    monkeypatch.setattr(loop, "client", lambda: fake)
    with TestClient(app) as c:
        lead = role(c, "lead")
        r = c.put(f"/api/team/{lead['id']}", json={"effort": "auto", "final_effort": None}).json()
        assert r["effort"] == "auto"
        try:
            sid = c.post("/api/sessions", json={}).json()["id"]
            send(c, sid, "Compare NVDA, AMD, AVGO and TSM and recommend an options strategy for the best one")
            send(c, sid, "why?")
            runs = [r for r in c.get(f"/api/sessions/{sid}/runs").json() if r["role_slug"] == "lead"]
            assert [r["effort"] for r in runs] == ["high", "low"]
        finally:
            c.put(f"/api/team/{lead['id']}", json={"effort": lead["effort"], "final_effort": lead["final_effort"]})
    leads = [k for k in fake.calls if "Your team" in k["system"]]
    # The top level stays at the model's own level; each change is a message kept in the conversation.
    assert {k["output_config"]["effort"] for k in leads} == {"high"}
    changes = [m["output_config"]["effort"] for m in leads[-1]["messages"] if m.get("output_config")]
    assert changes == ["low"]  # High is the model's level already: only Low needed a change
    assert "mid-conversation-output-config-2026-07-01" in leads[-1]["betas"]
    with Session(engine) as db:
        stored = db.exec(select(Message).where(Message.session_id == sid, Message.role == "system")).all()
        assert any(m.content == [{"type": "effort_change", "effort": "low"}] for m in stored)


# --- Strategy Optimizer runs after the rest of the team -------------------------------------------

class TeamClient(FakeClient):
    """The Lead asks the Strategy Optimizer and the Technical Analyst in one step (optimizer first)."""

    def respond(self, kw):
        is_lead = "Your team" in kw["system"]
        last = [m for m in kw["messages"] if m["role"] != "system"][-1]["content"]
        got_results = isinstance(last, list) and any(b.get("type") == "tool_result" for b in last)
        if is_lead and not got_results:
            return msg([{"type": "tool_use", "id": "tu_s", "name": "consult_strategy_optimizer",
                         "input": {"question": "Best trade on NVDA?"}},
                        {"type": "tool_use", "id": "tu_t", "name": "consult_technical_analyst",
                         "input": {"question": "Trend for NVDA?"}}], "tool_use")
        if is_lead:
            return msg([{"type": "text", "text": "Done."}], "end_turn")
        q = kw["messages"][0]["content"]
        text = "Uptrend above the 200-day." if q.startswith("Trend") else "Bull call spread."
        return msg([{"type": "text", "text": text}], "end_turn", "claude-sonnet-5-5")


def test_strategy_optimizer_builds_on_the_team(monkeypatch):
    fake = TeamClient()
    monkeypatch.setattr(loop, "client", lambda: fake)
    with TestClient(app) as c:
        assert role(c, "strategy_optimizer")["run_after_team"] is True
        sid = c.post("/api/sessions", json={}).json()["id"]
        send(c, sid, "What's the best trade on NVDA?")
    specs = [k["messages"][0]["content"] for k in fake.calls if "Your team" not in k["system"]]
    assert specs[0].startswith("Trend") and specs[1].startswith("Best trade")
    assert "Findings from the team" in specs[1] and "Uptrend above the 200-day." in specs[1]
    lead = next(k for k in fake.calls if "Your team" in k["system"])
    assert "after the other specialists" in lead["system"]
    # The Lead's tool results keep the order it asked in.
    results = next(k for k in fake.calls if "Your team" in k["system"] and k is not lead)["messages"]
    results = [m for m in results if m["role"] != "system"][-1]["content"]
    assert [b["tool_use_id"] for b in results if b.get("type") == "tool_result"] == ["tu_s", "tu_t"]


# --- Built-in role prompts are updated only if unchanged -------------------------------------------

def test_role_prompt_migration():
    with Session(engine) as db:
        lead = db.exec(select(Role).where(Role.slug == "lead")).one()
        sector = db.exec(select(Role).where(Role.slug == "sector_mapper")).one()
        new_lead, new_sector = lead.system_prompt, sector.system_prompt
        lead.system_prompt = OLD_ROLE_PROMPTS["lead"]
        sector.system_prompt = "My own prompt."
        db.add(lead), db.add(sector), db.commit()
        ensure_role_prompts(db)
        db.refresh(lead), db.refresh(sector)
        assert lead.system_prompt == new_lead != OLD_ROLE_PROMPTS["lead"]
        assert sector.system_prompt == "My own prompt."
        sector.system_prompt = new_sector
        db.add(sector), db.commit()
