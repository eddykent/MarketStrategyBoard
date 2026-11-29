"""Data feeds summary: coverage, pairs with a value now, state."""

import numpy as np
import pandas as pd

from marketstrategyboard.feeds import summary


def test_summary_flags_empty_and_patchy():
    idx = pd.date_range("2026-03-02", periods=96, freq="15min", tz="UTC")
    full = pd.DataFrame({"close": 1.0, "news_mood": 0.2, "news_risk": 0.1}, index=idx)
    half = full.assign(news_mood=np.where(np.arange(96) < 48, 0.3, np.nan))
    out = {f["column"]: f for f in summary({"EURUSD": full, "USDJPY": half})["fields"]}
    assert out["news_risk"]["state"] == "ok" and out["news_risk"]["pairs_now"] == 2
    assert out["news_mood"]["state"] == "patchy" and out["news_mood"]["missing_now"] == ["USDJPY"]
    assert out["news_cot"]["state"] == "empty" and out["news_cot"]["coverage"] == 0



def test_partial_fields_only_flag_pairs_that_lost_data():
    idx = pd.date_range("2026-03-02", periods=96, freq="15min", tz="UTC")
    with_books = pd.DataFrame({"close": 1.0, "book_retail": 10.0}, index=idx)
    no_books = pd.DataFrame({"close": 1.0}, index=idx)
    f = {x["column"]: x for x in summary({"EURUSD": with_books, "CADJPY": no_books})["fields"]}["book_retail"]
    assert f["state"] == "ok" and f["pairs"] == 1 and f["not_available"] == ["CADJPY"]
