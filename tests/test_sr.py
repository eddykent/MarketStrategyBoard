"""Support/resistance zones and the extra pivots."""

import numpy as np
import pandas as pd

from marketstrategyboard.engine.levels import camarilla, fib_pivots, pivots_weekly, support_resistance


def frame(close, spread=0.0005):
    idx = pd.date_range("2026-01-05", periods=len(close), freq="1h", tz="UTC")
    c = pd.Series(close, index=idx)
    return c + spread, c - spread, c


def test_zone_from_repeated_tops_and_role_flip():
    # three tops near 1.10, then a break above: the old resistance becomes support
    up = np.linspace(1.08, 1.10, 15)
    leg = np.r_[up, up[::-1], up, up[::-1], up, up[::-1], np.linspace(1.08, 1.12, 40)]
    h, l, c = frame(leg)
    sup, res, sdist, rdist, sstr, rstr = support_resistance(h, l, c, order=3, lookback=300, tolerance=0.5, min_touches=2)
    mid = 15 * 6 - 5                                       # before the break: below the tops
    assert abs(res.iloc[mid] - 1.1005) < 0.001 and rstr.iloc[mid] >= 3
    assert abs(sup.iloc[-1] - 1.1005) < 0.001             # after the break: the same zone is support
    assert (sdist.dropna() >= 0).all() and (rdist.dropna() >= 0).all()


def test_pivot_variants_use_the_previous_period():
    idx = pd.date_range("2026-01-05", periods=24 * 15, freq="1h", tz="UTC")
    c = pd.Series(1.1 + 0.001 * np.sin(np.arange(len(idx)) / 10), index=idx)
    h, l = c + 0.0005, c - 0.0005
    p = pivots_weekly(h, l, c)[0]
    assert p.iloc[:24 * 5].isna().all() and p.dropna().nunique() >= 1
    r1, r2, r3, r4, s1, s2, s3, s4 = camarilla(h, l, c)
    ok = r1.notna()
    assert (r4[ok] > r3[ok]).all() and (r3[ok] > r1[ok]).all() and (s4[ok] < s1[ok]).all()
    fp = fib_pivots(h, l, c)
    ok = fp[0].notna()
    assert ((fp[3] - fp[0])[ok] > (fp[1] - fp[0])[ok]).all()
