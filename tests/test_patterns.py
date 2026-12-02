import numpy as np
import pandas as pd
import pytest

from marketstrategyboard.chart import chart_data
from marketstrategyboard.engine.conditions import Condition
from marketstrategyboard.engine.patterns import double_extreme_events, double_extremes, pivots
from marketstrategyboard.engine.registry import Evaluator
from marketstrategyboard.engine.strategy import builtin
from marketstrategyboard.markets import timeframes_from
from tests.test_engine import candles_15m

STEP, WICK = 0.001, 0.0002


def path_candles(*legs, start=1.0) -> pd.DataFrame:
    """Candles that walk in straight lines: each leg is (number of candles, change per candle)."""
    closes = [start]
    for n, step in legs:
        closes += [closes[-1] + step * (i + 1) for i in range(n)]
    c = np.array(closes)
    idx = pd.date_range("2026-01-05", periods=len(c), freq="15min", tz="UTC", name="time")
    return pd.DataFrame({"open": np.r_[c[0], c[:-1]], "high": c + WICK, "low": c - WICK, "close": c,
                         "volume": 100}, index=idx)


# Up 20, down 10, up 10 (back to the same high), down 20 through the neckline.
DOUBLE_TOP = [(20, STEP), (10, -STEP), (10, STEP), (20, -STEP)]


def flip(df: pd.DataFrame) -> pd.DataFrame:
    """Upside down: a double top becomes a double bottom."""
    out = df.copy()
    out["open"], out["close"] = 2 - df["open"], 2 - df["close"]
    out["high"], out["low"] = 2 - df["low"], 2 - df["high"]
    return out


# --- swing points ---------------------------------------------------------------------------------

def test_pivots_find_the_turns_and_when_they_were_known():
    df = path_candles(*DOUBLE_TOP)
    p = pivots(df.high, df.low, order=5)
    assert list(p.kind) == [1, -1, 1]                     # high, low, high (the last leg never turns)
    assert list(p.pos) == [20, 30, 40]
    assert list(p.confirmed) == [25, 35, 45]              # only known 5 candles later


def test_pivots_alternate_keeping_the_more_extreme():
    # Two highs with a 1-candle dip between: too short to be a swing low at order 3, so the two
    # highs would sit side by side. Only the higher one is kept.
    df = path_candles((10, STEP), (1, -STEP), (10, STEP), (10, -STEP))
    p = pivots(df.high, df.low, order=3)
    assert list(p.kind) == [1]
    assert p.price.iloc[0] == pytest.approx(df.high.max())


def test_pivots_never_look_ahead():
    df = candles_15m("2026-01-05", 800, seed=11)
    full, cut = pivots(df.high, df.low), pivots(df.high.iloc[:500], df.low.iloc[:500])
    known = full[full.confirmed < 500].reset_index(drop=True)
    # Everything confirmed before the cut is identical (the alternation rule may still drop the
    # very last pivot of the cut history when the full history later replaces it with a more extreme one).
    pd.testing.assert_frame_equal(known.iloc[:-1], cut.iloc[:len(known) - 1], check_dtype=False)


# --- double tops and bottoms ------------------------------------------------------------------------

def test_double_top():
    df = path_candles(*DOUBLE_TOP)
    (p,) = double_extremes(df.high, df.low, df.close)
    assert p.name == "Double top" and p.side == -1
    assert (p.first, p.middle, p.second) == (df.index[20], df.index[30], df.index[40])
    assert p.neckline == pytest.approx(df.low.iloc[30])
    assert p.fired == df.index[51]                        # first close below the neckline (known at 45)
    assert df.close.iloc[51] < p.neckline <= df.close.iloc[50]
    assert p.target == pytest.approx(p.neckline - (df.high.iloc[20] - p.neckline))   # the measured move
    assert p.width == 20 and p.balance == pytest.approx(1.0) and p.mismatch_atr == pytest.approx(0.0)
    assert p.height_atr > 1.5


def test_double_bottom_is_the_mirror_image():
    df = flip(path_candles(*DOUBLE_TOP))
    (p,) = double_extremes(df.high, df.low, df.close)
    assert p.name == "Double bottom" and p.side == 1 and p.fired == df.index[51]
    assert p.target > p.neckline


def test_a_new_high_before_the_break_means_no_pattern():
    # After the second top, price makes a higher high before ever closing below the neckline.
    df = path_candles((20, STEP), (10, -STEP), (10, STEP), (6, -STEP), (30, STEP), (40, -STEP))
    assert all(p.fired < df.index[46] or p.first > df.index[20] for p in double_extremes(df.high, df.low, df.close))
    assert not [p for p in double_extremes(df.high, df.low, df.close) if p.first == df.index[20]]


def test_peaks_too_far_apart_in_height_are_not_a_double_top():
    df = path_candles((20, STEP), (10, -STEP), (16, STEP), (30, -STEP))   # second peak 6 candles higher
    assert not [p for p in double_extremes(df.high, df.low, df.close) if p.side == -1]


def test_events_mark_the_confirming_candle():
    df = path_candles(*DOUBLE_TOP)
    bottom, top = double_extreme_events(df.high, df.low, df.close)
    assert list(np.flatnonzero(top.to_numpy())) == [51] and bottom.sum() == 0


def test_events_work_on_a_panel():
    a, b = path_candles(*DOUBLE_TOP), flip(path_candles(*DOUBLE_TOP))
    panel = {f: pd.DataFrame({"EURUSD": a[f], "GBPUSD": b[f]}) for f in ("high", "low", "close")}
    bottom, top = double_extreme_events(panel["high"], panel["low"], panel["close"])
    assert top["EURUSD"].sum() == 1 and bottom["GBPUSD"].sum() == 1
    assert top["GBPUSD"].sum() == 0 and bottom["EURUSD"].sum() == 0


def test_never_looks_ahead_on_random_candles():
    df = candles_15m("2026-01-05", 3000, seed=5)
    full = double_extremes(df.high, df.low, df.close)
    cut_at = df.index[2000]
    cut = double_extremes(df.high[:cut_at], df.low[:cut_at], df.close[:cut_at])
    assert full, "the random walk should contain some patterns"
    assert [p for p in full if p.fired < cut_at] == cut


# --- in the vocabulary, strategies and charts ---------------------------------------------------------

def test_condition_and_mirror():
    cond = Condition.parse("DoubleExtreme.bottom crosses_above 0.5")
    assert str(cond.mirrored()) == "DoubleExtreme(5,0.5,1.5).top crosses_above 0.5"
    df = flip(path_candles(*DOUBLE_TOP))
    assert list(np.flatnonzero(cond.evaluate(Evaluator(df)).to_numpy())) == [51]


def test_patterns_strategy_creates_signals():
    df = path_candles(*DOUBLE_TOP)
    out = builtin("patterns").run({"15m": df}, "15m", ["15m"])
    assert list(out.signal) == ["Double top"] and out.index[0] == df.index[51]
    assert out.direction.iloc[0] == -1 and out.detail.iloc[0].startswith("Double top confirmed")


def test_chart_draws_patterns_as_shapes_not_lines():
    df = path_candles(*DOUBLE_TOP, (40, 0.0))
    d = chart_data(df, "EURUSD", "15m", bars=len(df), refs=["DoubleExtreme.top"],
                   strategies=[builtin("patterns")])
    assert d["series"] == [] and len(d["patterns"]) == 1
    pat = d["patterns"][0]
    assert pat["name"] == "Double top" and pd.Timestamp(pat["fired"]) == df.index[51]
    assert {"height_atr", "mismatch_atr", "width", "balance", "break_atr"} <= set(pat["metrics"])
    assert len(pat["points"]) == 3 and len(pat["lines"]) == 1 and pat["target"] < pat["neckline"]
    assert [m["signal"] for m in d["signals"]] == ["Double top"]


def test_live_scan_runs_core_and_patterns():
    from marketstrategyboard.engine.strategy import LIVE
    assert LIVE == ("core", "patterns")
    assert timeframes_from("15m")  # the strategies run on every timeframe



# --- triple tops, head and shoulders, harmonics, trend patterns ------------------------------------------

from marketstrategyboard.engine.patterns import five_swing_shapes, harmonics, trend_patterns  # noqa: E402


def test_head_and_shoulders():
    # Shoulder 1.02, head 1.025, shoulder 1.02, neckline 1.01, then down through it.
    df = path_candles((20, STEP), (10, -STEP), (15, STEP), (15, -STEP), (10, STEP), (25, -STEP))
    found = [f for f in five_swing_shapes(df.high, df.low, df.close) if f.name == "Head and shoulders"]
    assert len(found) == 1
    f = found[0]
    assert f.side == -1 and len(f.points) == 5 and f.metrics["head_above_atr"] > 0.5
    assert df.close[f.fired] < f.lines[0][1][1]          # closed below the neckline
    assert f.target < f.lines[0][1][1]


def test_inverse_head_and_shoulders_is_the_mirror():
    df = flip(path_candles((20, STEP), (10, -STEP), (15, STEP), (15, -STEP), (10, STEP), (25, -STEP)))
    assert [f.name for f in five_swing_shapes(df.high, df.low, df.close)] == ["Inverse head and shoulders"]


def test_triple_top():
    df = path_candles((20, STEP), (10, -STEP), (10, STEP), (10, -STEP), (10, STEP), (20, -STEP))
    names = [f.name for f in five_swing_shapes(df.high, df.low, df.close)]
    assert names == ["Triple top"]


def test_bullish_gartley_built_to_its_ratios():
    # X 1.000, A 1.100 (XA 0.1), B 1.030 (AB 0.7 XA), C 1.072 (BC 0.6 AB), D 1.0214 (AD 0.786 XA).
    # A short lead-in first, so X is a real swing low (it needs candles on both sides).
    df = path_candles((20, -STEP), (100, STEP), (70, -STEP), (42, STEP), (51, -(1.072 - 1.0214) / 51),
                      (30, STEP), start=1.02)
    found = harmonics(df.high, df.low, df.close)
    assert [f.name for f in found] == ["Bullish Gartley"]
    f = found[0]
    assert f.side == 1 and len(f.points) == 5
    assert abs(f.metrics["ad_ratio"] - 0.786) < 0.05 and f.target > f.points[-1][1]


def test_falling_wedge_breaks_out_up():
    # Highs 1.030, 1.022, 1.014 on one falling line; lows 1.000, 0.998 on a flatter one; then up through.
    df = path_candles((30, STEP), (25, -0.0012), (25, 0.00088), (25, -0.00096), (25, 0.00064), (10, -0.0008),
                      (30, STEP))
    found = trend_patterns(df.high, df.low, df.close)
    assert "Falling wedge breakout up" in [f.name for f in found]
    f = next(f for f in found if f.name == "Falling wedge breakout up")
    assert f.metrics["class"] == "Falling wedge" and f.metrics["upper_slope_atr"] < 0 and len(f.lines) == 2


def test_new_patterns_never_look_ahead():
    df = candles_15m("2026-01-05", 3000, seed=8)
    cut_at = df.index[2000]
    for search in (five_swing_shapes, harmonics, trend_patterns):
        full = search(df.high, df.low, df.close)
        cut = search(df.high[:cut_at], df.low[:cut_at], df.close[:cut_at])
        assert [f for f in full if f.fired < cut_at] == cut, search.__name__


def test_every_pattern_is_registered_mirrors_and_draws():
    from marketstrategyboard.engine.registry import INDICATORS
    drawn = [spec for spec in INDICATORS.values() if spec.draw is not None]
    assert len(drawn) == 21                                  # 18 patterns + 3 families (Kept #159)
    df = candles_15m("2026-01-05", 2000, seed=4)
    for spec in drawn:
        out = spec.outputs[0]
        cond = Condition.parse(f"{spec.name}.{out} crosses_above 0.5")
        assert cond.mirrored().left.output != out          # bull <-> bear (bottom <-> top)
        for d in spec.draw(df, *spec.params.values()):
            assert {"name", "side", "fired", "points", "lines", "target", "metrics"} <= set(d)


def test_patterns_strategy_has_a_trigger_for_every_pattern():
    names = {v[0] for t in builtin("patterns").triggers for v in t.variants()}
    assert len(names) == 36 and {"Head and shoulders", "Bullish Gartley", "Bearish Cypher",
                                 "Falling wedge breakout up", "Triple bottom"} <= names



def test_a_signal_chart_shows_only_its_own_pattern():
    # Two double tops in a row; focusing on the second one's candle draws only that one.
    df = path_candles(*DOUBLE_TOP, (20, STEP), (40, STEP), (10, -STEP), (10, STEP), (30, -STEP))
    all_tops = [p for p in double_extremes(df.high, df.low, df.close) if p.side == -1]
    assert len(all_tops) == 2
    cond = ["DoubleExtreme(5,0.5,1.5).top crosses_above 0.5"]
    both = chart_data(df, "EURUSD", "15m", bars=len(df), conditions=cond)["patterns"]
    one = chart_data(df, "EURUSD", "15m", bars=len(df), conditions=cond, focus=all_tops[1].fired)["patterns"]
    assert len(both) == 2 and len(one) == 1 and pd.Timestamp(one[0]["fired"]) == all_tops[1].fired
    # Asked for directly (the pair chart): focus doesn't hide anything.
    assert len(chart_data(df, "EURUSD", "15m", bars=len(df), refs=["DoubleExtreme.top"],
                          focus=all_tops[1].fired)["patterns"]) == 2



def test_pattern_signals_carry_their_metrics():
    df = path_candles(*DOUBLE_TOP)
    out = builtin("patterns").run({"15m": df}, "15m", ["15m"])
    pat = out.components.iloc[0][0]["pattern"]
    assert pat["name"] == "Double top" and pat["target"] is not None
    assert {"height_atr", "mismatch_atr", "width", "balance", "break_atr"} <= set(pat["metrics"])
    core = builtin("core").run({"15m": candles_15m("2026-01-05", 600, seed=2)}, "15m", ["15m"])
    assert all("pattern" not in c[0] for c in core.components)      # only pattern triggers get one



def test_quality_groups_on_a_textbook_double_top():
    from marketstrategyboard.engine.patterns import quality
    df = path_candles((30, STEP), *DOUBLE_TOP, (30, -STEP))
    d = next(p for p in double_extremes(df.high, df.low, df.close)).to_dict()
    q = quality(d, df)
    assert {"accuracy", "clarity", "context", "projection", "breakout"} <= set(q) and "state" not in q
    assert q["accuracy"]["mismatch_atr"] == 0 and q["accuracy"]["spacing_unevenness"] == 0
    assert q["clarity"]["closes_through_lines"] == 0 and q["clarity"]["height_atr"] > 1.5
    assert q["context"]["prior_trend"] == "up"                      # a top needs a rise into it
    assert q["projection"]["stop_beyond_pattern"] == pytest.approx(df.high.max())
    assert q["projection"]["reward_risk"] > 0


def test_quality_harmonic_ratio_error_is_small_when_built_to_the_ratios():
    from marketstrategyboard.engine.patterns import quality
    df = path_candles((20, -STEP), (100, STEP), (70, -STEP), (42, STEP), (51, -(1.072 - 1.0214) / 51),
                      (30, STEP), start=1.02)
    d = harmonics(df.high, df.low, df.close)[0].to_dict()
    assert quality(d, df)["accuracy"]["ratio_error"] < 0.5


def test_pattern_signals_carry_grouped_quality():
    df = path_candles(*DOUBLE_TOP)
    out = builtin("patterns").run({"15m": df}, "15m", ["15m"])
    q = out.components.iloc[0][0]["pattern"]["quality"]
    assert "accuracy" in q and "projection" in q and "state" not in q



def test_forming_needs_price_near_the_line():
    from marketstrategyboard.engine.patterns import forming
    near = path_candles((20, STEP), (10, -STEP), (10, STEP), (10, -STEP))   # last close ~0.2 ATR above the neckline
    far = path_candles((20, STEP), (10, -STEP), (10, STEP), (4, -STEP))     # still ~4 ATR above it
    (f,) = forming(near.high, near.low, near.close)
    assert f["pattern"] == "Double top (forming)" and f["side"] == -1 and f["distance_atr"] <= 1.0
    assert forming(far.high, far.low, far.close) == []



def test_pattern_signals_get_percentiles_within_their_type_and_timeframe():
    from marketstrategyboard.board import scan
    from tests.test_engine import all_pairs
    sig = scan(all_pairs(periods=4 * 24 * 40), recent_bars=None)
    pats = [c[0]["pattern"] for c in sig[sig.strategy == "patterns"].components if c and c[0].get("pattern")]
    with_pct = [p for p in pats if p.get("percentiles")]
    assert with_pct, "some pattern types should have enough examples to rank"
    for p in with_pct:
        assert all(0 <= v <= 100 for v in p["percentiles"].values())
        assert p["percentile_of"].endswith("all pairs")


def test_pattern_families_fire_when_any_member_does_and_the_finder_searches_families():
    """Kept #159: each family = OR of its single patterns (bull and bear), searched once."""
    import sys
    from pathlib import Path
    from marketstrategyboard.engine import patterns as pat
    from marketstrategyboard.engine.registry import INDICATORS
    c = candles_15m("2026-01-05", 4 * 24 * 40, seed=11)
    for fam, members in pat.family_members().items():
        spec = INDICATORS[fam.upper()]
        got = spec.compute(c, tuple(spec.params.values()))
        for side in ("bull", "bear"):
            union = np.zeros(len(c))
            for m in members:
                ms = INDICATORS[m.upper()]
                union = np.maximum(union, ms.compute(c, tuple(ms.params.values()))[side].to_numpy())
            assert (got[side].to_numpy() == union).all(), (fam, side)
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "MarketStrategyBoard-backtest"))
    from marketstrategyboard_backtest.catalogue import trigger_catalogue
    conds = [t[1] for t in trigger_catalogue(True)]
    assert any(x.startswith("TrianglesWedges") for x in conds) and not any(x.startswith("Gartley") for x in conds)


def test_no_apex_for_lines_that_start_together():
    """Kept #261: lines starting at the same price put the apex at the start: a division by zero (inf stored, and a
    RuntimeWarning in the server log for every such pattern)."""
    import warnings
    from marketstrategyboard.engine.patterns import quality
    df = candles_15m("2026-01-05", 200, seed=3)
    t = [str(x) for x in df.index]
    d = {"name": "Symmetrical triangle", "fired": t[150], "points": [[t[100], 1.1], [t[140], 1.1]], "side": 1, "metrics": {},
         "lines": [[[t[100], 1.10], [t[140], 1.09]], [[t[100], 1.10], [t[140], 1.095]]]}
    with warnings.catch_warnings(record=True) as rec:
        warnings.simplefilter("always")
        q = quality(d, df)
    assert "apex_fraction" not in q.get("breakout", {})
    assert not [w for w in rec if "divide by zero" in str(w.message)]

