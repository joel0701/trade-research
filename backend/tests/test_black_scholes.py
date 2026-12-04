"""Black-Scholes IV and Greeks used when a data source sends option prices without Greeks."""
import pytest

from app.tools.black_scholes import greeks, implied_vol, price


def test_textbook_values():
    # S=100, K=100, 1 year, 20% vol, 5% rate: the standard worked example.
    assert price(100, 100, 1, 0.2, 0.05, "C") == pytest.approx(10.4506, abs=1e-4)
    assert price(100, 100, 1, 0.2, 0.05, "P") == pytest.approx(5.5735, abs=1e-4)
    g = greeks(100, 100, 1, 0.2, 0.05, "C")
    assert g["delta"] == pytest.approx(0.6368, abs=1e-4) and g["gamma"] == pytest.approx(0.01876, abs=1e-5)
    assert g["vega"] == pytest.approx(0.3752, abs=1e-4)          # per 1 vol point
    assert g["theta"] == pytest.approx(-6.414 / 365, abs=1e-4)   # per calendar day
    assert greeks(100, 100, 1, 0.2, 0.05, "P")["delta"] == pytest.approx(-0.3632, abs=1e-4)


def test_implied_vol_round_trips_and_rejects_impossible_prices():
    for right in ("C", "P"):
        for vol in (0.15, 0.42, 1.1):
            p = price(52.4, 55, 30 / 365, vol, 0.04, right)
            assert implied_vol(p, 52.4, 55, 30 / 365, 0.04, right) == pytest.approx(vol, abs=1e-4)
    assert implied_vol(0.5, 60, 50, 0.1, 0.04, "C") is None  # below intrinsic value (10)
    assert implied_vol(0, 60, 50, 0.1, 0.04, "C") is None
