"""Aroon and CCI now work out every window at once (2026-11-29: profiling showed their per-window Python calls
among the slowest parts of the finder). Same answers as the old rolling().apply versions, kept here as the
reference: ties, gaps (NaN) and panels included."""
import numpy as np
import pandas as pd
import pytest

from marketstrategyboard.engine.indicators import aroon, cci, sma


def old_aroon(high, low, n=25):
    since_high = high.rolling(n + 1, min_periods=n + 1).apply(lambda w: np.argmax(w[::-1]), raw=True)
    since_low = low.rolling(n + 1, min_periods=n + 1).apply(lambda w: np.argmin(w[::-1]), raw=True)
    return 100 * (n - since_high) / n, 100 * (n - since_low) / n


def old_cci(high, low, close, n=20):
    tp = (high + low + close) / 3
    rm = sma(tp, n)
    md = tp.rolling(n, min_periods=n).apply(lambda w: np.abs(w - w.mean()).mean(), raw=True)
    return ((tp - rm) / (0.015 * md)).mask(md == 0, 0.0)


@pytest.fixture
def prices():
    rng = np.random.default_rng(5)
    idx = pd.date_range("2026-01-01", periods=600, freq="1h", tz="UTC")
    c = pd.Series(np.round(1.1 + np.cumsum(rng.normal(0, 1e-3, 600)), 3), index=idx)   # rounded: ties happen
    h, l = c + 0.001, c - 0.001
    h.iloc[100:103] = np.nan                                                              # a gap
    l.iloc[100:103] = np.nan
    return h, l, c


@pytest.mark.parametrize("n", [5, 14, 25])
def test_aroon_matches_the_old_one(prices, n):
    h, l, _ = prices
    for new, old in zip(aroon(h, l, n), old_aroon(h, l, n)):
        pd.testing.assert_series_equal(new, old, check_names=False)


@pytest.mark.parametrize("n", [5, 20])
def test_cci_matches_the_old_one(prices, n):
    h, l, c = prices
    pd.testing.assert_series_equal(cci(h, l, c, n), old_cci(h, l, c, n), check_names=False, rtol=1e-9)


def test_panels_match_single_pairs(prices):
    h, l, c = prices
    H, L, C = (pd.DataFrame({"A": s, "B": s * 2}) for s in (h, l, c))
    up, down = aroon(H, L, 14)
    pd.testing.assert_series_equal(up["B"], aroon(h * 2, l * 2, 14)[0], check_names=False)
    pd.testing.assert_series_equal(cci(H, L, C)["A"], cci(h, l, c), check_names=False)
