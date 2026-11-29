import numpy as np
import pandas as pd
import pytest

from marketstrategyboard.engine.indicators import rsi, stochastic
from marketstrategyboard.engine.resample import resample
from marketstrategyboard.engine.strength import currency_strength, membership, pair_scores
from marketstrategyboard.markets import CURRENCIES, PAIRS

RNG = np.random.default_rng(7)


def candles_15m(start, periods, drift=0.0, seed=None) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    idx = pd.date_range(start, periods=periods, freq="15min", tz="UTC", name="time")
    close = 1.1 * np.exp(np.cumsum(drift + rng.normal(0, 5e-4, periods)))
    open_ = np.r_[close[0], close[:-1]]
    spread = np.abs(rng.normal(0, 3e-4, periods))
    return pd.DataFrame({"open": open_, "high": np.maximum(open_, close) + spread,
                         "low": np.minimum(open_, close) - spread, "close": close,
                         "volume": rng.integers(1, 100, periods)}, index=idx)


# --- resample ----------------------------------------------------------------

def test_resample_1h_ohlc():
    c = candles_15m("2026-03-02 00:00", 8, seed=1)
    h = resample(c, "1h")
    assert len(h) == 2
    first = c.iloc[:4]
    assert h.iloc[0]["open"] == first["open"].iloc[0]
    assert h.iloc[0]["high"] == first["high"].max()
    assert h.iloc[0]["low"] == first["low"].min()
    assert h.iloc[0]["close"] == first["close"].iloc[-1]
    assert h.iloc[0]["volume"] == first["volume"].sum()


def test_daily_bars_start_at_5pm_new_york_in_winter_and_summer():
    winter = resample(candles_15m("2026-01-12 00:00", 4 * 24 * 3, seed=2), "D")
    summer = resample(candles_15m("2026-07-13 00:00", 4 * 24 * 3, seed=3), "D")
    assert set(winter.index[1:].strftime("%H:%M")) == {"22:00"}  # 17:00 EST = 22:00 UTC
    assert set(summer.index[1:].strftime("%H:%M")) == {"21:00"}  # 17:00 EDT = 21:00 UTC


def test_4h_bars_align_to_new_york_session():
    h4 = resample(candles_15m("2026-01-12 00:00", 4 * 24 * 2, seed=4), "4h")
    assert set(h4.index.tz_convert("America/New_York").hour) <= {17, 21, 1, 5, 9, 13}


def test_weekly_bar_starts_sunday_5pm_new_york():
    w = resample(candles_15m("2026-01-11 22:00", 4 * 24 * 12, seed=5), "W")  # Sun 22:00 UTC
    ny = w.index.tz_convert("America/New_York")
    assert all((d.weekday() == 6 and d.hour == 17) for d in ny)


def test_cannot_build_smaller_from_larger():
    with pytest.raises(ValueError):
        resample(candles_15m("2026-01-12", 10), "5m")


# --- indicators -----------------------------------------------------------------

def reference_rsi(close: np.ndarray, n: int) -> np.ndarray:
    """Plain-loop Wilder RSI to check the vectorised version against."""
    out = np.full(len(close), np.nan)
    ag = al = None
    for i in range(1, len(close)):
        d = close[i] - close[i - 1]
        g, l = max(d, 0), max(-d, 0)
        ag = g if ag is None else ag + (g - ag) / n
        al = l if al is None else al + (l - al) / n
        if i >= n:
            out[i] = 100.0 if al == 0 else 100 - 100 / (1 + ag / al)
    return out


def test_rsi_matches_reference_loop():
    close = pd.Series(1 + np.cumsum(RNG.normal(0, 0.01, 300)))
    np.testing.assert_allclose(rsi(close, 14).to_numpy()[14:], reference_rsi(close.to_numpy(), 14)[14:])


def test_rsi_edges():
    assert rsi(pd.Series(np.arange(50.0)), 14).iloc[-1] == 100
    assert rsi(pd.Series(np.full(50, 1.0)), 14).iloc[-1] == 50
    assert rsi(pd.Series(np.arange(50.0)), 14).iloc[:14].isna().all()


def test_stochastic_bounds_and_top():
    c = candles_15m("2026-01-12", 200, seed=6)
    k = stochastic(c["high"], c["low"], c["close"]).dropna()
    assert k.between(0, 100).all()
    rising = pd.Series(np.arange(30.0))
    assert stochastic(rising, rising, rising, 14, 3).iloc[-1] == 100


@pytest.mark.parametrize("fn", ["rsi", "stoch"])
def test_indicators_never_look_ahead(fn):
    c = candles_15m("2026-01-12", 500, seed=8)
    calc = (lambda d: rsi(d["close"])) if fn == "rsi" else (lambda d: stochastic(d["high"], d["low"], d["close"]))
    full, cut = calc(c), calc(c.iloc[:300])
    pd.testing.assert_series_equal(full.iloc[:300], cut)


# --- currency strength ------------------------------------------------------------

def all_pairs(periods=400, strong=None) -> dict[str, pd.DataFrame]:
    """28 random pairs; optionally make one currency steadily rise against all others."""
    out = {}
    for i, pair in enumerate(PAIRS):
        drift = 0.0
        if strong and pair.startswith(strong):
            drift = 4e-4
        elif strong and pair.endswith(strong):
            drift = -4e-4
        out[pair] = candles_15m("2026-01-12", periods, drift=drift, seed=100 + i)
    return out


def test_membership_each_currency_in_seven_pairs():
    m = membership()
    assert (m.abs().sum(axis=1) == 7).all()
    assert (m.sum(axis=0) == 0).all()  # each pair: +1 base, -1 quote


@pytest.mark.parametrize("method", ["rsi", "stoch"])
def test_strength_sums_to_zero_and_in_range(method):
    s = currency_strength(pair_scores(all_pairs(), method)).dropna()
    np.testing.assert_allclose(s.sum(axis=1), 0, atol=1e-9)
    assert ((s >= -100) & (s <= 100)).all().all()
    assert list(s.columns) == list(CURRENCIES)


@pytest.mark.parametrize("method", ["rsi", "stoch"])
def test_rising_currency_comes_out_strongest(method):
    s = currency_strength(pair_scores(all_pairs(strong="GBP"), method))
    last = s.iloc[-50:].mean()
    assert last.idxmax() == "GBP" and last["GBP"] > 30


def test_strength_never_looks_ahead():
    pairs = all_pairs(300)
    full = currency_strength(pair_scores(pairs))
    cut = currency_strength(pair_scores({p: c.iloc[:200] for p, c in pairs.items()}))
    pd.testing.assert_frame_equal(full.iloc[:200], cut)
