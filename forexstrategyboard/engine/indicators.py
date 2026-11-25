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



# --- more indicators (2026-11-23) ------------------------------------------------------------------------


def _per_column(func):
    """Run a single-series loop indicator over each column of a panel (DataFrame) too."""
    def wrapper(*series, **kw):
        if isinstance(series[0], pd.DataFrame):
            outs = [func(*(s[c] for s in series), **kw) for c in series[0].columns]
            if isinstance(outs[0], tuple):
                return tuple(pd.concat([o[j] for o in outs], axis=1, keys=series[0].columns)
                             for j in range(len(outs[0])))
            return pd.concat(outs, axis=1, keys=series[0].columns)
        return func(*series, **kw)
    return wrapper


def adx(high: Prices, low: Prices, close: Prices, n: int = 14) -> tuple[Prices, Prices, Prices]:
    """Wilder's ADX (trend strength, 0..100) with +DI and -DI (which side is winning)."""
    up, down = high.diff(), -low.diff()
    plus_dm = up.where((up > down) & (up > 0), 0.0)
    minus_dm = down.where((down > up) & (down > 0), 0.0)
    tr = atr(high, low, close, n)
    smooth = lambda x: x.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()  # noqa: E731
    plus_di = 100 * smooth(plus_dm) / tr
    minus_di = 100 * smooth(minus_dm) / tr
    total = plus_di + minus_di
    dx = (100 * (plus_di - minus_di).abs() / total).where(total > 0, 0.0)
    return smooth(dx), plus_di, minus_di


def williams_r(high: Prices, low: Prices, close: Prices, n: int = 14) -> Prices:
    """Williams %R, -100..0: where the close sits in the last n candles' range (0 = at the top)."""
    hh = high.rolling(n, min_periods=n).max()
    ll = low.rolling(n, min_periods=n).min()
    span = hh - ll
    return (-100 * (hh - close) / span).mask(span == 0, -50.0)


def stoch_rsi(close: Prices, n: int = 14, smooth: int = 3) -> tuple[Prices, Prices]:
    """Stochastic RSI, 0..100: the stochastic of RSI itself. (%K smoothed, %D = average of %K)."""
    r = rsi(close, n)
    lo, hi = r.rolling(n, min_periods=n).min(), r.rolling(n, min_periods=n).max()
    raw = (100 * (r - lo) / (hi - lo)).mask(hi == lo, 50.0)
    k = raw.rolling(smooth, min_periods=smooth).mean()
    return k, k.rolling(smooth, min_periods=smooth).mean()


def roc(close: Prices, n: int = 12) -> Prices:
    """Rate of change: % move over the last n candles."""
    return 100 * (close / close.shift(n) - 1)


def donchian(high: Prices, low: Prices, n: int = 20) -> tuple[Prices, Prices, Prices]:
    """Donchian channel: highest high and lowest low of the last n candles (this one included), and the middle.
    For breakouts compare with the previous candle's channel, e.g. high crosses_above Donchian.upper[1]."""
    upper = high.rolling(n, min_periods=n).max()
    lower = low.rolling(n, min_periods=n).min()
    return lower, (upper + lower) / 2, upper


def keltner(high: Prices, low: Prices, close: Prices, n: int = 20, mult: float = 2.0,
            atr_n: int = 10) -> tuple[Prices, Prices, Prices]:
    """Keltner channel: EMA(n) +/- mult x ATR(atr_n)."""
    mid = ema(close, n)
    width = mult * atr(high, low, close, atr_n)
    return mid - width, mid, mid + width


@_per_column
def parabolic_sar(high: pd.Series, low: pd.Series, step: float = 0.02, max_step: float = 0.2) -> pd.Series:
    """Wilder's Parabolic SAR: a trailing stop that speeds up as a trend extends. Below price in an
    uptrend, above it in a downtrend; flips when price crosses it. Only uses candles up to each one."""
    h, lo = high.to_numpy(float), low.to_numpy(float)
    n = len(h)
    out = np.full(n, np.nan)
    if n < 3:
        return pd.Series(out, index=high.index)
    up = h[1] >= h[0]
    sar, ep, af = (lo[0], h[1], step) if up else (h[0], lo[1], step)
    for t in range(1, n):
        sar = sar + af * (ep - sar)
        if up:
            sar = min(sar, lo[t - 1], lo[t - 2] if t > 1 else lo[t - 1])
            if lo[t] < sar:                      # flip to a downtrend
                up, sar, ep, af = False, ep, lo[t], step
            elif h[t] > ep:
                ep, af = h[t], min(af + step, max_step)
        else:
            sar = max(sar, h[t - 1], h[t - 2] if t > 1 else h[t - 1])
            if h[t] > sar:                       # flip to an uptrend
                up, sar, ep, af = True, ep, h[t], step
            elif lo[t] < ep:
                ep, af = lo[t], min(af + step, max_step)
        out[t] = sar
    return pd.Series(out, index=high.index)


@_per_column
def supertrend(high: pd.Series, low: pd.Series, close: pd.Series, n: int = 10, mult: float = 3.0) -> pd.Series:
    """Supertrend: a line mult x ATR(n) below price in an uptrend (above it in a downtrend) that only
    tightens, and flips side when the close crosses it."""
    a = atr(high, low, close, n).to_numpy(float)
    h, lo, c = high.to_numpy(float), low.to_numpy(float), close.to_numpy(float)
    mid = (h + lo) / 2
    up_band, dn_band = mid - mult * a, mid + mult * a
    out = np.full(len(c), np.nan)
    trend, lower, upper = 1, np.nan, np.nan
    for t in range(len(c)):
        if np.isnan(a[t]):
            continue
        lower = up_band[t] if np.isnan(lower) or c[t - 1] < lower else max(up_band[t], lower)
        upper = dn_band[t] if np.isnan(upper) or c[t - 1] > upper else min(dn_band[t], upper)
        if trend > 0 and c[t] < lower:
            trend = -1
        elif trend < 0 and c[t] > upper:
            trend = 1
        out[t] = lower if trend > 0 else upper
    return pd.Series(out, index=close.index)


def ichimoku(high: Prices, low: Prices, tenkan: int = 9, kijun: int = 26, senkou: int = 52) -> tuple:
    """Ichimoku: conversion (tenkan), base (kijun) and the cloud (span A, span B).

    The cloud is drawn `kijun` candles ahead of the data it's made from, so the value AT each candle is
    the one computed `kijun` candles earlier (no look-ahead). The lagging span (chikou) is left out:
    it plots today's close in the past, which would look ahead in a backtest.
    """
    mid = lambda n: (high.rolling(n, min_periods=n).max() + low.rolling(n, min_periods=n).min()) / 2  # noqa: E731
    conv, base = mid(tenkan), mid(kijun)
    return conv, base, ((conv + base) / 2).shift(kijun), mid(senkou).shift(kijun)


# --- costs and the clock: for filters that keep strategies out of the spread chaos ---------------------

def spread_atr(high: Prices, low: Prices, close: Prices, bid_open: Prices, ask_open: Prices,
               bid_close: Prices, ask_close: Prices, n: int = 14) -> Prices:
    """The spread (the wider of the open and close spreads) as a fraction of ATR: what trading this candle
    costs, in candle sizes. NaN where bid/ask aren't known (a filter on it then blocks)."""
    spread = (ask_open - bid_open).where(lambda s: s >= (ask_close - bid_close), ask_close - bid_close)
    return spread / atr(high, low, close, n)


ROLLOVER_NY_MINUTES = 17 * 60          # the FX day turns over at 17:00 New York time


def rollover(close: Prices) -> tuple[Prices, Prices]:
    """Minutes from each candle's OPEN until the next 17:00 New York rollover (`to`), and since the last one
    (`since`). Daylight saving is handled (New York local time)."""
    local = close.index.tz_convert("America/New_York")
    minute = local.hour * 60 + local.minute
    to = ((ROLLOVER_NY_MINUTES - minute) % 1440).astype(float)
    since = ((minute - ROLLOVER_NY_MINUTES) % 1440).astype(float)

    def shape(v):
        if isinstance(close, pd.DataFrame):
            return pd.DataFrame({c: v for c in close.columns}, index=close.index)
        return pd.Series(v, index=close.index)
    return shape(to), shape(since)


def news_mood(news: Prices) -> Prices:
    """The pair's news mood as attached to the candles (see forexstrategyboard/news.py): passed through."""
    return news.astype(float)


def retail(positions: Prices, orders: Prices) -> tuple[Prices, Prices]:
    """OANDA's retail positioning as attached to the candles (see forexstrategyboard/books.py): passed through."""
    return positions.astype(float), orders.astype(float)


def crowd(ig: Prices, myfxbook: Prices) -> tuple[Prices, Prices, Prices]:
    """Retail crowd positioning from Market Mood Board (% long minus 50 per source) as attached to the candles,
    plus `both`: the average of whichever sources have a value (NaN only when neither does)."""
    ig, mfx = ig.astype(float), myfxbook.astype(float)
    both = pd.concat([ig, mfx], axis=1).mean(axis=1, skipna=True)
    return ig, mfx, both


def rate_diff(diff: Prices) -> Prices:
    """Base minus quote policy rate (% a year) as attached to the candles: passed through."""
    return diff.astype(float)


def commodity_change(basket: Prices, n: int) -> Prices:
    """% change of the pair's commodity basket (log prices, attached by forexstrategyboard/commodities.py)
    over n candles."""
    b = basket.astype(float)
    return 100 * (b - b.shift(n))


def news_volume(ratio: Prices) -> Prices:
    """The pair's news-flow ratio as attached to the candles: passed through."""
    return ratio.astype(float)


def risk_mood(risk: Prices) -> Prices:
    """Market Mood Board's risk on / risk off gauge as attached to the candles: passed through."""
    return risk.astype(float)


def news_clusters(consensus: Prices, stories: Prices) -> tuple[Prices, Prices]:
    """The pair's news consensus and story count as attached to the candles: passed through."""
    return consensus.astype(float), stories.astype(float)


def cot(index: Prices) -> Prices:
    """The pair's COT positioning (base index minus quote index) as attached to the candles: passed through."""
    return index.astype(float)


def event_minutes(to: Prices, since: Prices) -> tuple[Prices, Prices]:
    """Minutes to / since the nearest scheduled release, as attached to the candles: passed through."""
    return to.astype(float), since.astype(float)
