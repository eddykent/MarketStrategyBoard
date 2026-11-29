import numpy as np
import pandas as pd
import pytest

from marketstrategyboard.config import Settings, load_settings
from marketstrategyboard.engine.strategy import DEFAULT_EXITS, Strategy, exit_levels
from marketstrategyboard.risk import convert, pip_value_per_lot, plan
from tests.test_api import state  # noqa: F401  (fixture)
from tests.test_engine import candles_15m

PRICES = {"GBPUSD": 1.25, "EURGBP": 0.85, "GBPJPY": 190.0, "USDJPY": 152.0, "EURUSD": 1.0625, "AUDNZD": 1.10,
          "NZDUSD": 0.60}


def test_convert_directly_and_via_usd():
    assert convert(100, "USD", "GBP", PRICES) == pytest.approx(80.0)        # via GBPUSD: divide
    assert convert(100, "EUR", "GBP", PRICES) == pytest.approx(85.0)        # via EURGBP: multiply
    assert convert(1000, "JPY", "GBP", PRICES) == pytest.approx(1000 / 190)
    assert convert(100, "NZD", "GBP", PRICES) == pytest.approx(100 * 0.60 / 1.25)   # NZD -> USD -> GBP
    assert convert(5, "GBP", "GBP", PRICES) == 5


def test_pip_values_per_standard_lot():
    assert pip_value_per_lot("EURUSD", "USD", PRICES) == pytest.approx(10.0)       # 100,000 x 0.0001
    assert pip_value_per_lot("EURUSD", "GBP", PRICES) == pytest.approx(8.0)
    assert pip_value_per_lot("USDJPY", "GBP", PRICES) == pytest.approx(1000 / 190)  # 100,000 x 0.01 JPY


def test_plan_sizes_the_position_to_the_risk():
    p = plan("EURUSD", 1, 1.1000, 1.0980, 1.1040, PRICES, balance=10_000, risk_percent=1, account_currency="GBP")
    assert (p["stop_pips"], p["target_pips"], p["reward_risk"]) == (20.0, 40.0, 2.0)
    assert p["risk_money"] == 100.0
    assert p["lots"] == pytest.approx(100 / (20 * 8.0), abs=0.01)          # 0.63 lots
    assert p["reward_money"] == pytest.approx(200.0)                       # 2:1 on 100 at risk
    assert p["warning"] is None


def test_plan_warns_about_wrong_side_and_tiny_size():
    assert "wrong side" in plan("EURUSD", 1, 1.1, 1.12, 1.13, PRICES, 10_000, 1, "GBP")["warning"]
    assert "minimum" in plan("EURUSD", -1, 1.1, 1.2, 1.0, PRICES, 100, 0.5, "GBP")["warning"]


# --- strategy exits ----------------------------------------------------------------------------------

def strategy(exits=None) -> Strategy:
    d = {"id": "x", "triggers": [{"name": "dip", "mirror_name": "pop", "when": "RSI(14) crosses_below 30",
                                  "style": "reversal"}]}
    if exits:
        d["exits"] = exits
    return Strategy.from_dict(d)


def levels(exits):
    df = candles_15m("2026-01-05", 2000, seed=4)
    strat = strategy(exits)
    sig = strat.run({"15m": df}, "15m", ["15m"])
    return df, sig, exit_levels(strat, sig, df, "EURUSD")


def test_default_exits_are_one_atr_each_way():
    assert strategy().exits == DEFAULT_EXITS
    _, sig, out = levels(None)
    side = out["direction"]
    np.testing.assert_allclose(out["stop"], out["close"] - side * out["atr"])
    np.testing.assert_allclose(out["target"], out["close"] + side * out["atr"])


def test_pips_and_reward_multiple():
    _, _, out = levels({"stop": {"pips": 15}, "target": {"rr": 2}})
    side = out["direction"]
    np.testing.assert_allclose((out["close"] - out["stop"]) * side, 0.0015)
    np.testing.assert_allclose((out["target"] - out["close"]) * side, 0.0030)


def test_indicator_stop_is_mirrored_for_sells():
    from marketstrategyboard.engine.indicators import bollinger
    df, _, out = levels({"stop": {"indicator": "Bollinger(20,2).lower"}, "target": {"rr": 1.5}})
    lo, _, hi = bollinger(df["close"])
    buys, sells = out[out.direction > 0], out[out.direction < 0]
    assert len(buys) and len(sells)
    np.testing.assert_allclose(buys["stop"], lo.reindex(buys.index))      # buy stop at the lower band
    np.testing.assert_allclose(sells["stop"], hi.reindex(sells.index))    # sell stop at the upper band
    # Where the band is on the wrong side of the entry, the plan flags it instead of moving the stop.
    from marketstrategyboard.risk import plan
    wrong = buys[buys["stop"] > buys["close"]]
    assert len(wrong)
    r = wrong.iloc[0]
    assert "wrong side" in plan("EURUSD", 1, r.close, r.stop, r.target, {"GBPUSD": 1.25}, 10_000, 1, "GBP")["warning"]


@pytest.mark.parametrize("exits, message", [
    ({"stop": {"rr": 2}}, "can't be a reward:risk"),
    ({"stop": {"atr": -1}}, "positive"),
    ({"target": {"miles": 3}}, "must be one of"),
    ({"stop": {"indicator": "Wobble(3)"}}, "Unknown indicator"),
])
def test_bad_exits_are_rejected(exits, message):
    with pytest.raises(ValueError, match=message):
        strategy(exits)


# --- settings -------------------------------------------------------------------------------------------

def test_risk_settings_load_and_validate(tmp_path):
    f = tmp_path / "settings.toml"
    f.write_text('[risk]\naccount_balance = 2500\naccount_currency = "usd"\nrisk_percent = 0.5\n', encoding="utf-8")
    s = load_settings(f)
    assert (s.account_balance, s.account_currency, s.risk_percent) == (2500.0, "USD", 0.5)
    with pytest.raises(ValueError, match="risk_percent"):
        Settings(risk_percent=0)
    with pytest.raises(ValueError, match="account_currency"):
        Settings(account_currency="BTC")


def test_api_signals_carry_a_trade_plan(state):  # noqa: F811
    from fastapi.testclient import TestClient

    from marketstrategyboard.api import create_app
    from marketstrategyboard.plugins import LoadedPlugins
    with TestClient(create_app(state, auto_refresh=False, static_dir=None, plugins=LoadedPlugins())) as c:
        body = c.get("/api/signals", params={"bars": 20}).json()
    p = body["signals"][0]["plan"]
    assert {"entry", "stop", "target", "stop_pips", "lots", "risk_money", "account_currency"} <= set(p)
    assert p["account_currency"] == "GBP" and p["risk_money"] == 100.0
