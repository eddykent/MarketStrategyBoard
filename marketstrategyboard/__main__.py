"""Command line: `python -m marketstrategyboard <command>`.

    python -m marketstrategyboard update            download missing candles for all 28 pairs
    python -m marketstrategyboard update EURUSD     ...or just some pairs
    python -m marketstrategyboard show EURUSD       print the latest stored candles
    python -m marketstrategyboard strength          currency strength heatmap (--method rsi|stoch)
    python -m marketstrategyboard signals           latest signals ranked by strength (--bars N, --agree)
    python -m marketstrategyboard serve             run the local API for the dashboard (http://127.0.0.1:8000)
    python -m marketstrategyboard log [EURUSD]      the signal log, newest first (written while serve runs)
    python -m marketstrategyboard spreads backfill  download bid/ask for stored candles that lack them
    python -m marketstrategyboard spreads [EURUSD]   typical spread by hour of day (New York time), in pips
    python -m marketstrategyboard info             show settings (token hidden) and cache status
"""

from __future__ import annotations

import argparse
import logging
import sys
import time

from marketstrategyboard.config import load_settings
from marketstrategyboard.data import make_cache, make_source
from marketstrategyboard.markets import PAIRS, instruments


def _fmt(ts) -> str:
    return ts.strftime("%Y-%m-%d %H:%M") if ts is not None else "-"


def cmd_update(args, settings) -> int:
    source, cache = make_source(settings), make_cache(settings)
    pairs = [p.upper() for p in args.pairs] or list(instruments(settings))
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
        print(f"No cached candles for {args.pair.upper()}. Run: python -m marketstrategyboard update {args.pair.upper()}")
        return 1
    print(df.tail(args.n).to_string())
    print(f"({len(df)} candles from {_fmt(df.index[0])} to {_fmt(df.index[-1])} UTC)")
    return 0


def cmd_strength(args, settings) -> int:
    from marketstrategyboard.board import load_all, strength_by_timeframe, strength_snapshot

    candles = load_all(make_cache(settings))
    if not candles:
        print("No cached candles yet. Run: python -m marketstrategyboard update")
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

    from marketstrategyboard.board import load_all, scan

    candles = load_all(make_cache(settings))
    if not candles:
        print("No cached candles yet. Run: python -m marketstrategyboard update")
        return 1
    sig = scan(candles, settings.base_timeframe, args.method, recent_bars=args.bars)
    if args.agree:
        sig = sig[sig["verdict"] == "filters agree"]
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


class QuietConnectionResets(logging.Filter):
    """Windows: a browser or client dropping its connection makes asyncio log "Exception in callback
    _ProactorBasePipeTransport._call_connection_lost" with a ConnectionResetError traceback. Harmless, but 72 of them
    hid the real errors in logs\server.log (found 2 Dec 2026). Everything else passes."""

    def filter(self, record: logging.LogRecord) -> bool:
        exc = record.exc_info[1] if record.exc_info else None
        return not (isinstance(exc, ConnectionResetError) and "_call_connection_lost" in record.getMessage())


LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"
LOG_DATEFMT = "%Y-%m-%d %H:%M:%S"


def setup_logging(stream=None) -> None:
    """Kept #284 (2 Dec 2026): every line of the server log gets its date and time, so an old error can be told from
    a new one. Every logger (warnings and up, as before) and Python's warnings go through one handler with the time;
    uvicorn's own lines get it from uvicorn_log_config()."""
    logging.basicConfig(level=logging.WARNING, format=LOG_FORMAT, datefmt=LOG_DATEFMT, stream=stream, force=True)
    logging.captureWarnings(True)


def uvicorn_log_config() -> dict:
    """uvicorn's own logging setup with the time in front of every line."""
    import copy

    import uvicorn
    cfg = copy.deepcopy(uvicorn.config.LOGGING_CONFIG)
    for f in cfg.get("formatters", {}).values():
        if "fmt" in f and "%(asctime)s" not in f["fmt"]:
            f["fmt"] = "%(asctime)s " + f["fmt"]
            f["datefmt"] = LOG_DATEFMT
    return cfg


def cmd_serve(args, settings) -> int:
    import uvicorn

    from marketstrategyboard.api import BoardState, create_app

    app = create_app(BoardState(settings), auto_refresh=not args.no_refresh)
    url = f"http://127.0.0.1:{args.port}"
    print(f"MarketStrategyBoard dashboard on {url}  (API docs: {url}/docs)")
    print("Refreshes after every candle close while running. Ctrl+C to stop.")
    if not args.no_browser:
        import threading
        import webbrowser
        threading.Timer(1.5, webbrowser.open, args=(url,)).start()
    setup_logging()
    logging.getLogger("asyncio").addFilter(QuietConnectionResets())
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning", log_config=uvicorn_log_config())
    return 0


def cmd_log(args, settings) -> int:
    from marketstrategyboard.engine.signals import pip_size
    from marketstrategyboard.signallog import SignalLog

    path = make_cache(settings).folder / "signals.sqlite"
    if not path.is_file():
        print(f"No signal log yet ({path}). It's written while `python -m marketstrategyboard serve` runs.")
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


def cmd_spreads(args, settings) -> int:
    cache = make_cache(settings)
    backfill = bool(args.pairs) and args.pairs[0].lower() == "backfill"
    pairs = [p.upper() for p in args.pairs[1 if backfill else 0:]] or list(instruments(settings))
    if backfill:
        source = make_source(settings)
        t0 = time.perf_counter()
        bad = 0
        for p in pairs:
            missing = cache.missing_quotes(p)
            if not missing:
                print(f"  {p}  already complete", flush=True)
                continue
            try:
                r = cache.backfill_quotes(p, source)
            except Exception as e:
                r = None
                print(f"  {p}  ERROR: {e}", flush=True)
            if r is not None:
                left = cache.missing_quotes(p)
                print(f"  {p}  ERROR: {r.error}" if r.error else
                      f"  {p}  filled {r.added:>6} of {missing:>6}" + (f"  ({left} still missing)" if left else ""), flush=True)
            bad += r is None or bool(r.error)
        print(f"Done in {time.perf_counter() - t0:.1f}s, {bad} failed.")
        return 1 if bad else 0
    from marketstrategyboard.spreads import profile
    prof = profile({p: cache.load(p) for p in pairs})
    if not prof["rows"]:
        print("No bid/ask prices stored yet. Run: python -m marketstrategyboard spreads backfill")
        return 1
    print("Median spread in pips by hour of day (New York time; rollover is 17:00 = 22:00 UK)")
    print("pair    " + " ".join(f"{h:>4}" for h in prof["hours"]) + "   typical  worst")
    for r in prof["rows"]:
        cells = " ".join(f"{v:>4.1f}" if v is not None else "   -" for v in r["pips"])
        print(f"{r['pair']}  {cells}   {r['median']:>7.1f}  {r['worst_hour']:02d}h ({r['worst_ratio']}x)")
    return 0


def cmd_correlations(args, settings) -> int:
    from marketstrategyboard.board import load_all
    from marketstrategyboard.correlations import summary
    s = summary(load_all(make_cache(settings)), args.tf, settings.base_timeframe, args.bars, args.lag, args.top)
    print(f"{s['timeframe']} candle returns, {s['bars']} candles ({s['from'][:10]} to {s['to'][:10]})")
    print("Most correlated (same candle):")
    for d in s["most_correlated"]:
        print(f"  {d['a']} / {d['b']}  {d['r']:+.3f}")
    print(f"Lead-lag (leader's return k candles earlier vs follower's now); notable above |r| {s['significance']}"
          " after correcting for the number of combinations tried:")
    for d in s["lead_lag"]:
        print(f"  {d['leader']} -> {d['follower']}  lag {d['lag']}  r {d['r']:+.4f}  {'NOTABLE' if d['notable'] else ''}")
    if not any(d["notable"] for d in s["lead_lag"]):
        print("  Nothing passes the corrected line: no reliable lead-lag at this timeframe.")
    return 0


def cmd_books(args, settings) -> int:
    import pandas as pd
    from marketstrategyboard.books import BookStore
    store = BookStore(settings.cache_folder)
    backfill = bool(args.pairs) and args.pairs[0].lower() == "backfill"
    pairs = [p.upper() for p in args.pairs[1 if backfill else 0:]] or list(instruments(settings))
    if backfill:
        if settings.provider != "oanda":
            print("Order/position books come from OANDA: set provider = 'oanda'.")
            return 1
        get = make_source(settings)._get
        start = pd.Timestamp.now(tz="UTC") - pd.Timedelta(days=args.days)
        t0 = time.perf_counter()
        for p in pairs:
            n = store.update(get, p, start, every=args.every)
            print(f"  {p}  +{n} snapshots ({len(store.load(p))} stored)", flush=True)
        print(f"Done in {time.perf_counter() - t0:.0f}s.")
        return 0
    print("OANDA retail clients, latest snapshot: % of traders long, % of pending orders that are buys")
    for p in pairs:
        b = store.load(p)
        if len(b):
            r = b.iloc[-1]
            print(f"  {p}  {b.index[-1]:%Y-%m-%d %H:%M}  long {r.retail_long:5.1f}%  buy orders {r.orders_long:5.1f}%"
                  f"  ({len(b)} snapshots since {b.index[0]:%Y-%m-%d})")
        else:
            print(f"  {p}  none yet (run: books backfill)")
    return 0


def cmd_commodities(args, settings) -> int:
    import numpy as np
    import pandas as pd
    from marketstrategyboard.commodities import INSTRUMENTS, LINKS, CommodityStore
    store = CommodityStore(settings.cache_folder)
    if args.update:
        if settings.provider != "oanda":
            print("Commodity prices come from OANDA: set provider = 'oanda'.")
            return 1
        for name, n in store.update(make_source(settings), args.days or settings.history_days).items():
            print(f"  {name} ({INSTRUMENTS[name]}): +{n} candles")
    for name in INSTRUMENTS:
        df = store.load(name)
        print(f"  {name:<7}{len(df):>7} hourly candles" + (f", last {df.index[-1]:%Y-%m-%d %H:%M} close {df['close'].iloc[-1]:g}" if len(df) else ""))
    # does the link hold? daily returns of each linked pair vs its commodity basket
    cache = make_cache(settings)
    print("Daily return correlation, pair vs its commodity basket (sign as used by the filter):")
    for pair in PAIRS:
        base, quote = pair[:3], pair[3:]
        if base not in LINKS and quote not in LINKS:
            continue
        b = store.pair_basket(pair)
        c = cache.load(pair)["close"]
        if b is None or c.empty:
            continue
        day = lambda s: s.resample("1D").last().dropna()
        r = pd.concat([np.log(day(c)).diff(), day(b).diff()], axis=1).dropna()
        if len(r) > 30:
            print(f"  {pair}  r = {r.corr().iloc[0, 1]:+.2f}  ({len(r)} days)")
    return 0


def cmd_news_reaction(args, settings) -> int:
    from marketstrategyboard.board import load_all
    from marketstrategyboard.news import NewsClient
    from marketstrategyboard.reactions import currency_indices, stories, study
    nc = NewsClient(settings.news_url, settings.news_lag_minutes)
    st = stories(nc._get, args.min_score)
    res = study(currency_indices(load_all(make_cache(settings))), st, args.lag)
    print(f"{res['stories']} strong stories (|score| >= {args.min_score}, live, once per story), {res['from']} to {res['to']}")
    print("Signed move of the currency's index after the story (+ = the way the news pointed), basis points:")
    for h, r in res["horizons"].items():
        print(f"  {h:>3}: {r['independent']:4d} independent ({r['stories']} stories)  mean {r['mean_bp']:+6.2f} bp  "
              f"hit {100 * r['hit_rate']:4.1f}%  t = {r['t']}  (typical move {r['typical_move_bp']} bp)")
    return 0


def cmd_service(args, settings) -> int:
    from marketstrategyboard import service
    actions = {"install": lambda: service.install(args.port, args.dev_key), "remove": service.remove,
               "start": lambda: service.start(args.port), "stop": service.stop, "status": lambda: service.status(args.port)}
    print(actions[args.action]())
    return 0


def cmd_info(args, settings) -> int:
    print(repr(settings))
    cache = make_cache(settings)
    files = sorted(cache.folder.glob("*.parquet")) if cache.folder.exists() else []
    size = sum(f.stat().st_size for f in files) / 1e6
    print(f"Cache: {cache.folder}  ({len(files)}/{len(PAIRS)} pairs, {size:.1f} MB)")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="marketstrategyboard", description="MarketStrategyBoard command line")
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
                   help="only signals whose filters all passed")
    p.add_argument("--method", choices=["rsi", "stoch"], default="rsi")
    p = sub.add_parser("serve", help="run the local API for the dashboard")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--no-refresh", action="store_true", help="serve cached data only, never download")
    p.add_argument("--no-browser", action="store_true", help="don't open the dashboard in a browser")
    p = sub.add_parser("log", help="the signal log: every signal, recorded when first seen")
    p.add_argument("pair", nargs="?", help="only this pair")
    p.add_argument("-n", type=int, default=30, help="how many rows, newest first (default 30)")
    p = sub.add_parser("spreads", help="bid/ask spreads: backfill the history, or show the typical spread by hour")
    p.add_argument("pairs", nargs="*", metavar="[backfill] PAIR", help="'backfill' first to download; pairs (default: all 28)")
    p = sub.add_parser("correlations", help="pair correlations and lead-lag on candle returns")
    p.add_argument("--tf", default="1h")
    p.add_argument("--bars", type=int, default=2000)
    p.add_argument("--lag", type=int, default=3)
    p.add_argument("--top", type=int, default=15)
    p = sub.add_parser("books", help="OANDA order/position books (retail positioning): show, or backfill history")
    p.add_argument("pairs", nargs="*", metavar="[backfill] PAIR")
    p.add_argument("--days", type=int, default=365)
    p.add_argument("--every", default="4h", help="snapshot spacing for the backfill (e.g. 1h, 4h)")
    p = sub.add_parser("commodities", help="commodity prices for CAD/AUD (OANDA): show, or --update")
    p.add_argument("--update", action="store_true")
    p.add_argument("--days", type=int, default=0, help="history to download the first time (default: history_days)")
    p = sub.add_parser("news-reaction", help="study: how currencies moved after strongly good or bad news")
    p.add_argument("--min-score", type=float, default=0.5)
    p.add_argument("--lag", type=float, default=15, help="minutes after the story before the clock starts")
    p = sub.add_parser("service", help="start the board at logon in the background (Windows): install, status, start, stop, remove")
    p.add_argument("action", nargs="?", default="status", choices=["install", "status", "start", "stop", "remove"])
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--dev-key", action="store_true", help="development only: unlock the backtest add-on's dev licence")
    sub.add_parser("info", help="settings and cache status")
    args = parser.parse_args(argv)

    try:
        settings = load_settings()
    except ValueError as e:
        print(f"Settings problem: {e}", file=sys.stderr)
        return 2
    commands = {"update": cmd_update, "show": cmd_show, "strength": cmd_strength, "signals": cmd_signals,
                "serve": cmd_serve, "log": cmd_log, "spreads": cmd_spreads, "correlations": cmd_correlations, "books": cmd_books, "commodities": cmd_commodities, "service": cmd_service, "news-reaction": cmd_news_reaction, "info": cmd_info}
    return commands[args.command](args, settings)


if __name__ == "__main__":
    sys.exit(main())
