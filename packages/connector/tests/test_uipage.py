"""The connector's page declaration: every declared route over a seeded state folder, and
the page left unannounced."""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path

import pytest
import uipage_kit
from uipage_kit import SECRETS, get_raw, loopback, seed_grants

from moxi import modules
from moxi_connector import module, uipage

SRC = Path(uipage.__file__).parent
#: What no page module may call: the switch set on, a tunnel entry added, a code or a key
#: made. A call matches by the last part of its dotted name; `add` only on tunnel's API.
FORBIDDEN = re.compile(r"(^|\.)(add_grant|add_key|enable|mint|mint_code|mint_key|set_value|"
                       r"turn|write_value)$|(tunnel|api)\.add$")


def page_modules() -> list[Path]:
    return sorted(SRC.glob("uipage*.py"))


def test_the_page_is_not_announced():
    assert not hasattr(module, "PAGE") and not hasattr(module, "COMPONENTS")
    assert "ui" in module.OPTIONAL


def test_the_gate_matrix_passes():
    assert loopback().gate_matrix(uipage.PAGE) is not None


def test_no_declared_route_is_the_gateways_or_confirmed():
    for route in loopback().export(uipage.PAGE)["routes"]:
        assert route["kind"] == "read" and not route["gateway"], route["path"]
    for route in uipage.PAGE.routes:
        assert not route.confirmed and not route.gateway, route.path


@pytest.mark.parametrize("unreadable", [False, True])
def test_no_answer_holds_a_seeded_secret_or_an_exception_text(unreadable):
    if unreadable:
        from moxi_connector import grants

        path = grants.grants_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('{"clients": "' + SECRETS["access"] + '"')
    else:
        seed_grants()
    for route in uipage.PAGE.routes:
        status, body = get_raw(route.path)
        assert status == 200, (route.path, status, body)
        text = body.decode("utf-8")
        for name, value in SECRETS.items():
            assert value not in text, (route.path, name)
        assert "Traceback" not in text and "Error(" not in text
        sent = json.loads(body)
        assert sent["state"] in (uipage.UP, uipage.ERROR) and "today" in sent


@pytest.mark.parametrize("broken_import", [True, False], ids=["import", "check"])
def test_no_answer_exposes_text_from_a_failed_place_check(monkeypatch, broken_import):
    seed_grants()
    lb = loopback()
    monkeypatch.setattr(uipage_kit, "loopback", lambda: lb)
    marker = "private-place-check-detail"
    load = modules.load
    if broken_import:
        exc = ImportError(marker)

        def load_with_broken_ui(name, *, interface=None):
            if name == "ui":
                return modules.Found(name=name, state=modules.BROKEN, reason=str(exc))
            return load(name, interface=interface)

        monkeypatch.setattr(modules, "load", load_with_broken_ui)
        expected = "couldn't load"
    else:
        def check(places):
            raise ValueError(marker)

        ui = load("ui", interface=5)
        monkeypatch.setattr(ui.api, "check", check)
        expected = "can't compare"

    for route in uipage.PAGE.routes:
        status, body = get_raw(route.path)
        assert status == 200, (route.path, status, body)
        assert marker.encode() not in body, route.path
        if route.path == "/api/door":
            got = json.loads(body)
            assert got["state"] == uipage.UP and expected in got["elsewhere"]


def test_no_page_module_sets_the_switch_on_adds_an_entry_or_makes_a_code():
    for path in page_modules():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        called = {ast.unparse(node.func) for node in ast.walk(tree)
                  if isinstance(node, ast.Call)}
        assert called and not {c for c in called if FORBIDDEN.search(c)}, path.name
