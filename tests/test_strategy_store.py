import json
import random

import pytest
from fastapi.testclient import TestClient

from forexstrategyboard.api import create_app
from forexstrategyboard.plugins import LoadedPlugins
from forexstrategyboard.strategy_store import StrategyError, StrategyStore, slug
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
