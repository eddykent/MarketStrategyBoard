"""Commodity prices for the commodity currencies, from OANDA (read-only candles, same token).

Links (the textbook ones that OANDA has prices for):
  CAD  oil (WTI)                 Canada's biggest export
  AUD  copper and gold           metals exporter (iron ore, its biggest, isn't on OANDA)
  NZD  none: dairy isn't on OANDA, so NZD pairs only get the other side's link (if any)

On the candles: `ext_commodity` = the pair's commodity basket in log price: base currency's (mean log price of its
commodities) minus the quote's; a currency without a link counts as 0, and a pair with no link at all is NaN
(so the filter is ignored). Each value is known at the close of the commodity's 1-hour candle.
The `Commodity` indicator turns it into a % change over n candles, e.g. USDCAD's is minus oil's move.
"""

from __future__ import annotations

import logging
from pathlib import Path

import numpy as np
import pandas as pd

from marketstrategyboard.data.base import normalise
from marketstrategyboard.markets import PAIRS, split_pair

log = logging.getLogger(__name__)

INSTRUMENTS = {"oil": "WTICO_USD", "copper": "XCU_USD", "gold": "XAU_USD"}
LINKS = {"CAD": ("oil",), "AUD": ("copper", "gold")}
TIMEFRAME = "1h"
STEP = pd.Timedelta(hours=1)
STALE = pd.Timedelta(days=4)          # beyond this (e.g. a gap in the data) the value is unknown


class CommodityStore:
    def __init__(self, folder: Path | str):
        self.folder = Path(folder) / "commodities" / TIMEFRAME
        self._older_done: set = set()

    def path(self, name: str) -> Path:
        if name not in INSTRUMENTS:
            raise ValueError(f"unknown commodity {name!r}")
        return self.folder / f"{name}.parquet"

    def load(self, name: str) -> pd.DataFrame:
        p = self.path(name)
        return normalise(pd.read_parquet(p)) if p.is_file() else normalise(pd.DataFrame())

    def update(self, source, history_days: int, now: pd.Timestamp | None = None) -> dict[str, int]:
        """Download what's missing for each commodity (read-only candles)."""
        now = now or pd.Timestamp.now(tz="UTC")
        added = {}
        for name, inst in INSTRUMENTS.items():
            old = self.load(name)
            wanted = now - pd.Timedelta(days=history_days)
            start = old.index[-1] + STEP if len(old) else wanted
            older = new = normalise(pd.DataFrame())
            key = (name, wanted.floor("D"))
            if len(old) and old.index[0] - wanted > pd.Timedelta(days=4) and key not in self._older_done:
                older = source.fetch(None, TIMEFRAME, wanted, old.index[0] - STEP, quotes=False, instrument=inst)
                self._older_done.add(key)   # once per run: the provider may not go back that far
            if start + STEP <= now:
                new = source.fetch(None, TIMEFRAME, start, quotes=False, instrument=inst)
            parts = [f for f in (older, old, new) if len(f)]
            df = normalise(pd.concat(parts)) if parts else old
            if len(new) or len(older):
                self.folder.mkdir(parents=True, exist_ok=True)
                df.to_parquet(self.path(name))
            added[name] = len(df) - len(old)
        return added

    def log_close(self, name: str) -> pd.Series:
        """Log close, indexed by when it was known (the candle's close)."""
        df = self.load(name)
        return pd.Series(np.log(df["close"].to_numpy(float)), index=df.index + STEP) if len(df) else pd.Series(dtype=float)

    def basket(self, currency: str) -> pd.Series | None:
        names = LINKS.get(currency)
        if not names:
            return None
        parts = [self.log_close(n) for n in names]
        if any(p.empty for p in parts):
            return None
        return pd.concat(parts, axis=1).ffill().dropna().mean(axis=1)

    def pair_basket(self, pair: str) -> pd.Series | None:
        if pair not in PAIRS:                     # indices and metals have no commodity link (FX only)
            return None
        base, quote = split_pair(pair)
        b, q = self.basket(base), self.basket(quote)
        if b is None and q is None:
            return None
        if b is None:
            return -q
        if q is None:
            return b
        idx = b.index.union(q.index)
        return (b.reindex(idx).ffill() - q.reindex(idx).ffill()).dropna()

    def attach(self, candles: dict[str, pd.DataFrame], step: pd.Timedelta) -> dict[str, pd.DataFrame]:
        cache: dict[str, pd.Series | None] = {}
        out = {}
        for pair, df in candles.items():
            s = cache.setdefault(pair, self.pair_basket(pair))
            vals = np.full(len(df), np.nan)
            if s is not None and len(s):
                known_at = (df.index + step).as_unit("ns")
                idx = s.index.as_unit("ns")
                pos = idx.searchsorted(known_at, side="right") - 1
                ok = pos >= 0
                vals[ok] = s.to_numpy()[pos[ok]]
                age = known_at - idx[np.clip(pos, 0, None)]
                vals[ok & (age > STALE)] = np.nan
            out[pair] = df.assign(ext_commodity=vals)
        return out
