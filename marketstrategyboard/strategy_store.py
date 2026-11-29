"""Your own strategies: saved as JSON files, checked before saving, run live when enabled.

Built-in strategies (core, patterns) live inside the package and can't be changed; yours live in a
`strategies` folder next to the candle cache (%LOCALAPPDATA%\\MarketStrategyBoard\\strategies). The
file format is exactly what export/import uses: the strategy (see engine/strategy.py) plus
`format_version` and `enabled`.
"""

from __future__ import annotations

import json
import random
import re
from datetime import datetime, timezone
from pathlib import Path

from marketstrategyboard.engine.strategy import LIVE, STRATEGY_DIR, Strategy, builtin

FORMAT_VERSION = 1
META = ("index", "created")      # set by the store once, never edited (Kept #89)
ID_PATTERN = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")

# Random human-readable names, so a strategy can be referred to ("is Amber Falcon still working?").
# Plain, upbeat words only: nothing that reads like a promise of profit.
ADJECTIVES = ["Amber", "Quiet", "Swift", "Silver", "Crimson", "Patient", "Bold", "Misty", "Golden", "Northern",
              "Steady", "Bright", "Hidden", "Clever", "Gentle", "Rapid", "Lunar", "Solar", "Copper", "Velvet",
              "Polar", "Coastal", "Wandering", "Midnight", "Morning", "Scarlet", "Cobalt", "Emerald", "Iron", "Wild"]
NOUNS = ["Falcon", "Harbour", "Otter", "Comet", "Fox", "Heron", "Lantern", "Meadow", "Anchor", "Badger",
         "Compass", "Kestrel", "Orbit", "Pine", "Raven", "Ridge", "Sparrow", "Tide", "Willow", "Lynx",
         "Beacon", "Canyon", "Nebula", "Pebble", "Quasar", "Robin", "Summit", "Thistle", "Voyager", "Wren"]


class StrategyError(ValueError):
    """A strategy that can't be saved, with a message fit for the user."""


class StrategyStore:
    def __init__(self, folder: Path | str):
        self.folder = Path(folder)

    # --- reading ------------------------------------------------------------------------

    def _path(self, strategy_id: str) -> Path:
        if not ID_PATTERN.fullmatch(strategy_id or ""):
            raise StrategyError("A strategy id uses lowercase letters, digits, - and _ (up to 64)")
        return self.folder / f"{strategy_id}.json"

    def _user_files(self) -> list[Path]:
        return sorted(self.folder.glob("*.json")) if self.folder.is_dir() else []

    def _read(self, path: Path) -> dict:
        with open(path, encoding="utf-8") as f:
            return json.load(f)

    def is_builtin(self, strategy_id: str) -> bool:
        return (STRATEGY_DIR / f"{strategy_id}.json").is_file()

    def get(self, strategy_id: str) -> Strategy:
        """A built-in or user strategy by id. Raises FileNotFoundError if there's no such strategy."""
        if self.is_builtin(strategy_id):
            return builtin(strategy_id)
        try:
            path = self._path(strategy_id)
        except StrategyError:
            raise FileNotFoundError(f"Not a strategy id: {strategy_id!r}") from None
        if not path.is_file():
            raise FileNotFoundError(f"No strategy {strategy_id!r}")
        return Strategy.from_dict(self._read(path))

    def get_file(self, strategy_id: str) -> dict:
        """The exportable file for a strategy (built-ins included, marked as such)."""
        s = self.get(strategy_id)
        if self.is_builtin(strategy_id):
            return {"format_version": FORMAT_VERSION, **s.to_dict(), "enabled": True}
        d = self._read(self._path(strategy_id))
        return {"format_version": FORMAT_VERSION, **s.to_dict(), "enabled": d.get("enabled", False),
                **{k: d[k] for k in META if k in d}}

    def list(self) -> list[dict]:
        """Built-ins first, then yours newest first (by index, Kept #89)."""
        self._number_old_files()
        out = [{**builtin(i).to_dict(), "builtin": True, "enabled": True} for i in LIVE]
        mine = []
        for path in self._user_files():
            try:
                d = self._read(path)
                s = Strategy.from_dict(d)
                mine.append({**s.to_dict(), "builtin": False, "enabled": bool(d.get("enabled", False)),
                             **{k: d[k] for k in META if k in d}})
            except Exception as e:  # a broken file is listed, not fatal
                mine.append({"id": path.stem, "name": path.stem, "builtin": False, "enabled": False,
                             "error": f"{type(e).__name__}: {e}"})
        mine.sort(key=lambda x: (x.get("index") or 0, x["id"]), reverse=True)
        return out + mine

    # --- index and created date (Kept #89, Edward 2026-11-26): set once, never edited -------------------

    def _next_index(self) -> int:
        top = 0
        for path in self._user_files():
            try:
                top = max(top, int(self._read(path).get("index") or 0))
            except (OSError, ValueError, TypeError):
                continue
        return top + 1

    def _number_old_files(self) -> None:
        """Strategies saved before indexes existed: numbered once, oldest file first, created = the file's time."""
        missing = []
        for path in self._user_files():
            try:
                d = self._read(path)
            except (OSError, ValueError):
                continue
            if not d.get("index"):
                missing.append((path.stat().st_mtime, path, d))
        if not missing:
            return
        n = self._next_index()
        for mtime, path, d in sorted(missing, key=lambda x: x[0]):
            d["index"] = n
            d.setdefault("created", datetime.fromtimestamp(mtime, timezone.utc).isoformat(timespec="seconds"))
            n += 1
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8")
            tmp.replace(path)

    def enabled(self) -> list[Strategy]:
        """Your strategies switched on to run live (broken files are skipped)."""
        out = []
        for path in self._user_files():
            try:
                d = self._read(path)
                if d.get("enabled"):
                    out.append(Strategy.from_dict(d))
            except Exception:
                continue
        return out

    def live(self) -> list[Strategy]:
        return [builtin(i) for i in LIVE] + self.enabled()

    # --- writing ------------------------------------------------------------------------------

    def save(self, data: dict, overwrite: bool = False) -> dict:
        """Check and save a strategy. Returns the saved file. Raises StrategyError with a clear message."""
        if not isinstance(data, dict):
            raise StrategyError("A strategy must be a JSON object")
        version = data.get("format_version", FORMAT_VERSION)
        if version > FORMAT_VERSION:
            raise StrategyError(f"This file is from a newer MarketStrategyBoard (format {version}); please update")
        sid = str(data.get("id", "")).strip()
        path = self._path(sid)
        if self.is_builtin(sid):
            raise StrategyError(f"'{sid}' is a built-in strategy; save yours under another id")
        if path.exists() and not overwrite:
            raise FileExistsError(f"A strategy with id '{sid}' already exists")
        body = {k: v for k, v in data.items() if k not in ("format_version", "enabled", "builtin", "error", *META)}
        try:
            strategy = Strategy.from_dict(body)              # every check the engine makes when loading
        except (ValueError, KeyError, TypeError) as e:
            raise StrategyError(f"Can't save this strategy: {e}") from None
        # index and created date: kept from the file being replaced, else new (never taken from the caller)
        old = {}
        if path.exists():
            try:
                old = self._read(path)
            except (OSError, ValueError):
                old = {}
        meta = {"index": old.get("index") or self._next_index(),
                "created": old.get("created") or datetime.now(timezone.utc).isoformat(timespec="seconds")}
        out = {"format_version": FORMAT_VERSION, "index": meta["index"], "created": meta["created"],
               **strategy.to_dict(), "enabled": bool(data.get("enabled", False))}
        self.folder.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
        tmp.replace(path)                                     # never leave a half-written file
        return out

    def delete(self, strategy_id: str) -> None:
        if self.is_builtin(strategy_id):
            raise StrategyError("Built-in strategies can't be deleted")
        path = self._path(strategy_id)
        if not path.exists():
            raise FileNotFoundError(f"No strategy {strategy_id!r}")
        path.unlink()

    # --- names ----------------------------------------------------------------------------------

    def new_name(self, rng: random.Random | None = None) -> dict:
        """A random human-readable name not used yet, and an id made from it."""
        rng = rng or random.Random()
        taken = {s.get("name") for s in self.list()} | {s.get("id") for s in self.list()}
        for _ in range(200):
            name = f"{rng.choice(ADJECTIVES)} {rng.choice(NOUNS)}"
            sid = slug(name)
            if name not in taken and sid not in taken:
                return {"name": name, "id": sid}
        n = 2
        while f"strategy-{n}" in taken:
            n += 1
        return {"name": f"Strategy {n}", "id": f"strategy-{n}"}

    def free_id(self, strategy_id: str) -> str:
        """`strategy_id`, or with -2, -3... added if it's taken (for "keep both" on import)."""
        base, n, sid = strategy_id, 2, strategy_id
        while self.is_builtin(sid) or self._path(sid).exists():
            sid, n = f"{base[:60]}-{n}", n + 1
        return sid


def slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return (s or "strategy")[:64]
