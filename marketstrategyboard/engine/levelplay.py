"""Bounces and breakouts at support / resistance and pivot levels (Kept #52, Edward 2026-11-25: "useful for
backtesting and finding strategies too").

Each candle is judged against the levels as they stood BEFORE it: support = the highest level at or below the
previous close, resistance = the lowest level at or above it. (Judging against this candle's own close can't
work: a level the candle broke through has already swapped sides by then.) Distances are in ATR, so the same
settings work on every pair and timeframe.

  bounce_bull   the low comes within `touch` ATR of support (not more than `margin` ATR through it), and the
                candle closes back above support as an up candle: support held
  break_bull    the close is more than `margin` ATR above resistance: a breakout
  retest_bull   after a breakout, the first candle within `within` candles that comes back to the broken level
                (now support) and closes above it: the classic break-and-retest entry. A close more than `margin`
                ATR back below the level cancels it (the breakout failed)
  fakeout_bull  the low goes more than `margin` ATR through support but the candle closes back above it: a failed
                breakdown (sell stops taken, buyers stepped in)
  ..._bear      the same, upside down, at resistance

All are 1 on that candle, else 0, and use only candles up to it. Levels come from:
  SRPlay      support / resistance zones from confirmed swings (levels.support_resistance)
  PivotPlay   the daily floor pivots P, R1-R3, S1-S3          PivotPlayW   the weekly ones
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from marketstrategyboard.engine.indicators import _per_column, atr
from marketstrategyboard.engine.levels import pivots_daily, pivots_weekly, support_resistance

# margin 0.5 ATR (was 0.1, 2026-11-25 scripts/margin_study.py): at 0.1 a "break" was 15% of 1h candles and a
# fakeout 14% (levels are dense); at 0.5 they are about 6% and 2%. No margin made an edge by itself.
TOUCH, MARGIN, WITHIN = 0.15, 0.5, 20
OUTPUTS = ("bounce_bull", "bounce_bear", "break_bull", "break_bear", "retest_bull", "retest_bear",
           "fakeout_bull", "fakeout_bear")
MIRROR = {k: k.replace("bull", "BEAR").replace("bear", "bull").replace("BEAR", "bear") for k in OUTPUTS}


def _nearest(levels: np.ndarray, ref: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Per row: the highest level <= ref (support) and the lowest level >= ref (resistance). NaN when none."""
    with np.errstate(invalid="ignore"):
        below = np.where(levels <= ref[:, None], levels, -np.inf)
        above = np.where(levels >= ref[:, None], levels, np.inf)
    sup, res = below.max(axis=1), above.min(axis=1)
    return np.where(np.isfinite(sup), sup, np.nan), np.where(np.isfinite(res), res, np.nan)


def play(o: np.ndarray, h: np.ndarray, lo: np.ndarray, c: np.ndarray, a: np.ndarray, sup: np.ndarray,
         res: np.ndarray, touch: float = TOUCH, margin: float = MARGIN, within: int = WITHIN) -> dict[str, np.ndarray]:
    """The eight events, given each candle's support and resistance as they stood before it."""
    with np.errstate(invalid="ignore"):
        t, m = touch * a, margin * a
        up, down = c > o, c < o
        out = {
            "bounce_bull": (lo <= sup + t) & (lo >= sup - m) & (c > sup) & up,
            "bounce_bear": (h >= res - t) & (h <= res + m) & (c < res) & down,
            "break_bull": c > res + m,
            "break_bear": c < sup - m,
            "fakeout_bull": (lo < sup - m) & (c > sup),
            "fakeout_bear": (h > res + m) & (c < res),
        }
    n = len(c)
    rb, rs = np.zeros(n, bool), np.zeros(n, bool)
    for side, broke, ret in ((1, out["break_bull"], rb), (-1, out["break_bear"], rs)):
        level, since = np.nan, -1
        lvl = res if side == 1 else sup
        for i in range(n):
            if np.isfinite(level) and i > since:
                if i - since > within:
                    level = np.nan
                elif side == 1 and c[i] < level - m[i]:
                    level = np.nan                            # fell back through: the breakout failed
                elif side == -1 and c[i] > level + m[i]:
                    level = np.nan
                elif side == 1 and lo[i] <= level + t[i] and c[i] > level:
                    ret[i], level = True, np.nan
                elif side == -1 and h[i] >= level - t[i] and c[i] < level:
                    ret[i], level = True, np.nan
            if broke[i]:
                level, since = lvl[i], i                      # a new breakout replaces any older one
    out["retest_bull"], out["retest_bear"] = rb, rs
    return {k: out[k].astype(float) for k in OUTPUTS}


def _prev(x: np.ndarray) -> np.ndarray:
    return np.concatenate([[np.nan], x[:-1]])


def _series(out: dict, index) -> tuple:
    return tuple(pd.Series(out[k], index=index) for k in OUTPUTS)


def sr_play(open_, high, low, close, order: int = 5, lookback: int = 300, tolerance: float = 0.25,
            min_touches: int = 2, touch: float = TOUCH, margin: float = MARGIN, within: int = WITHIN):
    """Bounces and breakouts at the support / resistance zones (the zones known at the previous candle)."""
    return _sr_play(open_, high, low, close, order=order, lookback=lookback, tolerance=tolerance,
                    min_touches=min_touches, touch=touch, margin=margin, within=within)


@_per_column           # parameters by keyword: _per_column treats every positional argument as a column
def _sr_play(open_, high, low, close, order, lookback, tolerance, min_touches, touch, margin, within, n=14):
    s, r, *_ = support_resistance(high, low, close, int(order), int(lookback), tolerance, int(min_touches))
    a = atr(high, low, close, n).to_numpy(float)
    out = play(open_.to_numpy(float), high.to_numpy(float), low.to_numpy(float), close.to_numpy(float), a,
               _prev(s.to_numpy(float)), _prev(r.to_numpy(float)), touch, margin, int(within))
    return _series(out, close.index)


def _pivot_play(levels_func, open_, high, low, close, touch, margin, within, n=14):
    levels = np.column_stack([x.to_numpy(float) for x in levels_func(high, low, close)])
    c = close.to_numpy(float)
    sup, res = _nearest(levels, _prev(c))
    a = atr(high, low, close, n).to_numpy(float)
    out = play(open_.to_numpy(float), high.to_numpy(float), low.to_numpy(float), c, a, sup, res, touch, margin,
               int(within))
    return _series(out, close.index)


def pivot_play(open_, high, low, close, touch: float = TOUCH, margin: float = MARGIN, within: int = WITHIN):
    """Bounces and breakouts at the daily floor pivots (P, R1-R3, S1-S3), whichever is nearest each side."""
    return _pivots_cols(open_, high, low, close, levels_func=pivots_daily, touch=touch, margin=margin, within=within)


def pivot_play_weekly(open_, high, low, close, touch: float = TOUCH, margin: float = MARGIN, within: int = WITHIN):
    """The same at the weekly pivots."""
    return _pivots_cols(open_, high, low, close, levels_func=pivots_weekly, touch=touch, margin=margin, within=within)


@_per_column
def _pivots_cols(open_, high, low, close, levels_func, touch, margin, within):
    return _pivot_play(levels_func, open_, high, low, close, touch, margin, within)
