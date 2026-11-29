"""Divergences between price and an oscillator (Kept #51, Edward 2026-11-25: "all possible divergences with a base
set from MACD and RSI"; Stochastic and CCI added the same evening).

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

Charts: each indicator's `overlay` draws the divergences as a line joining the two swings on the price chart
(blue for bull, red for bear; hidden ones are labelled so), with the oscillator's two values in the hover.
"""

from __future__ import annotations

from typing import Iterator

import numpy as np
import pandas as pd

from marketstrategyboard.engine.indicators import _per_column, cci, macd, rsi, stochastic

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


def _found(h: np.ndarray, lo: np.ndarray, o: np.ndarray, order: int, max_gap: int) -> Iterator[tuple]:
    """Every divergence: (kind, confirmed at, first swing, second swing, first price, second price,
    oscillator at the first, oscillator at the second). The one place the rules live."""
    near = max(0, order // 2)
    last: dict[int, tuple[int, float, float]] = {}        # +1 / -1 -> (swing candle, price, oscillator)
    for at, j, side in _swings(h, lo, order):
        window = o[max(0, j - near): j + near + 1]
        if not np.isfinite(window).any():
            continue
        price = h[j] if side == 1 else lo[j]
        value = float(np.nanmax(window) if side == 1 else np.nanmin(window))
        prev = last.get(side)
        last[side] = (j, price, value)
        if prev is None or j - prev[0] > max_gap:
            continue
        j0, p0, v0 = prev
        kind = None
        if side == -1:                                    # two lows
            kind = "bull" if price < p0 and value > v0 else "hidden_bull" if price > p0 and value < v0 else None
        else:                                             # two highs
            kind = "bear" if price > p0 and value < v0 else "hidden_bear" if price < p0 and value > v0 else None
        if kind:
            yield kind, at, j0, j, p0, price, v0, value


@_per_column
def divergence(high: pd.Series, low: pd.Series, osc: pd.Series, order: int = ORDER, max_gap: int = MAX_GAP,
               keep: int = 1):
    """bull, bear, hidden_bull, hidden_bear: 1 on the candle that confirms the second swing (and the keep - 1
    candles after it), else 0."""
    order, max_gap, keep = int(order), int(max_gap), max(1, int(keep))
    h, lo, o = high.to_numpy(float), low.to_numpy(float), osc.to_numpy(float)
    out = {k: np.zeros(len(h)) for k in KINDS}
    for kind, at, *_ in _found(h, lo, o, order, max_gap):
        out[kind][at] = 1
    if keep > 1:
        out = {k: pd.Series(v).rolling(keep, min_periods=1).max().to_numpy() for k, v in out.items()}
    return tuple(pd.Series(out[k], index=high.index) for k in KINDS)


def drawings(high: pd.Series, low: pd.Series, osc: pd.Series, label: str, order: int = ORDER,
             max_gap: int = MAX_GAP) -> list[dict]:
    """The divergences in the shared drawing format (patterns.Pattern.to_dict): a line between the two swings."""
    order, max_gap = int(order), int(max_gap)
    t = high.index
    out = []
    for kind, at, j0, j, p0, p, v0, v in _found(high.to_numpy(float), low.to_numpy(float), osc.to_numpy(float),
                                                order, max_gap):
        side = 1 if kind.endswith("bull") else -1
        name = f"{'Hidden b' if kind.startswith('hidden') else 'B'}{'ullish' if side == 1 else 'earish'} {label} divergence"
        out.append({"name": name, "side": side, "fired": t[at].isoformat(), "target": None,
                    "points": [[t[j0].isoformat(), float(p0)], [t[j].isoformat(), float(p)]], "lines": [],
                    "metrics": {f"{label} first": round(v0, 2), f"{label} second": round(v, 2),
                                "candles apart": int(j - j0)}})
    return out


# --- the oscillators: RSI and MACD (line and histogram) are the base set; Stochastic and CCI added -----------------

def _rsi(high, low, close, n=14):
    return rsi(close, int(n))


def _macd_line(high, low, close, fast=12, slow=26, signal=9):
    return macd(close, int(fast), int(slow), int(signal))[0]


def _macd_hist(high, low, close, fast=12, slow=26, signal=9):
    return macd(close, int(fast), int(slow), int(signal))[2]


def _stoch(high, low, close, n=14, smooth=3):
    return stochastic(high, low, close, int(n), int(smooth))


def _cci(high, low, close, n=20):
    return cci(high, low, close, int(n))


# name -> (oscillator, how many of the parameters are its own, label on charts)
OSCILLATORS = {"rsi": (_rsi, 1, "RSI"), "macd": (_macd_line, 3, "MACD"), "macd_hist": (_macd_hist, 3, "MACD histogram"),
               "stoch": (_stoch, 2, "Stochastic"), "cci": (_cci, 1, "CCI")}


def events_for(which: str):
    """The registry function for one oscillator's divergences: (high, low, close, *osc params, order, max_gap, keep)."""
    osc, k, _ = OSCILLATORS[which]

    def compute(high, low, close, *params):
        own, rest = params[:k], params[k:]
        order, max_gap, keep = (list(rest) + [ORDER, MAX_GAP, 1][len(rest):])[:3]
        return divergence(high, low, osc(high, low, close, *own), order=order, max_gap=max_gap, keep=keep)
    compute.__name__ = f"{which}_divergence"
    return compute


def overlay_for(which: str):
    """The chart overlay for one oscillator's divergences: (candles, *params) -> drawings."""
    osc, k, label = OSCILLATORS[which]

    def draw(candles, *params):
        own, rest = params[:k], params[k:]
        order, max_gap = (list(rest) + [ORDER, MAX_GAP][len(rest):])[:2]
        h, lo, c = candles["high"], candles["low"], candles["close"]
        return drawings(h, lo, osc(h, lo, c, *own), label, order, max_gap)
    draw.context = lambda *params: CONTEXT[which](*(int(x) for x in params[:k]))   # the oscillator's own panel
    return draw


# the oscillator series a divergence is about, so charts show its panel next to the line on price
CONTEXT = {"rsi": lambda n: f"RSI({n})", "macd": lambda f, s, g: f"MACD({f},{s},{g}).line",
           "macd_hist": lambda f, s, g: f"MACD({f},{s},{g}).hist", "stoch": lambda n, m: f"Stochastic({n},{m})",
           "cci": lambda n: f"CCI({n})"}


rsi_divergence = events_for("rsi")
macd_divergence = events_for("macd")
macd_hist_divergence = events_for("macd_hist")
stoch_divergence = events_for("stoch")
cci_divergence = events_for("cci")
