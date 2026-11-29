"""Tests for aroon() in marketstrategyboard/engine/indicators.py.

Written before the implementation (test-driven): Edward writes aroon() until these pass.
Run with:  python -m pytest tests/test_aroon.py -v
"""

import numpy as np
import pandas as pd
import pytest

from marketstrategyboard.engine.indicators import aroon
from tests.test_engine import candles_15m

# A small worked example with n = 4, so each window is 5 candles.
# Work it through on paper if a test fails: it's the quickest way to see why.
HIGHS = [1, 3, 2, 5, 4, 4, 2, 1]
LOWS = [5, 4, 6, 3, 3, 7, 8, 2]
NAN = np.nan
EXPECTED_UP = [NAN, NAN, NAN, NAN, 75, 50, 25, 0]
EXPECTED_DOWN = [NAN, NAN, NAN, NAN, 100, 75, 50, 100]   # candle 4: the low of 3 is tied, and the newer one counts


def reference_aroon(high: np.ndarray, low: np.ndarray, n: int) -> tuple[np.ndarray, np.ndarray]:
    """Slow, obvious loop version to check the real one against."""
    up = np.full(len(high), np.nan)
    down = np.full(len(low), np.nan)
    for i in range(n, len(high)):
        h = high[i - n:i + 1][::-1]          # newest first, so argmax finds the most recent extreme
        lo = low[i - n:i + 1][::-1]
        up[i] = 100 * (n - np.argmax(h)) / n
        down[i] = 100 * (n - np.argmin(lo)) / n
    return up, down


def test_reference_loop_agrees_with_worked_example():
    """Checks the test's own helper, so a failure elsewhere really is in aroon()."""
    up, down = reference_aroon(np.array(HIGHS, float), np.array(LOWS, float), 4)
    np.testing.assert_array_equal(up, EXPECTED_UP)
    np.testing.assert_array_equal(down, EXPECTED_DOWN)


def test_worked_example():
    up, down = aroon(pd.Series(HIGHS, dtype=float), pd.Series(LOWS, dtype=float), n=4)
    np.testing.assert_array_equal(up.to_numpy(), EXPECTED_UP)
    np.testing.assert_array_equal(down.to_numpy(), EXPECTED_DOWN)


def test_nan_until_n_plus_one_candles():
    c = candles_15m("2026-01-12", 60, seed=11)
    up, down = aroon(c["high"], c["low"], n=25)
    assert up.iloc[:25].isna().all() and down.iloc[:25].isna().all()
    assert up.iloc[25:].notna().all() and down.iloc[25:].notna().all()


def test_steady_rise_and_fall():
    rising = pd.Series(np.arange(40.0))
    up, down = aroon(rising, rising, n=25)
    assert up.iloc[-1] == 100 and down.iloc[-1] == 0
    falling = rising[::-1].reset_index(drop=True)
    up, down = aroon(falling, falling, n=25)
    assert up.iloc[-1] == 0 and down.iloc[-1] == 100


def test_flat_price_ties_go_to_the_newest_candle():
    flat = pd.Series(np.full(30, 1.25))
    up, down = aroon(flat, flat, n=25)
    assert (up.dropna() == 100).all() and (down.dropna() == 100).all()


def test_values_are_whole_steps_between_0_and_100():
    c = candles_15m("2026-01-12", 500, seed=12)
    up, down = aroon(c["high"], c["low"], n=25)
    for s in (up.dropna(), down.dropna()):
        assert s.between(0, 100).all()
        assert np.allclose(s / 4, np.round(s / 4))   # n = 25, so steps of 100 / 25 = 4


def test_matches_reference_loop_on_random_candles():
    c = candles_15m("2026-01-12", 500, seed=13)
    up, down = aroon(c["high"], c["low"], n=14)
    ref_up, ref_down = reference_aroon(c["high"].to_numpy(), c["low"].to_numpy(), 14)
    np.testing.assert_allclose(up.to_numpy(), ref_up)
    np.testing.assert_allclose(down.to_numpy(), ref_down)


def test_keeps_the_time_index():
    c = candles_15m("2026-01-12", 60, seed=14)
    up, down = aroon(c["high"], c["low"])
    assert up.index.equals(c.index) and down.index.equals(c.index)


def test_dataframe_gives_same_answer_as_each_series():
    """All 28 pairs get computed at once as DataFrame columns, so this must match pair-by-pair."""
    a = candles_15m("2026-01-12", 200, seed=15)
    b = candles_15m("2026-01-12", 200, seed=16)
    highs = pd.DataFrame({"EUR_USD": a["high"], "GBP_USD": b["high"]})
    lows = pd.DataFrame({"EUR_USD": a["low"], "GBP_USD": b["low"]})
    up, down = aroon(highs, lows, n=25)
    assert isinstance(up, pd.DataFrame) and list(up.columns) == ["EUR_USD", "GBP_USD"]
    for pair, c in (("EUR_USD", a), ("GBP_USD", b)):
        su, sd = aroon(c["high"], c["low"], n=25)
        pd.testing.assert_series_equal(up[pair], su, check_names=False)
        pd.testing.assert_series_equal(down[pair], sd, check_names=False)


@pytest.mark.parametrize("which", [0, 1])
def test_never_looks_ahead(which):
    """Adding future candles must not change any past value."""
    c = candles_15m("2026-01-12", 500, seed=17)
    full = aroon(c["high"], c["low"])[which]
    cut = aroon(c["high"].iloc[:300], c["low"].iloc[:300])[which]
    pd.testing.assert_series_equal(full.iloc[:300], cut)
