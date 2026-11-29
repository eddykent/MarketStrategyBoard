from pathlib import Path

import pytest

from marketstrategyboard.config import Settings, load_settings

ROOT = Path(__file__).resolve().parent.parent


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "settings.toml"
    path.write_text(text, encoding="utf-8")
    return path


def test_example_settings_file_loads():
    s = load_settings(ROOT / "settings.example.toml")
    assert s.provider == "csv"
    assert s.base_timeframe == "15m"
    assert s.oanda_token == ""


def test_defaults_when_no_file(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("MARKETSTRATEGYBOARD_SETTINGS", str(tmp_path / "missing.toml"))
    monkeypatch.setattr("marketstrategyboard.config.user_config_dir", lambda *a, **k: str(tmp_path / "nope"))
    s = load_settings()
    assert s == Settings()


def test_oanda_without_token_is_rejected(tmp_path):
    with pytest.raises(ValueError, match="no token"):
        load_settings(write(tmp_path, '[data]\nprovider = "oanda"\n'))


def test_bad_timeframe_is_rejected(tmp_path):
    with pytest.raises(ValueError, match="base_timeframe"):
        load_settings(write(tmp_path, '[data]\nbase_timeframe = "7m"\n'))


def test_token_never_appears_in_repr(tmp_path):
    s = load_settings(write(tmp_path, '[data]\nprovider = "oanda"\n[oanda]\ntoken = "SECRET-123"\n'))
    assert s.oanda_token == "SECRET-123"
    assert "SECRET-123" not in repr(s)
    assert "SECRET-123" not in str(s)
