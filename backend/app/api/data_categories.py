"""Tools → Providers: data providers (plan, on/off, preferred, safe settings, test) and data categories
(rename; which providers offer each). See app.providers."""
import asyncio
import re
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlmodel import Session, select

from app.data_categories import Resolver, sync
from app.db import get_session
from app.models import Connection, DataCategory, Role, Screener, Skill, Tool
from app.providers import (CATEGORIES, COSTS, CUSTOM, ENV_SETTINGS, FRESHNESS, MCP_SETTINGS, PROVIDERS,
                           SAFE_SETTINGS, builtin, cost_of, offered, plan_of, plans_of, tool_categories)
from app.tools.registry import NOT_ENTITLED, availability, record_issue

router = APIRouter(tags=["data-providers"])


# ── Data categories ──────────────────────────────────────────────────────────

def describe_categories(db: Session) -> list[dict[str, Any]]:
    r = Resolver(db)
    roles = db.exec(select(Role)).all()
    skills = db.exec(select(Skill)).all()
    out = []
    for cat in r.cats:
        provs = []
        for c in r.providers(cat.slug):
            provs.append({"id": c.id, "name": c.name, "freshness": offered(c).get(cat.slug, ""),
                          "preferred": cat.slug in (c.preferred or []), "cost": cost_of(c)})
        out.append({"slug": cat.slug, "label": cat.label, "hint": cat.hint,
                    "group": CATEGORIES.get(cat.slug, {}).get("group", "Other"),
                    "default_label": CATEGORIES.get(cat.slug, {}).get("label", cat.slug),
                    "providers": provs, "tool_ids": r.tool_ids([cat.slug]),
                    "used_by": [x.name for x in roles if cat.slug in (x.categories or [])]
                               + [f"skill: {x.name}" for x in skills if cat.slug in (x.categories or [])]})
    return out


@router.get("/data-categories")
def list_categories(db: Session = Depends(get_session)) -> list[dict[str, Any]]:
    sync(db)
    return describe_categories(db)


class CategoryUpdate(BaseModel):
    label: str | None = None
    hint: str | None = None


@router.put("/data-categories/{slug}")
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
    db.add(cat)
    db.commit()
    return next(c for c in describe_categories(db) if c["slug"] == slug)


# ── Providers ────────────────────────────────────────────────────────────────

def _settings(conn: Connection) -> list[tuple[str, str, str]]:
    if conn.slug in SAFE_SETTINGS:
        return SAFE_SETTINGS[conn.slug]
    return MCP_SETTINGS if conn.kind == "mcp" else []


def describe_provider(conn: Connection, tools: list[Tool]) -> dict[str, Any]:
    import os

    mine = [t for t in tools if t.connection_id == conn.id]
    functions = []
    for t in mine:
        ok, why = availability(t, conn)
        functions.append({"id": t.id, "slug": t.slug, "name": t.name, "kind": t.kind, "notes": t.notes,
                          "enabled": t.enabled, "available": ok, "reason": why, "config": t.config,
                          "categories": tool_categories(t, conn)})
    ready = [f for f in functions if f["available"]]
    p = plan_of(conn)
    return {
        "id": conn.id, "slug": conn.slug, "name": conn.name, "description": conn.description,
        "builtin": builtin(conn), "enabled": conn.enabled,
        "plan": p["slug"] if p else CUSTOM, "plan_note": p["note"] if p else "",
        "plans": [{**x, "cost_label": COSTS[x["cost"]]} for x in plans_of(conn)],
        "custom_categories": conn.custom_categories or {},
        "offered": offered(conn), "cost": cost_of(conn), "cost_label": COSTS[cost_of(conn)],
        "coverage": PROVIDERS.get(conn.slug, {}).get("coverage", ""),
        "preferred": [c for c in conn.preferred or [] if c in offered(conn)],
        "max_calls_per_run": conn.max_calls_per_run, "issues": conn.issues or {},
        "settings": [{"key": k, "label": lbl, "help": hlp, "value": (conn.config or {}).get(k, "")}
                     for k, lbl, hlp in _settings(conn)],
        "env": [{"name": n, "hint": h, "set": bool(os.getenv(n))}
                for n, h in ENV_SETTINGS.get(conn.slug, [(conn.secret_env, "")] if conn.secret_env else [])],
        "ready": bool(ready), "reason": None if ready else next((f["reason"] for f in functions if f["reason"]),
                                                                 "no functions"),
        "functions": functions,
    }


@router.get("/data-providers")
def list_providers(db: Session = Depends(get_session)) -> list[dict[str, Any]]:
    sync(db)
    tools = list(db.exec(select(Tool).where(Tool.kind != "model").order_by(Tool.id)).all())
    conns = db.exec(select(Connection).order_by(Connection.id)).all()
    return [describe_provider(c, tools) for c in sorted(conns, key=lambda c: (not builtin(c), c.id or 0))]


def _check_categories(cats: dict[str, str]) -> dict[str, str]:
    bad = [c for c in cats if c not in CATEGORIES]
    if bad:
        raise HTTPException(422, f"Unknown data categories: {', '.join(bad)}.")
    wrong = [c for c, f in cats.items() if f and f not in FRESHNESS]
    if wrong:
        raise HTTPException(422, "Freshness must be real-time, delayed or end of day.")
    return {c: f or "" for c, f in cats.items()}


class ProviderUpdate(BaseModel):
    enabled: bool | None = None
    plan: str | None = None
    custom_categories: dict[str, str] | None = None
    preferred: list[str] | None = None
    max_calls_per_run: int | None = -1  # -1: unchanged; None or 0: no cap
    settings: dict[str, str] | None = None
    name: str | None = None  # providers you added only


def _provider(db: Session, pid: int) -> Connection:
    conn = db.get(Connection, pid)
    if conn is None:
        raise HTTPException(404)
    return conn


def _result(db: Session, conn: Connection) -> dict[str, Any]:
    tools = list(db.exec(select(Tool).where(Tool.kind != "model").order_by(Tool.id)).all())
    return describe_provider(conn, tools)


@router.put("/data-providers/{pid}")
def update_provider(pid: int, body: ProviderUpdate, db: Session = Depends(get_session)) -> dict[str, Any]:
    conn = _provider(db, pid)
    if body.enabled is not None:
        conn.enabled = body.enabled
    if body.plan is not None:
        if body.plan != CUSTOM and body.plan not in {p["slug"] for p in plans_of(conn)}:
            raise HTTPException(422, "Unknown plan for this provider.")
        if body.plan == CUSTOM and not conn.custom_categories:  # start Custom from the current plan
            conn.custom_categories = offered(conn)
        conn.plan = body.plan
    if body.custom_categories is not None:
        conn.custom_categories = _check_categories(body.custom_categories)
    if body.preferred is not None:
        bad = [c for c in body.preferred if c not in CATEGORIES]
        if bad:
            raise HTTPException(422, f"Unknown data categories: {', '.join(bad)}.")
        conn.preferred = list(dict.fromkeys(body.preferred))
    if body.max_calls_per_run != -1:
        if body.max_calls_per_run is not None and body.max_calls_per_run < 0:
            raise HTTPException(422, "The cap can't be negative.")
        conn.max_calls_per_run = body.max_calls_per_run or None
    if body.settings is not None:
        allowed = {k for k, _, _ in _settings(conn)}
        bad = [k for k in body.settings if k not in allowed]
        if bad:
            raise HTTPException(422, f"Not a setting of {conn.name}: {', '.join(bad)}.")
        cfg = dict(conn.config or {})
        for k, v in body.settings.items():
            v = v.strip()
            if k == "url" and v and not re.match(r"^https?://[^\s/]+", v):
                raise HTTPException(422, "The server address must start with http:// or https://.")
            cfg[k] = v
        conn.config = cfg
    if body.name is not None:
        if builtin(conn):
            raise HTTPException(422, "Built-in providers keep their names.")
        if not body.name.strip():
            raise HTTPException(422, "A provider needs a name.")
        conn.name = body.name.strip()
    db.add(conn)
    db.commit()
    db.refresh(conn)
    return _result(db, conn)


class NewProvider(BaseModel):
    name: str
    url: str
    secret_env: str | None = None
    categories: dict[str, str] = {}
    cost: str = "subscription"


@router.post("/data-providers")
def add_provider(body: NewProvider, db: Session = Depends(get_session)) -> dict[str, Any]:
    """Add an MCP server as a provider: you tick the categories it offers."""
    name = body.name.strip()
    if not name:
        raise HTTPException(422, "A provider needs a name.")
    if not re.match(r"^https?://[^\s/]+", body.url.strip()):
        raise HTTPException(422, "The server address must start with http:// or https://.")
    secret = (body.secret_env or "").strip() or None
    if secret and not re.match(r"^[A-Z][A-Z0-9_]*$", secret):
        raise HTTPException(422, "The key's variable name must be in capitals, e.g. ACME_API_KEY.")
    if body.cost not in COSTS:
        raise HTTPException(422, "Unknown cost.")
    cats = _check_categories(body.categories)
    base = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "provider"
    slug, n = base, 2
    while slug in PROVIDERS or db.exec(select(Connection).where(Connection.slug == slug)).first():
        slug, n = f"{base}_{n}", n + 1
    pricing = {"free": "free", "account": "account"}.get(body.cost, "paid")
    conn = Connection(slug=slug, name=name, kind="mcp", config={"transport": "http", "url": body.url.strip()},
                      secret_env=secret, pricing=pricing, plan=CUSTOM, custom_categories=cats)
    db.add(conn)
    db.flush()
    tslug = f"{slug}_mcp"
    while db.exec(select(Tool).where(Tool.slug == tslug)).first():
        tslug += "_"
    db.add(Tool(slug=tslug, name=f"{name}: read-only tools", kind="mcp_server", connection_id=conn.id,
                capabilities=list(cats)))
    db.commit()
    db.refresh(conn)
    return _result(db, conn)


@router.delete("/data-providers/{pid}")
def delete_provider(pid: int, db: Session = Depends(get_session)) -> dict[str, bool]:
    conn = _provider(db, pid)
    if builtin(conn):
        raise HTTPException(422, "Built-in providers can't be deleted; switch them off instead.")
    for t in db.exec(select(Tool).where(Tool.connection_id == conn.id)).all():
        for owner in [*db.exec(select(Role)).all(), *db.exec(select(Skill)).all(), *db.exec(select(Screener)).all()]:
            if t.id in (owner.tool_ids or []):
                owner.tool_ids = [i for i in owner.tool_ids if i != t.id]
                db.add(owner)
        db.delete(t)
    db.flush()
    db.delete(conn)
    db.commit()
    return {"ok": True}


@router.post("/data-providers/{pid}/clear-issues")
def clear_issues(pid: int, db: Session = Depends(get_session)) -> dict[str, Any]:
    conn = _provider(db, pid)
    conn.issues = {}
    db.add(conn)
    db.commit()
    return _result(db, conn)


SAMPLE = {"ticker": "AAPL", "underlying": "AAPL", "symbol": "AAPL", "query": "Apple stock news"}


async def _test_function(t: Tool) -> dict[str, Any]:
    from app.tools.python_tools import PYTHON_TOOLS

    spec = PYTHON_TOOLS.get(t.config.get("function", t.slug))
    if spec is None:
        return {"name": t.name, "ok": False, "result": "No built-in function."}
    required = spec.input_schema.get("required", [])
    if any(r not in SAMPLE for r in required):
        return {"name": t.name, "ok": None, "result": "Not tested: needs inputs only a question gives."}
    args = {r: SAMPLE[r] for r in required}
    if "ticker" in spec.input_schema.get("properties", {}) and "ticker" not in args:
        args["ticker"] = "AAPL"
    try:
        out = await asyncio.wait_for(spec.fn(**args), 30)
        return {"name": t.name, "ok": True, "result": str(out)[:300]}
    except Exception as e:  # report what came back
        return {"name": t.name, "ok": False, "result": f"{type(e).__name__}: {e}"[:300], "entitlement": bool(NOT_ENTITLED.search(str(e)))}


@router.post("/data-providers/{pid}/test")
async def test_provider(pid: int, db: Session = Depends(get_session)) -> dict[str, Any]:
    """One call per function with a sample ticker (AAPL), or the tool list of an MCP server."""
    conn = _provider(db, pid)
    tools = db.exec(select(Tool).where(Tool.connection_id == conn.id, Tool.kind != "model")).all()
    results = []
    for t in tools:
        ok, why = availability(t, conn)
        if not ok:
            results.append({"name": t.name, "ok": False, "result": f"Not available: {why}"})
            continue
        if t.kind == "python":
            r = await _test_function(t)
            if r.get("entitlement"):
                record_issue(conn.id, t.slug, r["result"])
            elif r["ok"] and t.slug in (conn.issues or {}):
                conn.issues = {k: v for k, v in conn.issues.items() if k != t.slug}
                db.add(conn)
                db.commit()
            results.append(r)
        elif t.kind == "mcp_server":
            from app.tools.registry import Toolbox

            try:
                async with Toolbox([t], {conn.id: conn}, lazy=False) as tb:
                    names = [d["name"] for d in tb.definitions if d["name"] != "read_more"]
                results.append({"name": t.name, "ok": bool(names),
                                "result": f"{len(names)} tools: {', '.join(names)}" if names else "The server listed no tools."})
            except Exception as e:
                results.append({"name": t.name, "ok": False, "result": f"{type(e).__name__}: {e}"[:300]})
        else:
            results.append({"name": t.name, "ok": None, "result": "Runs on Anthropic's side; tested when used."})
    db.refresh(conn)
    return {"results": results, "provider": _result(db, conn)}
