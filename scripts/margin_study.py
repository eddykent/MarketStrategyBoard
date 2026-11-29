"""Choosing the default break `margin` for SRPlay / PivotPlay / PivotPlayW (2026-11-25): how often a break fires and
what happens over the next 10 candles (ATR, signed with the trade), for margins 0.1 to 1 ATR. 28 pairs, 1h and 4h.
Overlapping windows and no costs: for picking a sensible default, not for proving an edge."""
import numpy as np

from marketstrategyboard.board import load_all
from marketstrategyboard.config import load_settings
from marketstrategyboard.data import make_cache
from marketstrategyboard.engine.indicators import atr
from marketstrategyboard.engine.registry import INDICATORS
from marketstrategyboard.engine.resample import resample

AHEAD = 10
MARGINS = (0.1, 0.25, 0.5, 0.75, 1.0)

candles = load_all(make_cache(load_settings()))
for tf in ("1h", "4h"):
    bars = {p: resample(df, tf).dropna(subset=["close"]) for p, df in candles.items()}
    total = sum(len(b) for b in bars.values())
    fwd = {}
    for p, b in bars.items():
        c = b["close"].to_numpy(float)
        a = atr(b["high"], b["low"], b["close"], 14).to_numpy(float)
        f = np.full(len(c), np.nan)
        f[:-AHEAD] = (c[AHEAD:] - c[:-AHEAD]) / a[:-AHEAD]
        fwd[p] = f
    print(f"\n=== {tf}")
    for name in ("SRPLAY", "PIVOTPLAY", "PIVOTPLAYW"):
        spec = INDICATORS[name]
        keys = list(spec.params)
        for m in MARGINS:
            params = dict(spec.params, margin=m)
            line = []
            for ev in ("break", "retest", "fakeout"):
                moves = []
                for p, b in bars.items():
                    out = spec.compute(b, tuple(params[k] for k in keys))
                    for side, o in ((1, f"{ev}_bull"), (-1, f"{ev}_bear")):
                        hit = out[o].to_numpy(float) > 0
                        moves.extend((side * fwd[p][hit]).tolist())
                x = np.array([v for v in moves if np.isfinite(v)])
                t = x.mean() / (x.std(ddof=1) / np.sqrt(len(x))) if len(x) > 1 else float("nan")
                line.append(f"{ev} {1000 * len(x) / total:6.1f}/1k {x.mean() if len(x) else float('nan'):+.3f} (t {t:+.1f})")
            print(f"  {spec.name:11} margin {m:<4}  " + "   ".join(line))
