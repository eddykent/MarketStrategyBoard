"""What the outside-data filters actually receive (Edward, 2026-11-24: "see vaguely what data is sent to the filters
so bugs can be spotted"). For each field attached to the candles: how much of the last week is filled in, how
many pairs have a value now, and the latest values per pair. An empty or patchy field shows at a glance (the USD
timeout of 2026-11-24 left every USD pair's news empty for days without anyone seeing it).
"""

from __future__ import annotations

import math
import time

import numpy as np
import pandas as pd

from marketstrategyboard.markets import INSTRUMENTS, PAIRS

# column on the candles -> (filter that reads it, where it comes from)
# fields every pair should have; the others only exist for some pairs (OANDA books: 14 pairs; commodity links: AUD
# and CAD pairs), so there a pair that never had a value isn't a fault, only one that had values and lost them is
# filled only for currency pairs: indices and metals have no base/quote currencies (2026-11-30)
FX_ONLY = {"news_mood", "news_consensus", "news_stories", "news_volume", "news_cot", "news_rate_diff", "news_attention",
           "news_wiki", "news_yield_diff", "news_cli_diff", "book_retail", "news_crowd_ig", "news_crowd_myfxbook", "ext_commodity"}
EVERY_PAIR = {"news_mood", "news_consensus", "news_stories", "news_volume", "news_risk", "news_event_to", "news_cot",
              "news_rate_diff", "news_attention", "news_wiki", "news_vix", "news_credit", "news_stress", "news_gpr",
              "news_epu", "news_curve", "news_yield_diff", "news_cb_move", "news_cb_change", "news_cb_days"}
FIELDS = {
    "news_mood": ("NewsMood", "Market Mood Board /api/history"),
    "news_consensus": ("NewsClusters.consensus", "Market Mood Board /api/history"),
    "news_stories": ("NewsClusters.stories", "Market Mood Board /api/history"),
    "news_volume": ("NewsVolume", "Market Mood Board /api/history"),
    "news_risk": ("RiskMood", "Market Mood Board /api/risk"),
    "news_event_to": ("Event.to", "Market Mood Board /api/calendar"),
    "news_cot": ("COT", "Market Mood Board /api/cot"),
    "news_rate_diff": ("RateDiff", "Market Mood Board /api/rates"),
    "book_retail": ("Retail.positions", "OANDA order/position books"),
    "news_crowd_ig": ("Crowd.ig", "Market Mood Board /api/positioning (IG)"),
    "news_crowd_myfxbook": ("Crowd.myfxbook", "Market Mood Board /api/positioning (Myfxbook)"),
    "ext_commodity": ("Commodity", "OANDA commodity candles"),
    "ext_index": ("RelStrength", "the share's home index (OANDA S&P 500 / FTSE 100)"),
    "news_attention": ("Attention.trends", "Market Mood Board /api/trends (Google Trends)"),
    "news_wiki": ("Attention.wiki", "Market Mood Board /api/research (Wikipedia views)"),
    "news_vix": ("MacroRisk.vix", "Market Mood Board /api/research (FRED VIX)"),
    "news_credit": ("MacroRisk.credit", "Market Mood Board /api/research (FRED high-yield spread)"),
    "news_stress": ("MacroRisk.stress", "Market Mood Board /api/research (FRED St. Louis stress)"),
    "news_gpr": ("MacroRisk.geopolitical", "Market Mood Board /api/research (geopolitical risk)"),
    "news_epu": ("MacroRisk.uncertainty", "Market Mood Board /api/research (US policy uncertainty)"),
    "news_curve": ("YieldCurve", "Market Mood Board /api/research (FRED 10y-2y)"),
    "news_yield_diff": ("YieldDiff", "Market Mood Board /api/research (OECD 10y yields)"),
    "news_cli_diff": ("LeadingDiff", "Market Mood Board /api/research (OECD leading indicators)"),
    "news_cb_move": ("RateDecision.move", "Market Mood Board /api/decisions + the pair's candles"),
    "news_cb_change": ("RateDecision.change", "Market Mood Board /api/decisions (BIS rates)"),
    "news_cb_days": ("SinceDecision", "Market Mood Board /api/decisions"),
    "news_eps_surprise": ("Earnings.surprise", "Market Mood Board /api/earnings (Alpha Vantage), shares only"),
    "news_eps_move": ("Earnings.move", "Market Mood Board /api/earnings + the share's candles"),
    "news_eps_days": ("SinceEarnings", "Market Mood Board /api/earnings"),
    "news_us_z": ("DataSurprise.z", "Market Mood Board /api/surprises (BLS first prints, ALFRED since 2020)"),
    "news_us_move": ("DataSurprise.move", "Market Mood Board /api/surprises + the pair's candles"),
    "news_us_days": ("SinceData", "Market Mood Board /api/surprises"),
    "news_si_days": ("ShortDays", "Market Mood Board /api/short-interest (FINRA), US shares"),
    "news_si_change": ("ShortChange", "Market Mood Board /api/short-interest (FINRA), US shares"),
    "news_eps_rev": ("Revisions", "Market Mood Board /api/revisions (Alpha Vantage analysts' estimates)"),
}


def _num(x) -> float | None:
    return None if x is None or (isinstance(x, float) and math.isnan(x)) else round(float(x), 4)


def summary(candles: dict[str, pd.DataFrame], days: float = 7) -> dict:
    fields = []
    for col, (flt, source) in FIELDS.items():
        per_pair, filled, total = [], 0, 0
        for pair, df in sorted(candles.items()):
            if df is None or not len(df) or (col in FX_ONLY and pair not in PAIRS
                                             and not (col == "news_crowd_ig" and INSTRUMENTS.get(pair) is not None
                                                      and INSTRUMENTS[pair].kind == "stock")):
                continue
            recent = df[df.index >= df.index[-1] - pd.Timedelta(days=days)]
            s = recent[col] if col in recent else pd.Series(np.nan, index=recent.index)
            filled += int(s.notna().sum())
            total += len(s)
            last_ok = s.last_valid_index()
            per_pair.append({"pair": pair, "latest": _num(s.iloc[-1]) if len(s) else None,
                             "last_value_at": last_ok.isoformat() if last_ok is not None else None,
                             "coverage": round(float(s.notna().mean()), 3) if len(s) else 0.0})
        every = col in EVERY_PAIR
        had = [p for p in per_pair if every or p["last_value_at"] is not None]      # pairs that should have it
        cov = (sum(p["coverage"] for p in had) / len(had)) if had else 0.0
        now_vals = [p["latest"] for p in per_pair if p["latest"] is not None]
        missing = [p["pair"] for p in had if p["latest"] is None]
        fields.append({
            "column": col, "filter": flt, "source": source, "coverage": round(cov, 3),
            "pairs_now": len(now_vals), "pairs": len(had), "missing_now": missing,
            "not_available": [] if every else [p["pair"] for p in per_pair if p["last_value_at"] is None],
            "min": _num(min(now_vals)) if now_vals else None, "median": _num(float(np.median(now_vals))) if now_vals else None,
            "max": _num(max(now_vals)) if now_vals else None,
            "state": "empty" if not now_vals else "patchy" if missing or cov < 0.6 else "ok",
            "per_pair": per_pair})
    return {"days": days, "fields": fields}


def sources(news) -> dict:
    """The news client's fetches: what is cached, how old, and the last error."""
    if news is None:
        return {"news": "off in settings"}
    now = time.monotonic()
    cached = []
    with news._lock:
        for key, (at, value) in news._cache.items():
            cached.append({"what": key, "age_s": round(now - at), "ok": value is not None})
    return {"url": news.url, "last_error": news.last_error, "lag_minutes": news.lag.total_seconds() / 60,
            "cached": sorted(cached, key=lambda c: c["what"])}
