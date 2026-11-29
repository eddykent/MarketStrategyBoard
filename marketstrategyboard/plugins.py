"""The plugin socket: how separately installed add-ons (e.g. the paid MarketStrategyBoard Backtest) plug in.

The free app contains NO add-on code, only this loader. An add-on is a separate Python
package that registers itself under the entry-point group `marketstrategyboard.plugins`, e.g. in its
pyproject.toml:

    [project.entry-points."marketstrategyboard.plugins"]
    backtest = "marketstrategyboard_backtest.plugin:plugin"

At startup MarketStrategyBoard asks Python which packages registered there and loads them. If none are
installed, the dashboard shows locked teasers instead. A broken add-on is logged and skipped:
it can never stop the free app from working.

A plugin is any object with:
    name: str                 e.g. "backtest"
    version: str
    features: set[str]        what it provides, e.g. {"track_record"}
    register(app, state)      called once at startup; adds API routes under /api/plugins/<name>/
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from importlib.metadata import entry_points
from typing import Any, Iterable, Protocol, runtime_checkable

log = logging.getLogger(__name__)

GROUP = "marketstrategyboard.plugins"


@runtime_checkable
class Plugin(Protocol):
    name: str
    version: str
    features: set[str]

    def register(self, app: Any, state: Any) -> None: ...


@dataclass
class LoadedPlugins:
    plugins: list[Plugin] = field(default_factory=list)
    errors: dict[str, str] = field(default_factory=dict)   # entry point name -> what went wrong

    def has(self, feature: str) -> bool:
        return any(feature in p.features for p in self.plugins)

    def describe(self) -> list[dict]:
        return [{"name": p.name, "version": p.version, "features": sorted(p.features)} for p in self.plugins]


def discover(eps: Iterable | None = None) -> LoadedPlugins:
    """Load every installed plugin. `eps` lets tests pass fake entry points."""
    found = LoadedPlugins()
    for ep in (eps if eps is not None else entry_points(group=GROUP)):
        try:
            obj = ep.load()
            if not isinstance(obj, Plugin):
                raise TypeError("it isn't an MarketStrategyBoard plugin (needs name, version, features and register())")
            found.plugins.append(obj)
        except Exception as e:  # never let an add-on break the free app
            log.warning("Skipping MarketStrategyBoard plugin %r: %s", ep.name, e)
            found.errors[ep.name] = f"{type(e).__name__}: {e}"
    return found


def register_all(found: LoadedPlugins, app: Any, state: Any) -> None:
    for p in list(found.plugins):
        try:
            p.register(app, state)
        except Exception as e:
            log.warning("MarketStrategyBoard plugin %r failed to start: %s", p.name, e)
            found.plugins.remove(p)
            found.errors[p.name] = f"{type(e).__name__}: {e}"
