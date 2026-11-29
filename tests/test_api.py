import pandas as pd
import pytest
from fastapi.testclient import TestClient

from marketstrategyboard.api import BoardState, create_app
from marketstrategyboard.config import Settings
from marketstrategyboard.data import CandleCache
from tests.test_data import FakeSource
from tests.test_engine import all_pairs


@pytest.fixture()
def state(tmp_path):
    cache = CandleCache(tmp_path)
    for pair, df in all_pairs(periods=4 * 24 * 20, strong="GBP").items():
        cache.save(pair, df)
    s = BoardState(Settings(cache_folder=tmp_path), source=FakeSource(), cache=cache)
    s.refresh(download=False)
    return s


@pytest.fixture()
def client(state):
    with TestClient(create_app(state, auto_refresh=False, static_dir=None)) as c:
        yield c


def test_dashboard_is_served_and_api_still_wins(state, tmp_path):
    web = tmp_path / "static"
    web.mkdir()
    (web / "index.html").write_text("<h1>MarketStrategyBoard dashboard</h1>", encoding="utf-8")
    with TestClient(create_app(state, auto_refresh=False, static_dir=web)) as c:
        assert "MarketStrategyBoard dashboard" in c.get("/").text
        assert c.get("/api/status").json()["pairs_total"] == 28


def test_helpful_message_when_dashboard_not_built(client):
    assert "npm run build" in client.get("/").json()["message"]


def test_status(client):
    s = client.get("/api/status").json()
    assert s["pairs_loaded"] == 28 and s["pairs_total"] == 28
    assert s["timeframes"] == ["15m", "1h", "4h", "D", "W"]
    assert s["data_until"] is not None and s["refreshing"] is False


def test_strength(client):
    body = client.get("/api/strength").json()
    assert body["timeframes"] == ["15m", "1h", "4h", "D", "W"]
    assert len(body["rows"]) == 8
    assert body["rows"][0]["currency"] == "GBP"  # the steadily rising one, sorted first
    assert client.get("/api/strength?method=stoch").status_code == 200
    assert client.get("/api/strength?method=nonsense").status_code == 422


def test_signals(client):
    body = client.get("/api/signals?bars=5").json()
    assert body["count"] == len(body["signals"]) > 0
    first = body["signals"][0]
    for key in ("time", "close_time", "pair", "timeframe", "side", "verdict", "detail", "atr_pips", "score"):
        assert key in first
    scores = [s["score"] for s in body["signals"]]
    assert scores == sorted(scores, reverse=True)
    agreed = client.get("/api/signals?bars=5&agree=true").json()["signals"]
    assert agreed and all(s["verdict"] == "filters agree" for s in agreed)


def test_signals_json_has_no_nan(client):
    # Weekly signals have no higher timeframe: gap_htf must be null, not NaN (which breaks JSON).
    text = client.get("/api/signals?bars=50").text
    assert "NaN" not in text


def test_candles(client):
    body = client.get("/api/candles/eurusd?tf=4h&bars=10").json()
    assert body["pair"] == "EURUSD" and len(body["candles"]) == 10
    assert set(body["candles"][0]) == {"time", "open", "high", "low", "close", "volume"}
    assert client.get("/api/candles/USDEUR").status_code == 404
    assert client.get("/api/candles/EURUSD?tf=7m").status_code == 422


def test_refresh_downloads_and_recomputes(state):
    before = state.data_until
    state.source = FakeSource(now=before + pd.Timedelta(hours=2))
    state.refresh(download=True)
    assert state.data_until == before + pd.Timedelta(hours=2)
    assert state.last_error is None


def test_failed_download_keeps_serving_old_data(state):
    before = state.data_until
    state.source = FakeSource(now=before + pd.Timedelta(hours=2), fail_for={"EURUSD"})
    state.refresh(download=True)
    assert state.failed_pairs == ["EURUSD"] and "provider down" in state.last_error
    assert len(state.candles) == 28


def test_next_refresh_is_just_after_a_candle_close(state):
    at = state.next_refresh(pd.Timestamp("2026-11-23 10:05", tz="UTC"))
    assert at == pd.Timestamp("2026-11-23 10:15:20", tz="UTC")
    at = state.next_refresh(pd.Timestamp("2026-11-23 10:15:05", tz="UTC"))
    assert at == pd.Timestamp("2026-11-23 10:15:20", tz="UTC")



def test_condition_check(client):
    ok = client.get("/api/conditions/check", params={"text": "RSI(14) crosses_below 30"}).json()
    assert ok["ok"] and ok["describe"] == "RSI(14) crosses below 30" and "70" in ok["mirrored"]
    bad = client.get("/api/conditions/check", params={"text": "RSI(14) sideways 30"}).json()
    assert not bad["ok"] and bad["error"]
