"""Levels, ICT price-action concepts and cycles (Edward's ideas list, 2026-11-24). All from candles only.

Every function works on one instrument's series (and on panels via `_per_column`), uses completed candles
only, and never looks ahead: a value at candle i uses candles up to and including i.

  pivots_daily      classic floor pivots from the PREVIOUS trading day (17:00 New York sessions)
  pivots_weekly / pivots_monthly   the same from the previous week / month
  camarilla, fib_pivots           Camarilla and Fibonacci pivots from the previous day
  support_resistance  zones from confirmed swing highs/lows (clustered within a fraction of ATR), the nearest
                    support below and resistance above, their distance (ATR) and strength (touches)
  fvg               fair value gaps (ICT): a three-candle gap, at least `min_atr` x ATR wide
  liquidity_sweep   a stop hunt: price takes out the n-candle low (high) but CLOSES back above (below) it
  break_of_structure  a close through the last CONFIRMED swing high (low): the market structure turns
  order_block       the last opposite candle before a displacement (a strong candle that breaks structure)
  cycle             dominant cycle length and its phase (rolling Fourier transform), sine/lead lines
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from numpy.lib.stride_tricks import sliding_window_view

from marketstrategyboard.engine.indicators import _per_column, atr
from marketstrategyboard.engine.resample import _session_keys

Prices = pd.Series | pd.DataFrame


# ---- daily pivots --------------------------------------------------------------------------------------

def _previous_period(high: pd.Series, low: pd.Series, close: pd.Series, period: str = "D"):
    """High, low and close of the PREVIOUS trading day / week / month (17:00 New York sessions), for each candle.
    Candles as long as the period (or longer) use the candle before."""
    idx = high.index
    step = (idx[1:] - idx[:-1]).min() if len(idx) > 1 else pd.Timedelta(days=1)
    span = {"D": pd.Timedelta(hours=20), "W": pd.Timedelta(days=6), "M": pd.Timedelta(days=27)}[period]
    if step >= span:
        return high.shift(1), low.shift(1), close.shift(1)
    day = _session_keys(idx, "D")
    keys = day if period == "D" else (day - pd.to_timedelta(day.day_of_week, unit="D") if period == "W"
                                      else day.to_period("M").to_timestamp())
    g = pd.DataFrame({"h": high.to_numpy(), "l": low.to_numpy(), "c": close.to_numpy()}, index=keys)
    agg = g.groupby(level=0).agg(h=("h", "max"), l=("l", "min"), c=("c", "last"))
    prev = agg.shift(1)                                    # the previous period, known all of this one
    return tuple(pd.Series(prev[k].reindex(keys).to_numpy(), index=idx) for k in ("h", "l", "c"))


def _classic(hh, ll, cc):
    p = (hh + ll + cc) / 3
    rng = hh - ll
    return p, 2 * p - ll, p + rng, hh + 2 * (p - ll), 2 * p - hh, p - rng, ll - 2 * (hh - p)


@_per_column
def pivots_weekly(high: pd.Series, low: pd.Series, close: pd.Series):
    """Classic floor pivots from the previous trading WEEK."""
    return _classic(*_previous_period(high, low, close, "W"))


@_per_column
def pivots_monthly(high: pd.Series, low: pd.Series, close: pd.Series):
    """Classic floor pivots from the previous MONTH."""
    return _classic(*_previous_period(high, low, close, "M"))


@_per_column
def camarilla(high: pd.Series, low: pd.Series, close: pd.Series):
    """Camarilla levels from the previous day: R/S n = C +/- (H - L) x 1.1 / (12, 6, 4, 2). Tighter than floor
    pivots; R3/S3 are classic reversal levels, R4/S4 breakout levels."""
    hh, ll, cc = _previous_period(high, low, close, "D")
    rng = (hh - ll) * 1.1
    return (cc + rng / 12, cc + rng / 6, cc + rng / 4, cc + rng / 2,
            cc - rng / 12, cc - rng / 6, cc - rng / 4, cc - rng / 2)


@_per_column
def fib_pivots(high: pd.Series, low: pd.Series, close: pd.Series):
    """Fibonacci pivots from the previous day: P = (H + L + C) / 3, R/S = P +/- (0.382, 0.618, 1.0) x (H - L)."""
    hh, ll, cc = _previous_period(high, low, close, "D")
    p, rng = (hh + ll + cc) / 3, hh - ll
    return p, p + 0.382 * rng, p + 0.618 * rng, p + rng, p - 0.382 * rng, p - 0.618 * rng, p - rng


@_per_column
def pivots_daily(high: pd.Series, low: pd.Series, close: pd.Series):
    """P = (H + L + C) / 3 of the previous trading day; R1 = 2P - L, S1 = 2P - H, R2 = P + (H - L),
    S2 = P - (H - L), R3 = H + 2(P - L), S3 = L - 2(H - P). Trading days run 17:00 to 17:00 New York.
    On daily or longer candles, each candle uses the one before it."""
    hh, ll, cc = _previous_period(high, low, close, "D")
    p = (hh + ll + cc) / 3
    rng = hh - ll
    return p, 2 * p - ll, p + rng, hh + 2 * (p - ll), 2 * p - hh, p - rng, ll - 2 * (hh - p)



# ---- support and resistance zones ------------------------------------------------------------------

def _swing_events(high: np.ndarray, low: np.ndarray, order: int) -> list[tuple[int, float]]:
    """(candle where the swing is CONFIRMED, price) for every swing high and low: a swing at j is the extreme of
    candles j-order..j+order, strictly beyond the ones before it, and known at j + order (never earlier)."""
    n, w = len(high), 2 * order + 1
    if n < w:
        return []
    hmax = pd.Series(high).rolling(w).max().to_numpy()
    lmin = pd.Series(low).rolling(w).min().to_numpy()
    left_h = pd.Series(high).rolling(order).max().shift(1).to_numpy()
    left_l = pd.Series(low).rolling(order).min().shift(1).to_numpy()
    i = np.arange(w - 1, n)
    j = i - order
    hi = i[(high[j] == hmax[i]) & (high[j] > left_h[j])]
    lo = i[(low[j] == lmin[i]) & (low[j] < left_l[j])]
    return sorted([(int(k), float(high[k - order])) for k in hi] + [(int(k), float(low[k - order])) for k in lo])


@_per_column
def support_resistance(high: pd.Series, low: pd.Series, close: pd.Series, order: int = 5, lookback: int = 300,
                       tolerance: float = 0.25, min_touches: int = 2, n: int = 14):
    """Support and resistance zones from confirmed swing highs and lows of the last `lookback` candles. Swing
    prices within `tolerance` x ATR of each other merge into one zone (its price = their mean, strength = how many
    swings). A zone below the close is support, above it resistance: a broken resistance becomes support by
    itself. Outputs: support and resistance (the nearest zones with at least `min_touches`), their distance from
    the close in ATR, and their strength. Strictly causal: a swing only counts from the candle that confirms it."""
    h, lo, c = high.to_numpy(float), low.to_numpy(float), close.to_numpy(float)
    a = atr(high, low, close, n).to_numpy(float)
    m = len(c)
    sup, res, sstr, rstr = (np.full(m, np.nan) for _ in range(4))
    events = _swing_events(h, lo, order)
    # the zone list changes only when a swing is confirmed or drops out of the lookback: recompute there
    changes = sorted({e for e, _ in events} | {e + lookback for e, _ in events if e + lookback < m})
    bounds = changes + [m]
    for b0, b1 in zip(bounds, bounds[1:]):
        active = [p for e, p in events if e <= b0 < e + lookback]
        tol = tolerance * a[b0] if np.isfinite(a[b0]) else np.nan
        if len(active) < min_touches or not np.isfinite(tol):
            continue
        ps = np.sort(np.array(active))
        groups = np.split(ps, np.flatnonzero(np.diff(ps) > tol) + 1)
        zones = np.array([g.mean() for g in groups])
        counts = np.array([len(g) for g in groups])
        keep = counts >= min_touches
        if not keep.any():
            continue
        zones, counts = zones[keep], counts[keep]
        cc = c[b0:b1]
        k = np.searchsorted(zones, cc, side="right")            # zones[:k] are at or below the close
        has_s, has_r = k > 0, k < len(zones)
        rows = np.arange(b0, b1)
        sup[rows[has_s]], sstr[rows[has_s]] = zones[k[has_s] - 1], counts[k[has_s] - 1]
        res[rows[has_r]], rstr[rows[has_r]] = zones[k[has_r]], counts[k[has_r]]
    sdist, rdist = (c - sup) / a, (res - c) / a
    return tuple(pd.Series(x, index=close.index) for x in (sup, res, sdist, rdist, sstr, rstr))


def sr_levels(high, low, close, order: int = 5, lookback: int = 300, tolerance: float = 0.25, min_touches: int = 2):
    out = support_resistance(high, low, close, order, lookback, tolerance, min_touches)
    return out[0], out[1]


def sr_zone(high, low, close, order: int = 5, lookback: int = 300, tolerance: float = 0.25, min_touches: int = 2):
    out = support_resistance(high, low, close, order, lookback, tolerance, min_touches)
    return out[2], out[3], out[4], out[5]

# ---- ICT concepts ---------------------------------------------------------------------------------------

@_per_column
def fvg(high: pd.Series, low: pd.Series, close: pd.Series, min_atr: float = 0.3, n: int = 14):
    """Fair value gap, marked on the candle that completes it (the third): bullish when its low is above the
    high two candles back (price jumped, leaving a gap), bearish the other way. Size >= min_atr x ATR.
    Outputs: bull, bear (1 on that candle, else 0) and bull_size, bear_size (the gap in ATR, else 0)."""
    a = atr(high, low, close, n)
    up = low - high.shift(2)
    dn = low.shift(2) - high
    bull = (up > min_atr * a).astype(float)
    bear = (dn > min_atr * a).astype(float)
    return bull, bear, (up / a).where(bull > 0, 0.0).fillna(0.0), (dn / a).where(bear > 0, 0.0).fillna(0.0)


@_per_column
def liquidity_sweep(high: pd.Series, low: pd.Series, close: pd.Series, n: int = 20):
    """Stop hunt: this candle's low goes below the previous n-candle low but it CLOSES back above that low
    (bull: the sell stops were taken, buyers stepped in). Bear: above the n-candle high, closing back below."""
    prev_low = low.rolling(n).min().shift(1)
    prev_high = high.rolling(n).max().shift(1)
    bull = ((low < prev_low) & (close > prev_low)).astype(float)
    bear = ((high > prev_high) & (close < prev_high)).astype(float)
    return bull, bear


def _last_confirmed_swings(high: pd.Series, low: pd.Series, order: int):
    """For each candle i: the price of the last swing high and low CONFIRMED by i. A swing high at j is the
    highest of candles j-order..j+order (strictly above the ones before it) and is known at j+order. Strictly
    causal: unlike patterns.pivots, no swing is ever replaced by a later one."""
    h, lo = high.to_numpy(float), low.to_numpy(float)
    n, w = len(h), 2 * order + 1
    sh, sl = np.full(n, np.nan), np.full(n, np.nan)
    if n < w:
        return sh, sl
    hmax = pd.Series(h).rolling(w).max().to_numpy()          # window ending at i = centred on i - order
    lmin = pd.Series(lo).rolling(w).min().to_numpy()
    left_h = pd.Series(h).rolling(order).max().shift(1).to_numpy()
    left_l = pd.Series(lo).rolling(order).min().shift(1).to_numpy()
    i = np.arange(w - 1, n)
    j = i - order
    is_h = (h[j] == hmax[i]) & (h[j] > left_h[j])
    is_l = (lo[j] == lmin[i]) & (lo[j] < left_l[j])
    sh[i[is_h]] = h[j[is_h]]
    sl[i[is_l]] = lo[j[is_l]]
    return pd.Series(sh).ffill().to_numpy(), pd.Series(sl).ffill().to_numpy()


@_per_column
def break_of_structure(high: pd.Series, low: pd.Series, close: pd.Series, order: int = 5):
    """Bull: the close crosses above the last confirmed swing high (higher high: structure turns up).
    Bear: the close crosses below the last confirmed swing low. 1 on that candle."""
    sh, sl = _last_confirmed_swings(high, low, order)
    c = close.to_numpy(float)
    pc = np.concatenate([[np.nan], c[:-1]])
    bull = (c > sh) & ~(pc > sh)
    bear = (c < sl) & ~(pc < sl)
    return pd.Series(bull.astype(float), index=close.index), pd.Series(bear.astype(float), index=close.index)


@_per_column
def order_block(open_: pd.Series, high: pd.Series, low: pd.Series, close: pd.Series, mult: float = 1.5, n: int = 14):
    """Displacement after an opposite candle: this candle's body is >= mult x ATR in one direction, it closes
    beyond the previous candle's extreme, and the previous candle went the other way (that candle is the
    'order block'). Outputs bull, bear (1 on the displacement candle) and the block's zone: low/high of the
    opposite candle, carried forward until the next block on that side."""
    a = atr(high, low, close, n)
    body = close - open_
    prev_body = body.shift(1)
    bull = (body >= mult * a) & (prev_body < 0) & (close > high.shift(1))
    bear = (-body >= mult * a) & (prev_body > 0) & (close < low.shift(1))
    zone_low = low.shift(1).where(bull | bear).ffill()
    zone_high = high.shift(1).where(bull | bear).ffill()
    return bull.astype(float), bear.astype(float), zone_low, zone_high


# ---- cycles (Fourier) -------------------------------------------------------------------------------------

def cycle(close: Prices, n: int = 64, min_period: int = 6):
    """The dominant cycle in the last n closes (detrended), from a Fourier transform of each rolling window:
    `period` in candles, and the sine of its current phase (`sine`) with a 45-degree lead (`lead`).
    A turning point is often near where sine and lead cross. NaN for the first n-1 candles."""
    if isinstance(close, pd.DataFrame):
        outs = [cycle(close[c], n, min_period) for c in close.columns]
        return tuple(pd.concat([o[j] for o in outs], axis=1, keys=close.columns) for j in range(3))
    x = close.to_numpy(float)
    out_p = np.full(len(x), np.nan)
    out_s = np.full(len(x), np.nan)
    out_l = np.full(len(x), np.nan)
    if len(x) >= n:
        w = sliding_window_view(x, n)                                  # row i: closes i .. i+n-1
        t = np.arange(n)
        slope = ((t - t.mean()) @ (w - w.mean(1, keepdims=True)).T) / ((t - t.mean()) ** 2).sum()
        detr = w - w.mean(1, keepdims=True) - np.outer(slope, t - t.mean())
        win = np.hanning(n)
        spec = np.abs(np.fft.rfft(detr * win, axis=1))
        freqs = np.fft.rfftfreq(n)                                     # cycles per candle
        usable = np.flatnonzero((freqs > 0) & (freqs <= 1 / min_period))
        k = usable[spec[:, usable].argmax(1)]
        # refine between bins (parabola through the peak and its neighbours)
        km, kp = np.clip(k - 1, 0, spec.shape[1] - 1), np.clip(k + 1, 0, spec.shape[1] - 1)
        rows = np.arange(len(k))
        a, b, c = spec[rows, km], spec[rows, k], spec[rows, kp]
        den = a - 2 * b + c
        delta = np.where(np.abs(den) > 1e-12, 0.5 * (a - c) / den, 0.0).clip(-0.5, 0.5)
        f = (k + delta) / n
        period = 1 / f
        # the wave's phase at that exact frequency: x ~ A cos(2 pi f t + phi), so phi = arg(sum x w e^{-i2pi f t})
        z = ((detr * win) * np.exp(-2j * np.pi * np.outer(f, t))).sum(1)
        theta = np.angle(z) + 2 * np.pi * f * (n - 1)                 # at the LAST candle of the window
        phase = theta + np.pi / 2                                      # as a sine: cos(theta) = sin(theta + pi/2)
        out_p[n - 1:] = period
        out_s[n - 1:] = np.sin(phase)
        out_l[n - 1:] = np.sin(phase + np.pi / 4)
    idx = close.index
    return pd.Series(out_p, index=idx), pd.Series(out_s, index=idx), pd.Series(out_l, index=idx)
