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

from marketstrategyboard.engine.indicators import atr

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
        out = {"name": self.name, **{k: (round(v, 6) if isinstance(v, float) else v) for k, v in d.items()}}
        # The shared drawing format every pattern uses (see Found.to_dict).
        out["points"] = [[d["first"], out["first_price"]], [d["middle"], out["neckline"]],
                         [d["second"], out["second_price"]]]
        out["lines"] = [[[d["middle"], out["neckline"]], [d["fired"], out["neckline"]]]]
        out["metrics"] = {k: out[k] for k in ("height_atr", "mismatch_atr", "width", "balance", "break_atr")}
        return out


_FORMING_DOUBLE: list = []      # filled by the last double_extremes() call (see forming())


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
    _FORMING_DOUBLE.clear()
    for i in np.flatnonzero(shape_ok):
        top = k1[i] > 0
        neck, start = v2[i], known[i]
        stop = min(len(c), start + max_wait + 1)
        failed = False
        for t in range(start, stop):
            if (h[t] > extreme[i]) if top else (lo[t] < extreme[i]):
                failed = True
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
        else:
            # No break, no failure: still waiting at the end of the data, if its window is still open.
            if not failed and start <= len(c) - 1 and start + max_wait >= len(c) - 1:
                height = abs(((v1[i] + v3[i]) / 2) - neck)
                name = "Double top" if top else "Double bottom"
                _FORMING_DOUBLE.append(Found(
                    f"{name} (forming)", int(side[i]), idx[start],
                    ((idx[p1[i]], v1[i]), (idx[p2[i]], neck), (idx[p3[i]], v3[i])),
                    (((idx[p2[i]], neck), (idx[len(c) - 1], neck)),),
                    float(neck - height if top else neck + height),
                    {"height_atr": float(height / scale[i]), "mismatch_atr": float(abs(v1[i] - v3[i]) / scale[i]),
                     "width": int(p3[i] - p1[i]), "level": float(neck)}))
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


# =====================================================================================================
# More patterns (2026-11-23): triple tops/bottoms, head and shoulders, harmonics, trend patterns.
# All built on the same swing points, all with no look-ahead (a pattern is only usable once its
# last swing is confirmed), all sized in ATR, all drawn in one shared format (Found.to_dict).
# =====================================================================================================

from dataclasses import field  # noqa: E402
from hashlib import blake2b  # noqa: E402


@dataclass(frozen=True)
class Found:
    """One confirmed pattern, in the shared drawing format."""
    name: str                                  # e.g. "Head and shoulders", "Bullish Gartley"
    side: int                                  # +1 buy idea, -1 sell idea
    fired: pd.Timestamp                        # the candle that confirmed it
    points: tuple                              # ((time, price), ...) the swing points, in order
    lines: tuple = ()                          # (((t, p), (t, p)), ...) necklines / trend lines
    target: float = float("nan")
    metrics: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        def iso(t):
            return pd.Timestamp(t).isoformat()
        return {"name": self.name, "side": self.side, "fired": iso(self.fired),
                "points": [[iso(t), round(float(p), 6)] for t, p in self.points],
                "lines": [[[iso(a), round(float(pa), 6)], [iso(b), round(float(pb), 6)]]
                          for (a, pa), (b, pb) in self.lines],
                "target": None if np.isnan(self.target) else round(float(self.target), 6),
                "metrics": {k: round(float(v), 4) if isinstance(v, (float, np.floating)) else v
                            for k, v in self.metrics.items()}}


_CACHE: dict = {}


def _memo(kind: str, high: pd.Series, params: tuple, compute):
    """Several registry entries share one search (e.g. all trend patterns); run it once per series."""
    key = (kind, params, len(high), blake2b(high.to_numpy(float).tobytes(), digest_size=16).hexdigest())
    if key not in _CACHE:
        if len(_CACHE) > 512:
            _CACHE.clear()
        _CACHE[key] = compute()
    return _CACHE[key]


def _setup(high, low, close, order):
    piv = pivots(high, low, order)
    a = atr(high, low, close).to_numpy(float)
    arrays = tuple(piv[k].to_numpy() for k in ("pos", "kind", "price", "confirmed"))
    return piv, a, arrays


def _confirm(h, lo, c, start, level, side, invalid, max_wait):
    """First candle from `start` closing through `level(t)` in direction `side`, unless price makes a
    new extreme past `invalid` first (None = no invalidation). Returns the position or None."""
    for t in range(start, min(len(c), start + max_wait + 1)):
        if invalid is not None and ((lo[t] < invalid) if side > 0 else (h[t] > invalid)):
            return None
        if (c[t] > level(t)) if side > 0 else (c[t] < level(t)):
            return t
    return None


# --- triple tops/bottoms and head and shoulders (five swings) --------------------------------------------

def five_swing_shapes(high, low, close, order=ORDER, tolerance=TOLERANCE, depth=DEPTH,
                      max_width=int(MAX_WIDTH * 1.5), max_wait=MAX_WAIT) -> list:
    """Triple tops/bottoms and (inverse) head and shoulders: five alternating swings, confirmed by a
    close through the neckline (flat for triples, sloped through the two troughs for H&S)."""
    def compute():
        piv, a, (pos, kind, price, conf) = _setup(high, low, close, order)
        if len(piv) < 5:
            return [], []
        h, lo, c, idx = high.to_numpy(float), low.to_numpy(float), close.to_numpy(float), close.index
        found, forming = [], []
        for i in range(len(piv) - 4):
            p, k, v = pos[i:i + 5], kind[i:i + 5], price[i:i + 5]
            if not (k[0] == k[2] == k[4]) or p[4] - p[0] > max_width or p[4] - p[0] < 2 * MIN_WIDTH:
                continue
            scale = a[p[4]]
            if not np.isfinite(scale) or scale <= 0:
                continue
            top = k[0] > 0
            sgn = 1 if top else -1                      # work as if it's a top; flip for bottoms
            peaks, troughs = sgn * v[[0, 2, 4]], sgn * v[[1, 3]]
            side = -sgn
            if peaks.max() - peaks.min() <= tolerance * scale and peaks.min() - troughs.max() >= depth * scale:
                name = "Triple top" if top else "Triple bottom"
                neck = sgn * troughs.min()             # through the lowest trough (for a top)

                def level(t, n=neck):
                    return n
                height = abs(v[[0, 2, 4]].mean() - neck)
                metrics = {"height_atr": height / scale, "mismatch_atr": (peaks.max() - peaks.min()) / scale,
                           "width": int(p[4] - p[0])}
                line_start = (p[1], neck)
            elif (peaks[1] - max(peaks[0], peaks[2]) >= 0.5 * scale
                  and abs(peaks[0] - peaks[2]) <= 2 * tolerance * scale
                  and peaks[1] - troughs.max() >= depth * scale
                  and min(peaks[0], peaks[2]) > troughs.max()):
                name = "Head and shoulders" if top else "Inverse head and shoulders"
                slope = (v[3] - v[1]) / max(p[3] - p[1], 1)

                def level(t, b=v[1], s=slope, p1=p[1]):
                    return b + s * (t - p1)
                neck = level(p[2])
                height = abs(v[2] - neck)
                metrics = {"height_atr": height / scale, "shoulder_mismatch_atr": abs(v[0] - v[4]) / scale,
                           "head_above_atr": (peaks[1] - max(peaks[0], peaks[2])) / scale,
                           "neckline_slope_atr": slope * (p[4] - p[0]) / scale, "width": int(p[4] - p[0])}
                line_start = (p[1], v[1])
            else:
                continue
            extreme = sgn * peaks.max()
            t = _confirm(h, lo, c, conf[i + 4], level, side, extreme, max_wait)
            if t is None:
                if _pending(h, lo, c, int(conf[i + 4]), side, extreme, max_wait):
                    last = len(c) - 1
                    forming.append(Found(f"{name} (forming)", side, idx[int(conf[i + 4])],
                                         tuple((idx[p[j]], v[j]) for j in range(5)),
                                         (((idx[line_start[0]], line_start[1]), (idx[last], level(last))),),
                                         level(last) + side * height, metrics | {"level": float(level(last))}))
                continue
            at_fire = level(t)
            metrics["break_atr"] = abs(c[t] - at_fire) / scale
            found.append(Found(name, side, idx[t], tuple((idx[p[j]], v[j]) for j in range(5)),
                               (((idx[line_start[0]], line_start[1]), (idx[t], at_fire)),),
                               at_fire + side * height, metrics))
        return _unique(found), forming
    return _memo("five", high, (order, tolerance, depth, max_width, max_wait), compute)[0]


# --- harmonics (X, A, B, C, D) ------------------------------------------------------------------------------

# Ratios as in AIR (charting/harmonic_pattern.py), the standard ones. Ranges are (low, high); single
# values get HARMONIC_TOLERANCE either side. ab = AB/XA, bc = BC/AB, cd = CD/BC, ad = AD/XA.
# Cypher uses xc = XC/XA (C beyond A) and cd_xc = CD/XC instead.
HARMONIC_TOLERANCE = 0.05
HARMONICS = {
    "Gartley":   {"ab": (0.618, 0.886), "bc": (0.382, 0.886), "ad": 0.786, "cd": (1.13, 1.618)},
    "Bat":       {"ab": (0.382, 0.5), "bc": (0.382, 0.886), "ad": 0.886, "cd": (1.618, 2.618)},
    "Butterfly": {"ab": (0.786, 1.0), "bc": (0.382, 0.886), "ad": 1.27, "cd": (1.618, 2.24)},
    "Crab":      {"ab": (0.382, 0.618), "bc": (0.382, 0.886), "ad": 1.618, "cd": (2.24, 3.618)},
    "DeepCrab":  {"ab": (0.886, 1.0), "bc": (0.382, 0.886), "ad": 1.618, "cd": (2.24, 3.618)},
    "Cypher":    {"ab": (0.382, 0.618), "xc": (1.272, 1.414), "cd_xc": 0.786},
}
HARMONIC_NAMES = {"DeepCrab": "Deep Crab"}


def _within(x, rule, tol=HARMONIC_TOLERANCE):
    lo, hi = (rule - tol, rule + tol) if isinstance(rule, float) else (rule[0] - tol / 2, rule[1] + tol / 2)
    return (x >= lo) & (x <= hi)


def harmonics(high, low, close, order=3, min_leg_atr=1.0) -> list:
    """Every harmonic pattern, firing when its D point is confirmed (they're reversal setups at D).

    Vectorised: the ratios of every run of five swings are tested at once. A bullish pattern ends on a
    swing low at D (buy idea); a bearish one on a swing high.
    """
    def compute():
        piv, a, (pos, kind, price, conf) = _setup(high, low, close, order)
        if len(piv) < 5:
            return []
        idx = close.index
        win = np.lib.stride_tricks.sliding_window_view
        P, V, K, C = win(pos, 5), win(price.astype(float), 5), win(kind, 5), win(conf, 5)
        X, A, B, Cc, D = (V[:, j] for j in range(5))
        xa, ab, bc, cd = np.abs(A - X), np.abs(B - A), np.abs(Cc - B), np.abs(D - Cc)
        scale = a[np.clip(P[:, 4], 0, len(a) - 1)]
        with np.errstate(divide="ignore", invalid="ignore"):
            r = {"ab": ab / xa, "bc": bc / ab, "cd": cd / bc, "ad": np.abs(A - D) / xa,
                 "xc": np.abs(Cc - X) / xa, "cd_xc": cd / np.abs(Cc - X)}
            legs_ok = np.minimum.reduce([xa, ab, bc, cd]) >= min_leg_atr * scale
        base_ok = np.isfinite(scale) & (scale > 0) & legs_ok
        found = []
        for key, rules in HARMONICS.items():
            ok = base_ok.copy()
            for leg, rule in rules.items():
                ok &= _within(r[leg], rule)
            label = HARMONIC_NAMES.get(key, key)
            for i in np.flatnonzero(ok):
                side = 1 if K[i, 4] < 0 else -1        # D at a swing low: bullish
                d, aa = D[i], A[i]
                fired = min(int(C[i, 4]), len(idx) - 1)
                metrics = {f"{leg}_ratio": float(r[leg][i]) for leg in rules}
                metrics["xa_atr"] = float(xa[i] / scale[i])
                found.append(Found(f"{'Bullish' if side > 0 else 'Bearish'} {label}", side, idx[fired],
                                   tuple((idx[P[i, j]], V[i, j]) for j in range(5)),
                                   (((idx[P[i, 0]], X[i]), (idx[P[i, 2]], B[i])),
                                    ((idx[P[i, 2]], B[i]), (idx[P[i, 4]], d))),
                                   d + 0.618 * (aa - d), metrics))   # classic first target: 61.8% of AD
        return _unique(found)
    return _memo("harmonics", high, (order, min_leg_atr), compute)


# --- trend patterns: triangles, wedges, channels, rectangles --------------------------------------------------

TREND_CLASSES = ("Ascending triangle", "Descending triangle", "Symmetrical triangle", "Rising wedge",
                 "Falling wedge", "Rising channel", "Falling channel", "Rectangle", "Broadening formation")


def _masked_lines(x, y, mask):
    """Least-squares lines for many windows at once: row i fits y[i] against x[i] using only mask[i].

    Closed form (no loop over windows): slope = (n*Sxy - Sx*Sy) / (n*Sxx - Sx^2). Returns
    (slope, intercept, worst miss) per row. x is relative to each window's start for precision.
    """
    m = mask.astype(float)
    n = m.sum(1)
    sx, sy = (m * x).sum(1), (m * y).sum(1)
    sxx, sxy = (m * x * x).sum(1), (m * x * y).sum(1)
    denom = n * sxx - sx * sx
    with np.errstate(divide="ignore", invalid="ignore"):
        slope = np.where(denom != 0, (n * sxy - sx * sy) / denom, 0.0)
        intercept = (sy - slope * sx) / n
    miss = np.where(mask, np.abs(y - (slope[:, None] * x + intercept[:, None])), 0.0).max(1)
    return slope, intercept, miss


def trend_patterns(high, low, close, order=ORDER, swings=5, flat=0.5, fit=0.6, max_width=MAX_WIDTH,
                   max_wait=30) -> list:
    """Lines through the last few swing highs and lows, classified by their slopes (in ATR over the
    pattern's width), firing on the first close outside either line (the breakout's direction).

    The slope classifier (DESIGN.md, "Possible trend-pattern rewrite") replaces AIR's seven classes:
    lines converging = triangle or wedge, parallel = channel or rectangle, widening = broadening.
    Vectorised: every window of `swings` swing points is fitted and classified at once; only the
    (few) real candidates are then followed forward to their breakout.
    """
    def compute():
        piv, a, (pos, kind, price, conf) = _setup(high, low, close, order)
        if len(piv) < swings:
            return [], []
        h, lo, c, idx = high.to_numpy(float), low.to_numpy(float), close.to_numpy(float), close.index
        win = np.lib.stride_tricks.sliding_window_view
        P, K, V, C = win(pos, swings), win(kind, swings), win(price.astype(float), swings), win(conf, swings)
        start = P[:, :1].astype(float)
        X = P - start                                   # positions relative to each window's first swing
        width = X[:, -1]
        scale = a[np.clip(P[:, -1], 0, len(a) - 1)]
        sh, bh, mh = _masked_lines(X, V, K > 0)         # line through the swing highs
        sl, bl, ml = _masked_lines(X, V, K < 0)         # ... and through the swing lows
        with np.errstate(divide="ignore", invalid="ignore"):
            up, dn = sh * width / scale, sl * width / scale          # each line's rise over the width, in ATR
            gap_start, gap_end = bh - bl, (sh - sl) * width + bh - bl
            change = (gap_end - gap_start) / scale
            ok = ((width <= max_width) & (width >= 2 * MIN_WIDTH) & np.isfinite(scale) & (scale > 0)
                  & ((K > 0).sum(1) >= 2) & ((K < 0).sum(1) >= 2)
                  & (np.maximum(mh, ml) <= fit * scale) & (gap_end > 0.5 * scale))
        fu, fd = np.abs(up) < flat, np.abs(dn) < flat
        conv, widen = change < -flat, change > 2 * flat
        par = ~conv & ~widen
        cls = np.select(
            [conv & fu & (dn > 0), conv & fd & (up < 0), conv & (up < 0) & (dn > 0),
             conv & (up > 0) & (dn > 0), conv & (up < 0) & (dn < 0),
             widen & (up >= flat) & (dn <= -flat),            # a true megaphone: top rising AND bottom falling
             par & fu & fd, par & (up > 0) & (dn > 0), par & (up < 0) & (dn < 0)],
            ["Ascending triangle", "Descending triangle", "Symmetrical triangle", "Rising wedge",
             "Falling wedge", "Broadening formation", "Rectangle", "Rising channel", "Falling channel"],
            default="")
        found, forming = [], []
        for i in np.flatnonzero(ok & (cls != "")):
            p0 = int(P[i, 0])

            def upper(t, s=sh[i], b=bh[i], p0=p0):
                return s * (t - p0) + b

            def lower(t, s=sl[i], b=bl[i], p0=p0):
                return s * (t - p0) + b
            begin = int(C[i, -1])
            t_up = _confirm(h, lo, c, begin, upper, 1, None, max_wait)
            t_dn = _confirm(h, lo, c, begin, lower, -1, None, max_wait)
            if t_up is None and t_dn is None:
                if begin <= len(c) - 1 and begin + max_wait >= len(c) - 1:      # still inside its lines
                    last = len(c) - 1
                    forming.append(Found(f"{cls[i]} (forming)", 0, idx[begin],
                                         tuple((idx[P[i, j]], V[i, j]) for j in range(swings)),
                                         (((idx[p0], upper(p0)), (idx[last], upper(last))),
                                          ((idx[p0], lower(p0)), (idx[last], lower(last)))),
                                         float("nan"), {"class": str(cls[i]), "upper": float(upper(last)),
                                                        "lower": float(lower(last))}))
                continue
            side, t = (1, t_up) if t_dn is None or (t_up is not None and t_up < t_dn) else (-1, t_dn)
            line_at = upper(t) if side > 0 else lower(t)
            metrics = {"class": str(cls[i]), "upper_slope_atr": up[i], "lower_slope_atr": dn[i],
                       "narrowing_atr": -change[i], "fit_atr": max(mh[i], ml[i]) / scale[i], "width": int(width[i]),
                       "break_atr": abs(c[t] - line_at) / scale[i]}
            found.append(Found(f"{cls[i]} breakout {'up' if side > 0 else 'down'}", side, idx[t],
                               tuple((idx[P[i, j]], V[i, j]) for j in range(swings)),
                               (((idx[p0], upper(p0)), (idx[t], upper(t))),
                                ((idx[p0], lower(p0)), (idx[t], lower(t)))),
                               line_at + side * gap_start[i], metrics))
        return _unique(found), forming
    return _memo("trend", high, (order, swings, flat, fit, max_width, max_wait), compute)[0]


def _unique(found: list) -> list:
    """Overlapping windows can find the same pattern; keep one per (name, confirming candle)."""
    seen, out = set(), []
    for f in sorted(found, key=lambda f: f.fired):
        if (f.name, f.fired) not in seen:
            seen.add((f.name, f.fired))
            out.append(f)
    return out


# --- registry views: (bull, bear) event series for one family member ----------------------------------------

def _events(found: list, index, match) -> tuple:
    bull, bear = np.zeros(len(index)), np.zeros(len(index))
    hits = [f for f in found if match(f)]
    if hits:
        pos = index.get_indexer(pd.DatetimeIndex([f.fired for f in hits]))
        sides = np.array([f.side for f in hits])
        bull[pos[(sides > 0) & (pos >= 0)]] = 1.0
        bear[pos[(sides < 0) & (pos >= 0)]] = 1.0
    return pd.Series(bull, index=index), pd.Series(bear, index=index)


def _panel(func):
    """Let an event function take a panel (DataFrame, one column per instrument) too."""
    def wrapper(high, low, close, *params):
        if isinstance(close, pd.DataFrame):
            parts = [wrapper(high[c], low[c], close[c], *params) for c in close.columns]
            return tuple(pd.concat([p[j] for p in parts], axis=1, keys=close.columns) for j in range(2))
        return func(high, low, close, *params)
    return wrapper


SHAPE_FAMILIES = {"TripleExtreme": ("Triple bottom", "Triple top"),
                  "HeadShoulders": ("Inverse head and shoulders", "Head and shoulders")}


def shape_events(family: str):
    names = SHAPE_FAMILIES[family]

    def events(h, l, c, order=ORDER, tolerance=TOLERANCE, depth=DEPTH):
        return _events(five_swing_shapes(h, l, c, order, tolerance, depth), c.index, lambda f: f.name in names)
    return _panel(events)


def shape_draw(family: str):
    names = SHAPE_FAMILIES[family]
    return lambda c, order, tolerance, depth: [f.to_dict() for f in five_swing_shapes(
        c["high"], c["low"], c["close"], order, tolerance, depth) if f.name in names]


def harmonic_events(key: str):
    label = " " + HARMONIC_NAMES.get(key, key)

    def events(h, l, c, order=3):
        return _events(harmonics(h, l, c, order), c.index, lambda f: f.name.endswith(label))
    return _panel(events)


def harmonic_draw(key: str):
    label = " " + HARMONIC_NAMES.get(key, key)
    return lambda c, order: [f.to_dict() for f in harmonics(c["high"], c["low"], c["close"], order)
                             if f.name.endswith(label)]


def trend_events(cls: str):
    def events(h, l, c, order=ORDER):
        return _events(trend_patterns(h, l, c, order), c.index, lambda f: f.metrics.get("class") == cls)
    return _panel(events)


def trend_draw(cls: str):
    return lambda c, order: [f.to_dict() for f in trend_patterns(c["high"], c["low"], c["close"], order)
                             if f.metrics.get("class") == cls]


# --- families (Kept #159, Edward 2026-12-01: "merge chart patterns together for less combinations") -----------
# One registry entry per family: it fires when ANY member does (bull or bear), each search run once. The finder
# searches families instead of single patterns (fewer combinations, more trades per test); single patterns stay
# on the board for charts and for tuning afterwards.

TRIANGLES_WEDGES = ("Ascending triangle", "Descending triangle", "Symmetrical triangle", "Rising wedge",
                    "Falling wedge")
OTHER_TREND = tuple(c for c in TREND_CLASSES if c not in TRIANGLES_WEDGES)   # channels, rectangle, broadening
OTHER_SHAPES = tuple(n for names in SHAPE_FAMILIES.values() for n in names)   # triple tops/bottoms, head and shoulders
PATTERN_FAMILIES = {
    "TrianglesWedges": "Triangles and wedges: " + ", ".join(TRIANGLES_WEDGES).lower(),
    "Harmonics": "Harmonics: " + ", ".join(HARMONIC_NAMES.get(k, k) for k in HARMONICS),
    "OtherPatterns": "Other chart patterns: " + ", ".join(OTHER_SHAPES + OTHER_TREND).lower(),
}


def family_members() -> dict[str, list[str]]:
    """Each family's single-pattern registry names (as registry.py names them)."""
    tname = lambda c: c.title().replace(" ", "")                    # noqa: E731
    return {"TrianglesWedges": [tname(c) for c in TRIANGLES_WEDGES],
            "Harmonics": list(HARMONICS),
            "OtherPatterns": list(SHAPE_FAMILIES) + [tname(c) for c in OTHER_TREND]}


def _family_found(family: str, h, l, c, order, tolerance=TOLERANCE, depth=DEPTH) -> list:
    if family == "TrianglesWedges":
        return [f for f in trend_patterns(h, l, c, order) if f.metrics.get("class") in TRIANGLES_WEDGES]
    if family == "Harmonics":
        return list(harmonics(h, l, c, order))
    return ([f for f in five_swing_shapes(h, l, c, order, tolerance, depth) if f.name in OTHER_SHAPES]
            + [f for f in trend_patterns(h, l, c, order) if f.metrics.get("class") in OTHER_TREND])


def family_events(family: str):
    if family == "OtherPatterns":
        def events(h, l, c, order=ORDER, tolerance=TOLERANCE, depth=DEPTH):
            return _events(_family_found(family, h, l, c, order, tolerance, depth), c.index, lambda f: True)
    else:
        def events(h, l, c, order=3 if family == "Harmonics" else ORDER):
            return _events(_family_found(family, h, l, c, order), c.index, lambda f: True)
    return _panel(events)


def family_draw(family: str):
    if family == "OtherPatterns":
        return lambda c, order, tolerance, depth: [f.to_dict() for f in _family_found(
            family, c["high"], c["low"], c["close"], order, tolerance, depth)]
    return lambda c, order: [f.to_dict() for f in _family_found(family, c["high"], c["low"], c["close"], order)]


# --- quality metrics, grouped as in DESIGN.md ("Every pattern found gets quality metrics") ----------------

_GROUP_OF = {
    "mismatch_atr": "accuracy", "shoulder_mismatch_atr": "accuracy", "fit_atr": "accuracy", "balance": "accuracy",
    "height_atr": "clarity", "head_above_atr": "clarity", "xa_atr": "clarity",
    "break_atr": "breakout",
    "width": "shape", "class": "shape", "upper_slope_atr": "shape", "lower_slope_atr": "shape",
    "narrowing_atr": "shape", "neckline_slope_atr": "shape",
}
_HARMONIC_KEY = {HARMONIC_NAMES.get(k, k): k for k in HARMONICS}


def quality(d: dict, candles: pd.DataFrame) -> dict:
    """Grouped quality metrics for one found pattern (shared drawing format), from its candles.

    Everything uses only data up to the confirming candle (no look-ahead), so the metrics can be stored
    with each signal and mined later. (A "state" group that looked after the signal was dropped,
    2026-11-23: forming patterns are to be LOGGED when first seen instead; see DESIGN.md.)
    """
    idx = candles.index
    h, lo, c = (candles[k].to_numpy(float) for k in ("high", "low", "close"))
    a = atr(candles["high"], candles["low"], candles["close"]).to_numpy(float)
    fired = idx.get_indexer([pd.Timestamp(d["fired"])])[0]
    if fired < 0:
        return {}
    pts = [(idx.get_indexer([pd.Timestamp(t)])[0], float(p)) for t, p in d["points"]]
    pos = np.array([q for q, _ in pts])
    prices = np.array([p for _, p in pts])
    scale = a[fired] if np.isfinite(a[fired]) and a[fired] > 0 else np.nan
    side = d["side"]
    groups: dict[str, dict] = {g: {} for g in ("accuracy", "clarity", "context", "projection", "breakout",
                                                "shape")}
    for k, v in d.get("metrics", {}).items():
        groups[_GROUP_OF.get(k, "accuracy" if k.endswith("_ratio") else "shape")][k] = v

    # Accuracy: how evenly spaced the swings are in time (0 = perfectly even).
    gaps = np.diff(pos)
    if len(gaps) > 1 and gaps.mean() > 0:
        groups["accuracy"]["spacing_unevenness"] = float(gaps.std() / gaps.mean())
    # Harmonics: each ratio's distance from its ideal, in tolerance units (0 = textbook).
    label = d["name"].split(" ", 1)[1] if d["name"].startswith(("Bullish ", "Bearish ")) else None
    if label in _HARMONIC_KEY:
        errors = []
        for leg, rule in HARMONICS[_HARMONIC_KEY[label]].items():
            r = d.get("metrics", {}).get(f"{leg}_ratio")
            if r is None:
                continue
            if isinstance(rule, float):
                errors.append(abs(r - rule) / HARMONIC_TOLERANCE)
            else:
                errors.append(max(rule[0] - r, 0, r - rule[1]) / HARMONIC_TOLERANCE)
        if errors:
            groups["accuracy"]["ratio_error"] = float(np.mean(errors))

    # Clarity: the smallest swing (prominence) and closes that broke the pattern's lines inside it.
    if len(prices) > 1 and np.isfinite(scale):
        groups["clarity"]["smallest_swing_atr"] = float(np.abs(np.diff(prices)).min() / scale)
    inside = 0
    for (ta, pa), (tb, pb) in d.get("lines", []):
        ia, ib = idx.get_indexer([pd.Timestamp(ta)])[0], idx.get_indexer([pd.Timestamp(tb)])[0]
        if ia < 0 or ib <= ia:
            continue
        t = np.arange(ia, min(ib, fired))                  # before the confirming candle
        line = pa + (pb - pa) * (t - ia) / (ib - ia)
        inside += int(((c[t] < line) if side < 0 else (c[t] > line)).sum()) if len(d["lines"]) == 1 else 0
    if len(d.get("lines", [])) == 2:                       # trend patterns: closes outside either line
        (ua, upa), (ub, upb) = d["lines"][0]
        (la, lpa), (lb, lpb) = d["lines"][1]
        ia, ib = idx.get_indexer([pd.Timestamp(ua)])[0], idx.get_indexer([pd.Timestamp(ub)])[0]
        if ia >= 0 and ib > ia:
            t = np.arange(ia, min(ib, fired))
            upper = upa + (upb - upa) * (t - ia) / (ib - ia)
            lower = lpa + (lpb - lpa) * (t - ia) / (ib - ia)
            inside = int(((c[t] > upper) | (c[t] < lower)).sum())
    groups["clarity"]["closes_through_lines"] = inside

    # Context: the move INTO the pattern, over as many candles as the pattern is wide.
    width = int(pos[-1] - pos[0]) if len(pos) > 1 else 0
    start = int(pos[0])
    if width > 0 and start - width >= 0 and np.isfinite(scale):
        move = (c[start] - c[start - width]) / scale
        groups["context"]["prior_move_atr"] = float(move)
        groups["context"]["prior_trend"] = "up" if move > 2 else "down" if move < -2 else "none"

    # Projection: target, a stop just beyond the pattern's extreme, and the reward:risk between them.
    entry = c[fired]
    target = d.get("target")
    stop = float(prices.max()) if side < 0 else float(prices.min())
    if target is not None and np.isfinite(scale):
        groups["projection"]["target"] = float(target)
        groups["projection"]["target_atr"] = float(abs(target - entry) / scale)
        groups["projection"]["stop_beyond_pattern"] = stop
        risk = abs(entry - stop)
        if risk > 0 and (target - entry) * side > 0 and (entry - stop) * side > 0:
            groups["projection"]["reward_risk"] = float(abs(target - entry) / risk)

    # Breakout: the confirming candle's size, and for converging lines how close to the apex it broke.
    if np.isfinite(scale):
        groups["breakout"]["candle_atr"] = float((h[fired] - lo[fired]) / scale)
    if len(d.get("lines", [])) == 2:
        (ua, upa), (ub, upb) = d["lines"][0]
        (_, lpa), (_, lpb) = d["lines"][1]
        ia, ib = idx.get_indexer([pd.Timestamp(ua)])[0], idx.get_indexer([pd.Timestamp(ub)])[0]
        if ib > ia >= 0:
            gap_a, gap_b = upa - lpa, upb - lpb
            # converging: where would the lines meet? Lines that start together (gap_a = 0) or crossed (< 0) have no
            # apex ahead: it divided by zero and filled the log with warnings (Kept #261, 2 Dec 2026)
            if gap_a > 0 and gap_b < gap_a:
                apex = ia + (ib - ia) * gap_a / (gap_a - gap_b)
                groups["breakout"]["apex_fraction"] = float((fired - ia) / (apex - ia))

    return {g: v for g, v in groups.items() if v}


# --- forming patterns: shapes spotted but not yet confirmed (logged when first seen) -----------------------

def _pending(h, lo, c, start, side, invalid, max_wait) -> bool:
    """Known by `start`, not invalidated since, and its waiting window still open at the last candle.
    (Called when no confirmation was found up to the end of the data.)"""
    last = len(c) - 1
    if start > last or start + max_wait < last:
        return False
    seg_h, seg_l = h[start:], lo[start:]
    if invalid is not None and ((seg_l < invalid).any() if side > 0 else (seg_h > invalid).any()):
        return False
    return True


# How strict "forming" is (Edward, 2026-11-23: it was much too sensitive). A forming pattern must be
# close to confirming, fresh, and substantial.
FORMING_NEAR_ATR = 1.0          # last close within this many ATR of the line it must close through
FORMING_NEAR_LINE_ATR = 0.5     # trend patterns: within this of either line
FORMING_MAX_AGE = MAX_WAIT // 2  # shape became known at most this many candles ago
FORMING_MIN_HEIGHT_ATR = 2.0    # shapes at least this tall


def forming(high, low, close, order: int = ORDER) -> list[dict]:
    """Patterns whose shape is known but which haven't confirmed yet, as of the last candle, and are
    worth watching: near their line, fresh and substantial (see the FORMING_* settings).

    Same searches as the confirmed patterns (memoised, so no extra work after a scan). Harmonics are
    complete at D, so they never "form"; broadening formations widen rather than coil, so they're left
    out. Trend patterns don't know their direction until they break: side 0.
    Each item: {pattern, side, known_time, level, distance_atr, drawing}.
    """
    if len(close) < 20:
        return []
    double_extremes(high, low, close, order)
    items = list(_FORMING_DOUBLE) + _five_forming(high, low, close, order) + _trend_forming(high, low, close, order)
    a = atr(high, low, close).to_numpy(float)
    scale, last_close, last = a[-1], float(close.iloc[-1]), len(close) - 1
    if not np.isfinite(scale) or scale <= 0:
        return []
    known_pos = close.index.get_indexer(pd.DatetimeIndex([f.fired for f in items])) if items else []
    out = []
    for f, kp in zip(items, known_pos):
        m = f.metrics
        if kp < 0 or last - kp > FORMING_MAX_AGE or m.get("class") == "Broadening formation":
            continue
        if "level" in m:                                   # shapes: near the neckline, tall enough
            distance = abs(last_close - m["level"]) / scale
            if distance > FORMING_NEAR_ATR or m.get("height_atr", 0) < FORMING_MIN_HEIGHT_ATR:
                continue
        else:                                              # trend patterns: coiling near one of its lines
            distance = min(abs(last_close - m["upper"]), abs(last_close - m["lower"])) / scale
            if distance > FORMING_NEAR_LINE_ATR or not (m["lower"] < last_close < m["upper"]):
                continue
        level = m.get("level")
        out.append({"pattern": f.name, "side": f.side, "known_time": f.fired.isoformat(),
                    "level": None if level is None else float(level), "distance_atr": round(float(distance), 3),
                    "drawing": f.to_dict()})
    return out


def _five_forming(high, low, close, order):
    five_swing_shapes(high, low, close, order)            # make sure the memo is filled
    key_params = (order, TOLERANCE, DEPTH, int(MAX_WIDTH * 1.5), MAX_WAIT)
    return _memo("five", high, key_params, lambda: ([], []))[1]


def _trend_forming(high, low, close, order):
    trend_patterns(high, low, close, order)
    return _memo("trend", high, (order, 5, 0.5, 0.6, MAX_WIDTH, 30), lambda: ([], []))[1]
