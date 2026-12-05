"""End-to-end Lead -> specialist -> tool flow against a fake Claude client."""
import json

from anthropic.types.beta import BetaMessage
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.agents import loop
from app.agents.orchestrator import repair_history
from app.db import engine
from app.main import app
from app.models import Message, Run


def msg(content, stop_reason, model="claude-opus-5-5"):
    return BetaMessage.model_validate({
        "id": "msg_1", "type": "message", "role": "assistant", "model": model, "content": content,
        "stop_reason": stop_reason, "stop_sequence": None,
        "usage": {"input_tokens": 10, "output_tokens": 5},
    })


class FakeStream:
    def __init__(self, message):
        self.message = message

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    def __aiter__(self):
        async def gen():
            for b in self.message.content:
                if b.type == "text":
                    yield type("E", (), {"type": "content_block_delta",
                                         "delta": type("D", (), {"type": "text_delta", "text": b.text})()})()
        return gen()

    async def get_final_message(self):
        return self.message


class FakeClient:
    """Lead asks the technical analyst; the analyst calls a tool; both then answer."""

    def __init__(self):
        self.calls = []
        outer = self

        class Messages:
            def stream(self, **kw):
                outer.calls.append(kw)
                return FakeStream(outer.respond(kw))

        self.beta = type("B", (), {"messages": Messages()})()

    def respond(self, kw):
        is_lead = "Your team" in kw["system"]
        last = [m for m in kw["messages"] if m["role"] != "system"][-1]["content"]
        got_results = isinstance(last, list) and any(b.get("type") == "tool_result" for b in last)
        if is_lead and not got_results:
            return msg([{"type": "text", "text": "Checking the chart."},
                        {"type": "tool_use", "id": "tu_1", "name": "consult_technical_analyst",
                         "input": {"question": "Trend for NVDA?"}}], "tool_use")
        if is_lead:
            return msg([{"type": "text", "text": "NVDA is in an uptrend."}], "end_turn")
        names = {d.get("name") for d in kw.get("tools", [])}
        called = [b.get("name") for m in kw["messages"] if m["role"] == "assistant" and isinstance(m["content"], list)
                  for b in m["content"] if isinstance(b, dict) and b.get("type") == "tool_use"]
        if "use_providers" in names and "technical_snapshot" not in names and "use_providers" not in called:
            # Picks providers from its catalog first (Yahoo has the snapshot).
            return msg([{"type": "tool_use", "id": "tu_p", "name": "use_providers",
                         "input": {"providers": ["yahoo"], "reason": "daily prices"}}], "tool_use", "claude-sonnet-5-5")
        if "technical_snapshot" not in called and (not got_results or "technical_snapshot" in names):
            return msg([{"type": "tool_use", "id": "tu_2", "name": "technical_snapshot",
                         "input": {"ticker": "NVDA"}}], "tool_use", "claude-sonnet-5-5")
        return msg([{"type": "text", "text": "Above 50 and 200 day averages."}], "end_turn", "claude-sonnet-5-5")


def test_full_turn(monkeypatch):
    fake = FakeClient()
    monkeypatch.setattr(loop, "client", lambda: fake)

    async def fake_snapshot(ticker):
        return json.dumps({"ticker": ticker, "close": 100})

    from app.tools import python_tools
    monkeypatch.setattr(python_tools.PYTHON_TOOLS["technical_snapshot"], "fn", fake_snapshot)

    with TestClient(app) as c:
        sid = c.post("/api/sessions", json={}).json()["id"]
        with c.stream("POST", f"/api/sessions/{sid}/messages", json={"text": "How does NVDA look?"}) as r:
            events = [json.loads(line[6:]) for line in r.iter_lines() if line.startswith("data: ")]
        types = [e["type"] for e in events]
        assert "specialist_start" in types and "specialist_end" in types and types[-1] == "done", events

        chat = c.get(f"/api/sessions/{sid}").json()
        assert chat["title"] == "How does NVDA look?"
        assert chat["running"] is False  # cleared when the turn finished
        # The interim "Checking the chart." note is hidden; only the final answer shows.
        assert [m["text"] for m in chat["messages"]] == ["How does NVDA look?", "NVDA is in an uptrend."]

        runs = c.get(f"/api/sessions/{sid}/runs").json()
        spec = next(r for r in runs if r["role_slug"] == "technical_analyst")
        # It picked providers from its catalog, then fetched the snapshot.
        assert spec["status"] == "ok" and [t["name"] for t in spec["tool_calls"]] == ["use_providers", "technical_snapshot"]
        assert not spec["tool_calls"][1]["is_error"]
        lead_run = next(r for r in runs if r["role_slug"] == "lead")
        assert chat["messages"][-1]["run_id"] == lead_run["id"]
        assert spec["parent_run_id"] == lead_run["id"]
        assert lead_run["model"] == "claude-opus-5-5" and spec["model"] == "claude-sonnet-5-5"
        assert lead_run["usage"]["input_tokens"] > 0 and spec["finished_at"]

    # Lead used Opus with thinking + fallbacks; the specialist used Sonnet.
    lead_call = next(k for k in fake.calls if "Your team" in k["system"])
    assert lead_call["model"] == "claude-opus-5-5" and lead_call["fallbacks"] == "default"
    assert lead_call["thinking"]["type"] == "adaptive"
    assert any(k["model"] == "claude-sonnet-5-5" for k in fake.calls)

    # Full history (incl. hidden tool plumbing) is persisted for continuation.
    with Session(engine) as db:
        rows = db.exec(select(Message).where(Message.session_id == sid).order_by(Message.id)).all()
        # The planning level (Medium), the question, its system note (date and time), the Lead's tool use and
        # the results, the raise to High for the final analysis, then the answer.
        assert [m.role for m in rows] == ["system", "user", "system", "assistant", "user", "system", "assistant"]
        assert rows[0].content == [{"type": "effort_change", "effort": "medium"}]
        assert rows[2].visible is False and "Current date and time:" in rows[2].content[0]["text"]
        assert rows[4].visible is False and rows[5].content == [{"type": "effort_change", "effort": "high"}]
        assert db.exec(select(Run).where(Run.session_id == sid)).all()


def test_repair_history_drops_unanswered_tool_use():
    h = [{"role": "user", "content": [{"type": "text", "text": "q"}]},
         {"role": "assistant", "content": [{"type": "tool_use", "id": "x", "name": "t", "input": {}}]}]
    assert repair_history(h) == h[:1]


def test_busy_session_rejects_second_question_and_delete():
    from app.agents.orchestrator import ACTIVE_SESSIONS

    with TestClient(app) as c:
        sid = c.post("/api/sessions", json={}).json()["id"]
        ACTIVE_SESSIONS.add(sid)  # simulate a turn in progress
        try:
            assert c.get(f"/api/sessions/{sid}").json()["running"] is True
            assert any(s["id"] == sid and s["running"] for s in c.get("/api/sessions").json())
            assert c.post(f"/api/sessions/{sid}/messages", json={"text": "again"}).status_code == 409
            assert c.delete(f"/api/sessions/{sid}").status_code == 409
        finally:
            ACTIVE_SESSIONS.discard(sid)
        assert c.get(f"/api/sessions/{sid}").json()["running"] is False


def test_interrupted_runs_marked_on_startup():
    from app.agents.orchestrator import mark_interrupted_runs
    from app.models import ChatSession

    with Session(engine) as db:
        chat = ChatSession()
        db.add(chat)
        db.commit()
        db.refresh(chat)
        db.add(Run(session_id=chat.id, role_slug="lead"))  # left 'running' by a crash
        db.commit()
    assert mark_interrupted_runs() >= 1
    with Session(engine) as db:
        assert not db.exec(select(Run).where(Run.status == "running")).all()
