"""Pivots, ICT concepts and the Fourier cycle, on hand-made candles."""

import numpy as np
import pandas as pd
import pytest

from marketstrategyboard.engine import levels as lv


def frame(rows, start="2026-03-02 00:00", freq="1h"):
    idx = pd.date_range(start, periods=len(rows), freq=freq, tz="UTC")
    return pd.DataFrame(rows, columns=["open", "high", "low", "close"], index=idx)


def test_daily_pivots_use_the_previous_new_york_day():
    # 2026-03-02 is a Monday; New York days start 22:00 UTC (winter). Monday's session: Sun 22:00 - Mon 22:00.
    idx = pd.date_range("2026-03-01 22:00", periods=48, freq="1h", tz="UTC")
    h = pd.Series(1.0, index=idx); lo = pd.Series(1.0, index=idx); c = pd.Series(1.0, index=idx)
    h.iloc[:24], lo.iloc[:24], c.iloc[23] = 1.30, 1.10, 1.20          # day 1: H 1.30, L 1.10, C 1.20
    p, r1, r2, r3, s1, s2, s3 = lv.pivots_daily(h, lo, c)
    assert p.iloc[:24].isna().all()                                   # no previous day yet
    assert p.iloc[24] == pytest.approx(1.20) and r1.iloc[24] == pytest.approx(1.30)
    assert s1.iloc[24] == pytest.approx(1.10) and r2.iloc[24] == pytest.approx(1.40) and s2.iloc[24] == pytest.approx(1.00)
    assert r3.iloc[47] == pytest.approx(1.50) and s3.iloc[47] == pytest.approx(0.90)


def test_fair_value_gap():
    df = frame([(1.0, 1.01, 0.99, 1.0)] * 15 + [(1.0, 1.01, 0.99, 1.01), (1.01, 1.06, 1.01, 1.06), (1.06, 1.08, 1.03, 1.07)])
    bull, bear, bsize, _ = lv.fvg(df["high"], df["low"], df["close"], min_atr=0.3)
    assert bull.iloc[-1] == 1 and bull.iloc[:-1].sum() == 0 and bear.sum() == 0      # low 1.03 > high 1.01 two back
    assert bsize.iloc[-1] > 0.3


def test_liquidity_sweep_takes_the_low_and_closes_back_above():
    rows = [(1.0, 1.01, 0.99, 1.0)] * 20 + [(1.0, 1.005, 0.985, 1.002), (1.0, 1.005, 0.985, 0.986)]
    df = frame(rows)
    bull, bear = lv.liquidity_sweep(df["high"], df["low"], df["close"], n=20)
    assert bull.iloc[20] == 1 and bull.iloc[21] == 0 and bear.sum() == 0      # the second one closed below: a break


def test_break_of_structure_and_order_block():
    up = [(1.0 + k * 0.001, 1.0 + k * 0.001 + 0.0005, 1.0 + k * 0.001 - 0.0005, 1.0 + k * 0.001) for k in range(8)]
    down = [(1.007 - k * 0.001, 1.0075 - k * 0.001, 1.0065 - k * 0.001, 1.007 - k * 0.001) for k in range(1, 8)]
    flat = [(1.0, 1.0005, 0.9995, 1.0)] * 6
    rows = up + down + flat + [(1.0, 1.0005, 0.999, 0.9992), (0.9992, 1.0200, 0.9990, 1.0190)]   # bear candle, then a big bull one
    df = frame(rows)
    bull, bear = lv.break_of_structure(df["high"], df["low"], df["close"], order=3)
    assert bull.iloc[-1] == 1                                    # closes above the confirmed swing high (~1.0075)
    ob_bull, ob_bear, zlo, zhi = lv.order_block(df["open"], df["high"], df["low"], df["close"], mult=1.5)
    assert ob_bull.iloc[-1] == 1 and zlo.iloc[-1] == 0.999 and zhi.iloc[-1] == 1.0005


def test_cycle_finds_the_period_of_a_sine_wave():
    t = np.arange(400)
    close = pd.Series(1.1 + 0.002 * np.sin(2 * np.pi * t / 20), index=pd.date_range("2026-01-05", periods=400, freq="1h", tz="UTC"))
    period, sine, lead = lv.cycle(close, n=64)
    assert period.iloc[:63].isna().all()
    assert abs(period.iloc[-100:].median() - 20) <= 2
    # the phase follows the wave: sine is highest near the wave's peaks
    peaks = np.flatnonzero(np.isclose(np.sin(2 * np.pi * t / 20), 1))
    assert sine.iloc[peaks[peaks > 100]].mean() > 0.7
