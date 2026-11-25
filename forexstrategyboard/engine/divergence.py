"""Divergences between price and an oscillator (Kept #51, Edward 2026-11-25: "all possible divergences with a base
set from MACD and RSI").

Four kinds, each compared between two swing points of the same type (two lows, or two highs):

                      price                     oscillator          reads as
  bull (regular)      lower low                 higher low          selling is fading: reversal up
  bear (regular)      higher high               lower high          buying is fading: reversal down
  hidden_bull         higher low                lower low           pullback in an uptrend: continuation up
  hidden_bear         lower high                higher high         pullback in a downtrend: continuation down

How it stays honest (no look-ahead, same rules as patterns.py):
  * swing points are the usual pivots: a swing low at j is the lowest low of candles j-order..j+order (strictly
    below the ones before it), so it is only KNOWN at candle j + order. The event fires on that candle.
  * the oscillator's value at a swing is its extreme within `order // 2` candles of it (MACD in particular lags
    price by a candle or two); that window ends by j + order, so it's known by then too.
  * the earlier swing must be within `max_gap` candles; otherwise the two moves aren't related.

Outputs are 1 on the confirming candle, else 0. As a trigger: 'RSIDiv.bull above 0'. Usually paired with a zone
filter, e.g. 'RSI below 40' for a regular bull divergence (sells mirror both). As a FILTER (Kept #51 asks for
both), `keep` holds each event on for that many candles: 'RSIDiv(14,5,60,10).bull above 0' = "a bullish
divergence in the last 10 candles". keep = 1 (the default) is the event alone.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from forexstrategyboard.engine.indicators import _per_column, macd, rsi

ORDER, MAX_GAP = 5, 60
KINDS = ("bull", "bear", "hidden_bull", "hidden_bear")


def _swings(h: np.ndarray, lo: np.ndarray, order: int) -> list[tuple[int, int, int]]:
    """(confirmed at, swing candle, +1 high / -1 low) for every swing, in order of confirmation."""
    n, w = len(h), 2 * order + 1
    if n < w:
        return []
    hmax = pd.Series(h).rolling(w).max().to_numpy()
    lmin = pd.Series(lo).rolling(w).min().to_numpy()
    left_h = pd.Series(h).rolling(order).max().shift(1).to_numpy()
    left_l = pd.Series(lo).rolling(order).min().shift(1).to_numpy()
    i = np.arange(w - 1, n)
    j = i - order
    with np.errstate(invalid="ignore"):
        hi = i[(h[j] == hmax[i]) & (h[j] > left_h[j])]
        lw = i[(lo[j] == lmin[i]) & (lo[j] < left_l[j])]
    return sorted([(int(k), int(k) - order, 1) for k in hi] + [(int(k), int(k) - order, -1) for k in lw])


@_per_column
def divergence(high: pd.Series, low: pd.Series, osc: pd.Series, order: int = ORDER, max_gap: int = MAX_GAP,
               keep: int = 1):
    """bull, bear, hidden_bull, hidden_bear: 1 on the candle that confirms the second swing (and the keep - 1
    candles after it), else 0."""
    order, max_gap, keep = int(order), int(max_gap), max(1, int(keep))
    h, lo, o = high.to_numpy(float), low.to_numpy(float), osc.to_numpy(float)
    n = len(h)
    out = {k: np.zeros(n) for k in KINDS}
    near = max(0, order // 2)
    last: dict[int, tuple[int, float, float]] = {}        # kind -> (swing candle, price, oscillator)
    for at, j, kind in _swings(h, lo, order):
        window = o[max(0, j - near): j + near + 1]
        if not np.isfinite(window).any():
            continue
        price = h[j] if kind == 1 else lo[j]
        value = np.nanmax(window) if kind == 1 else np.nanmin(window)
        prev = last.get(kind)
        last[kind] = (j, price, value)
        if prev is None or j - prev[0] > max_gap:
            continue
        _, p0, v0 = prev
        if kind == -1:                                    # two lows
            if price < p0 and value > v0:
                out["bull"][at] = 1
            elif price > p0 and value < v0:
                out["hidden_bull"][at] = 1
        else:                                             # two highs
            if price > p0 and value < v0:
                out["bear"][at] = 1
            elif price < p0 and value > v0:
                out["hidden_bear"][at] = 1
    if keep > 1:
        out = {k: pd.Series(v).rolling(keep, min_periods=1).max().to_numpy() for k, v in out.items()}
    return tuple(pd.Series(out[k], index=high.index) for k in KINDS)


# --- the base set: RSI and MACD (line and histogram) ----------------------------------------------------------

def rsi_divergence(high, low, close, n: int = 14, order: int = ORDER, max_gap: int = MAX_GAP, keep: int = 1):
    return divergence(high, low, rsi(close, int(n)), order=order, max_gap=max_gap, keep=keep)


def macd_divergence(high, low, close, fast: int = 12, slow: int = 26, signal: int = 9, order: int = ORDER,
                    max_gap: int = MAX_GAP, keep: int = 1):
    line, _, _ = macd(close, int(fast), int(slow), int(signal))
    return divergence(high, low, line, order=order, max_gap=max_gap, keep=keep)


def macd_hist_divergence(high, low, close, fast: int = 12, slow: int = 26, signal: int = 9, order: int = ORDER,
                         max_gap: int = MAX_GAP, keep: int = 1):
    _, _, hist = macd(close, int(fast), int(slow), int(signal))
    return divergence(high, low, hist, order=order, max_gap=max_gap, keep=keep)
