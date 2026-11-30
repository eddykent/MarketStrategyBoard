"""CSV adapter: reads candles from local files. For offline testing, demos and buyers without an API.

Files are named `<PAIR>_<timeframe>.csv`, e.g. `EURUSD_15m.csv`, with columns:
    time,open,high,low,close,volume
`time` is the candle open time, ISO format, UTC if no timezone is given.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from marketstrategyboard.data.base import normalise, utc
from marketstrategyboard.markets import instrument


class CsvSource:
    name = "csv"

    def __init__(self, folder: Path | str):
        self.folder = Path(folder)

    def path(self, pair: str, timeframe: str) -> Path:
        instrument(pair)  # validates the symbol
        return self.folder / f"{pair}_{timeframe}.csv"

    def fetch(self, pair: str, timeframe: str, start, end=None) -> pd.DataFrame:
        path = self.path(pair, timeframe)
        if not path.is_file():
            raise FileNotFoundError(f"No CSV for {pair} {timeframe}: expected {path}")
        df = pd.read_csv(path)
        df = df.set_index(pd.to_datetime(df.pop("time"), utc=True))
        df = normalise(df)
        mask = df.index >= utc(start)
        if end is not None:
            mask &= df.index <= utc(end)
        return df[mask]
