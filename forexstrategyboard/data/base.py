"""The shared candle format and the interface every data source follows.

Candles are a pandas DataFrame:
  * index: `time`, a UTC DatetimeIndex of candle OPEN times, sorted, no duplicates
  * columns: open, high, low, close (float64), volume (int64; tick count for FX)
  * complete candles only: the still-forming candle is never stored
"""

from __future__ import annotations

from typing import Protocol

import pandas as pd

PRICE_COLUMNS = ["open", "high", "low", "close"]
COLUMNS = [*PRICE_COLUMNS, "volume"]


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
    out = df[COLUMNS].copy()
    idx = pd.DatetimeIndex(out.index)
    out.index = idx.tz_convert("UTC") if idx.tz is not None else idx.tz_localize("UTC")
    out.index.name = "time"
    out = out[~out.index.duplicated(keep="last")].sort_index()
    out[PRICE_COLUMNS] = out[PRICE_COLUMNS].astype("float64")
    out["volume"] = out["volume"].astype("int64")
    return out


def utc(ts) -> pd.Timestamp:
    """Any timestamp-ish value -> tz-aware UTC Timestamp."""
    ts = pd.Timestamp(ts)
    return ts.tz_convert("UTC") if ts.tzinfo is not None else ts.tz_localize("UTC")
