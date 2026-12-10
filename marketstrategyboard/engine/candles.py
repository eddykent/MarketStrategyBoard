"""Candlestick patterns (Kept #91, Edward 2026-11-27: "useful for breakouts in the same timeframe and for filters in
larger time frames").

Each returns (bull, bear): 1.0 on the candle that COMPLETES the pattern (its close is known), else 0. Sizes are in
ATR so one setting works on every instrument and timeframe. Reversal patterns (Engulfing, PinBar, Star) need a
prior move the other way: `trend` = the close must be below (bull) / above (bear) the close `trend` candles before
the pattern starts; 0 = no such check. `keep` holds each event on for that many candles, so as a FILTER
'Engulfing(...,5).bull above 0' on a higher timeframe means "a bullish engulfing in the last 5 candles"; 1 = the
event candle alone (like the divergences).

Vectorised: whole histories at once; a DataFrame (one column per pair) works the same as a Series. Strictly causal.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from marketstrategyboard.engine.indicators import Prices, atr


def _hold(x: Prices, keep: float) -> Prices:
    k = int(round(keep))
    x = x.astype(float)
    return x if k <= 1 else x.rolling(k, min_periods=1).max()


def _fell(close: Prices, trend: float, before: int) -> tuple[Prices, Prices]:
    """(had fallen, had risen): the close `before` candles ago vs the close `trend` candles before that."""
    t = int(round(trend))
    if t <= 0:
        true = close.notna()
        return true, true
    then, start = close.shift(before), close.shift(before + t)
    return then < start, then > start


def _out(bull: Prices, bear: Prices, keep: float, ok: Prices) -> tuple[Prices, Prices]:
    bull, bear = (bull & ok).astype(float), (bear & ok).astype(float)
    return _hold(bull, keep), _hold(bear, keep)


def engulfing(open_, high, low, close, min_body: float = 0.3, trend: float = 5, keep: float = 1, n: int = 14):
    """Bullish: after a fall, a down candle then an up candle whose BODY covers the previous body (opens at or below
    its close, closes at or above its open), at least `min_body` ATR. Bearish: the mirror after a rise."""
    a = atr(high, low, close, n)
    po, pc = open_.shift(1), close.shift(1)
    body = (close - open_).abs()
    big = body >= min_body * a
    bull = (pc < po) & (close > open_) & (open_ <= pc) & (close >= po) & big
    bear = (pc > po) & (close < open_) & (open_ >= pc) & (close <= po) & big
    down, up = _fell(close, trend, 1)
    return _out(bull & down, bear & up, keep, a.notna())


def pin_bar(open_, high, low, close, wick: float = 2.0, min_range: float = 0.5, trend: float = 5, keep: float = 1,
            n: int = 14):
    """Hammer (bull): after a fall, a lower wick at least `wick` x the body and at least 60% of the candle, the body
    in the top third; the candle at least `min_range` ATR tall. Shooting star (bear): the mirror after a rise."""
    a = atr(high, low, close, n)
    rng = (high - low)
    body = (close - open_).abs()
    top, bot = np.maximum(open_, close), np.minimum(open_, close)
    lower, upper = bot - low, high - top
    tall = rng >= min_range * a
    bull = (lower >= wick * body) & (lower >= 0.6 * rng) & (bot >= low + rng * 2 / 3) & tall
    bear = (upper >= wick * body) & (upper >= 0.6 * rng) & (top <= high - rng * 2 / 3) & tall
    down, up = _fell(close, trend, 0)
    return _out(bull & down, bear & up, keep, a.notna())


def star(open_, high, low, close, min_body: float = 0.5, small: float = 0.3, trend: float = 5, keep: float = 1,
         n: int = 14):
    """Morning star (bull): after a fall, a big down candle (>= `min_body` ATR), a small candle (body <= `small`
    ATR), then a big up candle closing past the middle of the first one's body. Evening star (bear): the mirror."""
    a = atr(high, low, close, n)
    o1, c1, o2, c2 = open_.shift(2), close.shift(2), open_.shift(1), close.shift(1)
    a1 = a.shift(2)
    big1 = (c1 - o1).abs() >= min_body * a1
    small2 = (c2 - o2).abs() <= small * a
    big3 = (close - open_).abs() >= min_body * a
    mid1 = (o1 + c1) / 2
    bull = big1 & (c1 < o1) & small2 & big3 & (close > open_) & (close > mid1)
    bear = big1 & (c1 > o1) & small2 & big3 & (close < open_) & (close < mid1)
    down, up = _fell(close, trend, 2)
    return _out(bull & down, bear & up, keep, a.notna() & a1.notna())


def soldiers(open_, high, low, close, min_body: float = 0.4, keep: float = 1, n: int = 14):
    """Three white soldiers (bull): three up candles in a row, each closing higher, each body >= `min_body` ATR and
    each opening inside the previous body. Three black crows (bear): the mirror."""
    a = atr(high, low, close, n)
    body = close - open_
    big = body.abs() >= min_body * a
    bull, bear = close.notna(), close.notna()
    for k in range(3):
        o, c, b = open_.shift(k), close.shift(k), big.shift(k, fill_value=False)
        bull = bull & (c > o) & b
        bear = bear & (c < o) & b
        if k < 2:
            po, pc = open_.shift(k + 1), close.shift(k + 1)
            bull = bull & (c > pc) & (o >= np.minimum(po, pc)) & (o <= np.maximum(po, pc))
            bear = bear & (c < pc) & (o >= np.minimum(po, pc)) & (o <= np.maximum(po, pc))
    return _out(bull, bear, keep, a.notna())


def marubozu(open_, high, low, close, min_body: float = 1.0, max_wick: float = 0.1, keep: float = 1, n: int = 14):
    """A strong candle with (almost) no wicks: body >= `min_body` ATR, each wick <= `max_wick` x the candle. Up =
    bull, down = bear. A momentum / breakout candle."""
    a = atr(high, low, close, n)
    rng = high - low
    top, bot = np.maximum(open_, close), np.minimum(open_, close)
    clean = ((high - top) <= max_wick * rng) & ((bot - low) <= max_wick * rng) & ((close - open_).abs() >= min_body * a)
    return _out(clean & (close > open_), clean & (close < open_), keep, a.notna())


def inside_break(open_, high, low, close, within: float = 3, keep: float = 1, n: int = 14):
    """Inside bar breakout: a candle whose high and low sit inside the previous ('mother') candle's, then, within
    `within` candles, the first close above the mother's high (bull) or below its low (bear). A classic breakout."""
    a = atr(high, low, close, n)
    w = max(1, int(round(within)))
    inside = (high <= high.shift(1)) & (low >= low.shift(1))
    mh, ml = high.shift(1).where(inside), low.shift(1).where(inside)       # the mother's range, on the inside candle
    bull = close.notna() & False
    bear = close.notna() & False
    for k in range(1, w + 1):
        h, l = mh.shift(k), ml.shift(k)
        # the first close beyond it: no earlier close since the inside bar broke the same way
        first_up, first_dn = close > h, close < l
        for j in range(1, k):
            first_up = first_up & ~(close.shift(j) > h)
            first_dn = first_dn & ~(close.shift(j) < l)
        bull = bull | first_up.fillna(False)
        bear = bear | first_dn.fillna(False)
    return _out(bull, bear, keep, a.notna())


# --- families (Edward, 2026-12-10: "add all candlestick patterns into their own family to reduce the search space",
# then "maybe make 2 families") ---------------------------------------------------------------------------------
# Like the chart-pattern families (Kept #159): the finder searches the two families instead of the six patterns one
# by one (fewer combinations, more trades per test). A family fires when ANY member does, each member with its own
# default sizes. The single patterns stay on the board for charts, strategies and tuning afterwards.
CANDLE_FAMILIES = {
    "ReversalCandles": ("Engulfing", "PinBar", "Star"),          # need a move the other way first
    "MomentumCandles": ("Soldiers", "Marubozu", "InsideBreak"),  # go with the move
}


def _any_of(parts: list, keep: float) -> tuple[Prices, Prices]:
    bull, bear = parts[0][0] > 0, parts[0][1] > 0
    for b, s in parts[1:]:
        bull, bear = bull | (b > 0), bear | (s > 0)
    return _hold(bull.astype(float), keep), _hold(bear.astype(float), keep)


def reversal_candles(open_, high, low, close, trend: float = 5, keep: float = 1, n: int = 14):
    """Any reversal candle: an engulfing candle, a pin bar (hammer / shooting star) or a morning / evening star,
    all with the same prior-move check `trend`. 1 on the candle that completes any of them."""
    p = (open_, high, low, close)
    return _any_of([engulfing(*p, trend=trend, n=n), pin_bar(*p, trend=trend, n=n), star(*p, trend=trend, n=n)], keep)


def momentum_candles(open_, high, low, close, keep: float = 1, n: int = 14):
    """Any momentum candle: three white soldiers / black crows, a marubozu or an inside-bar breakout. 1 on the
    candle that completes any of them."""
    p = (open_, high, low, close)
    return _any_of([soldiers(*p, n=n), marubozu(*p, n=n), inside_break(*p, n=n)], keep)
