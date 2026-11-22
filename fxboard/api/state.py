"""The live state behind the API: cached candles plus computed results, refreshed on demand.

Thread-safe: refreshes run in a worker thread while requests keep being served
from the previous results.
"""

from __future__ import annotations

import logging
import threading
from datetime import datetime, timezone

import pandas as pd

from fxboard.board import load_all, scan, strength_by_timeframe, strength_snapshot
from fxboard.config import Settings
from fxboard.data import CandleCache, DataSource, make_cache, make_source
from fxboard.markets import TIMEFRAMES

log = logging.getLogger(__name__)


class BoardState:
    def __init__(self, settings: Settings, source: DataSource | None = None, cache: CandleCache | None = None):
        self.settings = settings
        self.source = source or make_source(settings)
        self.cache = cache or make_cache(settings)
        self.step = pd.Timedelta(minutes=TIMEFRAMES[settings.base_timeframe])

        self._refresh_lock = threading.Lock()   # one refresh at a time
        self._results_lock = threading.Lock()   # protects the computed results
        self.candles: dict[str, pd.DataFrame] = {}
        self._results: dict[tuple, object] = {}
        self.refreshing = False
        self.last_refresh: datetime | None = None
        self.last_error: str | None = None
        self.failed_pairs: list[str] = []

    # --- refreshing -----------------------------------------------------------------

    def refresh(self, download: bool = True) -> None:
        """Optionally download new candles, then reload and recompute. Skips if one is already running."""
        if not self._refresh_lock.acquire(blocking=False):
            return
        self.refreshing = True
        try:
            if download:
                results = self.cache.update_all(self.source, self.settings.history_days)
                self.failed_pairs = [r.pair for r in results if r.error]
                errors = {r.error for r in results if r.error}
                self.last_error = "; ".join(sorted(errors)) if errors else None
            candles = load_all(self.cache)
            with self._results_lock:
                self.candles, self._results = candles, {}
            self.last_refresh = datetime.now(timezone.utc)
            self.signals("rsi", 1)  # warm the default view so the first request is quick
        except Exception as e:  # keep serving the old results
            log.exception("Refresh failed")
            self.last_error = f"{type(e).__name__}: {e}"
        finally:
            self.refreshing = False
            self._refresh_lock.release()

    @property
    def data_until(self) -> pd.Timestamp | None:
        """Close time of the newest stored candle."""
        if not self.candles:
            return None
        return max(df.index[-1] for df in self.candles.values()) + self.step

    def next_refresh(self, now: pd.Timestamp | None = None, delay_s: float = 20) -> pd.Timestamp:
        """Just after the next candle closes (a short delay lets the provider publish it)."""
        now = now or pd.Timestamp.now(tz="UTC")
        nxt = now.floor(self.step) + pd.Timedelta(seconds=delay_s)
        return nxt if nxt > now else nxt + self.step

    # --- cached computations ---------------------------------------------------------------

    def _cached(self, key: tuple, compute):
        with self._results_lock:
            if key in self._results:
                return self._results[key]
            candles = self.candles
        value = compute(candles)
        with self._results_lock:
            if self.candles is candles:  # don't store results computed from stale data
                self._results[key] = value
        return value

    def strength(self, method: str = "rsi") -> pd.DataFrame:
        return self._cached(("strength", method), lambda c: strength_snapshot(
            strength_by_timeframe(c, self.settings.base_timeframe, method)) if c else pd.DataFrame())

    def signals(self, method: str = "rsi", bars: int = 1) -> pd.DataFrame:
        return self._cached(("signals", method, bars),
                            lambda c: scan(c, self.settings.base_timeframe, method, recent_bars=bars))
