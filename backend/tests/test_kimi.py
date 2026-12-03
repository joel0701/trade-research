"""Kimi (Moonshot): key gating, reasoning_content sent back with tool calls, never sent to Claude."""
import json
from types import SimpleNamespace as NS

from fastapi.testclient import TestClient

from app.agents import loop
from app.llm import openai_loop
from app.llm.convert import to_openai_messages
from app.main import app
from tests.test_orchestrator import FakeClient
from tests.test_vendors import ask, ids

THOUGHT = "I need the latest close for NVDA."


def chunk(content=None, reasoning=None, tool=None, finish=None):
    tcs = [NS(index=0, id=tool[0], function=NS(name=tool[1], arguments=tool[2]))] if tool else None
    return NS(choices=[NS(delta=NS(content=content, reasoning_content=reasoning, tool_calls=tcs),
                          finish_reason=finish)], usage=None)


class FakeKimi:
    """Rejects a tool-call turn sent back without its reasoning_content."""

    def __init__(self):
        self.calls = []
        outer = self

        class Completions:
            async def create(self, **kw):
                outer.calls.append(kw)
                for m in kw["messages"]:
                    if m.get("tool_calls") and m.get("reasoning_content") != THOUGHT:
                        raise RuntimeError("400 reasoning_content is missing in assistant tool call message")
                return outer.stream(kw)

        self.chat = NS(completions=Completions())

    async def stream(self, kw):
        if not any(m["role"] == "tool" for m in kw["messages"][-2:]):
            for c in [chunk(reasoning="I need the latest "), chunk(reasoning="close for NVDA."),
                      chunk(tool=("t1", "consult_technical_analyst", '{"question": "NVDA close?"}')),
                      chunk(finish="tool_calls")]:
                yield c
        else:
            for c in [chunk(reasoning="Got it."), chunk(content="NVDA closed at 100."), chunk(finish="stop")]:
                yield c


def test_kimi_needs_its_key(monkeypatch):
    with TestClient(app) as c:
        kimi = next(m for m in c.get("/api/models").json() if m["slug"] == "kimi")
        assert kimi["available"] is False and kimi["key_env"] == "MOONSHOT_API_KEY"
        monkeypatch.setenv("MOONSHOT_API_KEY", "test")
        kimi = next(m for m in c.get("/api/models").json() if m["slug"] == "kimi")
        assert kimi["available"] is True and kimi["config"]["price_input"] == 3


def test_reasoning_round_trip_and_switch_to_claude(monkeypatch):
    monkeypatch.setenv("MOONSHOT_API_KEY", "test")
    kimi, claude = FakeKimi(), FakeClient()
    monkeypatch.setattr(openai_loop, "openai_client", lambda provider: kimi)
    monkeypatch.setattr(loop, "client", lambda: claude)

    async def fake_snapshot(ticker):
        return json.dumps({"ticker": ticker, "close": 100})
    from app.tools import python_tools
    monkeypatch.setattr(python_tools.PYTHON_TOOLS["technical_snapshot"], "fn", fake_snapshot)

    with TestClient(app) as c:
        t = ids(c)
        sid = c.post("/api/sessions", json={"lead_model_tool_id": t["kimi"]}).json()["id"]
        events = ask(c, sid, "What is NVDA's closing price?")
        assert not [e for e in events if e["type"] == "error"], events
        assert kimi.calls[0]["model"] == "kimi-k3"
        chat = c.get(f"/api/sessions/{sid}").json()["messages"]
        assert chat[-1]["text"] == "NVDA closed at 100."  # the reasoning isn't shown as the answer

        ask(c, sid, "And yesterday?")  # history from the stored session still carries the reasoning
        assert not [m for m in kimi.calls[-1]["messages"] if m.get("tool_calls") and not m.get("reasoning_content")]

        c.patch(f"/api/sessions/{sid}", json={"lead_model_tool_id": t["opus"]})
        claude.calls.clear()
        ask(c, sid, "And the risks?")
        lead_call = next(k for k in claude.calls if "Your team" in k["system"])
        sent = json.dumps(lead_call["messages"])
        assert "vendor_reasoning" not in sent and THOUGHT not in sent


def test_other_vendors_never_get_reasoning_content():
    msgs = [{"role": "user", "content": "q"},
            {"role": "assistant", "content": [{"type": "vendor_reasoning", "text": THOUGHT},
                                              {"type": "tool_use", "id": "t1", "name": "x", "input": {}}]},
            {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "ok"}]}]
    assert "reasoning_content" not in to_openai_messages("s", msgs)[2]
    assert to_openai_messages("s", msgs, echo_reasoning=True)[2]["reasoning_content"] == THOUGHT
