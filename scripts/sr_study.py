"""Do support/resistance zones hold more often than random levels? 28 pairs, 1 year, 1h and 4h."""
import numpy as np
import pandas as pd

from marketstrategyboard.board import load_all
from marketstrategyboard.config import load_settings
from marketstrategyboard.data import make_cache
from marketstrategyboard.engine.indicators import atr
from marketstrategyboard.engine.levels import support_resistance
from marketstrategyboard.engine.resample import resample

rng = np.random.default_rng(7)
HOLD_UP, BREAK, AHEAD, NEAR = 1.0, 0.5, 10, 0.1


def outcome(c, a, i, level, side):
    """side +1 = support (expect up), -1 = resistance (expect down). True = held, False = broke, None = neither."""
    for j in range(i + 1, min(len(c), i + 1 + AHEAD)):
        if side * (c[j] - c[i]) >= HOLD_UP * a[i]:
            return True
        if side * (level - c[j]) >= BREAK * a[i]:
            return False
    return None


candles = load_all(make_cache(load_settings()))
for tf in ("1h", "4h"):
    real, fake, strong, dists = [], [], [], []
    for pair, df in candles.items():
        b = resample(df, tf).dropna(subset=["close"])
        h, l, c = b["high"], b["low"], b["close"]
        sup, res, *_, sstr, rstr = support_resistance(h, l, c)
        a = atr(h, l, c, 14).to_numpy()
        H, L, C, S, Rr = h.to_numpy(), l.to_numpy(), c.to_numpy(), sup.to_numpy(), res.to_numpy()
        SS, RS = sstr.to_numpy(), rstr.to_numpy()
        for i in range(20, len(C) - 1):
            if not np.isfinite(a[i]):
                continue
            if np.isfinite(S[i]) and L[i] <= S[i] + NEAR * a[i] and C[i] >= S[i]:
                o = outcome(C, a, i, S[i], +1)
                dists.append((C[i] - S[i]) / a[i])
                if o is not None:
                    real.append(o)
                    if SS[i] >= 3:
                        strong.append(o)
            if np.isfinite(Rr[i]) and H[i] >= Rr[i] - NEAR * a[i] and C[i] <= Rr[i]:
                o = outcome(C, a, i, Rr[i], -1)
                dists.append((Rr[i] - C[i]) / a[i])
                if o is not None:
                    real.append(o)
                    if RS[i] >= 3:
                        strong.append(o)
            if rng.random() < 0.05 and dists:                # baseline: a made-up level at a REAL touch's distance
                side = 1 if rng.random() < 0.5 else -1
                d = dists[rng.integers(len(dists))]
                lvl = C[i] - side * d * a[i]
                o = outcome(C, a, i, lvl, side)
                if o is not None:
                    fake.append(o)
    r, f, s = np.mean(real), np.mean(fake), np.mean(strong) if strong else float("nan")
    se = np.sqrt(f * (1 - f) / len(fake) + r * (1 - r) / len(real))
    print(f"{tf}: zones held {r:.1%} of {len(real)} touches; strong zones (3+ swings) {s:.1%} of {len(strong)}; "
          f"random levels {f:.1%} of {len(fake)}; difference {100 * (r - f):+.1f} points (z {(r - f) / se:+.1f})")
