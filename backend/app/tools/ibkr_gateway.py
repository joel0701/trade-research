"""Interactive Brokers through IB Gateway (or TWS) running on this computer, via the TWS API.

No API key: you log in to IB Gateway and enable API access (Configure > Settings > API >
"Enable ActiveX and Socket Clients"; keep "Read-Only API" on). The backend keeps one read-only
connection and reconnects when IB Gateway comes back (e.g. after its daily restart).
Settings (.env): IBKR_HOST (default 127.0.0.1), IBKR_PORT (4002 paper / 4001 live IB Gateway,
7497 / 7496 for TWS), IBKR_CLIENT_ID (default 17), IBKR_MARKET_DATA_TYPE (default 3 = live
when subscribed, delayed otherwise; 1 = live only).
This module never places, changes or cancels orders.
"""
import asyncio
import json
import math
import os
import socket
from datetime import date, datetime
from typing import Any

TIMEOUT = 20  # seconds for any single request to IB Gateway


class GatewayError(Exception):
    pass


def settings() -> tuple[str, int, int]:
    return (os.getenv("IBKR_HOST", "127.0.0.1"), int(os.getenv("IBKR_PORT", "4002")),
            int(os.getenv("IBKR_CLIENT_ID", "17")))


def gateway_reachable(timeout: float = 0.3) -> bool:
    """Quick check that something is listening on the IB Gateway port."""
    host, port, _ = settings()
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


_ib = None
_lock = asyncio.Lock()


async def connection():
    """The shared read-only IB connection, (re)connecting if needed."""
    global _ib
    from ib_async import IB

    async with _lock:
        if _ib is not None and _ib.isConnected():
            return _ib
        host, port, client_id = settings()
        ib = IB()
        try:
            await ib.connectAsync(host, port, clientId=client_id, readonly=True, timeout=10)
        except Exception as e:
            raise GatewayError(
                f"IB Gateway isn't reachable at {host}:{port} ({type(e).__name__}). Start IB Gateway, log in, and "
                "enable API access (Configure > Settings > API > Enable ActiveX and Socket Clients). "
                "If you use a different port, set IBKR_PORT in .env.") from e
        ib.reqMarketDataType(int(os.getenv("IBKR_MARKET_DATA_TYPE", "3")))
        _ib = ib
        return ib


def _num(x: Any) -> float | None:
    try:
        f = float(x)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) or math.isinf(f) or f == -1 else round(f, 4)


DATA_TYPE = {1: "live", 2: "frozen", 3: "delayed", 4: "delayed-frozen"}


async def _run(fn) -> str:
    try:
        return json.dumps(await asyncio.wait_for(fn(await connection()), timeout=TIMEOUT * 3), default=str)
    except GatewayError as e:
        return str(e)
    except asyncio.TimeoutError:
        return "IB Gateway didn't answer in time. It may be restarting or waiting for you to log in."


async def _stock(ib, symbol: str):
    from ib_async import Stock

    c = Stock(symbol.strip().upper(), "SMART", "USD")
    q = await ib.qualifyContractsAsync(c)
    if not q or q[0] is None or not getattr(q[0], "conId", 0):
        raise GatewayError(f"IBKR doesn't recognize {symbol.upper()} as a US stock.")
    return q[0]


async def ibkr_quote(ticker: str) -> str:
    async def go(ib):
        c = await _stock(ib, ticker)
        [t] = await asyncio.wait_for(ib.reqTickersAsync(c), TIMEOUT)
        return {"ticker": c.symbol, "exchange": c.primaryExchange or c.exchange,
                "last": _num(t.last), "bid": _num(t.bid), "bid_size": _num(t.bidSize), "ask": _num(t.ask),
                "ask_size": _num(t.askSize), "high": _num(t.high), "low": _num(t.low), "volume": _num(t.volume),
                "prev_close": _num(t.close), "market_price": _num(t.marketPrice()),
                "data": DATA_TYPE.get(getattr(t, "marketDataType", 0), "unknown"), "time": t.time}
    return await _run(go)


BAR_SIZES = {"1 min", "5 mins", "15 mins", "30 mins", "1 hour", "4 hours", "1 day", "1 week", "1 month"}


async def ibkr_bars(ticker: str, duration: str = "6 M", bar_size: str = "1 day", regular_hours_only: bool = True) -> str:
    if bar_size not in BAR_SIZES:
        return f"bar_size must be one of: {', '.join(sorted(BAR_SIZES))}"

    async def go(ib):
        c = await _stock(ib, ticker)
        bars = await ib.reqHistoricalDataAsync(c, endDateTime="", durationStr=duration, barSizeSetting=bar_size,
                                               whatToShow="TRADES", useRTH=regular_hours_only, timeout=TIMEOUT)
        rows = [{"date": str(b.date), "o": b.open, "h": b.high, "l": b.low, "c": b.close, "v": b.volume} for b in bars]
        return {"ticker": c.symbol, "duration": duration, "bar_size": bar_size, "bars_total": len(rows), "bars": rows[-120:]}
    return await _run(go)


def _years_to(exp: str) -> float:
    """Years until an expiry (YYYYMMDD), counting to 4 pm New York time on that day."""
    from zoneinfo import ZoneInfo

    ny = ZoneInfo("America/New_York")
    close = datetime(int(exp[:4]), int(exp[4:6]), int(exp[6:8]), 16, tzinfo=ny)
    return max((close - datetime.now(ny)).total_seconds() / (365 * 86400), 1 / (365 * 24))


def _risk_free_rate() -> float:
    try:
        return float(os.getenv("OPTIONS_RISK_FREE_RATE", "0.04"))
    except ValueError:
        return 0.04


def _fill_greeks(row: dict[str, Any], spot: float | None, years: float, rate: float) -> None:
    """IV and Greeks from the contract's price when IBKR sent none: mid of a sane bid/ask, else last."""
    from app.tools.black_scholes import greeks, implied_vol

    bid, ask, last = row["bid"], row["ask"], row["last"]
    premium = (bid + ask) / 2 if bid and ask and 0 < bid <= ask else (last if last and last > 0 else None)
    iv = implied_vol(premium, spot, row["strike"], years, rate, row["right"]) if premium and spot else None
    if iv is None:
        row.update(iv=None, delta=None, gamma=None, theta=None, vega=None, greeks_source=None)
        return
    g = greeks(spot, row["strike"], years, iv, rate, row["right"])
    row.update(iv=round(iv, 4), **{k: round(v, 4) for k, v in g.items()}, greeks_source="computed")


async def ibkr_option_chain(underlying: str, expiration: str = "", right: str = "", strikes_around_spot: int = 8) -> str:
    """One expiry: bid/ask, last, volume and model IV/Greeks for strikes near the money."""
    from ib_async import Option

    async def go(ib):
        stk = await _stock(ib, underlying)
        [ut] = await asyncio.wait_for(ib.reqTickersAsync(stk), TIMEOUT)
        spot = _num(ut.marketPrice()) or _num(ut.last) or _num(ut.close)
        chains = await ib.reqSecDefOptParamsAsync(stk.symbol, "", stk.secType, stk.conId)
        chain = next((ch for ch in chains if ch.exchange == "SMART"), chains[0] if chains else None)
        if chain is None:
            raise GatewayError(f"No listed options for {stk.symbol}.")
        exps = sorted(e for e in chain.expirations if e >= date.today().strftime("%Y%m%d"))
        want = expiration.replace("-", "")
        exp = want if want in chain.expirations else (exps[0] if exps else None)
        if exp is None:
            raise GatewayError(f"No upcoming expirations for {stk.symbol}.")
        n = max(1, min(strikes_around_spot, 20))
        strikes = sorted(chain.strikes, key=lambda s: abs(s - spot) if spot else 0)[: n * 2] if spot else sorted(chain.strikes)[: n * 2]
        rights = [right.upper()[0]] if right.upper()[:1] in ("C", "P") else ["C", "P"]
        opts = [Option(stk.symbol, exp, k, r, "SMART", tradingClass=chain.tradingClass, multiplier=chain.multiplier)
                for k in sorted(strikes) for r in rights]
        qualified = [o for o in await ib.qualifyContractsAsync(*opts) if o is not None and getattr(o, "conId", 0)]
        rows = []
        modes = set()
        years = _years_to(exp)
        rate = _risk_free_rate()
        for i in range(0, len(qualified), 50):  # snapshot in batches
            for t in await asyncio.wait_for(ib.reqTickersAsync(*qualified[i:i + 50]), TIMEOUT):
                modes.add(getattr(t, "marketDataType", None))
                g = t.modelGreeks
                row = {"strike": t.contract.strike, "right": t.contract.right, "bid": _num(t.bid), "ask": _num(t.ask),
                       "last": _num(t.last), "volume": _num(t.volume),
                       "iv": _num(g.impliedVol) if g else None, "delta": _num(g.delta) if g else None,
                       "gamma": _num(g.gamma) if g else None, "theta": _num(g.theta) if g else None,
                       "vega": _num(g.vega) if g else None, "greeks_source": "ibkr"}
                if row["iv"] is None or row["delta"] is None:
                    _fill_greeks(row, spot, years, rate)
                rows.append(row)
        rows.sort(key=lambda r: (r["strike"], r["right"]))
        mode = {1: "live", 2: "frozen", 3: "delayed (15-20 min)", 4: "delayed, frozen"}
        data = ", ".join(sorted(mode.get(m, "unknown") for m in modes if m)) or "unknown"
        computed = sum(r["greeks_source"] == "computed" for r in rows)
        missing = sum(r["greeks_source"] is None for r in rows)
        note = "Greeks are IBKR model values (theta per day, vega per 1 vol point). Open interest isn't included in snapshots."
        if computed:
            note += (f" IBKR sent no Greeks for {computed} contract(s); their IV and Greeks were computed here from the mid "
                     f"price (or last trade) with Black-Scholes, at a {rate:.1%} risk-free rate and no dividends"
                     + (", from delayed quotes" if "delayed" in data else "") + ". They're estimates: treat them as approximate.")
        if missing:
            note += f" {missing} contract(s) had no usable price, so no Greeks."
        if "live" not in data:
            note += (" Option quotes aren't live: real-time US option data needs an OPRA subscription on the IBKR account"
                     " (a paper account uses its live account's subscriptions when sharing is turned on).")
        return {"underlying": stk.symbol, "spot": spot, "expiration": f"{exp[:4]}-{exp[4:6]}-{exp[6:]}",
                "other_expirations": [f"{e[:4]}-{e[4:6]}-{e[6:]}" for e in exps[:12]], "multiplier": chain.multiplier,
                "option_data": data, "contracts": rows, "note": note}
    return await _run(go)


ACCOUNT_TAGS = ["NetLiquidation", "TotalCashValue", "BuyingPower", "AvailableFunds", "ExcessLiquidity",
                "GrossPositionValue", "UnrealizedPnL", "RealizedPnL", "MaintMarginReq", "InitMarginReq"]


async def ibkr_account() -> str:
    """Read-only account snapshot: balances, positions with P&L, and open orders."""
    async def go(ib):
        summary = {v.tag: _num(v.value) for v in await ib.accountSummaryAsync()
                   if v.tag in ACCOUNT_TAGS and v.currency in ("USD", "BASE", "")}
        positions = []
        for p in ib.portfolio():
            c = p.contract
            positions.append({"symbol": c.symbol, "type": c.secType, "position": p.position,
                              "avg_cost": _num(p.averageCost), "market_price": _num(p.marketPrice),
                              "market_value": _num(p.marketValue), "unrealized_pnl": _num(p.unrealizedPNL),
                              "realized_pnl": _num(p.realizedPNL),
                              **({"expiry": c.lastTradeDateOrContractMonth, "strike": c.strike, "right": c.right}
                                 if c.secType in ("OPT", "FOP") else {})})
        orders = [{"symbol": t.contract.symbol, "action": t.order.action, "quantity": t.order.totalQuantity,
                   "type": t.order.orderType, "limit": _num(t.order.lmtPrice), "status": t.orderStatus.status}
                  for t in await ib.reqAllOpenOrdersAsync()]
        return {"balances": summary, "positions": positions, "open_orders": orders,
                "note": "Read-only. This app cannot place, change or cancel orders."}
    return await _run(go)


# ── Market scanners ─────────────────────────────────────────────────────────────
# A curated set of IBKR scan codes (IB Gateway supports many more; any valid code works).
SCAN_CODES: dict[str, str] = {
    "TOP_PERC_GAIN": "Top % gainers",
    "TOP_PERC_LOSE": "Top % losers",
    "MOST_ACTIVE": "Most active (shares)",
    "MOST_ACTIVE_USD": "Most active (dollar volume)",
    "HOT_BY_VOLUME": "Hot by volume (vs average)",
    "TOP_TRADE_COUNT": "Most trades",
    "HIGH_VS_52W_HL": "Near 52-week high",
    "LOW_VS_52W_HL": "Near 52-week low",
    "TOP_PRICE_RANGE": "Widest price range",
    "HOT_BY_OPT_VOLUME": "Unusual option volume",
    "OPT_VOLUME_MOST_ACTIVE": "Most active options",
    "HIGH_OPT_IMP_VOLAT": "Highest option implied volatility",
    "HIGH_OPT_IMP_VOLAT_OVER_HIST": "Implied vs historical volatility (highest)",
    "TOP_OPT_IMP_VOLAT_GAIN": "Biggest IV increase",
    "HIGH_OPT_VOLUME_PUT_CALL_RATIO": "Highest put/call volume ratio",
    "LOW_OPT_VOLUME_PUT_CALL_RATIO": "Lowest put/call volume ratio",
}
LOCATIONS: dict[str, str] = {
    "STK.US.MAJOR": "US listed stocks (NYSE, Nasdaq, AMEX…)",
    "STK.US": "All US stocks (incl. OTC)",
    "STK.NASDAQ": "Nasdaq",
    "STK.NYSE": "NYSE",
}


async def run_scan(scan_code: str, location: str = "STK.US.MAJOR", rows: int = 25, above_price: float | None = None,
                   above_volume: int | None = None, market_cap_above: float | None = None,
                   average_option_volume_above: int | None = None) -> list[dict[str, Any]]:
    """Run an IBKR market scanner; returns ranked rows. Raises GatewayError if IB Gateway is down."""
    from ib_async import ScannerSubscription

    ib = await connection()
    sub = ScannerSubscription(instrument="STK", locationCode=location or "STK.US.MAJOR",
                              scanCode=scan_code.strip().upper(), numberOfRows=max(1, min(int(rows or 25), 50)))
    if above_price:
        sub.abovePrice = float(above_price)
    if above_volume:
        sub.aboveVolume = int(above_volume)
    if market_cap_above:
        sub.marketCapAbove = float(market_cap_above)  # millions of USD
    if average_option_volume_above:
        sub.averageOptionVolumeAbove = int(average_option_volume_above)
    try:
        data = await asyncio.wait_for(ib.reqScannerDataAsync(sub), TIMEOUT)
    except asyncio.TimeoutError as e:
        raise GatewayError("IBKR's scanner didn't answer in time; try again.") from e
    out = []
    for d in data:
        cd = d.contractDetails
        c = cd.contract
        out.append({"rank": d.rank + 1, "ticker": c.symbol, "name": getattr(cd, "longName", "") or None,
                    "exchange": c.primaryExchange or c.exchange, "industry": getattr(cd, "industry", "") or None})
    return out


async def ibkr_scanner(scan_code: str = "TOP_PERC_GAIN", location: str = "STK.US.MAJOR", rows: int = 25,
                       above_price: float = 0, above_volume: int = 0, market_cap_above: float = 0) -> str:
    """Agent tool: run an IBKR market scanner."""
    try:
        results = await run_scan(scan_code, location, rows, above_price or None, above_volume or None,
                                 market_cap_above or None)
    except GatewayError as e:
        return str(e)
    except Exception as e:  # e.g. an invalid scan code
        return f"IBKR scanner error: {e}"
    return json.dumps({"scan": scan_code, "label": SCAN_CODES.get(scan_code.upper(), scan_code),
                       "location": location, "results": results,
                       "available_scans": SCAN_CODES if not results else None}, default=str)
