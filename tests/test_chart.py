import pandas as pd
import pytest
from fastapi.testclient import TestClient

from marketstrategyboard.api import create_app
from marketstrategyboard.chart import chart_data, panel_of
from marketstrategyboard.engine.indicators import ema, rsi
from marketstrategyboard.engine.registry import Ref
from marketstrategyboard.engine.resample import resample
from marketstrategyboard.engine.strategy import builtin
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
    # Every line of each indicator used (for context); no 'close'/'high': the candles show those.
    assert refs == {"RSI(14)": "RSI(14)", "Bollinger(20,2).lower": "price", "Bollinger(20,2).mid": "price",
                    "Bollinger(20,2).upper": "price", "MACD(12,26,9).line": "MACD(12,26,9)",
                    "MACD(12,26,9).signal": "MACD(12,26,9)", "MACD(12,26,9).hist": "MACD(12,26,9)", "EMA(50)": "price"}
    bold = {s["ref"] for s in d["series"] if s["emphasis"]}
    assert bold == {"RSI(14)", "Bollinger(20,2).lower", "Bollinger(20,2).upper", "MACD(12,26,9).hist", "EMA(50)"}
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


def test_api_chart_history_draws_from_everything_kept(state):  # noqa: F811
    """history=true (11 Dec 2026, for MarketRobotBoard's breakout robot): the whole kept history, not the board's
    window; without it, nothing changes."""
    full = state.candles["EURUSD"]
    state.history_candles = {**state.candles}
    state.candles = {**state.candles, "EURUSD": full.iloc[len(full) // 2:]}       # the board keeps the newer half
    with TestClient(create_app(state, auto_refresh=False, static_dir=None)) as c:
        q = {"tf": "1h", "bars": 3000}
        board = c.get("/api/chart/EURUSD", params=q).json()["candles"]["time"]
        whole = c.get("/api/chart/EURUSD", params={**q, "history": "true"}).json()["candles"]["time"]
        assert pd.Timestamp(whole[0]) < pd.Timestamp(board[0]) and whole[-1] == board[-1]
        assert len(whole) > len(board)


# --- filter rows (the strip under the chart) ---------------------------------------------------

def _strength():
    from marketstrategyboard.board import strength_by_timeframe
    from tests.test_engine import all_pairs
    pairs = all_pairs(periods=4 * 24 * 20, strong="GBP")
    return pairs, strength_by_timeframe(pairs)


def test_filter_rows_strength_matches_the_gap_sign():
    from marketstrategyboard.engine.signals import strength_gap
    pairs, strength = _strength()
    for side in (1, -1):
        d = chart_data(pairs["GBPUSD"], "GBPUSD", "15m", bars=100, side=side, strength=strength)
        own, htf = d["filters"]
        assert own["timeframe"] == "15m" and htf["timeframe"] == "1h"
        gap = strength_gap(strength["15m"], "GBPUSD").reindex(pd.DatetimeIndex(d["candles"]["time"]))
        expected = [None if pd.isna(g) or g == 0 else (g > 0) == (side > 0) for g in gap]
        assert own["passed"] == expected
    assert sum(own["passed"]) < sum(chart_data(pairs["GBPUSD"], "GBPUSD", "15m", bars=100, side=1,
                                               strength=strength)["filters"][0]["passed"])  # GBP rising: buys agree more


def test_filter_rows_include_the_strategys_filters_mirrored_for_sells():
    from marketstrategyboard.engine.strategy import Strategy
    strat = Strategy.from_dict({"id": "t", "triggers": [{"name": "a", "mirror_name": "b", "style": "reversal",
                                                          "when": "RSI(14) crosses_below 30"}],
                                "filters": [{"when": "close above EMA(50)"}, {"when": "RSI(14) below 70",
                                                                               "timeframe": "next"}]})
    buy = chart_data(BASE, "EURUSD", "15m", bars=100, side=1, filter_strategy=strat)["filters"]
    sell = chart_data(BASE, "EURUSD", "15m", bars=100, side=-1, filter_strategy=strat)["filters"]
    assert [(f["label"], f["timeframe"]) for f in buy] == [("close above EMA(50)", "15m"), ("RSI(14) below 70", "1h")]
    assert [f["label"] for f in sell] == ["close below EMA(50)", "RSI(14) above 30"]
    # Same timeframe: exactly the condition on each candle.
    h = resample(BASE, "15m", "15m")
    times = pd.DatetimeIndex(chart_data(BASE, "EURUSD", "15m", bars=100)["candles"]["time"])
    assert buy[0]["passed"] == (h["close"] > ema(h["close"], 50)).reindex(times).tolist()
    assert all(a != b for a, b in zip(buy[0]["passed"], sell[0]["passed"]))  # close is either above or below


def test_no_side_means_no_filter_rows():
    assert chart_data(BASE, "EURUSD", "1h", bars=50)["filters"] == []


def test_api_chart_filters_and_strategy_ids(state):  # noqa: F811
    with TestClient(create_app(state, auto_refresh=False, static_dir=None)) as c:
        body = c.get("/api/chart/GBPUSD", params={"tf": "15m", "bars": 50, "side": "BUY"}).json()
        assert [f["timeframe"] for f in body["filters"]] == ["15m", "1h"]
        assert len(body["filters"][0]["passed"]) == 50
        assert c.get("/api/chart/GBPUSD", params={"strategy": "../../settings"}).status_code == 404
        assert c.get("/api/chart/GBPUSD", params={"strategy": "nope"}).status_code == 404
        assert c.get("/api/chart/GBPUSD", params={"side": "UP"}).status_code == 422


# --- the pair chart: plain references, no signal -------------------------------------------------

def test_refs_draw_plain_indicators():
    d = chart_data(BASE, "EURUSD", "1h", bars=60, refs=["EMA(50)", "RSI(14)", "close", "MACD(12,26,9).hist"])
    assert {(s["ref"], s["panel"]) for s in d["series"]} == {
        ("EMA(50)", "price"), ("RSI(14)", "RSI(14)"), ("MACD(12,26,9).hist", "MACD(12,26,9)")}
    assert all(p["levels"] == [] for p in d["panels"])      # no conditions, so no levels to draw
    assert d["filters"] == []


def test_refs_and_conditions_share_series():
    d = chart_data(BASE, "EURUSD", "1h", bars=60, refs=["RSI(14)"], conditions=["RSI(14) below 30"])
    assert [s["ref"] for s in d["series"]] == ["RSI(14)"]


def test_bad_ref_is_a_clear_error():
    with pytest.raises(ValueError, match="Unknown indicator"):
        chart_data(BASE, "EURUSD", "1h", refs=["Wobble(3)"])


def test_api_pairs_and_refs(state):  # noqa: F811
    with TestClient(create_app(state, auto_refresh=False, static_dir=None)) as c:
        assert len(c.get("/api/status").json()["pairs"]) == 28
        r = c.get("/api/chart/EURUSD", params={"tf": "4h", "bars": 30, "refs": ["EMA(20)", "CCI(20)"]})
        assert {s["ref"] for s in r.json()["series"]} == {"EMA(20)", "CCI(20)"}
        bad = c.get("/api/chart/EURUSD", params={"refs": "Wobble(3)"})
        assert bad.status_code == 422 and "Unknown indicator" in bad.json()["detail"]


def test_api_indicators_lists_the_registry(state):  # noqa: F811
    from marketstrategyboard.engine.registry import INDICATORS
    with TestClient(create_app(state, auto_refresh=False, static_dir=None)) as c:
        items = {i["name"]: i for i in c.get("/api/indicators").json()["indicators"]}
    assert set(items) == {spec.name for spec in INDICATORS.values()}
    assert items["Bollinger"]["params"] == {"n": 20, "k": 2.0}
    assert items["Bollinger"]["outputs"] == ["lower", "mid", "upper"] and items["Bollinger"]["pattern"] is False
    assert items["DoubleExtreme"]["pattern"] is True and items["RSI"]["bounds"] == [0, 100]
    # our private Kept numbers never reach the page (UI review 2026-12-01)
    assert not [n for n, i in items.items() if "Kept" in i["description"]]
    assert items["Earnings"]["description"].startswith("Shares only: the latest earnings report")


def test_zones_shade_where_a_condition_holds():
    from marketstrategyboard.engine.indicators import ema
    d = chart_data(BASE, "EURUSD", "1h", bars=80, zones=["close above EMA(20)", "RSI(14) below 50 @ D"])
    same, daily = d["zones"]
    assert (same["label"], same["timeframe"]) == ("close above EMA(20)", "1h")
    assert daily["timeframe"] == "D" and len(daily["passed"]) == 80
    h1 = resample(BASE, "1h", "15m")
    times = pd.DatetimeIndex(d["candles"]["time"])
    assert same["passed"] == (h1["close"] > ema(h1["close"], 20)).reindex(times).tolist()


def test_bad_zone_is_a_clear_error():
    with pytest.raises(ValueError):
        chart_data(BASE, "EURUSD", "1h", zones=["RSI wobbles 3"])


def test_divergences_are_drawn_as_lines_with_their_oscillator_panel():
    d = chart_data(BASE, "EURUSD", "1h", bars=300, conditions=["RSIDiv.bull above 0", "MACDHistDiv.hidden_bear above 0"])
    divs = d["patterns"]
    assert divs and all(len(p["points"]) == 2 and "divergence" in p["name"] for p in divs)
    assert {p["side"] for p in divs} <= {1, -1}
    names = {p["name"] for p in divs}
    assert any(n.startswith("Bullish RSI") or n.startswith("Bearish RSI") for n in names)
    panels = [p["id"] for p in d["panels"]]
    assert "RSI(14)" in panels and "MACD(12,26,9)" in panels                    # the oscillators are shown too
    assert not any(s["ref"].startswith(("RSIDiv", "MACDHistDiv")) for s in d["series"])   # not as 0/1 lines
    for p in divs:                                    # the line joins two real swings, in time order
        (t0, _), (t1, _) = p["points"]
        assert t0 < t1 <= p["fired"]


def test_a_signals_chart_keeps_its_held_divergence():
    from marketstrategyboard.engine.registry import Evaluator
    from marketstrategyboard.engine.conditions import Condition
    bars = resample(BASE, "1h")
    held = Condition.parse("RSIDiv(14,5,60,6).bull above 0").evaluate(Evaluator(bars))
    later = [t for t, on, prev in zip(held.index[1:], held.iloc[1:], held.iloc[:-1]) if on and prev]
    assert later                                      # a candle where the divergence is held on, not new
    d = chart_data(BASE, "EURUSD", "1h", bars=300, end=later[-1], conditions=["RSIDiv(14,5,60,6).bull above 0"],
                   focus=later[-1])
    assert len(d["patterns"]) == 1 and pd.Timestamp(d["patterns"][0]["fired"]) < later[-1]


def test_pattern_size_widens_the_patterns_drawn():
    """Kept #90: 'Pattern size' sets the swing order of the patterns chosen on the pair chart."""
    refs = ["DoubleExtreme(3,0.5,1.5).top", "DoubleExtreme(3,0.5,1.5).bottom"]
    small = chart_data(BASE, "EURUSD", "15m", bars=2000, refs=refs)
    wide = chart_data(BASE, "EURUSD", "15m", bars=2000, refs=refs, pattern_order=12)

    def span(d):
        return [pd.Timestamp(p["points"][-1][0]) - pd.Timestamp(p["points"][0][0]) for p in d["patterns"]]

    assert small["patterns"], "expected some patterns on 2000 candles"
    if wide["patterns"]:
        assert min(span(wide)) >= pd.Timedelta(minutes=15 * 12)
        assert sum(span(wide), pd.Timedelta(0)) / len(span(wide)) > sum(span(small), pd.Timedelta(0)) / len(span(small))
    assert len(wide["patterns"]) <= len(small["patterns"])


def test_bid_and_ask_candles_come_with_the_chart_when_the_source_has_them():
    """Kept #203: the chart's Mid / Bid / Ask switch. Resampled bid/ask keep their own highs and lows."""
    with_quotes = BASE.assign(**{f"{s}_{c}": BASE[c] + d for s, d in (("bid", -1e-4), ("ask", 1e-4))
                                 for c in ("open", "high", "low", "close")})
    d = chart_data(with_quotes, "EURUSD", "1h", bars=20)
    c = d["candles"]
    assert set(c["bid"]) == {"open", "high", "low", "close"} and len(c["ask"]["close"]) == 20
    assert c["ask"]["close"][-1] == pytest.approx(c["close"][-1] + 1e-4)
    assert "bid" not in chart_data(BASE, "EURUSD", "1h", bars=20)["candles"]     # no quotes: mid only
