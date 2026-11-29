"""Guard tests: paid add-on code must never end up in the free MarketStrategyBoard.

The paid features (track records, accuracy, backtests) live in a separate private package,
marketstrategyboard-backtest, which plugs in through marketstrategyboard/plugins.py. These tests fail if any of it
leaks into this repo, its dependencies, or the package that gets shipped.
"""

import re
import subprocess
import sys
import tomllib
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = ROOT / "marketstrategyboard"
ADD_ON = re.compile(r"^\s*(import|from)\s+marketstrategyboard_backtest\b", re.MULTILINE)
PAID_NAMES = re.compile(r"(backtest|track_?record|licen[cs]e_?key)", re.IGNORECASE)


def python_files():
    return [p for p in PACKAGE.rglob("*.py") if "__pycache__" not in p.parts]


def test_free_code_never_imports_the_add_on():
    offenders = [str(p.relative_to(ROOT)) for p in python_files() if ADD_ON.search(p.read_text(encoding="utf-8"))]
    assert offenders == [], f"These free files import the paid add-on: {offenders}"


def test_no_paid_modules_in_the_free_package():
    offenders = [str(p.relative_to(ROOT)) for p in PACKAGE.rglob("*")
                 if PAID_NAMES.search(p.name) and "__pycache__" not in p.parts and "static" not in p.parts]
    assert offenders == [], f"These look like paid add-on files inside the free package: {offenders}"


def test_add_on_is_not_a_dependency():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    deps = project.get("dependencies", []) + sum(project.get("optional-dependencies", {}).values(), [])
    assert not [d for d in deps if "backtest" in d.lower()]


def test_add_on_folder_is_not_inside_this_repo():
    assert not (ROOT / "marketstrategyboard_backtest").exists() and not (ROOT / "marketstrategyboard-backtest").exists()


@pytest.mark.slow
def test_shipped_wheel_contains_no_add_on_code(tmp_path):
    """Build the real wheel (what buyers would install) and look inside it."""
    out = subprocess.run([sys.executable, "-m", "pip", "wheel", "--no-deps", "--no-build-isolation", "-q",
                          "-w", str(tmp_path), str(ROOT)], capture_output=True, text=True, timeout=300)
    assert out.returncode == 0, out.stderr[-2000:]
    wheel = next(tmp_path.glob("marketstrategyboard-*.whl"))
    names = zipfile.ZipFile(wheel).namelist()
    assert any(n.startswith("marketstrategyboard/") for n in names)
    assert not [n for n in names if n.startswith("marketstrategyboard_backtest")]
    assert not [n for n in names if PAID_NAMES.search(Path(n).name)]
    assert not [n for n in names if "settings.toml" in n or n.endswith(".sqlite")]   # no secrets or data
