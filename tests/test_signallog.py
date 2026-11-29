import json
from datetime import datetime, timezone

import sqlite3

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from marketstrategyboard.api import BoardState, create_app
from marketstrategyboard.board import scan
from marketstrategyboard.config import Settings
from marketstrategyboard.data import CandleCache, normalise
from marketstrategyboard.data.oanda import OandaSource
from marketstrategyboard.engine.resample import bar_close
from marketstrategyboard.signallog import SCHEMA, SCHEMA_VERSION, SignalLog, code_version
from tests.test_engine import all_pairs

T0 = datetime(2026, 11, 23, 9, 0, 20, tzinfo=timezone.utc)
T1 = datetime(2026, 11, 23, 9, 15, 20, tzinfo=timezone.utc)


def sig(pair="EURUSD", tf="15m", time="2026-11-23 08:45", name="RSI oversold", direction=1):
    return pd.DataFrame({
        "pair": [pair], "timeframe": [tf], "signal": [name], "direction": [direction], "style": ["reversal"],
        "detail": ["RSI(14) fell below 30 to 28.1"], "close": [1.0850], "atr": [0.0012],
        "verdict": ["filters agree"], "score": [12.5],
        "components": [[{"kind": "indicator", "name": "RSI", "params": {"n": 14}, "value": 28.1,
                         "rule": "crossed below 30"},
                        {"kind": "filter", "name": "currency strength", "timeframe": "1h", "value": 8.0,
                         "passed": True}]],
    }, index=pd.DatetimeIndex([pd.Timestamp(time, tz="UTC")], name="time"))


@pytest.fixture()
def slog(tmp_path):
    return SignalLog(tmp_path / "signals.sqlite")


# --- the log itself ----------------------------------------------------------

def test_record_and_read_back(slog):
    n = slog.record(sig(), "live", first_seen=T0, quotes={"EURUSD": (1.08495, 1.08505)}, version="abc1234")
    assert n == 1
    r = slog.read().iloc[0]
    assert (r.pair, r.timeframe, r.signal, r.direction, r.source) == ("EURUSD", "15m", "RSI oversold", 1, "live")
    assert r.candle_time == pd.Timestamp("2026-11-23 08:45", tz="UTC")
    assert r.first_seen == pd.Timestamp(T0)
    assert (r.bid, r.ask, r.code_version) == (1.08495, 1.08505, "abc1234")


def test_first_sighting_wins(slog):
    """A rescan must not overwrite when (or at what price) a signal was first seen."""
    slog.record(sig(), "live", first_seen=T0, quotes={"EURUSD": (1.0849, 1.0851)})
    assert slog.record(sig(), "live", first_seen=T1, quotes={"EURUSD": (1.0900, 1.0902)}) == 0
    assert slog.record(sig(), "backfill", first_seen=T1) == 0  # backfill never replaces a live row
    df = slog.read()
    assert len(df) == 1
    assert df.iloc[0].first_seen == pd.Timestamp(T0) and df.iloc[0].bid == 1.0849


def test_unique_key_is_pair_timeframe_candle_signal(slog):
    rows = pd.concat([sig(), sig(pair="GBPUSD"), sig(tf="1h"), sig(time="2026-11-23 09:00"),
                      sig(name="MACD bullish cross")])
    assert slog.record(rows, "live", first_seen=T0) == 5


def test_missing_quote_is_stored_as_null(slog):
    slog.record(sig(), "live", first_seen=T0)
    r = slog.read().iloc[0]
    assert pd.isna(r.bid) and pd.isna(r.ask)


def test_unlogged(slog):
    slog.record(sig(), "live", first_seen=T0)
    both = pd.concat([sig(), sig(pair="GBPUSD")])
    assert list(slog.unlogged(both)["pair"]) == ["GBPUSD"]


def test_read_filters_and_counts(slog):
    slog.record(pd.concat([sig(), sig(pair="GBPUSD")]), "live", first_seen=T0)
    slog.record(sig(time="2026-11-20 08:45"), "backfill", first_seen=T1)
    assert slog.counts() == {"live": 2, "backfill": 1, "imported": 0}
    assert list(slog.read(pair="GBPUSD")["pair"]) == ["GBPUSD"]
    assert len(slog.read(source="backfill")) == 1
    assert slog.read().iloc[0].first_seen == pd.Timestamp(T1)  # newest first
    assert len(slog.read(limit=1)) == 1


def test_strategy_and_components_round_trip(slog):
    slog.record(sig(), "live", first_seen=T0)
    r = slog.read().iloc[0]
    assert r.strategy == "core"
    assert r.components[0] == {"kind": "indicator", "name": "RSI", "params": {"n": 14}, "value": 28.1,
                               "rule": "crossed below 30"}
    assert r.components[1]["passed"] is True


def test_two_strategies_can_log_the_same_event(slog):
    assert slog.record(sig(), "live", first_seen=T0) == 1
    assert slog.record(sig(), "live", first_seen=T1, strategy="eur-pullbacks") == 1
    assert slog.record(sig(), "live", first_seen=T1, strategy="eur-pullbacks") == 0
    assert list(slog.read(strategy="eur-pullbacks")["strategy"]) == ["eur-pullbacks"]
    assert slog.unlogged(sig(), strategy="another").shape[0] == 1


def test_components_queryable_in_sql(slog):
    """The point of JSON over free text: e.g. 'every logged signal whose 1h strength filter passed'."""
    slog.record(pd.concat([sig(), sig(pair="GBPUSD")]), "live", first_seen=T0)
    with sqlite3.connect(slog.path) as con:
        n = con.execute("""SELECT COUNT(*) FROM signals, json_each(signals.components) c
                           WHERE json_extract(c.value, '$.kind') = 'filter'
                             AND json_extract(c.value, '$.timeframe') = '1h'
                             AND json_extract(c.value, '$.passed') = 1""").fetchone()[0]
    assert n == 2


def test_schema_version_and_refuses_newer_file(tmp_path):
    path = tmp_path / "s.sqlite"
    SignalLog(path)
    with sqlite3.connect(path) as con:
        assert con.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        con.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 1}")
    with pytest.raises(RuntimeError, match="newer"):
        SignalLog(path)


def test_bad_source_rejected(slog):
    with pytest.raises(ValueError):
        slog.record(sig(), "made-up", first_seen=T0)


def test_survives_reopening(tmp_path):
    SignalLog(tmp_path / "s.sqlite").record(sig(), "live", first_seen=T0)
    assert SignalLog(tmp_path / "s.sqlite").counts()["live"] == 1


def test_code_version_is_known():
    v = code_version()
    assert v and v != "v"


# --- live logging from the board state --------------------------------------------

class QuotingSource:
    """No new candles to download, but quotes prices like OANDA does."""
    name = "fake"

    def __init__(self, fail_quote_for=()):
        self.quoted, self.fail_quote_for = [], set(fail_quote_for)

    def fetch(self, pair, timeframe, start, end=None):
        return normalise(pd.DataFrame())

    def quote(self, pair):
        self.quoted.append(pair)
        if pair in self.fail_quote_for:
            raise RuntimeError("no price")
        return (1.1, 1.1002)


@pytest.fixture()
def board(tmp_path):
    cache = CandleCache(tmp_path)
    for pair, df in all_pairs(periods=4 * 24 * 20, strong="GBP").items():
        cache.save(pair, df)
    b = BoardState(Settings(cache_folder=tmp_path), source=QuotingSource(), cache=cache,
                   signal_log=SignalLog(tmp_path / "signals.sqlite"))
    b._now = lambda: b.data_until + pd.Timedelta(seconds=20)  # as if the newest candle just closed
    return b


def test_no_live_logging_from_cache_only_refresh(board):
    board.refresh(download=False)  # startup: old cached candles aren't a live sighting
    assert board.signal_log.counts()["live"] == 0


def test_refresh_with_download_logs_latest_signals(board):
    board.refresh(download=True)
    assert board.last_error is None
    latest = board.signals("rsi", 1)
    logged = board.signal_log.read(limit=None)
    n = board.signal_log.counts()["live"]
    assert n == board.last_logged == len(logged)
    # The newest 15m candle closed 20s ago, so all its signals are live sightings...
    assert (logged.timeframe == "15m").sum() == (latest.timeframe == "15m").sum()
    # ...while the latest weekly candle closed days earlier, so it's left for backfill.
    assert "W" not in set(logged.timeframe)
    board.refresh(download=True)  # same candles again: nothing new
    assert board.last_logged == 0 and board.signal_log.counts()["live"] == n


def test_log_live_quotes_only_new_pairs_and_skips_failed(board):
    board.refresh(download=False)
    board.max_log_lag = pd.Timedelta(days=3650)  # this test is about quotes, not lateness
    recent = scan(board.candles, recent_bars=20)
    pairs = list(recent["pair"].unique())
    assert len(pairs) >= 3
    failed, quote_fails = pairs[0], pairs[1]
    board.failed_pairs = [failed]
    board.source.fail_quote_for = {quote_fails}

    board._log_live(recent)

    df = board.signal_log.read(limit=None)
    assert failed not in set(df["pair"])                   # stale pair never logged
    assert failed not in board.source.quoted
    assert df[df.pair == quote_fails]["bid"].isna().all()  # logged anyway, without a quote
    others = df[df.pair != quote_fails]
    assert (others["bid"] == 1.1).all() and (others["ask"] == 1.1002).all()
    kinds = [[c["kind"] for c in comps] for comps in df["components"]]
    assert all(k[0] == "trigger" and "filter" in k for k in kinds)  # real scans carry structured inputs
    assert set(df["strategy"]) <= {"core", "patterns"}
    assert len(board.source.quoted) == len(set(board.source.quoted))  # one quote per pair

    board.source.quoted.clear()
    board._log_live(recent)
    assert board.source.quoted == [] and board.last_logged == 0  # nothing new -> no quote calls


def test_late_sightings_are_not_logged_as_live(board):
    """Friday's daily candle seen on Monday would pair an old signal with Monday's price."""
    board.refresh(download=False)
    recent = scan(board.candles, recent_bars=20)
    closes = pd.Series([bar_close(pd.DatetimeIndex([t]), tf)[0] for t, tf in zip(recent.index, recent.timeframe)])
    now = board._now()
    fresh = (closes >= now - pd.Timedelta(minutes=30)).to_numpy()
    assert fresh.any() and not fresh.all()  # the test data has both kinds

    board._log_live(recent)

    df = board.signal_log.read(limit=None)
    assert board.last_logged == len(df) == fresh.sum()
    logged_closes = [bar_close(pd.DatetimeIndex([t]), tf)[0] for t, tf in zip(df.candle_time, df.timeframe)]
    assert all(now - c <= pd.Timedelta(minutes=30) for c in logged_closes)


def test_default_lag_is_two_base_candles(board):
    assert board.max_log_lag == pd.Timedelta(minutes=30)


def test_csv_provider_has_no_live_log(tmp_path):
    s = BoardState(Settings(cache_folder=tmp_path), source=QuotingSource(), cache=CandleCache(tmp_path))
    assert s.signal_log is None


def test_api_log(board):
    board.signal_log.record(sig(), "live", first_seen=T0, quotes={"EURUSD": (1.0849, 1.0851)})
    with TestClient(create_app(board, auto_refresh=False, static_dir=None)) as c:
        body = c.get("/api/log").json()
        assert body["enabled"] and body["counts"] == {"live": 1, "backfill": 0, "imported": 0}
        row = body["rows"][0]
        assert (row["pair"], row["side"], row["bid"], row["source"]) == ("EURUSD", "BUY", 1.0849, "live")
        assert c.get("/api/log?pair=gbpusd").json()["rows"] == []
        assert c.get("/api/log?source=nonsense").status_code == 422


# --- OANDA quote -----------------------------------------------------------------

def test_oanda_quote():
    calls = []

    def getter(path, params):
        calls.append((path, params))
        return {"candles": [{"complete": False, "bid": {"c": "1.08495"}, "ask": {"c": "1.08507"},
                             "time": "2026-11-23T09:00:15Z"}]}

    assert OandaSource("t", getter=getter).quote("EURUSD") == (1.08495, 1.08507)
    path, params = calls[0]
    assert path == "/v3/instruments/EUR_USD/candles" and params["price"] == "BA" and params["count"] == 1


def test_oanda_quote_missing():
    assert OandaSource("t", getter=lambda p, q: {"candles": []}).quote("EURUSD") is None



def test_a_version_1_log_is_migrated_keeping_every_row(tmp_path):
    """Old logs could only hold live/backfill rows; opening one upgrades it and keeps everything."""
    path = tmp_path / "old.sqlite"
    with sqlite3.connect(path) as con:
        con.executescript(SCHEMA.replace("'live', 'backfill', 'imported'", "'live', 'backfill'").split("CREATE TABLE IF NOT EXISTS forming")[0])
        con.execute("PRAGMA user_version = 1")
    old = SignalLog.__new__(SignalLog)
    old.path = path
    from contextlib import closing
    with closing(old._connect()) as con, con:
        con.execute("INSERT INTO signals (strategy, pair, timeframe, candle_time, signal, direction, style, first_seen, "
                    "code_version, source) VALUES ('core','EURUSD','15m','2026-11-23T08:45:00+00:00','RSI oversold',1,"
                    "'reversal','2026-11-23T09:00:20+00:00','abc','live')")
    log = SignalLog(path)
    assert log.counts() == {"live": 1, "backfill": 0, "imported": 0}
    with sqlite3.connect(path) as con:
        assert con.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
    log.import_rows([{**log.export_rows()[0], "pair": "GBPUSD"}])
    assert log.counts()["imported"] == 1


def test_export_and_import_round_trip(tmp_path):
    a, b = SignalLog(tmp_path / "a.sqlite"), SignalLog(tmp_path / "b.sqlite")
    a.record(pd.concat([sig(), sig(pair="GBPUSD")]), "live", first_seen=T0, quotes={"EURUSD": (1.0849, 1.0851)})
    rows = a.export_rows()
    assert len(rows) == 2 and rows[0]["components"][0]["name"] == "RSI"
    json.dumps(rows)                                          # plain JSON
    b.record(sig(), "live", first_seen=T1)                    # b already has its own EURUSD signal
    result = b.import_rows(rows + [{"pair": "x"}])
    assert result == {"imported": 1, "skipped": 1, "invalid": 1}   # own row wins, junk refused
    assert b.counts() == {"live": 1, "backfill": 0, "imported": 1}
    assert b.count(source="live") == 1                         # imported rows never pad the live record
    got = b.read(source="imported").iloc[0]
    assert got.first_seen == pd.Timestamp(T0) and got.code_version == rows[1]["code_version"]


def test_forming_patterns_are_logged_once_when_first_seen(slog):
    item = {"pattern": "Double top (forming)", "pair": "EURUSD", "timeframe": "1h",
            "known_time": "2026-11-23T08:00:00+00:00", "side": -1, "level": 1.0812, "drawing": {"points": []}}
    assert slog.record_forming([item], first_seen=T0, quotes={"EURUSD": (1.0830, 1.0832)}) == 1
    assert slog.record_forming([item], first_seen=T1) == 0      # first sighting wins
    (row,) = slog.read_forming()
    assert row["first_seen"] == T0.isoformat() and row["bid"] == 1.0830 and row["level"] == 1.0812



def test_live_refresh_logs_forming_patterns_once(board):
    board.refresh(download=True)
    first = board.signal_log.read_forming(limit=None)
    assert board.last_forming == len(first)
    board.refresh(download=True)                    # same candles: nothing new
    assert board.last_forming == 0 and len(board.signal_log.read_forming(limit=None)) == len(first)
    for row in first:
        assert row["pattern"].endswith("(forming)") and row["first_seen"]


def test_api_forming(board):
    board.signal_log.record_forming([{"pattern": "Triple top (forming)", "pair": "EURUSD", "timeframe": "4h",
                                      "known_time": "2026-11-23T08:00:00+00:00", "side": -1, "level": 1.08,
                                      "drawing": None}], first_seen=T0)
    with TestClient(create_app(board, auto_refresh=False, static_dir=None)) as c:
        rows = c.get("/api/forming").json()["forming"]
    assert rows[0]["pattern"] == "Triple top (forming)" and rows[0]["side"] == -1
