"""The live state behind the API: cached candles plus computed results, refreshed on demand.

Thread-safe: refreshes run in a worker thread while requests keep being served
from the previous results.
"""

from __future__ import annotations

import logging
import threading
from datetime import datetime, timezone

import pandas as pd

from marketstrategyboard.board import forming_now, load_all, scan_all, strength_by_timeframe, strength_snapshot
from marketstrategyboard.config import Settings
from marketstrategyboard.data import CandleCache, DataSource, make_cache, make_source
from marketstrategyboard.engine.resample import bar_close
from marketstrategyboard.markets import INSTRUMENTS, TIMEFRAMES
from marketstrategyboard.stocks import StockData, within_days


def _on_oanda(pair: str) -> bool:
    """OANDA can quote it (shares come from IG through Market Mood Board: no live quote here)."""
    i = INSTRUMENTS.get(pair)
    return i is None or bool(i.oanda)
from marketstrategyboard.signallog import SignalLog
from marketstrategyboard.strategy_store import StrategyStore

log = logging.getLogger(__name__)


class BoardState:
    def __init__(self, settings: Settings, source: DataSource | None = None, cache: CandleCache | None = None,
                 signal_log: SignalLog | None = None, max_log_lag: pd.Timedelta | None = None):
        self.settings = settings
        self.source = source or make_source(settings)
        self.cache = cache or make_cache(settings)
        self.step = pd.Timedelta(minutes=TIMEFRAMES[settings.base_timeframe])
        # Only a real market feed writes the live log; offline CSV data isn't "live".
        if signal_log is None and settings.provider == "oanda":
            signal_log = SignalLog(self.cache.folder / "signals.sqlite")
        self.signal_log = signal_log
        # Your own strategies (enabled ones run live next to the built-ins).
        self.strategy_store = StrategyStore(settings.cache_folder / "strategies")
        from marketstrategyboard.news import NewsClient
        self.news = NewsClient(settings.news_url, settings.news_lag_minutes) if settings.news_enabled else None
        from marketstrategyboard.books import BookStore
        self.books = BookStore(settings.cache_folder)
        from marketstrategyboard.commodities import CommodityStore
        self.commodities = CommodityStore(settings.cache_folder)
        self.stocks = StockData(settings.cache_folder)        # shares, daily (Kept #153)
        self.stock_report: dict = {}
        # A signal only counts as a LIVE sighting if its candle closed this recently. Older ones
        # (e.g. Friday's daily candle seen on Monday, or anything that closed while MarketStrategyBoard was
        # off) would pair an old signal with today's price; they're left for backfill instead.
        self.max_log_lag = max_log_lag if max_log_lag is not None else 2 * self.step
        self.last_logged = 0
        self.last_forming = 0
        self.forming_current: list[dict] = []

        self._refresh_lock = threading.Lock()   # one refresh at a time
        self._results_lock = threading.Lock()   # protects the computed results
        self.candles: dict[str, pd.DataFrame] = {}           # the live board's window (board_days)
        self.history_candles: dict[str, pd.DataFrame] = {}   # everything kept (history_days): the backtest add-on
        self._results: dict[tuple, object] = {}
        # the shares' scan and forming list, kept across refreshes while their candles are unchanged (Kept #256)
        self._kept_scans: dict = {}
        self._kept_forming: dict = {}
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
                from marketstrategyboard.markets import instruments
                results = self.cache.update_all(self.source, self.settings.history_days,
                                                instruments(self.settings))
                self.failed_pairs = [r.pair for r in results if r.error]
                errors = {r.error for r in results if r.error}
                self.last_error = "; ".join(sorted(errors)) if errors else None
            if download and self.settings.provider == "oanda":
                self._update_books()
                try:
                    self.commodities.update(self.source, self.settings.history_days)
                except Exception:
                    log.exception("Updating commodity prices failed")
            candles = load_all(self.cache)
            try:
                step = pd.Timedelta(minutes=TIMEFRAMES[self.settings.base_timeframe])
                candles = self.books.attach(candles, step)
                candles = self.commodities.attach(candles, step)
            except Exception:              # optional, like news
                log.exception("Attaching order/position books failed")
            # shares (Kept #153): daily candles from Market Mood Board's IG download, on their own daily base
            if self.news is not None:                 # a local call to Market Mood Board: every refresh
                try:
                    self.stock_report = self.stocks.update(self.news._get)
                except Exception:
                    log.exception("Updating shares failed")
            # Kept #258 (2026-12-01): shares keep the same history_days window as the currencies. Alpha Vantage's
            # history goes back to 1999 and every backtest and track record went through all of it (a signal's track
            # record took over 10 minutes). Market Mood Board keeps the whole history.
            stock_candles = within_days(self.stocks.load_all(), self.settings.history_days)
            if self.news is not None:
                try:
                    step = pd.Timedelta(minutes=TIMEFRAMES[self.settings.base_timeframe])
                    candles = self.news.attach(candles, step)
                    if stock_candles:
                        stock_candles = self.news.attach(stock_candles, pd.Timedelta(days=1))
                except Exception:          # news is optional: never let it stop a refresh
                    log.exception("Attaching news failed")
            if stock_candles:                          # relative strength vs the home index (Kept #154)
                from marketstrategyboard.stocks import attach_index
                stock_candles = attach_index(stock_candles, candles,
                                             pd.Timedelta(minutes=TIMEFRAMES[self.settings.base_timeframe]))
            candles = {**candles, **stock_candles}
            full = candles
            board_days = getattr(self.settings, "board_days", None)
            if board_days and board_days < self.settings.history_days and candles:
                newest = max(df.index[-1] for df in candles.values())
                cut = newest - pd.Timedelta(days=board_days)
                candles = {p: df[df.index >= cut] for p, df in candles.items()}
            with self._results_lock:
                self.candles, self.history_candles, self._results = candles, full, {}
            self.last_refresh = datetime.now(timezone.utc)
            latest = self.signals("rsi", 1)  # also warms the default view so the first request is quick
            self._find_forming()
            if download:
                self._log_live(latest)
                self._log_forming()
            try:            # Kept #257: the strength too, so the first page load after a refresh doesn't wait ~3 s
                self.strength_history("rsi")
            except Exception:
                log.exception("Working out the currency strength failed")
            self._warm_news()
        except Exception as e:  # keep serving the old results
            log.exception("Refresh failed")
            self.last_error = f"{type(e).__name__}: {e}"
        finally:
            self.refreshing = False
            self._refresh_lock.release()

    def _warm_news(self) -> None:
        """Fetch every pair's headlines and calendar in the background (Kept #84): a chart used to wait up to ~2 s
        for Market Mood Board the first time each pair was opened."""
        if self.news is None or not self.candles:
            return

        def run(pairs=sorted(self.candles)):
            for p in pairs:
                try:
                    self.news.stories(p)
                    self.news.events(p, impact=None)
                except Exception:          # news is optional: a warm-up never matters enough to log loudly
                    log.debug("Warming news for %s failed", p, exc_info=True)
        threading.Thread(target=run, name="warm-news", daemon=True).start()

    def _update_books(self) -> None:
        """Top up OANDA's order/position book snapshots (hourly, back up to 3 days; a few requests per hour)."""
        get = getattr(self.source, "_get", None)
        if get is None:
            return
        from marketstrategyboard.markets import PAIRS
        start = pd.Timestamp.now(tz="UTC") - pd.Timedelta(days=3)
        for pair in PAIRS:
            try:
                self.books.update(get, pair, start, every="1h", threads=4)
            except Exception:
                log.exception("Updating the %s books failed", pair)

    def _log_live(self, latest: pd.DataFrame) -> None:
        """Write the newest signals to the live log, with the bid/ask at this moment.

        Only after a download: a scan of old cached candles isn't a live sighting.
        Pairs whose download failed are skipped, so a stale candle is never logged as new.
        Candles that closed more than `max_log_lag` ago are skipped too (see __init__).
        """
        self.last_logged = 0
        if self.signal_log is None or latest.empty:
            return
        seen = self._now()
        fresh = latest[~latest["pair"].isin(self.failed_pairs)]
        if not fresh.empty:
            closes = pd.Series(pd.NaT, index=range(len(fresh)), dtype="datetime64[ns, UTC]")
            for tf in fresh["timeframe"].unique():
                rows = (fresh["timeframe"] == tf).to_numpy()
                closes[rows] = bar_close(pd.DatetimeIndex(fresh.index[rows]), tf)
            fresh = fresh[(closes >= seen - self.max_log_lag).to_numpy()]
        new = self.signal_log.unlogged(fresh)
        if new.empty:
            return
        quotes = {}
        if hasattr(self.source, "quote"):
            for pair in [p for p in new["pair"].unique() if _on_oanda(p)]:
                try:
                    if (q := self.source.quote(pair)) is not None:
                        quotes[pair] = q
                except Exception:  # a missing quote shouldn't lose the signal
                    log.warning("No quote for %s", pair, exc_info=True)
        self.last_logged = self.signal_log.record(new, "live", first_seen=seen.to_pydatetime(), quotes=quotes)
        log.info("Logged %d new signal(s)", self.last_logged)

    def _find_forming(self) -> None:
        """What's forming right now, on every pair and timeframe (shown in the signal list)."""
        try:
            self.forming_current = [it for it in forming_now(self.candles, self.settings.base_timeframe,
                                                             keep=self._kept_forming)
                                    if it["pair"] not in self.failed_pairs]
        except Exception:
            log.exception("Couldn't find forming patterns")
            self.forming_current = []

    def _log_forming(self) -> None:
        """Log patterns that are forming (shape known, not yet confirmed) the first time they're seen,
        with the bid/ask at that moment: as useful as a signal's first_seen."""
        self.last_forming = 0
        if self.signal_log is None:
            return
        try:
            items = self.forming_current
            new = self.signal_log.unlogged_forming(items)
            quotes = {}
            if new and hasattr(self.source, "quote"):
                for pair in {it["pair"] for it in new if _on_oanda(it["pair"])}:
                    try:
                        if (q := self.source.quote(pair)) is not None:
                            quotes[pair] = q
                    except Exception:
                        log.warning("No quote for %s", pair, exc_info=True)
            self.last_forming = self.signal_log.record_forming(new, self._now().to_pydatetime(), quotes)
        except Exception:                    # forming patterns are a bonus: never break the refresh
            log.exception("Couldn't log forming patterns")

    @staticmethod
    def _now() -> pd.Timestamp:
        return pd.Timestamp.now(tz="UTC")  # a method so tests can freeze the clock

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

    def strength_history(self, method: str = "rsi") -> dict[str, pd.DataFrame]:
        """Currency strength over time, per timeframe (currencies as columns)."""
        return self._cached(("strength_history", method), lambda c: strength_by_timeframe(
            c, self.settings.base_timeframe, method) if c else {})

    def strength(self, method: str = "rsi") -> pd.DataFrame:
        hist = self.strength_history(method)
        return strength_snapshot(hist) if hist else pd.DataFrame()

    def signals(self, method: str = "rsi", bars: int = 1) -> pd.DataFrame:
        return self._cached(("signals", method, bars),
                            lambda c: scan_all(c, self.settings.base_timeframe, method, recent_bars=bars,
                                               strategies=self.strategy_store.live(), keep=self._kept_scans))

    def strategies_changed(self) -> None:
        """A strategy was saved, enabled or deleted: recompute signals on the next request."""
        with self._results_lock:
            self._results = {}
            self._kept_scans = {}
