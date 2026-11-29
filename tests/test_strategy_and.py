import numpy as np
import pandas as pd
import pytest

from marketstrategyboard.engine.strategy import Strategy, _recent


def _bars(n=400, seed=1):
    rng = np.random.default_rng(seed)
    close = 1.1 + np.cumsum(rng.normal(0, 0.002, n))
    idx = pd.date_range("2025-01-01", periods=n, freq="1h", tz="UTC")
    return pd.DataFrame({"open": close, "high": close + 0.001, "low": close - 0.001, "close": close}, index=idx)


TRIGS = [{"name": "RSI dip", "when": "RSI(14) crosses_below 30", "style": "reversal", "mirror_name": "RSI pop"},
         {"name": "Stoch dip", "when": "Stochastic(14,3) crosses_below 20", "style": "reversal",
          "mirror_name": "Stoch pop"}]


def test_recent_window():
    m = np.array([0, 1, 0, 0, 0, 0], bool)
    assert _recent(m, 2).tolist() == [False, True, True, True, False, False]
    assert _recent(m, 0).tolist() == m.tolist()


def test_all_is_a_subset_of_any_and_round_trips():
    df = _bars()
    anyone = Strategy.from_dict({"id": "a", "triggers": TRIGS}).run({"1h": df}, "1h", ["1h"])
    s = Strategy.from_dict({"id": "b", "triggers": TRIGS, "trigger_logic": "all", "trigger_within": 3})
    both = s.run({"1h": df}, "1h", ["1h"])
    assert len(both) <= len(set(anyone.index))
    assert set(both.index) <= set(anyone.index)                 # fires only on a candle where a trigger fires
    assert all(" + " in x for x in both["signal"])
    if len(both):
        assert len(both["components"].iloc[0]) >= 2             # every trigger shown in the signal
    assert Strategy.from_dict(s.to_dict()).trigger_logic == "all"
    assert "trigger_logic" not in Strategy.from_dict({"id": "c", "triggers": TRIGS}).to_dict()
    with pytest.raises(ValueError):
        Strategy.from_dict({"id": "d", "triggers": TRIGS, "trigger_logic": "xor"})
