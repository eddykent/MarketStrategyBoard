import pandas as pd
import pytest
from fastapi.testclient import TestClient

from fxboard.api import create_app
from fxboard.chart import chart_data, panel_of
from fxboard.engine.indicators import ema, rsi
from fxboard.engine.registry import Ref
from fxboard.engine.resample import resample
from fxboard.engine.strategy import builtin
from tests.test_api import state  # noqa: F401  (fixture)
from tests.test_engine import candles_15m

BASE = candles_15m("2026-01-05", 4 * 24 * 40, seed=3)
CONDS = ["RSI(14) crosses_below 30", "close crosses_below Bollinger(20,2).lower",
         "MACD(12,26,9).hist crosses_above 0", "close above EMA(50)", "high crosses_above Bollinger(20,2).upper[1]"]


def test_panels():
    assert panel_of(Ref.parse("EMA(50)")) == "price"
    assert panel_of(Ref.parse("Bollinger.lower")) == "price"
    assert panel_of(Ref.parse("RSI(7)")) == "RSI(7)"
    assert panel_of(Ref.parse("MACD.hist")) == panel_of(Ref.parse("MACD.signal")) == "MACD(12,26,9)"


def test_chart_draws_what_the_conditions_use():
    d = chart_data(BASE, "EURUSD", "1h", bars=200, conditions=CONDS)
    assert len(d["candles"]["time"]) == 200 and d["step_minutes"] == 60
    refs = {s["ref"]: s["panel"] for s in d["series"]}
    assert refs == {"RSI(14)": "RSI(14)", "Bollinger(20,2).lower": "price", "Bollinger(20,2).upper": "price",
                    "MACD(12,26,9).hist": "MACD(12,26,9)", "EMA(50)": "price"}   # no 'close'/'high': candles show them
    panels = {p["id"]: p for p in d["panels"]}
    assert list(panels) == ["price", "MACD(12,26,9)", "RSI(14)"]
    assert panels["RSI(14)"]["levels"] == [30, 50] and panels["RSI(14)"]["bounds"] == [0, 100]
    assert panels["MACD(12,26,9)"]["levels"] == [0]


def test_values_match_the_indicators_and_are_warmed_up():
    """Indicators are computed on the full history, so even the first candle on screen has a value."""
    d = chart_data(BASE, "EURUSD", "1h", bars=200, conditions=["close above EMA(50)", "RSI(14) below 30"])
    h1 = resample(BASE, "1h", "15m")
    times = pd.DatetimeIndex(d["candles"]["time"])
    by_ref = {s["ref"]: s["values"] for s in d["series"]}
    assert by_ref["EMA(50)"] == pytest.approx(ema(h1["close"], 50).reindex(times).round(6).tolist())
    assert by_ref["RSI(14)"] == pytest.approx(rsi(h1["close"]).reindex(times).round(6).tolist())
    assert None not in by_ref["EMA(50)"]


def test_end_picks_the_window():
    end = BASE.index[4 * 24 * 20]
    d = chart_data(BASE, "EURUSD", "1h", bars=50, end=end)
    assert pd.Timestamp(d["candles"]["time"][-1]) <= end and len(d["candles"]["time"]) == 50


def test_markers_are_the_strategys_signals_in_the_window():
    d = chart_data(BASE, "EURUSD", "1h", bars=300, strategies=[builtin("core")])
    times = pd.DatetimeIndex(d["candles"]["time"])
    assert d["signals"]
    for m in d["signals"]:
        t = pd.Timestamp(m["time"])
        assert times[0] <= t <= times[-1] and m["strategy"] == "core"
        i = times.get_loc(t)
        expected = d["candles"]["low"][i] if m["side"] == "BUY" else d["candles"]["high"][i]
        assert m["price"] == expected      # buys drawn under the candle, sells over it


def test_bad_timeframe():
    with pytest.raises(ValueError, match="isn't available"):
        chart_data(BASE, "EURUSD", "2h")


def test_api_chart(state):  # noqa: F811
    with TestClient(create_app(state, auto_refresh=False, static_dir=None)) as c:
        r = c.get("/api/chart/eurusd", params={"tf": "1h", "bars": 100,
                                              "conditions": ["RSI(14) crosses_below 30", "close above EMA(50)"]})
        assert r.status_code == 200
        body = r.json()
        assert body["pair"] == "EURUSD" and len(body["candles"]["close"]) == 100
        assert {s["ref"] for s in body["series"]} == {"RSI(14)", "EMA(50)"}
        assert c.get("/api/chart/EURUSD", params={"conditions": "RSI(14) wobbles 3"}).status_code == 422
        assert c.get("/api/chart/EURUSD", params={"tf": "2h"}).status_code == 422
        assert c.get("/api/chart/XXXYYY").status_code == 404
