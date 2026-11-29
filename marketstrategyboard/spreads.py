"""The spread profile: what each pair typically costs to trade at each hour of the day (free core).

From the stored bid/ask candles (see `spreads backfill`). Hours are New York time, where the FX day turns
over at 17:00 (22:00 UK most of the year) and spreads blow out for a while.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from marketstrategyboard.data.base import spread_series
from marketstrategyboard.engine.signals import pip_size


def profile(candles: dict[str, pd.DataFrame]) -> dict:
    """Median spread in pips per pair and New York hour, plus each pair's overall median and worst hour."""
    rows = []
    for pair, df in sorted(candles.items()):
        s = spread_series(df).dropna() / pip_size(pair)
        if s.empty:
            continue
        hours = s.index.tz_convert("America/New_York").hour
        by_hour = s.groupby(hours).median().reindex(range(24))
        typical = float(s.median())
        worst = int(by_hour.idxmax())
        rows.append({"pair": pair, "pips": [None if np.isnan(v) else round(float(v), 2) for v in by_hour],
                     "median": round(typical, 2), "worst_hour": worst,
                     "worst_ratio": round(float(by_hour.max() / typical), 1) if typical else None,
                     "candles": int(len(s))})
    return {"hours": list(range(24)), "rows": rows, "timezone": "America/New_York", "rollover_hour": 17}
