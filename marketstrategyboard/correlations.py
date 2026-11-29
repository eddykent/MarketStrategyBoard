"""Correlations between pairs, and lead-lag: does one pair's move come BEFORE another's? (free core)

On candle returns (log of close/previous close) over the last `bars` completed candles of a timeframe:
  * matrix: the plain correlation of every pair with every other (same candle)
  * lead-lag: corr(A's return k candles earlier, B's return now) for k = 1..max_lag. If A "leads" B, A's move
    today says something about B's move next candle. "notable" uses a threshold CORRECTED for how many
    combinations were tried (28 x 27 x lags: at a plain 2/sqrt(n) line about 5% would pass by luck alone).
    In liquid FX most lagged correlations are tiny, and that is the honest answer.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from marketstrategyboard.engine.resample import complete_bars, resample
from marketstrategyboard.markets import TIMEFRAMES


def returns(candles: dict[str, pd.DataFrame], tf: str, base: str, bars: int) -> pd.DataFrame:
    """Log returns per pair (columns), aligned on candle time, last `bars` complete candles."""
    step = pd.Timedelta(minutes=TIMEFRAMES[base])
    until = max(df.index[-1] for df in candles.values()) + step
    closes = {p: complete_bars(resample(df, tf, base), tf, until)["close"] for p, df in candles.items() if len(df)}
    panel = pd.DataFrame(closes).sort_index()
    return np.log(panel).diff().iloc[1:].tail(bars)


def matrix(rets: pd.DataFrame) -> pd.DataFrame:
    return rets.corr(min_periods=30)


def corrected_threshold(n: int, tests: int, alpha: float = 0.05) -> float:
    """|r| needed for significance after a Bonferroni correction over `tests` comparisons (two-sided):
    z = the normal quantile at 1 - alpha / (2 x tests), divided by sqrt(n)."""
    from statistics import NormalDist
    z = NormalDist().inv_cdf(1 - alpha / (2 * max(tests, 1)))
    return float(z / np.sqrt(max(n, 1)))


def lead_lag(rets: pd.DataFrame, max_lag: int = 3, top: int = 20) -> list[dict]:
    """Strongest lagged correlations: leader's return k candles ago vs follower's return now."""
    out = []
    cols = list(rets.columns)
    line = corrected_threshold(len(rets), len(cols) * (len(cols) - 1) * max_lag)
    z = (rets - rets.mean()) / rets.std()
    for k in range(1, max_lag + 1):
        lagged = z.shift(k)
        for a in cols:
            la = lagged[a]
            for b in cols:
                if a == b:
                    continue
                both = la.notna() & z[b].notna()
                n = int(both.sum())
                if n < 30:
                    continue
                r = float(np.corrcoef(la[both], z[b][both])[0, 1])
                out.append({"leader": a, "follower": b, "lag": k, "r": round(r, 4), "n": n,
                            "notable": bool(abs(r) > line)})
    out.sort(key=lambda d: -abs(d["r"]))
    return out[:top]


def summary(candles: dict[str, pd.DataFrame], tf: str = "1h", base: str = "15m", bars: int = 2000,
            max_lag: int = 3, top: int = 20) -> dict:
    rets = returns(candles, tf, base, bars)
    m = matrix(rets)
    pairs = []
    cols = list(m.columns)
    for i, a in enumerate(cols):
        for b in cols[i + 1:]:
            v = m.loc[a, b]
            if np.isfinite(v):
                pairs.append({"a": a, "b": b, "r": round(float(v), 3)})
    pairs.sort(key=lambda d: -abs(d["r"]))
    n = len(rets)
    return {"timeframe": tf, "bars": n, "from": rets.index[0].isoformat() if n else None,
            "to": rets.index[-1].isoformat() if n else None,
            "pairs": list(m.columns), "matrix": [[None if not np.isfinite(v) else round(float(v), 3) for v in row]
                                                   for row in m.to_numpy()],
            "most_correlated": pairs[:top], "lead_lag": lead_lag(rets, max_lag, top),
            "significance": round(corrected_threshold(n, len(m.columns) * (len(m.columns) - 1) * max_lag), 4)}
