"""Do candlestick patterns predict anything on Edward's real data? (reads only)

For each pattern, timeframe and direction: the move over the next H candles IN THE PATTERN'S DIRECTION, from the close
of the completing candle, in ATR (so every pair is comparable), against the same measure for every candle (the
baseline: drift and volatility alone). Reports the edge (pattern minus baseline), its t-statistic, the hit rate,
and how many signals. A spread of ~0.05 ATR per trade is typical on 1h majors (much less on D), so an edge smaller
than that can't be traded even if it is real. Many patterns x timeframes x horizons are tested at once: |t| > 3 is
the bar, not 2.
"""
import glob
from pathlib import Path

import numpy as np
import pandas as pd

if __name__ == "__main__":
    from marketstrategyboard.engine import candles as cd
    from marketstrategyboard.engine.indicators import atr
    from marketstrategyboard.engine.resample import complete_bars, resample

    files = sorted(glob.glob(r"C:\Users\Ed\AppData\Local\MarketStrategyBoard\15m\*.parquet"))
    raw = {Path(f).stem: pd.read_parquet(f) for f in files}
    until = max(df.index[-1] for df in raw.values()) + pd.Timedelta(minutes=15)
    PATTERNS = {"Engulfing": cd.engulfing, "PinBar": cd.pin_bar, "Star": cd.star, "Soldiers": cd.soldiers,
                "Marubozu": cd.marubozu, "InsideBreak": cd.inside_break}
    HORIZONS = (1, 5, 10)
    rows = []
    for tf in ("1h", "4h", "D"):
        bars = {p: complete_bars(resample(df, tf, "15m"), tf, until) for p, df in raw.items()}
        O, H, L, C = (pd.DataFrame({p: b[k] for p, b in bars.items()}) for k in ("open", "high", "low", "close"))
        A = atr(H, L, C)
        fwd = {h: (C.shift(-h) - C) / A for h in HORIZONS}        # future move in ATR from this close
        for name, fn in PATTERNS.items():
            bull, bear = fn(O, H, L, C)
            for h in HORIZONS:
                f = fwd[h]
                ok = f.notna() & A.notna()
                base = f[ok].stack().dropna()
                for side, mask, sign in (("bull", bull > 0, 1), ("bear", bear > 0, -1)):
                    x = (sign * f[mask & ok]).stack().dropna()      # pandas 3: stack keeps empty cells
                    if len(x) < 20:
                        continue
                    b = sign * base
                    edge = x.mean() - b.mean()
                    t = edge / np.sqrt(x.var(ddof=1) / len(x) + b.var(ddof=1) / len(b))
                    rows.append({"tf": tf, "pattern": name, "side": side, "h": h, "n": len(x),
                                 "edge_atr": round(edge, 3), "t": round(t, 2), "hit": round((x > 0).mean(), 3),
                                 "base_hit": round((b > 0).mean(), 3)})
    out = pd.DataFrame(rows)
    pd.set_option("display.width", 160)
    print(f"{len(out)} tests (pattern x side x timeframe x horizon), {len(raw)} pairs, "
          f"{raw[next(iter(raw))].index[0].date()} to {raw[next(iter(raw))].index[-1].date()}\n")
    print("strongest by |t|:")
    print(out.reindex(out["t"].abs().sort_values(ascending=False).index).head(15).to_string(index=False))
    print(f"\n|t| > 3: {(out['t'].abs() > 3).sum()} of {len(out)};  |t| > 2: {(out['t'].abs() > 2).sum()} "
          f"(about {0.046 * len(out):.0f} expected by luck at |t| > 2)")
    print("\nsigns per pattern (all timeframes / horizons): share of tests with a positive edge")
    print(out.groupby("pattern")["edge_atr"].agg(lambda s: f"{(s > 0).mean():.0%} positive, mean {s.mean():+.3f} ATR").to_string())
