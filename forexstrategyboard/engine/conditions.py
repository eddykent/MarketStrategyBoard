"""Conditions: the shared vocabulary that triggers and filters are written in.

    RSI(14) below 30                         a state: true on every candle where it holds
    RSI(14) crosses_below 30                 an event: true only on the candle it becomes true
    close crosses_below Bollinger.lower      compare against another series
    EMA(200) rising 5                        higher than 5 candles ago
    high crosses_above Aroon.up[1]           [1] = the previous candle's value

A condition is just a test. Whether it acts as a strategy's **trigger** (the moment) or a
**filter** (must hold) is decided by the strategy, not here (see DESIGN.md, Terminology).

Every condition is evaluated over whole histories at once, for one pair or a panel of
pairs, and only uses data up to each candle.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import numpy as np
import pandas as pd

from forexstrategyboard.engine.registry import Evaluator, Prices, Ref

Op = Literal["above", "below", "crosses_above", "crosses_below", "rising", "falling"]
OPS: tuple[str, ...] = ("above", "below", "crosses_above", "crosses_below", "rising", "falling")
FLIP = {"above": "below", "below": "above", "crosses_above": "crosses_below", "crosses_below": "crosses_above",
        "rising": "falling", "falling": "rising"}
TREND_OPS = ("rising", "falling")   # compare a series with itself N candles ago; no right-hand side


@dataclass(frozen=True)
class Condition:
    left: Ref
    op: Op
    right: Ref | float | None = None   # a level or another series; None for rising/falling
    bars: int = 1                      # rising/falling: compared with this many candles ago

    def __post_init__(self):
        if self.op not in OPS:
            raise ValueError(f"Unknown op {self.op!r}; use one of {', '.join(OPS)}")
        if self.op in TREND_OPS:
            if self.right is not None:
                raise ValueError(f"'{self.op}' compares {self.left} with itself; it takes a number of bars, "
                                 f"not a level")
            if self.bars < 1:
                raise ValueError("bars must be at least 1")
        elif self.right is None:
            raise ValueError(f"'{self.op}' needs something to compare with, e.g. a level or another series")

    # --- reading and writing --------------------------------------------------------

    @classmethod
    def parse(cls, text: str) -> Condition:
        """'RSI(14) crosses_below 30', 'close above EMA(200)', 'EMA(50) rising 3'."""
        words = text.split()
        at = next((i for i, w in enumerate(words) if w in OPS), None)
        if at is None or at == 0:
            raise ValueError(f"Can't read condition {text!r}: expected '<series> <op> <level or series>', "
                             f"with op one of {', '.join(OPS)}")
        left, op, rest = Ref.parse(" ".join(words[:at])), words[at], " ".join(words[at + 1:])
        if op in TREND_OPS:
            if rest and not rest.isdigit():
                raise ValueError(f"'{op}' takes a number of candles, e.g. '{left} {op} 3', not {rest!r}")
            return cls(left, op, None, int(rest) if rest else 1)
        if not rest:
            raise ValueError(f"Condition {text!r} is missing what to compare with")
        try:
            right: Ref | float = float(rest)
        except ValueError:
            right = Ref.parse(rest)
        return cls(left, op, right)

    def __str__(self) -> str:
        if self.op in TREND_OPS:
            return f"{self.left} {self.op}" + (f" {self.bars}" if self.bars != 1 else "")
        right = _fmt(self.right) if isinstance(self.right, (int, float)) else str(self.right)
        return f"{self.left} {self.op} {right}"

    def describe(self) -> str:
        """Plain English, for signal reasons: 'RSI(14) crosses below 30'."""
        if self.op in TREND_OPS:
            return f"{self.left} {self.op} over {self.bars} candle{'s' if self.bars != 1 else ''}"
        return str(self).replace("crosses_", "crosses ")

    def to_dict(self) -> dict:
        d = {"left": str(self.left), "op": self.op}
        if self.op in TREND_OPS:
            d["bars"] = self.bars
        else:
            d["right"] = self.right if isinstance(self.right, (int, float)) else str(self.right)
        return d

    @classmethod
    def from_dict(cls, d: dict) -> Condition:
        right = d.get("right")
        if isinstance(right, str):
            right = Ref.parse(right)
        return cls(Ref.parse(d["left"]), d["op"], right, int(d.get("bars", 1)))

    # --- evaluating ---------------------------------------------------------------------

    def evaluate(self, ev: Evaluator) -> Prices:
        """True/False per candle (and per pair, for a panel). Never NaN: missing data is False.

        Done in plain numpy (works the same for one pair or a panel): this runs thousands of times per
        scan, and pandas' per-operation overhead used to dominate it.
        """
        xs = ev(self.left)
        x = xs.to_numpy(float)
        if self.op in TREND_OPS:
            prev = _shift(x, self.bars)
            with np.errstate(invalid="ignore"):
                out = x > prev if self.op == "rising" else x < prev
        else:
            # Compare via the gap, so a level and another series are handled the same way.
            y = ev(self.right).to_numpy(float) if isinstance(self.right, Ref) else float(self.right)
            gap = x - y
            before = _shift(gap, 1)
            with np.errstate(invalid="ignore"):         # NaN compares as False: missing data never fires
                if self.op == "above":
                    out = gap > 0
                elif self.op == "below":
                    out = gap < 0
                elif self.op == "crosses_above":
                    out = (gap > 0) & (before <= 0)
                else:
                    out = (gap < 0) & (before >= 0)
        if isinstance(xs, pd.DataFrame):
            return pd.DataFrame(out, index=xs.index, columns=xs.columns)
        return pd.Series(out, index=xs.index)

    # --- direction ------------------------------------------------------------------

    def mirrored(self) -> Condition:
        """The same idea for the opposite direction (a buy rule -> its sell rule).

            RSI(14) below 30                    -> RSI(14) above 70           (oscillator: reflect the level)
            close crosses_below Bollinger.lower -> close crosses_above Bollinger.upper   (price: swap outputs)
            Aroon.up above 70                   -> Aroon.down above 70        (paired: swap the output)
            ATR(14) rising 3                    -> ATR(14) rising 3           (neutral: no direction)
        """
        kind = self.left.kind
        right_kind = self.right.kind if isinstance(self.right, Ref) else None
        if kind == "neutral" and right_kind in (None, "neutral"):
            return self
        op = self.op if kind == "paired" else FLIP[self.op]
        right = self.right
        if isinstance(right, Ref):
            right = right.mirrored()
        elif right is not None and kind == "oscillator":
            centre = self.left.indicator.centre
            right = 2 * centre - right
        elif right is not None and kind == "price":
            raise ValueError(f"Can't mirror '{self}': a fixed price level has no opposite. "
                             f"Write the sell rule separately.")
        return Condition(self.left.mirrored(), op, right, self.bars)

    @property
    def monotone(self) -> bool:
        """True if this can't repaint while the candle is still forming (see DESIGN.md, Repainting).

        Within a candle the high only rises and the low only falls, so 'high above X' or
        'low below X' stays true once true, provided X is fixed during the candle: a number,
        or a series from an earlier candle ([1] or more). Conservative: False means
        "not proven", not "will repaint".
        """
        if self.left.indicator is not None or self.left.shift:
            return False
        fixed = not isinstance(self.right, Ref) or self.right.shift >= 1
        if not fixed:
            return False
        return ((self.left.name == "high" and self.op in ("above", "crosses_above"))
                or (self.left.name == "low" and self.op in ("below", "crosses_below")))


def _fmt(x: float) -> str:
    return str(int(x)) if float(x).is_integer() else str(x)


def _shift(a: np.ndarray, n: int) -> np.ndarray:
    """Like pandas .shift(n) along time: the value n candles earlier, NaN where there isn't one."""
    out = np.full_like(a, np.nan, dtype=float)
    if n < len(a):
        out[n:] = a[:len(a) - n]
    return out
