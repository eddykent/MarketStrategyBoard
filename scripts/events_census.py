"""How often do the divergence and bounce/breakout events fire on real candles, and what happens next?

For each event (buy side; sells are mirrored and pooled): count per 1,000 candles, and the average move over the
next 10 candles in ATR, signed in the trade's direction (+ = went the right way). A first look, not a backtest:
no spread, overlapping windows, so treat the t-like numbers loosely. 28 pairs, 1h and 4h.
"""
import time

import numpy as np

from marketstrategyboard.board import load_all
from marketstrategyboard.config import load_settings
from marketstrategyboard.data import make_cache
from marketstrategyboard.engine.indicators import atr
from marketstrategyboard.engine.registry import INDICATORS
from marketstrategyboard.engine.resample import resample

AHEAD = 10
NAMES = ["RSIDiv", "MACDDiv", "MACDHistDiv", "SRPlay", "PivotPlay", "PivotPlayW"]

candles = load_all(make_cache(load_settings()))
for tf in ("1h", "4h"):
    print(f"\n=== {tf} ({len(candles)} pairs)")
    bars = {p: resample(df, tf).dropna(subset=["close"]) for p, df in candles.items()}
    total = sum(len(b) for b in bars.values())
    for name in NAMES:
        spec = INDICATORS[name.upper()]
        t0 = time.perf_counter()
        moves: dict[str, list] = {}
        for pair, b in bars.items():
            out = spec.compute(b, tuple(spec.params.values()))
            c = b["close"].to_numpy(float)
            a = atr(b["high"], b["low"], b["close"], 14).to_numpy(float)
            fwd = np.full(len(c), np.nan)
            fwd[:-AHEAD] = (c[AHEAD:] - c[:-AHEAD]) / a[:-AHEAD]
            for o in spec.outputs:
                if o.endswith("bull"):
                    side, key = 1, o[:-5] or "regular"
                else:
                    side, key = -1, o[:-5] or "regular"
                hit = out[o].to_numpy(float) > 0
                moves.setdefault(key.rstrip("_") or "regular", []).extend((side * fwd[hit]).tolist())
        secs = time.perf_counter() - t0
        print(f"  {name:12} ({secs:5.1f}s)")
        for key, m in moves.items():
            m = np.array([x for x in m if np.isfinite(x)])
            if len(m) == 0:
                print(f"    {key:12}     0")
                continue
            t = m.mean() / (m.std(ddof=1) / np.sqrt(len(m))) if len(m) > 1 else float("nan")
            print(f"    {key:12} {len(m):6}  {1000 * len(m) / total:6.2f}/1k candles   next {AHEAD}: "
                  f"{m.mean():+.3f} ATR  (t {t:+.1f})  right way {np.mean(m > 0):.0%}")
