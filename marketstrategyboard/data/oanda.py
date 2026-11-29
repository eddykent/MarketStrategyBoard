"""OANDA v20 REST adapter: downloads mid, bid and ask candles (one request, price="MBA").

Read-only: this module only ever calls the candles endpoint. It has no code for orders.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Callable

import pandas as pd

from math import nan

from marketstrategyboard.data.base import QUOTE_COLUMNS, normalise, utc
from marketstrategyboard.markets import split_pair

HOSTS = {
    "practice": "https://api-fxpractice.oanda.com",
    "live": "https://api-fxtrade.oanda.com",
}
GRANULARITY = {"5m": "M5", "10m": "M10", "15m": "M15", "1h": "H1", "4h": "H4", "D": "D", "W": "W"}
MAX_COUNT = 5000  # OANDA's limit per request
RETRY_STATUSES = {429, 500, 502, 503, 504}

# (path, params) -> parsed JSON. Swappable so tests never touch the network.
Getter = Callable[[str, dict], dict]


class OandaError(RuntimeError):
    pass


class OandaSource:
    name = "oanda"

    def __init__(self, token: str, environment: str = "practice", getter: Getter | None = None,
                 retries: int = 3, timeout: float = 30.0):
        if environment not in HOSTS:
            raise ValueError(f"environment must be one of {tuple(HOSTS)}")
        self._token = token
        self._host = HOSTS[environment]
        self.environment = environment
        self._retries = retries
        self._timeout = timeout
        self._get = getter or self._http_get

    def __repr__(self) -> str:
        return f"OandaSource(environment={self.environment!r})"  # never show the token

    def _http_get(self, path: str, params: dict) -> dict:
        url = f"{self._host}{path}?{urllib.parse.urlencode(params)}"
        req = urllib.request.Request(url, headers={
            "Authorization": f"Bearer {self._token}",
            "Accept-Datetime-Format": "RFC3339",
        })
        for attempt in range(self._retries + 1):
            try:
                with urllib.request.urlopen(req, timeout=self._timeout) as r:
                    return json.load(r)
            except urllib.error.HTTPError as e:
                if e.code in RETRY_STATUSES and attempt < self._retries:
                    time.sleep(2 ** attempt)
                    continue
                detail = e.read().decode(errors="replace")[:300]
                if e.code == 401:
                    raise OandaError("OANDA rejected the token (401). Check [oanda] token in settings.toml.") from None
                raise OandaError(f"OANDA HTTP {e.code}: {detail}") from None
            except urllib.error.URLError as e:
                if attempt < self._retries:
                    time.sleep(2 ** attempt)
                    continue
                raise OandaError(f"Could not reach OANDA: {e.reason}") from None
        raise AssertionError("unreachable")

    def quote(self, pair: str) -> tuple[float, float] | None:
        """Latest (bid, ask), from the newest 5-second candle (no account ID needed). None if unavailable."""
        base, quote = split_pair(pair)
        candles = self._get(f"/v3/instruments/{base}_{quote}/candles",
                            {"granularity": "S5", "price": "BA", "count": 1}).get("candles", [])
        if not candles or "bid" not in candles[-1] or "ask" not in candles[-1]:
            return None
        return float(candles[-1]["bid"]["c"]), float(candles[-1]["ask"]["c"])

    def fetch(self, pair: str | None, timeframe: str, start, end=None, quotes: bool = True,
              instrument: str | None = None) -> pd.DataFrame:
        """Candles for a pair, or for any OANDA `instrument` (e.g. "WTICO_USD") when given."""
        if timeframe not in GRANULARITY:
            raise ValueError(f"OANDA does not support timeframe {timeframe!r}")
        if instrument is None:
            base, quote = split_pair(pair)
            instrument = f"{base}_{quote}"
        path = f"/v3/instruments/{instrument}/candles"
        start = utc(start)
        end = utc(end) if end is not None else None

        rows: list[tuple] = []
        cursor, first = start, True
        while True:
            params = {
                "granularity": GRANULARITY[timeframe],
                "price": "MBA" if quotes else "M",
                "from": cursor.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "count": MAX_COUNT,
            }
            if not first:
                params["includeFirst"] = "false"
            candles = self._get(path, params).get("candles", [])

            for c in candles:
                if c.get("complete"):
                    m = c["mid"]
                    row = [c["time"], float(m["o"]), float(m["h"]), float(m["l"]), float(m["c"]), int(c.get("volume", 0))]
                    if quotes:
                        b, a = c.get("bid"), c.get("ask")
                        row += ([float(b[k]) for k in "ohlc"] + [float(a[k]) for k in "ohlc"]) if b and a else [nan] * 8
                    rows.append(tuple(row))

            # Don't judge "finished" by page size: follow-up pages (includeFirst=false)
            # come back one short. Stop only at a clear end signal.
            if not candles or not candles[-1].get("complete"):
                break  # nothing newer, or we've reached the still-forming candle
            last = utc(candles[-1]["time"])
            if (end is not None and last >= end) or last <= cursor:
                break
            cursor, first = last, False

        if not rows:
            return normalise(pd.DataFrame())
        df = pd.DataFrame(rows, columns=["time", "open", "high", "low", "close", "volume"]
                          + (QUOTE_COLUMNS if quotes else []))
        df = df.set_index(pd.to_datetime(df.pop("time"), utc=True))
        if end is not None:
            df = df[df.index <= end]
        return normalise(df)
