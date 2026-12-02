"""News from Market Mood Board (a separate app, http://127.0.0.1:8766 by default), read over its API.

MarketStrategyBoard never needs it: when Market Mood Board isn't running, news is simply unknown (NaN),
a filter on it blocks, and charts show no news lines.

Two things come in:
  * `news_mood` on the candles: the pair's news mood (base currency's mood minus the quote's, -2..+2),
    known at each candle's close. The lag rule (Market Mood Board DESIGN, "a news lag"): a candle closing
    at t only sees mood computed from findings available by t - lag (default 15 minutes, our collect cycle).
    Mood fades on Market Mood Board's side (half-life 24 h) and counts each story once (clustered copies).
  * stories: headlines about either currency, with when we first had them and their effect on the pair
    (+ good for the pair, i.e. for buying it), for the vertical lines on charts.

  * `news_cot` on the candles: CFTC positioning of large speculators ("whales"), base currency's 3-year COT
    index minus the quote's (-100..+100; +100 = speculators as long the base / short the quote as they have been
    in 3 years). Weekly: each report counts only from its RELEASE (Friday 15:30 New York), not its Tuesday date.
  * `news_consensus` / `news_stories` on the candles (Market Mood Board v0.5): how one-sided the pair's news is
    (0 = evenly split, 1 = every story points the same way; good base news and bad quote news both count as
    "up") and how many distinct stories (clusters) are behind the mood. Same lag rule as the mood.
  * `news_crowd_ig` / `news_crowd_myfxbook` on the candles: retail positioning (% of traders long minus 50,
    -50..+50) from IG's clients and Myfxbook's community, read by Market Mood Board every 30 minutes. A reading
    counts from when it was read (no peeking) and goes stale after CROWD_STALE (a source that stops is unknown,
    not frozen at its last value). A pair only listed the other way round is flipped.
  * `news_rate_diff` on the candles: the base currency's central bank policy rate minus the quote's (% a year,
    from the BIS via Market Mood Board): the carry. Each change counts from the end of the day it took effect.
  * Attention and research data (Kept #126 / #127, Market Mood Board's /api/trends and /api/research), each value
    counted from its `available_at` (Market Mood Board works out when it could first be known):
      `news_attention` Google Trends attention (searches now / usual, 1 = normal), the busier of the two currencies;
      `news_wiki`      the same from Wikipedia page views (last 3 days / median of the 60 before);
      `news_vix`, `news_credit`, `news_stress`, `news_gpr`, `news_epu`: where VIX, the high-yield spread, the St.
                       Louis stress index, geopolitical risk and US policy uncertainty sit in their last year
                       (trailing percentile, 0 = the year's low, 100 = its high), the same for every pair;
      `news_curve`     the US 10y - 2y yield curve (%), the same for every pair;
      `news_yield_diff` base currency's 10-year government yield minus the quote's (%, monthly): slow carry.
      `news_cli_diff`  base currency's OECD leading indicator minus the quote's (Kept #59; 100 = on trend, monthly,
                       first prints as published, from ALFRED; see Market Mood Board's research.py).
  * Central bank decisions (Kept #146, Market Mood Board's /api/decisions, holds included), for post-decision drift:
      `news_cb_move`   how far the pair moved in the hour after the latest decision by either currency's bank, in
                       standard deviations of a normal hour (+ = the pair rose); counted from decision + 1 hour;
      `news_cb_change` that decision's rate change for the pair (+ = base bank hiked or quote bank cut, points);
      `news_cb_days`   days since that decision (from decision + 1 hour, like the others).
  * Earnings (Kept #145, shares only, Market Mood Board's /api/earnings from Alpha Vantage), for post-earnings
    announcement drift (PEAD); each report counts from the end of its report day (22:00 UTC):
      `news_eps_surprise` the latest report's EPS surprise, % of the analysts' estimate (clipped to +-100: an
                       estimate near zero makes huge percentages);
      `news_eps_move`  the share's move on the report day (last close before to first close after), in standard
                       deviations of its daily moves over the 60 days before: the market's own verdict;
      `news_eps_days`  days since the report; all three empty after EPS_STALE (the next quarter replaces them).
  * US data surprises (Kept #149, Market Mood Board's /api/surprises?history=true: first prints since 2020 rebuilt
    from ALFRED, then live), for pairs and instruments with USD in them:
      `news_us_z`      the latest US release's surprise against its recent trend, in standard deviations, averaged
                       over the release's series, + = good for the dollar (higher CPI / PPI / payrolls / job openings,
                       lower unemployment), signed for the pair (USDJPY +, EURUSD -);
      `news_us_move`   how far the pair moved in the hour after that release, in normal hours' standard deviations
                       (daily candles: that day's move), counted from release + 1 hour;
      `news_us_days`   days since that release; all three empty after US_STALE.
  * Short interest (Kept #101, US shares, FINRA via Market Mood Board's /api/short-interest, twice a month, each
    report counted from 10 business days after its settlement date):
      `news_si_days`   days to cover: shares sold short over average daily volume;
      `news_si_change` % change in shares sold short on the previous report (+ = shorts adding);
      both empty after SI_STALE.
  * `news_eps_rev` (Kept #155, shares only, Market Mood Board's /api/revisions): how much the analysts' consensus EPS
    for the next quarter to report moved over the last ~30 days, % (+ = raised), for post-forecast-revision drift.
    Each point counts from its `available_at`; empty after REV_STALE (points are at most ~30 days apart).

The engine stays pure: the board attaches `news_mood` as a price field after loading candles, like bid/ask.
"""

from __future__ import annotations

import http.client
import json
import logging
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import numpy as np
import pandas as pd

from marketstrategyboard.markets import PAIRS, exposures, split_pair

log = logging.getLogger(__name__)

DEFAULT_URL = "http://127.0.0.1:8766"
CACHE_SECONDS = 600
FAILED_CACHE_SECONDS = 60      # a failed fetch is retried after a minute, not remembered for ten
# Kept #255 (2026-12-01): the board refreshes every 15 minutes, so with everything kept for 10 it asked Market Mood
# Board for all ~640 things again every time (~14 s of calls). What changes daily or slower is kept for hours.
KIND_SECONDS = {"earnings": 2 * 3600, "revisions": 6 * 3600, "short": 12 * 3600, "research": 3 * 3600,
                "trends": 6 * 3600, "cot": 6 * 3600, "rate": 6 * 3600, "decisions": 3600}


def _ttl(key: str) -> float:
    """How long a cache entry of this kind ("short:AAPL" -> "short") is kept."""
    return KIND_SECONDS.get(key.split(":", 1)[0], CACHE_SECONDS)
NEWS_COLUMNS = ["news_mood", "news_volume", "news_risk", "news_consensus", "news_stories", "news_event_to", "news_event_since", "news_cot", "news_rate_diff",
                "news_crowd_ig", "news_crowd_myfxbook", "news_attention", "news_wiki", "news_vix", "news_credit",
                "news_stress", "news_gpr", "news_epu", "news_curve", "news_yield_diff", "news_cli_diff", "news_cb_move",
                "news_cb_change", "news_cb_days", "news_eps_surprise", "news_eps_move", "news_eps_days",
                "news_eps_rev", "news_us_z", "news_us_move", "news_us_days", "news_si_days", "news_si_change"]
# market-wide research series shown as a trailing 1-year percentile: column -> Market Mood Board series key
PERCENTILE_SERIES = {"news_vix": "VIX", "news_credit": "HY_SPREAD", "news_stress": "STRESS", "news_gpr": "GPR",
                     "news_epu": "EPU_US"}
PCT_WINDOW, PCT_MIN_POINTS = "365D", 40          # weekly stress has ~52 points a year
# daily news-based indices jump day to day (US uncertainty 69 then 541 on 28-29 Nov 2026): a 7-point average first
PCT_SMOOTH = {"EPU_US": 7, "GPR": 7}
ATTN_RECENT, ATTN_USUAL = 3, 60                  # Wikipedia attention: as Market Mood Board's card
CROWD_SOURCES = ("ig", "myfxbook")
CROWD_STALE = pd.Timedelta(hours=2)        # 4 missed 30-minute readings
CB_REACT = pd.Timedelta(hours=1)           # a decision's move is measured over its first hour, and known after it
CB_VOL_DAYS = 20                           # "a normal hour": the spread of hourly moves over the 20 days before
CB_STALE = pd.Timedelta(days=90)           # a decision older than this says nothing any more
EPS_STALE = pd.Timedelta(days=100)         # a quarter's report is replaced by the next one (~91 days, some slack)
EPS_CLIP = 100.0                           # surprise %: an estimate of $0.01 turns a cent into 100%
REV_STALE = pd.Timedelta(days=40)          # analysts' revisions: the next point is due within ~30 days
SI_STALE = pd.Timedelta(days=35)           # short interest: a report every ~2 weeks
US_STALE = pd.Timedelta(days=30)           # US data: CPI, PPI, jobs and JOLTS come every few days to weeks
# a US release series' z made "good for the dollar": unemployment rising is bad, everything else rising is good
US_GOOD = {"LNS14000000": -1.0}


class NewsClient:
    def __init__(self, url: str = DEFAULT_URL, lag_minutes: float = 15, days: float = 7, step_hours: float = 1,
                 timeout: float = 30, getter=None):
        self.url = url.rstrip("/")
        self.lag = pd.Timedelta(minutes=lag_minutes)
        self.days, self.step_hours, self.timeout = days, step_hours, timeout
        self._get = getter or self._http_get
        self._cache: dict[str, tuple[float, object]] = {}
        self._lock = threading.Lock()
        self.last_error: str | None = None
        self._local = threading.local()            # one kept-open connection per thread (Kept #255)
        self._derived: dict = {}                   # results worked out from a cached answer, kept with it

    def _connect(self) -> http.client.HTTPConnection:
        u = urllib.parse.urlsplit(self.url)
        cls = http.client.HTTPSConnection if u.scheme == "https" else http.client.HTTPConnection
        return cls(u.hostname or "127.0.0.1", u.port, timeout=self.timeout)

    def _http_get(self, path: str, params: dict) -> dict:
        """GET a Market Mood Board answer over this thread's kept-open connection (Kept #255: a new connection for
        each of ~640 calls cost ~6-8 ms each). A connection the server has closed is replaced once; errors are
        raised as urllib's, as before."""
        # doseq: a list (e.g. currency=["USD"]) goes as repeated keys, not its Python repr (found 2026-11-30)
        q = urllib.parse.urlencode({k: v for k, v in params.items() if v is not None}, doseq=True)
        target = f"{urllib.parse.urlsplit(self.url).path.rstrip('/')}{path}?{q}"
        for attempt in (0, 1):
            conn = getattr(self._local, "conn", None)
            reused = conn is not None
            if conn is None:
                conn = self._local.conn = self._connect()
            try:
                conn.request("GET", target, headers={"Accept": "application/json"})
                r = conn.getresponse()
                body = r.read()
            except (http.client.HTTPException, OSError) as e:
                conn.close()
                self._local.conn = None
                if reused and attempt == 0 and not isinstance(e, TimeoutError):
                    continue                      # the server closed an idle connection: once more, on a new one
                raise urllib.error.URLError(e) from e
            if r.will_close:
                conn.close()
                self._local.conn = None
            if r.status >= 400:
                raise urllib.error.HTTPError(f"{self.url}{path}", r.status, r.reason, r.headers, None)
            return json.loads(body)
        raise urllib.error.URLError("unreachable")       # not reached: the second attempt returns or raises

    def _cached(self, key: str, fetch):
        with self._lock:
            hit = self._cache.get(key)
            if hit and time.monotonic() - hit[0] < (_ttl(key) if hit[1] is not None else FAILED_CACHE_SECONDS):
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

    def history(self, currency: str) -> pd.DataFrame | None:
        """One currency's mood, up/down evidence and active stories over the last `days` (None if unreachable)."""
        def fetch():
            d = self._get("/api/history", {"instrument": currency, "days": self.days, "step_hours": self.step_hours})
            idx = pd.to_datetime(d["times"], utc=True)
            n = len(idx)
            cols = {"mood": d["mood"], "up": d.get("up") or [None] * n, "down": d.get("down") or [None] * n,
                    "new": d.get("new_stories") or [None] * n,
                    "stories": d.get("stories_24h") or d.get("active_stories") or [None] * n}
            return pd.DataFrame(cols, index=idx, dtype="float64").sort_index()
        return self._cached(f"hist:{currency}", fetch)

    def mood(self, currency: str) -> pd.Series | None:
        """Mood of one currency over the last `days`, one value per `step_hours` (None if unreachable)."""
        h = self.history(currency)
        return None if h is None else h["mood"]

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
                            "neutral": f.get("neutral"), "backlog": f.get("origin") == "backlog",
                            "cluster": (f.get("cluster") or {}).get("id"),
                            "articles": (f.get("cluster") or {}).get("articles", f.get("copies", 1)),
                            "sources": (f.get("cluster") or {}).get("sources", 1)})
            return out
        return self._cached(f"stories:{pair}", fetch) or []

    def events(self, pair: str, impact: str | None = "high") -> list[dict]:
        """Scheduled releases for either currency of the pair (Market Mood Board's official calendar), sorted by
        time: [{time, currency, title, impact, time_known, source, url}]. Empty when unreachable."""
        # an index or metal: its home currency's events (Market Mood Board's calendar takes currency=)
        where = {"pair": pair} if pair in PAIRS else {"currency": [c for c, _ in exposures(pair)]}

        def fetch():
            d = self._get("/api/calendar", {**where, "impact": impact})
            return sorted(d.get("events", []), key=lambda e: e["time"])
        return self._cached(f"events:{pair}:{impact}", fetch) or []

    def event_times(self, pair: str) -> pd.DatetimeIndex | None:
        """High-impact release times for the pair, or None when Market Mood Board can't be reached."""
        ev = self.events(pair)
        if not ev and self.last_error:
            return None
        return pd.DatetimeIndex(pd.to_datetime([e["time"] for e in ev], utc=True)).sort_values()

    def cot(self, currency: str) -> pd.Series | None:
        """One currency's weekly COT index, indexed by RELEASE time (None if unreachable)."""
        def fetch():
            weeks = [w for w in self._get("/api/cot", {"currency": currency}).get("weeks", [])
                     if w.get("cot_index") is not None]
            s = pd.Series([w["cot_index"] for w in weeks], dtype="float64",
                          index=pd.to_datetime([w["available_at"] for w in weeks], utc=True))
            return s.sort_index()
        return self._cached(f"cot:{currency}", fetch)

    def pair_cot(self, pair: str) -> pd.Series | None:
        """Base COT index minus quote COT index, at each release time (either side's latest report)."""
        base, quote = split_pair(pair)
        cb, cq = self.cot(base), self.cot(quote)
        if cb is None or cq is None or cb.empty or cq.empty:
            return None
        idx = cb.index.union(cq.index)
        return (cb.reindex(idx).ffill() - cq.reindex(idx).ffill()).dropna()

    def rate(self, currency: str) -> pd.Series | None:
        """One currency's policy rate changes (% a year), indexed by when each became known."""
        def fetch():
            ch = self._get("/api/rates", {"currency": currency}).get("changes", [])
            return pd.Series([c["rate"] for c in ch], dtype="float64",
                             index=pd.to_datetime([c["available_at"] for c in ch], utc=True)).sort_index()
        return self._cached(f"rate:{currency}", fetch)

    def pair_rate_diff(self, pair: str) -> pd.Series | None:
        base, quote = split_pair(pair)
        rb, rq = self.rate(base), self.rate(quote)
        if rb is None or rq is None or rb.empty or rq.empty:
            return None
        idx = rb.index.union(rq.index)
        return (rb.reindex(idx).ffill() - rq.reindex(idx).ffill()).dropna().round(4)

    def crowd(self, pair: str) -> dict[str, pd.Series] | None:
        """Retail positioning per source (% long minus 50), indexed by when each reading was taken. None when
        Market Mood Board is unreachable; a source with no readings is left out."""
        def fetch():
            flip, rows = False, self._get("/api/positioning/history", {"instrument": pair}).get("rows", [])
            if not rows:                                      # listed the other way round (e.g. JPYUSD)?
                rows = self._get("/api/positioning/history", {"instrument": pair[3:] + pair[:3]}).get("rows", [])
                flip = True
            out = {}
            for src in CROWD_SOURCES:
                mine = [r for r in rows if r.get("source") == src and r.get("long_pct") is not None]
                if mine:
                    vals = [(r["short_pct"] if flip else r["long_pct"]) - 50 for r in mine]
                    out[src] = pd.Series(vals, dtype="float64",
                                         index=pd.to_datetime([r["at"] for r in mine], utc=True)).sort_index()
            return out
        return self._cached(f"crowd:{pair}", fetch)

    # --- attention and research data (Kept #126 / #127) ---------------------------------------

    def research(self, key: str) -> pd.DataFrame | None:
        """One research series' points: columns date (the period) and value, indexed by available_at."""
        def fetch():
            pts = self._get("/api/research", {"series": key}).get("points", [])
            return pd.DataFrame({"date": pd.to_datetime([p["date"] for p in pts], utc=True),
                                 "value": [float(p["value"]) for p in pts]},
                                index=pd.to_datetime([p["available_at"] for p in pts], utc=True)).sort_index()
        return self._cached(f"research:{key}", fetch)

    def percentile(self, key: str) -> pd.Series | None:
        """Where each value sat in the year before it (trailing, by period date): 0 = the year's low, 100 = its high,
        indexed by when it became known."""
        df = self.research(key)
        if df is None or df.empty:
            return None
        memo = self._derived.get(("pct", key))
        if memo is not None and memo[0] is df:         # Kept #255: worked out once per answer, not every refresh
            return memo[1]
        s = pd.Series(df["value"].to_numpy(), index=pd.DatetimeIndex(df["date"]))
        if key in PCT_SMOOTH:
            s = s.rolling(PCT_SMOOTH[key], min_periods=PCT_SMOOTH[key]).mean()
        # the share of the window at or below the newest value = its rank (ties counted high) over the count; ~25x
        # faster than a Python function per window and the same numbers (checked 2026-12-01 on all five series:
        # identical in the last 5 years; 1985's first year differs, where smoothing leaves blanks)
        pct = s.rolling(PCT_WINDOW, min_periods=PCT_MIN_POINTS).rank(method="max", pct=True) * 100.0
        out = pd.Series(pct.to_numpy(), index=df.index).dropna().round(1)
        self._derived[("pct", key)] = (df, out)
        return out

    def wiki_attention(self, code: str) -> pd.Series | None:
        """Wikipedia attention for one instrument: mean of the last 3 days over the median of the 60 before."""
        df = self.research(f"WIKI_{code}")
        if df is None or df.empty:
            return None
        v = pd.Series(df["value"].to_numpy(), index=df.index)
        usual = v.shift(ATTN_RECENT).rolling(ATTN_USUAL, min_periods=ATTN_USUAL).median()
        return (v.rolling(ATTN_RECENT).mean() / usual.where(usual > 0)).dropna().round(3)

    def trends_attention(self, code: str) -> pd.Series | None:
        """Google Trends attention for one instrument over time (Market Mood Board's history: weekly, then daily)."""
        def fetch():
            pts = self._get("/api/trends", {"instrument": code, "history": "true"}).get("points", [])
            return pd.Series([float(p["attention"]) for p in pts], dtype="float64",
                             index=pd.to_datetime([p["available_at"] for p in pts], utc=True)).sort_index()
        return self._cached(f"trends:{code}", fetch)

    @staticmethod
    def _busier(a: pd.Series | None, b: pd.Series | None) -> pd.Series | None:
        """The higher of two attention series at each time (either alone if the other is missing)."""
        if (a is None or a.empty) and (b is None or b.empty):
            return None
        if a is None or a.empty:
            return b
        if b is None or b.empty:
            return a
        idx = a.index.union(b.index)
        return pd.concat([a.reindex(idx).ffill(), b.reindex(idx).ffill()], axis=1).max(axis=1).dropna()

    def pair_attention(self, pair: str, source: str) -> pd.Series | None:
        base, quote = split_pair(pair)
        fn = self.trends_attention if source == "trends" else self.wiki_attention
        return self._busier(fn(base), fn(quote))

    def pair_yield_diff(self, pair: str) -> pd.Series | None:
        """Base 10-year government yield minus the quote's (%), at each time either became known."""
        base, quote = split_pair(pair)
        a, b = self.research(f"LT_{base}"), self.research(f"LT_{quote}")
        if a is None or b is None or a.empty or b.empty:
            return None
        idx = a.index.union(b.index)
        return (a["value"].reindex(idx).ffill() - b["value"].reindex(idx).ffill()).dropna().round(4)

    def pair_cli_diff(self, pair: str) -> pd.Series | None:
        """Base currency's OECD leading indicator minus the quote's, at each time either became known (Kept #59)."""
        base, quote = split_pair(pair)
        a, b = self.research(f"CLI_{base}"), self.research(f"CLI_{quote}")
        if a is None or b is None or a.empty or b.empty:
            return None
        idx = a.index.union(b.index)
        return (a["value"].reindex(idx).ffill() - b["value"].reindex(idx).ffill()).dropna().round(4)

    def curve(self) -> pd.Series | None:
        df = self.research("CURVE")
        return None if df is None or df.empty else df["value"]

    # --- on the candles ---------------------------------------------------------------------

    # --- central bank decisions (Kept #146) -------------------------------------------------------------

    def decisions(self, currency: str) -> list[dict]:
        """One currency's past central bank decisions (holds included), oldest first; None when unreachable."""
        def fetch():
            return self._get("/api/decisions", {"currency": currency}).get("decisions", [])
        return self._cached(f"decisions:{currency}", fetch)

    def pair_decisions(self, pair: str, closes: pd.Series) -> pd.DataFrame | None:
        """Every decision by either currency's bank, indexed by when its first-hour move is known (decision + 1 h):
        move (z, + = the pair rose), change (for the pair), time (the decision). `closes` = the pair's closes
        indexed by each candle's CLOSE time."""
        rows = []
        for cur, sign in exposures(pair):              # a pair: base +, quote -; an index: its home currency +
            got = self.decisions(cur)
            if got is None:
                return None
            rows += [(pd.Timestamp(d["time"]), sign * d["change"] if d.get("change") is not None else np.nan)
                     for d in got]
        if not rows or closes is None or len(closes) < 10:
            return None
        rows.sort(key=lambda r: r[0])
        return decision_moves([r[0] for r in rows], [r[1] for r in rows], closes)

    # --- earnings (Kept #145, shares) ---------------------------------------------------------------

    def earnings(self, ticker: str) -> list[dict] | None:
        """A share's reported quarters, oldest first (None when unreachable)."""
        def fetch():
            return self._get("/api/earnings", {"ticker": ticker}).get("reports", [])
        return self._cached(f"earnings:{ticker}", fetch)

    def stock_earnings(self, ticker: str, closes: pd.Series | None) -> pd.DataFrame | None:
        """Each report indexed by the close that first sees it: move (z, report-day reaction), surprise (% of the
        estimate, clipped), time (when it became public). `closes` indexed by each daily candle's CLOSE time."""
        got = self.earnings(ticker)
        if not got or closes is None or len(closes) < 10:
            return None
        rows = sorted((pd.Timestamp(r["available_at"]), r.get("surprise_pct")) for r in got)
        sur = [float(np.clip(v, -EPS_CLIP, EPS_CLIP)) if v is not None else np.nan for _, v in rows]
        ct = pd.DatetimeIndex(closes.index).as_unit("ns").asi8
        out = _daily_decision_moves([t for t, _ in rows], sur, ct, np.log(closes.to_numpy(float)))
        return out.rename(columns={"change": "surprise"})

    def us_surprises(self) -> pd.DataFrame | None:
        """US releases (Kept #149): one row per release time with its z made good-for-the-dollar (+), averaged over
        the release's series. None when unreachable."""
        def fetch():
            rows = [r for r in self._get("/api/surprises", {"history": "true"}).get("history", [])
                    if r.get("z") is not None and r.get("release")]
            if not rows:
                return pd.DataFrame(columns=["z"])
            df = pd.DataFrame({"time": pd.to_datetime([r["release"] for r in rows], utc=True),
                               "z": [float(r["z"]) * US_GOOD.get(r["series"], 1.0) for r in rows]})
            return df.groupby("time")[["z"]].mean().sort_index()
        return self._cached("us_surprises", fetch)

    def pair_us_surprises(self, pair: str, closes: pd.Series | None) -> pd.DataFrame | None:
        """The US releases signed for the pair, indexed by when the first-hour move is known: move, z, time."""
        sign = dict(exposures(pair)).get("USD")
        got = self.us_surprises()
        if sign is None or got is None or not len(got) or closes is None or len(closes) < 10:
            return None
        out = decision_moves(list(got.index), list(sign * got["z"].to_numpy(float)), closes)
        return out.rename(columns={"change": "z"})

    def short_interest(self, ticker: str) -> pd.DataFrame | None:
        """A US share's FINRA short interest (days to cover, % change), indexed by when each report counts."""
        def fetch():
            rows = self._get("/api/short-interest", {"ticker": ticker}).get("reports", [])
            return pd.DataFrame({"days": [r.get("days_to_cover") for r in rows],
                                 "change": [r.get("change_pct") for r in rows]}, dtype="float64",
                                index=pd.to_datetime([r["available_at"] for r in rows], utc=True)).sort_index()
        return self._cached(f"short:{ticker}", fetch)

    def revisions(self, ticker: str) -> pd.Series | None:
        """A share's ~30-day consensus EPS change (%), indexed by when each point was known (Kept #155)."""
        def fetch():
            rows = self._get("/api/revisions", {"ticker": ticker}).get("revisions", [])
            return pd.Series([float(r["change_pct"]) for r in rows], dtype="float64",
                             index=pd.to_datetime([r["available_at"] for r in rows], utc=True)).sort_index()
        return self._cached(f"revisions:{ticker}", fetch)

    def pair_mood(self, pair: str) -> pd.Series | None:
        base, quote = split_pair(pair)
        mb, mq = self.mood(base), self.mood(quote)
        if mb is None or mq is None:
            return None
        return (mb - mq.reindex(mb.index)).dropna()

    def pair_volume(self, pair: str) -> pd.Series | None:
        """News flow for the pair: stories in the last 6 hours / the usual 6-hour count over the days before
        (at least 2 days of baseline). 1 = normal, 2 = twice the usual flow."""
        base, quote = split_pair(pair)
        hb, hq = self.history(base), self.history(quote)
        if hb is None or hq is None or hb["new"].isna().all():
            return None
        v = (hb["new"].fillna(0) + hq["new"].reindex(hb.index).fillna(0))
        per = max(1, round(6 / self.step_hours))
        recent = v.rolling(per).sum()
        usual = recent.shift(per).rolling(round(24 * 7 / self.step_hours), min_periods=round(48 / self.step_hours)).mean()
        return (recent / usual.where(usual >= 1)).round(3).dropna()     # a near-empty baseline makes no sense of spikes

    def risk(self) -> pd.Series | None:
        """Market Mood Board's risk on / risk off gauge (the same for every pair)."""
        def fetch():
            d = self._get("/api/risk", {"days": self.days, "step_hours": self.step_hours})
            return pd.Series(d["risk"], index=pd.to_datetime(d["times"], utc=True), dtype="float64").sort_index().dropna()
        return self._cached("risk", fetch)

    def pair_clusters(self, pair: str) -> pd.DataFrame | None:
        """The pair's news consensus (0..1) and number of distinct stories, at each history step."""
        base, quote = split_pair(pair)
        hb, hq = self.history(base), self.history(quote)
        if hb is None or hq is None:
            return None
        hq = hq.reindex(hb.index)
        up, down = hb["up"] + hq["down"], hb["down"] + hq["up"]
        total = up + down
        cons = ((up - down).abs() / total).where(total > 0)
        return pd.DataFrame({"consensus": cons.round(3), "stories": hb["stories"] + hq["stories"]}).dropna(how="all")

    def _known(self, s: pd.Series | None, index: pd.DatetimeIndex, step: pd.Timedelta) -> pd.Series:
        """The value known at each candle's close minus the lag; NaN before Market Mood Board's window."""
        col = pd.Series(float("nan"), index=index)
        if s is None or not len(s) or not len(index):
            return col
        known_at = index + step - self.lag
        pos = s.index.searchsorted(known_at, side="right") - 1
        ok = pos >= 0
        vals = col.to_numpy().copy()
        vals[ok] = s.to_numpy()[pos[ok]]
        vals[known_at < s.index[0]] = float("nan")           # no stale values from before the window
        return pd.Series(vals, index=index)

    def _attach_other(self, pair: str, df: pd.DataFrame, step: pd.Timedelta, market_wide: dict) -> pd.DataFrame:
        """An index or metal (2026-11-30, step 1 of stocks): the per-currency pair features (mood, COT, carry, crowd,
        attention, yield spread) stay empty; market-wide data, the risk gauge, its home currency's calendar and
        central bank decisions (the move measured on the instrument itself) are filled in."""
        known = df.index + step
        cols = _empty_news(df)
        cols.update({col: asof_values(known, s) for col, s in market_wide.items()})
        cols["news_risk"] = self._known(self.risk(), df.index, step).to_numpy()
        cols.update(decision_columns(known, self.pair_decisions(
            pair, pd.Series(df["close"].to_numpy(float), index=known) if "close" in df else None)))
        cols.update(us_surprise_columns(known, self.pair_us_surprises(       # US data surprises (Kept #149)
            pair, pd.Series(df["close"].to_numpy(float), index=known) if "close" in df else None)))
        cols.update({k: v.to_numpy() for k, v in event_minutes(df.index, self.event_times(pair)).items()})
        from marketstrategyboard.markets import INSTRUMENTS
        if getattr(INSTRUMENTS.get(pair), "kind", "") == "stock":       # IG client sentiment for shares (Kept #154)
            crowd = self.crowd(pair) or {}
            cols.update({f"news_crowd_{src}": asof_values(known, crowd.get(src), max_age=CROWD_STALE)
                         for src in CROWD_SOURCES})
            cols.update(earnings_columns(known, self.stock_earnings(        # post-earnings drift (Kept #145)
                pair, pd.Series(df["close"].to_numpy(float), index=known) if "close" in df else None)))
            cols["news_eps_rev"] = asof_values(known, self.revisions(pair), max_age=REV_STALE)   # Kept #155
            si = self.short_interest(pair)                                                       # Kept #101
            for col, src in (("news_si_days", "days"), ("news_si_change", "change")):
                cols[col] = asof_values(known, None if si is None or si.empty else si[src], max_age=SI_STALE)
        return df.assign(**cols)

    def attach(self, candles: dict[str, pd.DataFrame], step: pd.Timedelta) -> dict[str, pd.DataFrame]:
        """Add the news columns to each pair's base candles (NaN where unknown). Returns new frames."""
        out = {}
        market_wide = {col: self.percentile(key) for col, key in PERCENTILE_SERIES.items()}
        market_wide["news_curve"] = self.curve()
        for pair, df in candles.items():
            known = df.index + step
            if pair not in PAIRS:                       # indices and metals: market-wide data, events, decisions
                out[pair] = self._attach_other(pair, df, step, market_wide)
                continue
            df = df.assign(news_attention=asof_values(known, self.pair_attention(pair, "trends")),
                           news_wiki=asof_values(known, self.pair_attention(pair, "wiki")),
                           news_yield_diff=asof_values(known, self.pair_yield_diff(pair)),
                           news_cli_diff=asof_values(known, self.pair_cli_diff(pair)),
                           **{col: asof_values(known, s) for col, s in market_wide.items()})
            col = self._known(self.pair_mood(pair), df.index, step)
            cl = self.pair_clusters(pair)
            df = df.assign(news_risk=self._known(self.risk(), df.index, step),
                           news_volume=self._known(self.pair_volume(pair), df.index, step),
                           news_consensus=self._known(None if cl is None else cl["consensus"], df.index, step),
                           news_stories=self._known(None if cl is None else cl["stories"], df.index, step))
            df = df.assign(**decision_columns(df.index + step, self.pair_decisions(
                pair, pd.Series(df["close"].to_numpy(float), index=df.index + step) if "close" in df else None)))
            df = df.assign(**us_surprise_columns(df.index + step, self.pair_us_surprises(       # Kept #149
                pair, pd.Series(df["close"].to_numpy(float), index=df.index + step) if "close" in df else None)))
            out[pair] = df.assign(news_mood=col, news_cot=asof_values(df.index + step, self.pair_cot(pair)),
                                  news_rate_diff=asof_values(df.index + step, self.pair_rate_diff(pair)),
                                  **{f"news_crowd_{src}": asof_values(df.index + step, (self.crowd(pair) or {}).get(src),
                                                                      max_age=CROWD_STALE) for src in CROWD_SOURCES},
                                  **event_minutes(df.index, self.event_times(pair)))
        return out


def _empty_news(df: pd.DataFrame) -> dict[str, np.ndarray]:
    return {c: np.full(len(df), np.nan) for c in NEWS_COLUMNS}


def asof_values(known_at: pd.DatetimeIndex, s: pd.Series | None, max_age: pd.Timedelta | None = None) -> pd.Series:
    """The latest value of `s` at or before each `known_at` (NaN before its first value or when s is None),
    indexed like the candles (known_at - step). With max_age, a value older than that is NaN (stale)."""
    vals = np.full(len(known_at), np.nan)
    if s is not None and len(s):
        pos = s.index.searchsorted(known_at, side="right") - 1
        ok = pos >= 0
        if max_age is not None:
            age = np.full(len(known_at), np.inf)
            age[ok] = (known_at[ok] - s.index[pos[ok]]) / pd.Timedelta(seconds=1)
            ok &= age <= max_age.total_seconds()
        vals[ok] = s.to_numpy()[pos[ok]]
    return vals


def decision_moves(times: list, changes: list, closes: pd.Series) -> pd.DataFrame:
    """For each decision at time T: the pair's log move from the last close at or before T to the last close at or
    before T + 1 hour, over the spread (std) of hourly log moves in the 20 days before T. Only closed candles, so
    the value exists from T + 1 hour. Decisions without candles around them are left out."""
    ct = pd.DatetimeIndex(closes.index).as_unit("ns").asi8
    lc = np.log(closes.to_numpy(float))
    if len(ct) > 2 and np.median(np.diff(ct)) >= 20 * 3_600 * 10**9:
        return _daily_decision_moves(times, changes, ct, lc)
    hour = CB_REACT.value
    out_t, out = [], []
    for t, ch in zip(times, changes):
        t0 = pd.Timestamp(t).as_unit("ns").value
        i0 = ct.searchsorted(t0, side="right") - 1
        i1 = ct.searchsorted(t0 + hour, side="right") - 1
        if i0 < 0 or i1 <= i0 or t0 - ct[i0] > 2 * hour or (t0 + hour) - ct[i1] > hour:
            continue                                   # no candles right before / after (weekend, gap)
        grid = np.arange(t0 - CB_VOL_DAYS * 86_400 * 10**9, t0 + 1, hour)
        gi = ct.searchsorted(grid, side="right") - 1
        g = lc[gi[gi >= 0]]
        steps = np.diff(g)
        steps = steps[steps != 0]                      # closed-market hours repeat the last close
        if len(steps) < 50:
            continue
        sd = steps.std()
        if not sd > 0:
            continue
        out_t.append(pd.Timestamp(t0 + hour, tz="UTC"))
        out.append({"move": round(float((lc[i1] - lc[i0]) / sd), 3), "change": ch, "time": pd.Timestamp(t0, tz="UTC")})
    return pd.DataFrame(out, index=pd.DatetimeIndex(out_t)) if out else pd.DataFrame(columns=["move", "change", "time"])


def _daily_decision_moves(times, changes, ct, lc) -> pd.DataFrame:
    """Daily candles (shares): the move from the last close before T to the FIRST close after it (the day that
    took the decision), over the std of daily moves in the 60 days before; known at that close."""
    day = 86_400 * 10**9
    out_t, out = [], []
    for t, ch in zip(times, changes):
        t0 = pd.Timestamp(t).as_unit("ns").value
        i0 = ct.searchsorted(t0, side="right") - 1
        i1 = ct.searchsorted(t0, side="left")
        if i1 == i0:
            i1 += 1
        if i0 < 0 or i1 >= len(ct) or ct[i1] - t0 > 4 * day:
            continue
        past = lc[(ct > ct[i0] - 60 * day) & (ct <= ct[i0])]
        steps = np.diff(past)
        if len(steps) < 20 or not steps.std() > 0:
            continue
        out_t.append(pd.Timestamp(int(ct[i1]), tz="UTC"))
        out.append({"move": round(float((lc[i1] - lc[i0]) / steps.std()), 3), "change": ch,
                    "time": pd.Timestamp(t0, tz="UTC")})
    return pd.DataFrame(out, index=pd.DatetimeIndex(out_t)) if out else pd.DataFrame(columns=["move", "change", "time"])


def decision_columns(known_at: pd.DatetimeIndex, dec: pd.DataFrame | None) -> dict[str, np.ndarray]:
    """news_cb_move / news_cb_change / news_cb_days at each candle: the latest decision whose first hour had passed
    by the candle's close; NaN without data or when that decision is older than CB_STALE."""
    n = len(known_at)
    nan = {k: np.full(n, np.nan) for k in ("news_cb_move", "news_cb_change", "news_cb_days")}
    if dec is None or not len(dec):
        return nan
    k = pd.DatetimeIndex(known_at).as_unit("ns").asi8
    idx = pd.DatetimeIndex(dec.index).as_unit("ns").asi8
    pos = idx.searchsorted(k, side="right") - 1
    ok = pos >= 0
    dtime = pd.DatetimeIndex(dec["time"]).as_unit("ns").asi8
    days = np.full(n, np.nan)
    days[ok] = (k[ok] - dtime[pos[ok]]) / 86_400e9
    ok &= days <= CB_STALE / pd.Timedelta(days=1)
    for col, src in (("news_cb_move", "move"), ("news_cb_change", "change")):
        nan[col][ok] = dec[src].to_numpy(float)[pos[ok]]
    nan["news_cb_days"][ok] = np.round(days[ok], 3)
    return nan


def us_surprise_columns(known_at: pd.DatetimeIndex, ev: pd.DataFrame | None) -> dict[str, np.ndarray]:
    """news_us_z / news_us_move / news_us_days at each candle: the latest US release whose first hour had passed by the
    candle's close; NaN without data, for pairs without USD, or once older than US_STALE."""
    n = len(known_at)
    out = {k: np.full(n, np.nan) for k in ("news_us_z", "news_us_move", "news_us_days")}
    if ev is None or not len(ev):
        return out
    k = pd.DatetimeIndex(known_at).as_unit("ns").asi8
    pos = pd.DatetimeIndex(ev.index).as_unit("ns").asi8.searchsorted(k, side="right") - 1
    ok = pos >= 0
    days = np.full(n, np.nan)
    days[ok] = (k[ok] - pd.DatetimeIndex(ev["time"]).as_unit("ns").asi8[pos[ok]]) / 86_400e9
    ok &= days <= US_STALE / pd.Timedelta(days=1)
    out["news_us_z"][ok] = ev["z"].to_numpy(float)[pos[ok]]
    out["news_us_move"][ok] = ev["move"].to_numpy(float)[pos[ok]]
    out["news_us_days"][ok] = np.round(days[ok], 3)
    return out


def earnings_columns(known_at: pd.DatetimeIndex, rep: pd.DataFrame | None) -> dict[str, np.ndarray]:
    """news_eps_surprise / news_eps_move / news_eps_days at each candle: the latest report seen by the candle's close;
    NaN without data or once it is older than EPS_STALE."""
    n = len(known_at)
    out = {k: np.full(n, np.nan) for k in ("news_eps_surprise", "news_eps_move", "news_eps_days")}
    if rep is None or not len(rep):
        return out
    k = pd.DatetimeIndex(known_at).as_unit("ns").asi8
    pos = pd.DatetimeIndex(rep.index).as_unit("ns").asi8.searchsorted(k, side="right") - 1
    ok = pos >= 0
    days = np.full(n, np.nan)
    days[ok] = (k[ok] - pd.DatetimeIndex(rep["time"]).as_unit("ns").asi8[pos[ok]]) / 86_400e9
    ok &= days <= EPS_STALE / pd.Timedelta(days=1)
    out["news_eps_surprise"][ok] = rep["surprise"].to_numpy(float)[pos[ok]]
    out["news_eps_move"][ok] = rep["move"].to_numpy(float)[pos[ok]]
    out["news_eps_days"][ok] = np.round(days[ok], 3)
    return out


def event_minutes(index: pd.DatetimeIndex, events: pd.DatetimeIndex | None) -> dict[str, pd.Series]:
    """Minutes from each candle's OPEN until the next scheduled release (`news_event_to`) and since the last one
    (`news_event_since`). Scheduled times are known in advance, so no lag. NaN when unknown (no calendar)."""
    nan = pd.Series(float("nan"), index=index)
    if events is None or len(index) == 0:
        return {"news_event_to": nan, "news_event_since": nan.copy()}
    ev = pd.DatetimeIndex(events).as_unit("ns").asi8     # both in ns: pandas may store seconds or microseconds
    t = pd.DatetimeIndex(index).as_unit("ns").asi8
    nxt = ev.searchsorted(t, side="left")
    prv = ev.searchsorted(t, side="right") - 1
    to = pd.Series(float("nan"), index=index)
    since = to.copy()
    ok = nxt < len(ev)
    to[ok] = (ev[nxt[ok]] - t[ok]) / 6e10
    ok = prv >= 0
    since[ok] = (t[ok] - ev[prv[ok]]) / 6e10
    return {"news_event_to": to, "news_event_since": since}


def one_per_story(stories: list[dict]) -> list[dict]:
    """Copies of one story (a Market Mood Board cluster) shown once: the first copy we had, with the count."""
    seen: dict = {}
    for s in sorted(stories, key=lambda s: s["time"]):
        key = s.get("cluster") or s["title"]
        if key not in seen:
            seen[key] = s
    return sorted(seen.values(), key=lambda s: s["time"], reverse=True)


def stories_between(stories: list[dict], start: pd.Timestamp, end: pd.Timestamp) -> list[dict]:
    return [s for s in stories if start <= pd.Timestamp(s["time"]) <= end]
