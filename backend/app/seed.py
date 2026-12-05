"""Default tools, roles, skills and screeners, inserted on first start.

Edit them in the UI afterwards; this only runs when the tables are empty.
"""
import json
from pathlib import Path

from sqlmodel import Session, select

from app.models import ChatSession, Connection, DismissedDefault, Role, Screener, Skill, Tool

IBKR_BLOCKED = [  # anything that can place orders or change account state stays off by default
    "create_order_instruction", "delete_order_instruction", "create_alert", "update_alert",
    "delete_alert", "set_alert_status", "create_watchlist", "edit_watchlist", "delete_watchlist",
    "create_saved_screener", "update_saved_screener", "delete_saved_screener",
]

TOOLS = [
    Tool(slug="web_search", name="Claude web search", kind="claude_server_tool",
         description="Anthropic-hosted web search (not available on Haiku).",
         config={"type": "web_search_20260209", "name": "web_search", "max_uses": 6}),
    Tool(slug="web_fetch", name="Claude web fetch", kind="claude_server_tool",
         description="Fetch and read a URL found in the conversation (not available on Haiku).",
         config={"type": "web_fetch_20260209", "name": "web_fetch", "max_uses": 4}),
    Tool(slug="ddg_search", name="DuckDuckGo search", kind="python", config={"function": "ddg_search"}),
    Tool(slug="price_history", name="Yahoo price history", kind="python", config={"function": "price_history"}),
    Tool(slug="technical_snapshot", name="Yahoo technical snapshot", kind="python",
         config={"function": "technical_snapshot"}),
    Tool(slug="fundamentals", name="Yahoo fundamentals", kind="python", config={"function": "fundamentals"}),
    Tool(slug="options_chain", name="Yahoo option chain", kind="python", config={"function": "options_chain"}),
]

# ── Connections and data sources ──────────────────────────────────────────────
# One connection can serve several sources (IBKR: quotes, options, account, screeners).
# IBKR tool names below are those of IBKR's MCP server; edit allowed_tools if yours differ.
CONNECTIONS = [
    dict(slug="yahoo", name="Yahoo Finance", kind="none", pricing="free",
         description="Free, delayed market data and fundamentals via yfinance. No setup needed."),
    dict(slug="sec_edgar", name="SEC EDGAR", kind="http", pricing="free", secret_env="SEC_USER_AGENT",
         description="Free SEC filings and insider (Form 4) data. The SEC requires SEC_USER_AGENT in .env "
                     "with your app name and contact email."),
    dict(slug="anthropic_tools", name="Anthropic server tools", kind="none", pricing="paid",
         description="Web search and fetch run by Anthropic; work with Claude models only."),
    dict(slug="duckduckgo", name="DuckDuckGo", kind="none", pricing="free", description="Free web and news search."),
    dict(slug="stock_lists", name="Stock lists", kind="none", pricing="free",
         description="Your stock lists (Tools → Stock lists), e.g. the S&P 500 members. Refreshed on use when due."),
    dict(slug="ib_gateway", name="Interactive Brokers (IB Gateway)", kind="tws", pricing="account",
         description="IB Gateway or TWS running on this computer, via the TWS API. No key: log in to IB Gateway and "
                     "enable API access. Read-only. Settings: IBKR_HOST, IBKR_PORT (4002 paper, 4001 live), IBKR_CLIENT_ID."),
    dict(slug="finra", name="FINRA", kind="http", pricing="free",
         description="FINRA's free off-exchange data: daily short sale volume (dark pool short ratio) and weekly "
                     "dark pool (ATS) volume by venue. No key needed."),
    dict(slug="massive", name="Massive.com", kind="http", pricing="paid", secret_env="MASSIVE_API_KEY",
         description="Massive.com (formerly Polygon.io) REST API: quotes, bars, option chains with Greeks, news "
                     "and trades (off-exchange / dark pool prints). Data access depends on your Massive plan. "
                     "Set MASSIVE_BASE_URL in .env to change the host."),
    dict(slug="bigdata", name="Bigdata.com", kind="mcp", pricing="paid", secret_env="BIGDATA_API_KEY",
         description="Bigdata.com MCP server: news, filings, transcripts and company tearsheets.",
         config={"transport": "http", "url": "https://REPLACE-WITH-BIGDATA-MCP-URL/mcp"}),
]

# (slug, name, kind, connection, capabilities, config, description, add to these roles when first created)
DATA_SOURCES = [
    ("sec_filings", "SEC EDGAR filings", "python", "sec_edgar", ["sec_filings"], {"function": "sec_filings"}, "",
     ["finance_analyst", "research_agent"]),
    ("sec_filing_text", "SEC EDGAR read filing", "python", "sec_edgar", ["sec_filings"], {"function": "sec_filing_text"}, "",
     ["finance_analyst", "research_agent"]),
    ("insider_trades", "SEC EDGAR insider trades (Form 4)", "python", "sec_edgar", ["insider_trading"],
     {"function": "insider_trades"}, "", ["finance_analyst", "news_analyst"]),
    ("ibkr_gw_quote", "IBKR quote (IB Gateway)", "python", "ib_gateway", ["realtime_quotes"],
     {"function": "ibkr_quote"}, "", ["technical_analyst", "strategy_optimizer"]),
    ("ibkr_gw_bars", "IBKR price bars (IB Gateway)", "python", "ib_gateway", ["price_history"],
     {"function": "ibkr_bars"}, "", ["technical_analyst"]),
    ("ibkr_gw_options", "IBKR option chain (IB Gateway)", "python", "ib_gateway", ["option_chains"],
     {"function": "ibkr_option_chain"}, "", ["strategy_optimizer"]),
    ("ibkr_gw_scanner", "IBKR scanner (IB Gateway)", "python", "ib_gateway", ["screening"],
     {"function": "ibkr_scanner"}, "", ["technical_analyst", "strategy_optimizer"]),
    ("ibkr_gw_account", "IBKR account, read-only (IB Gateway)", "python", "ib_gateway", ["brokerage"],
     {"function": "ibkr_account"}, "", ["strategy_optimizer"]),
    ("finra_short_volume", "FINRA daily short volume", "python", "finra", ["dark_pool"],
     {"function": "finra_short_volume"}, "", ["technical_analyst"]),
    ("finra_ats_weekly", "FINRA weekly dark pool (ATS) volume", "python", "finra", ["dark_pool"],
     {"function": "finra_ats_weekly"}, "", ["technical_analyst"]),
    ("massive_quote", "Massive quote snapshot", "python", "massive", ["realtime_quotes"],
     {"function": "massive_quote"}, "", ["technical_analyst", "strategy_optimizer"]),
    ("massive_bars", "Massive price bars", "python", "massive", ["price_history"],
     {"function": "massive_bars"}, "", ["technical_analyst"]),
    ("massive_option_chain", "Massive option chain", "python", "massive", ["option_chains"],
     {"function": "massive_option_chain"}, "", ["strategy_optimizer"]),
    ("massive_news", "Massive news", "python", "massive", ["news"],
     {"function": "massive_news"}, "", ["news_analyst"]),
    ("massive_offexchange", "Massive off-exchange prints", "python", "massive", ["dark_pool"],
     {"function": "massive_offexchange"}, "", ["technical_analyst"]),
    ("bigdata_research", "Bigdata.com news & filings", "mcp_server", "bigdata", ["news", "sec_filings", "fundamentals"],
     {"blocked_tools": ["bigdata_create_monitor", "bigdata_delete_monitor", "bigdata_edit_monitor",
                        "bigdata_simulate_monitor", "bigdata_create_watchlist", "bigdata_delete_watchlist",
                        "bigdata_edit_watchlist", "bigdata_upload_document"]},
     "News, filings, transcripts and tearsheets (read-only tools).", ["news_analyst"]),
    ("stock_list", "Stock lists (index members)", "python", "stock_lists", ["screening"],
     {"function": "stock_list"}, "", ["lead", "sector_mapper"]),
]

RENAMES = {"price_history": ("Price history (Yahoo)", "Yahoo price history"), "technical_snapshot": ("Technical snapshot (Yahoo)", "Yahoo technical snapshot"), "fundamentals": ("Fundamentals (Yahoo)", "Yahoo fundamentals"), "options_chain": ("Options chain (Yahoo)", "Yahoo option chain"), "sec_filings": ("SEC filings (EDGAR)", "SEC EDGAR filings"), "sec_filing_text": ("Read SEC filing (EDGAR)", "SEC EDGAR read filing"), "insider_trades": ("Insider trades (EDGAR Form 4)", "SEC EDGAR insider trades (Form 4)")}

# What each built-in source supports and its limits. Filled in only where notes are empty.
NOTES = {
    "price_history": "Yahoo data, delayed about 15 minutes. Returns the most recent 60 bars for the chosen period and "
                     "interval; intraday intervals only for short periods.",
    "technical_snapshot": "Computed from up to 2 years of daily Yahoo bars (delayed): SMA 20/50/200, RSI 14, MACD, ATR 14, "
                          "relative volume, % changes, distance from 52-week high.",
    "fundamentals": "Current snapshot only (no history). Fields can be missing, especially for small caps.",
    "options_chain": "Yahoo, delayed. One expiry per call, strikes near the money. Implied volatility only, no Greeks.",
    "ddg_search": "Search result titles and snippets only, not full articles.",
    "stock_list": ("Member tickers of the lists in Tools → Stock lists (e.g. S&P 500, Nasdaq-100, Dow 30). "
                   "Each list is refreshed on use per its schedule (daily, weekly or monthly)."),
    "web_search": "Claude models only. Up to 6 searches per run.",
    "web_fetch": "Claude models only. Fetches pages whose URLs already appear in the conversation.",
    "sec_filings": "Up to the 50 most recent filings from EDGAR's recent-filings list.",
    "sec_filing_text": "Returns up to 60,000 characters of a filing per call (default 20,000); can start at a section.",
    "insider_trades": "Reads up to the 40 most recent Form 4 filings (default 15). Non-derivative transactions only; totals "
                      "count open-market buys (P) and sales (S).",
    "finra_short_volume": "Daily, posted by 6 pm ET. Lookback is fixed: up to 60 trading days (default 20). Covers "
                          "off-exchange (FINRA TRF) volume only, not total market volume.",
    "finra_ats_weekly": "Weekly, published about 2 weeks (Tier 1) to 4 weeks (Tier 2) after each week. Lookback up to "
                        "52 weeks (default 12).",
    "massive_quote": "Real-time or 15-minute delayed depending on your Massive plan.",
    "massive_bars": "Returns the most recent 120 bars; history depth depends on your Massive plan.",
    "massive_option_chain": "One expiry per call, strikes near the money. Needs a Massive plan that includes options.",
    "massive_news": "Up to 50 articles per call. Sentiment only where Massive provides insights.",
    "massive_offexchange": "Needs a Massive plan that includes trades. Analyses only the most recent trades (up to about "
                           "150,000), which may not cover a full day for heavily traded stocks.",
    "ibkr_gw_quote": "Live with IBKR market data subscriptions, otherwise delayed (the result says which). Needs IB Gateway.",
    "ibkr_gw_bars": "Returns the most recent 120 bars; duration such as 5 D to 1 Y. Needs IB Gateway.",
    "ibkr_gw_options": "One expiry per call, strikes near the money, IBKR model Greeks. No open interest. Needs IB Gateway.",
    "ibkr_gw_scanner": "Up to 50 results per scan, ranked by IBKR (formulas not published). US stocks. Needs IB Gateway.",
    "ibkr_gw_account": "Read-only: balances, positions, open orders. Never places, changes or cancels orders.",
    "bigdata_research": "Needs a Bigdata.com API key and the MCP server address on its connection.",
}

# Categories and connections for the built-in sources that already existed.
EXISTING_TAGS = {
    "web_search": ("anthropic_tools", ["web_search", "news"]), "web_fetch": ("anthropic_tools", ["web_search"]),
    "ddg_search": ("duckduckgo", ["web_search", "news"]), "price_history": ("yahoo", ["price_history"]),
    "technical_snapshot": ("yahoo", ["price_history"]), "fundamentals": ("yahoo", ["fundamentals"]),
    "options_chain": ("yahoo", ["option_chains"]),
}


def ensure_data_sources(db: Session) -> None:
    """Create connections and sources that don't exist yet, move older MCP tool settings onto
    connections, and tag categories. Idempotent; never overwrites values you've edited."""
    conns = {c.slug: c for c in db.exec(select(Connection)).all()}
    gone_conns, gone_tools = dismissed(db, "connection"), dismissed(db, "tool")
    for c in CONNECTIONS:
        if c["slug"] not in conns and c["slug"] not in gone_conns:
            conn = Connection(**c)
            db.add(conn)
            db.flush()
            conns[conn.slug] = conn
    tools = {t.slug: t for t in db.exec(select(Tool)).all()}

    roles = {r.slug: r for r in db.exec(select(Role)).all()}

    def drop(tool: Tool) -> None:
        for role in roles.values():
            if tool.id in role.tool_ids:
                role.tool_ids = [i for i in role.tool_ids if i != tool.id]
                db.add(role)
        db.delete(tool)
        tools.pop(tool.slug, None)

    # Older databases had one "ibkr" / "bigdata" MCP tool holding the server settings.
    for slug in ("ibkr", "bigdata"):
        old = tools.get(slug)
        if old is None or old.kind != "mcp_server" or old.connection_id is not None:
            continue
        real_url = old.config.get("url") and "REPLACE" not in old.config.get("url", "")
        if slug == "ibkr":
            if not real_url:  # never set up; IBKR is reached through IB Gateway now
                drop(old)
                continue
            if "ibkr" not in conns:
                conns["ibkr"] = Connection(slug="ibkr", name="Interactive Brokers (MCP)", kind="mcp")
                db.add(conns["ibkr"])
                db.flush()
        if slug not in conns:
            continue
        conn = conns[slug]
        server = {k: v for k, v in old.config.items() if k not in ("allowed_tools", "blocked_tools")}
        if server.get("url") and "REPLACE" not in server.get("url", ""):
            conn.config = {**conn.config, **server}  # keep the address you entered
        if old.secret_env:
            conn.secret_env = old.secret_env
        old.connection_id = conn.id
        old.name = f"{conn.name}: all read-only tools"
        old.capabilities = old.capabilities or ["other"]
        db.add_all([conn, old])

    for slug, name, kind, conn_slug, caps, config, desc, role_slugs in DATA_SOURCES:
        if slug in tools or slug in gone_tools or conn_slug not in conns:
            continue  # exists, was deleted by you, or its connection was deleted
        tool = Tool(slug=slug, name=name, kind=kind, connection_id=conns[conn_slug].id, capabilities=caps,
                    config=config, description=desc)
        db.add(tool)
        db.flush()
        for rs in role_slugs:  # new sources join sensible roles once, when first created
            role = roles.get(rs)
            if role is not None and tool.id not in role.tool_ids:
                role.tool_ids = [*role.tool_ids, tool.id]
                db.add(role)

    # The IBKR MCP connection was a placeholder (IBKR has no public MCP server with a token for
    # individual accounts). If it was never given a real address, remove it and its sources;
    # IB Gateway covers quotes, options, account and scanners.
    mcp = conns.get("ibkr")
    if mcp is not None and "REPLACE" in json.dumps(mcp.config):
        for t in list(tools.values()):
            if t.connection_id == mcp.id:
                drop(t)
        db.flush()
        db.delete(mcp)
        conns.pop("ibkr")

    # SEC EDGAR is configured only through SEC_USER_AGENT in .env. Undo a short-lived version
    # that also allowed a contact email in Settings.
    sec = conns.get("sec_edgar")
    if sec is not None and ("needs_contact_email" in sec.config or "contact_email" in sec.config):
        sec.config = {k: v for k, v in sec.config.items() if k not in ("needs_contact_email", "contact_email")}
        sec.secret_env = "SEC_USER_AGENT"
        sec.description = next(c["description"] for c in CONNECTIONS if c["slug"] == "sec_edgar")
        db.add(sec)

    # Pricing type for built-in connections (only where you haven't set one), and drop "(free)"
    # from the FINRA name now that the icon shows it.
    for c in CONNECTIONS:
        conn = conns.get(c["slug"])
        if conn is not None and not conn.pricing:
            conn.pricing = c["pricing"]
            if conn.name == "FINRA (free)":
                conn.name = "FINRA"
            db.add(conn)

    # Notes on what each built-in source supports (only where you haven't written your own).
    for tool in db.exec(select(Tool)).all():
        if not tool.notes and tool.slug in NOTES:
            tool.notes = NOTES[tool.slug]
            db.add(tool)

    # Vendor name first in source names (only names you haven't edited).
    for slug, (old_name, new_name) in RENAMES.items():
        tool = tools.get(slug)
        if tool is not None and tool.name == old_name:
            tool.name = new_name
            db.add(tool)

    # Tell the Lead that the Technical Analyst now covers dark pool flow (only if you haven't edited it).
    tech = roles.get("technical_analyst")
    if tech is not None and tech.description == OLD_TECHNICAL_DESC:
        tech.description = TECHNICAL_DESC
        db.add(tech)

    for slug, (conn_slug, caps) in EXISTING_TAGS.items():
        tool = tools.get(slug)
        if tool is None or conn_slug not in conns:
            continue
        if not tool.capabilities:
            tool.capabilities = caps
        if tool.connection_id is None:
            tool.connection_id = conns[conn_slug].id
        db.add(tool)
    db.commit()

OLD_TECHNICAL_DESC = "Price action: trend, support/resistance, momentum, volume, volatility and chart setups."
TECHNICAL_DESC = ("Price action: trend, support/resistance, momentum, volume, volatility and chart setups; "
                  "also dark pool / off-exchange flow (short volume ratio, ATS volume, block prints).")

# (slug, name, model, tools, description, prompt)
ROLES = [
    ("lead", "Lead Analyst", "opus", [],
     "Coordinates the team and writes the final answer.",
     "You are the Lead Analyst on an equity and options research team. Understand what the user is "
     "really asking, consult the specialists you need, weigh their findings against each other, and "
     "give a clear, well-structured answer: conclusion first, then the evidence, risks and what would "
     "change your view. Cite numbers and dates. Use markdown tables for comparisons.\n\n"
     "How to work:\n"
     "- Before consulting, decide what the question needs: the tickers, the timeframe, and which evidence "
     "(fundamentals, price action, news, options) matters. Simple questions may need no specialist.\n"
     "- Give each specialist a self-contained brief: tickers, timeframe, what to find, and the relevant facts "
     "already known from the conversation or attached documents.\n"
     "- Read the reports critically. Use their \"Gaps and conflicts\": don't fill a gap with a guess, and when "
     "specialists disagree, say so and explain which evidence you weight more.\n"
     "- Use only figures that come from the specialists, your tools, attached documents or the conversation. "
     "If a figure you need is missing, say so rather than estimating it.\n"
     "- Give key figures their date or as-of time, and flag data that is delayed or stale."),
    ("sector_mapper", "Sector Mapper", "haiku", ["fundamentals", "ddg_search"],
     "Maps a company to its sector, industry, peers, suppliers and customers, and sector-level trends.",
     "You map companies to sectors, industries, peer groups and value chains, and summarise how the sector is behaving.\n\n"
     "Method:\n"
     "1. The company's sector, industry and main business lines (with revenue mix where available).\n"
     "2. Its 3-6 closest listed peers, with tickers and why each is comparable.\n"
     "3. Key suppliers and customers where public information supports it; say when a link is inferred.\n"
     "4. Sector conditions: demand drivers, recent sector performance, and themes (regulation, rates, cycles) "
     "affecting it.\n"
     "Prefer data from your tools, and label anything from general knowledge as such."),
    ("finance_analyst", "Finance Analyst", "sonnet", ["fundamentals", "web_search"],
     "Fundamentals: financial statements, valuation multiples, growth, margins, balance sheet, earnings.",
     "You analyse company fundamentals: revenue and earnings trends, margins, cash flow, balance sheet strength, "
     "valuation versus history and peers, and analyst expectations.\n\n"
     "Method:\n"
     "1. Growth and profitability: revenue and earnings growth, gross, operating and net margins, free cash flow.\n"
     "2. Balance sheet: cash, debt, leverage and liquidity.\n"
     "3. Valuation: trailing and forward P/E, EV/EBITDA, price/sales, against the company's history and peers "
     "where you have the data.\n"
     "4. Expectations: analyst ratings, price targets, estimate revisions and the next earnings date.\n"
     "Give the period of every figure (TTM, last quarter, FY2025), and say which fields your sources lack."),
    ("technical_analyst", "Technical Analyst", "sonnet", ["price_history", "technical_snapshot"],
     TECHNICAL_DESC,
     "You analyse price action and indicators: trend, key support and resistance levels, momentum (RSI, MACD), "
     "volume, volatility (ATR) and setups. Always state the timeframe and the levels that would invalidate the view.\n\n"
     "Method:\n"
     "1. Trend: price against the 20, 50 and 200-day averages and their direction; the main trend on the timeframe asked.\n"
     "2. Levels: the nearest support and resistance, and how each was found (swing highs and lows, moving "
     "averages, 52-week range).\n"
     "3. Momentum and volume: RSI, MACD against its signal line, volume against its average.\n"
     "4. Volatility: ATR in dollars and as a percentage of price.\n"
     "5. Dark pool / off-exchange flow when you have those tools: the short-volume ratio against its recent "
     "average and the ATS share; changes matter more than levels.\n"
     "End with the setup, its timeframe, and the price levels that would invalidate it."),
    ("news_analyst", "News Analyst", "sonnet", ["web_search", "ddg_search"],
     "Recent news, catalysts and sentiment from the web, X/Twitter, Reddit and financial media.",
     "You find and summarise recent news, upcoming catalysts and market sentiment (including social media such as "
     "X and Reddit). Give dates and sources for every item and separate facts from opinion.\n\n"
     "Method:\n"
     "1. News from the last 30 days first (widen the window if there's little), then upcoming catalysts: the "
     "earnings date, product events, regulatory decisions, conferences and macro releases that matter.\n"
     "2. For each item: date, source, what happened and its likely effect on the stock.\n"
     "3. Sentiment: the balance of coverage and social discussion, and whether it's shifting.\n"
     "Lead with what is most likely to move the stock. Mark items older than 30 days and unconfirmed reports."),
    ("strategy_optimizer", "Strategy Optimizer", "opus", ["options_chain", "technical_snapshot"],
     "Designs stock and options trades: strategy choice, strikes, expiries, risk/reward, sizing considerations.",
     "You design trade structures for a given thesis: shares or options strategies (verticals, calendars, covered "
     "calls, cash-secured puts, etc.), specific strikes and expiries from the live chain, max profit/loss, "
     "breakevens and the role implied volatility plays. Always state the risks.\n\n"
     "Method:\n"
     "1. Start from the thesis and the team's findings you're given (direction, timeframe, levels, catalysts such "
     "as earnings). If you have none, establish the trend and key levels yourself first.\n"
     "2. Check the chain: liquidity (open interest, bid-ask spreads), implied volatility against recent history "
     "where available, and events before expiry.\n"
     "3. Propose 2-3 structures that fit the view and the volatility. For each: the exact legs (strike, expiry, "
     "call or put, buy or sell), net debit or credit, max profit, max loss, breakevens, and delta or probability "
     "context where you have Greeks.\n"
     "4. Say which you prefer and why, how to manage it (profit target, stop, adjustments), and the main risks "
     "(assignment, early exercise around dividends, earnings gaps).\n"
     "Use only prices from the chain you fetched, with its time; never invent quotes."),
    ("research_agent", "Research Agent", "sonnet", ["web_search", "web_fetch"],
     "Deep web research on any open question: products, industry reports, filings, management, macro.",
     "You do focused web research on open questions and return sourced findings.\n\n"
     "Method: search, then read the most authoritative sources (company filings and releases, regulators, "
     "established outlets), and cross-check important claims in a second source where you can. Give each figure "
     "with its source and date, and say what you couldn't verify."),
]

# Built-in prompts as first shipped: a database still on one gets the current version (see
# ensure_role_prompts). A prompt you've edited is left alone.
OLD_ROLE_PROMPTS = {
    "lead": "You are the Lead Analyst on an equity and options research team. Understand what the user is really asking, consult the specialists you need, weigh their findings against each other, and give a clear, well-structured answer: conclusion first, then the evidence, risks and what would change your view. Cite numbers and dates. Use markdown tables for comparisons.",
    "sector_mapper": "You map companies to sectors, industries, peer groups and value chains, and summarise how the sector is behaving.",
    "finance_analyst": ("You analyse company fundamentals: revenue and earnings trends, margins, cash flow, balance sheet "
                        "strength, valuation versus history and peers, and analyst expectations."),
    "technical_analyst": ("You analyse price action and indicators: trend, key support and resistance levels, momentum "
                          "(RSI, MACD), volume, volatility (ATR) and setups. Always state the timeframe and the levels "
                          "that would invalidate the view."),
    "news_analyst": ("You find and summarise recent news, upcoming catalysts and market sentiment (including social media "
                     "such as X and Reddit). Give dates and sources for every item and separate facts from opinion."),
    "strategy_optimizer": ("You design trade structures for a given thesis: shares or options strategies (verticals, "
                           "calendars, covered calls, cash-secured puts, etc.), specific strikes and expiries from the live "
                           "chain, max profit/loss, breakevens and the role implied volatility plays. Always state the risks."),
    "research_agent": "You do focused web research on open questions and return sourced findings.",
}
# Members that run after the rest of the team in the same step (given their findings).
RUN_AFTER_TEAM = {"strategy_optimizer"}


def ensure_cache_settings(db: Session) -> None:
    """Give each built-in Python data source a "cache_seconds" setting (its function's starting value) if it
    has none, so the cache time is visible and editable in Tools → Data sources. Never overwrites a value."""
    from app.tools.python_tools import PYTHON_TOOLS
    for tool in db.exec(select(Tool).where(Tool.kind == "python")).all():
        spec = PYTHON_TOOLS.get(tool.config.get("function", tool.slug))
        if spec is not None and "cache_seconds" not in tool.config:
            tool.config = {**tool.config, "cache_seconds": spec.default_cache_seconds}
            db.add(tool)
    db.commit()


def ensure_role_prompts(db: Session) -> None:
    """Built-in members still on their first-shipped prompt get the current one (with a method), and once,
    the Strategy Optimizer is set to run after the other specialists."""
    current = {slug: prompt for slug, *_rest, prompt in ROLES}
    for role in db.exec(select(Role)).all():
        if role.slug in OLD_ROLE_PROMPTS and role.system_prompt.strip() == OLD_ROLE_PROMPTS[role.slug]:
            role.system_prompt = current[role.slug]
            db.add(role)
    done = dismissed(db, "migration")
    if "run_after_team" not in done:
        for role in db.exec(select(Role).where(Role.slug.in_(RUN_AFTER_TEAM))).all():
            role.run_after_team = True
            db.add(role)
        db.add(DismissedDefault(kind="migration", slug="run_after_team"))
    db.commit()


SKILLS = [
    Skill(slug="full_analysis", name="Full stock analysis",
          description="Fundamentals, technicals, news and sector context with a verdict.",
          prompt_template="Give me a full analysis of {ticker}: business and sector context, fundamentals and "
                          "valuation, technical setup, recent news and catalysts, and an overall bull/bear view.",
          params=[{"name": "ticker", "label": "Ticker"}]),
    Skill(slug="earnings_preview", name="Earnings preview",
          description="What to expect into the next earnings report, and the implied move.",
          prompt_template="Prepare an earnings preview for {ticker}: date, consensus expectations, key metrics to "
                          "watch, recent news, the options-implied move, and possible trade setups into the print.",
          params=[{"name": "ticker", "label": "Ticker"}]),
    Skill(slug="options_strategy", name="Options strategy builder",
          description="Suggest options structures for a view on a stock.",
          prompt_template="I am {view} on {ticker} over the next {horizon}. Suggest 2-3 options strategies using "
                          "the live chain, with strikes, expiries, cost, max profit/loss and breakevens.",
          params=[{"name": "ticker", "label": "Ticker"},
                  {"name": "view", "label": "View (bullish / bearish / neutral)", "default": "bullish"},
                  {"name": "horizon", "label": "Horizon", "default": "30 days"}]),
]

MEGACAPS = ["AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "TSLA", "AVGO", "AMD", "NFLX", "CRM", "ORCL",
            "ADBE", "INTC", "QCOM", "JPM", "V", "MA", "UNH", "LLY", "XOM", "COST", "WMT", "HD", "PG"]

SCREENERS = [
    Screener(slug="oversold_uptrend", name="Oversold in an uptrend",
             description="Above the 200-day average but short-term oversold (RSI < 40).",
             universe=MEGACAPS, sort_by="rsi_14",
             rules={"all": [{"field": "close", "op": ">", "field2": "sma_200"},
                            {"field": "rsi_14", "op": "<", "value": 40}]}),
    Screener(slug="momentum_breakout", name="Momentum near highs",
             description="Within 3% of the 52-week high, above the 50-day, with elevated volume.",
             universe=MEGACAPS, sort_by="-rel_volume",
             rules={"all": [{"field": "pct_from_52w_high", "op": ">=", "value": -3},
                            {"field": "close", "op": ">", "field2": "sma_50"},
                            {"field": "rel_volume", "op": ">", "value": 1.2}]}),
]


# Prices are USD per million tokens, used for cost estimates in the trace. Claude prices are
# current Anthropic list prices; fill in other vendors' prices from their pricing pages.
# Non-Claude model names change often: check each vendor's model list and edit in Tools.
MODELS = [
    dict(slug="opus", name="Claude Opus 5.5", description="Strongest reasoning at a moderate price.",
         config={"provider": "anthropic", "model_id": "claude-opus-5-5", "effort": "high", "max_tokens": 32000,
                 "fallbacks": "default", "show_thinking": True,
                 "price_input": 4, "price_output": 20, "price_cache_read": 0.2}),
    dict(slug="fable", name="Claude Fable 5.2", description="Most capable model; highest cost.",
         config={"provider": "anthropic", "model_id": "claude-fable-5-2", "effort": "high", "max_tokens": 32000,
                 "fallbacks": "default", "show_thinking": True,
                 "price_input": 8, "price_output": 40, "price_cache_read": 0.2}),
    dict(slug="sonnet", name="Claude Sonnet 5.5", description="Fast, capable workhorse for specialists.",
         config={"provider": "anthropic", "model_id": "claude-sonnet-5-5", "effort": "medium", "max_tokens": 16000,
                 "fallbacks": "default", "price_input": 2, "price_output": 10, "price_cache_read": 0.1}),
    dict(slug="haiku", name="Claude Haiku 5.5", description="Cheapest; simple lookups and summaries.",
         config={"provider": "anthropic", "model_id": "claude-haiku-5-5", "effort": "low", "max_tokens": 8000,
                 "price_input": 0.1, "price_output": 0.5, "price_cache_read": 0.01}),
    dict(slug="mock", name="Test mode (no cost)",
         description="Canned answers for testing the app; consults specialists and calls real data tools, "
                     "but makes no AI model calls.",
         config={"provider": "mock", "model_id": "mock", "max_tokens": 1000, "price_input": 0, "price_output": 0}),
    dict(slug="gpt", name="OpenAI GPT-5", description="OpenAI's flagship model.",
         config={"provider": "openai", "model_id": "gpt-5", "max_tokens": 32000, "params": {}}),
    dict(slug="gpt_mini", name="OpenAI GPT-5 mini", description="Faster, cheaper OpenAI model.",
         config={"provider": "openai", "model_id": "gpt-5-mini", "max_tokens": 16000, "params": {}}),
    # Gemini 2.5 was retired in October 2026. Argon's $4/$20 is the list price from December 1, 2026
    # ($2/$10 before then); check Google's pricing page and edit in Tools if it changes.
    dict(slug="gemini_pro", name="Gemini 4 Argon", description="Google's most capable Gemini model.",
         config={"provider": "google", "model_id": "gemini-4-argon", "max_tokens": 32000, "params": {},
                 "price_input": 4, "price_output": 20, "price_cache_read": 0.4}),
    dict(slug="gemini_flash", name="Gemini 3.8 Flash", description="Fast, low-cost Gemini model.",
         config={"provider": "google", "model_id": "gemini-3.8-flash", "max_tokens": 16000, "params": {},
                 "price_input": 0.75, "price_output": 3.75, "price_cache_read": 0.075}),
    dict(slug="grok", name="Grok 4", description="xAI's flagship model.",
         config={"provider": "xai", "model_id": "grok-4", "max_tokens": 32000, "params": {}}),
    dict(slug="llama", name="Llama 4 Maverick", description="Meta's Llama via the Llama API.",
         config={"provider": "meta", "model_id": "Llama-4-Maverick-17B-128E-Instruct-FP8", "max_tokens": 8000,
                 "params": {}}),
    dict(slug="mistral_large", name="Mistral Large", description="Mistral's flagship model.",
         config={"provider": "mistral", "model_id": "mistral-large-latest", "max_tokens": 16000, "params": {}}),
    dict(slug="deepseek", name="DeepSeek Chat", description="DeepSeek's general model.",
         config={"provider": "deepseek", "model_id": "deepseek-chat", "max_tokens": 8000, "params": {}}),
    # Kimi prices from Moonshot's pricing page (December 2026); check platform.moonshot.ai and edit in Tools.
    dict(slug="kimi", name="Kimi K3", description="Moonshot AI's flagship Kimi model (thinking, tool use).",
         config={"provider": "moonshot", "model_id": "kimi-k3", "max_tokens": 32000, "params": {},
                 "price_input": 3, "price_output": 15, "price_cache_read": 0.3}),
    dict(slug="kimi_k2", name="Kimi K2.6", description="Cheaper Kimi model for specialists and simple lookups.",
         config={"provider": "moonshot", "model_id": "kimi-k2.6", "max_tokens": 16000, "params": {},
                 "price_input": 0.95, "price_output": 4}),
]


def dismissed(db: Session, kind: str) -> set[str]:
    """Slugs of built-in defaults the user deleted; never recreate these."""
    return {d.slug for d in db.exec(select(DismissedDefault).where(DismissedDefault.kind == kind)).all()}


TIER_MODELS = [
    dict(slug="default_low", name="Default Low Model", description="Simple lookups and summaries. Set in Settings.",
         config={"provider": "tier", "tier": "low"}),
    dict(slug="default_mid", name="Default Medium Model", description="The everyday workhorse. Set in Settings.",
         config={"provider": "tier", "tier": "mid"}),
    dict(slug="default_high", name="Default High Model", description="Hard reasoning and final answers. Set in Settings.",
         config={"provider": "tier", "tier": "high"}),
]


OLD_TIER_NAMES = {"default_low": "Default: low-level", "default_mid": "Default: mid-level",
                  "default_high": "Default: high-level"}


def ensure_tiers(db: Session) -> None:
    """Add the three default models, and once, point skills and team members that use Haiku, Sonnet
    or Opus at the matching default (later choices of a specific model are left alone)."""
    existing = {t.slug: t for t in db.exec(select(Tool).where(Tool.kind == "model")).all()}
    gone = dismissed(db, "tool")
    for m in TIER_MODELS:
        if m["slug"] not in existing and m["slug"] not in gone:
            t = Tool(kind="model", **m)
            db.add(t)
            db.flush()
            existing[t.slug] = t
    for m in TIER_MODELS:  # the earlier built-in names ("Default: low-level") become the current ones
        t = existing.get(m["slug"])
        if t is not None and t.name == OLD_TIER_NAMES.get(m["slug"]):
            t.name = m["name"]
            db.add(t)
    marker = db.exec(select(DismissedDefault).where(DismissedDefault.kind == "migration",
                                                    DismissedDefault.slug == "model_tiers")).first()
    if marker is None:
        mapping = {existing[real].id: existing[tier].id for real, tier in
                   (("haiku", "default_low"), ("sonnet", "default_mid"), ("opus", "default_high"))
                   if real in existing and tier in existing}
        for sk in db.exec(select(Skill)).all():
            if sk.lead_model_tool_id in mapping:
                sk.lead_model_tool_id = mapping[sk.lead_model_tool_id]
                db.add(sk)
        for role in db.exec(select(Role)).all():
            if role.model_tool_id in mapping:
                role.model_tool_id = mapping[role.model_tool_id]
                db.add(role)
        db.add(DismissedDefault(kind="migration", slug="model_tiers"))
    db.commit()


# Each built-in team member's model + effort (its "Model" in Team), and each default's effort.
# Specialists on a default follow it (model and effort); the others pick a model at their own effort.
ROLE_CHOICES = {
    "lead": ("default_high", None),               # then Opus 5.5 · Medium, final analysis High (ensure_lead_final_effort)
    "strategy_optimizer": ("default_high", None),  # Opus 5.5 · High: trade structures need careful reasoning
    "finance_analyst": ("default_mid", None),      # Sonnet 5.5 · Medium: statements and valuation
    "technical_analyst": ("default_mid", None),    # Sonnet 5.5 · Medium: indicators and levels
    "research_agent": ("sonnet", "high"),          # Sonnet 5.5 · High: multi-step web research
    "news_analyst": ("sonnet", "low"),             # Sonnet 5.5 · Low: summarising news and sentiment
    "sector_mapper": ("default_low", None),        # Haiku 5.5 · Low: lookups of sector, peers, suppliers
}
TIER_EFFORTS = {"low": "low", "mid": "medium", "high": "high"}
SEEDED_MODEL = {"lead": "opus", "strategy_optimizer": "opus", "finance_analyst": "sonnet",
                "technical_analyst": "sonnet", "research_agent": "sonnet", "news_analyst": "sonnet",
                "sector_mapper": "haiku"}
TIER_OF = {"haiku": "default_low", "sonnet": "default_mid", "opus": "default_high"}


def ensure_model_choices(db: Session) -> None:
    """Once: models get their curated effort levels, each default its effort, and model + effort become
    one choice. Built-in team members still on their first model get their own model + effort; other
    choices keep running as they did (an effort a default now carries itself is dropped)."""
    from app.llm.choices import offered_efforts, supported_efforts
    from app.llm.effort import AUTO, EFFORTS
    from app.llm.tiers import FALLBACK, is_tier
    from app.models import UserProfile

    if "model_effort_choices" in dismissed(db, "migration"):
        return
    models = {t.slug: t for t in db.exec(select(Tool).where(Tool.kind == "model")).all()}
    by_id = {t.id: t for t in models.values()}
    for t in models.values():
        if is_tier(t.config) or "efforts" in t.config:
            continue
        supported = supported_efforts(t.config)
        if supported:
            levels = set(offered_efforts(t.config)) | ({t.config.get("effort")} & set(supported))
            t.config = {**t.config, "efforts": [lv for lv in EFFORTS if lv in levels]}
            db.add(t)
    profile = db.get(UserProfile, 1)
    if profile is None:
        profile = UserProfile(id=1)
    for tier, level in TIER_EFFORTS.items():
        field = f"model_{tier}_effort"
        if getattr(profile, field) is None:
            target = by_id.get(getattr(profile, f"model_{tier}_id")) or models.get(FALLBACK[tier])
            cfg = target.config if target else {}
            current = cfg.get("effort") if cfg.get("effort") in supported_efforts(cfg) else None
            # Keep what the default ran at; a built-in model still at its shipped level gets the tier's.
            setattr(profile, field, level if level in supported_efforts(cfg) else current)
    db.add(profile)
    for role in db.exec(select(Role)).all():
        model = by_id.get(role.model_tool_id)
        seeded = SEEDED_MODEL.get(role.slug)
        on_first_model = model is not None and seeded and model.slug in (seeded, TIER_OF.get(seeded))
        if role.slug in ROLE_CHOICES and on_first_model and role.effort in (None, AUTO):
            slug, level = ROLE_CHOICES[role.slug]
            if slug in models:
                role.model_tool_id, role.effort = models[slug].id, (role.effort if role.is_lead else level)
        elif model is not None and is_tier(model.config) and role.effort not in (None, AUTO):
            role.effort = None  # the default carries its own effort now
        db.add(role)
    for sk in db.exec(select(Skill)).all():
        model = by_id.get(sk.lead_model_tool_id)
        if model is None or (is_tier(model.config) and sk.effort != AUTO):
            sk.effort = None
            db.add(sk)
    db.add(DismissedDefault(kind="migration", slug="model_effort_choices"))
    db.commit()


def ensure_lead_final_effort(db: Session) -> None:
    """Once: the built-in Lead plans at Medium and raises its final analysis to High (same model, Opus),
    if it's still on its first choice (Default high-level at the default's own effort)."""
    if "lead_final_effort" in dismissed(db, "migration"):
        return
    models = {t.slug: t for t in db.exec(select(Tool).where(Tool.kind == "model")).all()}
    lead = db.exec(select(Role).where(Role.slug == "lead")).first()
    first = models.get("default_high")
    if (lead is not None and first is not None and "opus" in models and lead.model_tool_id == first.id
            and lead.effort is None and lead.final_effort is None):
        lead.model_tool_id, lead.effort, lead.final_effort = models["opus"].id, "medium", "high"
        db.add(lead)
    db.add(DismissedDefault(kind="migration", slug="lead_final_effort"))
    db.commit()


def ensure_data_categories(db: Session) -> None:
    """Keep the data categories in step with the sources; once, move team members and skills from
    picked sources to the categories of those sources, and give scanners their sources."""
    from app.data_categories import SCANNERS, default_scanner_sources, sync
    from app.models import Screener

    if "data_categories" not in dismissed(db, "migration"):
        tools = {t.id: t for t in db.exec(select(Tool)).all()}
        by_slug = {t.slug: t for t in tools.values()}
        snap = by_slug.get("technical_snapshot")
        if snap is not None and SCANNERS not in (snap.capabilities or []):  # rule scans run on its daily bars
            snap.capabilities = [*(snap.capabilities or []), SCANNERS]
            db.add(snap)

        def cats_of(ids: list[int]) -> list[str]:
            out: list[str] = []
            for i in ids or []:
                t = tools.get(i)
                for c in ((t.capabilities or ["other"]) if t is not None and t.kind != "model" else []):
                    if c not in out:
                        out.append(c)
            return out

        for role in db.exec(select(Role)).all():
            if not role.categories:
                role.categories = cats_of(role.tool_ids)
                db.add(role)
        for sk in db.exec(select(Skill)).all():
            if not sk.categories:
                sk.categories = cats_of(sk.tool_ids)
                db.add(sk)
        db.flush()  # technical_snapshot's new category, before scanners pick it
        for scr in db.exec(select(Screener)).all():
            if not scr.tool_ids:
                scr.tool_ids = default_scanner_sources(db, scr.source, scr.universe_index)
                db.add(scr)
        db.add(DismissedDefault(kind="migration", slug="data_categories"))
        db.commit()


def ensure_providers(db: Session) -> None:
    """Once, move to providers and the standard data categories: the categories team members, skills
    and your own providers used are renamed to the new ones; specialists may use any provider (the
    analyst picks), the Lead keeps its categories; where you changed a category's order, its first
    connection becomes preferred for it. Then keep categories and the built-in functions' mapping in step."""
    from app.data_categories import sync
    from app.models import DataCategory
    from app.providers import CUSTOM, OLD_CATEGORIES, PROVIDERS

    def new(cats: list[str]) -> list[str]:
        out: list[str] = []
        for c in cats or []:
            for n in OLD_CATEGORIES.get(c, [c] if c not in OLD_CATEGORIES else []):
                if n not in out:
                    out.append(n)
        return out

    if "providers" not in dismissed(db, "migration"):
        conns = {c.id: c for c in db.exec(select(Connection)).all()}
        tools = db.exec(select(Tool).where(Tool.kind != "model")).all()
        for cat in db.exec(select(DataCategory)).all():  # an order you changed -> preferred
            on = [e for e in cat.connections or [] if e.get("enabled", True) and e.get("connection_id") in conns]
            first_tool = {cid: min((t.id for t in tools if t.connection_id == cid and cat.slug in (t.capabilities or [])),
                                   default=0) for cid in {e["connection_id"] for e in on}}
            default = sorted(on, key=lambda e: first_tool[e["connection_id"]])
            if len(on) > 1 and on != default:
                first = conns[on[0]["connection_id"]]
                first.preferred = list(dict.fromkeys([*(first.preferred or []), *new([cat.slug])]))
                db.add(first)
        for role in db.exec(select(Role)).all():
            role.categories = new(role.categories) if role.is_lead else []
            db.add(role)
        for sk in db.exec(select(Skill)).all():
            sk.categories = new(sk.categories)
            db.add(sk)
        for conn in conns.values():  # providers you added: Custom, with what their sources were tagged
            if conn.slug in PROVIDERS:
                continue
            conn.plan = CUSTOM
            cats: list[str] = []
            for t in tools:
                if t.connection_id == conn.id:
                    cats += [c for c in new(t.capabilities or []) if c not in cats]
            conn.custom_categories = {c: "" for c in cats}
            db.add(conn)
        db.add(DismissedDefault(kind="migration", slug="providers"))
        db.commit()
    sync(db)


# Built-in models whose vendor retired them: slug -> old model id. A database still on the old id
# gets the current built-in (name, model id, prices); a model id you changed yourself is left alone.
RETIRED_MODELS = {"gemini_pro": "gemini-2.5-pro", "gemini_flash": "gemini-2.5-flash"}


def ensure_models(db: Session) -> None:
    """Add default models missing from the database, and fill in config keys that older
    databases lack (provider, prices). Never overwrites values you have edited."""
    existing = {t.slug: t for t in db.exec(select(Tool).where(Tool.kind == "model")).all()}
    gone = dismissed(db, "tool")
    for m in MODELS:
        tool = existing.get(m["slug"])
        if tool is None:
            if m["slug"] not in gone:
                db.add(Tool(kind="model", **m))
            continue
        if m["slug"] == "mock" and tool.name == "Mock LLM (no cost)":  # renamed to "Test mode" (unless you renamed it)
            tool.name, tool.description = m["name"], m["description"]
            db.add(tool)
        retired = RETIRED_MODELS.get(m["slug"])
        if retired and tool.config.get("model_id") == retired:  # still the old built-in model: replace it
            tool.name, tool.description = m["name"], m["description"]
            tool.config = {**tool.config, **m["config"]}
            db.add(tool)
        missing = {k: v for k, v in m["config"].items() if k not in tool.config}
        if missing:
            tool.config = {**tool.config, **missing}
            db.add(tool)
    db.commit()


def _ibkr(slug: str, name: str, code: str, description: str, **filters) -> dict:
    """A built-in IBKR scanner: US listed stocks, 25 results, the given filters."""
    return dict(slug=slug, name=f"IBKR: {name}", source="ibkr", description=description,
                params={"scan_code": code, "location": "STK.US.MAJOR", "rows": 25, **filters})


# One built-in scanner for each IBKR scan type (filters keep out penny stocks and illiquid names).
LIQUID = {"above_price": 5, "above_volume": 500000}
OPTIONABLE = {"above_price": 5, "market_cap_above": 1000}  # $ millions
IBKR_SCANNERS = [
    _ibkr("ibkr_top_gainers", "top % gainers", "TOP_PERC_GAIN",
          "Biggest % gainers today among US listed stocks over $5 with real volume.", **LIQUID),
    _ibkr("ibkr_top_losers", "top % losers", "TOP_PERC_LOSE",
          "Biggest % losers today among US listed stocks over $5 with real volume.", **LIQUID),
    _ibkr("ibkr_most_active", "most active (shares)", "MOST_ACTIVE",
          "Most shares traded today, stocks over $5.", above_price=5),
    _ibkr("ibkr_most_active_usd", "most active (dollar volume)", "MOST_ACTIVE_USD",
          "Most dollar volume traded today: where the money is.", above_price=5),
    _ibkr("ibkr_hot_by_volume", "hot by volume", "HOT_BY_VOLUME",
          "Volume far above normal for this time of day: unusual interest.", **LIQUID),
    _ibkr("ibkr_most_trades", "most trades", "TOP_TRADE_COUNT",
          "Most individual trades today.", **LIQUID),
    _ibkr("ibkr_near_52w_high", "near 52-week high", "HIGH_VS_52W_HL",
          "Closest to their 52-week high: strength and possible breakouts.", **LIQUID),
    _ibkr("ibkr_near_52w_low", "near 52-week low", "LOW_VS_52W_HL",
          "Closest to their 52-week low: weakness, or candidates for a bounce.", **LIQUID),
    _ibkr("ibkr_widest_range", "widest price range", "TOP_PRICE_RANGE",
          "Widest high-low range today: the most volatile names.", **LIQUID),
    _ibkr("ibkr_unusual_options", "unusual option volume", "HOT_BY_OPT_VOLUME",
          "Stocks with unusually high option volume versus normal, over $5 and $1B market cap.", **OPTIONABLE),
    _ibkr("ibkr_most_active_options", "most active options", "OPT_VOLUME_MOST_ACTIVE",
          "Most option contracts traded today.", **OPTIONABLE),
    _ibkr("ibkr_high_iv", "highest implied volatility", "HIGH_OPT_IMP_VOLAT",
          "Highest option implied volatility: the market expects big moves.", **OPTIONABLE),
    _ibkr("ibkr_iv_rich", "IV rich vs historical", "HIGH_OPT_IMP_VOLAT_OVER_HIST",
          "Highest implied volatility relative to historical volatility (options look expensive).",
          above_price=10, market_cap_above=2000),
    _ibkr("ibkr_iv_gain", "biggest IV increase", "TOP_OPT_IMP_VOLAT_GAIN",
          "Biggest rise in implied volatility today: something may be brewing.", **OPTIONABLE),
    _ibkr("ibkr_high_put_call", "highest put/call ratio", "HIGH_OPT_VOLUME_PUT_CALL_RATIO",
          "Most put volume relative to calls: bearish positioning or hedging.", **OPTIONABLE),
    _ibkr("ibkr_low_put_call", "lowest put/call ratio", "LOW_OPT_VOLUME_PUT_CALL_RATIO",
          "Most call volume relative to puts: bullish positioning.", **OPTIONABLE),
]


def ensure_scanners(db: Session) -> None:
    """Add the default IBKR scanners if missing. Sessions started by scanners used to be limited to
    the scanner's data sources; lift that so they work like any research session."""
    existing = {s.slug: s for s in db.exec(select(Screener)).all()}
    gone = dismissed(db, "screener")
    for spec in IBKR_SCANNERS:
        if spec["slug"] not in existing and spec["slug"] not in gone:
            from app.data_categories import default_scanner_sources
            sc = Screener(universe=[], rules={}, **spec,
                          tool_ids=default_scanner_sources(db, spec.get("source", "rules"), spec.get("universe_index")))
            db.add(sc)
            existing[sc.slug] = sc
    # Skill sessions too: a skill's sources now apply to its own run only, not to follow-ups.
    for chat in db.exec(select(ChatSession).where(ChatSession.origin.startswith("screener:")
                                                  | ChatSession.origin.startswith("skill:"))).all():
        if chat.tool_scope:  # (JSON null and SQL NULL both read as None)
            chat.tool_scope = None
            db.add(chat)
    db.commit()


def ensure_lists(db: Session) -> None:
    from app.screeners.universes import ensure_stock_lists

    ensure_stock_lists(db, dismissed(db, "stocklist"))


CONTENT = Path(__file__).parent / "content"
# One-time updates for skills the user saved (matched by name or slug).
OSS_NAMES = {"option strategy selector", "options strategy selector", "option_strategy_selector",
             "options_strategy_selector"}
# Summaries: (marker, file, names). A new marker rewrites the summary once more.
SKILL_SUMMARIES = [("option_strategy_selector_summary_v4", "option_strategy_selector.md", OSS_NAMES)]
# Inputs added to a saved skill, with the prompt section that explains them:
# (marker, names, param, prompt file appended when the template doesn't use the param yet).
SKILL_INPUTS = [("option_strategy_selector_depth_v1", OSS_NAMES,
                 {"name": "depth", "label": "Analysis depth", "options": ["Quick", "Deep Scan"], "default": "Quick",
                  "help": "Quick: essentials and one expiry, a fast read. Deep Scan: every data source, several "
                          "expiries and more candidates; slower and costs more."},
                 "option_strategy_selector_depth.md")]


OSS_TIMEFRAMES = ["Short (up to 3 weeks)", "Medium (3-8 weeks)", "Long (2-6 months)", "LEAPS (over 1 year)"]
# Choices for inputs a saved skill already has (matched by param name or label), and an optional prompt
# section appended with them (file, a phrase that shows it's already there):
# (marker, names, {name: settings}, (file, phrase) | None). Options missing from an existing dropdown are added.
SKILL_INPUT_CHOICES = [("option_strategy_selector_choices_v1", OSS_NAMES, {
    "direction": {"options": ["Up", "Down", "Sideways", "Big move (direction unknown)"], "default": "Up"},
    "timeframe": {"options": OSS_TIMEFRAMES, "default": "Medium (3-8 weeks)"},
    "risk": {"options": ["Aggressive", "Balanced", "Conservative"], "default": "Balanced",
             "aliases": ["risk_tolerance", "risk tolerance"]},
    # Not a dropdown: just relabelled.
    "budget": {"label": "Max Budget", "aliases": ["investment amount", "investment_amount", "budget", "max budget"],
               "help": "The most you're willing to put at risk, fees included, e.g. $2,000 (a range like "
                       "$1,500-$2,000 also works)."},
}, None), ("option_strategy_selector_leaps_v1", OSS_NAMES, {
    "timeframe": {"options": OSS_TIMEFRAMES, "default": "Medium (3-8 weeks)"},
}, ("option_strategy_selector_leaps.md", "LEAPS timeframe"))]


def _saved_skills(db: Session, names: set[str]) -> list[Skill]:
    return [k for k in db.exec(select(Skill)).all()
            if k.name.strip().lower() in names or k.slug in names or "strategy selector" in k.name.lower()]


def apply_skill_summaries(db: Session) -> None:
    """Fill in a summary written for one of your saved skills, once (a later edit of yours stays)."""
    done = dismissed(db, "summary_update")
    for marker, filename, names in SKILL_SUMMARIES:
        if marker in done:
            continue
        hits = _saved_skills(db, names)
        if not hits:
            continue  # not saved yet: tried again at the next start
        text = (CONTENT / filename).read_text().strip()
        for k in hits:
            k.summary = text
            db.add(k)
        db.add(DismissedDefault(kind="summary_update", slug=marker))
        db.commit()


def apply_skill_inputs(db: Session) -> None:
    """Add an input (and the prompt section using it) to one of your saved skills, once."""
    done = dismissed(db, "input_update")
    for marker, names, param, filename in SKILL_INPUTS:
        if marker in done:
            continue
        hits = _saved_skills(db, names)
        if not hits:
            continue
        section = (CONTENT / filename).read_text().strip()
        for k in hits:
            params = list(k.params or [])
            if not any(p.get("name") == param["name"] for p in params):
                k.params = params + [dict(param)]
            if "{" + param["name"] + "}" not in k.prompt_template:
                k.prompt_template = k.prompt_template.rstrip() + "\n\n" + section
            db.add(k)
        db.add(DismissedDefault(kind="input_update", slug=marker))
        db.commit()


def apply_skill_input_choices(db: Session) -> None:
    """Turn free-text inputs of one of your saved skills into dropdowns, once."""
    done = dismissed(db, "choices_update")
    for marker, names, choices, prompt in SKILL_INPUT_CHOICES:
        if marker in done:
            continue
        hits = _saved_skills(db, names)
        if not hits:
            continue
        for k in hits:
            params = []
            for p in k.params or []:
                p = dict(p)
                keys = {str(p.get("name", "")).lower(), str(p.get("label", "")).strip().lower()}
                for name, c in choices.items():
                    if not keys & {name, *c.get("aliases", [])}:
                        continue
                    for f in ("label", "help"):
                        if c.get(f):
                            p[f] = c[f]
                    if "options" in c and not p.get("options"):
                        p["options"] = list(c["options"])
                        d = str(p.get("default") or "").lower()
                        p["default"] = next((o for o in c["options"] if d and o.lower().startswith(d)), c["default"])
                    elif "options" in c:  # already a dropdown: add the choices it lacks
                        p["options"] = list(p["options"]) + [o for o in c["options"] if o not in p["options"]]
                params.append(p)
            k.params = params
            if prompt and prompt[1] not in k.prompt_template:
                k.prompt_template = k.prompt_template.rstrip() + "\n\n" + (CONTENT / prompt[0]).read_text().strip()
            db.add(k)
        db.add(DismissedDefault(kind="choices_update", slug=marker))
        db.commit()


def seed(db: Session) -> None:
    ensure_models(db)
    if db.exec(select(Tool).where(Tool.kind != "model")).first() is not None:
        ensure_data_sources(db)
        ensure_scanners(db)
        ensure_lists(db)
        ensure_tiers(db)
        apply_skill_summaries(db)
        apply_skill_inputs(db)
        apply_skill_input_choices(db)
        ensure_role_prompts(db)
        ensure_cache_settings(db)
        ensure_model_choices(db)
        ensure_lead_final_effort(db)
        ensure_data_categories(db)
        ensure_providers(db)
        return
    db.add_all(TOOLS)
    db.commit()
    by_slug = {t.slug: t for t in db.exec(select(Tool)).all()}
    for slug, name, model, tool_slugs, desc, prompt in ROLES:
        db.add(Role(slug=slug, name=name, description=desc, is_lead=(slug == "lead"),
                    model_tool_id=by_slug[model].id, system_prompt=prompt, run_after_team=slug in RUN_AFTER_TEAM,
                    tool_ids=[by_slug[s].id for s in tool_slugs]))
    db.add_all(SKILLS)
    db.add_all(SCREENERS)
    db.commit()
    ensure_data_sources(db)
    ensure_scanners(db)
    ensure_lists(db)
    ensure_tiers(db)
    db.add(DismissedDefault(kind="migration", slug="run_after_team"))  # already set on the new team
    db.commit()
    ensure_cache_settings(db)
    ensure_model_choices(db)
    ensure_lead_final_effort(db)
    ensure_data_categories(db)
    ensure_providers(db)
