"""Kept #92 (Edward, 2026-11-28): moving-average fan-outs (price > 20 > 50 > 200), any MA type; and WMA."""
import numpy as np
import pandas as pd
import pytest

from marketstrategyboard.engine.conditions import Condition
from marketstrategyboard.engine.indicators import ma_fan, wma
from marketstrategyboard.engine.registry import Evaluator


def _candles(close: np.ndarray) -> pd.DataFrame:
    idx = pd.date_range("2026-01-01", periods=len(close), freq="1h", tz="UTC")
    c = pd.Series(close, index=idx)
    return pd.DataFrame({"open": c.shift(1).fillna(c.iloc[0]), "high": c * 1.001, "low": c * 0.999, "close": c})


def test_wma_weights_the_newest_most():
    s = pd.Series([1.0, 2, 3, 4, 5])
    got = wma(s, 3)
    assert np.isnan(got.iloc[1])
    assert got.iloc[4] == pytest.approx((3 * 1 + 4 * 2 + 5 * 3) / 6)
    panel = pd.DataFrame({"a": s, "b": s * 2})
    np.testing.assert_allclose(wma(panel, 3)["b"].to_numpy(), (got * 2).to_numpy(), equal_nan=True)


@pytest.mark.parametrize("kind", [0, 1, 2])
def test_a_steady_rise_fans_out_bull_and_a_fall_bear(kind):
    up = _candles(np.linspace(1.0, 1.5, 400))
    bull, bear, wb, wr = ma_fan(up["high"], up["low"], up["close"], kind, 5, 10, 20)
    assert bull.iloc[-1] == 1 and bear.iloc[-1] == 0 and wb.iloc[-1] > 0 and wr.iloc[-1] == 0
    assert bull.iloc[:19].sum() == 0                      # nothing until the slow average exists
    down = _candles(np.linspace(1.5, 1.0, 400))
    bull, bear, _, _ = ma_fan(down["high"], down["low"], down["close"], kind, 5, 10, 20)
    assert bear.iloc[-1] == 1 and bull.iloc[-1] == 0


def test_no_look_ahead():
    rng = np.random.default_rng(1)
    df = _candles(1.1 * np.exp(np.cumsum(rng.normal(0, 2e-3, 600))))
    full = ma_fan(df["high"], df["low"], df["close"], 1, 8, 21, 55)[0]
    part = ma_fan(df["high"].iloc[:400], df["low"].iloc[:400], df["close"].iloc[:400], 1, 8, 21, 55)[0]
    pd.testing.assert_series_equal(full.iloc[:400], part)


def test_conditions_and_bad_settings():
    df = _candles(np.linspace(1.0, 1.5, 400))
    ev = Evaluator(df)
    formed = Condition.parse("Fan(1,5,10,20).bull crosses_above 0.5").evaluate(ev)
    assert formed.sum() == 1                               # fires once, when the fan forms
    assert Condition.parse("Fan(1,5,10,20).bull above 0.5").evaluate(ev).iloc[-1]
    with pytest.raises(ValueError):
        ma_fan(df["high"], df["low"], df["close"], 1, 50, 20, 200)
    with pytest.raises(ValueError):
        ma_fan(df["high"], df["low"], df["close"], 7, 20, 50, 200)
