"""Providers and data categories.

A provider is a connection to a vendor (IBKR, Massive.com, Yahoo Finance, ...). It's app plumbing: how
to reach the vendor and which .env variable holds its key. You don't edit it; you pick your plan,
switch it on or off, mark it preferred for some data, and set the few settings that differ between
setups (e.g. an MCP server's address).

Data categories are the standard kinds of data (equity quotes, option chains, SEC filings, ...). The
app maps each built-in provider's functions to categories (TOOL_CATEGORIES), and each plan says which
categories it includes and how fresh the data is (real-time, delayed, end of day). Analysts see a
catalog of the providers they may use and pick the ones that fit the question (see
app.tools.registry.Toolbox); team members and skills can be limited to some categories.
"""
from typing import Any

# ── Data categories ───────────────────────────────────────────────────────────
# slug -> label, group, hint. The labels can be renamed (DataCategory); the slugs never change.
CATEGORIES: dict[str, dict[str, str]] = {
    "equity_quotes": {"label": "Equity & ETF quotes", "group": "Quotes", "hint": "Last price, bid/ask, volume for stocks and ETFs"},
    "index_quotes": {"label": "Index quotes", "group": "Quotes", "hint": "Index levels such as SPX, NDX, VIX"},
    "futures_quotes": {"label": "Futures quotes", "group": "Quotes", "hint": "Futures such as /ES, /NQ, /CL"},
    "forex_quotes": {"label": "Forex quotes", "group": "Quotes", "hint": "Currency pairs"},
    "crypto_quotes": {"label": "Crypto quotes", "group": "Quotes", "hint": "Bitcoin, Ether and other crypto"},
    "price_daily": {"label": "Historical prices (daily)", "group": "Prices", "hint": "Daily and weekly bars, indicators"},
    "price_intraday": {"label": "Historical prices (intraday)", "group": "Prices", "hint": "Minute and hourly bars"},
    "implied_vol": {"label": "Implied volatility", "group": "Volatility",
                    "hint": "IV, IV rank and IV percentile of a stock, ETF, index or future"},
    "option_chains": {"label": "Option chains", "group": "Options", "hint": "Strikes, expiries, prices, open interest"},
    "option_greeks": {"label": "Option greeks", "group": "Options", "hint": "Delta, gamma, theta, vega and IV per contract"},
    "order_flow": {"label": "Order flow & dark pool", "group": "Options",
                   "hint": "Unusual options activity, off-exchange (dark pool) prints and short volume"},
    "fundamentals": {"label": "Fundamentals", "group": "Company", "hint": "Financials, valuation, estimates"},
    "sec_filings": {"label": "SEC filings", "group": "Company", "hint": "10-K, 10-Q, 8-K and other EDGAR filings"},
    "insider_trades": {"label": "Insider trades", "group": "Company", "hint": "Form 4 insider buys and sells"},
    "news": {"label": "News", "group": "News", "hint": "Articles from news outlets and wires, by ticker and date"},
    "sentiment": {"label": "Sentiment", "group": "News", "hint": "Scores from news and social posts"},
    "scanners": {"label": "Scanners & stock lists", "group": "Other",
                 "hint": "Pre-defined market scans, index member lists, data for rule scans"},
    "brokerage": {"label": "Brokerage account", "group": "Other", "hint": "Balances, positions, open orders (read-only)"},
    "web_search": {"label": "Web search", "group": "Other",
                   "hint": "The open web: company sites, regulators, blogs, forums, general questions"},
}
SCANNERS = "scanners"
FRESHNESS = {"realtime": "real-time", "delayed": "delayed ~15 min", "eod": "end of day"}
# What using a provider costs (shown on its card and to the analysts).
COSTS = {
    "free": "Free",
    "account": "Free with an account",
    "subscription": "Paid plan",
    "per_call": "Charged per use",
}
# Older category slugs (before providers) -> the new ones.
OLD_CATEGORIES = {
    "realtime_quotes": ["equity_quotes"], "price_history": ["price_daily", "price_intraday"],
    "option_chains": ["option_chains", "option_greeks"], "fundamentals": ["fundamentals"],
    "sec_filings": ["sec_filings"], "insider_trading": ["insider_trades"], "dark_pool": ["order_flow"],
    "news": ["news", "sentiment"], "web_search": ["web_search"], "brokerage": ["brokerage"],
    "screening": ["scanners"], "other": [],
}

# ── Built-in functions -> categories ──────────────────────────────────────────
TOOL_CATEGORIES: dict[str, list[str]] = {
    "web_search": ["web_search", "news"], "web_fetch": ["web_search"], "ddg_search": ["web_search", "news"],
    "price_history": ["price_daily", "price_intraday"], "technical_snapshot": ["price_daily", "scanners"],
    "fundamentals": ["fundamentals"], "options_chain": ["option_chains"],
    "sec_filings": ["sec_filings"], "sec_filing_text": ["sec_filings"], "insider_trades": ["insider_trades"],
    "ibkr_gw_quote": ["equity_quotes"], "ibkr_gw_bars": ["price_daily", "price_intraday"],
    "ibkr_gw_options": ["option_chains", "option_greeks"], "ibkr_gw_scanner": ["scanners"],
    "ibkr_gw_account": ["brokerage"],
    "finra_short_volume": ["order_flow"], "finra_ats_weekly": ["order_flow"],
    "massive_quote": ["equity_quotes"], "massive_bars": ["price_daily", "price_intraday"],
    "massive_option_chain": ["option_chains", "option_greeks"], "massive_news": ["news", "sentiment"],
    "massive_offexchange": ["order_flow"],
    "bigdata_research": ["news", "sentiment", "sec_filings", "fundamentals"],
    "stock_list": ["scanners"],
}


def _plan(slug: str, name: str, cost: str, cats: dict[str, str], note: str = "") -> dict[str, Any]:
    return {"slug": slug, "name": name, "cost": cost, "categories": cats, "note": note}


# ── Built-in providers (by connection slug): coverage and plans ───────────────
# A plan's categories map to their freshness ("" for data that isn't a price). Vendors rename and
# change plans; these describe what's included, so pick the closest or choose Custom.
PROVIDERS: dict[str, dict[str, Any]] = {
    "yahoo": {"coverage": "Stocks, ETFs, indices (^GSPC), futures (ES=F), forex (EURUSD=X) and crypto (BTC-USD) "
                          "as Yahoo symbols, in its price data",
              "plans": [_plan("free", "Free", "free", {"price_daily": "delayed", "price_intraday": "delayed",
                                                       "fundamentals": "", "option_chains": "delayed", "scanners": "delayed"})]},
    "sec_edgar": {"coverage": "US-listed companies",
                  "plans": [_plan("free", "Free", "free", {"sec_filings": "", "insider_trades": ""})]},
    "anthropic_tools": {"coverage": "Claude models only",
                        "plans": [_plan("pay_per_use", "Pay per use", "per_call", {"web_search": "", "news": ""},
                                        "Each web search is billed by Anthropic on top of tokens.")]},
    "duckduckgo": {"coverage": "Search titles and snippets",
                   "plans": [_plan("free", "Free", "free", {"web_search": "", "news": ""})]},
    "stock_lists": {"coverage": "Your stock lists (Tools → Stock lists)",
                    "plans": [_plan("free", "Free", "free", {"scanners": ""})]},
    "finra": {"coverage": "US equities, off-exchange volume only",
              "plans": [_plan("free", "Free", "free", {"order_flow": "eod"})]},
    "ib_gateway": {"coverage": "US stocks and ETFs, their options; your IBKR account",
                   "plans": [
                       _plan("no_data", "No market data subscriptions", "account",
                             {"equity_quotes": "delayed", "price_daily": "delayed", "price_intraday": "delayed",
                              "option_chains": "delayed", "option_greeks": "delayed", "scanners": "", "brokerage": ""},
                             "IBKR sends delayed data without subscriptions; the quote says which it returned."),
                       _plan("us_data", "US market data subscriptions", "subscription",
                             {"equity_quotes": "realtime", "price_daily": "realtime", "price_intraday": "realtime",
                              "option_chains": "realtime", "option_greeks": "realtime", "scanners": "", "brokerage": ""},
                             "Subscriptions are bought in IBKR's Client Portal (e.g. US securities and options bundles)."),
                   ]},
    "massive": {"coverage": "US stocks and ETFs, their options",
                "plans": [
                    _plan("basic", "Free (end of day)", "free",
                          {"equity_quotes": "eod", "price_daily": "eod", "news": "", "sentiment": ""},
                          "Free plans are rate-limited (a few calls a minute)."),
                    _plan("stocks_delayed", "Stocks, delayed", "subscription",
                          {"equity_quotes": "delayed", "price_daily": "delayed", "price_intraday": "delayed",
                           "news": "", "sentiment": ""}),
                    _plan("stocks_realtime", "Stocks, real-time", "subscription",
                          {"equity_quotes": "realtime", "price_daily": "realtime", "price_intraday": "realtime",
                           "order_flow": "realtime", "news": "", "sentiment": ""}),
                    _plan("stocks_options", "Stocks and options, real-time", "subscription",
                          {"equity_quotes": "realtime", "price_daily": "realtime", "price_intraday": "realtime",
                           "order_flow": "realtime", "option_chains": "realtime", "option_greeks": "realtime",
                           "news": "", "sentiment": ""}),
                ]},
    "bigdata": {"coverage": "Global companies: news, filings, transcripts, tearsheets",
                "plans": [_plan("subscription", "Subscription", "subscription",
                                {"news": "", "sentiment": "", "sec_filings": "", "fundamentals": ""})]},
}
CUSTOM = "custom"
# Settings that legitimately differ between setups: (config key, label, help).
SAFE_SETTINGS: dict[str, list[tuple[str, str, str]]] = {
    "bigdata": [("url", "MCP server address", "From your Bigdata.com account, ending in /mcp")],
}
MCP_SETTINGS = [("url", "MCP server address", "The server's URL, e.g. https://example.com/mcp")]
# Shown read-only: settings that live in .env.
ENV_SETTINGS: dict[str, list[tuple[str, str]]] = {
    "ib_gateway": [("IBKR_HOST", "127.0.0.1"), ("IBKR_PORT", "4002 (paper; 4001 live)"), ("IBKR_CLIENT_ID", "17")],
    "massive": [("MASSIVE_API_KEY", ""), ("MASSIVE_BASE_URL", "")],
    "sec_edgar": [("SEC_USER_AGENT", "your app name and contact email")],
    "bigdata": [("BIGDATA_API_KEY", "")],
}


def label(slug: str) -> str:
    return CATEGORIES.get(slug, {}).get("label", slug)


def builtin(conn: Any) -> bool:
    return conn is not None and conn.slug in PROVIDERS


def plans_of(conn: Any) -> list[dict[str, Any]]:
    return PROVIDERS.get(conn.slug, {}).get("plans", []) if conn is not None else []


def plan_of(conn: Any) -> dict[str, Any] | None:
    """The provider's plan (the first one if none is chosen yet), or None for Custom."""
    plans = plans_of(conn)
    if conn is None or conn.plan == CUSTOM or not plans:
        return None
    return next((p for p in plans if p["slug"] == conn.plan), plans[0])


def offered(conn: Any) -> dict[str, str]:
    """What the provider gives you on your plan: category -> freshness ("" for non-price data)."""
    if conn is None:
        return {}
    p = plan_of(conn)
    if p is not None:
        return dict(p["categories"])
    return {k: v for k, v in (conn.custom_categories or {}).items() if k in CATEGORIES}


def cost_of(conn: Any) -> str:
    p = plan_of(conn)
    if p is not None:
        return p["cost"]
    return {"free": "free", "account": "account", "paid": "subscription"}.get(conn.pricing or "", "subscription") \
        if conn is not None else "free"


def tool_categories(tool: Any, conn: Any) -> list[str]:
    """The categories a function supplies on your plan (a custom provider's: what you ticked)."""
    if conn is not None and tool.slug not in TOOL_CATEGORIES and not builtin(conn):
        return list(offered(conn))  # a provider you added: everything you ticked for it
    cats = [c for c in (tool.capabilities or []) if c in CATEGORIES]
    if conn is None:
        return cats
    have = offered(conn)
    return [c for c in cats if c in have]


def freshness_note(tool: Any, conn: Any) -> str:
    """E.g. "Data on your plan: equity quotes delayed ~15 min." (for price data only)."""
    have = offered(conn)
    parts = [f"{label(c).lower()} {FRESHNESS[have[c]]}" for c in tool_categories(tool, conn) if have.get(c) in FRESHNESS]
    return f"Data on your plan: {', '.join(parts)}." if parts else ""
