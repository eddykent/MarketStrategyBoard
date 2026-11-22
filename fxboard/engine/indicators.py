"""Indicators. Each takes whole price histories and returns a value per candle.

Inputs may be a Series (one pair) or a DataFrame (one column per pair: all
pairs computed at once). Values at candle t only use data up to t.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

Prices = pd.Series | pd.DataFrame


def rsi(close: Prices, n: int = 14) -> Prices:
    """Wilder's RSI, 0..100. NaN until n candles of history exist."""
    delta = close.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    avg_loss = loss.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    out = 100 - 100 / (1 + avg_gain / avg_loss)
    flat = avg_loss == 0
    out = out.mask(flat & (avg_gain > 0), 100.0)   # only rises
    out = out.mask(flat & (avg_gain == 0), 50.0)   # no movement at all
    return out


def macd(close: Prices, fast: int = 12, slow: int = 26, signal: int = 9) -> tuple[Prices, Prices, Prices]:
    """MACD line, signal line and histogram. NaN until `slow` candles of history exist."""
    ema_fast = close.ewm(span=fast, adjust=False, min_periods=fast).mean()
    ema_slow = close.ewm(span=slow, adjust=False, min_periods=slow).mean()
    line = ema_fast - ema_slow
    sig = line.ewm(span=signal, adjust=False, min_periods=signal).mean()
    return line, sig, line - sig


def bollinger(close: Prices, n: int = 20, k: float = 2.0) -> tuple[Prices, Prices, Prices]:
    """Bollinger Bands: (lower, middle, upper). Middle is the n-candle average; bands are k std devs away."""
    mid = close.rolling(n, min_periods=n).mean()
    std = close.rolling(n, min_periods=n).std(ddof=0)
    return mid - k * std, mid, mid + k * std


def atr(high: Prices, low: Prices, close: Prices, n: int = 14) -> Prices:
    """Wilder's Average True Range: the typical size of a candle, including gaps."""
    prev_close = close.shift(1)
    # fmax ignores NaN, so the first candle (no previous close) still gets high - low.
    true_range = np.fmax(np.fmax(high - low, (high - prev_close).abs()), (low - prev_close).abs())
    return true_range.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def stochastic(high: Prices, low: Prices, close: Prices, n: int = 14, smooth: int = 3) -> Prices:
    """Stochastic %K (smoothed), 0..100: where the close sits within the last n candles' range."""
    highest = high.rolling(n, min_periods=n).max()
    lowest = low.rolling(n, min_periods=n).min()
    span = highest - lowest
    raw = 100 * (close - lowest) / span
    raw = raw.mask(span == 0, 50.0)
    return raw.rolling(smooth, min_periods=smooth).mean()
