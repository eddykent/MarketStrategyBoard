import json
import random

import pytest
from fastapi.testclient import TestClient

from marketstrategyboard.api import create_app
from marketstrategyboard.plugins import LoadedPlugins
from marketstrategyboard.strategy_store import StrategyError, StrategyStore, slug
from tests.test_api import state  # noqa: F401  (fixture)

MINE = {"id": "rsi-dip", "name": "RSI dip in an uptrend", "enabled": True,
        "triggers": [{"name": "RSI dip", "mirror_name": "RSI pop", "when": "RSI(14) crosses_below 30",
                      "style": "reversal"}],
        "filters": [{"when": "close above EMA(200)", "timeframe": "next"}],
        "exits": {"stop": {"atr": 1.5}, "target": {"rr": 2}}}


def test_save_get_list_and_enabled(tmp_path):
    store = StrategyStore(tmp_path)
    saved = store.save(MINE)
    assert saved["format_version"] == 1 and saved["enabled"] is True
    assert json.loads((tmp_path / "rsi-dip.json").read_text(encoding="utf-8"))["id"] == "rsi-dip"
    s = store.get("rsi-dip")
    assert s.name == "RSI dip in an uptrend" and s.exits["target"] == {"rr": 2} and len(s.filters) == 1
    ids = [x["id"] for x in store.list()]
    assert ids[:2] == ["core", "patterns"] and "rsi-dip" in ids
    assert [x.id for x in store.live()] == ["core", "patterns", "rsi-dip"]
    store.save({**MINE, "enabled": False}, overwrite=True)
    assert [x.id for x in store.live()] == ["core", "patterns"]


@pytest.mark.parametrize("change, error, message", [
    ({"id": "core"}, StrategyError, "built-in"),
    ({"id": "Bad Id!"}, StrategyError, "lowercase"),
    ({"triggers": []}, StrategyError, "no triggers"),
    ({"filters": [{"when": "Wobble(3) above 1"}]}, StrategyError, "Unknown indicator"),
    ({"exits": {"stop": {"rr": 2}}}, StrategyError, "reward:risk"),
    ({"format_version": 99}, StrategyError, "newer"),
])
def test_bad_strategies_are_refused_with_a_reason(tmp_path, change, error, message):
    with pytest.raises(error, match=message):
        StrategyStore(tmp_path).save({**MINE, **change})


def test_clashes_need_overwrite_and_keep_both_gets_a_free_id(tmp_path):
    store = StrategyStore(tmp_path)
    store.save(MINE)
    with pytest.raises(FileExistsError):
        store.save(MINE)
    assert store.free_id("rsi-dip") == "rsi-dip-2"
    assert store.free_id("core") == "core-2"


def test_builtins_cant_be_deleted_and_broken_files_are_listed_not_fatal(tmp_path):
    store = StrategyStore(tmp_path)
    with pytest.raises(StrategyError):
        store.delete("core")
    (tmp_path / "broken.json").write_text("{not json", encoding="utf-8")
    broken = next(x for x in store.list() if x["id"] == "broken")
    assert "error" in broken and store.enabled() == []


def test_random_names_are_readable_unique_and_safe(tmp_path):
    store = StrategyStore(tmp_path)
    n = store.new_name(random.Random(1))
    assert len(n["name"].split()) == 2 and n["id"] == slug(n["name"])
    assert not any(w in n["name"].lower() for w in ("win", "profit", "sure", "guaranteed"))


def test_api_builder_round_trip(state, tmp_path):  # noqa: F811
    with TestClient(create_app(state, auto_refresh=False, static_dir=None, plugins=LoadedPlugins())) as c:
        assert c.post("/api/strategies", json={"strategy": MINE}).status_code == 200
        assert c.post("/api/strategies", json={"strategy": MINE}).status_code == 409          # clash
        copy = c.post("/api/strategies", json={"strategy": MINE, "keep_both": True}).json()
        assert copy["id"] == "rsi-dip-2" and copy["name"].endswith("(copy)")
        # Kept #80: keep_both with a free id is not a copy (the finder's Save always asks to keep both)
        fresh = c.post("/api/strategies", json={"strategy": {**MINE, "id": "fresh-find", "name": "Fresh Find"},
                                                "keep_both": True}).json()
        assert fresh["id"] == "fresh-find" and fresh["name"] == "Fresh Find"
        assert c.delete("/api/strategies/fresh-find").status_code == 200
        bad = c.post("/api/strategies", json={"strategy": {**MINE, "id": "x", "triggers": []}})
        assert bad.status_code == 422 and "no triggers" in bad.json()["detail"]
        exported = c.get("/api/strategies/rsi-dip", params={"download": True})
        assert "attachment" in exported.headers["content-disposition"]
        assert json.loads(exported.text)["exits"]["target"] == {"rr": 2}
        listed = [s["id"] for s in c.get("/api/strategies").json()["strategies"]]
        assert {"core", "patterns", "rsi-dip", "rsi-dip-2"} <= set(listed)
        assert "name" in c.get("/api/strategies/new-name").json()
        sig = c.get("/api/signals", params={"bars": 50}).json()["signals"]
        assert {"rsi-dip", "rsi-dip-2"} & {s["strategy"] for s in sig}                      # running live
        assert c.delete("/api/strategies/rsi-dip-2").status_code == 200
        assert c.delete("/api/strategies/core").status_code == 422
        assert c.get("/api/strategies/nope").status_code == 404


def test_index_and_created_are_set_once_and_listed_newest_first(tmp_path):
    """Kept #89 (Edward, 2026-11-26): an index and a created date on every strategy, never edited; newest first."""
    import os
    store = StrategyStore(tmp_path)
    a = store.save({**MINE, "id": "a", "index": 99, "created": "1999-01-01"})      # the caller can't choose them
    assert a["index"] == 1 and a["created"] != "1999-01-01"
    b = store.save({**MINE, "id": "b"})
    again = store.save({**MINE, "id": "a", "name": "Renamed", "index": 7, "created": "x"}, overwrite=True)
    assert (again["index"], again["created"]) == (1, a["created"]) and again["name"] == "Renamed"
    mine = [x for x in store.list() if not x["builtin"]]
    assert [x["id"] for x in mine] == ["b", "a"] and mine[0]["index"] == b["index"] == 2
    assert store.get_file("a")["index"] == 1


def test_old_files_get_numbered_oldest_first(tmp_path):
    import os
    import time
    for i, sid in enumerate(["old", "older"]):
        p = tmp_path / f"{sid}.json"
        p.write_text(json.dumps({**MINE, "id": sid}), encoding="utf-8")
        os.utime(p, (time.time() - (i + 1) * 3600,) * 2)                        # "older" is the older file
    mine = [x for x in StrategyStore(tmp_path).list() if not x["builtin"]]
    assert [(x["id"], x["index"]) for x in mine] == [("old", 2), ("older", 1)]
    assert all(x["created"] for x in mine)
    assert json.loads((tmp_path / "old.json").read_text())["index"] == 2          # written once, stays
