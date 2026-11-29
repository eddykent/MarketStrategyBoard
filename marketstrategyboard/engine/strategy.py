"""Strategies: recipes that run in the background and CREATE signals (see DESIGN.md, Terminology).

A strategy is triggers + filters, written in the shared condition vocabulary:
  * triggers: the moment. Any trigger firing on a candle can create a signal ("any", the default), or
              with trigger_logic "all": a signal needs EVERY trigger to have fired within the last
              `trigger_within` candles (confluence); it is created on the candle where the last one fires.
  * filters:  must ALL hold at that moment, on the signal's timeframe or another one
              ("same", "next", "next2", or a fixed one like "D"). Other timeframes only
              use candles that had already closed (no look-ahead).

Rules are written for buys; `mirror` (the default) adds the matching sell rule
automatically, e.g. "RSI(14) crosses_below 30" also gives "RSI(14) crosses_above 70".

Strategies are saved as JSON. The built-in one is `strategies/core.json`.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Mapping, Sequence

import numpy as np
import pandas as pd

from marketstrategyboard.engine.conditions import Condition
from marketstrategyboard.engine.indicators import atr
from marketstrategyboard.engine.registry import Evaluator, Ref
from marketstrategyboard.engine.resample import bar_close
from marketstrategyboard.engine.signals import EVENT_COLUMNS, gap_asof
from marketstrategyboard.markets import TIMEFRAMES

STRATEGY_DIR = Path(__file__).resolve().parent.parent / "strategies"
SIDES = {"buy": 1, "sell": -1}
STYLES = ("reversal", "momentum")
RELATIVE_TF = {"same": 0, "next": 1, "next2": 2}
COLUMNS = [*EVENT_COLUMNS, "strategy"]


@dataclass(frozen=True)
class Trigger:
    when: Condition
    name: str
    side: int                          # +1 buy, -1 sell
    style: str
    detail: str | None = None          # template: {value} = the left-hand series, {right} = what it's compared with
    mirror: bool = True
    mirror_name: str | None = None
    mirror_detail: str | None = None

    def __post_init__(self):
        if self.side not in (1, -1):
            raise ValueError("side must be 'buy' or 'sell'")
        if self.style not in STYLES:
            raise ValueError(f"style must be one of {STYLES}, got {self.style!r}")
        if self.mirror and not self.mirror_name:
            raise ValueError(f"Trigger {self.name!r} is mirrored, so it needs a mirror_name for the other side")
        if self.mirror:
            self.when.mirrored()   # fail when the file is loaded, not later while running

    def variants(self) -> list[tuple[str, int, Condition, str | None]]:
        """(name, side, condition, detail template) for this trigger and its mirror."""
        out = [(self.name, self.side, self.when, self.detail)]
        if self.mirror:
            out.append((self.mirror_name, -self.side, self.when.mirrored(), self.mirror_detail))
        return out

    @classmethod
    def from_dict(cls, d: dict) -> Trigger:
        side = d.get("side", "buy")
        if side not in SIDES:
            raise ValueError(f"side must be 'buy' or 'sell', got {side!r}")
        return cls(Condition.parse(d["when"]), d["name"], SIDES[side], d["style"], d.get("detail"),
                   d.get("mirror", True), d.get("mirror_name"), d.get("mirror_detail"))

    def to_dict(self) -> dict:
        d = {"name": self.name, "when": str(self.when), "side": "buy" if self.side > 0 else "sell",
             "style": self.style}
        if self.detail:
            d["detail"] = self.detail
        if self.mirror:
            d["mirror_name"] = self.mirror_name
            if self.mirror_detail:
                d["mirror_detail"] = self.mirror_detail
        else:
            d["mirror"] = False
        return d


@dataclass(frozen=True)
class Filter:
    when: Condition                    # written for buys; mirrored for sells unless mirror=False
    timeframe: str = "same"            # "same", "next", "next2", or a fixed timeframe like "D"
    mirror: bool = True

    def __post_init__(self):
        if self.timeframe not in RELATIVE_TF and self.timeframe not in TIMEFRAMES:
            raise ValueError(f"Filter timeframe must be one of {', '.join(RELATIVE_TF)} or a timeframe like 'D', "
                             f"got {self.timeframe!r}")
        if self.mirror:
            self.when.mirrored()   # fail when the file is loaded, not later while running

    def resolve(self, tf: str, tfs: Sequence[str]) -> str | None:
        """Which timeframe to check for a signal on `tf`. None if it doesn't exist (e.g. 'next' above W)."""
        if self.timeframe in RELATIVE_TF:
            i = list(tfs).index(tf) + RELATIVE_TF[self.timeframe]
            return tfs[i] if i < len(tfs) else None
        return self.timeframe if self.timeframe in tfs else None

    def for_side(self, side: int) -> Condition:
        return self.when.mirrored() if side < 0 and self.mirror else self.when

    @classmethod
    def from_dict(cls, d: dict) -> Filter:
        return cls(Condition.parse(d["when"]), d.get("timeframe", "same"), d.get("mirror", True))

    def to_dict(self) -> dict:
        d = {"when": str(self.when), "timeframe": self.timeframe}
        if not self.mirror:
            d["mirror"] = False
        return d


@dataclass(frozen=True)
class Strategy:
    id: str
    name: str
    triggers: tuple[Trigger, ...]
    filters: tuple[Filter, ...] = ()
    description: str = ""
    timeframes: tuple[str, ...] | None = None    # None = run on every timeframe
    pairs: tuple[str, ...] | None = None         # None = run on every pair (2026-11-28, Kept #81: finds keep theirs)
    atr_n: int = 14                              # ATR attached to every signal, as a guide to stop size
    exits: dict = field(default_factory=lambda: dict(DEFAULT_EXITS))
    trigger_logic: str = "any"                   # "any": each trigger alone; "all": every trigger, within N candles
    trigger_within: int = 3
    # where and how the finder found it (Kept #81): window start, design/test cutoff, end, stop mode, scores.
    # Information only: the backtest uses it to split results into before / design / test / since found.
    found: dict = field(default_factory=dict, compare=False)
    extra: dict = field(default_factory=dict, compare=False)

    def __post_init__(self):
        if not self.triggers:
            raise ValueError(f"Strategy {self.id!r} has no triggers, so it could never create a signal")
        if self.trigger_logic not in ("any", "all"):
            raise ValueError(f"trigger_logic must be 'any' or 'all', got {self.trigger_logic!r}")
        if not isinstance(self.trigger_within, int) or not 0 <= self.trigger_within <= 50:
            raise ValueError("trigger_within must be a whole number of candles from 0 to 50")
        _check_exits(self.exits)

    # --- files -------------------------------------------------------------------------

    @classmethod
    def from_dict(cls, d: dict) -> Strategy:
        tfs, pairs = d.get("timeframes"), d.get("pairs")
        if pairs is not None and (not isinstance(pairs, (list, tuple)) or not all(isinstance(p, str) for p in pairs)):
            raise ValueError("pairs must be a list of instrument names, e.g. [\"EUR_USD\"]")
        found = d.get("found") or {}
        if not isinstance(found, dict):
            raise ValueError("found must be an object")
        return cls(d["id"], d.get("name", d["id"]), tuple(Trigger.from_dict(t) for t in d["triggers"]),
                   tuple(Filter.from_dict(f) for f in d.get("filters", [])), d.get("description", ""),
                   tuple(tfs) if tfs else None, pairs=tuple(sorted({p.upper() for p in pairs})) if pairs else None,
                   exits={**DEFAULT_EXITS, **d.get("exits", {})},
                   trigger_logic=d.get("trigger_logic", "any"), trigger_within=int(d.get("trigger_within", 3)),
                   found=dict(found))

    def to_dict(self) -> dict:
        d = {"id": self.id, "name": self.name, "description": self.description,
             "triggers": [t.to_dict() for t in self.triggers], "filters": [f.to_dict() for f in self.filters]}
        if self.timeframes:
            d["timeframes"] = list(self.timeframes)
        if self.pairs:
            d["pairs"] = list(self.pairs)
        if self.trigger_logic == "all":
            d["trigger_logic"], d["trigger_within"] = "all", self.trigger_within
        d["exits"] = self.exits          # always written out, even the defaults: clearer, and safer to edit
        if self.found:
            d["found"] = self.found
        return d

    @classmethod
    def load(cls, path: Path | str) -> Strategy:
        with open(path, encoding="utf-8") as f:
            return cls.from_dict(json.load(f))

    # --- running -----------------------------------------------------------------------------

    def _trigger_masks(self, ev: Evaluator) -> list:
        """(signal name, side, style, [(name, condition, detail template)...], candle mask) per way to fire.

        "any": one entry per trigger and mirror. "all": one per side, firing where some trigger fires now
        and every trigger fired within the last `trigger_within` candles."""
        variants = [(t, v) for t in self.triggers for v in t.variants()]
        if self.trigger_logic != "all" or len(self.triggers) == 1:
            return [(name, side, t.style, [(name, cond, tpl)], cond.evaluate(ev).to_numpy(bool))
                    for t, (name, side, cond, tpl) in variants]
        out = []
        for side in (1, -1):
            legs = [next(((n, c, tpl) for n, sd, c, tpl in t.variants() if sd == side), None) for t in self.triggers]
            if any(leg is None for leg in legs):
                continue                            # a trigger with no rule for this side: never all together
            masks = [c.evaluate(ev).to_numpy(bool) for _, c, _ in legs]
            now = np.logical_or.reduce(masks)
            together = np.logical_and.reduce([_recent(m, self.trigger_within) for m in masks])
            out.append((" + ".join(n for n, _, _ in legs), side, self.triggers[0].style, legs, now & together))
        return out

    def run(self, bars: Mapping[str, pd.DataFrame], tf: str, tfs: Sequence[str],
            since: pd.Timestamp | None = None) -> pd.DataFrame:
        """Every signal this strategy creates on one pair's `tf` candles, over the whole history.

        bars: that pair's completed candles for every timeframe (filters may look at others).
        Indexed by candle open time, like detect().
        """
        df = bars.get(tf)
        if df is None or df.empty or (self.timeframes and tf not in self.timeframes):
            return _empty()
        evaluators = {tf: Evaluator(df)}
        close, avg_range = df["close"], atr(df["high"], df["low"], df["close"], self.atr_n)

        parts = []
        for name, side, style, legs, mask in self._trigger_masks(evaluators[tf]):
            if since is not None:
                mask = mask & (df.index >= since)       # live scan: only build signals for recent candles
            if not mask.any():
                continue
            idx = df.index[mask]
            cond, template = legs[0][1], legs[0][2]
            values = [_values(c, evaluators[tf], idx) for _, c, _ in legs]
            left, right = values[0]
            comps = [[{"kind": "trigger", "name": n, "condition": str(c), "timeframe": tf,
                       "left": _num(values[k][0][i]), "right": _num(values[k][1][i]),
                       **({"within": self.trigger_within} if len(legs) > 1 else {})}
                      for k, (n, c, _) in enumerate(legs)] for i in range(len(idx))]
            _attach_patterns(comps, cond, df, idx, side)
            keep = np.ones(len(idx), dtype=bool)

            for flt in self.filters:
                fcond, ftf = flt.for_side(side), flt.resolve(tf, tfs)
                if ftf is None or bars.get(ftf) is None or bars[ftf].empty:
                    passed = np.zeros(len(idx), dtype=bool)          # can't be checked -> no signal
                    fl = fr = np.full(len(idx), np.nan)
                elif ftf == tf:
                    passed = fcond.evaluate(evaluators[tf]).to_numpy()[mask]
                    fl, fr = _values(fcond, evaluators[tf], idx)
                else:
                    fev = evaluators.setdefault(ftf, Evaluator(bars[ftf]))
                    passed, fl, fr = condition_asof(fcond, fev, bars[ftf].index, ftf, bar_close(idx, tf))
                ignored = np.zeros(len(idx), dtype=bool)
                if uses_news(fcond):
                    # No news known (Market Mood Board not running, or before its history): the filter is
                    # ignored rather than blocking, and the signal says so.
                    ignored = ~np.isfinite(np.asarray(fl, dtype=float))
                    passed = np.asarray(passed, dtype=bool) | ignored
                keep &= passed
                for c, p, lv, rv, ig in zip(comps, passed, fl, fr, ignored):
                    c.append({"kind": "filter", "condition": str(fcond), "timeframe": ftf or flt.timeframe,
                              "left": _num(lv), "right": _num(rv), "passed": bool(p),
                              **({"ignored": "no news"} if ig else {})})

            if not keep.any():
                continue
            idx = idx[keep]
            values = [(lv[keep], rv[keep]) for lv, rv in values]
            if len(legs) == 1:
                details = [_detail(template, cond, lv, rv) for lv, rv in zip(*values[0])]
            else:
                details = [f"All within {self.trigger_within} candles: " + "; ".join(
                    _detail(t, c, values[k][0][i], values[k][1][i]) for k, (_, c, t) in enumerate(legs))
                    for i in range(len(idx))]
            parts.append(pd.DataFrame({
                "signal": name, "direction": side, "style": style,
                "detail": details,
                "close": close.loc[idx].to_numpy(), "atr": avg_range.loc[idx].to_numpy(),
                "components": pd.Series([c for c, k in zip(comps, keep) if k], index=idx, dtype=object),
                "strategy": self.id,
            }, index=idx))

        if not parts:
            return _empty()
        out = pd.concat(parts).sort_index(kind="stable")
        out.index.name = "time"
        out["direction"] = out["direction"].astype(int)
        return out


NEWS_INDICATORS = frozenset({"NEWSMOOD", "EVENT", "COT", "RETAIL", "RATEDIFF", "COMMODITY", "NEWSCLUSTERS", "RISKMOOD", "NEWSVOLUME", "CROWD"})   # outside data: ignored when unknown          # registry names, upper case


def uses_news(cond: Condition) -> bool:
    """True when a condition reads news (from Market Mood Board) on either side."""
    return any(str(getattr(r, "name", "")).upper() in NEWS_INDICATORS for r in cond.sides)


# --- exits: where the stop and target go -----------------------------------------------------------

# Each of "stop" and "target" is one of:
#   {"atr": 1.5}                          1.5 ATR from the entry
#   {"pips": 20}                          20 pips from the entry
#   {"indicator": "Bollinger(20,2).lower"} at that series' value on the signal candle (mirrored for sells)
#   {"rr": 2}                             target only: 2x the stop distance (reward:risk 2)
# and optionally "when": a condition (written for buys, mirrored for sells) that closes an open trade at the
# close of the candle where it holds: an exit signal, e.g. "RSI(14) crosses_above 70".
DEFAULT_EXITS = {"stop": {"atr": 1.0}, "target": {"atr": 1.0}}
EXIT_KINDS = {"atr", "pips", "indicator", "rr"}
# How a stop behaves in the rollover/news "spread chaos" window (the add-on's stops.py does the work).
STOP_MODE_NAMES = ("broker", "none", "mid", "close", "guarded", "flat")


def _check_exits(exits: dict) -> None:
    when = exits.get("when")
    if when not in (None, ""):
        if not isinstance(when, str):
            raise ValueError("exits.when must be a condition, e.g. 'RSI(14) crosses_above 70'")
        Condition.parse(when)                      # written for buys; mirrored for sells
    mode = exits.get("stop_mode")
    if mode not in (None, "") and mode not in STOP_MODE_NAMES:
        raise ValueError(f"exits.stop_mode must be one of {STOP_MODE_NAMES}, got {mode!r}")
    for leg in ("stop", "target"):
        spec = exits.get(leg)
        if not isinstance(spec, dict) or len(spec) != 1 or next(iter(spec)) not in EXIT_KINDS:
            raise ValueError(f"exits.{leg} must be one of {{'atr': n}}, {{'pips': n}}, {{'indicator': ref}}"
                             f"{', {rr: n}' if leg == 'target' else ''}; got {spec!r}")
        kind, value = next(iter(spec.items()))
        if kind == "rr" and leg == "stop":
            raise ValueError("exits.stop can't be a reward:risk multiple (it IS the risk)")
        if kind == "indicator":
            Ref.parse(value)
        elif not isinstance(value, (int, float)) or value <= 0:
            raise ValueError(f"exits.{leg}.{kind} must be a positive number")


def exit_masks(strategy: Strategy, candles: pd.DataFrame) -> tuple[np.ndarray, np.ndarray] | None:
    """Exit signals: (for buys, for sells) True on candles where the strategy's `exits.when` holds (the buy
    version, and its mirror for sells). A trade still open then is closed at that candle's close.
    None when the strategy has no exit condition."""
    when = strategy.exits.get("when")
    if not when:
        return None
    cond = Condition.parse(when)
    ev = Evaluator(candles)
    buy = cond.evaluate(ev).reindex(candles.index, fill_value=False).to_numpy(bool)
    sell = cond.mirrored().evaluate(ev).reindex(candles.index, fill_value=False).to_numpy(bool)
    return buy, sell


def exit_levels(strategy: Strategy, signals: pd.DataFrame, candles: pd.DataFrame, pair: str) -> pd.DataFrame:
    """Add `stop` and `target` prices to one pair's signals (one timeframe), from the strategy's exits."""
    from marketstrategyboard.engine.signals import pip_size

    if signals.empty:
        return signals.assign(stop=pd.Series(dtype=float), target=pd.Series(dtype=float))
    entry = signals["close"].to_numpy(float)
    side = signals["direction"].to_numpy(float)
    ev = Evaluator(candles)

    def level(spec, stop_dist=None):
        kind, value = next(iter(spec.items()))
        if kind == "atr":
            return value * signals["atr"].to_numpy(float)
        if kind == "pips":
            return np.full(len(entry), value * pip_size(pair))
        if kind == "rr":
            return value * stop_dist
        ref = Ref.parse(value)                   # an indicator level: the buy version, mirrored for sells
        buy = ev(ref).reindex(signals.index).to_numpy(float)
        sell = ev(ref.mirrored()).reindex(signals.index).to_numpy(float)
        # Signed: the stop lands exactly ON the indicator's level. If that's on the wrong side of the entry
        # (e.g. price already below the lower band), the trade plan says so rather than hiding it.
        return side * (entry - np.where(side > 0, buy, sell))

    stop_dist = level(strategy.exits["stop"])
    target_dist = level(strategy.exits["target"], stop_dist)
    return signals.assign(stop=entry - side * stop_dist, target=entry + side * target_dist)


# --- helpers ----------------------------------------------------------------------------------

def _quality(d: dict, df: pd.DataFrame) -> dict:
    from marketstrategyboard.engine.patterns import quality
    return _jsonable(quality(d, df))


def _jsonable(x):
    if isinstance(x, dict):
        return {k: _jsonable(v) for k, v in x.items()}
    if isinstance(x, (float, np.floating)):
        return None if not np.isfinite(x) else round(float(x), 4)
    if isinstance(x, np.integer):
        return int(x)
    return x


def _recent(mask: np.ndarray, within: int) -> np.ndarray:
    """True where `mask` was True on this candle or any of the `within` candles before it."""
    if within <= 0:
        return mask
    c = np.concatenate([[0], np.cumsum(mask.astype(np.int64))])
    i = np.arange(len(mask))
    return (c[i + 1] - c[np.maximum(i - within, 0)]) > 0


def _attach_patterns(comps: list, cond: Condition, df: pd.DataFrame, idx: pd.DatetimeIndex, side: int) -> None:
    """If the trigger is a chart pattern, add the pattern that fired on each candle (its name, quality
    metrics and target) to the trigger's component, so the signal can say what it looked like."""
    spec = cond.left.indicator
    if spec is None or spec.draw is None or len(idx) == 0:
        return
    by_candle = {}
    for d in spec.draw(df, *cond.left.params):          # the search is memoised: no second run
        if d.get("side") == side:
            by_candle.setdefault(pd.Timestamp(d["fired"]), d)
    for c, t in zip(comps, idx):
        d = by_candle.get(t)
        if d is not None:
            c[0]["pattern"] = {"name": d["name"], "metrics": d.get("metrics", {}), "target": d.get("target"),
                               "quality": _quality(d, df)}

def _style(strategy: Strategy, name: str) -> str:
    return next(t.style for t in strategy.triggers if name in (t.name, t.mirror_name))


def _values(cond: Condition, ev: Evaluator, idx: pd.DatetimeIndex) -> tuple[np.ndarray, np.ndarray]:
    """The two things a condition compared, at the given candles (right = NaN for rising/falling)."""
    left = ev(cond.left).reindex(idx).to_numpy(dtype=float)
    if cond.right is None:
        right = np.full(len(idx), np.nan)
    elif isinstance(cond.right, (int, float)):
        right = np.full(len(idx), float(cond.right))
    else:
        right = ev(cond.right).reindex(idx).to_numpy(dtype=float)
    return left, right


def condition_asof(cond: Condition, ev: Evaluator, index: pd.DatetimeIndex, tf: str, at: pd.DatetimeIndex):
    """Check a condition on another timeframe, using the latest bar that had CLOSED by each time in `at`."""
    closes = bar_close(index, tf)
    passed = gap_asof(cond.evaluate(ev).astype(float), closes, at)
    left = gap_asof(ev(cond.left), closes, at)
    if isinstance(cond.right, (int, float)):
        right = np.full(len(at), float(cond.right))
    elif cond.right is None:
        right = np.full(len(at), np.nan)
    else:
        right = gap_asof(ev(cond.right), closes, at)
    return passed == 1.0, left, right   # NaN (no closed bar yet) -> not passed


def _detail(template: str | None, cond: Condition, left: float, right: float) -> str:
    if template:
        return template.format(value=left, right=right)
    shown = f"{left:.5g}" if not math.isnan(left) else "n/a"
    return f"{cond.describe()} ({cond.left} = {shown})"


def _num(x) -> float | None:
    x = float(x)
    return None if math.isnan(x) or math.isinf(x) else round(x, 6)


def _empty() -> pd.DataFrame:
    return pd.DataFrame(columns=COLUMNS, index=pd.DatetimeIndex([], tz="UTC", name="time"))


# --- built-in strategies -----------------------------------------------------------------------

# The built-in strategies the live scan runs (and logs) by default.
LIVE = ("core", "patterns")


def live_strategies() -> list[Strategy]:
    return [builtin(s) for s in LIVE]


@lru_cache(maxsize=None)
def builtin(strategy_id: str) -> Strategy:
    """A strategy shipped with MarketStrategyBoard (marketstrategyboard/strategies/<id>.json). Loaded once.

    Ids are plain names only (letters, digits, - and _), so a request can't reach other files.
    """
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", strategy_id):
        raise FileNotFoundError(f"Not a strategy id: {strategy_id!r}")
    return Strategy.load(STRATEGY_DIR / f"{strategy_id}.json")
