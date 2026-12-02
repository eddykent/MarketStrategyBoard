"""Daily share candles (Kept #153, step 2 of stocks; Edward 2026-11-30: "daily will do for now").

Market Mood Board downloads them from IG (its igprices.py, within IG's weekly allowance) for the stocks it follows;
this copies the FINISHED days into MarketStrategyBoard's daily cache (<cache>/D/<TICKER>.parquet) and registers each
stock as an instrument with a daily base: it only has D and W timeframes.

  * a candle's index is its OPEN (UTC) = when IG's day ended minus a day, so bar_close() = when it really ended;
    London shares run midnight to midnight London, US "24 Hours" shares 05:00 to 05:00 London
  * US Sunday-night candles (IG's own) are folded into the next trading day: open from Sunday, high/low over both,
    volume added. Nothing later leaks into an earlier bar
  * prices are mid, in pence (London) or cents (US): one "point" = 1p or 1c, so sizing uses scale 0.01
  * only days that had ended by now are copied (Market Mood Board's as_of), so the newest bar is never half-formed
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

import numpy as np
import pandas as pd

from marketstrategyboard.data.base import normalise
from marketstrategyboard.markets import STOCKS, register_stock

log = logging.getLogger(__name__)
BASE = "D"


def frame(rows: list[dict]) -> pd.DataFrame:
    """Market Mood Board's candles -> the board's candle format (daily, indexed by open time), Sundays folded."""
    if not rows:
        return normalise(pd.DataFrame())
    df = pd.DataFrame(rows)
    ends = pd.to_datetime(df["available_at"], utc=True)
    # plain arrays: Series would be lined up by their row numbers against the new time index (all NaN)
    out = pd.DataFrame({c: df[c].astype(float).to_numpy() for c in ("open", "high", "low", "close")}
                       | {"volume": df["volume"].fillna(0).astype(float).to_numpy()},
                       index=pd.DatetimeIndex(ends - pd.Timedelta(days=1), name="time"))
    out["_dow"] = pd.to_datetime(df["day"]).dt.day_of_week.to_numpy()      # IG's own date: 6 = a Sunday-night candle
    out = out.dropna(subset=["close"])
    for c in ("open", "high", "low"):
        out[c] = out[c].fillna(out["close"])
    days = out.pop("_dow").to_numpy()
    keep = np.ones(len(out), bool)
    vals = out.to_numpy().copy()
    cols = list(out.columns)
    o, h, lo, v = cols.index("open"), cols.index("high"), cols.index("low"), cols.index("volume")
    for i in range(len(out) - 1):
        if days[i] == 6:                                    # Sunday night: fold into the next bar
            vals[i + 1, o] = vals[i, o]
            vals[i + 1, h] = max(vals[i + 1, h], vals[i, h])
            vals[i + 1, lo] = min(vals[i + 1, lo], vals[i, lo])
            vals[i + 1, v] += vals[i, v]
            keep[i] = False
    if len(out) and days[-1] == 6:
        keep[-1] = False                                    # a Sunday with no Monday yet: wait for it
    out = pd.DataFrame(vals[keep], index=out.index[keep], columns=cols)
    out["volume"] = out["volume"].astype("int64")
    return normalise(out)


# a share's home index for relative strength (Kept #154): by the currency it trades in
HOME_INDEX = {"USD": "SPX500", "GBP": "UK100"}


def attach_index(stock_candles: dict[str, pd.DataFrame], candles: dict[str, pd.DataFrame],
                 step: pd.Timedelta) -> dict[str, pd.DataFrame]:
    """Add `ext_index` (log price of the share's home index) to each share's daily candles: the index's last 15m
    close at or before the share's daily close, so nothing later is seen. NaN without the index."""
    out = {}
    for tk, df in stock_candles.items():
        i = STOCKS.get(tk)
        idx = candles.get(HOME_INDEX.get(i.currency, "")) if i else None
        vals = np.full(len(df), np.nan)
        if idx is not None and len(idx) and len(df):
            ct = (idx.index + step).as_unit("ns").asi8                  # index candles' CLOSE times
            want = (df.index + pd.Timedelta(days=1)).as_unit("ns").asi8  # the share's daily close
            pos = ct.searchsorted(want, side="right") - 1
            ok = pos >= 0
            vals[ok] = np.log(idx["close"].to_numpy(float)[pos[ok]])
        out[tk] = df.assign(ext_index=vals)
    return out


class StockData:
    def __init__(self, cache_folder: Path | str):
        self.folder = Path(cache_folder) / BASE
        self.last_error: str | None = None
        # where each stock's cached candles came from ("ig" or "alphavantage"), kept in stocks.json (2026-12-01)
        self.sources: dict[str, str] = {}
        try:
            meta = json.loads((self.folder / "stocks.json").read_text(encoding="utf-8"))
            self.sources = {tk: m["source"] for tk, m in meta.items() if isinstance(m, dict) and m.get("source")}
        except (OSError, ValueError):
            pass

    def path(self, ticker: str) -> Path:
        return self.folder / f"{ticker}.parquet"

    def register(self, get) -> list[str]:
        """Register Market Mood Board's followed stocks (that have candles) as instruments."""
        st = get("/api/stock-candles", {})
        names = {s["id"]: s for s in get("/api/stocks", {}).get("stocks", [])}
        spreads = {}
        out = []
        for s in st.get("stocks", []):
            tk = s["ticker"]
            info = names.get(tk, {})
            cur = "GBP" if (info.get("exchange") or "").upper() == "LSE" or (s.get("epic") or "").startswith("KA.") else "USD"
            register_stock(tk, info.get("name") or tk, cur, spreads.get(tk, 0.0))
            out.append(tk)
        return out

    def update(self, get, now: pd.Timestamp | None = None) -> dict[str, str]:
        """Copy every followed stock's finished days from Market Mood Board (only what's new)."""
        now = now or pd.Timestamp.now(tz="UTC")
        report = {}
        try:
            tickers = self.register(get)
            self._save_meta()
        except Exception as e:
            self.last_error = f"Market Mood Board's stock candles aren't reachable ({type(e).__name__})"
            return {"error": self.last_error}
        self.folder.mkdir(parents=True, exist_ok=True)
        as_of = now.strftime("%Y-%m-%dT%H:%M:%SZ")
        for tk in tickers:
            try:
                old = self.load(tk)
                start = None if old.empty else str((old.index[-1] - pd.Timedelta(days=7)).date())
                d = get("/api/stock-candles", {"ticker": tk, "start": start, "as_of": as_of})
                source = d.get("source") or "ig"
                if not old.empty and source != self.sources.get(tk, "ig"):
                    # 2026-12-01: Alpha Vantage's adjusted bars replace IG's for a stock: start its file again rather
                    # than join two sources (different sessions, adjusted vs not)
                    old = normalise(pd.DataFrame())
                    d = get("/api/stock-candles", {"ticker": tk, "start": None, "as_of": as_of})
                    source = d.get("source") or "ig"
                rows = d.get("candles", [])
                self.sources[tk] = source
                new = frame(rows)
                df = new if old.empty else pd.concat([old[old.index < new.index[0]] if len(new) else old, new])
                df = df[~df.index.duplicated(keep="last")].sort_index()
                spread = [r["ask_close"] - r["bid_close"] for r in rows if r.get("ask_close") and r.get("bid_close")]
                given = (d.get("spread") or {}).get("value")
                if given or spread:      # Market Mood Board's (IG quotes, else a high-low estimate), else IG candles'
                    i = STOCKS[tk]
                    register_stock(tk, i.name, i.currency, float(given) if given else float(np.median(spread)))
                df = normalise(df)
                if old.empty or not df.equals(old):        # 2026-12-01: an unchanged file isn't written again
                    tmp = self.path(tk).with_suffix(".parquet.tmp")
                    df.to_parquet(tmp)
                    tmp.replace(self.path(tk))
                report[tk] = f"{len(df)} days to {df.index[-1].date() if len(df) else '-'}"
            except Exception as e:
                report[tk] = f"error: {type(e).__name__}: {e}"
        self._save_meta()
        self.last_error = None
        return report

    def _save_meta(self) -> None:
        """Each share's name, currency and spread next to its candles, so a restart knows them before Market Mood
        Board answers (found 2026-11-30: London shares were compared with the S&P 500 until the first download)."""
        self.folder.mkdir(parents=True, exist_ok=True)
        meta = {tk: {"name": i.name, "currency": i.currency, "spread": i.spread, "source": self.sources.get(tk, "ig")}
                for tk, i in STOCKS.items()}
        (self.folder / "stocks.json").write_text(json.dumps(meta, indent=0), encoding="utf-8")

    def load(self, ticker: str) -> pd.DataFrame:
        p = self.path(ticker)
        if not p.is_file():
            return normalise(pd.DataFrame())
        try:
            return normalise(pd.read_parquet(p))
        except Exception:
            return normalise(pd.DataFrame())

    def load_all(self) -> dict[str, pd.DataFrame]:
        """Every registered stock's cached candles (registering cached ones from their files if needed)."""
        if self.folder.is_dir():
            try:
                meta = json.loads((self.folder / "stocks.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                meta = {}
            for tk, m in meta.items():
                if isinstance(m, dict) and m.get("source"):
                    self.sources.setdefault(tk, m["source"])
            for p in self.folder.glob("*.parquet"):
                m = meta.get(p.stem)
                if p.stem not in STOCKS and m:
                    register_stock(p.stem, m.get("name") or p.stem, m.get("currency") or "USD", m.get("spread") or 0.0)
                elif p.stem not in STOCKS:                # no details yet: skipped until Market Mood Board says more
                    continue
        out = {tk: self.load(tk) for tk in STOCKS if self.path(tk).is_file()}
        return {tk: df for tk, df in out.items() if not df.empty}


def within_days(candles: dict[str, pd.DataFrame], days: int) -> dict[str, pd.DataFrame]:
    """Each instrument's last `days` days of candles (counted back from its own newest one). Kept #258."""
    cut = pd.Timedelta(days=days)
    return {p: (df[df.index >= df.index[-1] - cut] if len(df) else df) for p, df in candles.items()}

