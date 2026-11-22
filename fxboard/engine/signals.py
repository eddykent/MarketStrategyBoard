"""Signal detection: turn one pair's candles into a list of events, with reasons.

A signal is an EVENT on a specific candle ("RSI crossed below 30 on this candle"),
not a state ("RSI is below 30"), so it fires once instead of on every candle.

Each detector runs over the whole history at once (so the same code serves the
live scan and backtests) and only uses data up to each candle.

Direction: +1 = buy idea, -1 = sell idea.
Style: "reversal" (expects price to turn) or "momentum" (expects price to continue).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from fxboard.engine.indicators import atr, bollinger, macd, rsi

EVENT_COLUMNS = ["signal", "direction", "style", "detail", "close", "atr"]

RSI_N, RSI_LOW, RSI_HIGH = 14, 30, 70
BB_N, BB_K = 20, 2.0


def _crossed_below(x: pd.Series, level) -> pd.Series:
    return (x < level) & (x.shift(1) >= level)


def _crossed_above(x: pd.Series, level) -> pd.Series:
    return (x > level) & (x.shift(1) <= level)


def detect(candles: pd.DataFrame) -> pd.DataFrame:
    """All signal events for one pair on one timeframe, indexed by candle open time."""
    c, h, l = candles["close"], candles["high"], candles["low"]
    r = rsi(c, RSI_N)
    m_line, m_sig, _ = macd(c)
    bb_lo, _, bb_hi = bollinger(c, BB_N, BB_K)
    a = atr(h, l, c)
    prev_c, prev_lo, prev_hi = c.shift(1), bb_lo.shift(1), bb_hi.shift(1)

    rules = [
        # (mask, signal, direction, style, detail per candle)
        (_crossed_below(r, RSI_LOW), "RSI oversold", +1, "reversal",
         "RSI(14) fell below 30 to " + r.round(1).astype(str)),
        (_crossed_above(r, RSI_HIGH), "RSI overbought", -1, "reversal",
         "RSI(14) rose above 70 to " + r.round(1).astype(str)),
        (_crossed_above(m_line - m_sig, 0), "MACD bullish cross", +1, "momentum",
         pd.Series("MACD(12,26,9) line crossed above its signal line", index=c.index)),
        (_crossed_below(m_line - m_sig, 0), "MACD bearish cross", -1, "momentum",
         pd.Series("MACD(12,26,9) line crossed below its signal line", index=c.index)),
        ((c < bb_lo) & (prev_c >= prev_lo), "Bollinger lower break", +1, "reversal",
         pd.Series("Closed below the lower Bollinger band (20, 2)", index=c.index)),
        ((c > bb_hi) & (prev_c <= prev_hi), "Bollinger upper break", -1, "reversal",
         pd.Series("Closed above the upper Bollinger band (20, 2)", index=c.index)),
    ]

    parts = []
    for mask, name, direction, style, detail in rules:
        mask = mask.fillna(False).astype(bool)
        if mask.any():
            parts.append(pd.DataFrame({
                "signal": name, "direction": direction, "style": style,
                "detail": detail[mask], "close": c[mask], "atr": a[mask],
            }))
    if not parts:
        return pd.DataFrame(columns=EVENT_COLUMNS, index=pd.DatetimeIndex([], tz="UTC", name="time"))
    out = pd.concat(parts).sort_index()
    out.index.name = "time"
    out["direction"] = out["direction"].astype(int)
    return out


def pip_size(pair: str) -> float:
    """0.01 for JPY-quoted pairs, else 0.0001."""
    return 0.01 if pair.endswith("JPY") else 0.0001


def strength_gap(strength: pd.DataFrame, pair: str) -> pd.Series:
    """Base strength minus quote strength. Positive = conditions favour buying the pair."""
    return strength[pair[:3]] - strength[pair[3:]]


def gap_asof(gap: pd.Series, gap_close_times: pd.DatetimeIndex, at: pd.DatetimeIndex) -> np.ndarray:
    """For each time in `at`, the gap from the latest bar that had CLOSED by then (never a forming bar)."""
    closes = pd.Series(gap.to_numpy(), index=gap_close_times).dropna().sort_index()
    if closes.empty:
        return np.full(len(at), np.nan)
    pos = closes.index.searchsorted(at, side="right") - 1
    vals = closes.to_numpy()
    return np.where(pos >= 0, vals[np.clip(pos, 0, None)], np.nan)
