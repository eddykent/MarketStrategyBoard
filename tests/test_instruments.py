"""Step 1 of stocks (Edward, 2026-11-30): indices, metals and oil next to the 28 pairs."""
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from marketstrategyboard import risk
from marketstrategyboard.engine.signals import pip_size, strength_gap
from marketstrategyboard.markets import EXTRAS, INSTRUMENTS, PAIRS, exposures, instrument, instruments
from marketstrategyboard.news import NEWS_COLUMNS, NewsClient


def test_the_table():
    assert len(PAIRS) == 28 and {"SPX500", "UK100", "XAUUSD", "WTIUSD"} <= set(EXTRAS)
    assert instrument("spx500").oanda == "SPX500_USD" and instrument("EURUSD").oanda == "EUR_USD"
    assert pip_size("USDJPY") == 0.01 and pip_size("EURUSD") == 0.0001 and pip_size("SPX500") == 1.0
    assert pip_size("XAUUSD") == 0.1 and INSTRUMENTS["UK100"].unit == "points" and INSTRUMENTS["GBPUSD"].unit == "pips"
    assert exposures("EURUSD") == [("EUR", 1.0), ("USD", -1.0)] and exposures("JP225") == [("JPY", 1.0)]
    with pytest.raises(ValueError):
        instrument("NOPE")


def test_which_instruments_load():
    assert instruments(SimpleNamespace(provider="csv", instruments=None)) == PAIRS          # sample data: FX only
    assert instruments(SimpleNamespace(provider="oanda", instruments=None)) == PAIRS + EXTRAS
    assert instruments(SimpleNamespace(provider="oanda", instruments=("XAUUSD", "SPX500"))) == PAIRS + ("SPX500", "XAUUSD")
    assert instruments(SimpleNamespace(provider="oanda", instruments=())) == PAIRS


def test_an_index_has_no_currency_strength():
    s = pd.DataFrame({"EUR": [1.0, 2.0], "USD": [0.5, 0.5]})
    assert list(strength_gap(s, "EURUSD")) == [0.5, 1.5]
    assert strength_gap(s, "SPX500").isna().all() and strength_gap(s, "XAUUSD").isna().all()


def test_sizing_an_index_trade_from_a_pound_account():
    prices = {"GBPUSD": 1.25}
    # one point of the S&P 500 for one unit = $1 = £0.80
    assert risk.pip_value_per_lot("SPX500", "GBP", prices) == pytest.approx(0.8)
    p = risk.plan("SPX500", 1, 6000, 5980, 6040, prices, balance=10_000, risk_percent=1, account_currency="GBP")
    assert p["stop_pips"] == 20 and p["lots"] == pytest.approx(100 / (20 * 0.8))           # £100 risked
    assert risk.pip_value_per_lot("UK100", "GBP", prices) == pytest.approx(1.0)


def test_an_index_gets_market_data_its_currencys_decisions_and_events_not_pair_features():
    idx = pd.date_range("2024-01-01", periods=96 * 40, freq="15min", tz="UTC")
    close = 5000 * np.exp(np.cumsum(np.random.default_rng(1).normal(0, 0.0005, len(idx))))
    df = pd.DataFrame({"open": close, "high": close, "low": close, "close": close, "volume": 1}, index=idx)
    asked = []

    def get(path, params):
        asked.append((path, params))
        if path == "/api/decisions":
            return {"decisions": [{"time": "2024-01-31T19:00:00Z", "change": 0.0}] if params["currency"] == "USD" else []}
        if path == "/api/calendar":
            return {"events": [{"time": "2024-02-02T13:30:00Z"}]}
        if path == "/api/research":
            return {"points": [{"date": "2023-01-01", "value": 20.0, "available_at": "2023-01-02T00:00:00Z"}]}
        return {}
    out = NewsClient(getter=get).attach({"SPX500": df}, pd.Timedelta(minutes=15))["SPX500"]
    assert set(NEWS_COLUMNS) <= set(out.columns)
    after = out.index >= pd.Timestamp("2024-01-31T20:00:00Z")
    assert out.loc[after, "news_cb_days"].notna().all() and out.loc[after, "news_cb_change"].eq(0).all()
    assert out["news_event_to"].notna().any()
    for col in ("news_mood", "news_cot", "news_rate_diff", "news_crowd_ig", "news_attention", "news_yield_diff"):
        assert out[col].isna().all(), col
    assert ("/api/calendar", {"currency": ["USD"], "impact": "high"}) in asked                 # its home currency
    assert not any(p == "/api/cot" for p, _ in asked)


def test_the_board_scans_an_index_next_to_pairs():
    from marketstrategyboard.board import scan
    idx = pd.date_range("2024-01-01", periods=4000, freq="15min", tz="UTC")
    rng = np.random.default_rng(2)
    def frame(start, vol):
        c = start * np.exp(np.cumsum(rng.normal(0, vol, len(idx))))
        return pd.DataFrame({"open": c, "high": c * 1.0005, "low": c * 0.9995, "close": c, "volume": 1}, index=idx)
    candles = {"EURUSD": frame(1.1, 0.0004), "GBPUSD": frame(1.3, 0.0004), "SPX500": frame(5000, 0.0008)}
    sig = scan(candles, recent_bars=None)
    assert set(sig["pair"]) <= set(candles)
    spx = sig[sig["pair"] == "SPX500"]
    if len(spx):                                         # strength can't judge an index: unknown, not an error
        assert spx["gap"].isna().all()
