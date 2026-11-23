"""Chart patterns, starting with double tops and bottoms (v0.3).

How it works, in three steps:
  1. Swing points (pivots): a swing high is a candle whose high is the highest of the `order`
     candles either side of it. It's only KNOWN `order` candles later, once price has come
     down on the right side too, so every pivot carries the time it was confirmed and nothing
     here ever uses a pivot before then (no look-ahead).
  2. Shapes: a double top is swing high, swing low, swing high, with the two highs within
     `tolerance` ATR of each other and the low (the neckline) at least `depth` ATR below them.
  3. Confirmation: the pattern fires on the first close below the neckline after the second
     high is confirmed, as long as price hasn't made a new high above the peaks first and it
     happens within `max_wait` candles.
A double bottom is the same, upside down.

Sizes are measured in ATR, so the same settings work on every pair, timeframe and (later)
on stocks. Each pattern also gets quality metrics (see `Pattern`), shown in the free app.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd

from forexstrategyboard.engine.indicators import atr

ORDER, TOLERANCE, DEPTH = 5, 0.5, 1.5
MIN_WIDTH, MAX_WIDTH, MAX_WAIT = 8, 150, 40


# --- 1. swing points -------------------------------------------------------------------------

def pivots(high: pd.Series, low: pd.Series, order: int = ORDER) -> pd.DataFrame:
    """Every swing high and low, with when it was confirmed.

    Columns: pos (candle position), kind (+1 high, -1 low), price, confirmed (position at which
    it became known = pos + order). Sorted by pos, alternating high/low: if two of the same kind
    come in a row, only the more extreme one is kept (the dip between them wasn't a swing).
    Vectorised: one rolling max/min over the whole history.
    """
    h, lo = high.to_numpy(float), low.to_numpy(float)
    n, w = len(h), 2 * order + 1
    if n < w:
        return pd.DataFrame(columns=["pos", "kind", "price", "confirmed"])
    hmax = pd.Series(h).rolling(w).max().to_numpy()
    lmin = pd.Series(lo).rolling(w).min().to_numpy()
    centre = np.arange(n) - order                       # the candle each full window is centred on
    ok = centre >= 0
    # A swing high: the centre candle is the window's max, and strictly above the candles to its
    # left (so a flat top counts once, at its first candle).
    left_h = pd.Series(h).rolling(order).max().shift(1).to_numpy()
    left_l = pd.Series(lo).rolling(order).min().shift(1).to_numpy()
    is_h = ok & (h[np.clip(centre, 0, None)] == hmax) & (h[np.clip(centre, 0, None)] > left_h[np.clip(centre, 0, None)])
    is_l = ok & (lo[np.clip(centre, 0, None)] == lmin) & (lo[np.clip(centre, 0, None)] < left_l[np.clip(centre, 0, None)])

    rows = [(c - order, 1, h[c - order], c) for c in np.flatnonzero(is_h)]
    rows += [(c - order, -1, lo[c - order], c) for c in np.flatnonzero(is_l)]
    rows.sort()
    alternating: list[tuple] = []
    for r in rows:
        if alternating and alternating[-1][1] == r[1]:
            prev = alternating[-1]
            if (r[2] > prev[2]) if r[1] == 1 else (r[2] < prev[2]):
                alternating[-1] = r                     # keep the more extreme of the two
            continue
        alternating.append(r)
    return pd.DataFrame(alternating, columns=["pos", "kind", "price", "confirmed"])


# --- 2 & 3. double tops and bottoms ------------------------------------------------------------

@dataclass(frozen=True)
class Pattern:
    """One confirmed double top (side -1) or double bottom (side +1). Times are candle open times."""
    side: int                 # +1 double bottom (buy idea), -1 double top (sell idea)
    first: pd.Timestamp       # first peak/trough
    middle: pd.Timestamp      # the swing between them (the neckline)
    second: pd.Timestamp
    fired: pd.Timestamp       # the candle that closed through the neckline
    first_price: float
    second_price: float
    neckline: float
    target: float             # neckline +/- the pattern height: the classic measured move
    # quality metrics, in ATR at the second peak (so they compare across pairs and timeframes)
    height_atr: float         # how far the peaks are from the neckline
    mismatch_atr: float       # how far apart the two peaks are (0 = perfectly level)
    width: int                # candles from first to second peak
    balance: float            # (first -> middle) / (middle -> second) in candles; 1 = symmetrical
    break_atr: float          # how far beyond the neckline the confirming candle closed

    @property
    def name(self) -> str:
        return "Double bottom" if self.side > 0 else "Double top"

    def to_dict(self) -> dict:
        d = asdict(self)
        for k in ("first", "middle", "second", "fired"):
            d[k] = d[k].isoformat()
        return {"name": self.name, **{k: (round(v, 6) if isinstance(v, float) else v) for k, v in d.items()}}


def double_extremes(high: pd.Series, low: pd.Series, close: pd.Series, order: int = ORDER,
                    tolerance: float = TOLERANCE, depth: float = DEPTH, min_width: int = MIN_WIDTH,
                    max_width: int = MAX_WIDTH, max_wait: int = MAX_WAIT) -> list[Pattern]:
    """Every confirmed double top and bottom in one instrument's history, oldest first."""
    piv = pivots(high, low, order)
    if len(piv) < 3:
        return []
    h, lo, c = high.to_numpy(float), low.to_numpy(float), close.to_numpy(float)
    a = atr(high, low, close).to_numpy(float)
    idx = high.index
    pos, kind, price, conf = (piv[k].to_numpy() for k in ("pos", "kind", "price", "confirmed"))

    # Every run of three consecutive swings, as arrays (vectorised shape test).
    p1, p2, p3 = pos[:-2], pos[1:-1], pos[2:]
    k1, k3 = kind[:-2], kind[2:]
    v1, v2, v3 = price[:-2], price[1:-1], price[2:]
    known = conf[2:]                                    # the shape is only known once the 3rd swing is
    scale = a[np.clip(p3, 0, len(a) - 1)]
    side = -k1                                          # peaks (+1) make a top: a sell idea (-1)
    extreme = np.where(k1 > 0, np.maximum(v1, v3), np.minimum(v1, v3))
    level = np.where(k1 > 0, np.minimum(v1, v3), np.maximum(v1, v3))
    shape_ok = ((k1 == k3) & np.isfinite(scale) & (scale > 0)
                & (np.abs(v1 - v3) <= tolerance * scale)
                & (np.abs(level - v2) >= depth * scale)
                & (p3 - p1 >= min_width) & (p3 - p1 <= max_width))

    found = []
    for i in np.flatnonzero(shape_ok):
        top = k1[i] > 0
        neck, start = v2[i], known[i]
        stop = min(len(c), start + max_wait + 1)
        for t in range(start, stop):
            if (h[t] > extreme[i]) if top else (lo[t] < extreme[i]):
                break                                   # a new extreme first: the pattern failed
            if (c[t] < neck) if top else (c[t] > neck):
                height = abs(((v1[i] + v3[i]) / 2) - neck)
                found.append(Pattern(
                    side=int(side[i]), first=idx[p1[i]], middle=idx[p2[i]], second=idx[p3[i]], fired=idx[t],
                    first_price=float(v1[i]), second_price=float(v3[i]), neckline=float(neck),
                    target=float(neck - height if top else neck + height),
                    height_atr=float(height / scale[i]), mismatch_atr=float(abs(v1[i] - v3[i]) / scale[i]),
                    width=int(p3[i] - p1[i]), balance=float((p2[i] - p1[i]) / max(p3[i] - p2[i], 1)),
                    break_atr=float(abs(c[t] - neck) / scale[i]),
                ))
                break
    # One pattern can't fire twice on the same candle for the same side (overlapping triples).
    seen, unique = set(), []
    for p in found:
        if (p.side, p.fired) not in seen:
            seen.add((p.side, p.fired))
            unique.append(p)
    return sorted(unique, key=lambda p: p.fired)


# --- the registry's view: event series, usable in conditions ---------------------------------------

def double_extreme_events(high, low, close, order: int = ORDER, tolerance: float = TOLERANCE,
                          depth: float = DEPTH):
    """(bottom, top): 1.0 on the candle a double bottom / top is confirmed, else 0.0.

    Works on one instrument (Series) or a panel (DataFrame, one column each).
    """
    if isinstance(close, pd.DataFrame):
        parts = [double_extreme_events(high[col], low[col], close[col], order, tolerance, depth)
                 for col in close.columns]
        return (pd.concat([b for b, _ in parts], axis=1, keys=close.columns),
                pd.concat([t for _, t in parts], axis=1, keys=close.columns))
    bottom = pd.Series(0.0, index=close.index)
    top = pd.Series(0.0, index=close.index)
    for p in double_extremes(high, low, close, order, tolerance, depth):
        (bottom if p.side > 0 else top).loc[p.fired] = 1.0
    return bottom, top
