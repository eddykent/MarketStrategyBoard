"""Price reaction study (Kept #38): after a strongly good or bad story about a currency, how far did that currency
move? A direct test of whether Market Mood Board's scores carry information.

    python -m marketstrategyboard news-reaction [--min-score 0.5] [--lag 15]

* Stories come from Market Mood Board's API (/api/findings), live ones only (no backlog), each story once
  (first copy of its cluster), clear-cut only (neutral <= 0.5), |score| >= min-score.
* A currency's move is its index against the other seven: the mean log change of the seven pairs it is in
  (sign flipped where it is the quote). So a EUR story is judged on the euro, not just on EURUSD.
* The clock starts `lag` minutes after the story was first available (the same lag as the news filters):
  entry at the first 15m candle opening after that, exit h hours later.
* Signed by the story: + when the currency moved the way the news pointed. Stories within the same hour for the
  same currency are averaged first (they are not independent), then t-statistics use those hourly averages.
* Baseline: the same currency index's moves over all candles (should be ~0 when signed at random).
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from marketstrategyboard.markets import PAIRS, split_pair

CURRENCIES = ("EUR", "GBP", "AUD", "NZD", "USD", "CAD", "CHF", "JPY")
HORIZONS = {"1h": pd.Timedelta(hours=1), "4h": pd.Timedelta(hours=4), "1d": pd.Timedelta(days=1)}


def currency_indices(candles: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Log index per currency (0 at the start) from the 28 pairs' closes."""
    closes = pd.DataFrame({p: np.log(df["close"]) for p, df in candles.items()
                           if len(df) and p in PAIRS}).sort_index().ffill()
    out = {}
    for c in CURRENCIES:
        parts = []
        for p in closes.columns:
            b, q = split_pair(p)
            if c in (b, q):
                parts.append(closes[p] if b == c else -closes[p])
        if parts:
            s = pd.concat(parts, axis=1).mean(axis=1)
            out[c] = s - s.dropna().iloc[0]
    return pd.DataFrame(out)


def stories(get, min_score: float = 0.5, limit: int = 500) -> pd.DataFrame:
    rows = []
    for c in CURRENCIES:
        d = get("/api/findings", {"instrument": c, "limit": limit, "live_only": "true", "neutral_max": 0.5})
        seen = set()
        for f in sorted(d, key=lambda f: f.get("available_at") or ""):
            key = (f.get("cluster") or {}).get("id") or f.get("story_key") or f.get("url")
            if key in seen or f.get("score") is None or not f.get("available_at"):
                continue
            seen.add(key)
            if abs(f["score"]) >= min_score:
                rows.append({"currency": c, "time": pd.Timestamp(f["available_at"]).tz_convert("UTC"),
                             "score": float(f["score"]), "title": f.get("title", "")})
    return pd.DataFrame(rows)


def study(idx: pd.DataFrame, st: pd.DataFrame, lag_minutes: float = 15) -> dict:
    lag = pd.Timedelta(minutes=lag_minutes)
    out = {"stories": int(len(st)), "from": None, "to": None, "horizons": {}}
    if st.empty:
        return out
    out["from"], out["to"] = str(st["time"].min())[:16], str(st["time"].max())[:16]
    t_index = idx.index
    for name, h in HORIZONS.items():
        rec = []
        for r in st.itertuples():
            i = t_index.searchsorted(r.time + lag, side="left")
            j = t_index.searchsorted(r.time + lag + h, side="left")
            if i >= len(t_index) or j >= len(t_index) or r.currency not in idx:
                continue
            move = (idx[r.currency].iloc[j] - idx[r.currency].iloc[i]) * 1e4          # basis points
            rec.append({"currency": r.currency, "hour": r.time.floor("h"), "signed": math.copysign(1, r.score) * move})
        if not rec:
            continue
        df = pd.DataFrame(rec)
        hourly = df.groupby(["currency", "hour"])["signed"].mean()
        n = len(hourly)
        mean, sd = hourly.mean(), hourly.std(ddof=1) if n > 1 else float("nan")
        steps = max(1, int(h / (t_index[1] - t_index[0]))) if len(t_index) > 1 else 1
        typical = (idx.diff(steps).abs().stack().median() * 1e4) if len(idx) > steps else float("nan")
        out["horizons"][name] = {
            "stories": int(len(df)), "independent": int(n), "mean_bp": round(float(mean), 2),
            "hit_rate": round(float((hourly > 0).mean()), 3),
            "t": round(float(mean / sd * math.sqrt(n)), 2) if n > 2 and sd > 0 else None,
            "typical_move_bp": round(float(typical), 1)}
    return out
