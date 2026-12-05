"""Generic create/read/update/delete routes for the config tables."""
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, SQLModel, select

from app.db import get_session
from app.llm.effort import InvalidEffort, normalize


def check_effort(body: dict[str, Any], kind: str | None = None, allow_auto: bool = False) -> None:
    """Effort on a team member or skill ("effort"), or in a model's config: a known level or empty.
    Normalized in place (e.g. "High" -> "high", "" -> None); anything else is refused."""
    try:
        if "effort" in body:
            body["effort"] = normalize(body["effort"], allow_auto)
        cfg = body.get("config")
        if body.get("kind", kind) == "model" and isinstance(cfg, dict):
            if "effort" in cfg:
                # Kept as an explicit null when cleared, so the built-in value isn't filled back in at startup.
                body["config"] = cfg = {**cfg, "effort": normalize(cfg["effort"])}
            if "efforts" in cfg:  # the levels offered in pickers: known levels the model takes, in order
                from app.llm.choices import supported_efforts
                from app.llm.effort import EFFORTS
                levels = cfg["efforts"] if isinstance(cfg["efforts"], list) else []
                levels = [normalize(lv) for lv in levels]
                supported = supported_efforts(cfg)
                bad = [lv for lv in levels if lv not in supported]
                if bad:
                    raise HTTPException(422, f"This model doesn't take {', '.join(bad)} "
                                             f"(it takes {', '.join(supported) or 'no effort setting'}).")
                body["config"] = cfg = {**cfg, "efforts": [lv for lv in EFFORTS if lv in levels]}
    except InvalidEffort as e:
        raise HTTPException(422, str(e)) from e
    if isinstance(cfg, dict) and cfg.get("cache_seconds") not in (None, ""):
        try:
            secs = float(cfg["cache_seconds"])
        except (TypeError, ValueError):
            secs = -1
        if secs < 0:
            raise HTTPException(422, "Cache time must be a number of seconds, 0 or more (0: don't cache).")
        body["config"] = {**body["config"], "cache_seconds": int(secs) if secs == int(secs) else secs}


def check_choice(db: Session, tool_id: int | None, effort: str | None, allow_auto: bool) -> None:
    """A model + effort choice (a team member's or a skill's): the effort must suit the model."""
    from app.llm.choices import check
    from app.llm.tiers import is_tier, resolve
    from app.models import Tool

    t = db.get(Tool, tool_id) if tool_id else None
    if t is None:
        if effort and effort != "auto":
            raise HTTPException(422, "Pick a model to set an effort level.")
        return
    why = check(resolve(t.config), effort, is_default=is_tier(t.config), allow_auto=allow_auto)
    if why:
        raise HTTPException(422, why)


def check_final_effort(db: Session, tool_id: int | None, final: str | None) -> str | None:
    """The Lead's final-analysis level: a level its model takes (normalized), or None."""
    from app.llm.choices import check_final
    from app.llm.effort import InvalidEffort, normalize
    from app.llm.tiers import resolve
    from app.models import Tool

    try:
        final = normalize(final, allow_auto=True)
    except InvalidEffort as e:
        raise HTTPException(422, str(e)) from e
    t = db.get(Tool, tool_id) if tool_id else None
    if final and t is None:
        raise HTTPException(422, "Pick a model to raise the final analysis's effort.")
    why = check_final(resolve(t.config), final) if t is not None else None
    if why:
        raise HTTPException(422, why)
    return final


def check_categories(db: Session, cats: Any) -> list[str]:
    """Data categories picked by a team member or skill: known ones, each once."""
    from app.models import DataCategory

    if cats is None:
        return []
    if not isinstance(cats, list):
        raise HTTPException(422, "Data categories must be a list.")
    known = {c.slug for c in db.exec(select(DataCategory)).all()}
    bad = [c for c in cats if c not in known]
    if bad:
        raise HTTPException(422, f"Unknown data categories: {', '.join(map(str, bad))}.")
    return list(dict.fromkeys(cats))


def check_scanner_sources(db: Session, ids: Any) -> list[int]:
    """A scanner's sources: data sources offering the Scanners category."""
    from app.data_categories import SCANNERS
    from app.models import Tool

    ids = list(dict.fromkeys(ids or []))
    for i in ids:
        t = db.get(Tool, i)
        if t is None or SCANNERS not in (t.capabilities or []):
            raise HTTPException(422, "A scanner can only use sources that offer Scanners & stock lists.")
    return ids


# Model field of each table whose rows pick a model + effort.
CHOICE_FIELDS = {"role": "model_tool_id", "skill": "lead_model_tool_id"}


def crud_router(model: type[SQLModel], prefix: str) -> APIRouter:
    router = APIRouter(prefix=prefix, tags=[prefix.strip("/")])

    @router.get("")
    def list_items(db: Session = Depends(get_session)) -> list[dict[str, Any]]:
        return [i.model_dump() for i in db.exec(select(model).order_by(model.id)).all()]

    @router.get("/{item_id}")
    def get_item(item_id: int, db: Session = Depends(get_session)) -> dict[str, Any]:
        item = db.get(model, item_id)
        if item is None:
            raise HTTPException(404)
        return item.model_dump()

    @router.post("")
    def create_item(body: dict[str, Any], db: Session = Depends(get_session)) -> dict[str, Any]:
        body.pop("id", None)
        allow_auto = model.__tablename__ == "role" and bool(body.get("is_lead"))
        check_effort(body, allow_auto=allow_auto)
        if model.__tablename__ in CHOICE_FIELDS:
            check_choice(db, body.get(CHOICE_FIELDS[model.__tablename__]), body.get("effort"), allow_auto)
        if model.__tablename__ in ("role", "skill") and "categories" in body:
            body["categories"] = check_categories(db, body["categories"])
        if model.__tablename__ == "screener" and "tool_ids" in body:
            body["tool_ids"] = check_scanner_sources(db, body["tool_ids"])
        elif model.__tablename__ == "screener":  # not chosen: what its kind of scan needs
            from app.data_categories import default_scanner_sources
            body["tool_ids"] = default_scanner_sources(db, body.get("source", "rules"), body.get("universe_index"))
        if model.__tablename__ == "role" and body.get("final_effort") is not None:
            body["final_effort"] = check_final_effort(db, body.get("model_tool_id"), body["final_effort"])
        item = model.model_validate(body)
        db.add(item)
        db.commit()
        db.refresh(item)
        out = item.model_dump()
        if model.__tablename__ == "tool":
            from app.data_categories import sync
            sync(db)  # a new source joins its categories
        return out

    @router.put("/{item_id}")
    def update_item(item_id: int, body: dict[str, Any], db: Session = Depends(get_session)) -> dict[str, Any]:
        item = db.get(model, item_id)
        if item is None:
            raise HTTPException(404)
        body.pop("id", None)
        allow_auto = model.__tablename__ == "role" and bool(body.get("is_lead", getattr(item, "is_lead", False)))
        check_effort(body, getattr(item, "kind", None), allow_auto=allow_auto)
        if model.__tablename__ in ("role", "skill") and "categories" in body:
            body["categories"] = check_categories(db, body["categories"])
        if model.__tablename__ == "screener" and "tool_ids" in body:
            body["tool_ids"] = check_scanner_sources(db, body["tool_ids"])
        elif model.__tablename__ == "screener" and ({"source", "universe_index"} & set(body)):
            # Its kind of scan or stock list changed: add what the scan now needs to its sources.
            from app.data_categories import default_scanner_sources
            need = default_scanner_sources(db, body.get("source", item.source),
                                           body.get("universe_index", item.universe_index))
            body["tool_ids"] = list(dict.fromkeys([*(item.tool_ids or []), *need]))
        merged = model.model_validate({**item.model_dump(), **body})
        field = CHOICE_FIELDS.get(model.__tablename__)
        if field and (field in body or "effort" in body):
            check_choice(db, getattr(merged, field), merged.effort, allow_auto)
        if model.__tablename__ == "role" and ("final_effort" in body or "model_tool_id" in body) and merged.final_effort:
            merged.final_effort = check_final_effort(db, merged.model_tool_id, merged.final_effort)
        for k, v in merged.model_dump().items():
            setattr(item, k, v)
        db.add(item)
        db.commit()
        db.refresh(item)
        out = item.model_dump()
        if model.__tablename__ == "tool":
            from app.data_categories import sync
            sync(db)  # its categories or connection may have changed
        return out

    @router.delete("/{item_id}")
    def delete_item(item_id: int, db: Session = Depends(get_session)) -> dict[str, bool]:
        item = db.get(model, item_id)
        if item is None:
            raise HTTPException(404)
        from app.models import DismissedDefault, Role, Screener, Skill, Tool

        if getattr(item, "slug", None):
            # Remember the deletion so built-in defaults aren't recreated on the next start.
            db.add(DismissedDefault(kind=model.__tablename__, slug=item.slug))
        if model is Tool:  # don't leave the deleted source in roles' or skills' lists
            for owner in [*db.exec(select(Role)).all(), *db.exec(select(Skill)).all(), *db.exec(select(Screener)).all()]:
                if item.id in (owner.tool_ids or []):
                    owner.tool_ids = [i for i in owner.tool_ids if i != item.id]
                    db.add(owner)
        if model.__tablename__ == "stocklist":  # scanners using this list go back to their own tickers
            for sc in db.exec(select(Screener).where(Screener.universe_index == item.slug)).all():
                sc.universe_index = None
                db.add(sc)
        if model is Screener:  # skills built on this scanner go back to plain skills
            for sk in db.exec(select(Skill).where(Skill.screener_id == item.id)).all():
                sk.screener_id = None
                db.add(sk)
        db.delete(item)
        db.commit()
        if model is Tool:
            from app.data_categories import sync
            sync(db)  # a connection with no sources left leaves its categories
        return {"ok": True}

    return router
