"""Trash: Research sessions deleted in the session list. Review, restore or delete them for good,
and see how much of the database they take up."""
from datetime import timedelta
from typing import Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import text
from sqlmodel import Session, select

from app.api.sessions import purge_sessions
from app.db import engine, get_session
from app.models import Attachment, ChatSession, now

router = APIRouter(prefix="/trash", tags=["trash"])
SQLITE = engine.url.get_backend_name() == "sqlite"


class Ids(BaseModel):
    ids: list[int]


def _in(ids: list[int]) -> str:
    return ",".join(str(int(i)) for i in ids) or "NULL"


def _data_bytes(db: Session, ids: list[int]) -> dict[int, int]:
    """About how many bytes of the database each session's rows take (its messages and trace).
    Counts the stored text and JSON, not SQLite's per-row overhead, so it's a slight undercount."""
    if not ids or not SQLITE:
        return {}
    out: dict[int, int] = {i: 0 for i in ids}
    queries = [
        f"SELECT session_id, SUM(LENGTH(CAST(content AS BLOB)) + COALESCE(LENGTH(CAST(usage AS BLOB)), 0) + 64) "
        f"FROM message WHERE session_id IN ({_in(ids)}) GROUP BY session_id",
        f"SELECT session_id, SUM(LENGTH(CAST(input AS BLOB)) + LENGTH(CAST(output AS BLOB)) "
        f"+ COALESCE(LENGTH(CAST(tool_calls AS BLOB)), 0) + COALESCE(LENGTH(CAST(usage AS BLOB)), 0) "
        f"+ COALESCE(LENGTH(CAST(error AS BLOB)), 0) + 64) FROM run WHERE session_id IN ({_in(ids)}) GROUP BY session_id",
    ]
    for q in queries:
        for sid, n in db.exec(text(q)).all():
            out[sid] = out.get(sid, 0) + int(n or 0)
    return out


def _db_size(db: Session) -> tuple[int | None, int | None]:
    """(size of the database file, unused space inside it), in bytes."""
    if not SQLITE:
        return None, None
    page = db.exec(text("PRAGMA page_size")).one()[0]
    pages = db.exec(text("PRAGMA page_count")).one()[0]
    free = db.exec(text("PRAGMA freelist_count")).one()[0]
    return page * pages, page * free


def usage(db: Session) -> dict[str, Any]:
    trashed = [c.id for c in db.exec(select(ChatSession).where(ChatSession.deleted_at != None)).all()]  # noqa: E711
    files = sum(a.size for a in db.exec(select(Attachment).where(Attachment.session_id.in_(trashed))).all()) if trashed else 0
    db_bytes, free = _db_size(db)
    return {"sessions": len(trashed), "trash_bytes": sum(_data_bytes(db, trashed).values()),
            "trash_file_bytes": files, "db_bytes": db_bytes, "free_bytes": free}


@router.get("")
def list_trash(q: str = "", older_than_days: float | None = None,
               age_by: Literal["deleted", "active"] = "deleted",
               db: Session = Depends(get_session)) -> dict[str, Any]:
    """Sessions in Trash, newest deleted first. q matches the title or any message's text;
    older_than_days keeps those deleted (age_by=deleted) or last active (age_by=active) more than
    that many days ago."""
    stmt = select(ChatSession).where(ChatSession.deleted_at != None)  # noqa: E711
    if older_than_days is not None and older_than_days >= 0:
        cutoff = now() - timedelta(days=older_than_days)
        stmt = stmt.where((ChatSession.deleted_at if age_by == "deleted" else ChatSession.updated_at) < cutoff)
    rows = db.exec(stmt.order_by(ChatSession.deleted_at.desc())).all()
    if q.strip():
        needle = q.strip().lower()
        ids = [c.id for c in rows]
        hits: set[int] = set()
        if ids:  # message text is stored as JSON; a plain substring match on it is close enough
            like = "%" + needle.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            hits = {r[0] for r in db.exec(text(
                f"SELECT DISTINCT session_id FROM message WHERE session_id IN ({_in(ids)}) "
                "AND LOWER(CAST(content AS TEXT)) LIKE :q ESCAPE '\\'"), params={"q": like}).all()}
        rows = [c for c in rows if needle in c.title.lower() or c.id in hits]
    ids = [c.id for c in rows]
    sizes = _data_bytes(db, ids)
    counts: dict[int, int] = {}
    files: dict[int, int] = {}
    if ids:
        for sid, n in db.exec(text(f"SELECT session_id, COUNT(*) FROM message WHERE session_id IN ({_in(ids)}) "
                                   "AND visible = 1 AND role != 'notice' GROUP BY session_id")).all():
            counts[sid] = n
        for a in db.exec(select(Attachment).where(Attachment.session_id.in_(ids))).all():
            files[a.session_id] = files.get(a.session_id, 0) + a.size
    items = [{"id": c.id, "title": c.title, "origin": c.origin, "created_at": c.created_at.isoformat(),
              "updated_at": c.updated_at.isoformat(), "deleted_at": c.deleted_at.isoformat(),
              "messages": counts.get(c.id, 0), "bytes": sizes.get(c.id, 0), "file_bytes": files.get(c.id, 0)}
             for c in rows]
    return {"items": items, "usage": usage(db)}


@router.post("/restore")
def restore(body: Ids, db: Session = Depends(get_session)) -> dict[str, Any]:
    n = 0
    for c in db.exec(select(ChatSession).where(ChatSession.id.in_(body.ids), ChatSession.deleted_at != None)).all():  # noqa: E711
        c.deleted_at = None
        db.add(c)
        n += 1
    db.commit()
    return {"restored": n, "usage": usage(db)}


@router.post("/purge")
def purge(body: Ids, db: Session = Depends(get_session)) -> dict[str, Any]:
    """Delete for good. Only sessions already in Trash."""
    ids = [c.id for c in db.exec(select(ChatSession).where(ChatSession.id.in_(body.ids),
                                                         ChatSession.deleted_at != None)).all()]  # noqa: E711
    return {"deleted": purge_sessions(db, ids), "usage": usage(db)}


@router.post("/compact")
def compact(db: Session = Depends(get_session)) -> dict[str, Any]:
    """Give the database's unused space back to the disk (SQLite VACUUM). Deleting keeps the file
    the same size; the space is reused for new data unless you compact."""
    if SQLITE:
        db.close()
        with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            conn.exec_driver_sql("VACUUM")
    return {"usage": usage(db)}
