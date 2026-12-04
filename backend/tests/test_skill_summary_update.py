"""The written Option Strategy Selector summary is filled into that saved skill once."""
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.db import engine
from app.main import app
from app.models import DismissedDefault, Skill
from app.seed import CONTENT, apply_skill_summaries


def test_fills_once_and_keeps_later_edits():
    with TestClient(app), Session(engine) as db:
        for d in db.exec(select(DismissedDefault).where(DismissedDefault.kind == "summary_update")).all():
            db.delete(d)
        k = Skill(slug="options_strategy_selector_t", name="Options Strategy Selector", prompt_template="x", summary="old")
        other = Skill(slug="other_t", name="Something else", prompt_template="x", summary="keep")
        db.add(k); db.add(other); db.commit()
        apply_skill_summaries(db)
        db.refresh(k); db.refresh(other)
        assert k.summary.startswith("> **Option Strategy Selector**") and "## 7. Choosing the top 3" in k.summary
        assert other.summary == "keep"
        k.summary = "my edit"; db.add(k); db.commit()
        apply_skill_summaries(db)  # already applied: your edit stays
        db.refresh(k)
        assert k.summary == "my edit"
        assert (CONTENT / "option_strategy_selector.md").exists()
