"""The connector's page declaration: every declared route over a seeded state folder, and
the page announced."""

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


def test_the_page_is_announced_among_the_setup_pages_after_services():
    assert module.PAGE == "moxi_connector.uipage:PAGE"
    page = module.COMPONENTS["page"]
    assert (page["script"], page["title"], page["place"], page["group"]) == ("page.js", "Connector", "page",
                                                                             "setup")
    # Services' page is 30 among the setup pages.
    assert page["order"] == 40
    assert "phone_needs" not in page
    assert "ui" in module.OPTIONAL


def test_the_gate_matrix_passes():
    assert loopback().gate_matrix(uipage.PAGE) is not None


def test_no_declared_route_is_the_gateways_or_confirmed():
    for route in loopback().export(uipage.PAGE)["routes"]:
        assert route["kind"] in ("read", "act") and not route["gateway"], route["path"]
    for route in uipage.PAGE.routes:
        assert not route.confirmed and not route.gateway, route.path
    assert {r.path for r in uipage.PAGE.routes if r.kind == "act"} == {
        "/api/check", "/api/revoke", "/api/shut-off"}


JOB = "0123456789abcdef0123456789abcdef"


@pytest.fixture
def jobs(monkeypatch):
    from moxi_connector import uipageacts

    lb = loopback()
    runner = lb.jobs.Jobs(lb.busy, name="moxi.connector.page.test")
    monkeypatch.setattr(uipageacts, "JOBS", runner)
    yield runner
    runner.close()


def answers(runner=None):
    """`(path, status, body)` for every declared route: each read, the status of the job
    the acts ran, and each act."""
    for n, route in enumerate(r for r in uipage.PAGE.routes if r.kind == "act"):
        body = {"job": f"{n:x}" + JOB[1:],
                **({"grant": "0a0b0c0d"} if "grant" in route.body else {})}
        status, sent = uipage_kit.post(route.path, body)
        yield route.path, status, json.dumps(sent).encode("utf-8")
    if runner is not None:
        runner.close()
    for route in uipage.PAGE.routes:
        if route.kind == "read":
            query = {"job": JOB} if "job" in route.query else {}
            yield (route.path, *get_raw(route.path, **query))


@pytest.mark.parametrize("unreadable", [False, True])
def test_no_answer_holds_a_seeded_secret_or_an_exception_text(config_file, jobs, monkeypatch,
                                                              unreadable):
    from moxi_connector import uipagehandlers

    config_file("enabled = true\n")
    monkeypatch.setattr(uipagehandlers, "elsewhere", lambda: None)
    if unreadable:
        from moxi_connector import grants

        path = grants.grants_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('{"clients": "' + SECRETS["access"] + '"')
    else:
        seed_grants()
    for path, status, body in answers(jobs):
        assert status in (200, 202), (path, status, body)
        text = body.decode("utf-8")
        for name, value in SECRETS.items():
            assert value not in text, (path, name)
        assert "Traceback" not in text and "Error(" not in text
        sent = json.loads(body)
        assert status == 202 or (sent["state"] in (uipage.UP, uipage.ERROR)
                                 and "today" in sent), path


@pytest.mark.parametrize("broken_import", [True, False], ids=["import", "check"])
def test_no_answer_exposes_text_from_a_failed_place_check(jobs, monkeypatch, broken_import):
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

    for path, status, body in answers(jobs):
        assert status in (200, 422), (path, status, body)
        assert marker.encode() not in body, path
        if path == "/api/door":
            got = json.loads(body)
            assert got["state"] == uipage.UP and expected in got["elsewhere"]
        elif status == 422:
            assert expected in json.loads(body)["refused"], path


def test_no_page_module_sets_the_switch_on_adds_an_entry_or_makes_a_code():
    for path in page_modules():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        called = {ast.unparse(node.func) for node in ast.walk(tree)
                  if isinstance(node, ast.Call)}
        assert called and not {c for c in called if FORBIDDEN.search(c)}, path.name
