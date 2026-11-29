from collections import Counter

import pytest

from marketstrategyboard.markets import CURRENCIES, PAIRS, split_pair, timeframes_from


def test_there_are_28_unique_pairs():
    assert len(PAIRS) == 28
    assert len(set(PAIRS)) == 28


def test_each_currency_appears_in_seven_pairs():
    counts = Counter(c for pair in PAIRS for c in split_pair(pair))
    assert counts == {c: 7 for c in CURRENCIES}


def test_pairs_use_market_convention():
    for expected in ("EURUSD", "GBPJPY", "AUDNZD", "USDCAD", "CHFJPY", "NZDUSD", "EURGBP"):
        assert expected in PAIRS
    for wrong in ("USDEUR", "JPYGBP", "CADUSD"):
        assert wrong not in PAIRS


def test_split_pair():
    assert split_pair("GBPUSD") == ("GBP", "USD")
    with pytest.raises(ValueError):
        split_pair("USDGBP")


def test_timeframes_from_base():
    assert timeframes_from("15m") == ("15m", "1h", "4h", "D", "W")
    assert timeframes_from("10m") == ("10m", "15m", "1h", "4h", "D", "W")
    assert timeframes_from("1h") == ("1h", "4h", "D", "W")
    with pytest.raises(ValueError):
        timeframes_from("7m")
