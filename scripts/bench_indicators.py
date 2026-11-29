"""Time MarketStrategyBoard indicators: 28 pairs one Series at a time vs one 28-column panel.

Run from the repo root:  python scripts/bench_indicators.py
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd

from marketstrategyboard.engine.indicators import atr, bollinger, macd, rsi
from tests.test_engine import candles_15m


def best_of(fn, n=7):
    ts = []
    for _ in range(n):
        t = time.perf_counter(); fn(); ts.append(time.perf_counter() - t)
    return min(ts)


for bars in (1_337, 25_000):
    pairs = {f"P{i:02d}": candles_15m("2026-01-12", bars, seed=i) for i in range(28)}
    H = pd.DataFrame({p: c["high"] for p, c in pairs.items()})
    L = pd.DataFrame({p: c["low"] for p, c in pairs.items()})
    C = pd.DataFrame({p: c["close"] for p, c in pairs.items()})

    def loop():
        for c in pairs.values():
            rsi(c["close"]); macd(c["close"]); bollinger(c["close"]); atr(c["high"], c["low"], c["close"])

    def panel():
        rsi(C); macd(C); bollinger(C); atr(H, L, C)

    tl, tp = best_of(loop), best_of(panel)
    print(f"{bars:>6} bars x 28 pairs, rsi+macd+bollinger+atr:  "
          f"loop {tl*1000:7.1f} ms   panel {tp*1000:6.1f} ms   ({tl/tp:.1f}x)")
