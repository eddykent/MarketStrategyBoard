import numpy as np
import pandas as pd
import pytest

from marketstrategyboard.engine.conditions import OPS, Condition
from marketstrategyboard.engine.indicators import bollinger, macd, rsi
from marketstrategyboard.engine.registry import INDICATORS, Evaluator, Ref, get_indicator
from marketstrategyboard.engine.signals import _crossed_above, _crossed_below
from tests.test_engine import candles_15m


def candles(seed=1, periods=600):
    return candles_15m("2026-01-05", periods, seed=seed)


def series(*values):
    """A tiny 'close' history to test the vocabulary on by hand."""
    s = pd.Series(values, dtype=float)
    return Evaluator({"close": s, "high": s, "low": s, "open": s})


def hits(cond: str, ev) -> list[int]:
    return list(np.flatnonzero(Condition.parse(cond).evaluate(ev)))


# --- registry -------------------------------------------------------------------------------

@pytest.mark.parametrize("name", list(INDICATORS))
def test_every_indicator_computes_its_named_outputs(name):
    spec = INDICATORS[name]
    c = candles()
    if name in ("PIVOTSW", "PIVOTSM"):                               # need a whole previous week / month
        c = candles(periods=4 * 24 * 70)
    if name in ("SEASONAL", "SEASONALVOL", "CALENDAR"):              # learned from the pair's past: years of it
        c = candles_15m("2023-06-05", 4 * 24 * 920, seed=1)
    if any(f.startswith(("bid_", "ask_")) for f in spec.inputs):     # needs bid/ask prices: give it some
        c = c.assign(**{f"{side}_{p}": c[p] + sign * 1e-4 for side, sign in (("bid", -1), ("ask", 1))
                        for p in ("open", "high", "low", "close")})
    if "news_mood" in spec.inputs:                                   # news comes from Market Mood Board
        c = c.assign(news_mood=0.1)
    if "news_event_to" in spec.inputs:                               # ...and so does the calendar
        c = c.assign(news_event_to=90.0, news_event_since=300.0)
    if "news_cot" in spec.inputs:                                    # ...and COT positioning
        c = c.assign(news_cot=-40.0)
    if "news_rate_diff" in spec.inputs:                              # ...and policy rates
        c = c.assign(news_rate_diff=1.5)
    if "news_volume" in spec.inputs:                                 # ...and news flow
        c = c.assign(news_volume=1.4)
    if "news_risk" in spec.inputs:                                   # ...and the risk gauge
        c = c.assign(news_risk=0.3)
    if "news_consensus" in spec.inputs:                              # ...and news clusters
        c = c.assign(news_consensus=0.7, news_stories=4.0)
    if "ext_index" in spec.inputs:                                   # ...and a share's index (Kept #154)
        c = c.assign(ext_index=np.log(c["close"]) * 0.9)
    if "ext_commodity" in spec.inputs:                               # ...and commodity prices
        c = c.assign(ext_commodity=np.log(c["close"]))
    if "book_retail" in spec.inputs:                                 # ...and OANDA's books
        c = c.assign(book_retail=20.0, book_orders=-5.0)
    if "news_attention" in spec.inputs:                              # ...and attention (Kept #126)
        c = c.assign(news_attention=1.3, news_wiki=0.9)
    if "news_vix" in spec.inputs:                                    # ...and research data (Kept #127)
        c = c.assign(news_vix=85.0, news_credit=60.0, news_stress=40.0, news_gpr=10.0, news_epu=95.0)
    if "news_curve" in spec.inputs:
        c = c.assign(news_curve=0.25)
    if "news_yield_diff" in spec.inputs:
        c = c.assign(news_yield_diff=-0.4)
    if "news_cb_move" in spec.inputs:                                # ...and central bank decisions (Kept #146)
        c = c.assign(news_cb_move=2.5, news_cb_change=0.25)
    if "news_cb_days" in spec.inputs:
        c = c.assign(news_cb_days=3.0)
    if "news_eps_surprise" in spec.inputs:                           # ...and shares' earnings (Kept #145)
        c = c.assign(news_eps_surprise=8.0, news_eps_move=2.2)
    if "news_eps_days" in spec.inputs:
        c = c.assign(news_eps_days=4.0)
    if "news_us_z" in spec.inputs:                                   # ...and US data surprises (Kept #149)
        c = c.assign(news_us_z=1.5, news_us_move=2.0)
    if "news_us_days" in spec.inputs:
        c = c.assign(news_us_days=0.2)
    if "news_cli_diff" in spec.inputs:                               # ...and OECD leading indicators (Kept #59)
        c = c.assign(news_cli_diff=1.2)
    if "news_si_days" in spec.inputs:                                # ...and short interest (Kept #101)
        c = c.assign(news_si_days=4.0)
    if "news_si_change" in spec.inputs:
        c = c.assign(news_si_change=-12.0)
    if "news_eps_rev" in spec.inputs:                                # ...and analysts' revisions (Kept #155)
        c = c.assign(news_eps_rev=3.0)
    if "news_crowd_ig" in spec.inputs:                               # ...and retail crowd (IG, Myfxbook)
        c = c.assign(news_crowd_ig=22.0, news_crowd_myfxbook=-4.0)
    out = spec.compute(c, tuple(spec.params.values()))
    assert list(out) == list(spec.outputs)
    for s in out.values():
        assert isinstance(s, pd.Series) and s.index.equals(c.index)
    if name in ("SR", "SRZONE"):                                     # at a new high there is no resistance above
        sides = list(out.values())
        assert (sides[0].iloc[-50:].notna() | sides[1].iloc[-50:].notna()).all()
        return
    for s in out.values():
        assert s.iloc[-50:].notna().all()


@pytest.mark.parametrize("name", list(INDICATORS))
def test_bounded_indicators_stay_in_bounds(name):
    spec = INDICATORS[name]
    if spec.bounds is None:
        return
    lo, hi = spec.bounds
    for s in spec.compute(candles(), tuple(spec.params.values())).values():
        assert ((s.dropna() >= lo) & (s.dropna() <= hi)).all()


def test_unknown_indicator_lists_the_known_ones():
    with pytest.raises(ValueError, match="Known: SMA, EMA"):
        get_indicator("Wobble")


# --- references ---------------------------------------------------------------------------------

@pytest.mark.parametrize("text, canonical", [
    ("close", "close"),
    ("HIGH", "high"),
    ("low[1]", "low[1]"),
    ("RSI", "RSI(14)"),                              # default parameters
    ("rsi(7)", "RSI(7)"),                            # names aren't case sensitive
    ("EMA(200)[1]", "EMA(200)[1]"),
    ("MACD.hist", "MACD(12,26,9).hist"),
    ("MACD(5, 35, 5).signal", "MACD(5,35,5).signal"),
    ("Bollinger(20, k=2.5).upper", "Bollinger(20,2.5).upper"),  # keyword parameters
    ("Aroon(14).down", "Aroon(14).down"),
])
def test_ref_parse_and_print(text, canonical):
    ref = Ref.parse(text)
    assert str(ref) == canonical
    assert Ref.parse(str(ref)) == ref               # round trip


@pytest.mark.parametrize("text, message", [
    ("MACD", "several outputs"),
    ("MACD.wiggle", "has outputs"),
    ("RSI(14, 3)", "has parameters"),
    ("close(5)", "price field"),
    ("RSI(", "Can't read"),
    ("Wobble(3)", "Unknown indicator"),
])
def test_ref_errors_are_helpful(text, message):
    with pytest.raises(ValueError, match=message):
        Ref.parse(text)


def test_evaluator_computes_each_indicator_once():
    ev = Evaluator(candles())
    line, sig = ev("MACD.line"), ev("MACD.signal")
    ev("MACD(12,26,9).hist")
    assert len(ev._cache) == 1
    pd.testing.assert_series_equal(line - sig, ev("MACD.hist"))


def test_evaluator_shift_is_the_previous_candle():
    ev = Evaluator(candles())
    pd.testing.assert_series_equal(ev("EMA(20)[1]"), ev("EMA(20)").shift(1))


def test_evaluator_works_on_a_panel_of_pairs():
    """All pairs at once (one column each) gives the same answer as one by one."""
    pairs = {"EURUSD": candles(1), "GBPUSD": candles(2)}
    panel = {f: pd.DataFrame({p: df[f] for p, df in pairs.items()}) for f in ("open", "high", "low", "close")}
    cond = Condition.parse("close crosses_below Bollinger.lower")
    together = cond.evaluate(Evaluator(panel))
    for p, df in pairs.items():
        pd.testing.assert_series_equal(together[p], cond.evaluate(Evaluator(df)), check_names=False)


# --- the vocabulary, by hand ---------------------------------------------------------------------

def test_above_and_below_are_strict():
    ev = series(1, 2, 3, 2, 1)
    assert hits("close above 2", ev) == [2]
    assert hits("close below 2", ev) == [0, 4]


def test_crosses_fire_once_on_the_crossing_candle():
    ev = series(1, 2, 3, 3, 2, 1)
    assert hits("close crosses_above 2", ev) == [2]    # touching 2 isn't crossing; going through it is
    assert hits("close crosses_below 2", ev) == [5]


def test_touch_and_bounce_is_not_a_cross():
    assert hits("close crosses_above 2", series(1, 2, 1, 2, 1)) == []


def test_rising_and_falling():
    ev = series(1, 2, 2, 3, 1)
    assert hits("close rising", ev) == [1, 3]
    assert hits("close falling", ev) == [4]
    assert hits("close rising 2", ev) == [2, 3]        # compared with 2 candles ago


def test_missing_history_is_false_not_nan():
    out = Condition.parse("RSI(14) below 101").evaluate(Evaluator(candles()))
    assert out.dtype == bool
    assert not out.iloc[:13].any() and out.iloc[20:].all()


# --- reproduces today's hand-written rules (the groundwork for rebuilding `core`) -----------------

def test_matches_detect_rules_exactly():
    c = candles(seed=7, periods=3000)
    ev = Evaluator(c)
    close = c["close"]
    r = rsi(close)
    _, _, hist = macd(close)
    lo, _, hi = bollinger(close)
    expected = {
        "RSI(14) crosses_below 30": _crossed_below(r, 30),
        "RSI(14) crosses_above 70": _crossed_above(r, 70),
        "MACD.hist crosses_above 0": _crossed_above(hist, 0),
        "MACD.hist crosses_below 0": _crossed_below(hist, 0),
        "close crosses_below Bollinger.lower": (close < lo) & (close.shift(1) >= lo.shift(1)),
        "close crosses_above Bollinger.upper": (close > hi) & (close.shift(1) <= hi.shift(1)),
    }
    for text, mask in expected.items():
        got = Condition.parse(text).evaluate(ev)
        assert got.any(), text
        pd.testing.assert_series_equal(got, mask.fillna(False).astype(bool), check_names=False, obj=text)


def test_the_sell_rules_are_the_mirrors_of_the_buy_rules():
    """detect()'s six rules are really three ideas, each written for buys and for sells."""
    pairs = [("RSI(14) crosses_below 30", "RSI(14) crosses_above 70"),
             ("MACD(12,26,9).hist crosses_above 0", "MACD(12,26,9).hist crosses_below 0"),
             ("close crosses_below Bollinger(20,2).lower", "close crosses_above Bollinger(20,2).upper")]
    for buy, sell in pairs:
        assert str(Condition.parse(buy).mirrored()) == sell


# --- mirroring ------------------------------------------------------------------------------------

@pytest.mark.parametrize("rule, mirror", [
    ("RSI(14) below 30", "RSI(14) above 70"),
    ("RSI(14) above 50", "RSI(14) below 50"),
    ("Stochastic(14,3) crosses_above 20", "Stochastic(14,3) crosses_below 80"),
    ("MACD(12,26,9).line crosses_above MACD(12,26,9).signal", "MACD(12,26,9).line crosses_below MACD(12,26,9).signal"),
    ("close above EMA(200)", "close below EMA(200)"),
    ("EMA(50) rising 3", "EMA(50) falling 3"),
    ("high crosses_above Bollinger(20,2).upper[1]", "low crosses_below Bollinger(20,2).lower[1]"),
    ("Aroon(25).up above 70", "Aroon(25).down above 70"),
    ("Aroon(25).up crosses_above Aroon(25).down", "Aroon(25).down crosses_above Aroon(25).up"),
    ("ATR(14) rising 3", "ATR(14) rising 3"),
])
def test_mirror(rule, mirror):
    cond = Condition.parse(rule)
    assert str(cond.mirrored()) == mirror
    assert cond.mirrored().mirrored() == cond          # mirroring twice gets back where you started


def test_a_fixed_price_level_cant_be_mirrored():
    with pytest.raises(ValueError, match="no opposite"):
        Condition.parse("close above 1.1").mirrored()


# --- repainting -----------------------------------------------------------------------------------

@pytest.mark.parametrize("rule, monotone", [
    ("high above 1.1", True),
    ("high crosses_above Bollinger.upper[1]", True),   # the band is from the previous candle: fixed
    ("low crosses_below Bollinger.lower[1]", True),
    ("high crosses_above Bollinger.upper", False),     # this candle's band moves with this candle's close
    ("high below 1.1", False),                         # the high can rise past it later in the candle
    ("close above 1.1", False),                        # the close moves both ways
    ("RSI(14) crosses_below 30", False),
    ("high[1] above 1.1", False),                      # not wrong, but not what monotone is about
])
def test_monotone(rule, monotone):
    assert Condition.parse(rule).monotone is monotone


# --- reading and writing --------------------------------------------------------------------------

@pytest.mark.parametrize("text", [
    "RSI(14) crosses_below 30", "close above EMA(200)", "EMA(50) rising 3", "ATR(14) falling",
    "MACD(12,26,9).hist crosses_above 0", "close below 1.0855",
])
def test_condition_round_trips(text):
    cond = Condition.parse(text)
    assert str(cond) == text
    assert Condition.from_dict(cond.to_dict()) == cond


def test_to_dict_is_plain_json():
    assert Condition.parse("RSI crosses_below 30").to_dict() == {"left": "RSI(14)", "op": "crosses_below",
                                                                 "right": 30.0}
    assert Condition.parse("EMA(50) rising 3").to_dict() == {"left": "EMA(50)", "op": "rising", "bars": 3}


def test_describe_reads_like_english():
    assert Condition.parse("RSI crosses_below 30").describe() == "RSI(14) crosses below 30"
    assert Condition.parse("EMA(50) rising 3").describe() == "EMA(50) rising over 3 candles"


@pytest.mark.parametrize("text, message", [
    ("RSI(14) wobbles 30", "expected"),
    ("RSI(14) below", "missing"),
    ("above 30", "expected"),
    ("EMA(50) rising EMA(20)", "takes a number of candles"),
])
def test_condition_errors(text, message):
    with pytest.raises(ValueError, match=message):
        Condition.parse(text)


# --- never looks ahead ----------------------------------------------------------------------------

def _all_conditions():
    out = []
    for spec in INDICATORS.values():
        for o in spec.outputs:
            ref = f"{spec.name}.{o}" if len(spec.outputs) > 1 else spec.name
            out += [f"{ref} crosses_above {ref}[3]", f"{ref} rising 2"]
    return out + ["close crosses_below Bollinger.lower", "high above Aroon.up[1]"]


@pytest.mark.parametrize("text", _all_conditions())
def test_never_looks_ahead(text):
    """Chopping off the future must not change any past answer."""
    c = candles(seed=3, periods=500)
    cond = Condition.parse(text)
    full = cond.evaluate(Evaluator(c))
    cut = cond.evaluate(Evaluator(c.iloc[:300]))
    pd.testing.assert_series_equal(full.iloc[:300], cut)


# --- between (Kept #53) ------------------------------------------------------------------------------

@pytest.mark.parametrize("rule, mirror", [
    ("RSI(14) between 30 and 45", "RSI(14) between 55 and 70"),                 # the band reflected
    ("RSI(14) between 40 and 60", "RSI(14) between 40 and 60"),                 # symmetric: the same
    ("close between Bollinger(20,2).lower and Bollinger(20,2).mid",
     "close between Bollinger(20,2).mid and Bollinger(20,2).upper"),
    ("Aroon(25).up between 50 and 80", "Aroon(25).down between 50 and 80"),     # paired: swap the output
    ("ATR(14) between 0.0005 and 0.002", "ATR(14) between 0.0005 and 0.002"),    # neutral: unchanged
])
def test_between_mirrors(rule, mirror):
    cond = Condition.parse(rule)
    assert str(cond.mirrored()) == mirror
    assert cond.mirrored().mirrored() == cond


def test_between_is_inclusive_never_fires_on_missing_data_and_takes_series():
    c = candles()
    ev = Evaluator(c)
    rsi14 = ev(Ref.parse("RSI(14)"))
    got = Condition.parse("RSI(14) between 40 and 60").evaluate(ev)
    assert got.equals((rsi14 >= 40) & (rsi14 <= 60))
    assert not got.iloc[:13].any()                                               # RSI's warm-up (NaN)
    assert Condition.parse(f"close between {c['close'].iloc[50]} and {c['close'].iloc[50]}").evaluate(ev).iloc[50]
    band = Condition.parse("close between Bollinger(20,2).lower and Bollinger(20,2).upper").evaluate(ev)
    assert band.iloc[-200:].mean() > 0.8                                         # inside the bands most of the time


@pytest.mark.parametrize("text", ["RSI(14) between 40", "RSI(14) between 60 and 40", "RSI(14) above 30 and 40"])
def test_between_needs_two_bounds_low_first(text):
    with pytest.raises(ValueError):
        Condition.parse(text)


def test_between_round_trips_and_writes_plain_json():
    for text in ["RSI(14) between 40 and 60", "close between Bollinger(20,2).lower and EMA(50)"]:
        cond = Condition.parse(text)
        assert str(cond) == text and Condition.from_dict(cond.to_dict()) == cond
    assert Condition.parse("RSI between 40 60").to_dict() == {"left": "RSI(14)", "op": "between", "right": 40.0,
                                                              "upper": 60.0}
    assert Condition.parse("RSI(14) between 40 and 60").describe() == "RSI(14) between 40 and 60"
    assert not Condition.parse("high between 1.1 and 1.2").monotone
