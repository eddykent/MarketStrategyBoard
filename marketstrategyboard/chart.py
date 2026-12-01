"""Chart data for one pair and timeframe: candles, the series a signal's conditions use, and signal markers.

The chart draws what a signal is made of. Give it condition strings (straight from a signal's
`components`) and it works out which series to draw and where:
  * price-like series (EMA, Bollinger bands, raw high/low) go over the candles
  * everything else (RSI, CCI, MACD...) gets its own panel underneath, one per indicator
  * numeric levels in the conditions (30, 70, -100...) are drawn as lines on their panel
Any indicator in the registry can be charted this way, with no chart code of its own.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from marketstrategyboard.engine.conditions import Condition
from marketstrategyboard.engine.registry import Evaluator, Ref
from marketstrategyboard.engine.resample import bar_close, complete_bars, resample
from marketstrategyboard.engine.signals import gap_asof, strength_gap
from marketstrategyboard.engine.strategy import Filter, Strategy, condition_asof
from marketstrategyboard.markets import TIMEFRAMES, timeframes_from

PRICE_PANEL = "price"


def panel_of(ref: Ref) -> str:
    """Which panel a series belongs on: over the candles, or its indicator's own panel."""
    if ref.kind == "price":
        return PRICE_PANEL
    spec = ref.indicator
    return f"{spec.name}({','.join(_fmt(p) for p in ref.params)})"


def chart_data(base_candles: pd.DataFrame, pair: str, tf: str, base: str = "15m", bars: int = 300,
               end: pd.Timestamp | None = None, conditions: list[str] | tuple = (),
               strategies: list[Strategy] | tuple = (), side: int | None = None,
               filter_strategy: Strategy | None = None, strength: dict[str, pd.DataFrame] | None = None,
               method: str = "rsi", refs: list[str] | tuple = (), zones: list[str] | tuple = (),
               focus: pd.Timestamp | None = None, pattern_order: int | None = None) -> dict:
    """Everything the dashboard needs to draw one chart.

    end: the last candle to show (open time); None = the latest. The window is the `bars`
         completed candles up to it. Indicators are computed on the full history first, so
         the first candles on screen already have proper values.
    refs: extra series to draw by reference, e.g. "EMA(50)", "RSI(14)" (no levels).
    pattern_order: for the patterns in `refs` (the pair chart), how many candles each side a swing needs (their
         'order'): bigger = patterns spanning more candles (Kept #90). Patterns a signal's conditions use keep theirs.
    focus: a signal's candle (open time). Patterns that come from `conditions` are then limited to the
         one that fired on that candle, so a signal's chart shows only its own pattern.
    zones: filter regions to shade, as "condition" or "condition @ timeframe" (e.g. "close above EMA(200) @ D");
         the timeframe can also be same/next/next2. Evaluated as written (not mirrored).
    side, filter_strategy, strength: when given, `filters` says for every candle on screen
         whether each filter would have passed for that side (+1 buy, -1 sell): currency
         strength on this timeframe and the next one up, then the strategy's own filters.
    """
    tfs = timeframes_from(base)
    if tf not in tfs:
        raise ValueError(f"Timeframe {tf!r} isn't available; use one of {', '.join(tfs)}")
    step = pd.Timedelta(minutes=TIMEFRAMES[base])
    until = base_candles.index[-1] + step
    all_bars = {t: complete_bars(resample(base_candles, t, base), t, until) for t in tfs}
    df = all_bars[tf]
    if df.empty:
        return {"pair": pair, "timeframe": tf, "candles": _columns(df), "panels": [], "series": [], "signals": [],
                "filters": [], "patterns": [], "zones": []}

    stop = df.index.searchsorted(end, side="right") if end is not None else len(df)
    window = df.iloc[max(0, stop - bars):stop]

    # The series and levels the conditions use, grouped into panels.
    parsed = [Condition.parse(c) for c in dict.fromkeys(conditions)]
    refs_by_name: dict[str, Ref] = {}
    emphasis: set[str] = set()                  # the series a condition actually uses: drawn bold
    levels: dict[str, set[float]] = {}
    for cond in parsed:
        for r in cond.sides:
            if r.indicator is None:
                continue                         # open/high/low/close: the candles already show them
            r = Ref(r.name, r.params, r.output)  # draw the series itself; [1] shifts are the same line
            emphasis.add(str(r))
            for out in r.indicator.outputs:      # every line of the indicator, for context
                other = Ref(r.name, r.params, out)
                refs_by_name.setdefault(str(other), other)
        for x in cond.levels:                    # one level, or both bounds of a 'between'
            levels.setdefault(panel_of(cond.left), set()).add(x)

    chosen = set()                               # asked for directly (pair chart), not by a condition
    for text in refs:
        r = Ref.parse(text)
        if r.indicator is not None:
            spec = r.indicator
            if pattern_order and spec.draw is not None and "order" in spec.params:
                i = list(spec.params).index("order")
                r = Ref(r.name, r.params[:i] + (int(pattern_order),) + r.params[i + 1:], r.output)
            r = Ref(r.name, r.params, r.output)
            refs_by_name.setdefault(str(r), r)
            emphasis.add(str(r))
            chosen.add(str(r))                 # chosen by the user: drawn normally, not faded

    # Patterns are drawn as shapes over the candles, not as a series in a panel.
    drawings = []
    for text in list(refs_by_name):
        spec = refs_by_name[text].indicator
        drawer = spec.draw or spec.overlay              # overlays (divergences) are drawn the same way
        if drawer is not None:
            found = drawer(df, *refs_by_name[text].params)
            lo, hi = window.index[0], window.index[-1]
            if focus is not None and text not in chosen:
                if spec.overlay is not None and "keep" in spec.params:
                    # a divergence held on for `keep` candles: the signal can come up to keep - 1 candles later
                    keep = int(refs_by_name[text].params[list(spec.params).index("keep")])
                    at = df.index.searchsorted(focus)
                    first = df.index[max(0, at - keep + 1)]
                    found = [d for d in found if first <= pd.Timestamp(d["fired"]) <= focus]
                else:
                    found = [d for d in found if pd.Timestamp(d["fired"]) == focus]   # only the signal's own pattern
            drawings += [d for d in found if lo <= pd.Timestamp(d["points"][0][0]) and pd.Timestamp(d["fired"]) <= hi]
            del refs_by_name[text]
            context = getattr(drawer, "context", None)  # e.g. a divergence: also show its oscillator's panel
            if context is not None:
                osc = Ref.parse(context(*Ref.parse(text).params))
                emphasis.add(str(osc))
                for out in osc.indicator.outputs:
                    other = Ref(osc.name, osc.params, out)
                    refs_by_name.setdefault(str(other), other)
    drawings = list({(d["name"], d["fired"]): d for d in drawings}.values())   # .top and .bottom: one each

    ev = Evaluator(df)
    series = []
    for text, ref in refs_by_name.items():
        values = ev(ref).reindex(window.index)
        series.append({"ref": text, "panel": panel_of(ref), "kind": ref.kind, "emphasis": text in emphasis,
                       "values": [_num(v) for v in values]})

    panels = [PRICE_PANEL] + sorted({s["panel"] for s in series} - {PRICE_PANEL})
    panel_info = []
    for p in panels:
        spec = None if p == PRICE_PANEL else next(r for r in refs_by_name.values() if panel_of(r) == p).indicator
        lv = levels.get(p, set())
        if p != PRICE_PANEL and spec.centre is not None and lv:
            lv = lv | {float(spec.centre)}       # the centre line helps read an oscillator
        panel_info.append({"id": p, "levels": sorted(lv) if p != PRICE_PANEL else [],
                           "bounds": list(spec.bounds) if spec is not None and spec.bounds else None})

    signals = []
    for strat in strategies:
        found = strat.run(all_bars, tf, tfs)
        found = found[(found.index >= window.index[0]) & (found.index <= window.index[-1])]
        for t, s in found.iterrows():
            signals.append({"time": t.isoformat(), "strategy": s.strategy, "signal": s.signal,
                            "side": "BUY" if s.direction > 0 else "SELL", "detail": s.detail,
                            "price": _num(window.at[t, "low"] if s.direction > 0 else window.at[t, "high"])})

    filters = filter_rows(all_bars, tf, tfs, window.index, pair, side, filter_strategy, strength, method) \
        if side in (1, -1) else []

    zone_filters = [_zone(z) for z in dict.fromkeys(zones)]
    zone_list = _check(all_bars, tf, tfs, window.index, bar_close(window.index, tf), zone_filters, 1) if zone_filters else []

    return {"pair": pair, "timeframe": tf, "step_minutes": TIMEFRAMES[tf],
            "candles": _columns(window), "panels": panel_info, "series": series, "signals": signals,
            "filters": filters, "patterns": drawings, "zones": zone_list}


def _zone(text: str) -> Filter:
    cond, _, timeframe = text.partition("@")
    return Filter(Condition.parse(cond.strip()), timeframe.strip() or "same", mirror=False)


def _check(all_bars, tf, tfs, index, at, filters, side) -> list[dict]:
    """For each filter: did it hold on each candle in `index` (for `side`)? Other timeframes as-of."""
    rows = []
    for flt in filters:
        cond, ftf = flt.for_side(side), flt.resolve(tf, tfs)
        if ftf is None or all_bars.get(ftf) is None or all_bars[ftf].empty:
            passed = [False] * len(index)
        elif ftf == tf:
            passed = cond.evaluate(Evaluator(all_bars[tf])).reindex(index, fill_value=False).tolist()
        else:
            passed = condition_asof(cond, Evaluator(all_bars[ftf]), all_bars[ftf].index, ftf, at)[0].tolist()
        rows.append({"label": cond.describe(), "timeframe": ftf or flt.timeframe, "passed": passed})
    return rows


def filter_rows(all_bars: dict[str, pd.DataFrame], tf: str, tfs: list[str], index: pd.DatetimeIndex, pair: str,
                side: int, strategy: Strategy | None, strength: dict[str, pd.DataFrame] | None,
                method: str = "rsi") -> list[dict]:
    """For each candle in `index`: would each filter have passed for a signal on this side?

    Each row: {label, timeframe, passed: [True/False/None per candle]} (None = not enough data).
    Other timeframes use only bars that had closed by each candle's close, as the engine does.
    """
    at = bar_close(index, tf)
    rows = []
    if strength:
        i = tfs.index(tf)
        for check_tf in tfs[i:i + 2]:
            hist = strength.get(check_tf)
            if hist is None or hist.empty:
                continue
            gap = strength_gap(hist, pair)
            values = gap.reindex(index).to_numpy(dtype=float) if check_tf == tf else \
                gap_asof(gap, bar_close(hist.index, check_tf), at)
            rows.append({"label": f"Currency strength agrees ({method.upper()})", "timeframe": check_tf,
                         "passed": [None if np.isnan(v) or v == 0 else bool(np.sign(v) == side) for v in values]})
    return rows + _check(all_bars, tf, tfs, index, at, strategy.filters if strategy else (), side)


def _columns(df: pd.DataFrame) -> dict:
    """Column-wise candles: much smaller JSON than one object per candle."""
    out = {"time": [t.isoformat() for t in df.index],
           **{c: [_num(v) for v in df[c]] for c in ("open", "high", "low", "close")}}
    # BID and ASK candles too, where the source has them, for the chart's Mid / Bid / Ask switch (Kept #203)
    for side in ("bid", "ask"):
        cols = [f"{side}_{c}" for c in ("open", "high", "low", "close")]
        if all(c in df for c in cols) and df[cols].notna().any().all():
            out[side] = {c: [_num(v) for v in df[f"{side}_{c}"]] for c in ("open", "high", "low", "close")}
    return out


def _num(x) -> float | None:
    x = float(x)
    return None if math.isnan(x) or math.isinf(x) else round(x, 6)


def _fmt(x) -> str:
    return str(int(x)) if float(x).is_integer() else str(x)
