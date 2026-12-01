"""Seasonality filters (Kept #161): learned walk-forward from the pair's own past, about the NEXT candle."""
import numpy as np
import pandas as pd

from marketstrategyboard.engine import seasonal as ss
from marketstrategyboard.engine.registry import Evaluator


def hourly(years=3, seed=5, drift_hour=13, drift=0.0004, busy_hour=14, busy=4.0):
    idx = pd.date_range("2022-01-03", periods=int(24 * 365 * years), freq="1h", tz="UTC")
    rng = np.random.default_rng(seed)
    r = rng.normal(0, 0.001, len(idx))
    r[idx.hour == drift_hour] += drift                     # this hour tends to rise
    r[idx.hour == busy_hour] *= busy                       # this hour is wild
    return pd.Series(100 * np.exp(np.cumsum(r)), index=idx)


def test_a_planted_hour_is_found_for_the_candle_before_it():
    c = hourly()
    drift, vol = ss.seasonal(c, 2)
    late = c.index > c.index[0] + pd.Timedelta(days=500)
    before13 = late & (c.index.hour == 12)                 # the next candle is 13:00
    before14 = late & (c.index.hour == 13)
    other = late & (c.index.hour == 3)
    assert drift[before13].median() > 2 and abs(drift[other].median()) < 1.5
    assert vol[before14].median() > 2.5 and vol[other].median() < 1


def test_nothing_from_the_future():
    c = hourly(years=2)
    cut = c.index[len(c) * 2 // 3]
    full = pd.concat(ss.seasonal(c, 2) + ss.calendar(c, 2), axis=1)
    part = pd.concat(ss.seasonal(c[c.index <= cut], 2) + ss.calendar(c[c.index <= cut], 2), axis=1)
    pd.testing.assert_frame_equal(full[full.index <= cut], part)


def test_daily_candles_use_the_day_of_the_week_and_weekly_is_empty():
    idx = pd.bdate_range("2021-01-04", periods=800, tz="UTC")
    rng = np.random.default_rng(2)
    r = rng.normal(0, 0.01, len(idx))
    r[idx.day_of_week == 4] += 0.006                       # Fridays rise
    c = pd.Series(100 * np.exp(np.cumsum(r)), index=idx)
    drift, _ = ss.seasonal(c, 2)
    assert drift[idx.day_of_week == 3].iloc[-50:].median() > 2          # Thursday's next candle is Friday
    w = c.resample("W").last()
    assert ss.seasonal(w, 2)[0].isna().all()


def test_turn_of_the_month_and_the_filters_read_it():
    idx = pd.date_range("2022-01-01", periods=24 * 365 * 3, freq="1h", tz="UTC")
    rng = np.random.default_rng(9)
    r = rng.normal(0, 0.0005, len(idx))
    r[idx.day == 1] += 0.0005                               # the 1st of every month rises
    c = pd.Series(100 * np.exp(np.cumsum(r)), index=idx)
    dom, month = ss.calendar(c, 2)
    on_first = (idx.day == 1) & (idx > idx[0] + pd.Timedelta(days=500))
    assert dom[on_first].median() > 2
    ev = Evaluator({"close": c, "open": c, "high": c, "low": c})
    assert ev("Calendar.dom").equals(dom) and ev("SeasonalVol").notna().iloc[-1]
