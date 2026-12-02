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


def test_relative_strength_reads_the_index_at_the_share_close_and_no_later():
    from marketstrategyboard.engine.indicators import rel_strength
    from marketstrategyboard.stocks import attach_index
    register_stock("QQQQ", "Test", "USD")
    days = pd.date_range("2026-03-02", periods=40, freq="B", tz="UTC") + pd.Timedelta(hours=5)   # opens 05:00 UTC
    share = pd.DataFrame({"open": 100.0, "high": 101.0, "low": 99.0, "close": 100 * 1.01 ** np.arange(40), "volume": 1},
                         index=days)
    i15 = pd.date_range("2026-03-01", "2026-05-01", freq="15min", tz="UTC")
    spx = pd.DataFrame({"open": 1.0, "high": 1.0, "low": 1.0, "close": np.arange(len(i15)) + 5000.0, "volume": 1}, index=i15)
    out = attach_index({"QQQQ": share}, {"SPX500": spx}, pd.Timedelta(minutes=15))["QQQQ"]
    close0 = days[0] + pd.Timedelta(days=1)                      # the share's first daily close
    last_known = spx.index[(spx.index + pd.Timedelta(minutes=15)) <= close0][-1]
    assert out["ext_index"].iloc[0] == pytest.approx(np.log(spx.loc[last_known, "close"]))
    rs = rel_strength(out["close"], out["ext_index"], 5)
    expect = 100 * (np.log(out["close"].iloc[-1] / out["close"].iloc[-6]) - (out["ext_index"].iloc[-1] - out["ext_index"].iloc[-6]))
    assert rs.iloc[-1] == pytest.approx(expect)


def test_a_share_gets_ig_client_sentiment():
    from marketstrategyboard.news import NewsClient
    register_stock("WWW", "Test", "USD")
    idx = pd.date_range("2026-11-02", periods=20, freq="B", tz="UTC") + pd.Timedelta(hours=5)
    df = pd.DataFrame({"open": 1.0, "high": 1.0, "low": 1.0, "close": 1.0, "volume": 1}, index=idx)
    def get(path, params):
        if path == "/api/positioning/history" and params.get("instrument") == "WWW":
            return {"rows": [{"source": "ig", "at": (t + pd.Timedelta(hours=23)).isoformat(), "long_pct": 70.0,
                              "short_pct": 30.0} for t in idx]}
        return {}
    out = NewsClient(getter=get).attach({"WWW": df}, pd.Timedelta(days=1))["WWW"]
    assert out["news_crowd_ig"].iloc[-1] == 20.0                # 70% long -> +20


def test_a_restart_knows_each_shares_currency_before_market_mood_board_answers(tmp_path):
    sd = StockData(tmp_path)
    register_stock("LDN1", "London one", "GBP", 1.5)
    sd.folder.mkdir(parents=True, exist_ok=True)
    frame(_rows(["2026-11-25", "2026-11-26"], ends_hour=0)).to_parquet(sd.path("LDN1"))
    sd._save_meta()
    STOCKS.pop("LDN1"); INSTRUMENTS.pop("LDN1")                     # a fresh start
    assert "LDN1" in StockData(tmp_path).load_all() and STOCKS["LDN1"].currency == "GBP" and STOCKS["LDN1"].spread == 1.5


def test_earnings_count_from_the_report_days_close_and_drive_the_filters():
    """Kept #145 (PEAD): a report on day D (public 22:00 UTC) is first seen by the candle that closes after it."""
    from marketstrategyboard.engine.registry import Evaluator
    from marketstrategyboard.news import NewsClient
    register_stock("EEE", "Test", "USD")
    idx = pd.bdate_range("2026-03-02", periods=200, tz="UTC") + pd.Timedelta(hours=5)     # opens 05:00, closes +1 day
    rng = np.random.default_rng(7)
    px = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, len(idx))))
    report = pd.Timestamp("2026-07-30", tz="UTC")
    k = idx.searchsorted(report + pd.Timedelta(hours=5))                # the candle that holds the report evening
    px[k:] *= 1.06                                                      # a +6% reaction on that candle
    df = pd.DataFrame({"open": px, "high": px, "low": px, "close": px, "volume": 1}, index=idx)
    reports = [{"report_date": "2026-07-30", "available_at": "2026-07-30T22:00:00Z", "surprise_pct": 450.0}]

    def get(path, params):
        return {"reports": reports} if path == "/api/earnings" and params.get("ticker") == "EEE" else {}
    out = NewsClient(getter=get).attach({"EEE": df}, pd.Timedelta(days=1))["EEE"]
    assert out["news_eps_surprise"].iloc[:k].isna().all()              # nothing before the report day's close
    assert out["news_eps_surprise"].iloc[k] == 100.0                     # 450% clipped
    assert out["news_eps_move"].iloc[k] > 3 and out["news_eps_days"].iloc[k] < 1
    stale = (idx + pd.Timedelta(days=1)) - pd.Timestamp("2026-07-30T22:00:00Z") > pd.Timedelta(days=100)
    assert out["news_eps_days"][stale].isna().all() and stale.any()
    ev = Evaluator(out)
    assert ev("Earnings.surprise").iloc[k] == 100.0 and ev("SinceEarnings").iloc[k + 5] > 5


def test_earnings_columns_stay_empty_for_pairs_and_offline():
    from marketstrategyboard.news import NewsClient, earnings_columns
    assert np.isnan(earnings_columns(pd.DatetimeIndex([pd.Timestamp("2026-01-01", tz="UTC")]), None)["news_eps_move"]).all()
    register_stock("OFF", "Test", "USD")
    idx = pd.bdate_range("2026-03-02", periods=30, tz="UTC") + pd.Timedelta(hours=5)
    df = pd.DataFrame({"open": 1.0, "high": 1.0, "low": 1.0, "close": 1.0, "volume": 1}, index=idx)
    def down(path, params):
        raise OSError("not running")
    out = NewsClient(getter=down).attach({"OFF": df}, pd.Timedelta(days=1))["OFF"]
    assert out["news_eps_surprise"].isna().all()


def test_revisions_count_from_when_known_and_expire():
    """Kept #155 (PFRD): the analysts' ~30-day change for the next quarter, from available_at, stale after 40 days."""
    from marketstrategyboard.engine.registry import Evaluator
    from marketstrategyboard.news import NewsClient
    register_stock("RVS", "Test", "USD")
    idx = pd.bdate_range("2026-03-02", periods=120, tz="UTC") + pd.Timedelta(hours=5)
    df = pd.DataFrame({"open": 1.0, "high": 1.0, "low": 1.0, "close": 1.0, "volume": 1}, index=idx)
    rows = [{"available_at": "2026-04-01T00:00:00Z", "change_pct": 3.5},
            {"available_at": "2026-05-01T00:00:00Z", "change_pct": -1.0}]

    def get(path, params):
        return {"revisions": rows} if path == "/api/revisions" and params.get("ticker") == "RVS" else {}
    out = NewsClient(getter=get).attach({"RVS": df}, pd.Timedelta(days=1))["RVS"]
    close = idx + pd.Timedelta(days=1)
    r = out["news_eps_rev"]
    assert r[close < pd.Timestamp("2026-04-01", tz="UTC")].isna().all()
    assert r[(close >= pd.Timestamp("2026-04-01", tz="UTC")) & (close < pd.Timestamp("2026-05-01", tz="UTC"))].eq(3.5).all()
    assert r[close > pd.Timestamp("2026-06-11", tz="UTC")].isna().all()          # 40 days after the last point
    assert Evaluator(out)("Revisions").dropna().iloc[-1] == -1.0


def test_short_interest_counts_from_publication_and_expires():
    """Kept #101: FINRA days to cover and change, from each report's available_at, stale after 35 days."""
    from marketstrategyboard.engine.registry import Evaluator
    from marketstrategyboard.news import NewsClient
    register_stock("SHRT", "Test", "USD")
    idx = pd.bdate_range("2026-03-02", periods=90, tz="UTC") + pd.Timedelta(hours=5)
    df = pd.DataFrame({"open": 1.0, "high": 1.0, "low": 1.0, "close": 1.0, "volume": 1}, index=idx)
    rows = [{"available_at": "2026-04-10T22:00:00Z", "days_to_cover": 6.2, "change_pct": 14.0}]

    def get(path, params):
        return {"reports": rows} if path == "/api/short-interest" and params.get("ticker") == "SHRT" else {}
    out = NewsClient(getter=get).attach({"SHRT": df}, pd.Timedelta(days=1))["SHRT"]
    close = idx + pd.Timedelta(days=1)
    t = pd.Timestamp("2026-04-10T22:00:00Z")
    assert out["news_si_days"][close < t].isna().all()
    assert out["news_si_days"][(close >= t) & (close <= t + pd.Timedelta(days=35))].eq(6.2).all()
    assert out["news_si_days"][close > t + pd.Timedelta(days=35)].isna().all()
    ev = Evaluator(out)
    assert ev("ShortChange").dropna().iloc[0] == 14.0 and ev("ShortDays").dropna().iloc[0] == 6.2


def test_alpha_vantage_bars_replace_ig_candles_whole_and_bring_their_spread(tmp_path):
    """2026-12-01: Alpha Vantage's adjusted daily bars replace IG's for a stock, never joined to them."""
    days = [str(d.date()) for d in pd.bdate_range("2026-06-01", "2026-11-27")]
    ig = _rows(days)
    av = [{**r, "close": r["close"] * 3, "bid_close": None, "ask_close": None,
           "available_at": r["available_at"].replace("T05:00", "T21:15")} for r in _rows(["2020-01-06"] + days)]
    state = {"source": "ig"}

    def get(path, params):
        if path == "/api/stocks":
            return {"stocks": [{"id": "MSFT", "name": "Microsoft", "exchange": "Nasdaq"}]}
        if path == "/api/stock-candles" and not params.get("ticker"):
            return {"stocks": [{"ticker": "MSFT", "epic": None}]}
        if state["source"] == "ig":
            return {"source": "ig", "spread": {"value": None}, "candles": ig}
        rows = av if not params.get("start") else [r for r in av if r["day"] >= params["start"]]
        return {"source": "alphavantage", "spread": {"value": 4.5, "how": "IG quotes"}, "candles": rows}
    sd = StockData(tmp_path)
    sd.update(get, now=pd.Timestamp("2026-11-30T12:00:00Z"))
    assert len(sd.load("MSFT")) == len(ig) and sd.sources["MSFT"] == "ig"
    state["source"] = "alphavantage"
    sd.update(get, now=pd.Timestamp("2026-11-30T12:00:00Z"))
    got = sd.load("MSFT")
    assert sd.sources["MSFT"] == "alphavantage" and len(got) == len(av)            # rebuilt whole, from 2020
    assert got["close"].iloc[-1] == pytest.approx(av[-1]["close"]) and STOCKS["MSFT"].spread == 4.5
    again = StockData(tmp_path)                                                    # a restart remembers the source
    assert again.sources["MSFT"] == "alphavantage"
