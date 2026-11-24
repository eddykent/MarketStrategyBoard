"""The shared candle format and the interface every data source follows.

Candles are a pandas DataFrame:
  * index: `time`, a UTC DatetimeIndex of candle OPEN times, sorted, no duplicates
  * columns: open, high, low, close (float64), volume (int64; tick count for FX)
  * complete candles only: the still-forming candle is never stored
  * optional bid/ask: bid_open..bid_close and ask_open..ask_close (float64) when the source has
    them (OANDA does). Older rows may have NaN there until `spreads backfill` fills them in.
    open/high/low/close are always the MID prices, so the engine never changes.
"""

from __future__ import annotations

from typing import Protocol

import pandas as pd

PRICE_COLUMNS = ["open", "high", "low", "close"]
COLUMNS = [*PRICE_COLUMNS, "volume"]
QUOTE_COLUMNS = [f"{side}_{p}" for side in ("bid", "ask") for p in PRICE_COLUMNS]


def has_quotes(df: pd.DataFrame) -> bool:
    """True when the frame carries bid/ask columns (some rows may still be NaN)."""
    return all(c in df.columns for c in QUOTE_COLUMNS)


class DataSource(Protocol):
    """Anything that can supply candles: OANDA, CSV files, a test fake..."""

    name: str

    def fetch(
        self, pair: str, timeframe: str, start: pd.Timestamp, end: pd.Timestamp | None = None
    ) -> pd.DataFrame:
        """Complete candles for `pair` whose open time is in [start, end] (end=None means up to now)."""
        ...


def empty_candles() -> pd.DataFrame:
    df = pd.DataFrame({c: pd.Series(dtype="float64") for c in PRICE_COLUMNS})
    df["volume"] = pd.Series(dtype="int64")
    df.index = pd.DatetimeIndex([], tz="UTC", name="time")
    return df


def normalise(df: pd.DataFrame) -> pd.DataFrame:
    """Coerce any candle-like frame into the standard format above."""
    if df.empty:
        return empty_candles()
    missing = [c for c in COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(f"Candles are missing columns: {missing}")
    quotes = [c for c in QUOTE_COLUMNS if c in df.columns] if has_quotes(df) else []
    out = df[COLUMNS + quotes].copy()
    idx = pd.DatetimeIndex(out.index)
    out.index = idx.tz_convert("UTC") if idx.tz is not None else idx.tz_localize("UTC")
    out.index.name = "time"
    out = out[~out.index.duplicated(keep="last")].sort_index()
    out[PRICE_COLUMNS] = out[PRICE_COLUMNS].astype("float64")
    out["volume"] = out["volume"].astype("int64")
    if quotes:
        out[quotes] = out[quotes].astype("float64")
    return out


def spread_series(df: pd.DataFrame) -> pd.Series:
    """Spread per candle as a price difference: the wider of the spreads at the open and the close.
    NaN where bid/ask aren't known."""
    if not has_quotes(df):
        return pd.Series(float("nan"), index=df.index)
    return pd.concat([df["ask_open"] - df["bid_open"], df["ask_close"] - df["bid_close"]], axis=1).max(axis=1)


def utc(ts) -> pd.Timestamp:
    """Any timestamp-ish value -> tz-aware UTC Timestamp."""
    ts = pd.Timestamp(ts)
    return ts.tz_convert("UTC") if ts.tzinfo is not None else ts.tz_localize("UTC")
