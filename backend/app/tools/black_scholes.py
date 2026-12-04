"""Implied volatility and Greeks from an option's price (Black-Scholes, European exercise, no
dividends), for when the data source doesn't supply them. Units follow IBKR's: theta per calendar
day, vega per 1 percentage point of volatility."""
import math


def _n(x: float) -> float:
    return math.exp(-x * x / 2) / math.sqrt(2 * math.pi)


def _cdf(x: float) -> float:
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def price(spot: float, strike: float, years: float, vol: float, rate: float, right: str) -> float:
    d1 = (math.log(spot / strike) + (rate + vol * vol / 2) * years) / (vol * math.sqrt(years))
    d2 = d1 - vol * math.sqrt(years)
    if right == "C":
        return spot * _cdf(d1) - strike * math.exp(-rate * years) * _cdf(d2)
    return strike * math.exp(-rate * years) * _cdf(-d2) - spot * _cdf(-d1)


def implied_vol(premium: float, spot: float, strike: float, years: float, rate: float, right: str) -> float | None:
    """The volatility that gives this premium, or None when no volatility does (e.g. a price below
    intrinsic value, which stale or delayed quotes can show)."""
    if min(premium, spot, strike, years) <= 0:
        return None
    lo, hi = 1e-4, 5.0
    if not price(spot, strike, years, lo, rate, right) <= premium <= price(spot, strike, years, hi, rate, right):
        return None
    for _ in range(100):  # bisection: the price rises with volatility
        mid = (lo + hi) / 2
        if price(spot, strike, years, mid, rate, right) < premium:
            lo = mid
        else:
            hi = mid
        if hi - lo < 1e-6:
            break
    return (lo + hi) / 2


def greeks(spot: float, strike: float, years: float, vol: float, rate: float, right: str) -> dict[str, float]:
    sq = math.sqrt(years)
    d1 = (math.log(spot / strike) + (rate + vol * vol / 2) * years) / (vol * sq)
    d2 = d1 - vol * sq
    disc = strike * math.exp(-rate * years)
    if right == "C":
        delta = _cdf(d1)
        theta = -spot * _n(d1) * vol / (2 * sq) - rate * disc * _cdf(d2)
    else:
        delta = _cdf(d1) - 1
        theta = -spot * _n(d1) * vol / (2 * sq) + rate * disc * _cdf(-d2)
    return {"delta": delta, "gamma": _n(d1) / (spot * vol * sq), "theta": theta / 365, "vega": spot * _n(d1) * sq / 100}
