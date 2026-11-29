"""Divergences (Kept #51) and bounces / breakouts at levels (Kept #52)."""

import numpy as np
import pandas as pd
import pytest

from marketstrategyboard.engine import levelplay as lp
from marketstrategyboard.engine.conditions import Condition
from marketstrategyboard.engine.divergence import divergence
from marketstrategyboard.engine.registry import INDICATORS, Evaluator
from tests.test_conditions import candles

NEW = ["RSIDIV", "MACDDIV", "MACDHISTDIV", "STOCHDIV", "CCIDIV", "SRPLAY", "PIVOTPLAY", "PIVOTPLAYW"]


def zigzag(points, n):
    """A price path through (position, price) points, straight lines between them."""
    pos, val = zip(*points)
    return np.interp(np.arange(n), pos, val)


# --- divergence ---------------------------------------------------------------------------------------------------

def _div(low, osc, order=3, high=None):
    idx = pd.date_range("2026-01-05", periods=len(low), freq="h", tz="UTC")
    lo = pd.Series(low, index=idx)
    hi = pd.Series(high if high is not None else low + 0.001, index=idx)
    out = divergence(hi, lo, pd.Series(osc, index=idx), order=order, max_gap=60)
    return dict(zip(("bull", "bear", "hidden_bull", "hidden_bear"), out))


def test_regular_bull_divergence_fires_when_the_second_low_is_confirmed():
    low = zigzag([(0, 1.10), (10, 1.00), (20, 1.08), (30, 0.98), (45, 1.06)], 46)   # lower low
    osc = zigzag([(0, 50), (10, 20), (20, 55), (30, 30), (45, 50)], 46)            # higher low
    d = _div(low, osc)
    assert list(np.flatnonzero(d["bull"].to_numpy())) == [33]          # swing at 30, order 3: known at 33
    assert d["hidden_bull"].sum() == 0 and d["bear"].sum() == 0


def test_hidden_bull_and_nothing_when_they_agree():
    low = zigzag([(0, 1.10), (10, 1.00), (20, 1.08), (30, 1.02), (45, 1.06)], 46)   # higher low
    hidden = _div(low, zigzag([(0, 50), (10, 30), (20, 55), (30, 20), (45, 50)], 46))   # lower low
    assert list(np.flatnonzero(hidden["hidden_bull"].to_numpy())) == [33] and hidden["bull"].sum() == 0
    agree = _div(low, zigzag([(0, 50), (10, 20), (20, 55), (30, 30), (45, 50)], 46))    # both higher lows
    assert sum(s.sum() for s in agree.values()) == 0


def test_bear_divergences_are_the_mirror_image():
    low = zigzag([(0, 1.10), (10, 1.00), (20, 1.08), (30, 0.98), (45, 1.06)], 46)
    osc = zigzag([(0, 50), (10, 20), (20, 55), (30, 30), (45, 50)], 46)
    flipped = _div(-low - 0.001, 100 - osc, high=-low)                # price and RSI upside down
    assert list(np.flatnonzero(flipped["bear"].to_numpy())) == [33] and flipped["bull"].sum() == 0


def test_swings_too_far_apart_are_not_compared():
    low = zigzag([(0, 1.10), (10, 1.00), (50, 1.08), (90, 0.98), (100, 1.06)], 101)
    osc = zigzag([(0, 50), (10, 20), (50, 55), (90, 30), (100, 50)], 101)
    assert _div(low, osc)["bull"].sum() == 0                          # 80 candles apart > max_gap 60


# --- bounces and breakouts ------------------------------------------------------------------------------------------

def _play(rows, sup=1.0, res=1.1, atr=0.01, within=20, margin=0.1):
    """Levels are fixed unless given per candle (after a real breakout they move: the old resistance is support)."""
    o, h, lo, c = (np.array(x, float) for x in zip(*rows))
    n = len(c)
    sup, res = (np.broadcast_to(np.asarray(x, float), (n,)).copy() for x in (sup, res))
    return lp.play(o, h, lo, c, np.full(n, atr), sup, res, margin=margin, within=within)


def test_bounce_fakeout_and_break_at_a_level():
    out = _play([(1.006, 1.009, 1.0005, 1.008),      # dips to within 0.15 ATR of support, closes up: bounce
                 (1.006, 1.009, 0.9950, 1.002),      # pierces 0.5 ATR through, closes back above: fakeout
                 (1.006, 1.009, 0.9950, 0.996),      # closes below: neither (a break, -0.4 ATR)
                 (1.090, 1.103, 1.0890, 1.102)])     # closes 0.2 ATR above resistance: breakout
    assert list(out["bounce_bull"]) == [1, 0, 0, 0]
    assert list(out["fakeout_bull"]) == [0, 1, 0, 0]
    assert list(out["break_bear"]) == [0, 0, 1, 0] and list(out["break_bull"]) == [0, 0, 0, 1]


def test_retest_after_a_breakout_once_and_cancelled_by_a_failed_break():
    brk = (1.090, 1.103, 1.089, 1.102)
    back = (1.104, 1.105, 1.1005, 1.104)             # comes back to the old resistance and holds
    moved = dict(sup=[1.0, 1.1, 1.1, 1.1], res=[1.1, 1.2, 1.2, 1.2])           # what the levels do after the break
    out = _play([brk, (1.103, 1.110, 1.103, 1.108), back, back], **moved)
    assert list(out["retest_bull"]) == [0, 0, 1, 0]   # only the first return counts
    assert list(out["break_bull"]) == [1, 0, 0, 0]
    failed = _play([brk, (1.101, 1.102, 1.095, 1.097), back], sup=[1.0, 1.1, 1.0], res=[1.1, 1.2, 1.1])
    assert failed["retest_bull"].sum() == 0                                    # closed 0.3 ATR back below: failed
    late = _play([brk] + [(1.12, 1.13, 1.115, 1.125)] * 3 + [back], within=2, sup=[1.0] + [1.1] * 4,
                 res=[1.1] + [1.2] * 4)
    assert late["retest_bull"].sum() == 0


def test_levels_are_judged_against_the_previous_close():
    sup, res = lp._nearest(np.array([[1.0, 1.1, 1.2], [1.0, 1.1, 1.2]]), np.array([1.15, 1.10]))
    assert list(sup) == [1.1, 1.1] and list(res) == [1.2, 1.1]


# --- both, through the registry ---------------------------------------------------------------------------------------

@pytest.mark.parametrize("name", NEW)
def test_no_look_ahead(name):
    """Computing on a shorter history gives exactly the same values up to its end."""
    spec = INDICATORS[name]
    c = candles(periods=4 * 24 * 30)
    full = spec.compute(c, tuple(spec.params.values()))
    cut = len(c) - 157
    short = spec.compute(c.iloc[:cut], tuple(spec.params.values()))
    for o in spec.outputs:
        assert full[o].iloc[:cut].equals(short[o]), o


@pytest.mark.parametrize("name", NEW)
def test_upside_down_prices_swap_bull_and_bear(name):
    spec = INDICATORS[name]
    c = candles(periods=4 * 24 * 30)
    flip = pd.DataFrame({"open": 3 - c["open"], "high": 3 - c["low"], "low": 3 - c["high"], "close": 3 - c["close"],
                         "volume": c["volume"]}, index=c.index)
    a, b = spec.compute(c, tuple(spec.params.values())), spec.compute(flip, tuple(spec.params.values()))
    fired = 0
    for o in spec.outputs:
        assert a[o].equals(b[spec.mirror_outputs[o]]), o
        fired += int(a[o].sum())
    assert fired > 0                                   # something happens on a month of 15m candles


def test_works_on_panels_and_as_conditions():
    c = candles(periods=4 * 24 * 20)
    panel = {k: pd.concat({"A": c[k], "B": c[k] * 1.01}, axis=1) for k in ("open", "high", "low", "close")}
    ev = Evaluator(panel)
    for when in ["RSIDiv.bull above 0", "PivotPlay.bounce_bull above 0", "SRPlay.retest_bear above 0"]:
        got = Condition.parse(when).evaluate(ev)
        assert list(got.columns) == ["A", "B"]
        cond = Condition.parse(when)
        assert cond.mirrored().left.output == cond.left.indicator.mirror_outputs[cond.left.output]


def test_keep_holds_a_divergence_on_for_use_as_a_filter():
    from marketstrategyboard.engine.divergence import divergence as div
    low = zigzag([(0, 1.10), (10, 1.00), (20, 1.08), (30, 0.98), (45, 1.06)], 46)
    osc = zigzag([(0, 50), (10, 20), (20, 55), (30, 30), (45, 50)], 46)
    idx = pd.date_range("2026-01-05", periods=46, freq="h", tz="UTC")
    s = lambda x: pd.Series(x, index=idx)
    held = div(s(low + 0.001), s(low), s(osc), order=3, max_gap=60, keep=5)[0]
    assert list(np.flatnonzero(held.to_numpy())) == [33, 34, 35, 36, 37]
    cond = Condition.parse("RSIDiv(14,5,60,10).bull above 0")
    assert str(cond.mirrored()) == "RSIDiv(14,5,60,10).bear above 0"


def test_the_default_margin_makes_breaks_rarer():
    assert lp.MARGIN == 0.5
    row = (1.090, 1.103, 1.089, 1.103)               # 0.3 ATR above resistance
    assert _play([row], margin=0.1)["break_bull"][0] == 1 and _play([row], margin=lp.MARGIN)["break_bull"][0] == 0
