"""Command line: `python -m fxboard <command>`.

    python -m fxboard update            download missing candles for all 28 pairs
    python -m fxboard update EURUSD     ...or just some pairs
    python -m fxboard show EURUSD       print the latest stored candles
    python -m fxboard strength          currency strength heatmap (--method rsi|stoch)
    python -m fxboard info              show settings (token hidden) and cache status
"""

from __future__ import annotations

import argparse
import sys
import time

from fxboard.config import load_settings
from fxboard.data import make_cache, make_source
from fxboard.markets import PAIRS


def _fmt(ts) -> str:
    return ts.strftime("%Y-%m-%d %H:%M") if ts is not None else "-"


def cmd_update(args, settings) -> int:
    source, cache = make_source(settings), make_cache(settings)
    pairs = [p.upper() for p in args.pairs] or list(PAIRS)
    print(f"Updating {len(pairs)} pair(s) from {source.name} ({settings.base_timeframe}) into {cache.folder}")
    t0 = time.perf_counter()

    def report(r):
        status = f"ERROR: {r.error}" if r.error else f"+{r.added:>6} new   {r.total:>7} total   up to {_fmt(r.last)} UTC"
        print(f"  {r.pair}  {status}", flush=True)

    results = cache.update_all(source, settings.history_days, pairs, on_result=report)
    failed = [r for r in results if r.error]
    print(f"Done in {time.perf_counter() - t0:.1f}s. {sum(r.added for r in results)} new candles, "
          f"{len(failed)} failed.")
    return 1 if failed else 0


def cmd_show(args, settings) -> int:
    df = make_cache(settings).load(args.pair.upper())
    if df.empty:
        print(f"No cached candles for {args.pair.upper()}. Run: python -m fxboard update {args.pair.upper()}")
        return 1
    print(df.tail(args.n).to_string())
    print(f"({len(df)} candles from {_fmt(df.index[0])} to {_fmt(df.index[-1])} UTC)")
    return 0


def cmd_strength(args, settings) -> int:
    from fxboard.board import load_all, strength_by_timeframe, strength_snapshot

    candles = load_all(make_cache(settings))
    if not candles:
        print("No cached candles yet. Run: python -m fxboard update")
        return 1
    snap = strength_snapshot(strength_by_timeframe(candles, settings.base_timeframe, args.method))
    snap = snap.sort_values(snap.columns[0], ascending=False)
    latest = max(df.index[-1] for df in candles.values())
    print(f"Currency strength ({args.method.upper()}, -100 weak .. +100 strong) as of {_fmt(latest)} UTC")
    print("Sorted by the shortest timeframe. The last bar of each timeframe may still be forming.\n")
    print("       " + "".join(f"{tf:>7}" for tf in snap.columns))
    for cur, row in snap.iterrows():
        print(f"  {cur}  " + "".join(f"{v:>+7.0f}" for v in row))
    return 0


def cmd_info(args, settings) -> int:
    print(repr(settings))
    cache = make_cache(settings)
    files = sorted(cache.folder.glob("*.parquet")) if cache.folder.exists() else []
    size = sum(f.stat().st_size for f in files) / 1e6
    print(f"Cache: {cache.folder}  ({len(files)}/{len(PAIRS)} pairs, {size:.1f} MB)")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="fxboard", description="FXBoard command line")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("update", help="download missing candles")
    p.add_argument("pairs", nargs="*", help="pairs to update (default: all 28)")
    p = sub.add_parser("show", help="print the latest stored candles for a pair")
    p.add_argument("pair")
    p.add_argument("-n", type=int, default=10, help="how many candles (default 10)")
    p = sub.add_parser("strength", help="currency strength heatmap (all timeframes)")
    p.add_argument("--method", choices=["rsi", "stoch"], default="rsi")
    sub.add_parser("info", help="settings and cache status")
    args = parser.parse_args(argv)

    try:
        settings = load_settings()
    except ValueError as e:
        print(f"Settings problem: {e}", file=sys.stderr)
        return 2
    commands = {"update": cmd_update, "show": cmd_show, "strength": cmd_strength, "info": cmd_info}
    return commands[args.command](args, settings)


if __name__ == "__main__":
    sys.exit(main())
