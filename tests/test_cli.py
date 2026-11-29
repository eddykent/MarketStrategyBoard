"""Run every command end to end against a temporary cache (no network).
Added after a missing import in the `signals` command slipped past the engine tests."""

import pytest

from marketstrategyboard.__main__ import main
from marketstrategyboard.data import CandleCache
from tests.test_engine import all_pairs


@pytest.fixture()
def settings_file(tmp_path, monkeypatch):
    cache = CandleCache(tmp_path / "cache")
    for pair, df in all_pairs(periods=4 * 24 * 20).items():
        cache.save(pair, df)
    path = tmp_path / "settings.toml"
    cache_dir = str(tmp_path / "cache").replace("\\", "/")
    path.write_text(f'[data]\nprovider = "csv"\ncache_folder = "{cache_dir}"\n', encoding="utf-8")
    monkeypatch.setenv("MARKETSTRATEGYBOARD_SETTINGS", str(path))
    return path


@pytest.mark.parametrize("argv, expect", [
    (["info"], "28/28 pairs"),
    (["show", "EURUSD", "-n", "3"], "candles from"),
    (["strength"], "Currency strength (RSI"),
    (["strength", "--method", "stoch"], "Currency strength (STOCH"),
    (["signals", "--bars", "5"], "signal(s)"),
    (["signals", "--agree"], "signal(s)"),
])
def test_commands_run(settings_file, capsys, argv, expect):
    assert main(argv) == 0
    assert expect in capsys.readouterr().out


def test_show_unknown_cache_pair_is_friendly(settings_file, tmp_path, capsys):
    (tmp_path / "cache" / "15m" / "GBPUSD.parquet").unlink()
    assert main(["show", "GBPUSD"]) == 1
    assert "python -m marketstrategyboard update GBPUSD" in capsys.readouterr().out
