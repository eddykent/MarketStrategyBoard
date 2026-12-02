"""The refresh's speed fixes (profiling, 1 Dec 2026): Kept #255 (news kept by kind, one connection, the percentile),
#256 (the shares' scan and forming list kept while their candles are unchanged), #258 (shares cut to history_days)
and unchanged share files not written again."""
import http.server
import threading

import numpy as np
import pandas as pd

from marketstrategyboard import board, news
from marketstrategyboard.board import scan_all
from marketstrategyboard.markets import register_stock
from marketstrategyboard.news import NewsClient
from marketstrategyboard.stocks import StockData, within_days

REAL_HTTP_GET = NewsClient._http_get        # captured before the offline fixture replaces it for each test


def _candles(seed=3):
    register_stock("ZZZ", "Test share", "USD")
    idx15 = pd.date_range("2024-01-01", periods=3000, freq="15min", tz="UTC")
    idxd = pd.date_range("2022-01-03", periods=700, freq="B", tz="UTC") + pd.Timedelta(hours=5)
    rng = np.random.default_rng(seed)

    def fr(idx, start, vol):
        c = start * np.exp(np.cumsum(rng.normal(0, vol, len(idx))))
        return pd.DataFrame({"open": c, "high": c * 1.01, "low": c * 0.99, "close": c, "volume": 1.0}, index=idx)
    return {"EURUSD": fr(idx15, 1.1, 0.0004), "ZZZ": fr(idxd, 10000, 0.02)}


def _count_scans(monkeypatch):
    calls = []
    real = board.scan

    def counted(c, b, *a, **k):
        calls.append(b)
        return real(c, b, *a, **k)
    monkeypatch.setattr(board, "scan", counted)
    return calls


def test_the_shares_scan_is_kept_until_their_candles_change(monkeypatch):
    candles = _candles()
    plain = scan_all(candles, recent_bars=None)
    calls = _count_scans(monkeypatch)
    keep: dict = {}
    first = scan_all(candles, recent_bars=None, keep=keep)
    second = scan_all(candles, recent_bars=None, keep=keep)
    assert calls == ["15m", "D", "15m"]                      # the board's own group every time, the shares once
    for got in (first, second):
        assert got.index.equals(plain.index) and got["score"].equals(plain["score"])
    moved = {**candles, "ZZZ": candles["ZZZ"].copy()}
    moved["ZZZ"].iloc[-1, moved["ZZZ"].columns.get_loc("close")] *= 1.05
    scan_all(moved, recent_bars=None, keep=keep)
    assert calls[-2:] == ["15m", "D"]                         # a changed candle: scanned again


def test_other_strategies_mean_a_new_scan(monkeypatch):
    from marketstrategyboard.engine.strategy import builtin
    candles = _candles()
    calls = _count_scans(monkeypatch)
    keep: dict = {}
    scan_all(candles, recent_bars=None, strategies=[builtin("core")], keep=keep)
    scan_all(candles, recent_bars=None, strategies=[builtin("core"), builtin("patterns")], keep=keep)
    assert calls.count("D") == 2


def test_the_shares_forming_list_is_kept_and_handed_out_as_copies(monkeypatch):
    candles = _candles(seed=5)
    calls = []
    real = board._forming_group

    def counted(group, b):
        calls.append(b)
        return real(group, b)
    monkeypatch.setattr(board, "_forming_group", counted)
    keep: dict = {}
    a = board.forming_now(candles, "15m", keep=keep)
    b = board.forming_now(candles, "15m", keep=keep)
    assert calls == ["15m", "D", "15m"] and a == b
    shares = [it for it in a if it["pair"] == "ZZZ"]
    if shares:
        shares[0]["first_seen"] = "changed by a caller"
        assert "first_seen" not in board.forming_now(candles, "15m", keep=keep)[len(a) - len(shares)]


def test_shares_keep_the_history_days_window():
    idx = pd.date_range("1999-11-01", "2026-11-30", freq="B", tz="UTC")
    df = pd.DataFrame({"close": np.arange(len(idx), dtype=float)}, index=idx)
    out = within_days({"AAPL": df, "NEW": df.iloc[-10:], "EMPTY": df.iloc[:0]}, 1826)
    assert out["AAPL"].index[0] >= idx[-1] - pd.Timedelta(days=1826) and out["AAPL"].index[-1] == idx[-1]
    assert len(out["NEW"]) == 10 and out["EMPTY"].empty


def test_slow_kinds_are_kept_for_hours_and_fast_ones_for_minutes(monkeypatch):
    asked = []

    def get(path, params):
        asked.append(path)
        if path == "/api/short-interest":
            return {"reports": [{"available_at": "2026-11-20T00:00:00Z", "days_to_cover": 2.0, "change_pct": 5.0}]}
        return {"findings": []}
    clock = [1000.0]
    monkeypatch.setattr(news.time, "monotonic", lambda: clock[0])
    nc = NewsClient(getter=get)
    nc.short_interest("AAPL")
    nc.stories("EURUSD")
    clock[0] += 20 * 60                                    # the next refresh, 15-20 minutes later
    nc.short_interest("AAPL")
    nc.stories("EURUSD")
    assert asked.count("/api/short-interest") == 1 and asked.count("/api/sentiment") == 2
    clock[0] += 13 * 3600
    nc.short_interest("AAPL")
    assert asked.count("/api/short-interest") == 2


def test_the_percentile_is_worked_out_once_per_answer():
    pts = [{"date": str(d.date()), "value": float(v), "available_at": f"{d.date()}T12:00:00Z"}
           for d, v in zip(pd.date_range("2024-01-01", periods=400), np.sin(np.arange(400) / 9.0))]

    def get(path, params):
        return {"points": pts}
    nc = NewsClient(getter=get)
    a = nc.percentile("VIX")
    assert a is nc.percentile("VIX") and len(a) > 300 and a.between(0, 100).all()
    # the same numbers as the original window function
    s = pd.Series([p["value"] for p in pts], index=pd.DatetimeIndex(pd.to_datetime([p["date"] for p in pts], utc=True)))
    slow = s.rolling("365D", min_periods=40).apply(lambda w: 100.0 * (w <= w[-1]).mean(), raw=True).dropna().round(1)
    assert np.array_equal(a.to_numpy(), slow.to_numpy())


class _Server(http.server.ThreadingHTTPServer):
    daemon_threads = True


def _serve(close_each: bool):
    connections = []

    class Handler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def setup(self):
            connections.append(1)
            super().setup()

        def do_GET(self):  # noqa: N802
            body = b'{"ok": true, "path": "%s"}' % self.path.split("?")[0].encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            if close_each:
                self.send_header("Connection", "close")
                self.close_connection = True
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass
    srv = _Server(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, connections


def test_one_connection_is_kept_open_and_a_closed_one_replaced(monkeypatch):
    monkeypatch.setattr(NewsClient, "_http_get", REAL_HTTP_GET)
    for close_each, expect in ((False, 1), (True, 3)):
        srv, connections = _serve(close_each)
        try:
            nc = NewsClient(url=f"http://127.0.0.1:{srv.server_address[1]}")
            got = [nc._http_get("/api/x", {"a": 1}) for _ in range(3)]
            assert all(g == {"ok": True, "path": "/api/x"} for g in got)
            assert len(connections) == expect
        finally:
            srv.shutdown()
            srv.server_close()


def test_nothing_listening_is_reported_as_unreachable(monkeypatch):
    import socket
    monkeypatch.setattr(NewsClient, "_http_get", REAL_HTTP_GET)
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()                                             # a port with nothing listening on it
    nc = NewsClient(url=f"http://127.0.0.1:{port}", timeout=5)
    nc.stories("EURUSD")
    assert nc.last_error and "not reachable" in nc.last_error


def test_unchanged_share_files_are_not_written_again(tmp_path):
    rows = []
    px = 100.0
    for d in pd.bdate_range("2026-10-01", "2026-11-27"):
        px *= 1.01
        rows.append({"day": str(d.date()), "open": px - 1, "high": px + 2, "low": px - 2, "close": px, "volume": 10,
                     "bid_close": px - 0.1, "ask_close": px + 0.1,
                     "available_at": (d + pd.Timedelta(days=1)).strftime("%Y-%m-%dT05:00:00Z")})

    def get(path, params):
        if path == "/api/stocks":
            return {"stocks": [{"id": "AAPL", "name": "Apple", "exchange": "Nasdaq"}]}
        if path == "/api/stock-candles" and not params.get("ticker"):
            return {"stocks": [{"ticker": "AAPL", "epic": "UA.D.AAPL.DAILY.IP"}]}
        return {"candles": rows}
    sd = StockData(tmp_path)
    sd.update(get, now=pd.Timestamp("2026-11-30T12:00:00Z"))
    f = sd.path("AAPL")
    before = f.stat().st_mtime_ns
    import time as _t
    _t.sleep(0.05)
    rep = sd.update(get, now=pd.Timestamp("2026-11-30T12:15:00Z"))
    assert "error" not in rep["AAPL"] and f.stat().st_mtime_ns == before
    rows.append({**rows[-1], "day": "2026-11-30", "available_at": "2026-12-01T05:00:00Z"})
    sd.update(get, now=pd.Timestamp("2026-12-01T12:00:00Z"))
    assert f.stat().st_mtime_ns != before
