"""Providers and data categories: plans decide what a provider offers; analysts pick providers from a
catalog; members and skills can be limited to categories."""
import asyncio
import json

from fastapi.testclient import TestClient

from app.agents import loop
from app.main import app
from app.models import Connection, Tool
from app.tools import ibkr_gateway
from app.tools.registry import Toolbox
from tests.test_orchestrator import FakeClient


def send(c, sid, text):
    with c.stream("POST", f"/api/sessions/{sid}/messages", json={"text": text, "proceed": "any"}) as r:
        assert r.status_code == 200, r.read()
        return [json.loads(line[6:]) for line in r.iter_lines() if line.startswith("data: ")]


def cats(c):
    return {x["slug"]: x for x in c.get("/api/data-categories").json()}


def providers(c):
    return {p["slug"]: p for p in c.get("/api/data-providers").json()}


def test_categories_are_specific_and_list_the_providers_offering_them():
    with TestClient(app) as c:
        cs = cats(c)
        assert {"equity_quotes", "index_quotes", "crypto_quotes", "implied_vol", "option_greeks", "web_search"} <= set(cs)
        assert cs["implied_vol"]["group"] == "Volatility" and cs["implied_vol"]["providers"] == []
        # Option greeks: IBKR's plans include them; Massive's free plan doesn't.
        assert [p["name"] for p in cs["option_greeks"]["providers"]] == ["Interactive Brokers (IB Gateway)"]
        team = {r["slug"]: r for r in c.get("/api/team").json()}
        assert team["technical_analyst"]["categories"] == []   # picks from any provider
        assert team["lead"]["categories"] == ["scanners"]


def test_plan_decides_what_a_provider_offers_and_how_fresh():
    with TestClient(app) as c:
        m = providers(c)["massive"]
        assert m["builtin"] and m["plan"] == "basic" and m["offered"]["equity_quotes"] == "eod"
        assert "option_chains" not in m["offered"]
        try:
            r = c.put(f"/api/data-providers/{m['id']}", json={"plan": "stocks_options", "preferred": ["equity_quotes"]})
            assert r.status_code == 200 and r.json()["offered"]["option_greeks"] == "realtime"
            assert "Massive.com" in [p["name"] for p in cats(c)["option_greeks"]["providers"]]
            # Custom: tick what your plan includes.
            r = c.put(f"/api/data-providers/{m['id']}", json={"plan": "custom",
                                                            "custom_categories": {"equity_quotes": "delayed"}})
            assert r.json()["offered"] == {"equity_quotes": "delayed"} and r.json()["preferred"] == ["equity_quotes"]
            assert c.put(f"/api/data-providers/{m['id']}", json={"plan": "gold"}).status_code == 422
            assert c.put(f"/api/data-providers/{m['id']}",
                         json={"custom_categories": {"telepathy": ""}}).status_code == 422
        finally:
            c.put(f"/api/data-providers/{m['id']}", json={"plan": "basic", "preferred": [], "custom_categories": {}})


def test_analyst_picks_providers_from_the_catalog(monkeypatch):
    monkeypatch.setattr(ibkr_gateway, "gateway_reachable", lambda timeout=0.3: True)
    monkeypatch.setenv("MASSIVE_API_KEY", "mk")
    fake = FakeClient()
    monkeypatch.setattr(loop, "client", lambda: fake)

    async def fake_snapshot(ticker):
        return json.dumps({"ticker": ticker})
    from app.tools import python_tools
    monkeypatch.setattr(python_tools.PYTHON_TOOLS["technical_snapshot"], "fn", fake_snapshot)
    with TestClient(app) as c:
        ib = providers(c)["ib_gateway"]
        c.put(f"/api/data-providers/{ib['id']}", json={"preferred": ["equity_quotes"]})
        try:
            sid = c.post("/api/sessions", json={}).json()["id"]
            send(c, sid, "How does NVDA look?")
            specs = [k for k in fake.calls if "Your team" not in k["system"]]
            first = specs[0]
            names = [d["name"] for d in first["tools"]]
            assert names == ["use_providers", "read_more"]        # only the catalog at first
            catalog = first["tools"][0]["description"]
            assert "- ib_gateway: Interactive Brokers (IB Gateway) · Free with an account · Equity & ETF quotes (delayed ~15 min)" in catalog
            assert "PREFERRED for Equity & ETF quotes" in catalog
            assert "- massive: Massive.com · Free · Equity & ETF quotes (end of day)" in catalog
            assert "Charged per use" in catalog                     # Anthropic web search
            # After picking Yahoo, its functions are sent (with freshness on the plan).
            later = specs[1]
            loaded = {d["name"]: d for d in later["tools"]}
            assert {"use_providers", "price_history", "technical_snapshot", "fundamentals", "options_chain"} <= set(loaded)
            assert loaded["price_history"]["description"].startswith("Data on your plan: historical prices (daily) delayed")
            runs = c.get(f"/api/sessions/{sid}/runs").json()
            tech = next(r for r in runs if r["role_slug"] == "technical_analyst")
            assert tech["tool_calls"][0]["input"]["reason"] == "daily prices"   # why, shown in the trace
        finally:
            c.put(f"/api/data-providers/{ib['id']}", json={"preferred": []})


def test_focus_limits_a_member_to_providers_offering_its_categories():
    from sqlmodel import Session, select

    from app.data_categories import Resolver, with_sources
    from app.db import engine
    from app.models import Role
    with TestClient(app):
        with Session(engine) as db:
            r = Resolver(db)
            tech = db.exec(select(Role).where(Role.slug == "technical_analyst")).one()
            tech.categories = ["order_flow"]
            slugs = {r.tools[i].slug for i in with_sources(tech, r).tool_ids}
            assert slugs == {"finra_short_volume", "finra_ats_weekly"}   # Massive's trades aren't on its free plan
            tech.categories = []
            assert len(with_sources(tech, r).tool_ids) > 10


def test_call_cap_and_not_on_plan_errors_are_recorded(monkeypatch):
    async def refused(ticker):
        raise RuntimeError("HTTP 403: NOT_AUTHORIZED - upgrade your plan")
    from app.tools import python_tools
    monkeypatch.setattr(python_tools.PYTHON_TOOLS["massive_quote"], "fn", refused)
    monkeypatch.setenv("MASSIVE_API_KEY", "mk")
    with TestClient(app) as c:
        m = providers(c)["massive"]
        try:
            c.put(f"/api/data-providers/{m['id']}", json={"max_calls_per_run": 1})
            from sqlmodel import Session, select

            from app.db import engine
            with Session(engine) as db:
                conn = db.get(Connection, m["id"])
                tool = db.exec(select(Tool).where(Tool.slug == "massive_quote")).one()

            async def go():
                async with Toolbox([tool], {conn.id: conn}) as tb:
                    first = await tb.execute("massive_quote", {"ticker": "NVDA"})
                    second = await tb.execute("massive_quote", {"ticker": "NVDA"})
                    return first, second
            first, second = asyncio.run(go())
            assert first[1] and "403" in first[0]
            assert second[1] and "limit of 1 calls" in second[0]
            issues = providers(c)["massive"]["issues"]
            assert issues["massive_quote"]["count"] == 1 and "NOT_AUTHORIZED" in issues["massive_quote"]["message"]
            assert c.post(f"/api/data-providers/{m['id']}/clear-issues").json()["issues"] == {}
        finally:
            c.put(f"/api/data-providers/{m['id']}", json={"max_calls_per_run": None})


def test_rename_a_category():
    with TestClient(app) as c:
        try:
            r = c.put("/api/data-categories/equity_quotes", json={"label": "Stock quotes"})
            assert r.status_code == 200 and r.json()["label"] == "Stock quotes"
            assert next(x for x in c.get("/api/capabilities").json() if x["slug"] == "equity_quotes")["label"] == "Stock quotes"
            assert c.put("/api/data-categories/equity_quotes", json={"label": " "}).status_code == 422
        finally:
            c.put("/api/data-categories/equity_quotes", json={"label": "Equity & ETF quotes"})
        tech = next(r for r in c.get("/api/team").json() if r["slug"] == "technical_analyst")
        assert c.put(f"/api/team/{tech['id']}", json={"categories": ["telepathy"]}).status_code == 422


def test_add_and_delete_your_own_mcp_provider():
    with TestClient(app) as c:
        bad = c.post("/api/data-providers", json={"name": "Acme", "url": "ftp://x"})
        assert bad.status_code == 422
        p = c.post("/api/data-providers", json={"name": "Acme Data", "url": "https://acme.example/mcp",
                                                "secret_env": "ACME_API_KEY", "categories": {"crypto_quotes": "realtime"},
                                                "cost": "subscription"}).json()
        assert not p["builtin"] and p["plan"] == "custom" and p["offered"] == {"crypto_quotes": "realtime"}
        assert p["functions"][0]["kind"] == "mcp_server" and not p["ready"]   # no key yet
        assert "Acme Data" in [x["name"] for x in cats(c)["crypto_quotes"]["providers"]]
        r = c.put(f"/api/data-providers/{p['id']}", json={"settings": {"url": "https://acme.example/v2/mcp"}})
        assert r.json()["settings"][0]["value"] == "https://acme.example/v2/mcp"
        ib = providers(c)["ib_gateway"]
        assert c.delete(f"/api/data-providers/{ib['id']}").status_code == 422     # built-ins: switch off
        assert c.put(f"/api/data-providers/{ib['id']}", json={"settings": {"url": "x"}}).status_code == 422
        assert c.delete(f"/api/data-providers/{p['id']}").json() == {"ok": True}
        assert "acme_data" not in providers(c)


def test_scanner_needs_its_sources():
    with TestClient(app) as c:
        t = {x["slug"]: x for x in c.get("/api/tools").json()}
        sc = next(s for s in c.get("/api/screeners").json() if s["slug"] == "oversold_uptrend")
        assert t["technical_snapshot"]["id"] in sc["tool_ids"]
        assert c.put(f"/api/screeners/{sc['id']}", json={"tool_ids": [t["fundamentals"]["id"]]}).status_code == 422
        try:
            c.put(f"/api/screeners/{sc['id']}", json={"tool_ids": []})
            r = c.post(f"/api/screeners/{sc['id']}/run")
            assert r.status_code == 422 and "daily prices" in r.json()["detail"]
        finally:
            c.put(f"/api/screeners/{sc['id']}", json={"tool_ids": sc["tool_ids"]})
