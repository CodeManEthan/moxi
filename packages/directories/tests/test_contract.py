"""The module contract check over this package: imports, dependencies, extras, names."""

import tomllib
from pathlib import Path

from moxi_dev.contract import check

ROOT = Path(__file__).resolve().parents[1]


def test_the_package_keeps_the_module_contract():
    assert [str(finding) for finding in check(ROOT)] == []


def test_the_package_requires_the_core_version_that_provides_times():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    assert "moxi>=0.1.12,<0.2" in project["dependencies"]
