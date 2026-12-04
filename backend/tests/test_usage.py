"""Profile → Usage: one row per session, priced per model, kept through Trash and permanent deletion."""
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.db import engine
from app.main import app
from app.models import ChatSession, Run, Tool, now
from tests.test_response_actions import answered_session


def _row(c, sid):
    return next(r for r in c.get("/api/usage").json()["items"] if r["session_id"] == sid)


def _priced_model(db: Session) -> tuple[str, str]:
    for t in db.exec(select(Tool).where(Tool.kind == "model")).all():
        if t.config.get("model_id") and t.config.get("price_input") is not None:
            return t.config["model_id"], t.name
    raise AssertionError("no priced model seeded")


def test_usage_survives_trash_and_permanent_delete(monkeypatch):
    with TestClient(app) as c:
        sid = answered_session(c, monkeypatch)
        with Session(engine) as db:
            mid, name = _priced_model(db)
            db.add(Run(session_id=sid, role_slug="lead", model=mid, status="ok", finished_at=now(),
                       usage={"input_tokens": 1_000_000, "output_tokens": 0}))
            db.commit()
        row = _row(c, sid)
        assert row["kind"] == "prompt" and row["status"] == "active" and row["prompt"]
        assert row["cost"] > 0 and row["last_response_at"] and any(m["name"] == name for m in row["models"])
        cost = row["cost"]

        c.delete(f"/api/sessions/{sid}")
        assert _row(c, sid)["status"] == "trash"
        assert c.post("/api/trash/purge", json={"ids": [sid]}).json()["deleted"] == 1
        with Session(engine) as db:
            assert db.get(ChatSession, sid) is None
        row = _row(c, sid)
        assert row["status"] == "deleted" and row["cost"] == cost and row["deleted_at"]


def test_multiple_models_listed_with_their_costs(monkeypatch):
    with TestClient(app) as c:
        sid = answered_session(c, monkeypatch)
        with Session(engine) as db:
            priced = [t for t in db.exec(select(Tool).where(Tool.kind == "model")).all()
                      if t.config.get("model_id") and t.config.get("price_input") is not None][:2]
            for t in priced:
                db.add(Run(session_id=sid, role_slug="lead", model=t.config["model_id"], status="ok",
                           finished_at=now(), usage={"input_tokens": 1000, "output_tokens": 500}))
            db.commit()
        row = _row(c, sid)
        assert row["model"] == "Multiple"
        assert len(row["models"]) >= 2
        assert abs(sum(m["cost"] or 0 for m in row["models"]) - row["cost"]) < 1e-6
