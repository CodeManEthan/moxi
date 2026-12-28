"""The module contract check over this package: imports, dependencies, extras, names."""

from pathlib import Path

from moxi import modules
from moxi_dev.contract import check
from moxi_repo import api

ROOT = Path(__file__).resolve().parents[1]


def test_the_package_keeps_the_module_contract():
    assert [str(finding) for finding in check(ROOT)] == []


def test_interface_6_exposes_the_push_scanner():
    found = modules.load("repo", interface=6)
    assert found.state == modules.PRESENT
    assert found.api is api
    assert callable(found.api.scan_push)
