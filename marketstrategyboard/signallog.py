"""The signal log: a record of every signal, written at the time it was first seen.

Why: a log written live is evidence; a history regenerated later is only a backtest
(see DESIGN.md, "Signal log and track record"). The free core always writes it, so
the paid add-on never starts with an empty history.

Storage is SQLite (standard library). One row per (strategy, pair, timeframe, candle time, signal):
rescans can't add duplicates, and the FIRST sighting is the one kept, so `first_seen`
and the bid/ask really are from the moment the signal first appeared.

Rows are labelled `source = live` or `backfill` and must never be mixed in a track record.

What produced each signal is kept two ways:
  * `detail`: one human sentence ("RSI(14) fell below 30 to 28.1")
  * `components`: JSON list of the structured inputs: indicators, filters checked, later chart
    patterns. New kinds never need a schema change, and SQLite's json_each() can query inside it.
  * `strategy`: which strategy fired it ("core" = the built-in detect() rules; saved filter sets
    get their own ids later). Part of the unique key, so two strategies can log the same event.
"""

from __future__ import annotations

import json
import sqlite3
import subprocess
from contextlib import closing
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Literal, Mapping

import pandas as pd

from marketstrategyboard import __version__

Source = Literal["live", "backfill", "imported"]
SOURCES = ("live", "backfill", "imported")   # imported: from another log; never counted as this computer's live record

SCHEMA_VERSION = 3  # bump (and add a migration in SignalLog.__init__) whenever SCHEMA changes
# v2: source may be 'imported'.  v3: the `forming` table (patterns logged when first seen, before confirming).
CORE_STRATEGY = "core"

SCHEMA = """
CREATE TABLE IF NOT EXISTS signals (
    strategy        TEXT    NOT NULL,   -- which strategy fired it ("core" = built-in detect() rules)
    pair            TEXT    NOT NULL,
    timeframe       TEXT    NOT NULL,
    candle_time     TEXT    NOT NULL,   -- candle OPEN time, ISO 8601 UTC
    signal          TEXT    NOT NULL,
    direction       INTEGER NOT NULL,   -- +1 buy idea, -1 sell idea
    style           TEXT    NOT NULL,   -- reversal / momentum
    verdict         TEXT,
    score           REAL,
    strength_method TEXT,               -- which currency-strength method gave the verdict
    detail          TEXT,               -- one human sentence
    components      TEXT,               -- JSON list: indicators, filters, patterns that produced it
    close           REAL,               -- mid close of the signal candle
    atr             REAL,
    first_seen      TEXT    NOT NULL,   -- wall-clock time the scan found it, ISO 8601 UTC
    bid             REAL,               -- live quote at first_seen (NULL if unavailable)
    ask             REAL,
    code_version    TEXT    NOT NULL,   -- git commit that produced it
    source          TEXT    NOT NULL CHECK (source IN ('live', 'backfill', 'imported')),
    PRIMARY KEY (strategy, pair, timeframe, candle_time, signal)
);
CREATE INDEX IF NOT EXISTS signals_first_seen ON signals (first_seen);

CREATE TABLE IF NOT EXISTS forming (
    pattern         TEXT    NOT NULL,   -- e.g. "Double top (forming)"
    pair            TEXT    NOT NULL,
    timeframe       TEXT    NOT NULL,
    known_time      TEXT    NOT NULL,   -- candle (open time) on which the shape became known
    side            INTEGER NOT NULL,   -- the direction it would signal if it confirms
    first_seen      TEXT    NOT NULL,   -- wall-clock time the scan first saw it
    bid             REAL,
    ask             REAL,
    level           REAL,               -- the line it must close through to confirm
    drawing         TEXT,               -- JSON: points, lines, target, metrics
    code_version    TEXT    NOT NULL,
    PRIMARY KEY (pattern, pair, timeframe, known_time)
);
"""

COLUMNS = ["strategy", "pair", "timeframe", "candle_time", "signal", "direction", "style", "verdict", "score",
           "strength_method", "detail", "components", "close", "atr", "first_seen", "bid", "ask", "code_version", "source"]


@lru_cache(maxsize=1)
def code_version() -> str:
    """Short git hash of the running code, '-dirty' if it has uncommitted changes.

    Falls back to the package version (e.g. for an installed wheel with no git).
    Cached: the running process doesn't change code, even if the files on disk do.
    """
    repo = Path(__file__).resolve().parent.parent
    try:
        # no console box from the windowless board (pythonw)
        hide = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
        run = lambda *a: subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True,
                                        timeout=5, check=True, **hide).stdout.strip()
        commit = run("rev-parse", "--short", "HEAD")
        dirty = run("status", "--porcelain", "--untracked-files=no", "--", "marketstrategyboard")
        return f"{commit}-dirty" if dirty else commit
    except (OSError, subprocess.SubprocessError):
        return f"v{__version__}"


def _iso(ts) -> str:
    ts = pd.Timestamp(ts)
    ts = ts.tz_convert("UTC") if ts.tzinfo else ts.tz_localize("UTC")
    return ts.isoformat()


class SignalLog:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as con, con:
            version = con.execute("PRAGMA user_version").fetchone()[0]
            if version > SCHEMA_VERSION:
                raise RuntimeError(f"{self.path} was written by a newer MarketStrategyBoard (schema {version}); please update.")
            if version == 1:
                # SQLite can't change a CHECK rule in place: rebuild the table, keeping every row.
                con.execute("DROP INDEX IF EXISTS signals_first_seen")
                con.execute("ALTER TABLE signals RENAME TO signals_v1")
                con.executescript(SCHEMA)
                con.execute(f"INSERT INTO signals ({', '.join(COLUMNS)}) SELECT {', '.join(COLUMNS)} FROM signals_v1")
                con.execute("DROP TABLE signals_v1")
            con.executescript(SCHEMA)                       # v2 -> v3 only adds the forming table
            con.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    def _connect(self) -> sqlite3.Connection:
        # A short-lived connection per call: safe across the refresh thread and API threads.
        con = sqlite3.connect(self.path, timeout=10)
        con.execute("PRAGMA journal_mode=WAL")  # readers don't block the writer
        return con

    def record(self, signals: pd.DataFrame, source: Source, first_seen: datetime | None = None,
               quotes: Mapping[str, tuple[float, float]] | None = None, strength_method: str = "rsi",
               version: str | None = None, strategy: str = CORE_STRATEGY) -> int:
        """Store signals from `board.scan` (indexed by candle open time). Returns how many were NEW.

        quotes: pair -> (bid, ask) at `first_seen`, for live rows.
        Already-logged signals are left untouched, so the first sighting always wins.
        """
        # Checked here: INSERT OR IGNORE would silently skip a CHECK failure, not just duplicates.
        if source not in SOURCES:
            raise ValueError(f"source must be one of {SOURCES}, got {source!r}")
        if signals.empty:
            return 0
        seen = _iso(first_seen or datetime.now(timezone.utc))
        version = version or code_version()
        quotes = quotes or {}
        rows = []
        for t, s in signals.iterrows():
            bid, ask = quotes.get(s.pair, (None, None))
            comps = s.get("components")
            rows.append((
                s.get("strategy") or strategy, s.pair, s.timeframe, _iso(t), s.signal, int(s.direction), s["style"],
                s.get("verdict"), _float(s.get("score")), strength_method, s.get("detail"),
                json.dumps(comps) if isinstance(comps, list) else None,
                _float(s.get("close")), _float(s.get("atr")), seen, _float(bid), _float(ask), version, source,
            ))
        with closing(self._connect()) as con, con:
            before = con.total_changes
            con.executemany(f"INSERT OR IGNORE INTO signals ({', '.join(COLUMNS)}) "
                            f"VALUES ({', '.join('?' * len(COLUMNS))})", rows)
            return con.total_changes - before

    def unlogged(self, signals: pd.DataFrame, strategy: str = CORE_STRATEGY) -> pd.DataFrame:
        """The subset of `signals` not in the log yet (used to fetch quotes only when needed).

        Uses each row's own `strategy` column if it has one, else `strategy`.
        """
        if signals.empty:
            return signals
        with closing(self._connect()) as con:
            have = set(con.execute("SELECT strategy, pair, timeframe, candle_time, signal FROM signals "
                                   "WHERE candle_time >= ?", (_iso(signals.index.min()),)).fetchall())
        keep = [(s.get("strategy") or strategy, s.pair, s.timeframe, _iso(t), s.signal) not in have
                for t, s in signals.iterrows()]
        return signals[keep]

    def read(self, limit: int | None = 100, pair: str | None = None, source: Source | None = None,
             strategy: str | None = None) -> pd.DataFrame:
        """Newest first (by first_seen). `components` comes back as Python lists."""
        where, args = [], []
        if strategy:
            where.append("strategy = ?"), args.append(strategy)
        if pair:
            where.append("pair = ?"), args.append(pair)
        if source:
            where.append("source = ?"), args.append(source)
        sql = "SELECT * FROM signals" + (f" WHERE {' AND '.join(where)}" if where else "")
        sql += " ORDER BY first_seen DESC, candle_time DESC, pair"
        if limit is not None:
            sql += f" LIMIT {int(limit)}"
        with closing(self._connect()) as con:
            df = pd.read_sql_query(sql, con, params=args)
        for c in ("candle_time", "first_seen"):
            df[c] = pd.to_datetime(df[c], utc=True, format="ISO8601")
        df["components"] = [json.loads(x) if x else [] for x in df["components"]]
        return df

    def count(self, strategy: str | None = None, pair: str | None = None, timeframe: str | None = None,
              signal: str | None = None, source: Source | None = "live") -> int:
        """How many signals match (live ones by default: a backfill isn't evidence)."""
        where, args = [], []
        for col, val in (("strategy", strategy), ("pair", pair), ("timeframe", timeframe), ("signal", signal),
                         ("source", source)):
            if val is not None:
                where.append(f"{col} = ?"), args.append(val)
        sql = "SELECT COUNT(*) FROM signals" + (f" WHERE {' AND '.join(where)}" if where else "")
        with closing(self._connect()) as con:
            return con.execute(sql, args).fetchone()[0]

    def counts(self) -> dict[str, int]:
        with closing(self._connect()) as con:
            rows = dict(con.execute("SELECT source, COUNT(*) FROM signals GROUP BY source").fetchall())
        return {"live": rows.get("live", 0), "backfill": rows.get("backfill", 0), "imported": rows.get("imported", 0)}

    # --- export / import (the routes live in the paid add-on) ------------------------------------

    def export_rows(self, strategy: str | None = None, pair: str | None = None, source: Source | None = None,
                    since: str | None = None, until: str | None = None) -> list[dict]:
        """Rows as plain dicts (components as lists), oldest first, for JSON/CSV export."""
        df = self.read(limit=None, pair=pair, source=source, strategy=strategy)
        if since:
            df = df[df["first_seen"] >= pd.Timestamp(since, tz="UTC")]
        if until:
            df = df[df["first_seen"] <= pd.Timestamp(until, tz="UTC")]
        df = df.sort_values("first_seen")
        out = []
        for r in df.to_dict("records"):
            r["candle_time"] = r["candle_time"].isoformat()
            r["first_seen"] = r["first_seen"].isoformat()
            out.append({k: (None if isinstance(v, float) and pd.isna(v) else v) for k, v in r.items()})
        return out

    def import_rows(self, rows: list[dict]) -> dict:
        """Add rows from another log as source = 'imported'. They keep their original first_seen, bid/ask,
        code_version and strategy, but are never mixed into this computer's live record. A row that
        clashes with one already here is skipped (what's here wins)."""
        need = {"strategy", "pair", "timeframe", "candle_time", "signal", "direction", "style", "first_seen",
                "code_version"}
        clean, bad = [], 0
        for r in rows:
            if not isinstance(r, dict) or not need <= set(r):
                bad += 1
                continue
            try:
                comps = r.get("components")
                clean.append((
                    str(r["strategy"]), str(r["pair"]).upper(), str(r["timeframe"]), _iso(r["candle_time"]),
                    str(r["signal"]), int(r["direction"]), str(r["style"]), r.get("verdict"), _float(r.get("score")),
                    r.get("strength_method"), r.get("detail"),
                    comps if isinstance(comps, str) else (json.dumps(comps) if comps is not None else None),
                    _float(r.get("close")), _float(r.get("atr")), _iso(r["first_seen"]), _float(r.get("bid")),
                    _float(r.get("ask")), str(r["code_version"]), "imported"))
            except (TypeError, ValueError):
                bad += 1
        with closing(self._connect()) as con, con:
            before = con.total_changes
            con.executemany(f"INSERT OR IGNORE INTO signals ({', '.join(COLUMNS)}) "
                            f"VALUES ({', '.join('?' * len(COLUMNS))})", clean)
            added = con.total_changes - before
        return {"imported": added, "skipped": len(clean) - added, "invalid": bad}

    # --- forming patterns (logged when first seen, before they confirm) -----------------------------

    def record_forming(self, items: list[dict], first_seen: datetime | None = None,
                       quotes: Mapping[str, tuple[float, float]] | None = None, version: str | None = None) -> int:
        """items: {pattern, pair, timeframe, known_time, side, level, drawing}. Returns how many were NEW."""
        if not items:
            return 0
        seen = _iso(first_seen or datetime.now(timezone.utc))
        version = version or code_version()
        quotes = quotes or {}
        rows = []
        for it in items:
            bid, ask = quotes.get(it["pair"], (None, None))
            rows.append((it["pattern"], it["pair"], it["timeframe"], _iso(it["known_time"]), int(it["side"]), seen,
                         _float(bid), _float(ask), _float(it.get("level")), json.dumps(it.get("drawing")), version))
        with closing(self._connect()) as con, con:
            before = con.total_changes
            con.executemany("INSERT OR IGNORE INTO forming (pattern, pair, timeframe, known_time, side, first_seen, "
                            "bid, ask, level, drawing, code_version) VALUES (?,?,?,?,?,?,?,?,?,?,?)", rows)
            return con.total_changes - before

    def unlogged_forming(self, items: list[dict]) -> list[dict]:
        if not items:
            return []
        with closing(self._connect()) as con:
            have = set(con.execute("SELECT pattern, pair, timeframe, known_time FROM forming").fetchall())
        return [it for it in items if (it["pattern"], it["pair"], it["timeframe"], _iso(it["known_time"])) not in have]

    def read_forming(self, limit: int | None = 100, pair: str | None = None) -> list[dict]:
        sql = "SELECT * FROM forming" + (" WHERE pair = ?" if pair else "") + " ORDER BY first_seen DESC"
        if limit is not None:
            sql += f" LIMIT {int(limit)}"
        with closing(self._connect()) as con:
            con.row_factory = sqlite3.Row
            rows = [dict(r) for r in con.execute(sql, [pair] if pair else [])]
        for r in rows:
            r["drawing"] = json.loads(r["drawing"]) if r.get("drawing") else None
        return rows


def _float(x) -> float | None:
    if x is None:
        return None
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return None if pd.isna(x) else x
