"""The module snapshot, the shell's own routes, its health and its announcement.

The shell tests run a real shell on a real listener with the snapshot on, over test page
modules in a site directory on `PYTHONPATH` (the starter tests' helpers).
"""

from __future__ import annotations

import asyncio
import json
import os
import socket
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

import pytest
from moxi import catalogue as core_catalogue
from moxi import files, modules
from moxi.paths import Layout
from moxi_dev.testing import PROC_WAIT_S
from moxi_ui.loopback.api import call, read_runtime, write_runtime

from moxi_ui import health, listen
from moxi_ui.page import PAGE
from moxi_ui.serve import Shell
from moxi_ui.snapshot import FIRST_WAIT, ModuleSnapshot, check_components, modules_value
from test_starter import _module

ASSETS = ["page.js", "today.js"]


def _ok(**extra):
    return {"script": "today.js", "title": "Today", "doc": "One line", "contract": 1,
            "place": "block", **extra}


@pytest.mark.parametrize("name, decl, reason", [
    ("Bad", _ok(), "lower-case words"),
    ("today", _ok(script="nope.js"), "not an asset"),
    ("today", _ok(title="two\nlines"), "title is not one line"),
    ("today", _ok(contract=2), "upgrade moxi-ui"),
    ("today", _ok(contract=True), "not a version number"),
    ("today", _ok(place="side"), "its place is"),
    ("today", _ok(place="page"), "only the component named page"),
    ("page", _ok(script="page.js"), "only the component named page"),
    ("today", _ok(attributes={"Day": {"type": "string"}}), "lower-case attribute"),
    ("today", _ok(attributes={"day": {"type": "date"}}), "has type"),
    ("today", _ok(attributes={"day": {"type": "enum"}}), "needs values"),
    ("today", _ok(attributes={"day": {"type": "int", "values": ["a"]}}), "only an enum"),
    ("today", _ok(attributes={"day": {"type": "int", "required": "yes"}}), "required"),
    ("today", _ok(home=True, attributes={"day": {"type": "int", "required": True}}),
     "required attribute"),
])
def test_a_component_breaking_a_rule_is_refused_with_the_reason(name, decl, reason):
    placed, refused = check_components("usage", {name: decl}, has_page=True, assets=ASSETS)
    assert placed == [] and reason in refused[0]["reason"]


def test_good_components_are_placed_and_a_module_without_a_page_places_none():
    decl = {"page": _ok(script="page.js", place="page"),
            "today": _ok(home=True, future_field=1,
                         attributes={"day": {"type": "enum", "values": ["a", "b"]}})}
    placed, refused = check_components("usage", decl, has_page=True, assets=ASSETS)
    assert refused == [] and [c["element"] for c in placed] == ["moxi-usage-page",
                                                                 "moxi-usage-today"]
    assert placed[1]["url"] == "/m/usage/today.js" and placed[1]["attributes"][0]["values"] == ["a", "b"]
    assert check_components("usage", decl, has_page=True, assets=None)[0] == []
    placed, refused = check_components("usage", decl, has_page=False, assets=ASSETS)
    assert placed == [] and "declares no PAGE" in refused[0]["reason"]


def _one(decl, name="today"):
    placed, refused = check_components("usage", {name: decl}, has_page=True, assets=ASSETS)
    assert refused == []
    return placed[0]


def test_a_page_keeps_its_group_and_order_and_a_wrong_one_reads_as_the_default():
    def page(**extra):
        return _one(_ok(script="page.js", place="page", **extra), name="page")

    kept = page(group="daily", order=0)
    assert (kept["group"], kept["order"], kept["home_as"]) == ("daily", 0, None)
    assert (page(order=999)["order"], page(group="setup")["group"]) == (999, "setup")
    absent = page()
    assert (absent["group"], absent["order"]) == ("setup", 500)
    for group in ("Daily", "dayly", "", 3, None, ["daily"]):
        assert page(group=group, order=7)["group"] == "setup"
    for order in (-1, 1000, 2.0, "10", True, None, [1]):
        assert page(group="daily", order=order)["order"] == 500


def test_a_page_keeps_the_modules_that_take_it_out_of_the_band_and_a_wrong_value_reads_as_none():
    def page(**extra):
        return _one(_ok(script="page.js", place="page", **extra), name="page")

    assert page(band_unless=["sessions"])["band_unless"] == ["sessions"]
    assert page(band_unless=("sessions", "memory", "sessions"))["band_unless"] == ["sessions", "memory"]
    assert page()["band_unless"] == []
    for wrong in ("sessions", ["Sessions"], ["sessions", 3], [""], {"sessions": True}, True, None):
        assert page(band_unless=wrong)["band_unless"] == []
    assert _one(_ok(home=True, band_unless=["sessions"]))["band_unless"] is None


@pytest.mark.parametrize("home_as", ["main", "row", "agents", "projects", "tools", "log"])
def test_a_home_block_keeps_its_home_as_and_order(home_as):
    kept = _one(_ok(home=True, home_as=home_as, order=10))
    assert (kept["home_as"], kept["order"], kept["group"]) == (home_as, 10, None)
    assert _one(_ok(home=True, home_as=home_as))["order"] == 500
    assert _one(_ok(home=True, home_as=home_as, order="first"))["order"] == 500


def test_a_component_the_fields_do_not_apply_to_carries_none():
    plain = _one(_ok(home=True, group="daily", order=3))
    assert (plain["home_as"], plain["group"], plain["order"]) == (None, None, None)
    assert _one(_ok(home=True, home_as=None))["home_as"] is None


@pytest.mark.parametrize("decl, reason", [
    (_ok(home=True, home_as="side"), "its home_as is 'side'"),
    (_ok(home=True, home_as=True), "its home_as is True"),
    (_ok(home=True, home_as=["row"]), "its home_as is"),
    (_ok(home_as="row"), "not a block placed at home"),
    (_ok(home=False, home_as="main"), "not a block placed at home"),
    (_ok(home=True, home_as="row", place="inline"), "not a block placed at home"),
])
def test_a_home_as_that_does_not_fit_refuses_the_component(decl, reason):
    placed, refused = check_components("usage", {"today": decl}, has_page=True, assets=ASSETS)
    assert placed == [] and reason in refused[0]["reason"]


@pytest.mark.parametrize("side", ["left", "right"])
def test_a_panel_block_keeps_its_side_order_and_icon(side):
    kept = _one(_ok(panel=side, order=20, icon="start"))
    assert (kept["panel"], kept["order"], kept["icon"], kept["home_as"]) == (side, 20, "start", None)
    assert _one(_ok(panel=side))["order"] == 500
    assert _one(_ok(panel=side))["icon"] is None
    for wrong in ("Start", "two words", 3, ""):
        assert _one(_ok(panel=side, icon=wrong))["icon"] is None
    plain = _one(_ok(icon="start"))
    assert (plain["panel"], plain["icon"]) == (None, None)


@pytest.mark.parametrize("decl, reason", [
    (_ok(panel="top"), "its panel is 'top'"),
    (_ok(panel=True), "its panel is True"),
    (_ok(panel="left", place="inline"), "it has panel but is not a block"),
    (_ok(panel="right", home=True, home_as="row"), "it also has home_as"),
    (_ok(panel="right", attributes={"key": {"type": "string", "required": True}}), "has a required attribute"),
])
def test_a_panel_that_does_not_fit_refuses_the_component(decl, reason):
    placed, refused = check_components("usage", {"today": decl}, has_page=True, assets=ASSETS)
    assert placed == [] and reason in refused[0]["reason"]


_PIN_ATTRIBUTES = {"key": {"type": "string", "doc": "the pin's key"},
                   "find": {"type": "string", "doc": "the text to find things by"}}


def test_a_block_that_declares_a_pin_kind_keeps_it_and_its_icon():
    kept = _one(_ok(pin_kind="work-session", icon="start", attributes=_PIN_ATTRIBUTES))
    assert (kept["pin_kind"], kept["icon"], kept["order"], kept["home"]) == ("work-session", "start", None, False)
    assert sorted(item["name"] for item in kept["attributes"]) == ["find", "key"]
    assert _one(_ok(pin_kind="round", attributes=_PIN_ATTRIBUTES))["icon"] is None
    for wrong in ("Start", "two words", 3, ""):
        assert _one(_ok(pin_kind="round", icon=wrong, attributes=_PIN_ATTRIBUTES))["icon"] is None
    more = {**_PIN_ATTRIBUTES, "dense": {"type": "bool"}}
    assert _one(_ok(pin_kind="round", attributes=more))["pin_kind"] == "round"
    assert _one(_ok(pin_kind="a" * 32, attributes=_PIN_ATTRIBUTES))["pin_kind"] == "a" * 32


def test_every_other_component_carries_pin_kind_as_null():
    for decl in (_ok(), _ok(home=True), _ok(home=True, home_as="row"), _ok(panel="left", icon="start"),
                 _ok(icon="start"), _ok(pin_kind=None)):
        assert _one(decl)["pin_kind"] is None
    assert _one(_ok(icon="start"))["icon"] is None


@pytest.mark.parametrize("decl, reason", [
    (_ok(pin_kind="Two words", attributes=_PIN_ATTRIBUTES),
     "its pin_kind is 'Two words', not lower-case words joined by hyphens"),
    (_ok(pin_kind=True, attributes=_PIN_ATTRIBUTES), "its pin_kind is True, not lower-case"),
    (_ok(pin_kind="", attributes=_PIN_ATTRIBUTES), "its pin_kind is '', not lower-case"),
    (_ok(pin_kind="a" * 33, attributes=_PIN_ATTRIBUTES), "longer than 32 characters"),
    (_ok(pin_kind="round", place="inline", attributes=_PIN_ATTRIBUTES), "it has pin_kind but is not a block"),
    (_ok(pin_kind="round", home=True, attributes=_PIN_ATTRIBUTES), "it also has home, home_as or panel"),
    (_ok(pin_kind="round", home=True, home_as="row", attributes=_PIN_ATTRIBUTES), "it also has home"),
    (_ok(pin_kind="round", panel="left", attributes=_PIN_ATTRIBUTES), "it also has home, home_as or panel"),
    (_ok(pin_kind="round"), "it has pin_kind but no string attribute key"),
    (_ok(pin_kind="round", attributes={"key": _PIN_ATTRIBUTES["key"]}), "no string attribute find"),
    (_ok(pin_kind="round", attributes={**_PIN_ATTRIBUTES, "key": {"type": "int"}}), "no string attribute key"),
    (_ok(pin_kind="round", attributes={**_PIN_ATTRIBUTES, "find": {"type": "string", "required": True}}),
     "it has pin_kind but has a required attribute"),
    (_ok(pin_kind="round", attributes={**_PIN_ATTRIBUTES, "row": {"type": "string", "required": True}}),
     "has a required attribute"),
])
def test_a_pin_kind_that_does_not_fit_refuses_the_component(decl, reason):
    placed, refused = check_components("usage", {"today": decl}, has_page=True, assets=ASSETS)
    assert placed == [] and reason in refused[0]["reason"]


@pytest.mark.parametrize("about", ["session", "harness"])
def test_a_facts_component_and_a_row_keep_what_they_are_about_as_a_list(about):
    facts = _one(_ok(home=True, home_as="facts", about=about, order=40))
    assert (facts["home_as"], facts["about"], facts["order"]) == ("facts", [about], 40)
    assert _one(_ok(home=True, home_as="facts", about=about))["order"] == 500
    row = _one(_ok(home=True, home_as="row", about=about))
    assert (row["home_as"], row["about"]) == ("row", [about])


@pytest.mark.parametrize("home_as", ["facts", "row", "agents", "projects", "tools", "log"])
def test_about_may_list_both_kinds_in_the_order_given(home_as):
    kept = _one(_ok(home=True, home_as=home_as, about=["session", "harness"]))
    assert kept["about"] == ["session", "harness"]
    assert _one(_ok(home=True, home_as=home_as, about=["harness"]))["about"] == ["harness"]


def test_a_refused_component_carries_its_title_and_the_home_as_it_declared():
    _, refused = check_components("usage", {"today": _ok(home=True, home_as="tools", about="project"),
                                            "later": _ok(title="two\nlines", home=True, home_as="row"),
                                            "odd": _ok(home=True, home_as="side", place="inline")},
                                  has_page=True, assets=ASSETS)
    by_name = {item["name"]: item for item in refused}
    assert (by_name["today"]["title"], by_name["today"]["home_as"]) == ("Today", "tools")
    assert (by_name["later"]["title"], by_name["later"]["home_as"]) == (None, "row")
    assert (by_name["odd"]["title"], by_name["odd"]["home_as"]) == ("Today", None)
    _, refused = check_components("usage", {"today": _ok()}, has_page=False, assets=ASSETS)
    assert (refused[0]["title"], refused[0]["home_as"]) == ("Today", None)


def test_a_component_with_no_about_carries_none():
    assert _one(_ok(home=True, home_as="row"))["about"] is None
    assert _one(_ok(home=True, home_as="main", about=None))["about"] is None
    assert _one(_ok(home=True))["about"] is None


@pytest.mark.parametrize("decl, reason", [
    (_ok(home=True, home_as="facts"), "reports facts on Home but has no about"),
    (_ok(home=True, home_as="facts", about=None), "reports facts on Home but has no about"),
    (_ok(home=True, home_as="facts", about="project"), "its about is 'project', not one of harness, session"),
    (_ok(home=True, home_as="row", about="Session"), "its about is 'Session'"),
    (_ok(home=True, home_as="row", about=[]), "its about is []"),
    (_ok(home=True, home_as="row", about=["session", "project"]), "its about is"),
    (_ok(home=True, home_as="row", about=["session", "session"]), "names a kind twice"),
    (_ok(home=True, home_as="row", about={"session": True}), "its about is"),
    (_ok(home=True, home_as="main", about="session"), "not a facts, row or section component on Home"),
    (_ok(home=True, about="session"), "not a facts, row or section component on Home"),
    (_ok(about="harness"), "not a facts, row or section component on Home"),
    (_ok(home_as="facts", about="session"), "not a block placed at home"),
    (_ok(home=True, home_as="facts", about="session", place="inline"), "not a block placed at home"),
])
def test_an_about_that_does_not_fit_refuses_the_component(decl, reason):
    placed, refused = check_components("usage", {"today": decl}, has_page=True, assets=ASSETS)
    assert placed == [] and reason in refused[0]["reason"]


def test_the_modules_shape_sends_every_field_a_component_carries():
    from moxi_ui.page import _COMPONENT

    row = _one(_ok(home=True, home_as="row", order=900))
    assert set(row) == set(_COMPONENT.items)
    assert {"home_as", "about", "group", "order", "band_unless", "phone_needs"} <= set(_COMPONENT.items)


CATALOGUE = {"version": 1, "source": "bundled", "modules": [
    {"name": "usage", "distribution": "moxi-usage", "summary": "Limits and cost.",
     "state": "present", "version": "1.2.0", "install": "moxi install usage"},
    {"name": "comms", "distribution": "moxi-comms", "summary": "Messages between agents.",
     "state": "absent", "version": "", "install": "moxi install comms"}]}


def _answer(out, *, code=0, stderr=b""):
    return SimpleNamespace(stdout=json.dumps(out).encode(), stderr=stderr, returncode=code)


def _fake_run(listing, exports, calls, catalogue=CATALOGUE):
    def run(argv, *, timeout_s, cwd, env=None):
        calls.append((argv, cwd, env))
        if "--available" in argv:
            return _answer(catalogue)
        out = listing if argv[3] == "moxi" else {m: exports[m] for m in argv[4:]}
        return _answer(out)
    return run


def test_a_refresh_reads_both_commands_in_fresh_processes_and_leaves_out_what_it_is_told(tmp_path):
    listing = {"modules": [
        {"name": "ui", "state": "present", "page": "moxi_ui.page:PAGE", "version": "0.1.0"},
        {"name": "usage", "state": "present", "page": "moxi_usage.page:PAGE", "version": "1.2.0",
         "components": {"today": _ok()}},
        {"name": "gone", "state": "broken", "page": "x.y:Z", "reason": "it broke"},
        {"name": "cache", "state": "present", "page": "moxi_cache.page:PAGE", "version": "1"},
        {"name": "Bad!", "state": "present"}]}
    export = {"format": 1, "routes": [], "assets": ["today.js"], "budget": {"rss": "120M", "fds": 64}}
    calls = []
    snap = ModuleSnapshot(cwd=tmp_path, env={"A": "1"}, leave_out=["cache"],
                          run=_fake_run(listing, {"usage": {"ok": True, "export": export}}, calls))
    view = snap.read()
    assert view.pages == ("usage",) and view.versions == {"usage": "1.2.0"}
    assert [c[0][1:] for c in calls] == [
        ["-P", "-m", "moxi", "modules", "--json"],
        ["-P", "-m", "moxi", "modules", "--available", "--json"],
        ["-P", "-m", "moxi_ui.loopback.export", "usage"]]
    assert all(c[1] == str(tmp_path) and c[2] == {"A": "1"} for c in calls)
    names = [m["name"] for m in view.value["modules"]]
    assert names == ["gone", "ui", "usage"]
    usage = view.value["modules"][2]
    assert usage["mounted"] and usage["budget"] == {"rss": "120M", "fds": 64}
    assert usage["components"][0]["element"] == "moxi-usage-today"


def test_a_failed_listing_keeps_the_last_view_and_says_why(tmp_path):
    good = {"modules": [{"name": "usage", "state": "present", "page": "p.q:R", "version": "1"}]}
    exports = {"usage": {"ok": False, "error": "its page raised"}}
    snap = ModuleSnapshot(cwd=tmp_path, run=_fake_run(good, exports, []))
    snap.current = first = snap.read()
    assert first.exports.errors == {"usage": "its page raised"}
    snap.run = lambda argv, **kw: SimpleNamespace(stdout="", stderr=b"", returncode=1)
    kept = snap.read()
    assert kept.pages == first.pages and "exited 1" in kept.error and kept.value["error"] == kept.error



def test_a_failed_refresh_is_run_again_on_a_look_with_a_growing_wait(tmp_path, monkeypatch):
    import moxi_ui.snapshot as snapshot_mod

    monkeypatch.setattr(snapshot_mod, "RETRY_MAX", 8.0)
    listing = {"modules": [{"name": "usage", "state": "present", "page": "p.q:R",
                            "version": "1"}]}
    export = {"format": 1, "routes": [], "assets": []}
    now = [100.0]
    answers = []

    def run(argv, *, timeout_s, cwd, env=None):
        if "--available" in argv:
            return _answer(CATALOGUE)
        answer = answers.pop(0) if answers else "ok"
        if answer == "slow":
            raise snapshot_mod.subprocess.TimeoutExpired(argv, timeout_s)
        out = listing if argv[3] == "moxi" else {"usage": {"ok": True, "export": export}}
        return _answer(out)

    snap = ModuleSnapshot(cwd=tmp_path, dirs=[str(tmp_path)], every=2.0,
                          clock=lambda: now[0], run=run)

    async def refreshed(wait):
        now[0] += wait
        before = snap.refreshes
        snap.touch()
        if snap._task is not None:
            await snap._task
        return snap.refreshes > before

    async def retried():
        """Looks 2 s apart until one runs the refresh again: the wait it took."""
        start = now[0]
        while not await refreshed(2.0):
            assert now[0] - start < 100
        return now[0] - start

    async def body():
        answers.append("slow")  # The first listing times out, as at a busy logon.
        snap.start()
        await snap.ready()
        assert snap.current.error and snap.current.value["modules"] == []
        answers.append("slow")
        assert await retried() == 2.0 and snap.current.error
        answers.extend(["ok", "slow"])  # The listing answers; the export times out.
        assert await retried() == 4.0 and snap.current.error is None
        assert snap.current.exports.errors and not snap.current.exports.mounts
        answers.extend(["ok", "slow"])
        assert await retried() == 8.0
        answers.extend(["ok", "slow"])
        assert await retried() == 8.0, "the wait doubles up to its longest"
        assert await retried() == 8.0 and snap.current.exports.mounts == {"usage": export}
        assert not await refreshed(60.0), "a refresh that succeeded is not run again"

    asyncio.run(asyncio.wait_for(body(), 10))


def _timed_out_then(tmp_path, answers, views, **kwargs):
    """A snapshot with a real clock whose listing times out while `answers` says "slow"
    and answers after; `views` collects what `on_view` is given."""
    import moxi_ui.snapshot as snapshot_mod

    listing = {"modules": [{"name": "ui", "state": "present", "page": "moxi_ui.page:PAGE",
                            "version": "1"}]}

    def run(argv, *, timeout_s, cwd, env=None):
        if "--available" in argv:
            return _answer(CATALOGUE)
        if (answers.pop(0) if answers else "ok") == "slow":
            raise snapshot_mod.subprocess.TimeoutExpired(argv, timeout_s)
        return SimpleNamespace(stdout=json.dumps(listing), returncode=0)

    return ModuleSnapshot(cwd=tmp_path, dirs=[str(tmp_path)], on_view=views.append, run=run,
                          **kwargs)


async def _until(test, *, step_s=0.01):
    while not test():
        await asyncio.sleep(step_s)


def test_a_failed_first_refresh_runs_again_when_its_wait_falls_due_with_no_request(tmp_path):
    """A page that drew the failed first view sends nothing more, so no look comes: the
    refresh still runs again, and the next view has the modules."""
    views = []
    snap = _timed_out_then(tmp_path, ["slow"], views, every=0.05)

    async def body():
        snap.start()
        await snap.ready()
        assert snap.current.error and snap.current.value["modules"] == []
        await _until(lambda: snap.refreshes == 2)
        assert snap.current.error is None
        assert [m["name"] for m in views[-1].value["modules"]] == ["ui"]
        await snap.aclose()

    asyncio.run(asyncio.wait_for(body(), 10))


def test_a_failed_refresh_at_its_longest_wait_runs_again_only_on_a_look(tmp_path, monkeypatch):
    import moxi_ui.snapshot as snapshot_mod

    monkeypatch.setattr(snapshot_mod, "RETRY_MAX", 0.2)
    views = []
    snap = _timed_out_then(tmp_path, ["slow"] * 4, views, every=0.05)

    async def body():
        snap.start()
        await _until(lambda: snap.refreshes == 3)  # The start, then after 0.05 s and 0.1 s.
        await asyncio.sleep(0.6)
        assert snap.refreshes == 3 and snap.current.error, "the longest wait waits for a look"
        snap.touch()
        await _until(lambda: snap.refreshes == 4)
        assert snap.current.error
        await snap.aclose()

    asyncio.run(asyncio.wait_for(body(), 10))


# --- a real shell ------------------------------------------------------------------------


@pytest.fixture
def site(tmp_path, monkeypatch):
    root = tmp_path / "site"
    root.mkdir()
    _module(root, "snone")
    monkeypatch.setenv("PYTHONPATH", str(root))
    Layout("ui").runtime_dir(create=True)
    return root


def _serve(**kwargs):
    shell = Shell(listen.bind(0), epoch=None, **kwargs)
    shell.start()
    thread = threading.Thread(target=lambda: asyncio.run(shell.run()), daemon=True)
    thread.start()
    deadline = time.monotonic() + PROC_WAIT_S
    while shell._should_exit is None and time.monotonic() < deadline:
        time.sleep(0.01)
    return shell, thread


#: Seconds a request here waits for the shell's answer. A module's address can wait out
#: the shell's own wait for its first listing (`FIRST_WAIT`) and then for the module's
#: server to start, so a socket bound by `FIRST_WAIT` alone can close before the answer.
ANSWER_WAIT_S = FIRST_WAIT + PROC_WAIT_S


def _get(port, path, lines=()):
    head = "\r\n".join([f"GET {path} HTTP/1.1", f"Host: 127.0.0.1:{port}", *lines,
                        "Connection: close", "", ""])
    with socket.create_connection(("127.0.0.1", port), timeout=ANSWER_WAIT_S) as sock:
        sock.sendall(head.encode())
        data = b""
        while chunk := sock.recv(65536):
            data += chunk
    status = int(data.split(b" ", 2)[1])
    return status, data.split(b"\r\n\r\n", 1)[1]


def test_the_shell_mounts_a_new_module_without_a_restart_and_serves_its_own_routes(
        site, monkeypatch):
    shell, thread = _serve(snapshot=ModuleSnapshot(cwd=Layout("ui").runtime_dir(),
                                                   dirs=[str(site)], every=0.05))
    try:
        session_id, key = shell.sessions.store.mint()
        browser = [f"Cookie: moxi-ui={session_id}", f"X-Moxi-Key: {key}",
                   "Sec-Fetch-Site: same-origin", "Sec-Fetch-Mode: cors", "Sec-Fetch-Dest: empty"]
        port = shell.listeners.port
        assert _get(port, "/m/snone/api/echo?n=1", browser) == (200, b'{"n":1}')
        assert _get(port, "/m/sntwo/api/echo?n=2", browser)[0] == 404
        _module(site, "sntwo")
        os.utime(site)
        deadline = time.monotonic() + PROC_WAIT_S
        while time.monotonic() < deadline:
            if _get(port, "/m/sntwo/api/echo?n=2", browser) == (200, b'{"n":2}'):
                break
            time.sleep(0.1)
        else:
            pytest.fail("the new module was never mounted")
        status, body = _get(port, "/m/ui/api/modules", browser)
        listed = {m["name"]: m for m in json.loads(body)["modules"]}
        assert status == 200 and listed["sntwo"]["mounted"] and listed["ui"]["page"]
        status, body = _get(port, "/m/ui/api/catalogue", browser)
        answer = json.loads(body)
        assert status == 200 and answer["error"] is None and answer["at"]
        rows = {row["name"]: row for row in answer["modules"]}
        assert rows["ui"] == {**rows["ui"], "state": "present", "install": "moxi install ui"}
        assert {row["state"] for row in rows.values()} <= {"present", "broken", "absent"}
        # The token routes take the runtime file's token and nothing a browser sends.
        info = read_runtime("ui")
        status, data = call(info, "GET", "/m/ui/api/servers")
        assert status == 200 and data["shell"]["pid"] == os.getpid()
        assert {row["module"] for row in data["servers"]} >= {"snone", "sntwo"}
        assert data["shell"]["budget"] == {"rss": "80M", "fds": 64}
        assert _get(port, "/m/ui/api/servers", browser)[0] == 403
        with files.lock(Layout("ui").runtime_dir() / "page.lock", timeout_s=0):
            found = health.probe(wait=2)
        row = health.shell_row(found)
        assert found.state == "running" and row.state in ("ok", "warn")
        assert row.problem in (
            None, "The browser shell refuses localhost",
            "The browser shell is using more resources than its limit",
            "The browser shell is over its resource limit and refuses localhost",
        )
        assert row.fix_command is None
        status, _ = call(info, "POST", "/m/ui/api/stop", {})
        assert status == 200
        thread.join(15)
        assert not thread.is_alive()
    finally:
        shell.stop()
        thread.join(15)
        shell.close()
    # The probe's last step connects to the port setting: point it at this shell's own
    # port, so another shell on the default port can't answer in its place.
    monkeypatch.setattr(health.config, "port", lambda settings=None: port)
    assert health.probe(wait=0.2).state == "down"


#: The seconds a cold start's first `moxi modules --json` took on a loaded Windows machine.
COLD_LISTING_S = 14.0


def _cold_then(answers=None):
    """The real `run`, but a `moxi modules --json` given less than `COLD_LISTING_S` runs
    past its limit, as the first one after a cold start does; with `answers`, one that
    says "hang" runs past whatever limit it is given."""
    from moxi import proc

    limits = []

    def run(argv, *, timeout_s, **kwargs):
        if argv[3:] == ["moxi", "modules", "--json"]:
            limits.append(timeout_s)
            hang = answers is not None and (answers[0] if answers else "ok") == "hang"
            if hang or timeout_s < COLD_LISTING_S:
                raise subprocess.TimeoutExpired(argv, timeout_s)
        return proc.run(argv, timeout_s=timeout_s, **kwargs)

    run.limits = limits
    return run


def _browser(shell):
    session_id, key = shell.sessions.store.mint()
    return [f"Cookie: moxi-ui={session_id}", f"X-Moxi-Key: {key}",
            "Sec-Fetch-Site: same-origin", "Sec-Fetch-Mode: cors", "Sec-Fetch-Dest: empty"]


def _get_with_head(port, path, lines=()):
    head = "\r\n".join([f"GET {path} HTTP/1.1", f"Host: 127.0.0.1:{port}", *lines,
                        "Connection: close", "", ""])
    with socket.create_connection(("127.0.0.1", port), timeout=ANSWER_WAIT_S) as sock:
        sock.sendall(head.encode())
        data = b""
        while chunk := sock.recv(65536):
            data += chunk
    top, body = data.split(b"\r\n\r\n", 1)
    fields = {}
    for line in top.split(b"\r\n")[1:]:
        name, _, value = line.partition(b":")
        fields[name.strip().lower().decode()] = value.strip().decode()
    return int(top.split(b" ", 2)[1]), fields, body


def test_a_cold_first_listing_has_the_time_it_needs_and_mounts_the_modules(site):
    """The first listing after a cold start runs past `MODULES_TIMEOUT`: it has the
    longer first limit, so the first request to a module's address is the module's."""
    run = _cold_then()
    shell, thread = _serve(snapshot=ModuleSnapshot(cwd=Layout("ui").runtime_dir(),
                                                   dirs=[str(site)], every=0.05, run=run))
    try:
        browser = _browser(shell)
        assert _get(shell.listeners.port, "/m/snone/api/echo?n=1", browser) == (200, b'{"n":1}')
        assert shell.snapshot.listed and shell.snapshot.current.error is None
    finally:
        shell.stop()
        thread.join(15)
        shell.close()
    assert run.limits[0] > COLD_LISTING_S


def test_a_module_address_is_still_being_listed_until_a_listing_comes_back(site):
    """A listing that hangs ends at its limit; until one comes back without an error a
    module's address answers 503 with a `Retry-After`, the shell's own routes answer at
    once, and a listing after the first good one has `MODULES_TIMEOUT` again."""
    import moxi_ui.snapshot as snapshot_mod

    answers = ["hang"]
    run = _cold_then(answers)
    shell, thread = _serve(snapshot=ModuleSnapshot(cwd=Layout("ui").runtime_dir(),
                                                   dirs=[str(site)], every=0.05, run=run))
    try:
        browser = _browser(shell)
        port = shell.listeners.port
        status, fields, body = _get_with_head(port, "/m/snone/api/echo?n=1", browser)
        assert (status, json.loads(body)) == (503, {"error": "listing", "module": "snone"})
        assert fields["retry-after"] == "2" and fields["content-type"] == "application/json"
        assert _get(port, "/m/nosuch/api/echo", browser)[0] == 503
        assert _get(port, "/m/snone/api/echo?n=1")[0] == 403, "a request no session admits"
        began = time.monotonic()
        status, body = _get(port, "/m/ui/api/modules", browser)
        assert status == 200 and json.loads(body)["error"]
        assert time.monotonic() - began < 2.0
        assert not shell.snapshot.listed
        answers.clear()
        deadline = time.monotonic() + PROC_WAIT_S
        while _get(port, "/m/snone/api/echo?n=1", browser) != (200, b'{"n":1}'):
            assert time.monotonic() < deadline, "the listing never came back"
            time.sleep(0.05)
        assert _get(port, "/m/nosuch/api/echo", browser)[0] == 404
        os.utime(site)
        refreshes = shell.snapshot.refreshes
        deadline = time.monotonic() + PROC_WAIT_S
        while shell.snapshot.refreshes == refreshes:
            assert time.monotonic() < deadline, "the changed directory was never read"
            _get(port, "/m/snone/api/echo?n=1", browser)
            time.sleep(0.1)
    finally:
        shell.stop()
        thread.join(15)
        shell.close()
    first = snapshot_mod.FIRST_MODULES_TIMEOUT_S
    assert run.limits[:2] == [first, first]
    assert run.limits[-1] == snapshot_mod.MODULES_TIMEOUT


def test_the_stop_route_refuses_a_cookie_or_a_fetch_header(site):
    shell, thread = _serve()
    try:
        info = read_runtime("ui")
        for extra in ({"Cookie": "a=b"}, {"Sec-Fetch-Site": "same-origin"}):
            lines = [f"POST /m/ui/api/stop HTTP/1.1", f"Host: 127.0.0.1:{info.port}",
                     f"X-Moxi-Token: {info.token}", "Content-Type: application/json",
                     "Content-Length: 2", *(f"{k}: {v}" for k, v in extra.items()),
                     "Connection: close", "", "{}"]
            with socket.create_connection(("127.0.0.1", info.port), timeout=10) as sock:
                sock.sendall("\r\n".join(lines).encode())
                assert sock.recv(64).split(b" ")[1] == b"403"
        assert thread.is_alive()
    finally:
        shell.stop()
        thread.join(15)
        shell.close()


# --- health without a shell --------------------------------------------------------------


def _units(monkeypatch, rows):
    monkeypatch.setattr(health, "_units_status", lambda: rows)


def _no_connect(monkeypatch):
    seen = []
    monkeypatch.setattr(health, "_accepts", lambda port: seen.append(port) or False)
    return seen


def test_a_held_lock_with_no_file_is_starting_never_another_program(site, monkeypatch):
    seen = _no_connect(monkeypatch)
    _units(monkeypatch, [SimpleNamespace(module="ui", name="shell", kind="socket",
                                         state="active", detail="", backend="systemd")])
    with files.lock(Layout("ui").runtime_dir() / "page.lock", timeout_s=0):
        found = health.probe(wait=0.3)
    row = health.shell_row(found)
    assert found.state == "starting" and row.state == "warn" and seen == []
    assert (row.problem, row.fix_command) == (
        "The browser shell did not answer and may still be starting or stopping", None)


def test_a_free_lock_ignores_a_left_runtime_file_and_a_listening_socket_is_not_connected(site, monkeypatch):
    # systemd's rows: on Windows an unknown task read goes on to the connect (no socket).
    monkeypatch.setattr(health, "_platform", lambda: "linux")
    write_runtime("ui", transport="tcp", address="127.0.0.1", port=1, version="0")
    seen = _no_connect(monkeypatch)
    _units(monkeypatch, [SimpleNamespace(module="ui", name="shell", kind="socket",
                                         state="active", detail="", backend="systemd")])
    found = health.probe()
    assert found.state == "idle" and health.shell_row(found).state == "off" and seen == []
    _units(monkeypatch, [SimpleNamespace(module="ui", name="shell", kind="socket",
                                         state="failed", detail="moxi-ui-shell.socket",
                                         backend="systemd")])
    row = health.shell_row(health.probe())
    assert row.state == "fail" and seen == []
    assert (row.problem, row.fix_command) == (
        "The browser socket is not listening as expected", "moxi install ui")
    _units(monkeypatch, [SimpleNamespace(module="ui", name="shell", kind="daemon",
                                         state="unknown", detail="read failed", backend="systemd")])
    row = health.shell_row(health.probe())
    assert row.state == "warn" and seen == []
    assert (row.problem, row.fix_command) == (
        "Moxi could not read the service status for the browser shell", None)
    _units(monkeypatch, [])
    assert health.probe().state == "down" and seen == [8460]
    monkeypatch.setattr(health, "_accepts", lambda port: True)
    row = health.shell_row(health.probe())
    assert (row.state, row.problem, row.fix_command) == (
        "fail", "Another program is using the browser shell's port", None)



def test_a_held_lock_reads_a_runtime_file_whose_start_is_off_the_pids_and_compares_no_clock(
        site, monkeypatch):
    import psutil
    from datetime import UTC, datetime

    info = write_runtime("ui", transport="tcp", address="127.0.0.1", port=8460, version="0")
    path = Layout("ui").runtime_dir() / "page.json"
    data = json.loads(path.read_text())
    created = psutil.Process(os.getpid()).create_time()
    data["started_at"] = datetime.fromtimestamp(created + 5, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    files.atomic_write(path, json.dumps(data), mode=0o600)
    called = []
    monkeypatch.setattr(health, "_servers", lambda found, timeout: called.append(found) or {
        "shell": {"pid": os.getpid(), "port": 8460}, "servers": []})
    with files.lock(Layout("ui").runtime_dir() / "page.lock", timeout_s=0):
        found = health.probe(wait=0.3)
    assert found.state == "running" and [c.server_id for c in called] == [info.server_id]


@pytest.mark.parametrize("held", [False, True])
@pytest.mark.parametrize("written", [False, True])
def test_the_lock_is_tried_before_the_runtime_file_is_read(site, monkeypatch, held, written):
    if written:
        write_runtime("ui", transport="tcp", address="127.0.0.1", port=8460, version="0")
    order = []
    lock_held, read = health.cli.lock_held, health.read_runtime
    monkeypatch.setattr(health.cli, "lock_held", lambda: order.append("lock") or lock_held())
    monkeypatch.setattr(health, "read_runtime", lambda module: order.append("file") or read(module))
    monkeypatch.setattr(health, "_servers", lambda found, timeout: None)
    _units(monkeypatch, [])
    _no_connect(monkeypatch)
    if held:
        with files.lock(Layout("ui").runtime_dir() / "page.lock", timeout_s=0):
            health.probe(wait=0.1)
    else:
        health.probe(wait=0.1)
    assert order[0] == "lock" and (order[1:2] == ["file"]) == held
    assert held or "file" not in order, "a free lock reads no runtime file"


def test_the_look_is_every_2_s_over_site_packages_and_the_childrens_pythonpath(tmp_path):
    import sysconfig

    import moxi_ui.snapshot as snapshot_mod

    extra = tmp_path / "extra"
    extra.mkdir()
    paths = sysconfig.get_paths()
    env = {"PYTHONPATH": os.pathsep.join([str(extra), paths["purelib"], str(extra)])}
    assert snapshot_mod.watched_dirs(env) == list(dict.fromkeys(
        [paths["purelib"], paths["platlib"], str(extra)]))
    now = [100.0]
    snap = ModuleSnapshot(cwd=tmp_path, env=env, clock=lambda: now[0])
    assert snap.every == snapshot_mod.EVERY == 2.0 and snap.dirs() == snapshot_mod.watched_dirs(env)
    snap._marks = snapshot_mod._mtimes(snap.dirs())
    asked = []
    snap.request = lambda: asked.append(now[0])
    snap.touch()
    os.utime(extra, (1, 1))
    for step in (1.0, 0.9, 0.1):
        now[0] += step
        snap.touch()
    assert asked == [102.0], "the change is seen at the first look 2 s after the last"

@pytest.mark.parametrize("task, state, problem, command", [
    (None, "warn", "No Windows logon task is available to start the browser shell", "moxi install ui"),
    (SimpleNamespace(state="inactive", enabled=False, last=None), "warn",
     "The Windows logon task that starts the browser shell is disabled", "moxi install ui"),
    (SimpleNamespace(state="failed", enabled=True, last={"exit": 1}), "warn",
     "The browser shell's last run ended with an error", "moxi ui open"),
    (SimpleNamespace(state="inactive", enabled=True, last=None), "off", None, None),
])
def test_the_windows_task_states_give_the_shell_row(monkeypatch, task, state, problem, command):
    monkeypatch.setattr(health, "_platform", lambda: "win32")
    row = health.shell_row(health.Probe("down", task=task))
    assert (row.state, row.problem, row.fix_command) == (state, problem, command)


def test_a_sample_over_the_budget_is_named():
    assert health.over_budget({"rss": 90 * 1024**2, "fds": 65}, health.SHELL_BUDGET) == [
        "RSS 90 MB over its 80M", "65 open fds over its 64"]
    assert health.over_budget({"rss": 10, "fds": 1}, {"rss": "120M", "fds": 64}) == []


def test_handles_in_a_windows_sample_are_never_compared_with_the_fds_budget():
    handles = {"pid": 1, "rss": 30 * 1024**2, "cpu_s": 1.0, "handles": 232}
    assert health.over_budget(handles, health.SHELL_BUDGET) == []
    assert health.over_budget({**handles, "rss": 90 * 1024**2}, health.SHELL_BUDGET) == [
        "RSS 90 MB over its 80M"]


# --- the announcement ---------------------------------------------------------------------


def test_the_announcement_declares_the_shell_its_page_and_components():
    from moxi import units

    found = modules.load("ui")
    assert found.state == modules.PRESENT, found.reason
    assert found.interfaces == frozenset({1, 2, 3, 4, 5}) and found.page == "moxi_ui.page:PAGE"
    shell = found.daemons["shell"]
    assert "win32" in shell["platforms"] and shell["socket"]["setting"] == "port"
    assert found.announces == 6
    assert (shell["title"], shell["purpose"], shell["needed_by"]) == (
        "Moxi browser shell", "Serves Moxi's pages in your browser.",
        "Moxi's pages are unavailable while the shell cannot start.",
    )
    plain = {key: value for key, value in shell.items()
             if key not in ("title", "purpose", "needed_by")}
    assert units.digest(shell) == units.digest(plain)
    assert found.health == {"shell": "moxi_ui.health:check"} and not found.budgets
    placed, refused = check_components("ui", found.components, has_page=True,
                                       assets=["page.js", "servers.js", "health.js"])
    assert refused == [] and {c["element"] for c in placed} == {
        "moxi-ui-page", "moxi-ui-servers", "moxi-ui-health"}
    health = next(c for c in placed if c["name"] == "health")
    assert (health["home_as"], health["order"]) == ("row", 900)
    assert {route.path for route in PAGE.routes} >= {"/api/servers", "/api/stop", "/api/modules"}


@pytest.mark.skipif(sys.platform != "win32", reason="the logon task is planned on Windows")
def test_on_windows_the_shell_is_planned_as_a_logon_task_with_no_socket(monkeypatch):
    import importlib.metadata

    from moxi import units
    from moxi.paths import HOME_ENV
    from moxi_ui import module

    # Units are written only from an installed release, and the suite runs ui from its
    # source under the fence's module homes: the module's own locators are unset and its
    # distribution reads as installed, so a plan is made. Nothing is applied.
    for name in Layout("ui").locators():
        if name != HOME_ENV:
            monkeypatch.delenv(name, raising=False)
    real = importlib.metadata.distribution

    class Installed:
        def __init__(self, found):
            self.found = found

        def __getattr__(self, name):
            return getattr(self.found, name)

        def read_text(self, filename):
            return None if filename == "direct_url.json" else self.found.read_text(filename)

    monkeypatch.setattr(importlib.metadata, "distribution",
                        lambda name: Installed(real(name)))
    changes = units.plan("ui")
    assert [(c.kind, c.action) for c in changes] == [("daemon", "add")], changes[0].reason
    assert "<LogonTrigger>" in changes[0].text
    assert "moxi-ui-shell" in changes[0].text and "--restart" in changes[0].text
    plain = {key: value for key, value in module.DAEMONS["shell"].items()
             if key not in ("title", "purpose", "needed_by")}
    try:
        with monkeypatch.context() as stripped:
            stripped.setattr(module, "DAEMONS", {"shell": plain})
            modules.reset()
            (before,) = units.plan("ui")
    finally:
        modules.reset()
    assert before.action == "add"
    assert (before.paths, before.texts) == (changes[0].paths, changes[0].texts)


def test_the_modules_value_holds_only_declared_keys():
    from moxi_ui.page import MODULES_SHAPE

    value = modules_value([{"name": "usage", "state": "present", "page": "p.q:R",
                            "components": {"today": _ok()}}],
                          {"usage": {"assets": ["today.js"]}}, {}, at="now",
                          core={"version": "0.1.12", "short_summary": "the core"})
    assert set(value) == set(MODULES_SHAPE)
    assert set(value["core"]) == set(MODULES_SHAPE["core"].items)
    assert set(value["modules"][0]) == set(MODULES_SHAPE["modules"].items.items)
    component = MODULES_SHAPE["modules"].items.items["components"].items.items
    assert set(value["modules"][0]["components"][0]) == set(component)
    (extra,) = modules_value([_listed("ui", optional=[_extra("gateway")])], {}, {})["modules"]
    assert set(extra["optional"][0]) == set(MODULES_SHAPE["modules"].items.items["optional"].items.items)


def _extra(name, *, installed=False):
    return {"extra": name, "sentence": f"Adds {name}.", "installed": installed,
            "add": f"moxi install x --with {name}"}


def _listed(name, **fields):
    return {"name": name, "state": "present", "version": "1", **fields}


def test_the_value_carries_the_core_and_each_modules_requires_extras_and_settings():
    listing = [
        _listed("comms", requires=[], settings="settings.toml",
                optional=[_extra("cache", installed=True), _extra("launcher")]),
        _listed("memory", requires=["comms", "turns"], settings=None),
        _listed("turns", requires=[], settings="settings.toml", optional=[]),
        _listed("gone", state="broken", settings="settings.toml"),
    ]
    value = modules_value(listing, {}, {}, core={"version": "0.1.12"})
    assert value["core"] == {"version": "0.1.12", "short_summary": ""}
    rows = {item["name"]: item for item in value["modules"]}
    assert rows["memory"]["requires"] == ["comms", "turns"]
    assert rows["comms"]["optional"] == [
        {"extra": "cache", "sentence": "Adds cache.", "installed": True},
        {"extra": "launcher", "sentence": "Adds launcher.", "installed": False}]
    assert "add" not in rows["comms"]["optional"][0]
    assert {name: row["has_settings"] for name, row in rows.items()} == {
        "comms": True, "memory": False, "turns": True, "gone": False}


def test_a_listing_without_the_new_fields_gives_none_of_them():
    value = modules_value([{"name": "usage", "state": "present"}], {}, {})
    assert value["core"] is None
    (usage,) = value["modules"]
    assert usage["requires"] == [] and usage["optional"] == [] and usage["has_settings"] is False
    assert usage["short_summary"] == "" and usage["shown_on"] == {}
    odd = modules_value([_listed("usage", requires="comms", optional=[{"sentence": "x"}, "y"])],
                        {}, {}, core={"version": ""})
    assert odd["core"] is None
    assert odd["modules"][0]["requires"] == [] and odd["modules"][0]["optional"] == []


def test_a_refresh_keeps_the_cores_version_from_the_listing(tmp_path):
    listing = {"moxi": "0.1.12", "modules": [
        _listed("memory", requires=["comms"], optional=[_extra("notes")])]}
    snap = ModuleSnapshot(cwd=tmp_path, run=_fake_run(listing, {}, []))
    view = snap.read()
    assert view.value["core"] == {"version": "0.1.12", "short_summary": ""}
    assert view.value["modules"][0]["requires"] == ["comms"]
    snap.current = view
    snap.run = lambda argv, **kw: SimpleNamespace(stdout="", stderr=b"", returncode=1)
    assert snap.read().value["core"] == {"version": "0.1.12", "short_summary": ""}, (
        "a failed listing keeps the last")
    bare = ModuleSnapshot(cwd=tmp_path, run=_fake_run({"modules": []}, {}, []))
    assert bare.read().value["core"] is None


# --- the catalogue -----------------------------------------------------------------------


def _catalogue_run(answers, calls):
    """A run whose listing is one module and whose catalogue gives `answers`, in order:
    a JSON value, an exception to raise, or an `_answer`."""
    def run(argv, *, timeout_s, cwd, env=None):
        if "--available" not in argv:
            return _answer({"modules": [_listed("usage")]})
        calls.append((argv, timeout_s))
        answer = answers.pop(0)
        if isinstance(answer, BaseException):
            raise answer
        return answer if isinstance(answer, SimpleNamespace) else _answer(answer)
    return run


def test_each_refresh_reads_the_local_catalogue_with_the_listings_time_limit(tmp_path):
    from moxi_ui.snapshot import MODULES_TIMEOUT, catalogue_value

    calls = []
    snap = ModuleSnapshot(cwd=tmp_path, run=_catalogue_run([CATALOGUE, CATALOGUE], calls))
    first = snap.read()
    snap.current = first
    snap.read()
    assert len(calls) == 2, "the catalogue runs on every refresh"
    for argv, timeout_s in calls:
        assert argv[-3:] == ["modules", "--available", "--json"] and "--refresh" not in argv
        assert timeout_s == MODULES_TIMEOUT
    answer = catalogue_value(first)
    assert answer["error"] is None and answer["at"] == first.value["at"]
    assert answer["modules"] == [
        {"name": "comms", "summary": "Messages between agents.", "install": "moxi install comms",
         "state": "absent", "brings": None},
        {"name": "usage", "summary": "Limits and cost.", "install": "moxi install usage",
         "state": "present", "brings": None}]
    assert catalogue_value(None) == {"at": None, "error": None, "modules": []}


@pytest.mark.parametrize(("answer", "reason"), [
    (_answer({}, code=1, stderr=b"\nmoxi: the catalogue cannot be read: bad version\nmore\n"),
     "the catalogue cannot be read: bad version"),
    (subprocess.TimeoutExpired(["moxi"], 10.0), "moxi modules --available ran past 10 s"),
    (OSError("no such file"), "moxi modules --available could not run: no such file"),
    (_answer({}, code=1), "moxi modules --available exited 1 with no answer"),
    (SimpleNamespace(stdout=b"not json", stderr=b"", returncode=0),
     "moxi modules --available exited 0 with no answer"),
])
def test_a_failed_catalogue_keeps_its_last_rows_and_says_why_in_its_own_words(
        tmp_path, answer, reason):
    from moxi_ui.snapshot import catalogue_value

    snap = ModuleSnapshot(cwd=tmp_path, run=_catalogue_run([CATALOGUE, answer], []))
    snap.current = good = snap.read()
    kept = snap.read()
    assert kept.catalogue_error == reason and kept.error is None
    assert kept.catalogue == good.catalogue and kept.catalogue_at == good.catalogue_at
    assert catalogue_value(kept)["error"] == reason
    fresh = ModuleSnapshot(cwd=tmp_path, run=_catalogue_run([answer], [])).read()
    assert catalogue_value(fresh) == {"at": None, "error": reason, "modules": []}


def test_a_failed_catalogue_is_a_failed_refresh_that_runs_again(tmp_path):
    now = [100.0]
    answers = [_answer({}, code=1, stderr=b"moxi: the catalogue cannot be read: x"),
               CATALOGUE]
    snap = ModuleSnapshot(cwd=tmp_path, dirs=[str(tmp_path)], every=2.0, clock=lambda: now[0],
                          run=_catalogue_run(answers, []))

    async def body():
        snap.start()
        await snap.ready()
        assert snap.current.catalogue_error and snap.current.error is None
        now[0] += 2.0
        snap.touch()
        assert snap._task is not None
        await snap._task
        assert snap.refreshes == 2 and snap.current.catalogue_error is None

    asyncio.run(asyncio.wait_for(body(), 10))


def test_the_catalogue_route_is_the_desks_and_never_the_gateways():
    from moxi_ui.loopback.routes import export

    from moxi_ui.page import CATALOGUE_SHAPE

    (route,) = [route for route in PAGE.routes if route.path == "/api/catalogue"]
    assert route.kind == "read" and route.gateway is False
    assert dict(route.returns) == CATALOGUE_SHAPE
    exported = {item["path"]: item for item in export(PAGE)["routes"]}
    assert exported["/api/catalogue"]["gateway"] is False


def test_leave_out_takes_a_module_and_an_extra_out_of_every_read_the_page_joins(tmp_path):
    from moxi_ui.snapshot import catalogue_value

    listing = {"moxi": "0.1.12", "modules": [
        _listed("cache"),
        _listed("comms", requires=["cache", "turns"],
                optional=[_extra("cache", installed=True), _extra("launcher", installed=True)]),
        _listed("turns"),
        _listed("ui", optional=[_extra("gateway", installed=True),
                                _extra("testing", installed=True)])]}
    catalogue = {"modules": [
        {"name": name, "summary": name, "state": "present", "install": f"moxi install {name}"}
        for name in ("cache", "comms", "turns", "ui")]}
    snap = ModuleSnapshot(cwd=tmp_path, leave_out=["cache", "ui[gateway]"],
                          run=_fake_run(listing, {}, [], catalogue=catalogue))
    view = snap.read()
    rows = {item["name"]: item for item in view.value["modules"]}
    assert sorted(rows) == ["comms", "turns", "ui"]
    assert rows["comms"]["requires"] == ["turns"]
    assert {e["extra"]: e["installed"] for e in rows["comms"]["optional"]} == {
        "cache": False, "launcher": True}
    assert {e["extra"]: e["installed"] for e in rows["ui"]["optional"]} == {
        "gateway": False, "testing": True}
    states = {row["name"]: row["state"] for row in catalogue_value(view)["modules"]}
    assert states == {"cache": "absent", "comms": "present", "turns": "present", "ui": "present"}
    whole = ModuleSnapshot(cwd=tmp_path, run=_fake_run(listing, {}, [], catalogue=catalogue))
    assert [m["name"] for m in whole.read().value["modules"]] == ["cache", "comms", "turns", "ui"]


@pytest.mark.parametrize(("name", "brings"), [("alpha", ["beta"]), ("gamma", None)])
def test_small_install_brings_uses_the_catalogue_for_absent_and_hidden_modules(
        tmp_path, monkeypatch, name, brings):
    from moxi_ui.snapshot import catalogue_value

    entries = (
        core_catalogue.Entry("alpha", "moxi-alpha", "Alpha", requires=("beta",)),
        core_catalogue.Entry("beta", "moxi-beta", "Beta", requires=()),
        core_catalogue.Entry("delta", "moxi-delta", "Delta"),
        core_catalogue.Entry("gamma", "moxi-gamma", "Gamma", requires=("delta",)),
    )
    catalogue = core_catalogue.Catalogue(1, entries, "test")
    monkeypatch.setattr(core_catalogue, "load", lambda env=None: catalogue)
    installed = {"beta", "gamma"}
    listing = {"modules": [_listed("beta", requires=[]), _listed("gamma", requires=["delta"])]}
    answer = {"modules": [
        {"name": entry.name, "state": "present" if entry.name in installed else "absent",
         "brings": catalogue.brings(entry.name, installed)}
        for entry in entries]}
    snap = ModuleSnapshot(cwd=tmp_path, leave_out=["beta", "gamma"],
                          run=_fake_run(listing, {}, [], catalogue=answer))
    rows = {row["name"]: row for row in catalogue_value(snap.read())["modules"]}
    assert rows[name]["state"] == "absent"
    assert rows[name]["brings"] == brings


def test_the_value_carries_the_cores_and_each_modules_short_line_and_where_its_work_shows(tmp_path):
    listing = {"moxi": "0.1.12", "short_summary": "the core every module builds on", "modules": [
        _listed("notes", short_summary="notes kept and shared",
                shown_on={"repo": "its snapshot shows", "Bad!": "x", "turns": "", "cache": 3}),
        _listed("repo", short_summary=7, shown_on=["repo"])]}
    value = ModuleSnapshot(cwd=tmp_path, run=_fake_run(listing, {}, [])).read().value
    assert value["core"] == {"version": "0.1.12", "short_summary": "the core every module builds on"}
    rows = {item["name"]: item for item in value["modules"]}
    assert rows["notes"]["short_summary"] == "notes kept and shared"
    assert rows["notes"]["shown_on"] == {"repo": "its snapshot shows"}
    assert rows["repo"]["short_summary"] == "" and rows["repo"]["shown_on"] == {}


def test_a_catalogue_row_carries_what_its_install_brings_or_null_when_unknown(tmp_path):
    from moxi_ui.snapshot import catalogue_value

    catalogue = {"modules": [
        {"name": "memory", "summary": "m", "state": "absent", "install": "moxi install memory",
         "brings": ["turns", "secrets"]},
        {"name": "usage", "summary": "u", "state": "absent", "install": "moxi install usage",
         "brings": []},
        {"name": "notes", "summary": "n", "state": "absent", "install": "moxi install notes",
         "brings": None},
        {"name": "odd", "summary": "o", "state": "absent", "install": "moxi install odd",
         "brings": ["Bad!"]}]}
    view = ModuleSnapshot(cwd=tmp_path, run=_catalogue_run([catalogue], [])).read()
    brings = {row["name"]: row["brings"] for row in catalogue_value(view)["modules"]}
    assert brings == {"memory": ["secrets", "turns"], "notes": None, "odd": None, "usage": []}


def test_a_page_keeps_the_modules_its_phone_screen_needs_and_a_wrong_value_reads_as_none():
    def page(**extra):
        return _one(_ok(script="page.js", place="page", **extra), name="page")

    assert page(phone_needs=[])["phone_needs"] == []
    assert page(phone_needs=["turns"])["phone_needs"] == ["turns"]
    assert page(phone_needs=("turns", "cache", "turns"))["phone_needs"] == ["turns", "cache"]
    assert page()["phone_needs"] is None
    for wrong in ("turns", ["Turns"], ["turns", 3], [""], {"turns": True}, True, None, 0):
        assert page(phone_needs=wrong)["phone_needs"] is None, wrong
    assert _one(_ok(home=True, phone_needs=[]))["phone_needs"] is None


_READ = {"path": "/api/rows", "kind": "read", "gateway": True}
_STREAM = {"path": "/api/stream", "kind": "read", "gateway": True, "stream": True}
_DESK_READ = {"path": "/api/rows", "kind": "read", "gateway": False}
_ACT = {"path": "/api/do", "kind": "act", "gateway": True, "confirmed": True,
        "status": "/api/rows"}
_BAD_ACT = {"path": "/api/do", "kind": "act", "gateway": True, "confirmed": False,
            "status": "/api/rows"}


def _paged(name, *, needs=None, **page):
    decl = _ok(**{"script": "page.js", "place": "page", **page})
    if needs is not None:
        decl["phone_needs"] = needs
    return _listed(name, page="p.q:R", components={"page": decl})


def _export(*routes):
    return {"assets": ["page.js"], "routes": list(routes)}


def _phone(listing, mounts):
    return {row["name"]: (row["has_phone_page"], row["has_phone_acts"])
            for row in modules_value(listing, mounts, {})["modules"]}


def test_a_page_is_the_phones_when_it_says_so_and_the_gateway_reads_it():
    listing = [_paged("services", needs=[]), _paged("usage"), _paged("cache", needs=[]),
               _paged("comms", needs=[]), _paged("memory", needs=[]), _listed("notes")]
    mounts = {"services": _export(_READ), "usage": _export(_READ),
              "cache": _export(_STREAM, _DESK_READ), "comms": _export(_READ, _BAD_ACT)}
    assert _phone(listing, mounts) == {
        "services": (True, False),
        "usage": (False, False),
        "cache": (False, False),
        "comms": (False, False),
        "memory": (False, False),
        "notes": (False, False),
    }


def test_a_phone_page_needs_a_read_of_every_module_it_names():
    listing = [_paged("sessions", needs=["turns"]), _listed("turns")]
    assert _phone(listing, {"sessions": _export(_READ)})["sessions"] == (False, False)
    for turns in (_export(_STREAM), _export(_DESK_READ), _export(_READ, _BAD_ACT)):
        mounts = {"sessions": _export(_READ), "turns": turns}
        assert _phone(listing, mounts)["sessions"] == (False, False), turns
    mounts = {"sessions": _export(_READ), "turns": _export(_READ)}
    assert _phone(listing, mounts) == {"sessions": (True, False), "turns": (False, False)}
    assert _phone([_paged("sessions", needs=["sessions"])],
                  {"sessions": _export(_READ)})["sessions"] == (True, False)


def test_a_phone_page_has_acts_when_it_or_a_module_it_names_has_one_the_gateway_reaches():
    listing = [_paged("sessions", needs=["turns"]), _listed("turns"),
               _paged("services", needs=[])]
    mounts = {"sessions": _export(_READ), "turns": _export(_READ, _ACT),
              "services": _export(_READ, _ACT)}
    assert _phone(listing, mounts) == {"sessions": (True, True), "turns": (False, False),
                                       "services": (True, True)}
    mounts["turns"] = _export(_READ)
    assert _phone(listing, mounts)["sessions"] == (True, False)


def test_a_page_that_is_not_placed_is_no_phone_page():
    unplaced = _paged("services", needs=[], script="gone.js")
    assert _phone([unplaced], {"services": _export(_READ)})["services"] == (False, False)
    no_page = dict(_paged("services", needs=[]), page=None)
    assert _phone([no_page], {"services": _export(_READ)})["services"] == (False, False)


def test_uis_own_row_says_home_and_the_modules_page_are_the_phones():
    from moxi_ui import module
    from moxi_ui.loopback.routes import export

    assert module.COMPONENTS["page"]["phone_needs"] == []
    for name in set(module.COMPONENTS) - {"page"}:
        assert "phone_needs" not in module.COMPONENTS[name], name
    own = export(PAGE)
    listing = [_listed("ui", page=module.PAGE, components=module.COMPONENTS)]
    assert _phone(listing, {"ui": own}) == {"ui": (True, False)}
    assert _phone(listing, {}) == {"ui": (False, False)}
