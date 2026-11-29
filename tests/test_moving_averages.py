"""Tests for sma() and ema() in marketstrategyboard/engine/indicators.py.

Written before the implementation (test-driven): Edward writes sma() and ema() until these pass.
Run with:  .\\.venv\\Scripts\\python.exe -m pytest tests/test_moving_averages.py -v

The spec
--------
sma(close, n): the mean of the last n closes (including this candle). NaN for the first n-1 candles.

ema(close, n): the standard trading EMA, with alpha = 2 / (n + 1):
    ema[0] = close[0]
    ema[t] = alpha * close[t] + (1 - alpha) * ema[t-1]
    ...and NaN for the first n-1 candles (still too little history to trust).
This matches how macd() already computes its EMAs, so the two agree.

Both take a Series (one pair) or a DataFrame (one column per pair) and return the same shape
with the same index, like the other indicators.
"""

import numpy as np
import pandas as pd
import pytest

from marketstrategyboard.engine.indicators import ema, sma
from tests.test_engine import candles_15m

NAN = np.nan


def reference_sma(x: np.ndarray, n: int) -> np.ndarray:
    """Slow, obvious loop version to check the real one against."""
    out = np.full(len(x), np.nan)
    for i in range(n - 1, len(x)):
        out[i] = x[i - n + 1:i + 1].mean()
    return out


def reference_ema(x: np.ndarray, n: int) -> np.ndarray:
    alpha = 2 / (n + 1)
    out = np.empty(len(x))
    out[0] = x[0]
    for i in range(1, len(x)):
        out[i] = alpha * x[i] + (1 - alpha) * out[i - 1]
    out[:n - 1] = np.nan
    return out


def closes(seed=1, periods=500) -> pd.Series:
    return candles_15m("2026-01-05", periods, seed=seed)["close"]


# --- the tests' own helpers (so a failure elsewhere really is in your code) -------

def test_reference_helpers_agree_with_worked_examples():
    np.testing.assert_allclose(reference_sma(np.array([1., 2, 3, 4, 5, 6]), 3), [NAN, NAN, 2, 3, 4, 5])
    # n = 3 -> alpha = 0.5:  2, then 0.5*4 + 0.5*2 = 3, then 0.5*6 + 0.5*3 = 4.5, then 6.25
    np.testing.assert_allclose(reference_ema(np.array([2., 4, 6, 8]), 3), [NAN, NAN, 4.5, 6.25])


# --- SMA ------------------------------------------------------------------------------

def test_sma_worked_example():
    out = sma(pd.Series([1., 2, 3, 4, 5, 6]), 3)
    np.testing.assert_allclose(out, [NAN, NAN, 2, 3, 4, 5])


def test_sma_matches_reference_loop():
    c = closes()
    for n in (1, 5, 20, 200):
        np.testing.assert_allclose(sma(c, n), reference_sma(c.to_numpy(), n), rtol=1e-12)


# --- EMA ------------------------------------------------------------------------------

def test_ema_worked_example():
    out = ema(pd.Series([2., 4, 6, 8]), 3)
    np.testing.assert_allclose(out, [NAN, NAN, 4.5, 6.25])


def test_ema_matches_reference_loop():
    c = closes()
    for n in (1, 5, 20, 200):
        np.testing.assert_allclose(ema(c, n), reference_ema(c.to_numpy(), n), rtol=1e-12)


def test_ema_agrees_with_macd():
    """macd()'s line is EMA(12) - EMA(26); yours should give exactly the same numbers."""
    from marketstrategyboard.engine.indicators import macd
    c = closes()
    line, _, _ = macd(c)
    pd.testing.assert_series_equal(ema(c, 12) - ema(c, 26), line, check_names=False)


def test_ema_reacts_faster_than_sma():
    """After a jump in price, the EMA (more weight on recent candles) catches up sooner."""
    c = pd.Series([1.0] * 30 + [2.0] * 5)
    assert (ema(c, 10).iloc[-5:] > sma(c, 10).iloc[-5:]).all()


# --- both ----------------------------------------------------------------------------------

@pytest.mark.parametrize("f", [sma, ema], ids=["sma", "ema"])
def test_flat_price_gives_flat_average(f):
    out = f(pd.Series([1.25] * 50), 10)
    assert out.iloc[:9].isna().all()
    np.testing.assert_allclose(out.iloc[9:], 1.25)


@pytest.mark.parametrize("f", [sma, ema], ids=["sma", "ema"])
def test_keeps_the_time_index(f):
    c = closes()
    out = f(c, 20)
    assert isinstance(out, pd.Series)
    pd.testing.assert_index_equal(out.index, c.index)


@pytest.mark.parametrize("f", [sma, ema], ids=["sma", "ema"])
def test_dataframe_gives_same_answer_as_each_series(f):
    """All pairs at once (one column each) must equal doing them one by one."""
    panel = pd.DataFrame({"EURUSD": closes(1), "GBPUSD": closes(2), "USDJPY": closes(3) * 100})
    together = f(panel, 20)
    assert isinstance(together, pd.DataFrame) and list(together.columns) == list(panel.columns)
    for pair in panel:
        pd.testing.assert_series_equal(together[pair], f(panel[pair], 20))


@pytest.mark.parametrize("f", [sma, ema], ids=["sma", "ema"])
def test_never_looks_ahead(f):
    """Chopping off the future must not change any past value."""
    c = closes()
    full, cut = f(c, 20), f(c.iloc[:300], 20)
    pd.testing.assert_series_equal(full.iloc[:300], cut)
