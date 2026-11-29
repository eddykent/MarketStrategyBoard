"""OANDA order/position books: summary numbers, the lag on the candles, storage and the Retail filter."""

import numpy as np
import pandas as pd

from marketstrategyboard.books import BookStore, long_share
from marketstrategyboard.engine.conditions import Condition
from marketstrategyboard.engine.registry import Evaluator
from marketstrategyboard.engine.strategy import uses_news

STEP = pd.Timedelta("15min")


def book(t, longs, shorts):
    return {"time": t, "buckets": [{"price": "1.1", "longCountPercent": str(longs), "shortCountPercent": str(shorts)}]}


def getter(values):
    """values: snapshot time -> (retail long %, buy order %)"""
    calls = []

    def get(path, params):
        calls.append(path)
        t = params.get("time") or (max(values) if values else None)
        if t not in values:
            raise RuntimeError("no snapshot")
        r, o = values[t]
        return {"positionBook": book(t, r, 100 - r)} if path.endswith("positionBook") else {"orderBook": book(t, o, 100 - o)}
    return get, calls


def candles(start="2026-03-02 10:00", n=12):
    idx = pd.date_range(start, periods=n, freq="15min", tz="UTC")
    return pd.DataFrame({"open": 1.0, "high": 1.0, "low": 1.0, "close": 1.0, "volume": 1}, index=idx)


def test_long_share_is_by_count():
    assert long_share(book("t", 30, 10)) == 75.0


def test_update_fetches_only_missing_weekday_snapshots(tmp_path):
    vals = {f"2026-03-02T{h:02d}:00:00Z": (70.0, 40.0) for h in range(10, 13)}
    get, calls = getter(vals)
    s = BookStore(tmp_path)
    start, end = pd.Timestamp("2026-03-02 10:00", tz="UTC"), pd.Timestamp("2026-03-02 12:00", tz="UTC")
    assert s.update(get, "EURUSD", start, end, threads=1) == 3
    assert s.update(get, "EURUSD", start, end, threads=1) == 0 and len(calls) == 8       # probe (2) + 3 snapshots; nothing new requested
    sat = pd.Timestamp("2026-03-07 10:00", tz="UTC")
    assert s.update(get, "EURUSD", sat, sat + pd.Timedelta(hours=3), threads=1) == 0 and len(calls) == 8


def test_snapshot_counts_twenty_minutes_later_and_filter_mirrors(tmp_path):
    get, _ = getter({"2026-03-02T11:00:00Z": (75.0, 40.0)})
    s = BookStore(tmp_path)
    s.update(get, "EURUSD", pd.Timestamp("2026-03-02 11:00", tz="UTC"), pd.Timestamp("2026-03-02 11:00", tz="UTC"))
    df = s.attach({"EURUSD": candles()}, STEP)["EURUSD"]
    r = df["book_retail"]
    assert np.isnan(r[pd.Timestamp("2026-03-02 11:00", tz="UTC")])          # closes 11:15, before 11:20
    assert r[pd.Timestamp("2026-03-02 11:15", tz="UTC")] == 25.0             # closes 11:30
    assert df["book_orders"].dropna().iloc[0] == -10.0
    cond = Condition.parse("Retail.positions above 20")
    assert str(cond.mirrored()) == "Retail().positions below -20"
    assert cond.evaluate(Evaluator(df)).sum() == r.notna().sum() > 0
    assert uses_news(cond)


def test_without_books_it_is_unknown(tmp_path):
    df = BookStore(tmp_path).attach({"EURUSD": candles()}, STEP)["EURUSD"]
    assert df["book_retail"].isna().all()
    assert not Condition.parse("Retail.positions above 20").evaluate(Evaluator(candles())).any()


def test_pairs_without_books_are_asked_once(tmp_path):
    get, calls = getter({})
    s = BookStore(tmp_path)
    t = pd.Timestamp("2026-03-02 10:00", tz="UTC")
    assert s.update(get, "CADJPY", t, t + pd.Timedelta(hours=5)) == 0
    assert s.update(get, "CADJPY", t, t + pd.Timedelta(hours=5)) == 0
    assert len(calls) == 1 and "CADJPY" in s.unsupported
