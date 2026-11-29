"""Sanity checks for ADX, Williams %R, Stochastic RSI, ROC, Donchian, Keltner, PSAR, Supertrend, Ichimoku.
(Every registered indicator also gets the registry's automatic checks in test_conditions.py:
computes, stays in bounds, never looks ahead.)"""

import numpy as np
import pandas as pd

from marketstrategyboard.engine import indicators as ind
from tests.test_engine import candles_15m


def trend(step=1e-3, n=300) -> pd.DataFrame:
    c = 1.0 + step * np.arange(n)
    idx = pd.date_range("2026-01-05", periods=n, freq="15min", tz="UTC")
    return pd.DataFrame({"open": c - step / 2, "high": c + 2e-4, "low": c - 2e-4 - step / 2, "close": c}, index=idx)


def test_adx_is_high_in_a_steady_trend_and_plus_di_leads():
    df = trend()
    a, plus, minus = ind.adx(df.high, df.low, df.close)
    assert a.iloc[-1] > 60 and plus.iloc[-1] > minus.iloc[-1]
    a, plus, minus = ind.adx(df.high[::-1].set_axis(df.index), df.low[::-1].set_axis(df.index),
                             df.close[::-1].set_axis(df.index))
    assert minus.iloc[-1] > plus.iloc[-1]                      # falling: -DI leads


def test_williams_r_is_zero_at_the_top_of_the_range():
    df = trend()
    assert ind.williams_r(df.high, df.low, df.close).iloc[-1] > -10


def test_stoch_rsi_and_roc():
    df = candles_15m("2026-01-05", 500, seed=2)
    k, d = ind.stoch_rsi(df.close)
    assert k.dropna().between(0, 100).all() and d.dropna().between(0, 100).all()
    assert ind.roc(trend().close).iloc[-1] > 0


def test_donchian_and_keltner():
    df = candles_15m("2026-01-05", 300, seed=3)
    lower, mid, upper = ind.donchian(df.high, df.low)
    pd.testing.assert_series_equal(upper, df.high.rolling(20).max())
    ok = upper.notna()
    np.testing.assert_allclose(mid[ok], ((upper + lower) / 2)[ok])
    lo, m, hi = ind.keltner(df.high, df.low, df.close)
    assert ((hi - m) - (m - lo)).abs().max() < 1e-12            # symmetric around the EMA


def test_psar_and_supertrend_sit_below_price_in_an_uptrend():
    df = trend()
    assert (ind.parabolic_sar(df.high, df.low).iloc[50:] < df.low.iloc[50:]).all()
    assert (ind.supertrend(df.high, df.low, df.close).iloc[50:] < df.close.iloc[50:]).all()


def test_loop_indicators_work_on_a_panel():
    a, b = candles_15m("2026-01-05", 400, seed=5), candles_15m("2026-01-05", 400, seed=6)
    panel = {f: pd.DataFrame({"EURUSD": a[f], "GBPUSD": b[f]}) for f in ("high", "low", "close")}
    together = ind.supertrend(panel["high"], panel["low"], panel["close"])
    pd.testing.assert_series_equal(together["GBPUSD"], ind.supertrend(b.high, b.low, b.close), check_names=False)


def test_ichimoku_cloud_uses_only_the_past():
    df = candles_15m("2026-01-05", 400, seed=7)
    conv, base, span_a, span_b = ind.ichimoku(df.high, df.low)
    assert span_a.iloc[:26 + 25].isna().all()                   # needs 26 candles AND is shifted 26 ahead
    expected = ((conv + base) / 2).shift(26)
    pd.testing.assert_series_equal(span_a, expected)
