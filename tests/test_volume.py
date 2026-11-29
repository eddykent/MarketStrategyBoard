"""Kept #75 (Edward, 2026-11-26): volume indicators, on OANDA tick volume."""
import numpy as np
import pandas as pd
import pytest

from marketstrategyboard.engine import indicators as ind
from marketstrategyboard.engine.conditions import Condition
from marketstrategyboard.engine.registry import Evaluator


def _candles(n=300, seed=3):
    rng = np.random.default_rng(seed)
    c = 1.1 * np.exp(np.cumsum(rng.normal(0, 2e-3, n)))
    o = np.r_[c[0], c[:-1]]
    idx = pd.date_range("2026-01-01", periods=n, freq="1h", tz="UTC")
    return pd.DataFrame({"open": o, "high": np.maximum(o, c) * 1.001, "low": np.minimum(o, c) * 0.999, "close": c,
                         "volume": rng.integers(500, 2000, n).astype(float)}, index=idx)


def test_mfi_and_cmf_ranges_and_extremes():
    df = _candles()
    m = ind.mfi(df["high"], df["low"], df["close"], df["volume"])
    assert m.dropna().between(0, 100).all() and m.iloc[:14].isna().all()
    c = ind.cmf(df["high"], df["low"], df["close"], df["volume"])
    assert c.dropna().between(-1, 1).all()
    up = df.copy()
    up["close"] = up["high"]                                        # every close at the high: full buying
    assert ind.cmf(up["high"], up["low"], up["close"], up["volume"]).iloc[-1] == pytest.approx(1.0)


def test_vwap_is_the_volume_weighted_typical_price():
    df = _candles(30)
    v = ind.vwap(df["high"], df["low"], df["close"], df["volume"], 5)
    tp = (df["high"] + df["low"] + df["close"]) / 3
    want = (tp.iloc[-5:] * df["volume"].iloc[-5:]).sum() / df["volume"].iloc[-5:].sum()
    assert v.iloc[-1] == pytest.approx(want)


def test_vol_ratio_uses_only_earlier_candles():
    df = _candles(50)
    df.iloc[-1, df.columns.get_loc("volume")] = 10 * df["volume"].iloc[-21:-1].mean()
    r = ind.vol_ratio(df["volume"], 20)
    assert r.iloc[-1] == pytest.approx(10.0)


@pytest.mark.parametrize("text", ["MFI(14) crosses_below 30", "CMF(20) above 0", "OBVSlope(20) crosses_above 0",
                                  "close crosses_above VWAP(20)", "VolRatio(20) above 1.5"])
def test_conditions_work_and_have_no_look_ahead(text):
    df = _candles(400)
    cond = Condition.parse(text)
    full = cond.evaluate(Evaluator(df))
    part = cond.evaluate(Evaluator(df.iloc[:250]))
    pd.testing.assert_series_equal(full.iloc[:250], part, check_names=False)
    assert 0 < full.sum() < len(full)


def test_volume_survives_resampling():
    from marketstrategyboard.engine.resample import resample
    idx = pd.date_range("2026-01-05", periods=8, freq="15min", tz="UTC", name="time")
    df = pd.DataFrame({"open": 1.0, "high": 1.1, "low": 0.9, "close": 1.0, "volume": [1, 2, 3, 4, 5, 6, 7, 8]}, index=idx)
    assert resample(df, "1h", "15m")["volume"].tolist() == [10, 26]
