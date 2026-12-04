"""Skill and scanner summaries: drafted with "Save as skill", generated on request, saved with the item."""
from fastapi.testclient import TestClient

from app.main import app
from app.summaries import SCANNER_SYSTEM, skill_context
from app.skill_draft import SYSTEM
from tests.test_response_actions import answered_session


def test_draft_includes_summary_and_source_session(monkeypatch):
    monkeypatch.setenv("MOCK_LLM", "1")
    with TestClient(app) as c:
        sid = answered_session(c, monkeypatch)
        d = c.post(f"/api/sessions/{sid}/skill-draft").json()
        assert d["summary"].startswith("## What it does") and d["source_session_id"] == sid
        d["slug"] = d["slug"] + "_sum"
        saved = c.post("/api/skills", json={k: v for k, v in d.items() if k != "drafted_with"}).json()
        assert saved["summary"] == d["summary"] and saved["source_session_id"] == sid


def test_generate_summaries(monkeypatch):
    monkeypatch.setenv("MOCK_LLM", "1")
    with TestClient(app) as c:
        skill = c.get("/api/skills").json()[0]
        r = c.post(f"/api/skills/{skill['id']}/summary", json={}).json()
        assert "## How it evaluates" in r["summary"] and r["drafted_with"] == "mock"
        assert c.get(f"/api/skills/{skill['id']}").json()["summary"] == skill["summary"]  # not saved by itself
        sc = c.get("/api/screeners").json()[0]
        assert "## How it screens" in c.post(f"/api/screeners/{sc['id']}/summary").json()["summary"]
        assert c.post("/api/skills/999999/summary", json={}).status_code == 404


def test_prompts_ask_for_approach_and_output():
    assert "weight" in SYSTEM and "What you get back" in SYSTEM and "never invent" in SYSTEM
    assert "How it screens" in SCANNER_SYSTEM


def test_skill_context_names_model_sources_and_scanner():
    from sqlmodel import Session, select

    from app.db import engine
    from app.models import Screener, Skill

    with TestClient(app), Session(engine) as db:
        sc = db.exec(select(Screener)).first()
        sk = Skill(slug="ctx_test", name="Ctx", prompt_template="Rank {ticker}", params=[{"name": "ticker"}],
                   screener_id=sc.id)
        ctx = skill_context(db, sk)
        assert "Rank {ticker}" in ctx and "Research default" in ctx and sc.name in ctx and "full team" in ctx
