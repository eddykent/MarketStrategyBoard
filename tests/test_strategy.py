import numpy as np
import pandas as pd
import pytest

from marketstrategyboard.engine.conditions import Condition
from marketstrategyboard.engine.indicators import ema, rsi
from marketstrategyboard.engine.resample import bar_close, complete_bars, resample
from marketstrategyboard.engine.signals import detect
from marketstrategyboard.engine.strategy import Filter, Strategy, Trigger, builtin
from marketstrategyboard.markets import timeframes_from
from tests.test_engine import candles_15m

TFS = timeframes_from("15m")


def pair_bars(seed=5, days=60, drift=0.0):
    base = candles_15m("2026-01-05", 4 * 24 * days, drift=drift, seed=seed)
    until = base.index[-1] + pd.Timedelta(minutes=15)
    return {tf: complete_bars(resample(base, tf, "15m"), tf, until) for tf in TFS}


def strategy(**kw) -> Strategy:
    d = {"id": "test", "triggers": [{"name": "RSI dip", "mirror_name": "RSI pop", "when": "RSI(14) crosses_below 30",
                                     "style": "reversal"}]}
    d.update(kw)
    return Strategy.from_dict(d)


# --- core is exactly the old detect() --------------------------------------------------------

@pytest.mark.parametrize("seed", [1, 2, 3])
def test_core_matches_detect_on_every_timeframe(seed):
    bars, core = pair_bars(seed), builtin("core")
    cols = ["time", "signal", "direction", "style", "detail", "close", "atr"]
    n = 0
    for tf in TFS:
        old = detect(bars[tf]).reset_index().sort_values(["time", "signal"], ignore_index=True)[cols]
        new = core.run(bars, tf, TFS).reset_index().sort_values(["time", "signal"], ignore_index=True)[cols]
        pd.testing.assert_frame_equal(old, new, check_dtype=False, obj=tf)
        n += len(old)
    assert n > 50


def test_core_file_round_trips():
    core = builtin("core")
    assert Strategy.from_dict(core.to_dict()) == core
    names = {v[0] for t in core.triggers for v in t.variants()}
    assert names == {"RSI oversold", "RSI overbought", "MACD bullish cross", "MACD bearish cross",
                     "Bollinger lower break", "Bollinger upper break"}


def test_signals_record_their_strategy_and_trigger():
    out = strategy().run(pair_bars(), "15m", TFS)
    assert set(out.strategy) == {"test"} and set(out.signal) == {"RSI dip", "RSI pop"}
    first = out[out.signal == "RSI dip"].iloc[0]
    assert first.direction == 1
    trig = first.components[0]
    assert trig == {"kind": "trigger", "name": "RSI dip", "condition": "RSI(14) crosses_below 30",
                    "timeframe": "15m", "left": trig["left"], "right": 30.0}
    assert trig["left"] < 30
    assert first.detail == f"RSI(14) crosses below 30 (RSI(14) = {trig['left']:.5g})"   # default wording


def test_mirror_can_be_turned_off():
    s = strategy(triggers=[{"name": "RSI dip", "when": "RSI(14) crosses_below 30", "style": "reversal",
                            "mirror": False}])
    assert set(s.run(pair_bars(), "15m", TFS).signal) == {"RSI dip"}


# --- filters --------------------------------------------------------------------------------------

def test_same_timeframe_filter_is_mirrored_for_sells():
    bars = pair_bars()
    plain = strategy().run(bars, "15m", TFS)
    out = strategy(filters=[{"when": "close above EMA(200)"}]).run(bars, "15m", TFS)
    assert 0 < len(out) < len(plain)
    assert out.index.isin(plain.index).all()
    e = ema(bars["15m"]["close"], 200).reindex(out.index)
    buys, sells = out.direction > 0, out.direction < 0
    assert (out.close[buys] > e[buys]).all() and (out.close[sells] < e[sells]).all()
    assert buys.any() and sells.any()
    f = out[sells].components.iloc[0][1]
    assert f["condition"] == "close below EMA(200)" and f["passed"] is True and f["timeframe"] == "15m"


def test_higher_timeframe_filter_uses_only_closed_bars():
    """A 15m signal checked against 4h RSI must use the 4h bar that had CLOSED by the 15m close."""
    bars = pair_bars(days=90)
    out = strategy(filters=[{"when": "RSI(14) below 50", "timeframe": "next2"}]).run(bars, "15m", TFS)
    assert not out.empty
    h4 = rsi(bars["4h"]["close"])
    h4_closes = bar_close(bars["4h"].index, "4h")
    for t, s in out.head(50).iterrows():
        f = s.components[1]
        assert f["timeframe"] == "4h" and f["passed"]
        signal_close = bar_close(pd.DatetimeIndex([t]), "15m")[0]
        latest_closed = h4[h4_closes <= signal_close].iloc[-1]
        assert f["left"] == pytest.approx(latest_closed)
        assert (latest_closed < 50) if s.direction > 0 else (latest_closed > 50)


def test_fixed_timeframe_filter():
    out = strategy(filters=[{"when": "close above SMA(20)", "timeframe": "D"}]).run(pair_bars(days=90), "1h", TFS)
    assert not out.empty and all(s[1]["timeframe"] == "D" for s in out.components)


def test_filter_on_a_missing_timeframe_blocks_the_signal():
    """'next' above weekly doesn't exist, so the filter can't pass."""
    s = strategy(filters=[{"when": "RSI(14) below 70", "timeframe": "next"}])
    assert s.run(pair_bars(days=400), "W", TFS).empty


def test_unmirrored_filter_applies_as_written_to_both_sides():
    out = strategy(filters=[{"when": "ATR(14) rising", "mirror": False}]).run(pair_bars(), "15m", TFS)
    assert {c[1]["condition"] for c in out.components} == {"ATR(14) rising"}


def test_timeframes_limit_where_a_strategy_runs():
    s = strategy(timeframes=["1h"])
    bars = pair_bars()
    assert s.run(bars, "15m", TFS).empty and not s.run(bars, "1h", TFS).empty


def test_never_looks_ahead():
    """Cutting off the future must not change any earlier signal, including higher-timeframe filters."""
    s = strategy(filters=[{"when": "RSI(14) below 60", "timeframe": "next"},
                          {"when": "close above SMA(20)", "timeframe": "D"}])
    base = candles_15m("2026-01-05", 4 * 24 * 90, seed=9)
    cut_at = base.index[4 * 24 * 60]

    def run(b):
        until = b.index[-1] + pd.Timedelta(minutes=15)
        bars = {tf: complete_bars(resample(b, tf, "15m"), tf, until) for tf in TFS}
        return s.run(bars, "15m", TFS)

    full, cut = run(base), run(base[base.index < cut_at])
    assert not cut.empty
    pd.testing.assert_frame_equal(full[full.index < cut_at - pd.Timedelta(minutes=15)],
                                  cut[cut.index < cut_at - pd.Timedelta(minutes=15)])


# --- validation ------------------------------------------------------------------------------------

@pytest.mark.parametrize("change, message", [
    ({"triggers": []}, "no triggers"),
    ({"triggers": [{"name": "x", "when": "RSI below 30", "style": "reversal"}]}, "mirror_name"),
    ({"triggers": [{"name": "x", "when": "RSI below 30", "style": "sideways", "mirror": False}]}, "style"),
    ({"triggers": [{"name": "x", "when": "RSI below 30", "style": "reversal", "side": "up", "mirror": False}]},
     "side"),
    ({"filters": [{"when": "RSI below 70", "timeframe": "2h"}]}, "Filter timeframe"),
    ({"filters": [{"when": "close above 1.1"}]}, "no opposite"),
    ({"triggers": [{"name": "x", "when": "RSI wobbles 30", "style": "reversal", "mirror": False}]}, "expected"),
])
def test_bad_strategies_are_rejected(change, message):
    with pytest.raises(ValueError, match=message):
        strategy(**change)


def test_a_price_level_trigger_must_not_be_mirrored():
    with pytest.raises(ValueError, match="no opposite"):
        strategy(triggers=[{"name": "x", "when": "close above 1.1", "style": "momentum", "mirror_name": "y"}])
