"""Build higher-timeframe candles from base (e.g. 15m) candles.

Alignment follows the FX convention used by most platforms (and MT4 brokers on
"New York close" server time): the trading day starts at 17:00 New York time.
  * 15m, 1h, ...: plain UTC boundaries (New York's UTC offset is whole hours).
  * 4h:  bars start at 17, 21, 01, 05, 09, 13 New York time.
  * D:   bars start at 17:00 New York (22:00 UTC in winter, 21:00 UTC in summer).
  * W:   bars start Sunday 17:00 New York.
Daylight saving is handled automatically. On the autumn clock change, the repeated
hour falls into one 4h bar (that bar holds 5 hours); D and W are unaffected.

The LAST bar returned may still be forming (it only contains the base candles
that exist so far). It never contains data from the future.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from marketstrategyboard.markets import TIMEFRAMES

NY = "America/New_York"
# Shifting New York time forward 7h moves 17:00 to midnight, so trading days
# line up with calendar days and 4h bars with multiples of 4h.
SESSION_SHIFT = pd.Timedelta(hours=7)

AGG = {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}
AGG["news_mood"] = "last"                       # known at the bar's close
AGG["news_cot"] = "last"
AGG["news_consensus"] = "last"
AGG["news_risk"] = "last"
AGG["news_volume"] = "last"
AGG["news_stories"] = "last"
AGG["news_rate_diff"] = "last"
AGG["book_retail"] = "last"
AGG["news_crowd_ig"] = "last"
AGG["news_crowd_myfxbook"] = "last"
AGG["ext_commodity"] = "last"
for _col in ("news_attention", "news_wiki", "news_vix", "news_credit", "news_stress", "news_gpr", "news_epu",
             "news_curve", "news_yield_diff", "news_cli_diff",  # Kept #59           # Kept #126 / #127: known at the bar's close
             "news_cb_move", "news_cb_change", "news_cb_days",    # Kept #146
             "news_eps_surprise", "news_eps_move", "news_eps_days",   # Kept #145
             "news_eps_rev",                                          # Kept #155
             "news_us_z", "news_us_move", "news_us_days",             # Kept #149
             "news_si_days", "news_si_change"):                       # Kept #101
    AGG[_col] = "last"
AGG["book_orders"] = "last"
AGG["ext_index"] = "last"                        # a share's home index (Kept #154), known at the bar's close
AGG["news_event_to"] = "first"                   # measured from the bar's open
AGG["news_event_since"] = "first"
for _side in ("bid", "ask"):
    AGG.update({f"{_side}_open": "first", f"{_side}_high": "max", f"{_side}_low": "min", f"{_side}_close": "last"})


def _agg(candles: pd.DataFrame) -> dict:
    return {c: how for c, how in AGG.items() if c in candles.columns}


def _session_keys(idx: pd.DatetimeIndex, timeframe: str) -> pd.DatetimeIndex:
    """Bar key (naive, in shifted New York 'session time') for each base candle."""
    shifted = idx.tz_convert(NY).tz_localize(None) + SESSION_SHIFT
    if timeframe == "4h":
        return shifted.floor("4h")
    day = shifted.floor("D")
    if timeframe == "D":
        return day
    if timeframe == "W":
        return day - pd.to_timedelta(day.day_of_week, unit="D")  # back to Monday = week starting Sun 17:00 NY
    raise ValueError(timeframe)


def _keys_to_utc(keys: pd.DatetimeIndex) -> pd.DatetimeIndex:
    local = keys - SESSION_SHIFT
    return local.tz_localize(NY, ambiguous=np.ones(len(local), dtype=bool),
                             nonexistent="shift_forward").tz_convert("UTC")


SESSION_LENGTH = {"4h": pd.Timedelta(hours=4), "D": pd.Timedelta(days=1), "W": pd.Timedelta(days=5)}


def bar_close(open_times: pd.DatetimeIndex, timeframe: str) -> pd.DatetimeIndex:
    """When each bar closes (UTC). D/W use New York local time, so daylight saving is respected.
    A weekly bar runs Sunday 17:00 to Friday 17:00 New York."""
    if timeframe not in SESSION_LENGTH:
        return open_times + pd.Timedelta(minutes=TIMEFRAMES[timeframe])
    local = open_times.tz_convert(NY).tz_localize(None) + SESSION_LENGTH[timeframe]
    return local.tz_localize(NY, ambiguous=np.ones(len(local), dtype=bool),
                             nonexistent="shift_forward").tz_convert("UTC")


def complete_bars(bars: pd.DataFrame, timeframe: str, data_until: pd.Timestamp) -> pd.DataFrame:
    """Only the bars that had fully closed by `data_until` (the close time of the latest base candle)."""
    return bars[bar_close(bars.index, timeframe) <= data_until]


def resample(candles: pd.DataFrame, timeframe: str, base: str = "15m") -> pd.DataFrame:
    """Aggregate base candles into `timeframe` candles, indexed by bar OPEN time (UTC)."""
    if timeframe not in TIMEFRAMES or base not in TIMEFRAMES:
        raise ValueError(f"Unknown timeframe {timeframe!r} or base {base!r}")
    if TIMEFRAMES[timeframe] < TIMEFRAMES[base]:
        raise ValueError(f"Can't build {timeframe} from larger {base} candles")
    if timeframe == base or candles.empty:
        return candles.copy()

    if timeframe in ("4h", "D", "W"):
        keys = _session_keys(candles.index, timeframe)
        out = candles.groupby(keys).agg(_agg(candles))
        out.index = _keys_to_utc(out.index)
    else:
        out = candles.groupby(candles.index.floor(f"{TIMEFRAMES[timeframe]}min")).agg(_agg(candles))
    out.index.name = "time"
    return out
