"""MarketStrategyBoard's local web API (FastAPI). Run with: python -m marketstrategyboard serve

Only listens on 127.0.0.1, so nothing outside this computer can reach it.
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from typing import Literal

import pandas as pd
from fastapi import Body, FastAPI, HTTPException, Query, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.status import HTTP_202_ACCEPTED

from marketstrategyboard import __version__
from marketstrategyboard.api.state import BoardState
from marketstrategyboard.chart import chart_data
from marketstrategyboard.data.base import utc
from marketstrategyboard.engine.registry import INDICATORS
from marketstrategyboard.engine.strategy import builtin
from marketstrategyboard.engine.resample import bar_close, resample
from marketstrategyboard.markets import INSTRUMENTS, PAIRS, TIMEFRAMES, base_of, is_instrument, timeframes_from
from marketstrategyboard.plugins import LoadedPlugins, discover, register_all
from marketstrategyboard.risk import latest_prices, plan
from marketstrategyboard.strategy_store import StrategyError, slug

log = logging.getLogger(__name__)
Method = Literal["rsi", "stoch"]

# The React dev server (Vite) runs on its own port while developing.
DEV_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173"]


def _num(x, digits: int | None = None):
    """JSON-safe number: NaN/inf -> None, optional rounding."""
    if x is None:
        return None
    x = float(x)
    if math.isnan(x) or math.isinf(x):
        return None
    return round(x, digits) if digits is not None else x


def _iso(ts) -> str | None:
    return None if ts is None or pd.isna(ts) else pd.Timestamp(ts).isoformat()


async def _auto_refresh(state: BoardState) -> None:
    """Download and rescan just after each candle closes, for as long as the app is running."""
    await asyncio.to_thread(state.refresh, False)  # show cached data immediately
    await asyncio.to_thread(state.refresh, True)   # then catch up with anything new
    while True:
        wait = (state.next_refresh() - pd.Timestamp.now(tz="UTC")).total_seconds()
        await asyncio.sleep(max(wait, 1))
        await asyncio.to_thread(state.refresh, True)


STATIC_DIR = Path(__file__).resolve().parent.parent / "static"  # built by `npm run build` in web/


def create_app(state: BoardState, auto_refresh: bool = True, static_dir: Path | None = STATIC_DIR,
               plugins: LoadedPlugins | None = None) -> FastAPI:
    """plugins: add-ons to load (default: whatever is installed; see marketstrategyboard/plugins.py)."""
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        task = asyncio.create_task(_auto_refresh(state)) if auto_refresh else None
        yield
        if task:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

    app = FastAPI(title="MarketStrategyBoard", version=__version__, lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=DEV_ORIGINS, allow_methods=["GET", "POST"])
    app.state.board = state
    plugins = plugins if plugins is not None else discover()
    app.state.plugins = plugins

    @app.get("/api/feeds")
    def feeds_view(days: float = 7):
        """What the outside-data filters receive right now: coverage and latest values per field and pair."""
        from marketstrategyboard import feeds
        return {**feeds.summary(state.candles, days), "sources": feeds.sources(state.news)}

    @app.get("/api/status")
    def status():
        return {
            "version": __version__,
            "provider": state.source.name,
            "base_timeframe": state.settings.base_timeframe,
            "timeframes": list(timeframes_from(state.settings.base_timeframe)),
            "pairs_loaded": len(state.candles),
            "pairs_total": len(state.candles) or len(PAIRS),
            "instruments": {s: {"name": i.name, "kind": i.kind, "unit": i.unit,
                                "timeframes": list(timeframes_from(base_of(s, state.settings.base_timeframe)))}
                            for s, i in INSTRUMENTS.items() if s in state.candles},
            "pairs": sorted(state.candles),
            "data_until": _iso(state.data_until),
            "last_refresh": _iso(state.last_refresh),
            "next_refresh": _iso(state.next_refresh()) if auto_refresh else None,
            "refreshing": state.refreshing,
            "last_error": state.last_error,
            "failed_pairs": state.failed_pairs,
            "plugins": plugins.describe(),
            "news": None if state.news is None else {"url": state.news.url, "error": state.news.last_error,
                                                     "lag_minutes": state.news.lag.total_seconds() / 60},
        }

    @app.post("/api/refresh", status_code=HTTP_202_ACCEPTED)
    async def refresh():
        if not state.refreshing:
            asyncio.get_running_loop().run_in_executor(None, state.refresh, True)
        return {"refreshing": True}

    @app.get("/api/strength")
    def strength(method: Method = "rsi"):
        snap = state.strength(method)
        if snap.empty:
            return {"method": method, "as_of": None, "timeframes": [], "rows": []}
        snap = snap.sort_values(snap.columns[0], ascending=False)
        return {
            "method": method,
            "as_of": _iso(state.data_until),
            "timeframes": list(snap.columns),
            "rows": [{"currency": cur, "values": [_num(v, 1) for v in row]} for cur, row in snap.iterrows()],
        }

    @app.get("/api/correlations")
    def correlations(tf: str = "1h", bars: int = Query(2000, ge=100, le=20000), lag: int = Query(3, ge=1, le=10),
                     top: int = Query(15, ge=1, le=100)):
        """Pair correlations and lead-lag on candle returns (marketstrategyboard/correlations.py)."""
        from marketstrategyboard.correlations import summary
        if tf not in TIMEFRAMES:
            raise HTTPException(404, f"Unknown timeframe {tf}")
        if not state.candles:
            raise HTTPException(404, "No candles yet")
        return summary({p: d for p, d in state.candles.items() if base_of(p, "") == ""},       # not the daily shares
                       tf, state.settings.base_timeframe, bars, lag, top)

    @app.get("/api/spreads")
    def spreads():
        """Typical spread in pips per pair and New York hour (needs bid/ask candles)."""
        from marketstrategyboard.spreads import profile
        return profile(state.candles)

    @app.get("/api/signals")
    def signals(method: Method = "rsi", bars: int = Query(1, ge=1, le=50), agree: bool = False):
        sig = state.signals(method, bars)
        prices, cfg = latest_prices(state.candles), state.settings
        if agree and not sig.empty:
            sig = sig[sig["verdict"] == "filters agree"]
        rows = []
        for t, s in sig.iterrows():
            rows.append({
                "time": _iso(t),
                "close_time": _iso(bar_close(pd.DatetimeIndex([t]), s.timeframe)[0]),
                "strategy": s.strategy, "pair": s.pair, "timeframe": s.timeframe,
                "signal": s.signal, "direction": int(s.direction),
                "side": "BUY" if s.direction > 0 else "SELL",
                "style": s.style, "detail": s.detail, "verdict": s.verdict,
                "close": _num(s.close), "atr_pips": _num(s.atr_pips, 1),
                "gap": _num(s.gap, 1), "gap_htf": _num(s.gap_htf, 1), "score": _num(s.score, 1),
                "components": s.components,
                "plan": plan(s.pair, int(s.direction), float(s.close), float(s.stop), float(s.target), prices,
                             cfg.account_balance, cfg.risk_percent, cfg.account_currency)
                if pd.notna(s.stop) and pd.notna(s.target) and pd.notna(s.close) else None,
            })
        return {"method": method, "bars": bars, "as_of": _iso(state.data_until), "count": len(rows),
                "signals": rows}

    @app.get("/api/log")
    def signal_log(limit: int = Query(100, ge=1, le=5000), pair: str | None = None,
                   source: Literal["live", "backfill"] | None = None):
        """The signal log, newest first. Facts only: accuracy belongs to the paid add-on."""
        if state.signal_log is None:
            return {"enabled": False, "counts": {"live": 0, "backfill": 0}, "rows": []}
        df = state.signal_log.read(limit, pair.upper() if pair else None, source)
        return {"enabled": True, "counts": state.signal_log.counts(), "rows": [{
            "strategy": r.strategy, "pair": r.pair, "timeframe": r.timeframe, "time": _iso(r.candle_time),
            "signal": r.signal,
            "side": "BUY" if r.direction > 0 else "SELL", "style": r["style"], "verdict": r.verdict,
            "detail": r.detail, "components": r.components, "close": _num(r.close),
            "first_seen": _iso(r.first_seen),
            "bid": _num(r.bid), "ask": _num(r.ask), "code_version": r.code_version, "source": r.source,
        } for _, r in df.iterrows()]}

    @app.get("/api/chart/{pair}")
    def chart(pair: str, tf: str = "1h", bars: int = Query(300, ge=10, le=3000), end: str | None = None,
              conditions: list[str] = Query([]), side: Literal["BUY", "SELL"] | None = None,
              strategy: str = "core", method: Method = "rsi", refs: list[str] = Query([]),
              zones: list[str] = Query([]), focus: str | None = None,
              news_neutral_max: float = Query(0.7, ge=0, le=1), pattern_order: int | None = Query(None, ge=2, le=40),
              history: bool = False):
        """Candles + the series a signal's conditions use + signal markers. See marketstrategyboard/chart.py.

        history: draw from everything kept (history_days, as the backtest add-on sees it) instead of the live board's
        board_days. Added 11 Dec 2026 for MarketRobotBoard's breakout robot, which pages back through the whole
        history of patterns with `end`; the default is unchanged."""
        pair = pair.upper()
        if not is_instrument(pair):
            raise HTTPException(404, f"Unknown pair {pair}")
        base = (state.history_candles or state.candles).get(pair) if history else state.candles.get(pair)
        if base is None:
            raise HTTPException(404, f"No data for {pair} yet")
        try:
            strat = state.strategy_store.get(strategy)
        except FileNotFoundError:
            raise HTTPException(404, f"Unknown strategy {strategy!r}")
        try:
            out = chart_data(base, pair, tf, base_of(pair, state.settings.base_timeframe), bars, utc(end) if end else None,
                             conditions, [strat], side={"BUY": 1, "SELL": -1}.get(side or ""),
                             filter_strategy=strat, strength=state.strength_history(method), method=method,
                             refs=refs, zones=zones, focus=utc(focus) if focus else None,
                             pattern_order=pattern_order)
        except ValueError as e:
            raise HTTPException(422, str(e))
        out["news"], out["events"] = [], []
        times = out.get("candles", {}).get("time") or []
        if state.news is not None and times:
            from marketstrategyboard.news import one_per_story, stories_between
            step = pd.Timedelta(minutes=TIMEFRAMES[tf])
            out["news"] = one_per_story(
                [n for n in stories_between(state.news.stories(pair), utc(times[0]), utc(times[-1]) + step)
                 if n["neutral"] is None or n["neutral"] <= news_neutral_max])   # clear-cut stories, once each
            lo, hi = utc(times[0]).isoformat(), (utc(times[-1]) + step).isoformat()
            out["events"] = [e for e in state.news.events(pair, impact=None)
                             if lo <= pd.Timestamp(e["time"]).isoformat() <= hi]
        return out

    @app.get("/api/candles/{pair}")
    def candles(pair: str, tf: str = "1h", bars: int = Query(200, ge=1, le=5000)):
        pair = pair.upper()
        if not is_instrument(pair):
            raise HTTPException(404, f"Unknown pair {pair}")
        if tf not in TIMEFRAMES:
            raise HTTPException(422, f"Unknown timeframe {tf}")
        base = state.candles.get(pair)
        if base is None:
            raise HTTPException(404, f"No data for {pair} yet")
        try:
            df = resample(base, tf, base_of(pair, state.settings.base_timeframe)).tail(bars)
        except ValueError as e:
            raise HTTPException(422, str(e))
        return {"pair": pair, "timeframe": tf, "candles": [
            {"time": _iso(t), "open": r.open, "high": r.high, "low": r.low, "close": r.close,
             "volume": int(r.volume)} for t, r in df.iterrows()]}

    # --- your strategies (the builder) ----------------------------------------------------

    @app.get("/api/strategies")
    def strategies():
        return {"strategies": state.strategy_store.list()}

    @app.get("/api/strategies/new-name")
    def strategy_new_name():
        return state.strategy_store.new_name()

    @app.get("/api/strategies/{strategy_id}")
    def strategy_file(strategy_id: str, download: bool = False):
        """The strategy's file (what export saves). download=true sends it as a .json attachment."""
        try:
            body = state.strategy_store.get_file(strategy_id)
        except FileNotFoundError as e:
            raise HTTPException(404, str(e))
        if not download:
            return body
        return Response(json.dumps(body, indent=2), media_type="application/json",
                        headers={"Content-Disposition": f'attachment; filename="{strategy_id}.json"'})

    @app.post("/api/strategies")
    def save_strategy(body: dict = Body(...)):
        """Save (or import) a strategy: {"strategy": {...}, "overwrite": false, "keep_both": false}."""
        data = dict(body.get("strategy") or {})
        store = state.strategy_store
        if body.get("keep_both") and data.get("id"):
            wanted = slug(str(data["id"]))
            data["id"] = store.free_id(wanted)
            if data["id"] != wanted:          # only a real clash is a copy (Kept #80: every saved find got "(copy)")
                data["name"] = f"{data.get('name', data['id'])} (copy)"
        try:
            saved = store.save(data, overwrite=bool(body.get("overwrite")))
        except FileExistsError as e:
            raise HTTPException(409, str(e))
        except StrategyError as e:
            raise HTTPException(422, str(e))
        state.strategies_changed()
        return saved

    @app.delete("/api/strategies/{strategy_id}")
    def delete_strategy(strategy_id: str):
        try:
            state.strategy_store.delete(strategy_id)
        except FileNotFoundError as e:
            raise HTTPException(404, str(e))
        except StrategyError as e:
            raise HTTPException(422, str(e))
        state.strategies_changed()
        return {"deleted": strategy_id}

    @app.get("/api/forming/now")
    def forming_current():
        """Patterns forming right now (shape known, near their line, not confirmed), with when each was
        first seen if it's in the log."""
        seen = {}
        if state.signal_log is not None:
            for r in state.signal_log.read_forming(limit=5000):
                seen.setdefault((r["pattern"], r["pair"], r["timeframe"], pd.Timestamp(r["known_time"])), r["first_seen"])
        items = getattr(state, "forming_current", []) or []
        return {"forming": [{k: v for k, v in it.items() if k != "drawing"}
                            | {"first_seen": seen.get((it["pattern"], it["pair"], it["timeframe"], pd.Timestamp(it["known_time"])))}
                            for it in items]}

    @app.get("/api/forming")
    def forming_patterns(limit: int = Query(100, ge=1, le=2000), pair: str | None = None):
        """Patterns logged while forming (shape known, not yet confirmed), newest first."""
        if state.signal_log is None:
            return {"enabled": False, "forming": []}
        return {"enabled": True, "forming": state.signal_log.read_forming(limit, pair.upper() if pair else None)}

    def public_text(text: str) -> str:
        """Without our private Kept numbers: '(Kept #154)', 'Shares only (Kept #145): ' (UI review 2026-12-01:
        the filter picker showed them to customers)."""
        import re
        text = re.sub(r"\s*\(Kept #\d+(?:\s*/\s*#?\d+)*(?:,[^)]*)?\)", "", text)
        return re.sub(r"\s*Kept #\d+:?\s*", " ", text).strip()

    @app.get("/api/indicators")
    def indicators():
        """Every indicator the engine knows (the registry), for pickers in the dashboard."""
        from marketstrategyboard.engine.param_help import help_for
        return {"indicators": [{
            "name": spec.name, "description": public_text(spec.description), "kind": spec.kind,
            "params": spec.params, "param_help": help_for(spec.name, spec.params or {}), "outputs": list(spec.outputs),
            "bounds": list(spec.bounds) if spec.bounds else None, "pattern": spec.draw is not None,
        } for spec in INDICATORS.values()]}

    @app.get("/api/conditions/check")
    def check_condition(text: str = Query(..., max_length=300)):
        """Does the engine understand this condition? For the builder's condition dialog."""
        from marketstrategyboard.engine.conditions import Condition
        try:
            c = Condition.parse(text)
            return {"ok": True, "text": str(c), "describe": c.describe(), "mirrored": str(c.mirrored())}
        except Exception as e:                 # parse errors are the answer, not a server error
            return {"ok": False, "error": str(e)}

    @app.get("/api/strategy-stats")
    def strategy_stats(strategy: str = "core", pair: str | None = None, timeframe: str | None = None,
                       signal: str | None = None):
        """The free teaser: how many signals a strategy has logged. Accuracy needs the Backtest add-on."""
        logged = state.signal_log.count(strategy, pair.upper() if pair else None, timeframe, signal) \
            if state.signal_log is not None else 0
        return {"strategy": strategy, "logged": logged,
                "track_record": "available" if plugins.has("track_record") else "locked"}

    # Add-ons add their own routes (under /api/plugins/<name>/) before the dashboard is mounted.
    register_all(plugins, app, state)

    # The dashboard itself. Mounted last so the /api routes above take priority.
    if static_dir is not None and (static_dir / "index.html").is_file():
        app.mount("/", StaticFiles(directory=static_dir, html=True), name="dashboard")
    else:
        @app.get("/", include_in_schema=False)
        def no_dashboard():
            return {"message": "The dashboard hasn't been built yet. In web/: npm install && npm run build. "
                               "The API is running: see /docs."}

    return app
