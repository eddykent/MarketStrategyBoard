"""Command line: `python -m forexstrategyboard <command>`.

    python -m forexstrategyboard update            download missing candles for all 28 pairs
    python -m forexstrategyboard update EURUSD     ...or just some pairs
    python -m forexstrategyboard show EURUSD       print the latest stored candles
    python -m forexstrategyboard strength          currency strength heatmap (--method rsi|stoch)
    python -m forexstrategyboard signals           latest signals ranked by strength (--bars N, --agree)
    python -m forexstrategyboard serve             run the local API for the dashboard (http://127.0.0.1:8000)
    python -m forexstrategyboard log [EURUSD]      the signal log, newest first (written while serve runs)
    python -m forexstrategyboard info             show settings (token hidden) and cache status
"""

from __future__ import annotations

import argparse
import sys
import time

from forexstrategyboard.config import load_settings
from forexstrategyboard.data import make_cache, make_source
from forexstrategyboard.markets import PAIRS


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
        print(f"No cached candles for {args.pair.upper()}. Run: python -m forexstrategyboard update {args.pair.upper()}")
        return 1
    print(df.tail(args.n).to_string())
    print(f"({len(df)} candles from {_fmt(df.index[0])} to {_fmt(df.index[-1])} UTC)")
    return 0


def cmd_strength(args, settings) -> int:
    from forexstrategyboard.board import load_all, strength_by_timeframe, strength_snapshot

    candles = load_all(make_cache(settings))
    if not candles:
        print("No cached candles yet. Run: python -m forexstrategyboard update")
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


def cmd_signals(args, settings) -> int:
    import pandas as pd

    from forexstrategyboard.board import load_all, scan

    candles = load_all(make_cache(settings))
    if not candles:
        print("No cached candles yet. Run: python -m forexstrategyboard update")
        return 1
    sig = scan(candles, settings.base_timeframe, args.method, recent_bars=args.bars)
    if args.agree:
        sig = sig[sig["verdict"].isin(["trend agrees", "pullback in trend"])]
    print(f"{len(sig)} signal(s) on the last {args.bars} completed candle(s) of each timeframe, "
          f"best backed by currency strength ({args.method.upper()}) first.")
    print("gap = base minus quote strength on the signal's timeframe; htf = the next timeframe up.\n")
    if sig.empty:
        return 0
    print(f"  {'time (UTC)':<16} {'pair':<6} {'tf':<3} {'side':<4} {'signal':<22} {'gap':>5} {'htf':>5} "
          f"{'ATR pips':>8}  verdict")
    for t, s in sig.head(args.top).iterrows():
        verdict = f"{s.style[:3]}: {s.verdict}"
        htf = f"{s.gap_htf:+5.0f}" if pd.notna(s.gap_htf) else "    -"
        print(f"  {_fmt(t):<16} {s.pair:<6} {s.timeframe:<3} {'BUY' if s.direction > 0 else 'SELL':<4} "
              f"{s.signal:<22} {s.gap:+5.0f} {htf} {s.atr_pips:8.1f}  {verdict}")
    if len(sig) > args.top:
        print(f"  ... and {len(sig) - args.top} more (use --top)")
    return 0


def cmd_serve(args, settings) -> int:
    import uvicorn

    from forexstrategyboard.api import BoardState, create_app

    app = create_app(BoardState(settings), auto_refresh=not args.no_refresh)
    url = f"http://127.0.0.1:{args.port}"
    print(f"ForexStrategyBoard dashboard on {url}  (API docs: {url}/docs)")
    print("Refreshes after every candle close while running. Ctrl+C to stop.")
    if not args.no_browser:
        import threading
        import webbrowser
        threading.Timer(1.5, webbrowser.open, args=(url,)).start()
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")
    return 0


def cmd_log(args, settings) -> int:
    from forexstrategyboard.engine.signals import pip_size
    from forexstrategyboard.signallog import SignalLog

    path = make_cache(settings).folder / "signals.sqlite"
    if not path.is_file():
        print(f"No signal log yet ({path}). It's written while `python -m forexstrategyboard serve` runs.")
        return 1
    slog = SignalLog(path)
    counts = slog.counts()
    df = slog.read(args.n, args.pair.upper() if args.pair else None)
    print(f"Signal log: {counts['live']} live, {counts['backfill']} backfill  ({path})\n")
    if df.empty:
        return 0
    print(f"  {'first seen (UTC)':<16} {'candle (UTC)':<16} {'pair':<6} {'tf':<3} {'side':<4} {'signal':<22} "
          f"{'bid':>9} {'ask':>9} {'spread':>6}  {'code':<8} verdict")
    for _, r in df.iterrows():
        has_q = r.bid == r.bid and r.ask == r.ask  # not NaN
        bid, ask = (f"{r.bid:9.5g}", f"{r.ask:9.5g}") if has_q else ("        -", "        -")
        spread = f"{(r.ask - r.bid) / pip_size(r.pair):6.1f}" if has_q else "     -"
        print(f"  {_fmt(r.first_seen):<16} {_fmt(r.candle_time):<16} {r.pair:<6} {r.timeframe:<3} "
              f"{'BUY' if r.direction > 0 else 'SELL':<4} {r.signal:<22} {bid} {ask} {spread}  "
              f"{r.code_version:<8} {r.verdict}")
    return 0


def cmd_info(args, settings) -> int:
    print(repr(settings))
    cache = make_cache(settings)
    files = sorted(cache.folder.glob("*.parquet")) if cache.folder.exists() else []
    size = sum(f.stat().st_size for f in files) / 1e6
    print(f"Cache: {cache.folder}  ({len(files)}/{len(PAIRS)} pairs, {size:.1f} MB)")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="forexstrategyboard", description="ForexStrategyBoard command line")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("update", help="download missing candles")
    p.add_argument("pairs", nargs="*", help="pairs to update (default: all 28)")
    p = sub.add_parser("show", help="print the latest stored candles for a pair")
    p.add_argument("pair")
    p.add_argument("-n", type=int, default=10, help="how many candles (default 10)")
    p = sub.add_parser("strength", help="currency strength heatmap (all timeframes)")
    p.add_argument("--method", choices=["rsi", "stoch"], default="rsi")
    p = sub.add_parser("signals", help="latest signals, ranked by currency strength agreement")
    p.add_argument("--bars", type=int, default=1, help="look at the last N completed candles (default 1)")
    p.add_argument("--top", type=int, default=25, help="how many to show (default 25)")
    p.add_argument("--agree", action="store_true",
                   help="only 'trend agrees' (momentum) and 'pullback in trend' (reversal) signals")
    p.add_argument("--method", choices=["rsi", "stoch"], default="rsi")
    p = sub.add_parser("serve", help="run the local API for the dashboard")
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--no-refresh", action="store_true", help="serve cached data only, never download")
    p.add_argument("--no-browser", action="store_true", help="don't open the dashboard in a browser")
    p = sub.add_parser("log", help="the signal log: every signal, recorded when first seen")
    p.add_argument("pair", nargs="?", help="only this pair")
    p.add_argument("-n", type=int, default=30, help="how many rows, newest first (default 30)")
    sub.add_parser("info", help="settings and cache status")
    args = parser.parse_args(argv)

    try:
        settings = load_settings()
    except ValueError as e:
        print(f"Settings problem: {e}", file=sys.stderr)
        return 2
    commands = {"update": cmd_update, "show": cmd_show, "strength": cmd_strength, "signals": cmd_signals,
                "serve": cmd_serve, "log": cmd_log, "info": cmd_info}
    return commands[args.command](args, settings)


if __name__ == "__main__":
    sys.exit(main())
