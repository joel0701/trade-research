"""A short-lived cache for data tool results.

Several specialists often fetch the same data for the same question (the Technical Analyst and
the Strategy Optimizer both pull a technical snapshot; the Sector Mapper and the Finance Analyst
both read fundamentals), and follow-up questions fetch it again. Each data source has a time limit,
its "cache_seconds" setting (Tools → Data sources → Cache results for), sized to how fast its data
changes: seconds for quotes, minutes for bars and chains, an hour or more for fundamentals and
filings. Sources set to 0 (account data, live scanners) are never cached.

Identical calls that arrive while one is still fetching share that one fetch. Only successful
results are kept: a tool that raises is tried again next time.
"""
import asyncio
import json
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from typing import Any

MAX_ENTRIES = 500
# Argument names whose values are symbols: "nvda" and "NVDA" are the same request.
SYMBOL_ARGS = {"ticker", "underlying", "symbol"}

_values: "OrderedDict[str, tuple[float, str]]" = OrderedDict()  # key -> (expires at, result)
_inflight: dict[str, asyncio.Future] = {}
stats = {"hits": 0, "misses": 0}


def key_for(name: str, fn: Callable, args: dict[str, Any]) -> str:
    norm = {k: (v.strip().upper() if k in SYMBOL_ARGS and isinstance(v, str) else v) for k, v in args.items()}
    # The function's identity is part of the key, so replacing a tool's function never serves old results.
    return f"{name}:{id(fn)}:{json.dumps(norm, sort_keys=True, default=str)}"


async def cached(name: str, fn: Callable[..., Awaitable[str]], args: dict[str, Any], ttl: float) -> str:
    """fn(**args), reusing a result less than ttl seconds old (ttl <= 0: always call fn)."""
    if ttl <= 0:
        return await fn(**args)
    key = key_for(name, fn, args)
    now = time.monotonic()
    hit = _values.get(key)
    if hit and hit[0] > now:
        _values.move_to_end(key)
        stats["hits"] += 1
        return hit[1]
    pending = _inflight.get(key)
    if pending is not None and not pending.done() and pending.get_loop() is asyncio.get_running_loop():
        try:
            result = await asyncio.shield(pending)
            stats["hits"] += 1
            return result
        except asyncio.CancelledError:
            if not pending.cancelled():
                raise  # this caller was cancelled
            # The call we were waiting on was cancelled: fetch it ourselves.
    stats["misses"] += 1
    fut: asyncio.Future = asyncio.get_running_loop().create_future()
    _inflight[key] = fut
    try:
        result = await fn(**args)
    except asyncio.CancelledError:
        fut.cancel()  # anyone waiting fetches it themselves
        raise
    except Exception as e:
        if not fut.done():
            fut.set_exception(e)
            fut.exception()  # mark retrieved: waiters re-raise it; nobody waiting is fine too
        raise
    finally:
        if _inflight.get(key) is fut:
            del _inflight[key]
    if not fut.done():
        fut.set_result(result)
    _values[key] = (time.monotonic() + ttl, result)
    _values.move_to_end(key)
    while len(_values) > MAX_ENTRIES:
        _values.popitem(last=False)
    return result


def clear() -> None:
    _values.clear()
    _inflight.clear()
    stats.update(hits=0, misses=0)
