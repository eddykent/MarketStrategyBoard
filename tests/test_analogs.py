"""Match (AIR's MatchPattern, causal) and Smooth (Fourier denoise)."""

import numpy as np
import pandas as pd

from marketstrategyboard.engine.analogs import denoise, match


def series(values):
    return pd.Series(values, index=pd.date_range("2026-01-05", periods=len(values), freq="1h", tz="UTC"))


def test_match_predicts_a_repeating_pattern_and_never_uses_its_own_future():
    rng = np.random.default_rng(4)
    t = np.arange(1500)
    close = series(np.exp(0.01 * np.sin(2 * np.pi * t / 24) + 0.0005 * rng.normal(size=t.size).cumsum() * 0.1))
    bias, move, error = match(close)
    r = np.log(close).diff().shift(-1).rolling(5).sum().shift(-4)             # the next 5 moves (for checking only)
    ok = bias.notna() & r.notna()
    agree = (np.sign(bias[ok]) == np.sign(r[ok])).mean()
    assert agree > 0.8                                                       # a clean cycle is predictable
    cut = match(close.iloc[:900])[0]
    pd.testing.assert_series_equal(bias.iloc[:900], cut, check_names=False)  # chopping the future changes nothing
    assert (error.dropna() > 0).all()                                        # never matches itself (distance 0)


def test_denoise_slope_follows_the_underlying_trend():
    rng = np.random.default_rng(1)
    t = np.arange(600)
    clean = 1 + 0.02 * np.sin(2 * np.pi * t / 200)
    close = series(clean + 0.002 * rng.normal(size=t.size))
    value, slope, curve = denoise(close)
    true_dir = np.sign(np.gradient(clean))
    ok = slope.notna() & (np.abs(np.gradient(clean)) > 2e-4)
    assert (np.sign(slope[ok]) == true_dir[ok.to_numpy()]).mean() > 0.85
    assert (value.dropna() - pd.Series(clean, index=close.index)[value.notna()]).abs().mean() < 0.003
