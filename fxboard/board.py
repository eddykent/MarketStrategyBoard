"""Glue between the data cache and the engine: load candles, build timeframes, compute results.

The engine stays pure (no files, no network); this module does the loading.
"""

from __future__ import annotations

import pandas as pd

from fxboard.data import CandleCache
from fxboard.engine.resample import resample
from fxboard.engine.strength import Method, currency_strength, pair_scores
from fxboard.markets import PAIRS, timeframes_from


def load_all(cache: CandleCache, pairs=PAIRS) -> dict[str, pd.DataFrame]:
    out = {p: cache.load(p) for p in pairs}
    return {p: df for p, df in out.items() if not df.empty}


def strength_by_timeframe(base_candles: dict[str, pd.DataFrame], base: str = "15m",
                          method: Method = "rsi", n: int = 14) -> dict[str, pd.DataFrame]:
    """Currency strength history for every dashboard timeframe."""
    result = {}
    for tf in timeframes_from(base):
        candles = {p: resample(df, tf, base) for p, df in base_candles.items()}
        result[tf] = currency_strength(pair_scores(candles, method, n))
    return result


def strength_snapshot(by_tf: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Latest strength: currencies x timeframes (the heatmap)."""
    return pd.DataFrame({tf: s.iloc[-1] for tf, s in by_tf.items()})
