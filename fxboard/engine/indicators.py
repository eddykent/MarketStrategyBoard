"""Indicators. Each takes whole price histories and returns a value per candle.

Inputs may be a Series (one pair) or a DataFrame (one column per pair: all
pairs computed at once). Values at candle t only use data up to t.
"""

from __future__ import annotations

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


def stochastic(high: Prices, low: Prices, close: Prices, n: int = 14, smooth: int = 3) -> Prices:
    """Stochastic %K (smoothed), 0..100: where the close sits within the last n candles' range."""
    highest = high.rolling(n, min_periods=n).max()
    lowest = low.rolling(n, min_periods=n).min()
    span = highest - lowest
    raw = 100 * (close - lowest) / span
    raw = raw.mask(span == 0, 50.0)
    return raw.rolling(smooth, min_periods=smooth).mean()
