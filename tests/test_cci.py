"""Tests for cci() in marketstrategyboard/engine/indicators.py (Edward's).

Run with:  .\\.venv\\Scripts\\python.exe -m pytest tests/test_cci.py -v

The spec
--------
    typical price  TP = (high + low + close) / 3
    CCI = (TP - SMA(TP, n)) / (0.015 * mean deviation)
    mean deviation = the average distance of each TP in the window from THAT window's mean
                     (not the standard deviation, and not a rolling mean of |TP - SMA|)
Signed: negative when price is below its average (CCI < -100 is the classic "oversold").
NaN for the first n-1 candles. A perfectly flat window has no deviation: CCI = 0 there.
"""

import numpy as np
import pandas as pd
import pytest

from marketstrategyboard.engine.indicators import cci
from tests.test_engine import candles_15m

NAN = np.nan


def reference_cci(high, low, close, n):
    """Slow, obvious loop version to check the real one against."""
    tp = (np.asarray(high) + np.asarray(low) + np.asarray(close)) / 3
    out = np.full(len(tp), np.nan)
    for i in range(n - 1, len(tp)):
        w = tp[i - n + 1:i + 1]
        md = np.abs(w - w.mean()).mean()
        out[i] = 0.0 if md == 0 else (tp[i] - w.mean()) / (0.015 * md)
    return out


def same(*values):
    s = pd.Series(values, dtype=float)
    return s, s, s       # high = low = close, so TP = close


def test_reference_helper_agrees_with_worked_example():
    np.testing.assert_allclose(reference_cci(*same(1, 2, 3, 4, 8, 2), 3), [NAN, NAN, 100, 100, 100, -80])


def test_worked_example():
    """Last window [4, 8, 2]: mean 4.667, mean deviation 2.222, CCI = (2 - 4.667) / (0.015 * 2.222) = -80."""
    np.testing.assert_allclose(cci(*same(1, 2, 3, 4, 8, 2), 3), [NAN, NAN, 100, 100, 100, -80])


def test_goes_negative_below_the_average():
    out = cci(*same(5, 4, 3, 2, 1), 3)
    assert (out.dropna() < 0).all()


def test_uses_mean_deviation_not_standard_deviation():
    """One big outlier: std weighs it more heavily than mean deviation does, so the answers differ."""
    h, l, c = same(1, 1, 1, 1, 10, 1)
    np.testing.assert_allclose(cci(h, l, c, 5), reference_cci(h, l, c, 5))


def test_flat_price_is_zero_not_nan():
    out = cci(*same(*[1.25] * 30), 20)
    assert out.iloc[:19].isna().all()
    np.testing.assert_allclose(out.iloc[19:], 0.0)


def test_matches_reference_loop_on_random_candles():
    df = candles_15m("2026-01-05", 500, seed=4)
    for n in (5, 14, 20):
        np.testing.assert_allclose(cci(df.high, df.low, df.close, n),
                                   reference_cci(df.high, df.low, df.close, n), rtol=1e-9)


def test_keeps_the_time_index():
    df = candles_15m("2026-01-05", 100, seed=4)
    out = cci(df.high, df.low, df.close)
    assert isinstance(out, pd.Series) and out.index.equals(df.index)


def test_dataframe_gives_same_answer_as_each_series():
    frames = {p: candles_15m("2026-01-05", 300, seed=i) for i, p in enumerate(["EURUSD", "GBPUSD", "USDJPY"])}
    panel = {f: pd.DataFrame({p: df[f] for p, df in frames.items()}) for f in ("high", "low", "close")}
    together = cci(panel["high"], panel["low"], panel["close"])
    for p, df in frames.items():
        pd.testing.assert_series_equal(together[p], cci(df.high, df.low, df.close), check_names=False)


def test_never_looks_ahead():
    df = candles_15m("2026-01-05", 400, seed=6)
    full = cci(df.high, df.low, df.close)
    cut = cci(df.high.iloc[:250], df.low.iloc[:250], df.close.iloc[:250])
    pd.testing.assert_series_equal(full.iloc[:250], cut)


def test_usable_in_a_strategy_condition():
    from marketstrategyboard.engine.conditions import Condition
    from marketstrategyboard.engine.registry import Evaluator
    cond = Condition.parse("CCI(20) crosses_below -100")
    assert str(cond.mirrored()) == "CCI(20) crosses_above 100"      # oscillator around 0
    assert cond.evaluate(Evaluator(candles_15m("2026-01-05", 2000, seed=2))).any()
