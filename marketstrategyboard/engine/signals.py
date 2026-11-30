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

from marketstrategyboard.engine.indicators import atr, bollinger, macd, rsi

# components: a structured list of what produced the signal, e.g.
#   [{"kind": "indicator", "name": "RSI", "params": {"n": 14}, "value": 28.1, "rule": "crossed below 30"}]
# board.scan adds the context filters it checked ({"kind": "filter", ...}); later, chart patterns
# add {"kind": "pattern", ...}. Stored as JSON in the signal log.
EVENT_COLUMNS = ["signal", "direction", "style", "detail", "close", "atr", "components"]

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

    hist = m_line - m_sig
    rsi_p, macd_p, bb_p = {"n": RSI_N}, {"fast": 12, "slow": 26, "signal": 9}, {"n": BB_N, "k": BB_K}
    rules = [
        # (mask, signal, direction, style, detail per candle,
        #  structured input: (indicator, params, value per candle, rule))
        (_crossed_below(r, RSI_LOW), "RSI oversold", +1, "reversal",
         "RSI(14) fell below 30 to " + r.round(1).astype(str),
         ("RSI", rsi_p, r, f"crossed below {RSI_LOW}")),
        (_crossed_above(r, RSI_HIGH), "RSI overbought", -1, "reversal",
         "RSI(14) rose above 70 to " + r.round(1).astype(str),
         ("RSI", rsi_p, r, f"crossed above {RSI_HIGH}")),
        (_crossed_above(hist, 0), "MACD bullish cross", +1, "momentum",
         pd.Series("MACD(12,26,9) line crossed above its signal line", index=c.index),
         ("MACD histogram", macd_p, hist, "crossed above 0")),
        (_crossed_below(hist, 0), "MACD bearish cross", -1, "momentum",
         pd.Series("MACD(12,26,9) line crossed below its signal line", index=c.index),
         ("MACD histogram", macd_p, hist, "crossed below 0")),
        ((c < bb_lo) & (prev_c >= prev_lo), "Bollinger lower break", +1, "reversal",
         pd.Series("Closed below the lower Bollinger band (20, 2)", index=c.index),
         ("Bollinger lower band", bb_p, bb_lo, "close crossed below")),
        ((c > bb_hi) & (prev_c <= prev_hi), "Bollinger upper break", -1, "reversal",
         pd.Series("Closed above the upper Bollinger band (20, 2)", index=c.index),
         ("Bollinger upper band", bb_p, bb_hi, "close crossed above")),
    ]

    parts = []
    for mask, name, direction, style, detail, (ind, params, value, rule) in rules:
        mask = mask.fillna(False).astype(bool)
        if mask.any():
            components = [[{"kind": "indicator", "name": ind, "params": params, "value": round(float(v), 6),
                            "rule": rule}] for v in value[mask]]
            parts.append(pd.DataFrame({
                "signal": name, "direction": direction, "style": style,
                "detail": detail[mask], "close": c[mask], "atr": a[mask],
                "components": pd.Series(components, index=c.index[mask], dtype=object),
            }))
    if not parts:
        return pd.DataFrame(columns=EVENT_COLUMNS, index=pd.DatetimeIndex([], tz="UTC", name="time"))
    out = pd.concat(parts).sort_index()
    out.index.name = "time"
    out["direction"] = out["direction"].astype(int)
    return out


def pip_size(pair: str) -> float:
    """0.01 for JPY-quoted pairs, else 0.0001; a point for indices (see markets.INSTRUMENTS)."""
    from marketstrategyboard.markets import pip_size as size
    return size(pair)


def strength_gap(strength: pd.DataFrame, pair: str) -> pd.Series:
    """Base strength minus quote strength. Positive = conditions favour buying the pair. Unknown (NaN) for
    instruments that aren't currency pairs (an index has no 'base' and 'quote' currency)."""
    b, q = pair[:3], pair[3:]
    if b not in strength.columns or q not in strength.columns or len(pair) != 6:
        return pd.Series(float("nan"), index=strength.index)
    return strength[b] - strength[q]


def gap_asof(gap: pd.Series, gap_close_times: pd.DatetimeIndex, at: pd.DatetimeIndex) -> np.ndarray:
    """For each time in `at`, the gap from the latest bar that had CLOSED by then (never a forming bar)."""
    closes = pd.Series(gap.to_numpy(), index=gap_close_times).dropna().sort_index()
    if closes.empty:
        return np.full(len(at), np.nan)
    pos = closes.index.searchsorted(at, side="right") - 1
    vals = closes.to_numpy()
    return np.where(pos >= 0, vals[np.clip(pos, 0, None)], np.nan)
