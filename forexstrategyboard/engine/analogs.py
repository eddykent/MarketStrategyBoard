"""Two indicators from Edward's ideas (Kept #22 and #27, 2026-11-24).

match: AIR's MatchPattern, rebuilt so it can't look ahead. At each candle, the last `n` moves (scaled by recent
  volatility, so calm and wild periods compare) are matched with the `k` most similar n-move stretches from the last
  `lookback` candles, using ONLY stretches whose next `ahead` candles had already happened by then: a rolling
  haystack, like the other chart patterns, so a stretch can never match itself (AIR's "zero distance" bug).
  bias  = mean sign of what came next (-1 all fell .. +1 all rose)
  move  = mean next move over `ahead` candles, in units of the volatility at that time
  error = mean distance of the matches (lower = closer analogues), per move
  Computed in blocks of candles with numpy (each block: one distance matrix, masked per candle).

denoise: a Fourier low-pass on a trailing window. Each window of `n` closes is mirrored (so its two ends join
  smoothly and the end, where we read it, isn't distorted), only the `keep` slowest waves are kept, and the series
  transformed back. value = the smoothed close now; slope = its change per candle and curve = the change in slope,
  both in units of the typical one-candle move (so they mean the same on every pair and timeframe).
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from numpy.lib.stride_tricks import sliding_window_view

Prices = pd.Series | pd.DataFrame


def _per_column(fn, close: pd.DataFrame, *args) -> tuple:
    outs = [fn(close[c], *args) for c in close.columns]
    return tuple(pd.concat([o[j] for o in outs], axis=1, keys=close.columns) for j in range(len(outs[0])))


def match(close: Prices, n: int = 10, ahead: int = 5, k: int = 20, lookback: int = 500, block: int = 256):
    if isinstance(close, pd.DataFrame):
        return _per_column(match, close, n, ahead, k, lookback, block)
    x = np.log(close.to_numpy(float))
    m = len(x)
    bias, move, error = (np.full(m, np.nan) for _ in range(3))
    r = np.r_[np.nan, np.diff(x)]
    vol = pd.Series(r).rolling(100, min_periods=20).std().to_numpy()
    z = r / vol
    if m < n + ahead + k + 2:
        return tuple(pd.Series(a, index=close.index) for a in (bias, move, error))
    W = sliding_window_view(z, n)                    # row i: the window ENDING at candle e = i + n - 1
    ends = np.arange(n - 1, m)
    finite = np.isfinite(W).all(1)
    norms = np.where(finite, (W ** 2).sum(1), np.nan)
    # what came next after each window end e: the sum of the next `ahead` moves, in vol units at e
    nxt = np.full(m, np.nan)
    csum = np.r_[0.0, np.nancumsum(np.nan_to_num(r))]
    e_ok = np.arange(m) + ahead < m
    idx = np.arange(m)[e_ok]
    nxt[idx] = (csum[idx + ahead + 1] - csum[idx + 1]) / vol[idx]
    for b0 in range(n - 1, m, block):
        b1 = min(m, b0 + block)
        ts = np.arange(b0, b1)
        lo, hi = max(n - 1, b0 - ahead - lookback + 1), b1 - 1 - ahead          # candidate window ends
        if hi < lo:
            continue
        cand = np.arange(lo, hi + 1)
        Nd, Cd = W[ts - (n - 1)], W[cand - (n - 1)]
        d2 = norms[ts - (n - 1)][:, None] + norms[cand - (n - 1)][None, :] - 2 * (np.nan_to_num(Nd) @ np.nan_to_num(Cd).T)
        # rolling haystack per candle t: ends in [t - ahead - lookback + 1, t - ahead], finite, with a known outcome
        allowed = (cand[None, :] <= ts[:, None] - ahead) & (cand[None, :] >= ts[:, None] - ahead - lookback + 1)
        allowed &= finite[cand - (n - 1)][None, :] & np.isfinite(nxt[cand])[None, :]
        d2 = np.where(allowed & np.isfinite(d2), np.maximum(d2, 0), np.inf)
        enough = (np.isfinite(d2).sum(1) >= k) & finite[ts - (n - 1)]
        if not enough.any():
            continue
        rows = np.flatnonzero(enough)
        part = np.argpartition(d2[rows], k - 1, axis=1)[:, :k]
        outc = nxt[cand[part]]
        dist = np.sqrt(np.take_along_axis(d2[rows], part, 1) / n)
        t_rows = ts[rows]
        bias[t_rows] = np.sign(outc).mean(1)
        move[t_rows] = outc.mean(1)
        error[t_rows] = dist.mean(1)
    return tuple(pd.Series(a, index=close.index) for a in (bias, move, error))


def denoise(close: Prices, n: int = 64, keep: int = 4):
    if isinstance(close, pd.DataFrame):
        return _per_column(denoise, close, n, keep)
    x = close.to_numpy(float)
    m = len(x)
    value, slope, curve = (np.full(m, np.nan) for _ in range(3))
    if m >= n and n >= 4:
        W = sliding_window_view(x, n)                                # row i: closes i .. i+n-1
        Y = np.concatenate([W, W[:, ::-1]], axis=1)                  # mirrored: the window joins up at both ends
        F = np.fft.rfft(Y, axis=1)
        F[:, keep + 1:] = 0                                          # keep the mean and the `keep` slowest waves
        S = np.fft.irfft(F, n=2 * n, axis=1)[:, :n]
        unit = pd.Series(np.r_[np.nan, np.abs(np.diff(x))]).rolling(n, min_periods=n // 2).mean().to_numpy()
        end = np.arange(n - 1, m)
        u = unit[end]
        value[end] = S[:, -1]
        slope[end] = (S[:, -1] - S[:, -2]) / u
        curve[end] = ((S[:, -1] - S[:, -2]) - (S[:, -2] - S[:, -3])) / u
    return tuple(pd.Series(a, index=close.index) for a in (value, slope, curve))


def smooth_value(close: Prices, n: int = 64, keep: int = 4) -> Prices:
    return denoise(close, n, keep)[0]


def smooth_slope(close: Prices, n: int = 64, keep: int = 4):
    v, s, c = denoise(close, n, keep)
    return s, c
