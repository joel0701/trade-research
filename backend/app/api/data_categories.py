"""Data categories (Tools → Data sources): rename a category, and order and switch its connections."""
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlmodel import Session, select

from app.data_categories import SCANNERS, Resolver, sync
from app.db import get_session
from app.models import DataCategory, Role, Skill

router = APIRouter(prefix="/data-categories", tags=["data-categories"])


def describe(db: Session) -> list[dict[str, Any]]:
    """Each category with its connections in order: name, switch, and the sources each contributes."""
    r = Resolver(db)
    roles = db.exec(select(Role)).all()
    skills = db.exec(select(Skill)).all()
    out = []
    for cat in r.cats:
        entries = []
        for e in cat.connections or []:
            cid = e.get("connection_id")
            conn = r.connections.get(cid) if cid is not None else None
            sources = [t for t in sorted(r.tools.values(), key=lambda t: t.id or 0)
                       if t.kind != "model" and cat.slug in (t.capabilities or ["other"])
                       and (t.connection_id == cid if cid is not None else t.id == e.get("tool_id"))]
            entries.append({
                "connection_id": cid, "tool_id": e.get("tool_id"), "enabled": e.get("enabled", True),
                "name": conn.name if conn else (sources[0].name if sources else "?"),
                "connection_enabled": conn.enabled if conn else True, "pricing": conn.pricing if conn else "",
                "sources": [{"id": t.id, "slug": t.slug, "name": t.name, "enabled": t.enabled} for t in sources],
            })
        out.append({"slug": cat.slug, "label": cat.label, "hint": cat.hint, "connections": entries,
                    "tool_ids": r.tool_ids([cat.slug]),  # what members get, in order
                    "all_tool_ids": [t.id for _, ts in r.resolve([cat.slug]) for t in ts],
                    "used_by": [x.name for x in roles if cat.slug in (x.categories or [])]
                               + [f"skill: {x.name}" for x in skills if cat.slug in (x.categories or [])],
                    "scanners": cat.slug == SCANNERS})
    return out


@router.get("")
def list_categories(db: Session = Depends(get_session)) -> list[dict[str, Any]]:
    sync(db)
    return describe(db)


class Entry(BaseModel):
    connection_id: int | None = None
    tool_id: int | None = None
    enabled: bool = True


class CategoryUpdate(BaseModel):
    label: str | None = None
    hint: str | None = None
    connections: list[Entry] | None = None  # the full list, in priority order


@router.put("/{slug}")
def update_category(slug: str, body: CategoryUpdate, db: Session = Depends(get_session)) -> dict[str, Any]:
    cat = db.get(DataCategory, slug)
    if cat is None:
        raise HTTPException(404)
    if body.label is not None:
        if not body.label.strip():
            raise HTTPException(422, "A category needs a name.")
        cat.label = body.label.strip()
    if body.hint is not None:
        cat.hint = body.hint.strip()
    if body.connections is not None:
        current = {(e.get("connection_id"), e.get("tool_id") if e.get("connection_id") is None else None)
                   for e in cat.connections or []}
        new = [{"connection_id": e.connection_id, "enabled": e.enabled} if e.connection_id is not None
               else {"connection_id": None, "tool_id": e.tool_id, "enabled": e.enabled} for e in body.connections]
        keys = [(e["connection_id"], e.get("tool_id")) for e in new]
        if set(keys) != current or len(keys) != len(set(keys)):
            raise HTTPException(422, "The list must hold this category's connections, each once. Reload and try again.")
        cat.connections = new
    db.add(cat)
    db.commit()
    return next(c for c in describe(db) if c["slug"] == slug)
