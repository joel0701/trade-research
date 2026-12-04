"""Usage report (Profile → Usage): one row per Research session with when it was created, its last
response, estimated cost and the model(s) used.

Rows live in UsageRecord, separate from the session, so they survive Trash and permanent deletion.
While a session exists its row is rebuilt from the trace (Run rows) at current model prices;
purging a session refreshes the row one last time and then freezes it."""
from datetime import datetime
from typing import Any

from sqlmodel import Session, func, select

from app.models import ChatSession, Message, Run, Screener, Skill, Tool, UsageRecord, now


def _prices(db: Session) -> tuple[dict[str, tuple[float, float, float]], dict[str, str]]:
    """Prices and display names by model_id (from the models in Tools)."""
    from app.estimate import _prices as price_of
    from app.llm.tiers import resolve

    prices: dict[str, tuple[float, float, float]] = {}
    names: dict[str, str] = {}
    for t in db.exec(select(Tool).where(Tool.kind == "model")).all():
        mid = resolve(t.config).get("model_id")
        if not mid:
            continue
        p = price_of(t.config)
        if p:
            prices.setdefault(mid, p)
        if t.config.get("model_id") == mid:  # a real model, not a "Default: …" tier pointing at it
            names.setdefault(mid, t.name)
    names.setdefault("mock", "Test mode (no cost)")
    return prices, names


def _run_cost(usage: dict[str, Any], p: tuple[float, float, float]) -> float:
    return ((usage.get("input_tokens") or 0) * p[0] + (usage.get("cache_creation_input_tokens") or 0) * p[0] * 1.25
            + (usage.get("cache_read_input_tokens") or 0) * p[2] + (usage.get("output_tokens") or 0) * p[1]) / 1e6


def _origin(db: Session, origin: str) -> tuple[str, str]:
    kind, _, ref = (origin or "chat").partition(":")
    if kind == "skill":
        k = db.get(Skill, int(ref)) if ref.isdigit() else None
        return "skill", k.name if k else ""
    if kind == "screener":
        s = db.get(Screener, int(ref)) if ref.isdigit() else None
        return "scanner", s.name if s else ""
    return "prompt", ""


def _first_prompt(db: Session, session_id: int) -> str:
    for m in db.exec(select(Message).where(Message.session_id == session_id, Message.role == "user",
                                           Message.visible == True).order_by(Message.id)).all():  # noqa: E712
        text = "".join(b.get("text", "") for b in m.content or [] if b.get("type") == "text").strip()
        if text:
            return text[:500]
    return ""


def refresh(db: Session, chats: list[ChatSession], status: str | None = None) -> None:
    """Rebuild the usage rows of these (still existing) sessions. Doesn't commit."""
    if not chats:
        return
    prices, names = _prices(db)
    ids = [c.id for c in chats]
    runs: dict[int, list[Run]] = {}
    for r in db.exec(select(Run).where(Run.session_id.in_(ids))).all():  # type: ignore[union-attr]
        runs.setdefault(r.session_id, []).append(r)
    last_msg = dict(db.exec(select(Message.session_id, func.max(Message.created_at))
                            .where(Message.session_id.in_(ids), Message.role.in_(["assistant", "notice"]))  # type: ignore[union-attr]
                            .group_by(Message.session_id)).all())
    existing = {u.session_id: u for u in db.exec(select(UsageRecord).where(UsageRecord.session_id.in_(ids))).all()}  # type: ignore[union-attr]
    for c in chats:
        u = existing.get(c.id) or UsageRecord(session_id=c.id)
        by: dict[str, dict[str, Any]] = {}
        last: datetime | None = last_msg.get(c.id)
        for r in runs.get(c.id, []):
            if r.finished_at and (last is None or r.finished_at > last):
                last = r.finished_at
            usage = r.usage or {}
            if not r.model or (r.status != "ok" and not any(usage.values())):
                continue  # no model, or a run that failed before using any tokens
            m = by.setdefault(r.model, {"name": names.get(r.model, r.model), "cost": 0.0, "input": 0, "output": 0, "runs": 0})
            m["runs"] += 1
            m["input"] += int((usage.get("input_tokens") or 0) + (usage.get("cache_read_input_tokens") or 0)
                              + (usage.get("cache_creation_input_tokens") or 0))
            m["output"] += int(usage.get("output_tokens") or 0)
            p = prices.get(r.model)
            if r.model == "mock":
                p = (0.0, 0.0, 0.0)
            if p is None:
                m["cost"] = None
            elif m["cost"] is not None:
                m["cost"] += _run_cost(usage, p)
        for m in by.values():
            if m["cost"] is not None:
                m["cost"] = round(m["cost"], 6)
        kind, source = _origin(db, c.origin)
        u.title = c.title
        u.kind = kind
        u.source = source or u.source
        u.first_prompt = _first_prompt(db, c.id) or u.first_prompt
        u.created_at = c.created_at
        u.last_response_at = last
        u.by_model = by
        u.cost = round(sum(m["cost"] or 0 for m in by.values()), 6)
        u.unpriced = any(m["cost"] is None for m in by.values())
        u.status = status or ("trash" if c.deleted_at else "active")
        u.deleted_at = now() if u.status == "deleted" else c.deleted_at
        db.add(u)


def sync(db: Session) -> None:
    """Bring every existing session's row up to date, and mark rows whose session is gone as deleted."""
    chats = db.exec(select(ChatSession)).all()
    refresh(db, list(chats))
    live = {c.id for c in chats}
    for u in db.exec(select(UsageRecord).where(UsageRecord.status != "deleted")).all():
        if u.session_id not in live:
            u.status, u.deleted_at = "deleted", u.deleted_at or now()
            db.add(u)
    db.commit()


def report(db: Session) -> dict[str, Any]:
    sync(db)
    rows = db.exec(select(UsageRecord).order_by(UsageRecord.created_at.desc())).all()  # type: ignore[attr-defined]
    items = []
    for u in rows:
        models = sorted(u.by_model.items(), key=lambda kv: -(kv[1].get("cost") or 0))
        items.append({
            "session_id": u.session_id, "title": u.title, "kind": u.kind, "source": u.source,
            "prompt": u.first_prompt, "created_at": u.created_at, "last_response_at": u.last_response_at,
            "cost": u.cost, "unpriced": u.unpriced, "status": u.status, "deleted_at": u.deleted_at,
            "model": ("None" if not models else models[0][1]["name"] if len(models) == 1 else "Multiple"),
            "models": [{"model_id": k, **v} for k, v in models],
        })
    return {"items": items, "total_cost": round(sum(i["cost"] for i in items), 6)}
