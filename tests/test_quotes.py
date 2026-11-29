"""Bid/ask candles: OANDA's MBA prices, the cache, resampling and the backfill."""

import numpy as np
import pandas as pd

from marketstrategyboard.data import CandleCache
from marketstrategyboard.data.base import QUOTE_COLUMNS, has_quotes, normalise, spread_series
from marketstrategyboard.data.oanda import OandaSource
from marketstrategyboard.engine.resample import resample

T0 = pd.Timestamp("2026-03-02 10:00", tz="UTC")       # a Monday


def mba(ts, mid=1.1000, spread=0.0002, complete=True):
    h = spread / 2
    one = lambda x: {k: f"{x:.5f}" for k in "ohlc"}
    return {"time": ts.strftime("%Y-%m-%dT%H:%M:%S.000000000Z"), "complete": complete, "volume": 7,
            "mid": one(mid), "bid": one(mid - h), "ask": one(mid + h)}


def quoted(n=8, start=T0, spread=0.0002) -> pd.DataFrame:
    idx = pd.date_range(start, periods=n, freq="15min", tz="UTC")
    mid = 1.1 + np.arange(n) * 1e-4
    df = pd.DataFrame({"open": mid, "high": mid + 3e-4, "low": mid - 3e-4, "close": mid + 1e-4, "volume": 5}, index=idx)
    for side, sign in (("bid", -1), ("ask", 1)):
        for c in ("open", "high", "low", "close"):
            df[f"{side}_{c}"] = df[c] + sign * spread / 2
    return df


class Source:
    name = "fake"

    def __init__(self, df):
        self.df, self.calls = df, []

    def fetch(self, pair, timeframe, start, end=None):
        self.calls.append((start, end))
        out = self.df[self.df.index >= start]
        return out[out.index <= end] if end is not None else out


def test_oanda_asks_for_mid_bid_and_ask():
    seen = []

    def getter(path, params):
        seen.append(params["price"])
        return {"candles": [mba(T0), mba(T0 + pd.Timedelta("15min"), spread=0.0010, complete=False)]}

    df = OandaSource("t", getter=getter).fetch("EURUSD", "15m", T0)
    assert seen == ["MBA"] and len(df) == 1 and has_quotes(df)
    assert abs(df["ask_close"].iloc[0] - df["bid_close"].iloc[0] - 0.0002) < 1e-9
    assert df["close"].iloc[0] == 1.1                              # mid stays the main price


def test_normalise_keeps_quotes_and_mid_only_frames_stay_mid_only():
    q = normalise(quoted())
    assert has_quotes(q) and q["bid_close"].dtype == "float64"
    plain = normalise(quoted().drop(columns=QUOTE_COLUMNS))
    assert not has_quotes(plain) and spread_series(plain).isna().all()


def test_resample_carries_bid_and_ask():
    df = quoted(8)
    h = resample(df, "1h")
    first = df.iloc[:4]
    assert h["bid_low"].iloc[0] == first["bid_low"].min() and h["ask_high"].iloc[0] == first["ask_high"].max()
    assert h["bid_open"].iloc[0] == first["bid_open"].iloc[0] and h["ask_close"].iloc[0] == first["ask_close"].iloc[-1]
    assert not has_quotes(resample(df.drop(columns=QUOTE_COLUMNS), "1h"))


def test_spread_series_uses_the_wider_of_open_and_close():
    df = quoted(2)
    df.loc[df.index[1], "ask_close"] += 0.0008
    s = spread_series(df)
    assert abs(s.iloc[0] - 0.0002) < 1e-9 and abs(s.iloc[1] - 0.0010) < 1e-9


def test_backfill_fills_old_mid_only_rows(tmp_path):
    full = quoted(12)
    cache = CandleCache(tmp_path)
    cache.save("EURUSD", full.drop(columns=QUOTE_COLUMNS).iloc[:8])      # history from before bid/ask
    assert cache.missing_quotes("EURUSD") == 8
    src = Source(full)
    r = cache.update("EURUSD", src, history_days=1, now=full.index[-1] + pd.Timedelta("15min"))
    assert r.added == 4 and cache.missing_quotes("EURUSD") == 8         # new rows came with quotes
    r = cache.backfill_quotes("EURUSD", src)
    assert r.added == 8 and cache.missing_quotes("EURUSD") == 0
    stored = cache.load("EURUSD")
    pd.testing.assert_frame_equal(stored[["open", "close"]], full[["open", "close"]].rename_axis("time"), check_freq=False)
    assert src.calls[-1] == (full.index[0], full.index[7])              # only the gap was asked for
    assert cache.backfill_quotes("EURUSD", src).added == 0


def test_backfill_reports_a_source_without_quotes(tmp_path):
    cache = CandleCache(tmp_path)
    plain = quoted(4).drop(columns=QUOTE_COLUMNS)
    cache.save("EURUSD", plain)
    r = cache.backfill_quotes("EURUSD", Source(plain))
    assert r.error and cache.missing_quotes("EURUSD") == 4


def test_spread_atr_and_rollover_as_filters():
    from marketstrategyboard.engine.conditions import Condition
    from marketstrategyboard.engine.registry import Evaluator
    idx = pd.date_range("2026-03-02 20:00", periods=40, freq="15min", tz="UTC")     # 15:00 New York (winter)
    df = quoted(40, start=idx[0], spread=0.0002)
    df.loc[idx[20], ["ask_open", "ask_close"]] += 0.0030                            # one wide-spread candle
    ev = Evaluator(df)
    s = ev("SpreadATR(14)")
    assert s.iloc[20] > 5 * s.iloc[19]
    ok = Condition.parse("SpreadATR below 0.5").evaluate(ev)
    assert not ok.iloc[20] and ok.iloc[19]
    to, since = ev("Rollover.to"), ev("Rollover.since")
    assert to.iloc[0] == 120 and since.iloc[0] == 1320                               # 15:00 NY: 2h to go
    assert to.iloc[8] == 0 and since.iloc[8] == 0                                    # 17:00 NY exactly
    away = Condition.parse("Rollover.to above 60").evaluate(ev)
    assert away.iloc[0] and not away.iloc[5]


def test_spread_filter_blocks_without_bid_ask_instead_of_crashing():
    from marketstrategyboard.engine.conditions import Condition
    from marketstrategyboard.engine.registry import Evaluator
    plain = quoted(30).drop(columns=QUOTE_COLUMNS)
    ok = Condition.parse("SpreadATR below 0.5").evaluate(Evaluator(plain))
    assert not ok.any()
