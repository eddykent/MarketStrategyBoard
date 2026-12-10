"""Kept #91 (Edward, 2026-11-27): candlestick patterns, for breakouts on the same timeframe and filters on higher
ones. Each is checked on hand-built candles: it fires on the candle that completes it, and only there."""
import numpy as np
import pandas as pd
import pytest

from marketstrategyboard.engine import candles as cd
from marketstrategyboard.engine.conditions import Condition
from marketstrategyboard.engine.registry import Evaluator

LEAD = 30                     # quiet candles first, so the ATR (14) exists and is ~0.01


def frame(rows, base=None):
    """rows: (open, high, low, close) after LEAD calm candles at 1.00; ATR about 0.01."""
    base = base if base is not None else [(1.0, 1.005, 0.995, 1.0)] * LEAD
    o, h, l, c = zip(*(base + list(rows)))
    idx = pd.date_range("2026-01-01", periods=len(o), freq="1h", tz="UTC")
    return pd.DataFrame({"open": o, "high": h, "low": l, "close": c}, index=idx)


def fall(start=1.0, k=6, step=0.004):
    out, p = [], start
    for _ in range(k):
        out.append((p, p + 0.001, p - step - 0.001, p - step))
        p -= step
    return out, p


def rise(start=1.0, k=6, step=0.004):
    out, p = [], start
    for _ in range(k):
        out.append((p, p + step + 0.001, p - 0.001, p + step))
        p += step
    return out, p


def fired(func, df, **kw):
    bull, bear = func(df["open"], df["high"], df["low"], df["close"], **kw)
    return list(np.flatnonzero(bull.to_numpy() > 0)), list(np.flatnonzero(bear.to_numpy() > 0))


def test_engulfing():
    down, p = fall()
    df = frame(down + [(p + 0.002, p + 0.003, p - 0.001, p), (p - 0.001, p + 0.008, p - 0.002, p + 0.007)])
    bull, bear = fired(cd.engulfing, df)
    assert bull == [len(df) - 1] and bear == []
    up, p = rise()
    df = frame(up + [(p - 0.002, p + 0.001, p - 0.003, p), (p + 0.001, p + 0.002, p - 0.008, p - 0.007)])
    assert fired(cd.engulfing, df) == ([], [len(df) - 1])


def test_engulfing_needs_the_fall_unless_trend_is_off():
    up, p = rise()
    df = frame(up + [(p + 0.002, p + 0.003, p - 0.001, p), (p - 0.001, p + 0.008, p - 0.002, p + 0.007)])
    assert fired(cd.engulfing, df)[0] == []                       # a bullish engulfing after a RISE isn't one
    assert fired(cd.engulfing, df, trend=0)[0] == [len(df) - 1]


def test_hammer_and_shooting_star():
    down, p = fall()
    df = frame(down + [(p, p + 0.0005, p - 0.012, p + 0.0003)])     # long lower wick, body at the top
    assert fired(cd.pin_bar, df) == ([len(df) - 1], [])
    up, p = rise()
    df = frame(up + [(p, p + 0.012, p - 0.0005, p - 0.0003)])
    assert fired(cd.pin_bar, df) == ([], [len(df) - 1])


def test_morning_star():
    down, p = fall()
    rows = down + [(p, p + 0.001, p - 0.009, p - 0.008), (p - 0.009, p - 0.008, p - 0.011, p - 0.0095),
                   (p - 0.009, p - 0.001, p - 0.0095, p - 0.002)]
    df = frame(rows)
    assert fired(cd.star, df) == ([len(df) - 1], [])


def test_three_soldiers_and_crows():
    p = 1.0
    rows = [(p, p + 0.0062, p - 0.0002, p + 0.006), (p + 0.003, p + 0.0112, p + 0.0028, p + 0.011),
            (p + 0.008, p + 0.0162, p + 0.0078, p + 0.016)]
    df = frame(rows)
    assert fired(cd.soldiers, df) == ([len(df) - 1], [])
    rows = [(p, p + 0.0002, p - 0.0062, p - 0.006), (p - 0.003, p - 0.0028, p - 0.0112, p - 0.011),
            (p - 0.008, p - 0.0078, p - 0.0162, p - 0.016)]
    assert fired(cd.soldiers, frame(rows)) == ([], [len(df) - 1])


def test_marubozu():
    df = frame([(1.0, 1.0151, 0.9999, 1.015)])
    assert fired(cd.marubozu, df) == ([len(df) - 1], [])
    df = frame([(1.0, 1.0151, 0.990, 1.015)])                      # a long lower wick: not one
    assert fired(cd.marubozu, df) == ([], [])


def test_inside_bar_breakout_fires_on_the_first_close_beyond_the_mother():
    rows = [(1.0, 1.010, 0.990, 1.005),            # mother
            (1.004, 1.008, 0.995, 1.002),          # inside
            (1.002, 1.009, 1.000, 1.007),          # still inside the mother's range: nothing
            (1.007, 1.014, 1.006, 1.012),          # first close above 1.010: bull
            (1.012, 1.016, 1.011, 1.015)]          # already broken: not again
    # lead-in candles that step down a little each time, so none of them is an inside bar itself
    lead = [(0.97 + i * 0.0001, 0.975 + i * 0.0002, 0.965 - i * 0.0002, 0.97 + i * 0.0001) for i in range(LEAD)]
    df = frame(rows, lead)
    assert fired(cd.inside_break, df) == ([len(df) - 2], [])


def test_keep_holds_an_event_for_a_filter_and_conditions_work():
    down, p = fall()
    df = frame(down + [(p + 0.002, p + 0.003, p - 0.001, p), (p - 0.001, p + 0.008, p - 0.002, p + 0.007)]
               + [(p + 0.007, p + 0.008, p + 0.006, p + 0.0075)] * 4)
    at = len(df) - 5
    held = cd.engulfing(df["open"], df["high"], df["low"], df["close"], keep=3)[0]
    assert list(np.flatnonzero(held.to_numpy() > 0)) == [at, at + 1, at + 2]
    ev = Evaluator(df)
    assert Condition.parse("Engulfing.bull above 0").evaluate(ev).sum() == 1
    assert Condition.parse("Engulfing(0.3,5,3).bull above 0").evaluate(ev).sum() == 3


def _random_candles(n=800, seed=2):
    rng = np.random.default_rng(seed)
    c = 1.1 * np.exp(np.cumsum(rng.normal(0, 3e-3, n)))
    o = np.r_[c[0], c[:-1]] * (1 + rng.normal(0, 1e-3, n))
    h, l = np.maximum(o, c) * (1 + abs(rng.normal(0, 2e-3, n))), np.minimum(o, c) * (1 - abs(rng.normal(0, 2e-3, n)))
    idx = pd.date_range("2026-01-01", periods=n, freq="1h", tz="UTC")
    return pd.DataFrame({"open": o, "high": h, "low": l, "close": c}, index=idx)


@pytest.mark.parametrize("family, members, kw", [
    ("ReversalCandles", (cd.engulfing, cd.pin_bar, cd.star), {"trend": 5}),
    ("MomentumCandles", (cd.soldiers, cd.marubozu, cd.inside_break), {}),
])
def test_a_family_fires_when_any_member_does(family, members, kw):
    """Edward, 2026-12-10: the six patterns as two families for the finder."""
    df = _random_candles()
    func = {"ReversalCandles": cd.reversal_candles, "MomentumCandles": cd.momentum_candles}[family]
    p = (df["open"], df["high"], df["low"], df["close"])
    got = func(*p)
    for side in (0, 1):
        want = np.zeros(len(df), bool)
        for m in members:
            want |= m(*p, **kw)[side].to_numpy() > 0
        np.testing.assert_array_equal(got[side].to_numpy() > 0, want)
        assert want.sum() > max(int((m(*p, **kw)[side].to_numpy() > 0).sum()) for m in members)   # more than any one
    held = func(*p, keep=5)[0].to_numpy()
    assert held.sum() >= got[0].to_numpy().sum() and set(np.flatnonzero(got[0].to_numpy() > 0)) <= set(np.flatnonzero(held > 0))
    ev = Evaluator(df)
    assert Condition.parse(f"{family}.bull above 0").evaluate(ev).sum() == int((got[0] > 0).sum())


def test_the_two_families_cover_every_candlestick_pattern_once():
    from marketstrategyboard.engine.registry import INDICATORS
    members = [m for ms in cd.CANDLE_FAMILIES.values() for m in ms]
    assert len(members) == len(set(members)) == 6
    assert all(m.upper() in INDICATORS for m in members)
    assert {"REVERSALCANDLES", "MOMENTUMCANDLES"} <= set(INDICATORS)


@pytest.mark.parametrize("func", [cd.engulfing, cd.pin_bar, cd.star, cd.soldiers, cd.marubozu, cd.inside_break,
                                  cd.reversal_candles, cd.momentum_candles])
def test_no_look_ahead_and_panels(func):
    rng = np.random.default_rng(2)
    c = 1.1 * np.exp(np.cumsum(rng.normal(0, 3e-3, 800)))
    o = np.r_[c[0], c[:-1]] * (1 + rng.normal(0, 1e-3, 800))
    h, l = np.maximum(o, c) * (1 + abs(rng.normal(0, 2e-3, 800))), np.minimum(o, c) * (1 - abs(rng.normal(0, 2e-3, 800)))
    idx = pd.date_range("2026-01-01", periods=800, freq="1h", tz="UTC")
    s = {k: pd.Series(v, index=idx) for k, v in zip("ohlc", (o, h, l, c))}
    full = func(s["o"], s["h"], s["l"], s["c"])
    part = func(*(s[k].iloc[:500] for k in "ohlc"))
    for f, p in zip(full, part):
        pd.testing.assert_series_equal(f.iloc[:500], p)
    panel = func(*(pd.DataFrame({"A": s[k], "B": s[k]}) for k in "ohlc"))
    np.testing.assert_array_equal(panel[0]["B"].to_numpy(), full[0].to_numpy())
    assert full[0].sum() + full[1].sum() > 0                     # it does fire on real-looking prices
