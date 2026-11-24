"""The Parquet candle cache: one file per pair, base timeframe only.

The cache is disposable. Every candle can be downloaded again, so a missing or
corrupt file is simply rebuilt.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable

import pandas as pd

from forexstrategyboard.data.base import QUOTE_COLUMNS, DataSource, has_quotes, normalise, utc
from forexstrategyboard.markets import PAIRS, TIMEFRAMES, split_pair

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class UpdateResult:
    pair: str
    added: int
    total: int
    first: pd.Timestamp | None
    last: pd.Timestamp | None
    error: str | None = None


class CandleCache:
    def __init__(self, folder: Path | str, timeframe: str = "15m"):
        if timeframe not in TIMEFRAMES:
            raise ValueError(f"Unknown timeframe {timeframe!r}")
        self.timeframe = timeframe
        self.step = pd.Timedelta(minutes=TIMEFRAMES[timeframe])
        self.folder = Path(folder) / timeframe

    def path(self, pair: str) -> Path:
        split_pair(pair)  # validates the pair
        return self.folder / f"{pair}.parquet"

    def load(self, pair: str) -> pd.DataFrame:
        path = self.path(pair)
        if not path.is_file():
            return normalise(pd.DataFrame())
        try:
            return normalise(pd.read_parquet(path))
        except Exception as e:  # corrupt file: it's only a cache, so start again
            log.warning("Cache file %s is unreadable (%s); it will be rebuilt.", path, e)
            path.unlink(missing_ok=True)
            return normalise(pd.DataFrame())

    def save(self, pair: str, df: pd.DataFrame) -> None:
        path = self.path(pair)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".parquet.tmp")
        normalise(df).to_parquet(tmp)
        os.replace(tmp, path)  # atomic: a crash mid-write never leaves a half-written file

    def update(self, pair: str, source: DataSource, history_days: int, now=None) -> UpdateResult:
        """Download only the candles missing since the last stored one (or `history_days` if empty)."""
        now = utc(now) if now is not None else pd.Timestamp.now(tz="UTC")
        existing = self.load(pair)
        start = existing.index[-1] + self.step if len(existing) else now - pd.Timedelta(days=history_days)

        if start + self.step > now:  # the next candle hasn't finished yet
            new = normalise(pd.DataFrame())
        else:
            new = source.fetch(pair, self.timeframe, start)

        if len(new):
            if has_quotes(new) and len(existing) and not has_quotes(existing):
                existing = existing.assign(**{c: float("nan") for c in QUOTE_COLUMNS})   # older rows: backfill later
            merged = normalise(pd.concat([existing, new]))
            self.save(pair, merged)
        else:
            merged = existing
        return UpdateResult(
            pair=pair,
            added=len(merged) - len(existing),
            total=len(merged),
            first=merged.index[0] if len(merged) else None,
            last=merged.index[-1] if len(merged) else None,
        )

    def missing_quotes(self, pair: str) -> int:
        df = self.load(pair)
        if df.empty:
            return 0
        return int(df["bid_close"].isna().sum()) if has_quotes(df) else len(df)

    def backfill_quotes(self, pair: str, source: DataSource) -> UpdateResult:
        """Download bid/ask for stored candles that don't have them yet (mid prices are left as they are)."""
        df = self.load(pair)
        if df.empty:
            return UpdateResult(pair, 0, 0, None, None)
        if not has_quotes(df):
            df = df.assign(**{c: float("nan") for c in QUOTE_COLUMNS})
        gaps = df.index[df["bid_close"].isna()]
        if len(gaps) == 0:
            return UpdateResult(pair, 0, len(df), df.index[0], df.index[-1])
        new = source.fetch(pair, self.timeframe, gaps[0], gaps[-1])
        if not has_quotes(new) or new.empty:
            return UpdateResult(pair, 0, len(df), df.index[0], df.index[-1], error="the source has no bid/ask prices")
        q = new[QUOTE_COLUMNS].reindex(df.index)
        before = int(df["bid_close"].isna().sum())
        df[QUOTE_COLUMNS] = df[QUOTE_COLUMNS].fillna(q)
        self.save(pair, df)
        filled = before - int(df["bid_close"].isna().sum())
        return UpdateResult(pair, filled, len(df), df.index[0], df.index[-1])

    def update_all(self, source: DataSource, history_days: int, pairs: Iterable[str] = PAIRS,
                   now=None, on_result: Callable[[UpdateResult], None] | None = None) -> list[UpdateResult]:
        """Update every pair. One pair failing doesn't stop the others."""
        results = []
        for pair in pairs:
            try:
                r = self.update(pair, source, history_days, now=now)
            except Exception as e:
                r = UpdateResult(pair, 0, len(self.load(pair)), None, None, error=str(e))
            results.append(r)
            if on_result:
                on_result(r)
        return results
