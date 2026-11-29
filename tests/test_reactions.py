"""Price reaction study: currency index, lag, signing."""

import numpy as np
import pandas as pd

from marketstrategyboard.reactions import currency_indices, study

T0 = pd.Timestamp("2026-03-02 00:00", tz="UTC")


def test_index_and_signed_reaction():
    idx = pd.date_range(T0, periods=200, freq="15min", tz="UTC")
    eur = np.where(np.arange(200) >= 41, 1.11, 1.10)          # EUR jumps at candle 41 (10:15)
    candles = {"EURUSD": pd.DataFrame({"close": eur}, index=idx),
               "USDJPY": pd.DataFrame({"close": 150.0}, index=idx)}
    ci = currency_indices(candles)
    assert ci["EUR"].iloc[-1] > 0 and ci["USD"].iloc[-1] < 0
    st = pd.DataFrame([{"currency": "EUR", "time": T0 + pd.Timedelta(hours=10), "score": 0.8, "title": "good"}])
    res = study(ci, st, lag_minutes=0)
    assert res["horizons"]["1h"]["mean_bp"] > 0                    # moved the way the news pointed
    late = study(ci, st, lag_minutes=30)                             # clock starts after the jump: no credit
    assert late["horizons"]["1h"]["mean_bp"] == 0
