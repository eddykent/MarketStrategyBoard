"""The plugin socket (marketstrategyboard/plugins.py), tested with fake add-ons so no real one is needed."""

from fastapi.testclient import TestClient

from marketstrategyboard.api import create_app
from marketstrategyboard.plugins import LoadedPlugins, discover
from tests.test_api import state  # noqa: F401  (fixture)


class FakeEntryPoint:
    def __init__(self, name, obj=None, error=None):
        self.name, self._obj, self._error = name, obj, error

    def load(self):
        if self._error:
            raise self._error
        return self._obj


class GoodPlugin:
    name, version, features = "fake", "1.2.3", {"track_record"}

    def __init__(self):
        self.registered = False

    def register(self, app, state):
        self.registered = True

        @app.get("/api/plugins/fake/hello")
        def hello():
            return {"hello": "from the add-on"}


class FailsToStart(GoodPlugin):
    name = "grumpy"

    def register(self, app, state):
        raise RuntimeError("licence key missing")


def test_no_plugins_installed_is_fine():
    found = discover([])
    assert found.plugins == [] and not found.has("track_record") and found.describe() == []


def test_loads_a_good_plugin_and_skips_broken_ones():
    good = GoodPlugin()
    found = discover([FakeEntryPoint("good", good),
                      FakeEntryPoint("missing", error=ModuleNotFoundError("No module named 'x'")),
                      FakeEntryPoint("not_a_plugin", object())])
    assert found.plugins == [good]
    assert set(found.errors) == {"missing", "not_a_plugin"}
    assert found.has("track_record") and found.describe() == [
        {"name": "fake", "version": "1.2.3", "features": ["track_record"]}]


def test_free_app_without_add_on_shows_the_locked_teaser(state):  # noqa: F811
    with TestClient(create_app(state, auto_refresh=False, static_dir=None, plugins=LoadedPlugins())) as c:
        assert c.get("/api/status").json()["plugins"] == []
        stats = c.get("/api/strategy-stats", params={"strategy": "core", "pair": "eurusd"}).json()
        assert stats["track_record"] == "locked" and stats["logged"] == 0
        assert c.get("/api/plugins/fake/hello").status_code == 404


def test_add_on_routes_and_features_appear_when_installed(state, tmp_path):  # noqa: F811
    good = GoodPlugin()
    web = tmp_path / "static"
    web.mkdir()
    (web / "index.html").write_text("<h1>dashboard</h1>", encoding="utf-8")
    app = create_app(state, auto_refresh=False, static_dir=web, plugins=discover([FakeEntryPoint("good", good)]))
    with TestClient(app) as c:
        assert good.registered
        assert c.get("/api/plugins/fake/hello").json() == {"hello": "from the add-on"}  # not swallowed by the dashboard
        assert c.get("/api/status").json()["plugins"][0]["name"] == "fake"
        assert c.get("/api/strategy-stats").json()["track_record"] == "available"


def test_a_plugin_that_fails_to_start_is_dropped_not_fatal(state):  # noqa: F811
    found = discover([FakeEntryPoint("grumpy", FailsToStart())])
    with TestClient(create_app(state, auto_refresh=False, static_dir=None, plugins=found)) as c:
        assert c.get("/api/status").status_code == 200
        assert c.get("/api/status").json()["plugins"] == []
        assert "licence key missing" in found.errors["grumpy"]


def test_strategy_stats_counts_live_signals_only(state, tmp_path):  # noqa: F811
    import pandas as pd

    from marketstrategyboard.signallog import SignalLog
    from tests.test_signallog import T0, sig
    state.signal_log = SignalLog(tmp_path / "log.sqlite")
    state.signal_log.record(pd.concat([sig(), sig(tf="1h")]), "live", first_seen=T0)
    state.signal_log.record(sig(time="2026-11-01 08:45"), "backfill", first_seen=T0)
    with TestClient(create_app(state, auto_refresh=False, static_dir=None, plugins=LoadedPlugins())) as c:
        assert c.get("/api/strategy-stats", params={"pair": "EURUSD"}).json()["logged"] == 2
        assert c.get("/api/strategy-stats", params={"pair": "EURUSD", "timeframe": "1h"}).json()["logged"] == 1
        assert c.get("/api/strategy-stats", params={"strategy": "other"}).json()["logged"] == 0
