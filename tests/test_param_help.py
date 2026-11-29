"""Kept #88: every indicator setting has a plain-words tooltip."""
from marketstrategyboard.engine.param_help import BY_INDICATOR, help_for
from marketstrategyboard.engine.registry import INDICATORS


def test_every_setting_of_every_indicator_is_explained():
    missing = [f"{i.name}.{p}" for i in INDICATORS.values() for p, t in help_for(i.name, i.params or {}).items() if not t]
    assert missing == []


def test_overrides_name_real_settings():
    by_name = {i.name: i for i in INDICATORS.values()}
    bad = [k for k in BY_INDICATOR if k[0] not in by_name or k[1] not in (by_name[k[0]].params or {})]
    assert bad == []
