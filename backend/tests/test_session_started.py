"""A question's stream starts with "started", by which time the session is listed with its title."""
from fastapi.testclient import TestClient

from app.main import app
from tests.test_response_actions import answered_session
from tests.test_vendors import ask


def test_stream_starts_with_started_and_session_is_listed(monkeypatch):
    with TestClient(app) as c:
        sid = answered_session(c, monkeypatch)
        events = ask(c, sid, "And the risks for AMD?")
        assert events[0]["type"] == "started" and events[-1]["type"] == "done"
        row = next(r for r in c.get("/api/sessions").json() if r["id"] == sid)
        assert row["title"] == "How does NVDA look?"
