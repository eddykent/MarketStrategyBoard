"""Commodity links: the pair's basket (base minus quote), when it's known, and the Commodity filter."""

import numpy as np
import pandas as pd

from marketstrategyboard.commodities import CommodityStore
from marketstrategyboard.engine.conditions import Condition
from marketstrategyboard.engine.registry import Evaluator
from marketstrategyboard.engine.strategy import uses_news

T0 = pd.Timestamp("2026-03-02 00:00", tz="UTC")


class FakeSource:
    def __init__(self, prices):
        self.prices = prices

    def fetch(self, pair, timeframe, start, end=None, quotes=True, instrument=None):
        p = self.prices[instrument]
        idx = pd.date_range(T0, periods=len(p), freq="1h", tz="UTC")
        df = pd.DataFrame({"open": p, "high": p, "low": p, "close": p, "volume": 1}, index=idx)
        return df[df.index >= start]


def store(tmp_path):
    oil = [80.0] * 4 + [88.0] * 20                 # +10% at 04:00
    s = CommodityStore(tmp_path)
    src = FakeSource({"WTICO_USD": oil, "XCU_USD": [5.0] * 24, "XAU_USD": [3000.0] * 24})
    s.update(src, 30, now=T0 + pd.Timedelta(hours=24))
    assert s.update(src, 30, now=T0 + pd.Timedelta(hours=24)) == {"oil": 0, "copper": 0, "gold": 0}
    return s


def candles(n=40):
    idx = pd.date_range(T0, periods=n, freq="15min", tz="UTC")
    return pd.DataFrame({"open": 1.0, "high": 1.0, "low": 1.0, "close": 1.0, "volume": 1}, index=idx)


def test_basket_sign_and_timing(tmp_path):
    s = store(tmp_path)
    out = s.attach({"USDCAD": candles(), "CADJPY": candles(), "EURGBP": candles()}, pd.Timedelta("15min"))
    usdcad, cadjpy = out["USDCAD"]["ext_commodity"], out["CADJPY"]["ext_commodity"]
    assert out["EURGBP"]["ext_commodity"].isna().all()                    # no link either side
    # the 04:00 oil candle closes at 05:00: first seen by the 15m candle closing at 05:00 (open 04:45)
    assert usdcad[T0 + pd.Timedelta("4h30min")] == -np.log(80.0)
    assert np.isclose(usdcad[T0 + pd.Timedelta("4h45min")], -np.log(88.0))
    assert np.isclose(cadjpy[T0 + pd.Timedelta("4h45min")], np.log(88.0))
    df = out["CADJPY"]
    ch = Condition.parse("Commodity(4).change above 5")
    hits = ch.evaluate(Evaluator(df))
    assert hits.any() and uses_news(ch)
    assert str(ch.mirrored()) == "Commodity(4) below -5"
    assert not ch.evaluate(Evaluator(out["EURGBP"])).any()
