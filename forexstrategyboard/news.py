"""News from Market Mood Board (a separate app, http://127.0.0.1:8766 by default), read over its API.

ForexStrategyBoard never needs it: when Market Mood Board isn't running, news is simply unknown (NaN),
a filter on it blocks, and charts show no news lines.

Two things come in:
  * `news_mood` on the candles: the pair's news mood (base currency's mood minus the quote's, -2..+2),
    known at each candle's close. The lag rule (Market Mood Board DESIGN, "a news lag"): a candle closing
    at t only sees mood computed from findings available by t - lag (default 15 minutes, our collect cycle).
    Mood fades on Market Mood Board's side (half-life 24 h) and counts each story once (clustered copies).
  * stories: headlines about either currency, with when we first had them and their effect on the pair
    (+ good for the pair, i.e. for buying it), for the vertical lines on charts.

The engine stays pure: the board attaches `news_mood` as a price field after loading candles, like bid/ask.
"""

from __future__ import annotations

import json
import logging
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import pandas as pd

from forexstrategyboard.markets import split_pair

log = logging.getLogger(__name__)

DEFAULT_URL = "http://127.0.0.1:8766"
CACHE_SECONDS = 600
NEWS_COLUMNS = ["news_mood"]


class NewsClient:
    def __init__(self, url: str = DEFAULT_URL, lag_minutes: float = 15, days: float = 7, step_hours: float = 1,
                 timeout: float = 5, getter=None):
        self.url = url.rstrip("/")
        self.lag = pd.Timedelta(minutes=lag_minutes)
        self.days, self.step_hours, self.timeout = days, step_hours, timeout
        self._get = getter or self._http_get
        self._cache: dict[str, tuple[float, object]] = {}
        self._lock = threading.Lock()
        self.last_error: str | None = None

    def _http_get(self, path: str, params: dict) -> dict:
        q = urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})
        with urllib.request.urlopen(f"{self.url}{path}?{q}", timeout=self.timeout) as r:
            return json.load(r)

    def _cached(self, key: str, fetch):
        with self._lock:
            hit = self._cache.get(key)
            if hit and time.monotonic() - hit[0] < CACHE_SECONDS:
                return hit[1]
        try:
            value = fetch()
            self.last_error = None
        except (urllib.error.URLError, OSError, ValueError, KeyError) as e:
            self.last_error = f"Market Mood Board not reachable at {self.url} ({type(e).__name__})"
            value = None
        with self._lock:
            self._cache[key] = (time.monotonic(), value)
        return value

    # --- what Market Mood Board knows -----------------------------------------------------

    def mood(self, currency: str) -> pd.Series | None:
        """Mood of one currency over the last `days`, one value per `step_hours` (None if unreachable)."""
        def fetch():
            d = self._get("/api/history", {"instrument": currency, "days": self.days, "step_hours": self.step_hours})
            s = pd.Series(d["mood"], index=pd.to_datetime(d["times"], utc=True), dtype="float64")
            return s.sort_index()
        return self._cached(f"mood:{currency}", fetch)

    def stories(self, pair: str, limit: int = 200) -> list[dict]:
        """Headlines about either side of the pair, newest first, with their effect on the pair."""
        def fetch():
            d = self._get("/api/sentiment", {"instrument": pair, "limit": limit})
            out = []
            for f in d.get("findings", []):
                when = f.get("available_at") or f.get("first_seen")
                if not when:
                    continue
                out.append({"time": pd.Timestamp(when).tz_convert("UTC").isoformat(), "title": f.get("title", ""),
                            "url": f.get("url"), "source": f.get("source"), "side": f.get("side"),
                            "currency": f.get("instrument"), "effect": f.get("effect"),
                            "neutral": f.get("neutral"), "backlog": f.get("origin") == "backlog"})
            return out
        return self._cached(f"stories:{pair}", fetch) or []

    # --- on the candles ---------------------------------------------------------------------

    def pair_mood(self, pair: str) -> pd.Series | None:
        base, quote = split_pair(pair)
        mb, mq = self.mood(base), self.mood(quote)
        if mb is None or mq is None:
            return None
        return (mb - mq.reindex(mb.index)).dropna()

    def attach(self, candles: dict[str, pd.DataFrame], step: pd.Timedelta) -> dict[str, pd.DataFrame]:
        """Add `news_mood` to each pair's base candles (NaN where unknown). Returns new frames."""
        out = {}
        for pair, df in candles.items():
            m = self.pair_mood(pair)
            col = pd.Series(float("nan"), index=df.index)
            if m is not None and len(m) and len(df):
                known_at = df.index + step - self.lag          # the candle's close, minus the lag
                pos = m.index.searchsorted(known_at, side="right") - 1
                ok = pos >= 0
                vals = col.to_numpy().copy()
                vals[ok] = m.to_numpy()[pos[ok]]
                # beyond Market Mood Board's window there is no mood: keep NaN rather than a stale value
                vals[known_at < m.index[0]] = float("nan")
                col = pd.Series(vals, index=df.index)
            out[pair] = df.assign(news_mood=col)
        return out


def stories_between(stories: list[dict], start: pd.Timestamp, end: pd.Timestamp) -> list[dict]:
    return [s for s in stories if start <= pd.Timestamp(s["time"]) <= end]
