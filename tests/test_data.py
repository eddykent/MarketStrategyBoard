import numpy as np
import pandas as pd
import pytest

from marketstrategyboard.data import CandleCache, normalise
from marketstrategyboard.data.csv_source import CsvSource
from marketstrategyboard.data.oanda import MAX_COUNT, OandaSource

STEP = pd.Timedelta(minutes=15)
NOW = pd.Timestamp("2026-11-20 12:00", tz="UTC")


def make_candles(start, end) -> pd.DataFrame:
    idx = pd.date_range(start, end, freq=STEP, tz="UTC", inclusive="left", name="time")
    price = 1.10 + np.arange(len(idx)) * 1e-5
    return pd.DataFrame({"open": price, "high": price + 2e-4, "low": price - 2e-4,
                         "close": price + 1e-5, "volume": 100}, index=idx)


class FakeSource:
    """Pretends to be a provider; candles exist up to (not including) the forming one at NOW."""
    name = "fake"

    def __init__(self, now=NOW, fail_for=()):
        self.now, self.fail_for, self.calls = now, set(fail_for), []

    def fetch(self, pair, timeframe, start, end=None):
        self.calls.append((pair, timeframe, start))
        if pair in self.fail_for:
            raise RuntimeError("provider down")
        stop = self.now if end is None else min(self.now, pd.Timestamp(end) + STEP)
        return normalise(make_candles(start, stop))


# --- cache -------------------------------------------------------------------

def test_load_missing_pair_is_empty(tmp_path):
    assert CandleCache(tmp_path).load("EURUSD").empty


def test_first_update_downloads_history(tmp_path):
    cache, src = CandleCache(tmp_path), FakeSource()
    r = cache.update("EURUSD", src, history_days=2, now=NOW)
    assert r.added == r.total == 2 * 24 * 4
    assert src.calls[0][2] == NOW - pd.Timedelta(days=2)
    assert (tmp_path / "15m" / "EURUSD.parquet").is_file()



def test_raising_history_days_fetches_the_older_candles(tmp_path):
    cache = CandleCache(tmp_path)
    cache.update("EURUSD", FakeSource(), history_days=10, now=NOW)
    src = FakeSource()
    r = cache.update("EURUSD", src, history_days=30, now=NOW)
    assert src.calls[0][2] == NOW - pd.Timedelta(days=30)
    df = cache.load("EURUSD")
    assert df.index[0] == NOW - pd.Timedelta(days=30) and df.index[-1] == NOW - STEP
    assert df.index.is_unique and (df.index[1:] - df.index[:-1] == STEP).all()
    assert r.added == 20 * 24 * 4
    again = FakeSource()                    # asked once per run: no repeat when the provider has no more
    cache.update("EURUSD", again, history_days=30, now=NOW)
    assert again.calls == []


def test_a_few_days_short_is_not_refetched(tmp_path):
    cache = CandleCache(tmp_path)
    cache.update("EURUSD", FakeSource(), history_days=10, now=NOW)
    src = FakeSource()
    cache.update("EURUSD", src, history_days=12, now=NOW)   # weekends/holidays: within the slack
    assert src.calls == []

def test_second_update_only_fetches_whats_missing(tmp_path):
    cache = CandleCache(tmp_path)
    cache.update("EURUSD", FakeSource(), history_days=1, now=NOW)
    later = NOW + pd.Timedelta(hours=1)
    src = FakeSource(now=later)
    r = cache.update("EURUSD", src, history_days=1, now=later)
    assert src.calls[0][2] == NOW  # starts right after the last stored candle (NOW - 15m)
    assert r.added == 4
    df = cache.load("EURUSD")
    assert df.index.is_unique and df.index.is_monotonic_increasing
    assert (df.index[1:] - df.index[:-1] == STEP).all()


def test_no_fetch_when_next_candle_not_finished(tmp_path):
    cache = CandleCache(tmp_path)
    cache.update("EURUSD", FakeSource(), history_days=1, now=NOW)
    src = FakeSource()
    r = cache.update("EURUSD", src, history_days=1, now=NOW + pd.Timedelta(minutes=5))
    assert src.calls == [] and r.added == 0


def test_corrupt_file_is_rebuilt(tmp_path):
    cache = CandleCache(tmp_path)
    cache.path("EURUSD").parent.mkdir(parents=True)
    cache.path("EURUSD").write_bytes(b"not a parquet file")
    assert cache.load("EURUSD").empty
    assert cache.update("EURUSD", FakeSource(), history_days=1, now=NOW).total == 96


def test_one_failing_pair_does_not_stop_the_rest(tmp_path):
    results = CandleCache(tmp_path).update_all(FakeSource(fail_for={"GBPUSD"}), 1,
                                               pairs=["EURUSD", "GBPUSD", "USDJPY"], now=NOW)
    assert [r.error is None for r in results] == [True, False, True]
    assert "provider down" in results[1].error


# --- OANDA adapter (no network) ----------------------------------------------

def oanda_candle(ts, complete=True):
    return {"time": ts.strftime("%Y-%m-%dT%H:%M:%S.000000000Z"), "complete": complete, "volume": 42,
            "mid": {"o": "1.1", "h": "1.2", "l": "1.0", "c": "1.15"}}


def fake_oanda(times, forming_last=True):
    """Imitates OANDA's candles endpoint, including its quirk that includeFirst=false
    pages come back one short of `count` (this quirk caused a real bug on 2026-11-22)."""
    requests = []

    def getter(path, params):
        requests.append((path, dict(params)))
        frm = pd.Timestamp(params["from"])
        include_first = params.get("includeFirst", "true") != "false"
        sel = times[times >= frm] if include_first else times[times > frm]
        count = params["count"] if include_first else params["count"] - 1
        page = [oanda_candle(t) for t in sel[:count]]
        if page and forming_last and sel[:count][-1] == times[-1]:
            page[-1]["complete"] = False  # the still-forming candle
        return {"candles": page}

    return getter, requests


def test_oanda_pages_through_a_full_year_and_drops_forming_candle():
    start = pd.Timestamp("2026-01-01", tz="UTC")
    times = pd.date_range(start, periods=3 * MAX_COUNT + 10, freq=STEP)
    getter, requests = fake_oanda(times)

    df = OandaSource("tok", getter=getter).fetch("EURUSD", "15m", start)
    assert len(df) == len(times) - 1  # everything except the forming candle
    assert len(requests) == 4
    assert requests[0][0] == "/v3/instruments/EUR_USD/candles"
    assert requests[0][1]["granularity"] == "M15" and "includeFirst" not in requests[0][1]
    assert all(r[1]["includeFirst"] == "false" for r in requests[1:])
    assert df.index[0] == start and df["volume"].iloc[0] == 42
    assert df["close"].dtype == "float64"


def test_oanda_stops_at_weekend_gap_when_market_closed():
    # Market closed: the last candle is complete and nothing newer exists.
    times = pd.date_range("2026-11-20 20:00", "2026-11-20 21:45", freq=STEP, tz="UTC")
    getter, requests = fake_oanda(times, forming_last=False)
    df = OandaSource("tok", getter=getter).fetch("EURUSD", "15m", times[0])
    assert len(df) == len(times)
    assert len(requests) == 2  # second request comes back empty -> stop


def test_oanda_repr_hides_token():
    assert "SECRET" not in repr(OandaSource("SECRET-TOKEN"))


def test_oanda_rejects_unknown_timeframe():
    with pytest.raises(ValueError):
        OandaSource("t", getter=lambda p, q: {}).fetch("EURUSD", "7m", NOW)


# --- CSV adapter --------------------------------------------------------------

def test_csv_source_reads_and_filters(tmp_path):
    make_candles(NOW - pd.Timedelta(hours=5), NOW).to_csv(tmp_path / "EURUSD_15m.csv")
    df = CsvSource(tmp_path).fetch("EURUSD", "15m", NOW - pd.Timedelta(hours=1))
    assert len(df) == 4 and str(df.index.tz) == "UTC"


def test_csv_source_missing_file_is_clear(tmp_path):
    with pytest.raises(FileNotFoundError, match="EURUSD_15m.csv"):
        CsvSource(tmp_path).fetch("EURUSD", "15m", NOW)
