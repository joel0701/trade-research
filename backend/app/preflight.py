"""Before a question runs: which data sources assigned to roles are unavailable, and how much it matters.

A source the user switched off (source or connection disabled) is a deliberate choice and is
not reported. Impact is "high" when the role has no other working source for one of the
source's categories (e.g. no equity quotes at all), "low" when another source covers it. Members that
pick from all providers aren't reported: their catalog lists what isn't available and they use the rest.
"""
import hashlib
from typing import Any

from sqlmodel import Session, select

from app.models import Connection, Role, Tool
from app.tools.registry import availability


def unavailable_report(db: Session, scope: list[int] | None = None) -> dict[str, Any] | None:
    """scope: limit the check to these sources (a scanner session's), as the run itself will."""
    from app.data_categories import Resolver, with_sources

    resolver = Resolver(db)
    # Each member's sources: the providers offering its categories (or all providers).
    roles = [with_sources(r, resolver) for r in db.exec(select(Role).where(Role.enabled == True)).all()]  # noqa: E712
    tools = {t.id: t for t in db.exec(select(Tool)).all()}
    conns = {c.id: c for c in db.exec(select(Connection)).all()}
    status: dict[int, tuple[bool, str | None]] = {}  # each source checked once (some checks touch the network)

    def check(t: Tool) -> tuple[bool, str | None] | None:
        """None = deliberately off (not reported)."""
        conn = conns.get(t.connection_id) if t.connection_id else None
        if not t.enabled or (conn is not None and not conn.enabled):
            return None
        if t.id not in status:
            status[t.id] = availability(t, conn)
        return status[t.id]

    # A scoped source no role has goes to the Lead at run time (see orchestrator.apply_scope).
    held = {i for r in roles for i in r.tool_ids}
    orphans = [i for i in (scope or []) if i not in held]

    items = []
    for role in sorted(roles, key=lambda r: (not r.is_lead, r.name)):
        if not role.categories:
            continue  # picks from all providers: it's shown which aren't available and uses the others
        ids = list(role.tool_ids) + (orphans if role.is_lead else [])
        assigned = [tools[i] for i in ids if i in tools and tools[i].kind != "model"
                    and (not scope or i in scope)]
        working = [t for t in assigned if (check(t) or (False,))[0]]
        for t in assigned:
            st = check(t)
            if st is None or st[0]:
                continue
            cats = t.capabilities or ["other"]
            covered = {c: [w.name for w in working if c in (w.capabilities or ["other"])] for c in cats}
            gaps = [c for c, alts in covered.items() if not alts]
            items.append({
                "role": role.name, "role_slug": role.slug, "tool": t.name, "tool_id": t.id, "reason": st[1],
                "categories": [resolver.label(c) for c in cats],
                "impact": "high" if gaps else "low",
                "gaps": [resolver.label(c) for c in gaps],
                "covered_by": sorted({name for alts in covered.values() for name in alts}),
            })
    if not items:
        return None
    key = ",".join(sorted(f"{i['role_slug']}:{i['tool_id']}" for i in items))
    high = sum(i["impact"] == "high" for i in items)
    return {
        "fingerprint": hashlib.sha1(key.encode()).hexdigest()[:16],
        "items": sorted(items, key=lambda i: (i["impact"] != "high", i["role"], i["tool"])),
        "summary": (f"{len(items)} data source{'s' if len(items) != 1 else ''} unavailable"
                    + (f"; {high} leave{'s' if high == 1 else ''} a specialist with no other source for that data" if high else "")),
    }
