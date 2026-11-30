"""Shares on their own daily base (Kept #153, step 2 of stocks)."""
import numpy as np
import pandas as pd
import pytest

from marketstrategyboard import risk
from marketstrategyboard.board import by_base, scan_all
from marketstrategyboard.markets import INSTRUMENTS, STOCKS, base_of, register_stock
from marketstrategyboard.news import decision_moves
from marketstrategyboard.stocks import StockData, frame


def _rows(days, ends_hour=5, start=100.0):
    out, px = [], start
    for d in days:
        px *= 1.01
        end = (pd.Timestamp(d) + pd.Timedelta(days=1)).strftime(f"%Y-%m-%dT{ends_hour:02d}:00:00Z")
        out.append({"day": d, "open": px - 1, "high": px + 2, "low": px - 2, "close": px, "volume": 10,
                    "bid_close": px - 0.1, "ask_close": px + 0.1, "available_at": end})
    return out


def test_sunday_night_folds_into_monday_and_the_index_is_the_open():
    rows = _rows(["2026-11-27", "2026-11-29", "2026-11-30"])            # Fri, Sun (night), Mon
    f = frame(rows)
    assert len(f) == 2
    mon = f.iloc[-1]
    assert mon["open"] == rows[1]["open"] and mon["high"] == rows[2]["high"] and mon["volume"] == 20
    assert f.index[-1] == pd.Timestamp("2026-11-30T05:00:00Z")        # opened when Sunday's ended
    alone = frame(_rows(["2026-11-27", "2026-11-29"]))                  # Sunday before Monday has ended: not yet
    assert len(alone) == 1


def test_copies_finished_days_and_registers_daily_instruments(tmp_path):
    asked = []
    us = _rows([str(d.date()) for d in pd.bdate_range("2026-01-05", "2026-11-27")])
    uk = _rows([str(d.date()) for d in pd.bdate_range("2026-01-05", "2026-11-27")], ends_hour=0, start=1000)

    def get(path, params):
        asked.append((path, dict(params)))
        if path == "/api/stocks":
            return {"stocks": [{"id": "AAPL", "name": "Apple", "exchange": "Nasdaq"}, {"id": "RR", "name": "Rolls-Royce", "exchange": "LSE"}]}
        if path == "/api/stock-candles" and not params.get("ticker"):
            return {"stocks": [{"ticker": "AAPL", "epic": "UA.D.AAPL.DAILY.IP"}, {"ticker": "RR", "epic": "KA.D.RR.DAILY.IP"}]}
        return {"candles": us if params["ticker"] == "AAPL" else uk}
    sd = StockData(tmp_path)
    rep = sd.update(get, now=pd.Timestamp("2026-11-30T12:00:00Z"))
    assert "error" not in rep and set(rep) == {"AAPL", "RR"}
    assert all(p.get("as_of") == "2026-11-30T12:00:00Z" for path, p in asked if p.get("ticker"))   # finished days only
    assert STOCKS["AAPL"].currency == "USD" and STOCKS["RR"].currency == "GBP" and base_of("RR", "15m") == "D"
    assert STOCKS["AAPL"].spread == pytest.approx(0.2)
    c = sd.load_all()
    assert len(c["AAPL"]) == len(us) and c["RR"].index[0] == pd.Timestamp("2026-01-05T00:00:00Z")


def test_scan_keeps_shares_on_d_and_w_without_currency_checks():
    register_stock("ZZZ", "Test share", "USD")
    idx15 = pd.date_range("2024-01-01", periods=3000, freq="15min", tz="UTC")
    idxd = pd.date_range("2022-01-03", periods=700, freq="B", tz="UTC") + pd.Timedelta(hours=5)
    rng = np.random.default_rng(3)

    def fr(idx, start, vol):
        c = start * np.exp(np.cumsum(rng.normal(0, vol, len(idx))))
        return pd.DataFrame({"open": c, "high": c * 1.01, "low": c * 0.99, "close": c, "volume": 1}, index=idx)
    candles = {"EURUSD": fr(idx15, 1.1, 0.0004), "ZZZ": fr(idxd, 10000, 0.02)}
    assert set(by_base(candles, "15m")) == {"15m", "D"}
    sig = scan_all(candles, recent_bars=None)
    z = sig[sig["pair"] == "ZZZ"]
    assert len(z) and set(z["timeframe"]) <= {"D", "W"}
    assert not any(c.get("name") == "currency strength" for comps in z["components"] for c in comps)


def test_sizing_a_share_priced_in_cents_from_pounds():
    register_stock("YYY", "Test", "USD")
    assert risk.pip_value_per_lot("YYY", "GBP", {"GBPUSD": 1.25}) == pytest.approx(0.008)   # 1c = £0.008 per share
    register_stock("XXL", "London test", "GBP")
    p = risk.plan("XXL", 1, 1300, 1250, 1400, {}, balance=10_000, risk_percent=1, account_currency="GBP")
    assert p["stop_pips"] == 50 and p["lots"] == pytest.approx(100 / (50 * 0.01))            # 200 shares


def test_a_decision_on_daily_candles_uses_that_days_move():
    days = pd.bdate_range("2026-06-01", periods=120, tz="UTC") + pd.Timedelta(days=1, hours=5)   # US closes 05:00
    rng = np.random.default_rng(4)
    px = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, len(days))))
    t = pd.Timestamp("2026-10-28T18:00:00Z")
    k = days.searchsorted(t)
    px[k:] *= 1.05                                                       # +5% on the decision day
    d = decision_moves([t], [0.25], pd.Series(px, index=days))
    assert d.index[0] == days[k] and d["move"].iloc[0] > 3            # known at that day's close, a big move
