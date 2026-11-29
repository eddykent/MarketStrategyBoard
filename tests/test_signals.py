import numpy as np
import pandas as pd
import pytest

from marketstrategyboard.board import SIGNAL_COLUMNS, scan
from marketstrategyboard.engine.indicators import atr, bollinger, macd
from marketstrategyboard.engine.resample import bar_close, complete_bars, resample
from marketstrategyboard.engine.signals import detect, gap_asof, pip_size
from tests.test_engine import all_pairs, candles_15m


def frame(close, spread=0.001) -> pd.DataFrame:
    close = np.asarray(close, dtype=float)
    idx = pd.date_range("2026-03-02", periods=len(close), freq="15min", tz="UTC", name="time")
    return pd.DataFrame({"open": close, "high": close + spread, "low": close - spread,
                         "close": close, "volume": 1}, index=idx)


# --- indicators ------------------------------------------------------------------

def test_macd_of_flat_prices_is_zero():
    line, sig, hist = macd(pd.Series(np.full(100, 1.25)))
    assert np.allclose(line.dropna(), 0) and np.allclose(hist.dropna(), 0)


def test_bollinger_bands_are_symmetric():
    c = pd.Series(1 + np.sin(np.arange(100) / 5) / 100)
    lo, mid, hi = bollinger(c)
    np.testing.assert_allclose((hi - mid).dropna(), (mid - lo).dropna())
    assert lo.iloc[:19].isna().all() and pd.notna(lo.iloc[19])


def test_atr_of_constant_range_candles():
    f = frame(np.full(60, 1.2), spread=0.0005)  # every candle 10 pips high-low, no gaps
    assert atr(f["high"], f["low"], f["close"]).iloc[-1] == pytest.approx(0.001)


def test_pip_size():
    assert pip_size("USDJPY") == 0.01 and pip_size("EURUSD") == 0.0001


# --- candle closes ---------------------------------------------------------------------

def test_bar_close_times():
    winter_mon = pd.DatetimeIndex(["2026-01-11 22:00"], tz="UTC")  # Sun 17:00 NY
    assert bar_close(winter_mon, "D")[0] == pd.Timestamp("2026-01-12 22:00", tz="UTC")
    assert bar_close(winter_mon, "W")[0] == pd.Timestamp("2026-01-16 22:00", tz="UTC")  # Fri 17:00 NY
    assert bar_close(winter_mon, "1h")[0] == pd.Timestamp("2026-01-11 23:00", tz="UTC")


def test_forming_bar_is_not_complete():
    c = candles_15m("2026-03-02 00:00", 6, seed=1)  # 00:00 .. 01:15, so the 01:00 hour is half done
    h = resample(c, "1h")
    done = complete_bars(h, "1h", c.index[-1] + pd.Timedelta(minutes=15))
    assert len(h) == 2 and len(done) == 1


# --- detection -----------------------------------------------------------------------

def test_rsi_oversold_fires_once_on_the_crossing_candle():
    close = np.r_[np.full(30, 1.0) + np.arange(30) * 1e-4, 1.003 - np.arange(1, 21) * 1e-3]
    ev = detect(frame(close))
    oversold = ev[ev["signal"] == "RSI oversold"]
    assert len(oversold) == 1
    assert (oversold["direction"] == 1).all()
    assert "fell below 30" in oversold["detail"].iloc[0]


def test_detect_never_looks_ahead():
    f = candles_15m("2026-03-02", 800, seed=11)
    full, cut = detect(f), detect(f.iloc[:500])
    pd.testing.assert_frame_equal(full[full.index < f.index[500]], cut)


def test_gap_asof_uses_only_closed_bars():
    gap = pd.Series([10.0, 20.0, 30.0])
    closes = pd.DatetimeIndex(["2026-01-01 04:00", "2026-01-01 08:00", "2026-01-01 12:00"], tz="UTC")
    at = pd.DatetimeIndex(["2026-01-01 03:00", "2026-01-01 04:00", "2026-01-01 11:45"], tz="UTC")
    got = gap_asof(gap, closes, at)
    assert np.isnan(got[0]) and got[1] == 10 and got[2] == 20  # 11:45: the 12:00 bar hasn't closed


# --- full scan -------------------------------------------------------------------------

def test_scan_returns_ranked_signals():
    pairs = all_pairs(periods=4 * 24 * 20, strong="GBP")
    sig = scan(pairs, recent_bars=None)
    assert list(sig.columns) == SIGNAL_COLUMNS
    assert len(sig) > 0
    assert sig["score"].is_monotonic_decreasing
    assert set(sig["timeframe"]) <= {"15m", "1h", "4h", "D", "W"}
    # GBP rises against everything, so the best-backed signals should be GBP buys / X-GBP sells
    top = sig.head(20)
    assert all(("GBP" == p[:3]) == (d > 0) for p, d in zip(top["pair"], top["direction"]) if "GBP" in p)


def test_judge_counts_filters():
    from marketstrategyboard.board import judge
    f = lambda passed, counts=True: {"kind": "filter", "passed": passed, **({} if counts else {"counts": False})}  # noqa: E731
    comps = pd.Series([[f(True), f(True)], [f(True), f(False)], [f(False), f(False), f(True)], [],
                       [f(False, counts=False), f(True)]])
    score, verdict = judge(comps)
    assert list(verdict) == ["filters agree", "mixed", "filters against", "no filters", "filters agree"]
    assert list(score.round(1)) == [100.0, 50.0, 33.3, 0.0, 100.0]


def test_reversal_own_timeframe_strength_is_shown_not_counted():
    sig = scan(all_pairs(periods=4 * 24 * 20, strong="GBP"), recent_bars=None)
    rev = sig[sig["style"] == "reversal"].iloc[0]
    own = next(c for c in rev.components if c.get("name") == "currency strength" and c["timeframe"] == rev.timeframe)
    assert own["counts"] is False
    mom = sig[sig["style"] == "momentum"].iloc[0]
    assert all(c.get("counts", True) for c in mom.components if c.get("kind") == "filter")



def test_scan_recent_only_looks_at_last_completed_bar():
    pairs = all_pairs(periods=4 * 24 * 10)
    recent = scan(pairs, recent_bars=1)
    for tf, group in recent.groupby("timeframe"):
        assert group.index.nunique() == 1


def test_scan_empty():
    assert scan({}).empty


def test_signals_carry_structured_components():
    """Each signal lists the trigger that fired (with the values it compared), then the strength checks."""
    candles = all_pairs(periods=4 * 24 * 20, strong="GBP")
    sig = scan(candles, recent_bars=None)
    assert not sig.empty
    for (_, s) in sig.head(200).iterrows():
        trig, *filters = s.components
        assert trig["kind"] == "trigger" and trig["name"] == s.signal and trig["timeframe"] == s.timeframe
        assert trig["condition"] and trig["left"] is not None
        assert s.strategy in ("core", "patterns")
        assert filters and all(f["kind"] == "filter" and f["name"] == "currency strength" for f in filters)
        assert filters[0]["timeframe"] == s.timeframe and filters[0]["passed"] == bool(s.agree)
        if len(filters) == 2:
            assert filters[1]["passed"] == bool(s.agree_htf)
    w = sig[sig.timeframe == "W"]
    assert all(len(c) == 2 for c in w.components)  # no timeframe above weekly to check
    rsi = sig[sig.signal == "RSI oversold"]
    if not rsi.empty:
        first = rsi.components.iloc[0][0]
        assert first["condition"] == "RSI(14) crosses_below 30" and first["left"] < 30 and first["right"] == 30



@pytest.mark.parametrize("k", [1, 8])
def test_live_window_changes_nothing(monkeypatch, k):
    """A live scan only looks at the last LIVE_HISTORY candles per timeframe. Running the same live scan
    with no window at all must give exactly the same signals, levels and verdicts."""
    import marketstrategyboard.board as board
    candles = all_pairs(periods=board.LIVE_HISTORY + 1500, strong="GBP")
    windowed = scan(candles, recent_bars=k)
    monkeypatch.setattr(board, "LIVE_HISTORY", 10 ** 9)
    unlimited = scan(candles, recent_bars=k)
    order = ["time", "strategy", "pair", "timeframe", "signal"]
    a = windowed.reset_index().sort_values(order).reset_index(drop=True)
    b = unlimited.reset_index().sort_values(order).reset_index(drop=True)
    assert len(a) > 0
    text = ["time", "strategy", "pair", "timeframe", "signal", "direction", "detail", "verdict"]
    pd.testing.assert_frame_equal(a[text], b[text])
    num = ["close", "atr", "score", "stop", "target"]
    np.testing.assert_allclose(a[num].to_numpy(float), b[num].to_numpy(float), rtol=1e-9, atol=1e-9)
