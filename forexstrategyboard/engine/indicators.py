"""Indicators. Each takes whole price histories and returns a value per candle.

Inputs may be a Series (one pair) or a DataFrame (one column per pair: all
pairs computed at once). Values at candle t only use data up to t.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

Prices = pd.Series | pd.DataFrame


def sma(close: Prices, n: int = 20) -> Prices:
    """Simple moving average: the mean of the last n closes. NaN for the first n-1 candles."""
    return close.rolling(n, min_periods=n).mean()


def ema(close: Prices, n: int = 20) -> Prices:
    """Exponential moving average, alpha = 2/(n+1) (span=n), seeded with the first close.
    NaN for the first n-1 candles. Matches the EMAs inside macd()."""
    return close.ewm(span=n, adjust=False, min_periods=n).mean()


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


def aroon(high: Prices, low: Prices, n: int = 25) -> tuple[Prices, Prices]:
    """Aroon Up and Aroon Down, 0..100: how recently the window's highest high / lowest low happened.

    The window is the current candle plus the n before it (n + 1 candles), so
    "candles since" runs 0..n and the result is 100 * (n - candles_since) / n.
    If the extreme appears more than once in the window, the most recent one counts.
    NaN until n + 1 candles of history exist. Works on a Series or a DataFrame.
    """
    def candles_since_high(window: np.ndarray) -> float:
        # window arrives oldest first. Flip it to newest first, then argmax IS
        # "candles since the high", and ties go to the first match, i.e. the newest.
        return np.argmax(window[::-1])

    def candles_since_low(window: np.ndarray) -> float:
        # Same idea as above, for the lowest low.
        return np.argmin(window[::-1])

    since_high = high.rolling(n + 1, min_periods=n + 1).apply(candles_since_high, raw=True)
    aroon_up = 100 * (n - since_high) / n
    since_low = low.rolling(n + 1, min_periods=n + 1).apply(candles_since_low, raw=True)
    aroon_down = 100 * (n - since_low) / n

    return aroon_up, aroon_down


def cci(high: Prices, low: Prices, close: Prices, n: int = 20) -> Prices:
    """Commodity Channel Index: how far the typical price is from its n-candle average,
    in units of mean deviation (scaled by 0.015 so most values land within +/-100).
    Signed: below -100 is the classic oversold, above +100 overbought. 0 when flat."""
    tp = (high + low + close) / 3
    rm = sma(tp, n)
    # Mean deviation: the average distance of each TP in the window from THAT window's mean.
    md = tp.rolling(n, min_periods=n).apply(lambda w: np.abs(w - w.mean()).mean(), raw=True)
    return ((tp - rm) / (0.015 * md)).mask(md == 0, 0.0)

