"""Data categories: members pick categories; each category orders and switches its connections."""
import json

from fastapi.testclient import TestClient

from app.agents import loop
from app.main import app
from app.tools import ibkr_gateway
from tests.test_orchestrator import FakeClient


def send(c, sid, text):
    with c.stream("POST", f"/api/sessions/{sid}/messages", json={"text": text, "proceed": "any"}) as r:
        assert r.status_code == 200, r.read()
        return [json.loads(line[6:]) for line in r.iter_lines() if line.startswith("data: ")]


def cats(c):
    return {x["slug"]: x for x in c.get("/api/data-categories").json()}


def tools(c):
    return {t["slug"]: t for t in c.get("/api/tools").json()}


def test_categories_list_connections_in_order_and_members_use_them():
    with TestClient(app) as c:
        rq = cats(c)["realtime_quotes"]
        names = [e["name"] for e in rq["connections"]]
        assert names == ["Interactive Brokers (IB Gateway)", "Massive.com"] and all(e["enabled"] for e in rq["connections"])
        team = {r["slug"]: r for r in c.get("/api/team").json()}
        assert "realtime_quotes" in team["technical_analyst"]["categories"]   # moved from its picked sources
        assert team["lead"]["categories"] == ["screening"]
        scanners = cats(c)["screening"]
        assert scanners["label"] == "Scanners" and scanners["scanners"]


def test_priority_order_and_switches_reach_the_specialist(monkeypatch):
    monkeypatch.setattr(ibkr_gateway, "gateway_reachable", lambda timeout=0.3: True)
    monkeypatch.setenv("MASSIVE_API_KEY", "mk")
    fake = FakeClient()
    monkeypatch.setattr(loop, "client", lambda: fake)
    with TestClient(app) as c:
        t = tools(c)
        tech = next(r for r in c.get("/api/team").json() if r["slug"] == "technical_analyst")
        before = cats(c)["realtime_quotes"]["connections"]
        try:
            c.put(f"/api/team/{tech['id']}", json={"categories": ["realtime_quotes"]})
            # Massive first, then IBKR.
            order = [{"connection_id": e["connection_id"], "enabled": True} for e in reversed(before)]
            r = c.put("/api/data-categories/realtime_quotes", json={"connections": order})
            assert r.status_code == 200 and r.json()["tool_ids"] == [t["massive_quote"]["id"], t["ibkr_gw_quote"]["id"]]
            sid = c.post("/api/sessions", json={}).json()["id"]
            send(c, sid, "How does NVDA look?")
            spec = next(k for k in fake.calls if "Your team" not in k["system"])
            assert [d["name"] for d in spec["tools"] if d["name"] != "read_more"] == ["massive_quote", "ibkr_gw_quote"]
            assert "Massive.com (Massive quote snapshot) → Interactive Brokers (IB Gateway)" in spec["system"]
            # Switch Massive off in this category: only IBKR is left.
            order[0]["enabled"] = False
            assert c.put("/api/data-categories/realtime_quotes", json={"connections": order}).json()["tool_ids"] \
                == [t["ibkr_gw_quote"]["id"]]
            # The list must hold the category's connections, each once.
            assert c.put("/api/data-categories/realtime_quotes", json={"connections": order[:1]}).status_code == 422
        finally:
            c.put("/api/data-categories/realtime_quotes",
                  json={"connections": [{"connection_id": e["connection_id"], "enabled": e["enabled"]} for e in before]})
            c.put(f"/api/team/{tech['id']}", json={"categories": tech["categories"]})


def test_rename_a_category_and_unknown_ones_are_refused():
    with TestClient(app) as c:
        try:
            r = c.put("/api/data-categories/realtime_quotes", json={"label": "Stock quotes"})
            assert r.status_code == 200 and r.json()["label"] == "Stock quotes"
            assert next(x for x in c.get("/api/capabilities").json() if x["slug"] == "realtime_quotes")["label"] == "Stock quotes"
            assert c.put("/api/data-categories/realtime_quotes", json={"label": " "}).status_code == 422
        finally:
            c.put("/api/data-categories/realtime_quotes", json={"label": "Real-time quotes"})
        tech = next(r for r in c.get("/api/team").json() if r["slug"] == "technical_analyst")
        assert c.put(f"/api/team/{tech['id']}", json={"categories": ["telepathy"]}).status_code == 422


def test_a_new_source_joins_its_category_and_leaves_with_it():
    with TestClient(app) as c:
        conn = c.post("/api/connections", json={"slug": "acme", "name": "Acme Data", "kind": "none"}).json()
        src = c.post("/api/tools", json={"slug": "acme_quote", "name": "Acme quote", "kind": "mcp_server",
                                         "connection_id": conn["id"], "capabilities": ["realtime_quotes"]}).json()
        assert cats(c)["realtime_quotes"]["connections"][-1]["name"] == "Acme Data"   # added last
        c.delete(f"/api/tools/{src['id']}")
        c.delete(f"/api/connections/{conn['id']}")
        assert "Acme Data" not in [e["name"] for e in cats(c)["realtime_quotes"]["connections"]]


def test_scanner_needs_its_sources():
    with TestClient(app) as c:
        t = tools(c)
        sc = next(s for s in c.get("/api/screeners").json() if s["slug"] == "oversold_uptrend")
        assert t["technical_snapshot"]["id"] in sc["tool_ids"]
        # Only Scanners-category sources can be picked.
        assert c.put(f"/api/screeners/{sc['id']}", json={"tool_ids": [t["fundamentals"]["id"]]}).status_code == 422
        try:
            c.put(f"/api/screeners/{sc['id']}", json={"tool_ids": []})
            r = c.post(f"/api/screeners/{sc['id']}/run")
            assert r.status_code == 422 and "daily prices" in r.json()["detail"]
        finally:
            c.put(f"/api/screeners/{sc['id']}", json={"tool_ids": sc["tool_ids"]})
