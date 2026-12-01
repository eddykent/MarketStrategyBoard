"""Seasonality learned from the pair's own past (Kept #161, Edward 2026-12-01: "mechanical seasonality filters ...
time of day, day of year ... directional and volatility ... backtestable ... no AI").

A quick check on 5 years (1 Dec) said: VOLATILITY by hour of day is very stable (busiest 12-15 UTC about 4-5x the
quietest 20-23 UTC; the profile of the first half matches the second at corr 0.95-0.99), DIRECTION by hour is a coin
flip (the same sign later in 11-13 of 24 hours). Both are offered; the finder's null test judges them.

Each value describes the NEXT candle's slot (the one a trade would be in) and is learned only from candles that had
already closed, over a trailing WINDOW (2 years): no peeking.

seasonal(close, years)       slot = hour of the week (intraday) or day of the week (daily); weekly: NaN
    drift  = the slot's average candle return in t units (mean / (sd / sqrt n)): above 2 = it has tended to rise
    vol    = the slot's average absolute move over the average of every slot in the same window (1 = normal)
calendar(close)              from daily closes (UTC days), for the next candle's day
    dom    = the day of the month's average daily return in t units, trailing WINDOW (turn of the month)
    month  = the calendar month's average daily return in t units, every earlier year (expanding)
At least MIN_OBS observations per slot (MIN_OBS_DAILY for day-of-month slots), else NaN.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

Prices = pd.Series | pd.DataFrame
MIN_OBS = 30
MIN_OBS_DAILY = 15          # a day of the month appears ~24 times in 2 years


def _per_column(fn, close: pd.DataFrame, *args) -> tuple:
    outs = [fn(close[c], *args) for c in close.columns]
    return tuple(pd.concat([o[j] for o in outs], axis=1, keys=close.columns) for j in range(len(outs[0])))


def _step(index: pd.DatetimeIndex) -> pd.Timedelta | None:
    if len(index) < 3:
        return None
    return pd.Timedelta(np.median(np.diff(index.as_unit("ns").asi8)), unit="ns")


def _slot_stats(slots_obs: np.ndarray, t_obs: np.ndarray, r: np.ndarray, slots_q: np.ndarray, t_q: np.ndarray,
                upto: np.ndarray, window_ns: int | None, min_obs: int = MIN_OBS):
    """For each query q: count, mean, sd and mean |r| of the observations with slot == slots_q[q], index < upto[q]
    and time > t_q[q] - window (all earlier when window is None)."""
    nq = len(slots_q)
    n = np.zeros(nq)
    s1 = np.zeros(nq)
    s2 = np.zeros(nq)
    sa = np.zeros(nq)
    pos_all = np.arange(len(slots_obs))
    for s in np.unique(slots_q[~np.isnan(slots_q)]):
        J = pos_all[slots_obs == s]
        Q = np.nonzero(slots_q == s)[0]
        if not len(J) or not len(Q):
            continue
        rj = r[J]
        c1 = np.concatenate([[0.0], np.cumsum(rj)])
        c2 = np.concatenate([[0.0], np.cumsum(rj * rj)])
        ca = np.concatenate([[0.0], np.cumsum(np.abs(rj))])
        hi = np.searchsorted(J, upto[Q], side="left")                 # observations before the query position
        lo = np.zeros(len(Q), dtype=int) if window_ns is None else \
            np.searchsorted(t_obs[J], t_q[Q] - window_ns, side="right")
        lo = np.minimum(lo, hi)
        n[Q] = hi - lo
        s1[Q] = c1[hi] - c1[lo]
        s2[Q] = c2[hi] - c2[lo]
        sa[Q] = ca[hi] - ca[lo]
    with np.errstate(invalid="ignore", divide="ignore"):
        mean = s1 / n
        var = (s2 - n * mean * mean) / (n - 1)
        sd = np.sqrt(np.where(var > 0, var, np.nan))
        t = mean / (sd / np.sqrt(n))
        mabs = sa / n
    ok = n >= min_obs
    return np.where(ok, t, np.nan), np.where(ok, mabs, np.nan), n


def seasonal(close: Prices, years: float = 2):
    if isinstance(close, pd.DataFrame):
        return _per_column(seasonal, close, years)
    nan = pd.Series(np.nan, index=close.index)
    step = _step(close.index)
    if step is None or step > pd.Timedelta(days=1):
        return nan, nan.copy()
    idx = close.index
    x = close.to_numpy(float)
    r = np.full(len(x), np.nan)
    with np.errstate(invalid="ignore", divide="ignore"):
        r[1:] = np.log(x[1:] / x[:-1])

    def slot(t: pd.DatetimeIndex) -> np.ndarray:
        dow = t.day_of_week.to_numpy()
        return (dow * 24 + t.hour.to_numpy()).astype(float) if step < pd.Timedelta(days=1) else dow.astype(float)
    good = np.isfinite(r) & (r != 0)                    # repeated closes (a closed market) say nothing
    obs = np.nonzero(good)[0]
    t_ns = idx.as_unit("ns").asi8
    nxt = idx + step                                    # the next candle: the one a trade would be in
    window = int(pd.Timedelta(days=365.25 * years).value)
    upto_pos = np.searchsorted(obs, np.arange(len(x)), side="right")    # observations at or before candle i
    drift, mabs, _ = _slot_stats(slot(idx)[obs], t_ns[obs], r[obs], slot(nxt), nxt.as_unit("ns").asi8,
                                 upto_pos, window)
    # every slot together over the same window: the normal size of a move
    ca = np.concatenate([[0.0], np.cumsum(np.abs(r[obs]))])
    lo = np.searchsorted(t_ns[obs], nxt.as_unit("ns").asi8 - window, side="right")
    lo = np.minimum(lo, upto_pos)
    cnt = upto_pos - lo
    with np.errstate(invalid="ignore", divide="ignore"):
        overall = (ca[upto_pos] - ca[lo]) / cnt
        vol = mabs / overall
    return pd.Series(drift, index=idx), pd.Series(np.where(cnt >= MIN_OBS, vol, np.nan), index=idx)


def calendar(close: Prices, years: float = 2):
    if isinstance(close, pd.DataFrame):
        return _per_column(calendar, close, years)
    nan = pd.Series(np.nan, index=close.index)
    step = _step(close.index)
    if step is None or step > pd.Timedelta(days=1) or close.dropna().empty:
        return nan, nan.copy()
    daily = close.dropna().groupby(close.dropna().index.normalize()).last()     # each UTC day's last close
    dr = np.log(daily / daily.shift(1)).to_numpy()
    days = daily.index
    good = np.isfinite(dr) & (dr != 0)
    obs = np.nonzero(good)[0]
    d_obs = days[obs]
    nxt_day = (close.index + step).normalize()
    # observations from days strictly before the next candle's day
    upto = np.searchsorted(d_obs.as_unit("ns").asi8, nxt_day.as_unit("ns").asi8, side="left")
    window = int(pd.Timedelta(days=365.25 * years).value)
    dom, _, _ = _slot_stats(d_obs.day.to_numpy().astype(float), d_obs.as_unit("ns").asi8, dr[obs],
                            nxt_day.day.to_numpy().astype(float), nxt_day.as_unit("ns").asi8,
                            upto, window, MIN_OBS_DAILY)
    # the month: every earlier year (expanding), so needs a couple of years of daily data
    month, _, _ = _slot_stats(d_obs.month.to_numpy().astype(float), d_obs.as_unit("ns").asi8, dr[obs],
                              nxt_day.month.to_numpy().astype(float), nxt_day.as_unit("ns").asi8,
                              upto, None)
    # positions are into the observations list, so `upto` counts observations, as _slot_stats expects
    return pd.Series(dom, index=close.index), pd.Series(month, index=close.index)
