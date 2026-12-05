"""Plain-language summaries of skills and scanners: the approach (data, method, criteria and
weighting) and what the user gets back. Generated from the item's configuration, plus a Research
conversation when one is given (where an approach was usually worked out in detail)."""
import json
from typing import Any

from sqlmodel import Session, select

from app.llm.mock_loop import mock_mode
from app.models import ChatSession, Screener, Skill, Tool
from app.skill_draft import SUMMARY_GUIDE, DraftError, complete_json, pick_model, transcript

SCHEMA = {"type": "object", "properties": {"summary": {"type": "string"}}, "required": ["summary"],
          "additionalProperties": False}

SKILL_SYSTEM = """You explain a saved "skill" (a reusable research prompt run by an AI research
team) to the person who will run it. Write a Markdown summary of how it works and what it returns,
based on its configuration below and, if given, the Research conversation it came from (which often
spells out the approach in more detail than the prompt). """ + SUMMARY_GUIDE

SCANNER_SYSTEM = """You explain a saved stock "scanner" to the person who will run it. A scanner
finds stocks without any AI model: either an IBKR market scan, or rules evaluated over a list of
tickers using indicators computed from daily bars. Its results are shown as a table in a new Research
session, which the user can then ask about. Write a Markdown summary based on its configuration.
Use these headings: "## What it finds", "## Inputs", "## Data used", "## How it screens", "## What
you get back", "## Limits". Under "How it screens", state every rule in plain words (e.g. "RSI(14)
below 30", "close above the 200-day average"), the sort order and the result limit. Under "What you
get back", describe the results table and its columns. Only describe what the configuration does."""


def _sources(db: Session, ids: list[int]) -> list[dict[str, str]]:
    if not ids:
        return []
    return [{"name": t.name, "notes": t.notes} for t in db.exec(select(Tool).where(Tool.id.in_(ids))).all()]


def _categories(db: Session, cats: list[str]) -> list[dict[str, Any]]:
    """The skill's data categories with their sources in priority order (and the sources' notes)."""
    if not cats:
        return []
    from app.data_categories import Resolver

    return [{"category": cat.label, "sources_in_priority_order": [{"name": t.name, "notes": t.notes} for t in ts]}
            for cat, ts in Resolver(db).resolve(cats)]


def _model_name(db: Session, model_id: int | None) -> str:
    t = db.get(Tool, model_id) if model_id else None
    return t.name if t else "the Research default model"


def _scanner_config(db: Session, sc: Screener) -> dict[str, Any]:
    return {"name": sc.name, "description": sc.description, "type": "IBKR market scan" if sc.source == "ibkr" else "rules",
            "ibkr_params": sc.params if sc.source == "ibkr" else None,
            "stock_list": sc.universe_index, "extra_tickers": sc.universe, "rules": sc.rules,
            "sort_by": sc.sort_by, "max_results": sc.limit}


def skill_context(db: Session, skill: Skill) -> str:
    sc = db.get(Screener, skill.screener_id) if skill.screener_id else None
    config = {"name": skill.name, "description": skill.description, "prompt_template": skill.prompt_template,
              "inputs_asked_for_when_run": skill.params, "model": _model_name(db, skill.lead_model_tool_id),
              "data_categories": _categories(db, skill.categories) or "the full team's data categories",
              "runs_on_scanner_results": _scanner_config(db, sc) if sc else None}
    return json.dumps(config, indent=2, default=str)


def _conversation(db: Session, session_id: int | None) -> str:
    from app.api.sessions import _visible_messages

    if not session_id or db.get(ChatSession, session_id) is None:
        return ""
    convo = [m for m in _visible_messages(db, session_id) if m["text"].strip()]
    return transcript(convo) if convo else ""


def _mock(kind: str, item: Skill | Screener) -> str:
    return (f"## What it does\n{item.description or item.name} (Test mode summary: no AI model was called.)\n\n"
            f"## How it {'evaluates' if kind == 'skill' else 'screens'}\nFollows its saved configuration.\n\n"
            "## What you get back\nAn answer in a new Research session.")


async def generate(db: Session, item: Skill | Screener, session_id: int | None = None) -> dict[str, str]:
    kind = "skill" if isinstance(item, Skill) else "scanner"
    if mock_mode():
        return {"summary": _mock(kind, item), "drafted_with": "mock"}
    model = pick_model(db)
    if kind == "skill":
        convo = _conversation(db, session_id)
        user = "Skill configuration:\n" + skill_context(db, item) + (
            "\n\nResearch conversation it came from:\n\n" + convo if convo else "")
        system = SKILL_SYSTEM
    else:
        user = "Scanner configuration:\n" + json.dumps(_scanner_config(db, item), indent=2, default=str)
        system = SCANNER_SYSTEM
    out = await complete_json(model, system, user, schema=SCHEMA)
    text = str(out.get("summary") or "").strip()
    if not text:
        raise DraftError("The model returned an empty summary; please try again.")
    return {"summary": text, "drafted_with": model.model_id}
