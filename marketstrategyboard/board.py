"""Glue between the data cache and the engine: load candles, build timeframes, compute results.

The engine stays pure (no files, no network); this module does the loading.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from marketstrategyboard.data import CandleCache
from marketstrategyboard.engine.resample import bar_close, complete_bars, resample
from marketstrategyboard.engine.signals import gap_asof, pip_size, strength_gap
from marketstrategyboard.engine.strategy import Strategy, exit_levels, live_strategies
from marketstrategyboard.engine.strength import Method, currency_strength, pair_scores
from marketstrategyboard.markets import PAIRS, TIMEFRAMES, base_of, instruments, timeframes_from


def load_all(cache: CandleCache, pairs=None) -> dict[str, pd.DataFrame]:
    """Every instrument's cached candles (the 28 pairs plus any extras that have a cache file)."""
    out = {p: cache.load(p) for p in (pairs if pairs is not None else instruments(None) + _cached_extras(cache))}
    return {p: df for p, df in out.items() if not df.empty}


def _cached_extras(cache: CandleCache) -> tuple[str, ...]:
    """Extras (indices, metals) whose cache file exists: settings decide what's downloaded, this loads what's there."""
    from marketstrategyboard.markets import EXTRAS
    return tuple(s for s in EXTRAS if (cache.folder / f"{s}.parquet").exists())


def strength_by_timeframe(base_candles: dict[str, pd.DataFrame], base: str = "15m",
                          method: Method = "rsi", n: int = 14) -> dict[str, pd.DataFrame]:
    """Currency strength history for every dashboard timeframe."""
    result = {}
    for tf in timeframes_from(base):
        candles = {p: resample(df, tf, base) for p, df in base_candles.items() if p in PAIRS}   # currencies only
        result[tf] = currency_strength(pair_scores(candles, method, n))
    return result


def strength_snapshot(by_tf: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Latest strength: currencies x timeframes (the heatmap)."""
    return pd.DataFrame({tf: s.iloc[-1] for tf, s in by_tf.items()})


SIGNAL_COLUMNS = ["strategy", "pair", "timeframe", "signal", "direction", "style", "detail", "close", "atr", "atr_pips",
                  "gap", "gap_htf", "agree", "agree_htf", "score", "verdict", "components", "stop", "target"]


# A live scan only needs the newest candles, but indicators need warm-up and patterns need room to form.
# 2,500 candles is plenty for both: even a 200-period EMA has converged to within ~1e-11 by then, and
# the widest patterns span ~225 candles. tests/test_signals.py proves the window changes nothing.
LIVE_HISTORY = 2500


def _live_window(df: pd.DataFrame, recent_bars: int | None) -> pd.DataFrame:
    return df if recent_bars is None else df.iloc[-(recent_bars + LIVE_HISTORY):]


def by_base(candles: dict[str, pd.DataFrame], base: str) -> dict[str, dict[str, pd.DataFrame]]:
    """Instruments grouped by base timeframe: the board's (15m) and the shares' daily one (Kept #153)."""
    out: dict[str, dict[str, pd.DataFrame]] = {}
    for p, df in candles.items():
        out.setdefault(base_of(p, base), {})[p] = df
    return out


def group_fingerprint(candles: dict[str, pd.DataFrame], columns: tuple[str, ...] | None = None,
                      extra=None) -> str | None:
    """A hash that changes whenever any instrument's candles change (every row and column, or just `columns`), or
    `extra` does. None when it can't be worked out; then nothing is reused."""
    import hashlib
    h = hashlib.blake2b(digest_size=16)
    try:
        for p in sorted(candles):
            df = candles[p]
            if columns is not None:
                df = df[[c for c in columns if c in df.columns]]
            h.update(f"{p}|{df.shape}|{','.join(map(str, df.columns))}".encode())
            h.update(pd.util.hash_pandas_object(df, index=True).to_numpy().tobytes())
        if extra is not None:
            h.update(repr(extra).encode())
    except Exception:
        return None
    return h.hexdigest()


def scan_all(base_candles: dict[str, pd.DataFrame], base: str = "15m", method: Method = "rsi",
             recent_bars: int | None = 1, strategies: list[Strategy] | None = None,
             keep: dict | None = None) -> pd.DataFrame:
    """scan() each group of instruments on its own base (shares: D and W only), ranked together.

    keep: a dict in which each group on ANOTHER base than the board's (the shares) keeps its scan with a fingerprint
    of its candles and the strategies, reused while both are unchanged. Kept #256 (2026-12-01): the shares' daily bars
    change about once a day, but all 98 were scanned in full at every 15-minute refresh (~7 s)."""
    strategies = strategies if strategies is not None else live_strategies()
    parts = []
    for b, c in by_base(base_candles, base).items():
        if keep is None or b == base:
            parts.append(scan(c, b, method, recent_bars, strategies))
            continue
        fp = group_fingerprint(c, extra=[s.to_dict() for s in strategies])
        hit = keep.get((b, method, recent_bars))
        if fp is None or hit is None or hit[0] != fp:
            hit = (fp, scan(c, b, method, recent_bars, strategies))
            if fp is not None:
                keep[(b, method, recent_bars)] = hit
        parts.append(hit[1])
    parts = [x for x in parts if not x.empty]
    if not parts:
        return pd.DataFrame(columns=SIGNAL_COLUMNS)
    return pd.concat(parts).sort_values("score", ascending=False)


def scan(base_candles: dict[str, pd.DataFrame], base: str = "15m", method: Method = "rsi",
         recent_bars: int | None = 1, strategies: list[Strategy] | None = None) -> pd.DataFrame:
    """Run strategies on every pair and timeframe, and check each signal against currency strength.

    strategies: which strategies to run (default: the built-in live ones, `core` and `patterns`).

    recent_bars: only keep signals on the last N completed bars of each timeframe
                 (None = the whole history, e.g. for research and backtests).
    Ranked by `score`: how strongly currency strength backs the signal's direction
    on its own timeframe plus the next timeframe up.
    """
    if not base_candles:
        return pd.DataFrame(columns=SIGNAL_COLUMNS)
    strategies = strategies if strategies is not None else live_strategies()
    step = pd.Timedelta(minutes=TIMEFRAMES[base])
    data_until = max(df.index[-1] for df in base_candles.values()) + step
    tfs = timeframes_from(base)

    bars = {tf: {p: _live_window(complete_bars(resample(df, tf, base), tf, data_until), recent_bars)
                 for p, df in base_candles.items()}
            for tf in tfs}
    strength = {tf: currency_strength(pair_scores(bars[tf], method)) for tf in tfs}

    found = []
    for i, tf in enumerate(tfs):
        higher = tfs[i + 1] if i + 1 < len(tfs) else None
        for pair, df in bars[tf].items():
            if df.empty:
                continue
            pair_bars = {t: bars[t][pair] for t in tfs}
            since = df.index[-min(recent_bars, len(df))] if recent_bars is not None else None
            here = [s for s in strategies if not s.pairs or pair in s.pairs]     # a find keeps to its pairs (#81)
            if not here:
                continue
            ev = pd.concat([exit_levels(s, s.run(pair_bars, tf, tfs, since), df, pair) for s in here])
            if ev.empty:
                continue
            ev = ev.copy()
            ev["pair"], ev["timeframe"], ev["htf"] = pair, tf, higher
            ev["atr_pips"] = ev["atr"] / pip_size(pair)
            ev["gap"] = strength_gap(strength[tf], pair).reindex(ev.index).to_numpy()
            if higher:
                hs = strength[higher]
                ev["gap_htf"] = gap_asof(strength_gap(hs, pair), bar_close(hs.index, higher),
                                         bar_close(ev.index, tf))
            else:
                ev["gap_htf"] = np.nan
            ev["agree"] = np.sign(ev["gap"]) == ev["direction"]
            ev["agree_htf"] = np.sign(ev["gap_htf"]) == ev["direction"]
            found.append(ev)

    if not found:
        return pd.DataFrame(columns=SIGNAL_COLUMNS)
    out = pd.concat(found)
    out["components"] = _with_filters(out, method)
    _add_percentiles(out, bars)
    out["score"], out["verdict"] = judge(out["components"])
    return out[SIGNAL_COLUMNS].sort_values("score", ascending=False)


def _with_filters(ev: pd.DataFrame, method: str) -> list[list[dict]]:
    """Each signal's components plus the currency-strength checks made on it, as filters.

    `passed` = strength points the signal's way on that timeframe. For a REVERSAL signal the check on
    its own timeframe is shown but not counted (`counts: False`): reversals fire after a move against
    them, so their own timeframe's strength is against them by design. The higher timeframe decides.
    """
    out = []
    for comps, tf, gap, higher, htf, agree, agree_htf, style in zip(
            ev["components"], ev["timeframe"], ev["gap"], ev["htf"], ev["gap_htf"], ev["agree"], ev["agree_htf"],
            ev["style"]):
        comps = list(comps)
        checks = [(tf, gap, agree, style != "reversal")]
        if higher is not None and not pd.isna(htf):
            checks.append((higher, htf, agree_htf, True))
        for check_tf, value, passed, counts in checks:
            if pd.isna(value):          # no currency strength (an index, metal or share; or too early): not a check
                continue
            c = {"kind": "filter", "name": "currency strength", "method": method, "timeframe": check_tf,
                 "value": None if pd.isna(value) else round(float(value), 2), "passed": bool(passed)}
            if not counts:
                c["counts"] = False
                c["note"] = "a reversal fights its own timeframe's strength by design: shown, not counted"
            comps.append(c)
        out.append(comps)
    return out


VERDICTS = ("filters agree", "mixed", "filters against", "no filters")


def judge(components) -> tuple[pd.Series, pd.Series]:
    """Score and label each signal by its filters: the strategy's own filters and the currency-strength
    checks alike (nothing forex-specific). Score = % of counted filters that passed (0-100).

    filters agree: all passed · mixed: at least half · filters against: fewer than half · no filters.
    """
    scores, verdicts = [], []
    for comps in components:
        counted = [c for c in comps if c.get("kind") == "filter" and c.get("counts", True)]
        n, p = len(counted), sum(bool(c.get("passed")) for c in counted)
        scores.append(100.0 * p / n if n else 0.0)
        verdicts.append("no filters" if n == 0 else "filters agree" if p == n else
                        "mixed" if 2 * p >= n else "filters against")
    index = components.index if isinstance(components, pd.Series) else None
    return pd.Series(scores, index=index), pd.Series(verdicts, index=index)


def forming_now(base_candles: dict[str, pd.DataFrame], base: str = "15m", keep: dict | None = None) -> list[dict]:
    """Patterns whose shape is known but not yet confirmed, on every pair and timeframe, right now.
    Uses the same live window as the live scan, so the pattern searches are already memoised.

    keep: as scan_all's (Kept #256): a group on another base (the shares) keeps its list while its prices are
    unchanged. Callers get copies of the items."""
    out = []
    for b, group in by_base(base_candles, base).items():         # shares on their daily base
        if keep is None or b == base:
            out.extend(_forming_group(group, b))
            continue
        fp = group_fingerprint(group, columns=("open", "high", "low", "close"))
        hit = keep.get(b)
        if fp is None or hit is None or hit[0] != fp:
            hit = (fp, _forming_group(group, b))
            if fp is not None:
                keep[b] = hit
        out.extend(dict(it) for it in hit[1])
    return out


def _forming_group(group: dict[str, pd.DataFrame], b: str) -> list[dict]:
    from marketstrategyboard.engine.patterns import forming
    out = []
    step = pd.Timedelta(minutes=TIMEFRAMES[b])
    data_until = max(df.index[-1] for df in group.values()) + step
    for tf in timeframes_from(b):
        for pair, df in group.items():
            bars = _live_window(complete_bars(resample(df, tf, b), tf, data_until), 1)
            if len(bars) < 20:
                continue
            for item in forming(bars["high"], bars["low"], bars["close"]):
                out.append({**item, "pair": pair, "timeframe": tf})
    return out


def _add_percentiles(signals: pd.DataFrame, bars: dict) -> None:
    """Rank each pattern signal's metrics against every pattern of the SAME TYPE on the SAME TIMEFRAME
    across all pairs (Edward, 2026-11-23): "this head and shoulders is taller than 82% of 4h ones".
    Adds pattern["percentiles"] = {metric: 0-100}. Uses the pattern searches the scan already ran."""
    from marketstrategyboard.engine.conditions import Condition
    cache: dict = {}
    for comps, tf in zip(signals["components"], signals["timeframe"]):
        trig = comps[0] if comps else {}
        pat = trig.get("pattern")
        if not pat or not trig.get("condition"):
            continue
        ref = Condition.parse(trig["condition"]).left
        spec = ref.indicator
        family = pat["name"].replace("Bullish ", "").replace("Bearish ", "").replace(" breakout up", "") \
            .replace(" breakout down", "")
        key = (spec.name, ref.params, tf)
        if key not in cache:
            values: dict = {}
            for df in bars.get(tf, {}).values():
                if df is None or len(df) < 20:
                    continue
                for d in spec.draw(df, *ref.params):
                    fam = d["name"].replace("Bullish ", "").replace("Bearish ", "").replace(" breakout up", "") \
                        .replace(" breakout down", "")
                    for k, v in d.get("metrics", {}).items():
                        if isinstance(v, (int, float)) and not isinstance(v, bool):
                            values.setdefault((fam, k), []).append(float(v))
            cache[key] = {k: np.sort(np.asarray(v)) for k, v in values.items()}
        dist = cache[key]
        pct = {}
        for k, v in pat.get("metrics", {}).items():
            arr = dist.get((family, k))
            if arr is None or len(arr) < 10 or not isinstance(v, (int, float)):
                continue
            below = np.searchsorted(arr, v, side="left")
            equal = np.searchsorted(arr, v, side="right") - below
            pct[k] = round(100.0 * (below + 0.5 * equal) / len(arr), 1)
        if pct:
            pat["percentiles"] = pct
            pat["percentile_of"] = f"{family} on {tf}, all pairs"
