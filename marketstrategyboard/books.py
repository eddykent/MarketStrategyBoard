"""OANDA's order and position books: what OANDA's own retail clients hold, and where their orders wait.

Read-only market data from the same token as the candles (GET /v3/instruments/{pair}/positionBook and orderBook).
Per snapshot we keep two numbers:
  retail_long  % of open positions that are long (by count of traders)
  orders_long  % of pending orders that are buys
History goes back years (each snapshot is one request), so backtests can use it.

On the candles they appear as `book_retail` and `book_orders`: each minus 50, so -50..+50 and 0 = evenly split.
Lag rule: a snapshot stamped t counts from t + 20 minutes (OANDA doesn't say exactly when it publishes).
Classic reading is contrarian: retail traders are usually on the wrong side ('Retail.positions above 20' = over
70% long: a reason to sell).
"""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from marketstrategyboard.markets import PAIRS, split_pair

log = logging.getLogger(__name__)

LAG = pd.Timedelta(minutes=20)
COLUMNS = ["retail_long", "orders_long"]


def oanda_name(pair: str) -> str:
    base, quote = split_pair(pair)
    return f"{base}_{quote}"


def long_share(book: dict) -> float:
    b = book["buckets"]
    lo = sum(float(x["longCountPercent"]) for x in b)
    sh = sum(float(x["shortCountPercent"]) for x in b)
    return round(100 * lo / (lo + sh), 2) if lo + sh else float("nan")


def snapshot(get, pair: str, at: pd.Timestamp | None = None) -> tuple[pd.Timestamp, float, float] | None:
    """One snapshot (its time, retail_long, orders_long), or None when OANDA has none for that time."""
    params = {"time": at.strftime("%Y-%m-%dT%H:%M:%SZ")} if at is not None else {}
    inst = oanda_name(pair)
    try:
        pb = get(f"/v3/instruments/{inst}/positionBook", params)["positionBook"]
        ob = get(f"/v3/instruments/{inst}/orderBook", params)["orderBook"]
    except Exception as e:                      # a missing snapshot is normal (weekends); keep going
        log.debug("book %s %s: %s", pair, at, e)
        return None
    return pd.Timestamp(pb["time"]).tz_convert("UTC"), long_share(pb), long_share(ob)


class BookStore:
    def __init__(self, folder: Path | str):
        self.folder = Path(folder) / "books"
        self.unsupported: set[str] = set()      # pairs OANDA has no books for (found once per run)

    def path(self, pair: str) -> Path:
        split_pair(pair)
        return self.folder / f"{pair}.parquet"

    def load(self, pair: str) -> pd.DataFrame:
        p = self.path(pair)
        if not p.exists():
            return pd.DataFrame(columns=COLUMNS, index=pd.DatetimeIndex([], tz="UTC", name="time"), dtype="float64")
        return pd.read_parquet(p)

    def add(self, pair: str, rows: list[tuple]) -> int:
        if not rows:
            return 0
        new = pd.DataFrame([r[1:] for r in rows], columns=COLUMNS,
                           index=pd.DatetimeIndex([r[0] for r in rows], name="time"))
        old = self.load(pair)
        df = pd.concat([old, new]) if len(old) else new
        df = df[~df.index.duplicated(keep="last")].sort_index()
        self.folder.mkdir(parents=True, exist_ok=True)
        df.to_parquet(self.path(pair))
        return len(df) - len(old)

    def update(self, get, pair: str, start: pd.Timestamp, end: pd.Timestamp | None = None,
               every: str = "1h", threads: int = 8) -> int:
        """Fetch the snapshots on an `every` grid from start to end that we don't have yet (weekends skipped)."""
        if pair in self.unsupported:
            return 0
        end = end or pd.Timestamp.now(tz="UTC")
        have = self.load(pair).index
        if not len(have) and snapshot(get, pair) is None:
            # OANDA publishes books for about half the pairs (majors and big crosses): ask once, then skip
            self.unsupported.add(pair)
            return 0
        grid = pd.date_range(start.ceil(every), end.floor(every), freq=every, tz="UTC")
        grid = grid[(grid.day_of_week < 5) | ((grid.day_of_week == 6) & (grid.hour >= 22))]   # FX week: Sun 22:00..Fri
        if len(have):
            grid = grid[~grid.isin(have)]
        if not len(grid):
            return 0
        with ThreadPoolExecutor(threads) as ex:
            rows = [r for r in ex.map(lambda t: snapshot(get, pair, t), grid) if r is not None]
        return self.add(pair, rows)

    def attach(self, candles: dict[str, pd.DataFrame], step: pd.Timedelta) -> dict[str, pd.DataFrame]:
        """Add book_retail / book_orders (each minus 50; NaN where unknown) to each pair's candles."""
        out = {}
        for pair, df in candles.items():
            b = self.load(pair) if pair in PAIRS else pd.DataFrame()      # OANDA's books are FX only
            known_at = df.index + step
            cols = {}
            for col, name in (("retail_long", "book_retail"), ("orders_long", "book_orders")):
                vals = np.full(len(df), np.nan)
                if len(b):
                    s = b[col]
                    avail = (s.index + LAG).as_unit("ns")
                    pos = avail.searchsorted(known_at.as_unit("ns"), side="right") - 1
                    ok = pos >= 0
                    vals[ok] = s.to_numpy()[pos[ok]] - 50
                    # stale beyond two days (e.g. a gap in the history): unknown, not the old value
                    age = known_at.as_unit("ns") - avail[np.clip(pos, 0, None)]
                    vals[ok & (age > pd.Timedelta(days=2))] = np.nan
                cols[name] = vals
            out[pair] = df.assign(**cols)
        return out
