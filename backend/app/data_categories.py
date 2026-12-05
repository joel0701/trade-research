"""Data categories: team members, skills and scanners pick categories; each category lists the
connections that supply it, each enabled or not, in priority order (Tools → Data sources).

A connection contributes its data sources tagged with the category (Tool.capabilities). At run time a
member gets, for each of its categories, the sources of the enabled connections in that order, and is
told to use the first that works and fall back to the next. A source that isn't ready (no key, gateway
not running) is skipped by the Toolbox, so the next connection takes over.

An entry is {"connection_id": id, "enabled": bool}; a source with no connection is its own entry,
{"connection_id": None, "tool_id": id, "enabled": bool}.
"""
from typing import Any

from sqlmodel import Session, select

from app.catalog import CAPABILITIES
from app.models import Connection, DataCategory, Tool

SCANNERS = "screening"  # the Scanners category: the sources scanners can pick from
# Not given to the agents (scanners' own data feeds, if any are added).
AGENT_KINDS = {"python", "claude_server_tool", "mcp_server"}


def _key(e: dict[str, Any]) -> tuple:
    return (e.get("connection_id"), e.get("tool_id") if e.get("connection_id") is None else None)


def _entry_key(t: Tool) -> tuple:
    return (t.connection_id, None if t.connection_id is not None else t.id)


def sync(db: Session, commit: bool = True) -> None:
    """Create missing categories, and keep each one's connection list in step with its sources: a
    connection with a source in the category is added (enabled, last); one with none left is dropped.
    The order and switches you set are kept."""
    existing = {c.slug: c for c in db.exec(select(DataCategory)).all()}
    new: set[str] = set()
    for i, (slug, meta) in enumerate(CAPABILITIES.items()):
        if slug not in existing:
            label = "Scanners" if slug == SCANNERS else meta["label"]
            existing[slug] = DataCategory(slug=slug, label=label, hint=meta.get("hint", ""), position=i)
            new.add(slug)
    tools = db.exec(select(Tool).where(Tool.kind != "model").order_by(Tool.id)).all()
    for slug, cat in existing.items():
        members: list[tuple] = []
        for t in tools:
            caps = t.capabilities or ["other"]
            if slug in caps and _entry_key(t) not in members:
                members.append(_entry_key(t))
        kept = [e for e in (cat.connections or []) if _key(e) in members]
        have = {_key(e) for e in kept}
        for k in members:
            if k not in have:
                kept.append({"connection_id": k[0], "enabled": True} if k[0] is not None
                            else {"connection_id": None, "tool_id": k[1], "enabled": True})
        if kept != (cat.connections or []) or slug in new:
            cat.connections = kept
            db.add(cat)
    if commit:
        db.commit()


def categories(db: Session) -> list[DataCategory]:
    return list(db.exec(select(DataCategory).order_by(DataCategory.position)).all())


def labels(db: Session) -> dict[str, str]:
    return {c.slug: c.label for c in categories(db)}


def resolve(cats: list[DataCategory], tools: dict[int, Tool], connections: dict[int, Connection] | None = None,
            only: list[str] | None = None) -> list[tuple[DataCategory, list[Tool]]]:
    """Each category (all, or those in `only`, in that order) with its usable sources in priority
    order: enabled connections only, sources switched on, the connection itself switched on."""
    by_slug = {c.slug: c for c in cats}
    order = [by_slug[s] for s in only if s in by_slug] if only is not None else cats
    ordered_tools = sorted(tools.values(), key=lambda t: t.id or 0)
    out = []
    for cat in order:
        picked: list[Tool] = []
        for e in cat.connections or []:
            if not e.get("enabled", True):
                continue
            conn = connections.get(e["connection_id"]) if connections and e.get("connection_id") is not None else None
            if conn is not None and not conn.enabled:
                continue
            for t in ordered_tools:
                if t.kind == "model" or not t.enabled or cat.slug not in (t.capabilities or ["other"]):
                    continue
                if _entry_key(t) == _key(e):
                    picked.append(t)
        out.append((cat, picked))
    return out


def tool_ids_for(resolved: list[tuple[DataCategory, list[Tool]]], agents_only: bool = True) -> list[int]:
    """The sources of these categories, in priority order (each once)."""
    ids: list[int] = []
    for _, ts in resolved:
        for t in ts:
            if t.id not in ids and (not agents_only or t.kind in AGENT_KINDS):
                ids.append(t.id)
    return ids


def priority_note(resolved: list[tuple[DataCategory, list[Tool]]], connections: dict[int, Connection]) -> str:
    """Tells an agent which source to use first in each category. Built from the settings only (not
    from what's ready right now), so the prompt stays the same between runs and stays cached."""
    lines = []
    for cat, ts in resolved:
        groups: list[str] = []
        seen: dict[Any, list[str]] = {}
        for t in ts:
            if t.kind not in AGENT_KINDS:
                continue
            k = t.connection_id if t.connection_id is not None else f"t{t.id}"
            if k not in seen:
                seen[k] = []
                groups.append(k)
            seen[k].append(t.name)
        if len(groups) > 1:
            lines.append(f"- {cat.label}: " + " → ".join(
                (connections[k].name if k in connections else seen[k][0]) + f" ({', '.join(seen[k])})" for k in groups))
    if not lines:
        return ""
    return ("\n\nData source priority, by category (first = preferred). Use the first source that has what you "
            "need; use the next one only if it fails, isn't available or lacks the data, and say when you did:\n"
            + "\n".join(lines))


def default_scanner_sources(db: Session, source: str, universe_index: str | None) -> list[int]:
    """The sources a new scanner starts with: what its kind of scan needs."""
    need = (["ibkr_gw_scanner", "technical_snapshot"] if source == "ibkr"
            else ["technical_snapshot"] + (["stock_list"] if universe_index else []))
    by_slug = {t.slug: t for t in db.exec(select(Tool).where(Tool.slug.in_(need))).all()}
    return [by_slug[x].id for x in need if x in by_slug]


class Resolver:
    """Everything needed to turn categories into sources, loaded once."""

    def __init__(self, db: Session):
        self.cats = categories(db)
        self.tools = {t.id: t for t in db.exec(select(Tool)).all()}
        self.connections = {c.id: c for c in db.exec(select(Connection)).all()}

    def resolve(self, only: list[str] | None = None):
        return resolve(self.cats, self.tools, self.connections, only)

    def tool_ids(self, only: list[str]) -> list[int]:
        return tool_ids_for(self.resolve(only))

    def note(self, only: list[str]) -> str:
        return priority_note(self.resolve(only), self.connections)

    def label(self, slug: str) -> str:
        return next((c.label for c in self.cats if c.slug == slug), CAPABILITIES.get(slug, {}).get("label", slug))


def with_sources(role: Any, r: Resolver) -> Any:
    """A copy of a team member with its categories' sources (tool_ids) and the priority note added to
    its instructions. The stored member is never changed."""
    copy = type(role).model_validate(role.model_dump())
    cats = list(role.categories or [])
    copy.tool_ids = r.tool_ids(cats)
    copy.system_prompt = (role.system_prompt or "") + r.note(cats)
    return copy
