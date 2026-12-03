"""Deleting a session moves it to Trash; Trash lists, searches, restores and deletes for good."""
from datetime import timedelta

from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.db import engine
from app.main import app
from app.models import ChatSession, Message, Run, now
from tests.test_response_actions import answered_session


def _ids(c, **params):
    return [r["id"] for r in c.get("/api/trash", params=params).json()["items"]]


def test_delete_moves_to_trash_and_restore_brings_it_back(monkeypatch):
    with TestClient(app) as c:
        sid = answered_session(c, monkeypatch)
        assert c.delete(f"/api/sessions/{sid}").json()["trashed"] is True
        assert sid not in [r["id"] for r in c.get("/api/sessions").json()]
        chat = c.get(f"/api/sessions/{sid}").json()  # still readable, for review
        assert chat["deleted_at"] and chat["messages"]
        assert c.post(f"/api/sessions/{sid}/messages", json={"text": "more?"}).status_code == 409

        body = c.get("/api/trash").json()
        row = next(r for r in body["items"] if r["id"] == sid)
        assert row["messages"] >= 2 and row["bytes"] > 0
        assert body["usage"]["trash_bytes"] >= row["bytes"] and body["usage"]["db_bytes"] > body["usage"]["trash_bytes"]

        assert c.post("/api/trash/restore", json={"ids": [sid]}).json()["restored"] == 1
        assert sid in [r["id"] for r in c.get("/api/sessions").json()]
        assert sid not in _ids(c)


def test_search_age_filter_and_permanent_delete(monkeypatch):
    with TestClient(app) as c:
        old = answered_session(c, monkeypatch)
        new = answered_session(c, monkeypatch)
        for sid in (old, new):
            c.delete(f"/api/sessions/{sid}")
        with Session(engine) as db:
            chat = db.get(ChatSession, old)
            chat.deleted_at = now() - timedelta(days=40)
            chat.updated_at = now() - timedelta(days=45)
            chat.title = "Semis outlook"
            db.add(chat)
            db.commit()

        assert old in _ids(c, q="semis") and new not in _ids(c, q="semis")  # title
        assert {old, new} <= set(_ids(c, q="nvda"))                             # message text
        assert old in _ids(c, older_than_days=30) and new not in _ids(c, older_than_days=30)
        assert old in _ids(c, older_than_days=42, age_by="active") and old not in _ids(c, older_than_days=42)

        # Only sessions in Trash can be deleted for good.
        live = answered_session(c, monkeypatch)
        r = c.post("/api/trash/purge", json={"ids": [old, live]}).json()
        assert r["deleted"] == 1
        assert c.get(f"/api/sessions/{old}").status_code == 404
        assert c.get(f"/api/sessions/{live}").status_code == 200
        with Session(engine) as db:
            assert not db.exec(select(Message).where(Message.session_id == old)).all()
            assert not db.exec(select(Run).where(Run.session_id == old)).all()

        assert c.post("/api/trash/compact").json()["usage"]["free_bytes"] == 0
