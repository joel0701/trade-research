# Trade Research

A multi-agent research assistant for stocks and options. You chat with a **Lead Analyst**,
which consults a team of specialists (Sector Mapper, Finance Analyst, Technical Analyst,
News Analyst, Strategy Optimizer, Research Agent), each with its own LLM model (specific to the task), prompt and tools.
Every chat session is saved and can be reopened and continued. **Skills** (pre-built analyses) and
**Scanners** (rule-based scans, or vendor specific (IBKR market scanners) each start a new session with their results.

The team (the Lead and its specialists), tools, skills and scanners are all data, editable in the app;
no code change is needed to add a specialist or connect a tool.

**Support:** the **Support** link in the header (next to your profile icon) opens the full
documentation: every screen, setting and configuration option, how a question runs, team limits,
tool result compaction, logs and troubleshooting. It's a single page, `frontend/public/support.html`,
with search and a table of contents; keep it updated when features change.

## Architecture

```
React UI (Vite)  ──/api──►  FastAPI
                             ├─ Orchestrator: Lead Analyst agent loop
                             │    └─ consult_<specialist> tools → specialist agent loops (run in parallel;
                             │       the Strategy Optimizer after the others, with their findings)
                             ├─ Tool registry: Claude models, Python functions,
                             │    Claude server tools (web search/fetch), MCP servers (IBKR, Bigdata.com…)
                             ├─ Scanner engine: rules over computed indicators, or IBKR market scanners
                             └─ SQLite (SQLModel): sessions, messages, runs, tools, team, skills, scanners
```

- **No agent framework.** `backend/app/agents/loop.py` is a small loop over the Anthropic Messages API.
  The Lead and the specialists share it; a specialist is just a tool the Lead can call.
- **The Lead's system prompt stays the same from turn to turn**, so the whole conversation stays cached.
  What changes per question (the date and time, whether the market is open, unavailable sources) is a
  system note stored right after the question. Specialists get the time and market status in their prompt
  and report in a fixed format (Findings with source and date, Assessment, Gaps and conflicts).
- **Data tool results are cached briefly** (`backend/app/tools/cache.py`): seconds for quotes, minutes for
  bars and option chains, an hour or more for fundamentals and filings. Specialists asking for the same data
  in one question, or a follow-up asking again, share one fetch. Account data and scanners aren't cached.
  Each built-in source's time is its `cache_seconds` setting (Tools → Providers → a provider's *Advanced* → *Results reused for*;
  0 turns it off), filled in at startup with a starting value and never overwritten after that.
- **Stop** (the square button that replaces Send while a question runs, or Esc in the box) stops the Lead
  and any specialists still working. Finished specialist reports and tool results stay in the trace, the
  partial answer stays in the chat (never sent to the model), and queued stages are dropped.
- **Specialist reports**: each specialist in the trace has a link that opens its full report on its own page
  (copy, download as Markdown, print).
- **Sessions keep the full API history**, including hidden tool calls and thinking blocks, so a
  conversation can be continued exactly. The UI shows only the visible text.
- **Runs** record every Lead and specialist call (input, output, tool calls, token usage):
  `GET /api/sessions/{id}/runs`.
- **Scanners never use the LLM to scan.** Rule-based scanners compute indicators in pandas and apply JSON rules
  (IBKR scanners use IBKR's own ranking, optionally filtered by your rules);
  only the matches go to the Lead.
- **Safety:** the IBKR MCP tool ships disabled, with every order, alert and watchlist-changing tool
  blocked. Secrets live in `.env`; tool configs only name the environment variable.

## Run locally

Requires Python 3.11+ with [uv](https://docs.astral.sh/uv/), and Node 20+.

```bash
cp .env.example .env        # add your ANTHROPIC_API_KEY
```

Backend (http://localhost:8321, API docs at /docs):

```bash
cd backend && uv sync && uv run uvicorn app.main:app --reload --port 8321
```

Port 8321 avoids clashing with other tools that commonly use 8000. To use a different port,
start uvicorn with `--port N` and the frontend with `BACKEND_PORT=N npm run dev`.

Frontend (http://localhost:5173):

```bash
cd frontend && npm install && npm run dev
```

The database is created at `data/trade_research.db` and seeded with the default team, tools, skills
and scanners on first start. Delete the file to reset.

Logs go to `data/logs`: `backend_<date>_<time>.log` (everything the backend logs, with full
tracebacks) and `frontend_<date>_<time>.log` (browser errors: uncaught errors, failed API calls,
errors during a turn). The name is when the file was created. A new file starts at every app start,
when the current one reaches 5 MB, and at midnight. Files older than 14 days are deleted, and the
oldest go first once one kind's files pass 200 MB (`LOG_MAX_MB`, `LOG_KEEP_DAYS`, `LOG_MAX_TOTAL_MB`
in `.env`). `backend-latest.log` and `frontend-latest.log` always point at the current files:

```bash
tail -F data/logs/backend-latest.log data/logs/frontend-latest.log
```

Tests (no API calls; Claude is faked):

```bash
cd backend && uv run pytest
```

## Scanners vs. skills

A **scanner** filters market data using set criteria. A **skill** is a reusable set of instructions
that guides the AI team through a multi-step task: analysis, calculations, or a research workflow.
Use a scanner to find candidates, and a skill to reason about them.

| | Scanner | Skill |
|---|---|---|
| **Purpose** | Surfaces tickers that match rules or filters: price action, volume, options metrics | Packages repeatable reasoning or a research workflow (evaluate setups, compare candidates, format research) for the AI team to run on demand |
| **How it runs here** | IBKR's market scanners (via IB Gateway) or the rule engine over Yahoo data. **No AI model runs and nothing is charged**; you get a results table and suggested questions | The Lead Analyst runs the skill's prompt with the **skill's model**, consulting specialists and data sources as needed. Its answer ends with suggested next steps |
| **Speed & data** | Fast, mechanical filtering across a large universe of stocks | Slower; depends on the model and the connected data sources. Better at context, synthesis and multi-step logic than raw filtering |
| **Customization** | Predefined scan types, filters and JSON rules (Scanners page) | A natural-language prompt template with fields, a model, and optionally the data categories it's kept to (Skills page) |
| **Cost & control** | Free; only surfaces matches. It never acts on its own | Costs whatever its model costs. Can call tools and consult specialists, within the app's guardrails: data access is read-only and order placement is always blocked |

**Using them together:**
- **Scanner, then your questions:** run a scanner, look at the table, then ask about the names you care
  about (or press Tab to use a suggested question). Questions use the Research default model and the
  full team, so you only pay for analysis you asked for.
- **Skill built on a scanner** (Skills → *Scanner input*): for an evaluation you repeat, e.g. "rank
  today's top gainers for swing setups". Running it does the scan (no AI), then the skill's prompt on
  the results with the skill's model. Follow-up questions use the Research default.
- **Skill on its own:** for analyses that start from a ticker or a question rather than a scan, e.g.
  a full stock analysis or an earnings preview.

## Configuring

| Screen | What it controls |
|---|---|
| **Tools** | Models (model id, effort levels offered, max tokens, refusal fallbacks), built-in Python functions, Claude web search/fetch, MCP servers |
| **Team** (Profile menu) | The Lead Analyst and the specialists: each one's model, system prompt, data it can use (any provider, or some categories), iteration limit; which one is the Lead |
| **Tools → Stock lists** | Named ticker lists: S&P 500 (SPY), Nasdaq-100 (QQQ), Dow 30 (DIA), Dow Jones U.S. Dividend 100 (SCHD) built in, or your own. Main source: the ETF's official holdings file (CSV, Excel or HTML); backup: a Wikipedia table. **Find source** finds and verifies both from the ETF symbol (cheapest Claude model with web search for the ETF file; free Wikipedia search for the backup). Refresh schedule per list (daily/weekly/monthly/manual); refreshed only when used and due, with no AI cost. The Lead's stock list tool lets questions and skills use them |
| **Trash** (profile menu) | Sessions deleted in Research go here (also the trash icon in the header). Review a session's conversation, restore it, or delete it permanently; search titles and text, filter by days since deleted or last active, and bulk restore or delete. Shows about how much of the database Trash uses, and a **Compact database** button when deleted data leaves unused space in the file |
| **Header memory chip** | RAM the app uses right now (backend, helpers it started, the frontend dev server), refreshed every 10 seconds; click for the breakdown, including this browser tab's JavaScript memory in Chrome/Edge |
| **Usage** (profile menu) | Every Research session (prompt, skill or scanner): created, last response, estimated cost and model ("Multiple" with a per-model cost tooltip). Filter, sort and export CSV. Rows are kept when a session goes to Trash or is deleted permanently |
| **Skills** | Prompt templates with parameters, e.g. `{ticker}` (a parameter with `"options": [...]` is a dropdown when you run it, with an optional `"help"` line); optionally the data categories its run is kept to; the model the skill runs with. **Overview** tab: inputs, model and a **Summary** of the approach (data, method, criteria, weighting) and the output, drafted by Save as skill or generated on request (optionally from a Research conversation); **Config** tab: the settings |
| **Scanners** | Rule-based (a stock list such as the S&P 500, plus extra tickers, or a custom list; + rules) or IBKR market scanner (one built in for each of IBKR's 16 scan types) (scan type, market, price/volume/market-cap filters, optional rules); sort. A run only scans and shows the results (no AI model, no cost); you then ask about them. **Overview** tab: run inputs and defaults, skills built on it, and a generated or written **Summary**; **Config** tab: the settings |

**Scanners only scan.** Running one shows the results table, with suggested questions about the
top tickers, and no AI model runs. You then ask about the results like any research question
(Research default model, full team). **Skills built on a scanner** (Skills → *Scanner input*) run
the scan and then the skill's prompt on the results, with the skill's model, in one session.

**Default models:** Settings → *Default models* sets a Default Low Model (Haiku), Default Medium Model
(Sonnet) and Default High Model (Opus). They're listed first in every model picker; skills, team members and sessions
set to a default follow it, so changing a default in Settings updates all of them at once.

**Suggested next steps:** every answer ends with one to three specific follow-up questions that build on
it, naming the tickers; scanner results end with ready-made questions about the top tickers. They show
as clickable suggestions (clicking one puts it in the box to edit or send), and the latest answer's first
suggestion appears as grey text in the empty box: press Tab to use it. Each suggestion on the latest answer
shows an estimated token count and cost (see app/estimate.py): the median of recent questions with the
same Lead model, plus the chat's length per Lead call, scaled for broader questions; hover for the range.

**A skill's model** (and its data categories) apply to the skill's own run only, so a
cheaper model such as Sonnet can handle steps that need little reasoning. Follow-up questions in
the session use the Research default (the Lead Analyst's model) and the full team. If you pick a
model in the Research box before running a skill, that model runs the skill and stays the session's
model for follow-ups. The box always shows the model the next question will use, from the moment
you submit.

**Model and effort are picked together.** Every model picker (Research box, skill run, Skills → Config,
Team, Settings → Default models) lists choices such as "Claude Sonnet 5.5 · Medium": each model at each effort
level it offers. Effort (Low, Medium, High, Extra high, Max) is how hard the model works on each answer: more
thinking, more time, more cost. Tools → Models sets which levels each model offers (a curated list to start:
Opus at Medium/High/Max, Fable at High/Extra high, Sonnet at Low/Medium/High, Haiku at Low/Medium; OpenAI and
Gemini at Low/Medium/High) and its default level. Only levels the model accepts can be ticked (older Claude
models take fewer); a model with no effort setting is a single choice. Each default model (low/mid/high) is
its model at its own effort, set in Settings. The trace shows the effort each run used. See
`backend/app/llm/choices.py`.

**The Lead's final analysis** (Team → Lead Analyst → Final analysis effort) can run at a higher level than
its planning: it plans and consults the specialists at its own level, and once their reports are back the rest
of the turn runs at the final level, on the same model. With no specialists consulted, the answer stays at the
planning level, and the next question starts at the planning level again. On current Claude models the raise is
a message in the conversation, so the cache is kept; on other models (OpenAI, Gemini, older Claude) it changes
the request's effort setting, so the final step re-reads the conversation uncached (Team shows a warning). The
trace shows both levels, e.g. `(medium → high)`.

Out of the box: Lead Analyst on Opus 5.5 · Medium with its final analysis at High; Strategy Optimizer on
Default High Model (Opus 5.5 · High); Finance and
Technical Analysts on Default Medium Model (Sonnet 5.5 · Medium); Research Agent on Sonnet 5.5 · High; News Analyst
on Sonnet 5.5 · Low; Sector Mapper on Default Low Model (Haiku 5.5 · Low).

The Lead (Team, or the Research box for a session) can also pick a model at **Auto**: Low, Medium or High per question, from how much the question asks
(length, number of tickers, comparisons, requests for a strategy or full analysis, attachments). A short
follow-up gets Low; a session's first question is at least Medium. On Claude models that support it, the
change is sent as a message in the conversation rather than a new top-level setting, so the cached
conversation stays valid.

**Run after the team** (Team, per specialist; on for the Strategy Optimizer): when the Lead consults this
member alongside others in one step, it waits for their reports and gets them with its question, so a trade
structure builds on the technical, volatility and news findings.

Opus, Sonnet and Fable use server-side refusal fallbacks
(`"fallbacks": "default"` in the model config); remove it to opt out.

### Testing without AI costs (Test mode)

Turn on **Test mode** in the profile menu (or under Profile & settings): every team member gives canned
answers instead of calling an AI model, so nothing is charged. It takes effect immediately, with no
restart, and is remembered. The Lead consults the most relevant specialists, specialists really call
one of their data tools, and answers (clearly marked) stream and appear in the trace, footer and
timeline as usual, with $0 cost. A **TEST MODE** badge shows in the header while it's on. To test just
one session's Lead, pick **Test mode (no cost)** in the model picker instead. `MOCK_LLM=1` in `.env`
also turns it on, and then the toggle can't turn it off.

### LLM vendors

`.env.example` is grouped into AI models (cloud and local), data sources, then app settings.
When a new vendor or setting is added, `.env.example` gets its section but your `.env` doesn't
(it is never in git). To bring your `.env` up to date (same sections and order as
`.env.example`, every value you set kept, your own extra lines kept at the end, a backup made
first; it refuses to write if any value the app reads would change):

```bash
cd backend && uv run python -m app.env_sync --apply
```

Without `--apply` it only shows what would change; the backend log also mentions missing sections at startup.

Keys for each vendor go in `.env`, organized by vendor in `.env.example`: Anthropic, OpenAI,
Google (Gemini), Meta (Llama API), xAI (Grok), Mistral, DeepSeek and Moonshot (Kimi). **Only models whose vendor
key is set appear in the model picker**; Team and Tools flag models without a key.

Claude models use the Anthropic SDK. All other vendors are called through their
OpenAI-compatible endpoints with the OpenAI SDK (`backend/app/llm/`). Sessions are stored in one
format, so a session can switch vendors between questions. On non-Claude models:

- Claude-only features are skipped: web search/fetch server tools, thinking display, refusal fallbacks.
- Attached PDFs are sent as extracted text (Claude reads the PDF itself, including charts).

Default model names for other vendors change often: check them under Tools and fill in
`price_input` / `price_output` (USD per million tokens) to get cost estimates.

### Local models (Ollama, LM Studio, MLX)

Local models are free and private; nothing leaves your machine. Start a local server, then open
**Tools → Models → Local models**: it lists the models installed on each running server, with
**+ Add**. Added models appear in the model picker while their server runs.

- **Ollama:** `ollama serve`, then `ollama pull qwen2.5:14b` (port 11434).
- **LM Studio:** Developer → Start server (port 1234). On Apple Silicon it runs MLX models.
- **MLX:** `pip install mlx-lm`, then `mlx_lm.server --model mlx-community/Qwen2.5-14B-Instruct-4bit` (port 8080).
- **Anything else OpenAI-compatible** (llama.cpp, vLLM): set `LOCAL_LLM_BASE_URL` in `.env`.

Ports can be changed in `.env` (see `.env.example`). Pick models that support **tool calling**
(e.g. Qwen 2.5/3, Llama 3.1+, Mistral Small) so the Lead can consult the team and specialists can use
data tools. A model without tool calling still answers, but on its own, without the team or data.
Local models are slower than hosted ones, and specialists run in parallel, so smaller models (7-14B)
suit specialists best on a laptop.

### Providers and data categories

**Tools → Providers** lists where the team's data comes from: Yahoo Finance, SEC EDGAR, FINRA,
DuckDuckGo, Claude web search, IB Gateway, Massive.com, Bigdata.com, and any MCP server you add. A
provider is app plumbing (how to reach the vendor, which `.env` variable holds its key), so you
don't edit it. Each card shows whether it's ready, its cost, the **data categories** it offers and
how fresh the prices are, and lets you:

- pick **your plan**: what's included depends on it (e.g. Massive's free plan: end-of-day stock
  prices, no options; IBKR without market data subscriptions: delayed). **Custom** lets you tick
  what your plan includes, for plans the app doesn't know;
- switch it **on or off** (e.g. an expired subscription);
- mark it **preferred** for some of its categories;
- cap its **calls per run** (for per-use or rate-limited plans);
- change the few settings that differ between setups (an MCP server's address); keys and IB Gateway's
  host and port stay in `.env` and are shown as set or not set;
- **Test** it: one call per function with AAPL (or an MCP server's tool list);
- see **problems seen in use**: calls refused as "not on your plan" (403, not entitled…) are
  recorded on the card, so you know to check your plan.

**Data categories** are the standard kinds of data, grouped: quotes (equity & ETF, index, futures,
forex, crypto), historical prices (daily, intraday), implied volatility (IV, IV rank of a stock, ETF,
index or future), options (chains, greeks, order flow & dark pool), company (fundamentals, SEC
filings, insider trades), news and sentiment, and scanners & stock lists, brokerage account and web
search. The app maps each built-in provider's functions to categories, and the plan decides which it
offers. The table at the bottom of Tools → Providers shows which providers offer each category;
click a name to rename it.

**The analyst picks the providers.** Team members and skills use **any provider** by default (Team →
*Data it can use*; Skills → Config → *Data*). At run time a member with three or more providers first
gets a short catalog (each provider's categories, freshness on your plan, cost, coverage, preferred
categories and cap) and loads the providers that fit the question with `use_providers`, giving a
reason shown in the trace; only those providers' functions are then sent. It's told to use a
preferred provider for that data, otherwise free or plan-included ones, and per-use ones only when no
other has the data, and to say when prices are delayed or end of day. Select **Only providers
offering these categories** to keep a member or skill to some data (the Lead is kept to Scanners &
stock lists, so it consults the specialists). See `backend/app/providers.py` and
`backend/app/data_categories.py`.

**Scanners** pick individual sources from those offering Scanners & stock lists (Scanners → Config →
*Data sources*): rule-based scans need Yahoo technical snapshot (daily prices) and, when scanning a
list, Stock lists; IBKR scans need the IBKR scanner (Yahoo adds indicator columns). A scan stops with
a clear message if a source it needs isn't picked or its provider is switched off.

Built in: Yahoo Finance (free, delayed), DuckDuckGo, Claude web search/fetch, and **SEC EDGAR**
(free): recent filings, reading a filing's text, and Form 4 insider trades. EDGAR needs
`SEC_USER_AGENT` in `.env` with an app name and contact email (an SEC requirement).

**FINRA** (free, no key): daily off-exchange short volume (the "dark pool short ratio", posted by
6 pm ET) and weekly dark pool (ATS) volume by venue with ATS share of off-exchange volume (published
2-4 weeks after each week).

**Massive.com** (formerly Polygon.io; `MASSIVE_API_KEY`): quote snapshot, price bars, option chain
with IV and Greeks, news with sentiment, and off-exchange prints (trades reported to FINRA TRFs,
i.e. dark pool and internalized volume). What each returns depends on your Massive plan.

Each function has **Notes**: what it supports and its limits (e.g. FINRA short volume's fixed
60-trading-day lookback), shown under a provider's *Advanced*. Agents see the notes (and the
freshness on your plan) with the tool, and skills and scanners limited to some categories get their
sources' notes as a **Data notes** callout in their prompt. Don't add a skill field for something a
source fixes; put it in the source's notes instead.

Providers that aren't set up are marked in Tools → Providers, and an analyst's catalog lists them as
not available right now. **Before a question runs**, the app checks the sources of team members
limited to some categories (those using any provider pick from what's available); if any are
unavailable it holds the question and
asks in the chat whether to continue, grouped by cause, with the impact: *high* when a specialist has no
other working source for that kind of data, *low* when another source covers it. You can continue,
continue without being asked again in that session (until the set of unavailable sources changes),
or cancel. Sources you've disabled yourself aren't reported. A skill that names data categories uses only their sources for its own run (and only those are
checked). A scanner's settings cover only the scan; its results
are then analysed, and follow-up questions answered, like any research question, with the full team.
**Order placement is always blocked**: any MCP tool that places, changes or cancels orders, or
moves money, is never exposed to the agents (`TRADING_TOOL` in `backend/app/tools/registry.py`).

To add a vendor that runs an MCP server: Tools → Providers → **Add provider** (name, server address,
the `.env` variable holding its key, cost, and the categories it offers on your plan), then put the key
in `.env` and use **Test** to list its tools. A REST API needs a small built-in Python function, so
those arrive as built-in providers with app updates.

The build before providers is tagged `pre-providers` (commit `3061ddd`) in case it's needed again.

### Interactive Brokers (IB Gateway)

IBKR has no simple API key for individual accounts. The app talks to **IB Gateway** (or TWS) on
your computer through the TWS API, with one read-only connection that reconnects automatically:

1. Install IB Gateway (Stable) from interactivebrokers.com, log in (paper first), and in
   Configure → Settings → API enable *ActiveX and Socket Clients*; keep *Read-Only API* on.
2. If your port isn't 4002 (paper IB Gateway), set `IBKR_PORT` in `.env` (4001 live; TWS 7497/7496).
3. Tools → Providers → *Interactive Brokers (IB Gateway)* shows whether it's reachable.

Sources: quote, price bars, option chain with model IV and Greeks, and account (balances,
positions with P&L, open orders; read-only). Real-time data needs IBKR market data subscriptions;
otherwise IBKR returns delayed data and the result says so. To avoid daily logins, turn on
*Auto restart* in IB Gateway (Configure → Settings → Lock and Exit) and keep the Mac awake.

### Connecting IBKR or Bigdata.com (MCP)

Edit the tool in **Tools**: set `url` to the server's MCP endpoint, put the token in `.env` under the
variable named in *Secret environment variable name*, then enable it and tick it on the specialists that
should use it. For a local MCP server, use `{"transport": "stdio", "command": "...", "args": [...]}`.

### Adding a Python tool

Add a function and schema to `PYTHON_TOOLS` in `backend/app/tools/python_tools.py`, then add a
Tool with kind `python` and `{"function": "<name>"}`.

### Tool results: size, compaction and paging

Tool results are what makes specialists expensive: each step of a specialist re-sends everything so far,
so a large result is paid for again on every later step. To keep them small without losing information:

- **Compaction (lossless):** JSON results such as price bars, option chains and fundamentals are sent as
  compact tables (field names once, not on every row), without empty fields, with floats rounded to
  4 decimals (4 significant digits below 1).
- **Paging instead of cutting:** a result longer than about 4,000 tokens is sent as its first page with a
  note saying how much is left. The agent can read on, or search the whole result for a keyword, with the
  `read_more` tool. Nothing is cut off silently.
- **SEC filings:** reading a filing starts with a list of its sections (Item 1A. Risk Factors, Item 7…);
  the agent jumps to the one it needs with `find`, or continues with `offset`.
- **Measurement:** the trace shows each tool result's size in tokens (amber when large) and how much
  compaction saved, with a total per run. Claude's own web search and fetch results are measured too;
  those are fetched by Anthropic, so the app can't page them.

The full approach (why results drive cost, the principles, every technique with its exact rules, what
is built and planned, and how to evaluate a change) is in [docs/tool-results.md](docs/tool-results.md).

**Strict team mode** (Tools → Models, per model; off by default) makes a Lead consult each specialist at
most once and 3 times in total, with short specialist reports. It's faster on slow local models but may
reduce quality. By default every Lead may consult each specialist up to twice and 5 times in total.

## Data sources

Without setup, market data comes from Yahoo Finance via `yfinance`: free and good enough for research,
but delayed and unofficial. For real-time quotes and options data, use IB Gateway with market data
subscriptions or a Massive.com plan that includes them, and pick that plan in Tools → Providers.

## Roadmap

- Trace view in the UI for runs (the API already records them)
- Keep MCP connections open between turns (they reconnect per run today)
- Compaction for very long sessions
- Scheduled scanners and alerts
- AWS deployment: Postgres via `DATABASE_URL`, secrets from Secrets Manager as env vars, and the
  frontend built as static files

This tool is for research and education. It is not financial advice.
