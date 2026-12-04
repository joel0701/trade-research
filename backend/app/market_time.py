"""US market time: the current date and session (open, pre-market, after hours, closed), for prompts
and scanner notes. Exchange holidays aren't known here, so a holiday reads as a normal weekday."""
from datetime import datetime, time as dtime
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")


def now_et() -> datetime:
    return datetime.now(ET)


def market_session(now: datetime) -> tuple[str, str]:
    """(session, note) for US stocks at `now` (weekends; exchange holidays aren't known here)."""
    t = now.astimezone(ET)
    if t.weekday() >= 5:
        return "closed (weekend)", "IBKR ranks on the last session's data; results are often few or stale."
    if dtime(9, 30) <= t.time() < dtime(16, 0):
        return "open", ""
    if dtime(4, 0) <= t.time() < dtime(9, 30):
        return "pre-market", "IBKR ranks on thin pre-market trading; expect few results and big swings."
    if dtime(16, 0) <= t.time() < dtime(20, 0):
        return "after hours", "IBKR ranks on thin after-hours trading; expect few results."
    return "closed", "Outside trading hours IBKR's ranking is often stale or nearly empty; re-run when the market is open."


def market_clock(now: datetime | None = None) -> str:
    """One line for prompts, e.g. 'Friday 2026-12-04, 10:32 ET. US stock market: open.'"""
    t = (now or now_et()).astimezone(ET)
    session, _ = market_session(t)
    note = "" if session == "open" else " Outside regular hours, the latest prices may be a previous session's."
    return (f"{t:%A %Y-%m-%d}, {t:%H:%M} ET. US stock market: {session} (regular hours 9:30-16:00 ET, Monday-Friday; "
            f"exchange holidays not checked).{note}")
