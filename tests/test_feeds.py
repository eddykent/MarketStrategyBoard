"""Data feeds summary: coverage, pairs with a value now, state."""

import numpy as np
import pandas as pd

from forexstrategyboard.feeds import summary


def test_summary_flags_empty_and_patchy():
    idx = pd.date_range("2026-03-02", periods=96, freq="15min", tz="UTC")
    full = pd.DataFrame({"close": 1.0, "news_mood": 0.2, "news_risk": 0.1}, index=idx)
    half = full.assign(news_mood=np.where(np.arange(96) < 48, 0.3, np.nan))
    out = {f["column"]: f for f in summary({"EURUSD": full, "USDJPY": half})["fields"]}
    assert out["news_risk"]["state"] == "ok" and out["news_risk"]["pairs_now"] == 2
    assert out["news_mood"]["state"] == "patchy" and out["news_mood"]["missing_now"] == ["USDJPY"]
    assert out["news_cot"]["state"] == "empty" and out["news_cot"]["coverage"] == 0
