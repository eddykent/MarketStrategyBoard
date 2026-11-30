"""Currency strength: how strong each of the 8 currencies is, from all 28 pairs at once.

Method:
  1. Score every pair from -100 to +100 with an oscillator centred on 50:
       score = (indicator - 50) * 2      (RSI 70 -> +40, RSI 30 -> -40)
  2. A pair's score counts FOR its base currency and AGAINST its quote currency:
       EURUSD +40  ->  EUR +40, USD -40
  3. A currency's strength is the average over its 7 pairs (pairs with no value yet are skipped).

So strengths run from -100 (falling against everything) to +100 (rising against
everything), and across the 8 currencies they always sum to zero.
"""

from __future__ import annotations

from typing import Literal

import numpy as np
import pandas as pd

from marketstrategyboard.engine.indicators import rsi, stochastic
from marketstrategyboard.markets import CURRENCIES, PAIRS, split_pair

Method = Literal["rsi", "stoch"]
METHODS: tuple[str, ...] = ("rsi", "stoch")


def panel(candles: dict[str, pd.DataFrame], column: str) -> pd.DataFrame:
    """One column per pair, aligned on time. Gaps are filled with the last known value (never future ones)."""
    df = pd.DataFrame({pair: c[column] for pair, c in candles.items()})
    return df.sort_index().ffill()


def pair_scores(candles: dict[str, pd.DataFrame], method: Method = "rsi", n: int = 14) -> pd.DataFrame:
    """Score every pair -100..+100 (one column per pair)."""
    close = panel(candles, "close")
    if method == "rsi":
        osc = rsi(close, n)
    elif method == "stoch":
        osc = stochastic(panel(candles, "high"), panel(candles, "low"), close, n)
    else:
        raise ValueError(f"method must be one of {METHODS}")
    return (osc - 50) * 2


def membership() -> pd.DataFrame:
    """+1 where the currency is a pair's base, -1 where it's the quote, else 0 (8 x 28)."""
    m = pd.DataFrame(0.0, index=list(CURRENCIES), columns=list(PAIRS))
    for pair in PAIRS:
        base, quote = split_pair(pair)
        m.loc[base, pair], m.loc[quote, pair] = 1.0, -1.0
    return m


def currency_strength(scores: pd.DataFrame) -> pd.DataFrame:
    """Turn per-pair scores into per-currency strength (one column per currency)."""
    scores = scores[[c for c in scores.columns if c in PAIRS]]   # indices and metals have no currencies to score
    m = membership()[scores.columns]           # only the pairs we have
    s = scores.to_numpy()
    have = ~np.isnan(s)
    total = np.nan_to_num(s) @ m.to_numpy().T  # sum of signed scores
    count = have.astype(float) @ np.abs(m.to_numpy()).T
    with np.errstate(invalid="ignore", divide="ignore"):
        strength = np.where(count > 0, total / count, np.nan)
    return pd.DataFrame(strength, index=scores.index, columns=m.index)
