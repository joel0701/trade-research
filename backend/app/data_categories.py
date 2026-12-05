"""Data categories and what each team member, skill and scanner may use.

Categories are fixed kinds of data (app.providers.CATEGORIES) with names you can change. Each provider
offers some of them on your plan. A team member or skill limited to some categories may use the
providers offering any of them; one with no categories may use any provider. At run time the member
gets a catalog of those providers and picks what fits the question (app.tools.registry.Toolbox).
"""
from typing import Any

from sqlmodel import Session, select

from app.models import Connection, DataCategory, Tool
from app.providers import CATEGORIES, SCANNERS, TOOL_CATEGORIES, tool_categories
from app.providers import label as default_label

__all__ = ["SCANNERS", "AGENT_KINDS", "sync", "categories", "labels", "Resolver", "with_sources",
           "default_scanner_sources"]

# Names and descriptions of categories that kept their slug from before providers: (label, hint).
OLD_LABELS = {
    "news": ("News & sentiment", "News, social media, analyst commentary"),
    "brokerage": ("Brokerage", "Account, positions, orders"),
    "option_chains": ("Option chains", "Strikes, expiries, IV, Greeks, open interest"),
    "web_search": ("Web search", "General web search and page reading"),
    "fundamentals": ("Fundamentals", "Financials, valuation, estimates"),
    "sec_filings": ("SEC filings", "10-K, 10-Q, 8-K and other EDGAR filings"),
}

# Kinds of source given to the agents.
AGENT_KINDS = {"python", "claude_server_tool", "mcp_server"}


def sync(db: Session, commit: bool = True) -> None:
    """Create the categories (names you've changed are kept), drop retired ones, and keep the built-in
    functions' categories as the app maps them."""
    existing = {c.slug: c for c in db.exec(select(DataCategory)).all()}
    for i, (slug, meta) in enumerate(CATEGORIES.items()):
        cat = existing.get(slug)
        if cat is None:
            db.add(DataCategory(slug=slug, label=meta["label"], hint=meta["hint"], position=i))
        else:
            if cat.label == OLD_LABELS.get(slug, (None, None))[0]:  # a name you never changed: the new one
                cat.label = meta["label"]
            if cat.hint == OLD_LABELS.get(slug, (None, None))[1] or not cat.hint:
                cat.hint = meta["hint"]
            if cat.position != i or cat.connections:
                cat.position, cat.connections = i, []
            db.add(cat)
    for slug, cat in existing.items():
        if slug not in CATEGORIES:
            db.delete(cat)
    for t in db.exec(select(Tool).where(Tool.kind != "model")).all():
        want = TOOL_CATEGORIES.get(t.slug)
        if want is not None and list(t.capabilities or []) != want:
            t.capabilities = list(want)
            db.add(t)
    if commit:
        db.commit()


def categories(db: Session) -> list[DataCategory]:
    return list(db.exec(select(DataCategory).order_by(DataCategory.position)).all())


def labels(db: Session) -> dict[str, str]:
    return {c.slug: c.label for c in categories(db)}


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

    def conn(self, t: Tool) -> Connection | None:
        return self.connections.get(t.connection_id) if t.connection_id is not None else None

    def switched_on(self, t: Tool) -> bool:
        c = self.conn(t)
        return t.enabled and t.kind != "model" and (t.connection_id is None or (c is not None and c.enabled))

    def sources(self, focus: list[str] | None = None, kinds: set[str] | None = AGENT_KINDS) -> list[Tool]:
        """Switched-on sources whose provider offers one of these categories on your plan (any, if
        none are given), by provider then id."""
        out = []
        for t in sorted(self.tools.values(), key=lambda t: (t.connection_id or 0, t.id or 0)):
            if not self.switched_on(t) or (kinds is not None and t.kind not in kinds):
                continue
            cats = tool_categories(t, self.conn(t))
            if cats and (not focus or set(cats) & set(focus)):
                out.append(t)
        return out

    def tool_ids(self, focus: list[str] | None = None) -> list[int]:
        return [t.id for t in self.sources(focus)]

    def providers(self, cat: str) -> list[Connection]:
        """The switched-on providers offering a category on your plan."""
        seen: dict[int, Connection] = {}
        for t in self.sources([cat], kinds=None):
            c = self.conn(t)
            if c is not None and cat in tool_categories(t, c):
                seen.setdefault(c.id, c)
        return list(seen.values())

    def label(self, slug: str) -> str:
        return next((c.label for c in self.cats if c.slug == slug), default_label(slug))


def with_sources(role: Any, r: Resolver) -> Any:
    """A copy of a team member with the sources it may use (tool_ids): providers offering its
    categories, or all providers. The stored member is never changed."""
    copy = type(role).model_validate(role.model_dump())
    copy.tool_ids = r.tool_ids(list(role.categories or []))
    return copy
