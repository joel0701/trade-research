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


def test_adds_depth_input_and_prompt_section_once():
    from app.api.launch import render
    from app.seed import apply_skill_inputs

    with TestClient(app), Session(engine) as db:
        for d in db.exec(select(DismissedDefault).where(DismissedDefault.kind == "input_update")).all():
            db.delete(d)
        k = Skill(slug="oss_depth_t", name="Option Strategy Selector", prompt_template="Analyse {ticker}.",
                  params=[{"name": "ticker", "label": "Ticker", "default": ""}])
        db.add(k); db.commit()
        apply_skill_inputs(db)
        db.refresh(k)
        depth = [p for p in k.params if p["name"] == "depth"]
        assert depth and depth[0]["options"] == ["Quick", "Deep Scan"] and depth[0]["default"] == "Quick"
        assert "## Analysis depth: {depth}" in k.prompt_template and k.prompt_template.startswith("Analyse {ticker}.")
        out = render(k.prompt_template, {"ticker": "XYZ", "depth": "Deep Scan"}, k.params)
        assert "## Analysis depth: **Deep Scan**" in out
        assert "Analysis depth: **Quick**" in render(k.prompt_template, {"ticker": "XYZ"}, k.params)  # the default
        k.params = [p for p in k.params if p["name"] != "depth"]; db.add(k); db.commit()
        apply_skill_inputs(db)  # already applied: your removal stays
        db.refresh(k)
        assert not any(p["name"] == "depth" for p in k.params)


def test_turns_text_inputs_into_choices_once():
    from app.seed import apply_skill_input_choices

    with TestClient(app), Session(engine) as db:
        for d in db.exec(select(DismissedDefault).where(DismissedDefault.kind == "choices_update")).all():
            db.delete(d)
        k = Skill(slug="oss_choices_t", name="Option Strategy Selector", prompt_template="{ticker} {direction} {timeframe} {risk}",
                  params=[{"name": "ticker", "label": "Ticker", "default": ""},
                          {"name": "direction", "label": "Direction", "default": "Up"},
                          {"name": "timeframe", "label": "Timeframe", "default": "Medium"},
                          {"name": "risk", "label": "Risk tolerance", "default": "Balanced"},
                          {"name": "budget", "label": "Investment amount", "default": ""}])
        db.add(k); db.commit()
        apply_skill_input_choices(db)
        db.refresh(k)
        by = {p["name"]: p for p in k.params}
        assert "options" not in by["ticker"]
        assert by["direction"]["options"][0] == "Up" and by["direction"]["default"] == "Up"
        assert by["timeframe"]["default"] == "Medium (3-8 weeks)"
        assert by["risk"]["options"] == ["Aggressive", "Balanced", "Conservative"] and by["risk"]["default"] == "Balanced"
        assert by["budget"]["label"] == "Max Budget" and "options" not in by["budget"]
        assert by["timeframe"]["options"][-1] == "LEAPS (over 1 year)"
        assert k.prompt_template.count("## LEAPS timeframe") == 1


def test_adds_leaps_to_an_existing_timeframe_dropdown():
    from app.seed import apply_skill_input_choices

    with TestClient(app), Session(engine) as db:
        for d in db.exec(select(DismissedDefault).where(DismissedDefault.kind == "choices_update")).all():
            if d.slug != "option_strategy_selector_leaps_v1":
                continue
            db.delete(d)
        db.add(DismissedDefault(kind="choices_update", slug="option_strategy_selector_choices_v1"))  # v1 ran earlier
        k = Skill(slug="oss_leaps_t", name="Option Strategy Selector", prompt_template="{timeframe}",
                  params=[{"name": "timeframe", "label": "Timeframe", "default": "Medium (3-8 weeks)",
                           "options": ["Short (up to 3 weeks)", "Medium (3-8 weeks)", "Long (2-6 months)"]}])
        db.add(k); db.commit()
        apply_skill_input_choices(db)
        db.refresh(k)
        assert k.params[0]["options"] == ["Short (up to 3 weeks)", "Medium (3-8 weeks)", "Long (2-6 months)", "LEAPS (over 1 year)"]
        assert k.params[0]["default"] == "Medium (3-8 weeks)" and "## LEAPS timeframe" in k.prompt_template
