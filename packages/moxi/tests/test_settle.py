"""The home move and the settle step in this process, on the fake backend and its simulated
supervisor: each path out of the step starts exactly the units the move stopped, and only
those."""

from __future__ import annotations

import io
import json
import os
import signal
import sys
import textwrap
import types
from pathlib import Path

import pytest

import moxi.paths
from conftest import WINDOWS, drop_modules, is_link, link_text
from moxi import _install_person, _settle, config, doctor, files, home, units
from moxi.units import _backend, _declare, _plan, _state, _written
from moxi_dev.testing import console_script, need_symlinks

from fake_backend import FakeBackend, FakeSupervisor

#: Unit names here are the default home's, which carry no tag (`moxi.units.home_tag`).
pytestmark = pytest.mark.usefixtures("default_home")

SETTINGS = """
[relay.enabled]
type = "bool"
default = false
doc = "Run the relay."
read = "use"

[snapshot.enabled]
type = "bool"
default = false
doc = "Take snapshots."
read = "use"

[port]
type = "int"
default = 8470
doc = "The relay's port."
read = "start"
"""

RELAY = "'relay': {'command': 'moxi-demo-relay', 'doc': 'the relay'}"
TWO = "{" + RELAY + ", 'aux': {'command': 'moxi-demo-relay'}}"
ONE = "{" + RELAY + "}"
SOCKET = ("{'relay': {'command': 'moxi-demo-relay', "
          "'socket': {'setting': 'port', 'addresses': ['127.0.0.1']}}}")
TIMER = ("{'snapshot': {'command': 'moxi-demo-relay', 'every': '5m', "
         "'doc': 'take a snapshot', 'switch': 'snapshot.enabled'}}")

SETUP = """
import os

def run():
    how = os.environ.get("MOXITEST_SETUP", "ok")
    if how == "fail":
        raise RuntimeError("no database")
    if how == "exit":
        return 4
    if how == "signal":
        stop()
        return None
    if how == "catch":
        from moxi._settle import Interrupted
        try:
            stop()
        except Interrupted:
            return None

def stop():
    import signal
    signal.raise_signal(getattr(signal, "SIGBREAK", signal.SIGTERM))
"""


class _Roots:
    """The default home's roots by kind: `roots / "state"` is the state root `MOXI_HOME /
    "state"` would be under a home of its own."""

    def __truediv__(self, kind: str) -> Path:
        return getattr(moxi.paths.Layout("demo"), f"{kind}_root")()


@pytest.fixture
def w(site, tmp_path, monkeypatch):
    """A module `demo` with a legacy state folder, its units written and running on the fake
    backend, and fresh signal state for the settle step."""
    scripts = tmp_path / "bin"
    scripts.mkdir()
    monkeypatch.setattr(moxi.paths, "_scripts", lambda: scripts)
    console_script(scripts, "moxi-demo-relay")
    monkeypatch.setenv("MOXI_DEMO_DEVICE", "oldbox")
    monkeypatch.setattr(_settle, "_state", _settle._Signals())
    # The agent test would see the harness running the tests; each test that wants one
    # names it.
    monkeypatch.setattr("moxi.terminal.agent", lambda *a, **k: None)
    saved = {s: signal.getsignal(s) for s in _settle.signals()}
    root = tmp_path / "units"
    root.mkdir()
    supervisor = FakeSupervisor(root)
    backend = FakeBackend(root, runner=supervisor)
    lines: list[str] = []
    home_dir = _Roots()

    def module(*, units_from=None, version="0.1.0", **names):
        site.write("moxi_demo/settings.toml", SETTINGS)
        site.write("moxi_demo/setup.py", SETUP)
        names.setdefault("SETTINGS", "'settings.toml'")
        names.setdefault("SETUP", "'moxi_demo.setup:run'")
        if units_from is not None:
            site.write("moxi_demo/runtime.py", textwrap.dedent(units_from))
            names["UNITS_FROM"] = "'moxi_demo.runtime:units'"
        site.module("demo", version=version, **names)
        moxi.modules.reset()
        for mod in [m for m in sys.modules if m.startswith("moxi_demo")]:
            del sys.modules[mod]

    def installed(**names):
        module(**names)
        config.set_value("demo", "relay.enabled", value=True, by="test")
        for change in units.plan("demo"):
            if change.digest is not None:
                _state.record("demo", change.name, change.digest)
        done = units.apply(units.plan("demo"), say=lines.append)
        assert all(a.ok for a in done), done
        _settle.record_setup("demo", "0.1.0")
        supervisor.calls.clear()

    def legacy(kind="state", *, data=True):
        old = home_dir / kind / "oldbox" / "demo"
        old.mkdir(parents=True)
        if data:
            (old / "data.txt").write_text("live")
        return old

    def calls(*verbs):
        return [c for c in supervisor.calls if c[0] in verbs]

    def active(unit):
        return supervisor.units.get(unit, {}).get("active", False)

    try:
        with _backend.use(backend):
            yield types.SimpleNamespace(site=site, root=root, sup=supervisor, backend=backend,
                                        module=module, installed=installed,
                                        legacy=legacy, calls=calls, active=active,
                                        lines=lines, home=home_dir, tmp=tmp_path)
    finally:
        for signum, handler in saved.items():
            signal.signal(signum, handler)


def settle(w, capsys, monkeypatch, *, setup="ok", replace=False):
    monkeypatch.setenv("MOXITEST_SETUP", setup)
    code = _settle.settle("demo", replace=replace)
    out, err = capsys.readouterr()
    return code, out + err


SERVICE = "moxi-demo-relay.service"
#: The stop signal a test raises besides SIGINT: SIGTERM, or on Windows, which handles no
#: SIGTERM here, SIGBREAK (`moxi._settle.signals`).
TERM = getattr(signal, "SIGBREAK", signal.SIGTERM)


# -- the move ----------------------------------------------------------------------------------

def test_with_nothing_to_move_the_move_reads_and_stops_nothing(w, monkeypatch):
    w.installed(DAEMONS=ONE)
    monkeypatch.setattr(units, "declarations", lambda m: pytest.fail("read"))
    assert home.move("demo", []) == []
    assert w.sup.calls == []


def test_the_move_stops_records_renames_and_removes_the_host_dir(w):
    w.installed(DAEMONS=SOCKET)
    old, cache = w.legacy(), w.legacy("cache")
    stopped: list = []
    assert home.move("demo", stopped, say=w.lines.append) is stopped
    assert [(s.unit, s.marked) for s in stopped] == [
        ("moxi-demo-relay.socket", True), (SERVICE, True)]
    assert w.calls("stop") == [("stop", "moxi-demo-relay.socket"), ("stop", SERVICE)]
    assert (w.home / "state" / "demo" / "data.txt").read_text() == "live"
    assert (w.home / "cache" / "demo" / "data.txt").exists()
    assert not old.exists() and not old.parent.exists() and not cache.parent.exists()
    assert w.calls("start") == []          # the start is the settle step's


def test_an_inactive_marked_daemon_is_neither_stopped_nor_recorded(w):
    w.installed(DAEMONS=TWO)
    w.sup.units["moxi-demo-aux.service"]["active"] = False
    w.legacy()
    stopped = home.move("demo", [])
    assert [s.unit for s in stopped] == [SERVICE]


@pytest.mark.parametrize("case", ["both", "units_from", "overrun", "unmarked", "device"])
def test_each_refusal_comes_before_any_stop(w, monkeypatch, case):
    units_from = None
    if case == "units_from":
        units_from = "def units():\n    raise OSError('no config')\n"
    if case == "overrun":
        monkeypatch.setattr(_declare, "UNITS_FROM_SECONDS", 0.2)
        units_from = "import time\ndef units():\n    time.sleep(3)\n"
    w.installed(DAEMONS=ONE, **({} if units_from is None else {}))
    if units_from is not None:
        w.module(DAEMONS=ONE, units_from=units_from)
    old = w.legacy()
    if case == "both":
        (w.home / "state" / "demo").mkdir()
        (w.home / "state" / "demo" / "new.txt").write_text("new")
    if case == "unmarked":
        (w.root / SERVICE).write_text("[Service]\nExecStart=/bin/true\n")
    if case == "device":
        for name in ("stat", "lstat"):
            real = getattr(os, name)

            def stat(path, *a, real=real, **k):
                st = real(path, *a, **k)
                if Path(path) == old:
                    return os.stat_result((*st[:2], st.st_dev + 1, *st[3:]))
                return st
            monkeypatch.setattr(os, name, stat)
    stopped: list = []
    with pytest.raises(home.MoveError) as caught:
        home.move("demo", stopped)
    assert caught.value.refused and stopped == []
    assert w.calls("stop") == [] and (old / "data.txt").exists()
    line = caught.value.line
    assert {"both": f"both {old} and {w.home / 'state' / 'demo'} hold its state data",
            "units_from": "demo: can't tell what to stop (UNITS_FROM failed: OSError: "
                          "no config); nothing moved",
            "overrun": "UNITS_FROM failed: did not finish in 0.2 s",
            "unmarked": f"{SERVICE} was not written by moxi; `moxi install demo "
                        "--replace` moves it to DATA/moxi/displaced/",
            "device": "are on different file systems"}[case] in line


def test_with_replace_the_unmarked_running_unit_is_stopped_and_recorded(w):
    w.module(DAEMONS=ONE)
    (w.root / SERVICE).write_text("[Service]\nExecStart=/bin/true\n")
    w.sup.reload()
    w.sup.state(SERVICE)["active"] = True
    w.legacy()
    stopped = home.move("demo", [], replace=True)
    assert [(s.unit, s.marked) for s in stopped] == [(SERVICE, False)]
    assert (w.home / "state" / "demo").is_dir()


def test_a_stop_that_fails_on_the_second_unit_raises_before_the_rename(w):
    w.installed(DAEMONS=TWO)
    w.sup.fail[("stop", "moxi-demo-aux.service")] = "Job timed out."
    old = w.legacy()
    stopped: list = []
    with pytest.raises(home.MoveError) as caught:
        home.move("demo", stopped)
    assert not caught.value.refused
    assert caught.value.line == "demo: moxi-demo-aux.service did not stop; nothing moved"
    assert [s.unit for s in stopped] == [SERVICE, "moxi-demo-aux.service"]
    assert (old / "data.txt").exists()


def test_an_empty_new_dir_is_replaced_and_an_empty_old_one_tidied(w):
    w.installed(DAEMONS=ONE)
    w.legacy()
    (w.home / "state" / "demo").mkdir()
    assert [s.unit for s in home.move("demo", [])] == [SERVICE]
    assert (w.home / "state" / "demo" / "data.txt").exists()
    old = w.legacy("cache", data=False)
    (w.home / "cache" / "demo").mkdir()
    w.sup.calls.clear()
    assert home.move("demo", []) == [] and w.sup.calls == []
    assert not old.exists()


# -- an old directory that is a symbolic link ---------------------------------------------

def home_rows(module="demo"):
    from moxi.doctor import _run

    return {r.name: r for r in _run.run([module]) if r.name.startswith("home ")}


def linked_legacy(w, *, relative=False, label="oldbox"):
    """The old state folder as a link to data kept elsewhere: the test is skipped from
    here on where this account may not make one."""
    need_symlinks()
    elsewhere = w.tmp / "disk" / "demo-state"
    elsewhere.mkdir(parents=True)
    (elsewhere / "data.txt").write_text("live")
    link = w.home / "state" / label / "demo"
    link.parent.mkdir(parents=True)
    link.symlink_to(os.path.relpath(elsewhere, link.parent) if relative else elsewhere)
    return link, elsewhere


def test_an_absolute_legacy_link_is_read_named_and_moved_as_the_link(w):
    w.installed(DAEMONS=ONE)
    link, elsewhere = linked_legacy(w)
    new = w.home / "state" / "demo"
    assert moxi.paths.Layout("demo").state_dir() == link
    row = home_rows()["home state"]
    assert (row.state, row.fix_command) == ("warn", "moxi install demo")
    assert row.problem == "The demo state folder still uses the old location"
    assert str(link) in row.detail
    stopped = home.move("demo", [])
    assert [s.unit for s in stopped] == [SERVICE]
    assert new.is_symlink() and new.resolve() == elsewhere.resolve()
    assert (new / "data.txt").read_text() == "live"
    assert not os.path.lexists(link) and not link.parent.exists()
    assert moxi.paths.Layout("demo").state_dir() == new
    assert "home state" not in home_rows()


def test_a_relative_legacy_link_refuses_the_move_before_any_stop(w):
    w.installed(DAEMONS=ONE)
    link, elsewhere = linked_legacy(w, relative=True)
    new = w.home / "state" / "demo"
    assert moxi.paths.Layout("demo").state_dir() == link
    stopped: list = []
    with pytest.raises(home.MoveError) as caught:
        home.move("demo", stopped)
    assert caught.value.refused and caught.value.only_move and stopped == []
    assert w.calls("stop") == []
    assert caught.value.line == (
        f"demo: {link} is a link to a relative path; make {link} an absolute link, or "
        f"move the folder to {new} by hand, then run `moxi install demo` again")
    assert link.is_symlink() and (link / "data.txt").read_text() == "live"
    row = home_rows()["home state"]
    assert row.problem == "The demo state folder still uses the old location"
    assert row.fix_command is None
    assert row.fix_words == home.link_fix("demo", link, new).replace("make ", "Make ", 1)


def test_with_two_labels_whose_first_is_a_link_all_three_take_the_first(w, monkeypatch):
    monkeypatch.setattr(moxi.paths, "_host_name", lambda: "thishost")
    w.installed(DAEMONS=ONE)
    link, elsewhere = linked_legacy(w)
    second = w.home / "state" / "thishost" / "demo"
    second.mkdir(parents=True)
    (second / "other.txt").write_text("other")
    assert moxi.paths.Layout("demo").state_dir() == link
    assert str(link) in home_rows()["home state"].detail
    assert [old for _, old, _ in home.legacy("demo")] == [link]
    home.move("demo", [])
    new = w.home / "state" / "demo"
    assert new.is_symlink() and (new / "data.txt").read_text() == "live"
    assert (second / "other.txt").exists()


def test_a_relative_legacy_link_lets_the_rest_of_the_install_run_and_exits_1(
        w, capsys, monkeypatch):
    w.installed(DAEMONS=ONE)
    link, _ = linked_legacy(w, relative=True)
    w.module(DAEMONS=ONE, version="0.2.0")
    code, out = settle(w, capsys, monkeypatch)
    assert code == 1
    assert "is a link to a relative path" in out
    assert "setup demo: done" in out
    assert _settle.setup_version("demo") == "0.2.0"
    assert w.calls("stop") == []                     # the move stopped nothing
    assert w.active(SERVICE)
    assert moxi.paths.Layout("demo").state_dir() == link


def test_the_move_takes_the_core_lock_nested(w, monkeypatch):
    w.installed(DAEMONS=ONE)
    taken = []
    real = files.lock
    monkeypatch.setattr(files, "lock", lambda p, **k: taken.append((p, k)) or real(p, **k))
    home.move("demo", [])
    assert taken[0] == (moxi.paths.core_lock(), {"nested": True})


# -- the settle step: every path starts exactly the record ---------------------------------

def test_a_clean_settle_moves_sets_up_applies_and_starts_the_record(w, capsys, monkeypatch):
    w.installed(DAEMONS=SOCKET)
    w.legacy()
    code, out = settle(w, capsys, monkeypatch)
    assert code == 0, out
    assert "setup demo: done" in out
    assert w.calls("stop", "start") == [
        ("stop", "moxi-demo-relay.socket"), ("stop", SERVICE),
        ("start", "moxi-demo-relay.socket"), ("start", SERVICE)]
    assert w.active(SERVICE)
    assert _settle.setup_version("demo") == "0.1.0"


def _other_command(w, *, keep=False):
    """The relay's socket daemon with another command: its service text changes and its
    socket set does not. (The name is longer, so the module file's size changes and its
    cached bytecode, written in the same second, is not taken for it.)"""
    console_script(moxi.paths._scripts(), "moxi-demo-relay-next")
    w.module(DAEMONS=SOCKET.replace("'moxi-demo-relay'", "'moxi-demo-relay-next'"
                                    + (", 'upgrade': 'keep'" if keep else "")))
    assert {c.kind: c.action for c in units.plan("demo")} == {"daemon": "change",
                                                              "socket": "keep"}


def _show_fails_after_the_move(w, monkeypatch):
    """The supervisor's `show` fails once the move has stopped the service, so the unit
    step's read of which services run fails and the move's own read does not."""
    def runner(cmd, **kw):
        if cmd[2:3] == ["show"] and ("stop", SERVICE) in w.sup.calls:
            w.sup.calls.append(tuple(a for a in cmd[2:] if a != "--"))
            import subprocess
            return subprocess.CompletedProcess(cmd, 1, "", "Failed to connect to bus\n")
        return w.sup(cmd, **kw)

    monkeypatch.setattr(w.backend, "runner", runner)


@pytest.mark.parametrize("read", ["answered", "failed"])
def test_after_a_move_a_changed_socket_daemon_starts_its_units_first_and_exits_0(
        w, capsys, monkeypatch, read):
    """The service's text changed and its set did not (`upgrade = "restart"`): the unit
    step starts the socket unit, then the service (after a `stop` that does nothing when
    the read failed, never a `restart`), and `resume`'s starts of the same ids are no-ops
    the supervisor refuses none of."""
    w.installed(DAEMONS=SOCKET)
    _other_command(w)
    w.legacy()
    if read == "failed":
        _show_fails_after_the_move(w, monkeypatch)
    code, out = settle(w, capsys, monkeypatch)
    assert code == 0, out
    assert "refusing" not in out
    sock = "moxi-demo-relay.socket"
    unit_step = [("start", sock), ("start", SERVICE)]
    if read == "failed":
        unit_step = [("stop", SERVICE)] + unit_step
    assert w.calls("stop", "start", "restart") == [
        ("stop", sock), ("stop", SERVICE), *unit_step, ("start", sock), ("start", SERVICE)]
    assert w.active(sock) and w.active(SERVICE)


@pytest.mark.parametrize("read", ["answered", "failed"])
def test_after_a_move_a_keep_socket_daemon_with_its_set_unchanged_waits_for_resume(
        w, capsys, monkeypatch, read):
    """`upgrade = "keep"` with an unchanged set: the unit step starts nothing, and
    `resume` starts the socket unit while the service is down, then the service."""
    monkeypatch.setattr(_plan, "ipv6_loopback", lambda: True)
    w.installed(DAEMONS=SOCKET.replace("'moxi-demo-relay'",
                                       "'moxi-demo-relay', 'upgrade': 'keep'"))
    _other_command(w, keep=True)
    w.legacy()
    if read == "failed":
        _show_fails_after_the_move(w, monkeypatch)
    code, out = settle(w, capsys, monkeypatch)
    assert code == 0, out
    sock = "moxi-demo-relay.socket"
    assert w.calls("stop", "start", "restart") == [
        ("stop", sock), ("stop", SERVICE), ("start", sock), ("start", SERVICE)]
    assert w.active(sock) and w.active(SERVICE)


@pytest.mark.parametrize("path", ["refusal", "rename", "setup", "exit", "command",
                                  "switch", "keep"])
def test_every_path_out_starts_exactly_the_recorded_units(w, capsys, monkeypatch, path):
    w.installed(DAEMONS=TWO)
    old = w.legacy()
    if path == "refusal":
        (w.home / "state" / "demo").mkdir()
        (w.home / "state" / "demo" / "x").write_text("x")
    if path == "rename":
        monkeypatch.setattr(os, "rename", lambda a, b: (_ for _ in ()).throw(
            PermissionError(13, "Permission denied")))
    if path == "command":
        moxi.paths.script("moxi-demo-relay").unlink()
    if path == "switch":
        w.module(DAEMONS="{'relay': {'command': 'moxi-demo-relay', 'switch': 'port'}, "
                         "'aux': {'command': 'moxi-demo-relay'}}")
    setup = {"setup": "fail", "exit": "exit"}.get(path, "ok")
    code, out = settle(w, capsys, monkeypatch, setup=setup)
    stops = [c[1] for c in w.calls("stop")]
    starts = [c[1] for c in w.calls("start")]
    if path == "refusal":
        assert code == 1 and stops == [] and starts == []
        assert (old / "data.txt").exists()
        return
    assert stops == [SERVICE, "moxi-demo-aux.service"]
    assert starts == stops, out
    assert code == (0 if path == "keep" else 1), out
    if path in ("setup", "exit"):
        assert "setup demo: failed" in out
    if path == "rename":
        assert "could not move" in out and (old / "data.txt").exists()


def test_replace_over_an_unmarked_active_unit_with_a_failing_setup_starts_it_again(
        w, capsys, monkeypatch):
    w.module(DAEMONS=ONE)
    (w.root / SERVICE).write_text("[Service]\nExecStart=/bin/true\n")
    w.sup.reload()
    w.sup.state(SERVICE)["active"] = True
    w.legacy()
    code, out = settle(w, capsys, monkeypatch, setup="fail", replace=True)
    assert code == 1
    assert w.calls("stop", "start") == [("stop", SERVICE), ("start", SERVICE)]
    assert "ExecStart=/bin/true" in (w.root / SERVICE).read_text()   # never displaced


def test_replace_whose_unit_step_refuses_the_unit_starts_the_old_one(w, capsys, monkeypatch):
    w.module(DAEMONS=ONE)
    (w.root / SERVICE).write_text("[Service]\nExecStart=/bin/true\n")
    w.sup.reload()
    w.sup.state(SERVICE)["active"] = True
    w.legacy()
    moxi.paths.script("moxi-demo-relay").unlink()
    code, out = settle(w, capsys, monkeypatch, replace=True)
    assert code == 1 and "no moxi-demo-relay in this environment" in out
    assert w.calls("start") == [("start", SERVICE)] and w.active(SERVICE)


def test_replace_that_displaces_the_unit_runs_the_new_marked_one(w, capsys, monkeypatch):
    w.module(DAEMONS=ONE)
    config.set_value("demo", "relay.enabled", value=True, by="test")
    (w.root / SERVICE).write_text("[Service]\nExecStart=/bin/true\n")
    w.sup.reload()
    w.sup.state(SERVICE)["active"] = True
    w.legacy()
    code, out = settle(w, capsys, monkeypatch, replace=True)
    assert code == 0, out
    assert "# moxi unit: demo/relay" in (w.root / SERVICE).read_text()
    assert w.active(SERVICE)
    assert w.calls("start")[-1] == ("start", SERVICE)   # resume's start: a no-op


def test_a_daemon_switched_off_and_removed_is_taken_off_the_record(w, capsys, monkeypatch):
    w.installed(DAEMONS="{'relay': {'command': 'moxi-demo-relay', "
                        "'switch': 'relay.enabled'}}")
    config._change("demo", "relay.enabled", "set", value=False, by="test")  # no apply yet
    w.sup.calls.clear()
    w.legacy()
    code, out = settle(w, capsys, monkeypatch)
    assert code == 0, out
    assert ("stop", SERVICE) in w.calls("stop") and w.calls("start") == []
    assert not (w.root / SERVICE).exists()


def test_a_run_time_daemon_turned_disabled_is_taken_off_the_record(w, capsys, monkeypatch,
                                                                    tmp_path):
    tool = tmp_path / "tool"
    tool.write_text("")
    body = ("def units():\n    return {'daemons': {'extra': {'argv': [%r]%s}}}\n")
    w.installed(units_from=body % (str(tool), ""))
    w.module(units_from=body % (str(tool), ", 'enabled': False"))
    w.legacy()
    code, out = settle(w, capsys, monkeypatch)
    assert code == 0, out
    assert ("stop", "moxi-demo-extra.service") in w.calls("stop")
    assert ("start", "moxi-demo-extra.service") not in w.calls("start")
    assert not w.active("moxi-demo-extra.service")


def test_a_rejected_run_time_daemon_is_stopped_and_started_again(w, capsys, monkeypatch,
                                                                  tmp_path):
    tool = tmp_path / "tool"
    tool.write_text("")
    w.installed(units_from=f"def units():\n    return {{'daemons': {{'extra': "
                           f"{{'argv': [{str(tool)!r}]}}}}}}\n")
    w.module(units_from="def units():\n    return {'daemons': {'extra': "
                        "{'argv': ['relative']}}}\n")
    w.legacy()
    code, out = settle(w, capsys, monkeypatch)
    assert code == 1   # plan refuses it (declaration)
    assert w.calls("stop", "start") == [("stop", "moxi-demo-extra.service"),
                                        ("start", "moxi-demo-extra.service")]


def test_a_change_that_drops_the_socket_takes_its_entry_out(w, capsys, monkeypatch):
    w.installed(DAEMONS=SOCKET)
    w.module(DAEMONS=ONE)
    w.legacy()
    code, out = settle(w, capsys, monkeypatch)
    assert code == 0, out
    assert ("stop", "moxi-demo-relay.socket") in w.calls("stop")
    assert ("start", "moxi-demo-relay.socket") not in w.calls("start")
    assert ("start", SERVICE) in w.calls("start", "restart") or w.active(SERVICE)


SOCKETS = ("{'relay': {'command': 'moxi-demo-relay', "
           "'socket': {'setting': 'port', 'addresses': ['127.0.0.1', '::1']}}}")


def test_a_socket_unit_the_set_dropped_leaves_the_record(w, capsys, monkeypatch):
    """The move stops every socket unit, then the plan drops the second address's: its
    file is gone, so its entry leaves the record and only the rest start again."""
    monkeypatch.setattr(_plan, "ipv6_loopback", lambda: True)
    w.installed(DAEMONS=SOCKETS)
    for unit in ("moxi-demo-relay.socket", "moxi-demo-relay-1.socket", SERVICE):
        w.sup.state(unit)["active"] = True
    w.module(DAEMONS=SOCKET)
    w.legacy()
    code, out = settle(w, capsys, monkeypatch)
    assert code == 0, out
    stops = w.calls("stop")
    assert stops.index(("stop", "moxi-demo-relay.socket")) < \
        stops.index(("stop", "moxi-demo-relay-1.socket")) < stops.index(("stop", SERVICE))
    assert ("disable", "--now", "moxi-demo-relay-1.socket") in w.calls("disable")
    assert not (w.root / "moxi-demo-relay-1.socket").exists()
    assert ("start", "moxi-demo-relay-1.socket") not in w.calls("start")
    starts = w.calls("start")
    assert starts.index(("start", "moxi-demo-relay.socket")) < starts.index(("start", SERVICE))
    assert w.active("moxi-demo-relay.socket") and w.active(SERVICE)


#: Shaped like ui's shell: two addresses, started by a connection while its switch is off.
STARTED_BY_A_CONNECTION = (
    "{'relay': {'command': 'moxi-demo-relay', 'socket': {'setting': 'port', "
    "'addresses': ['127.0.0.1', '::1'], 'start': {'login': 'relay.enabled'}}}}")


def test_a_reinstall_with_the_ipv6_socket_unit_failed_is_not_refused_for_its_port(
        w, capsys, monkeypatch):
    """127.0.0.1 answers, held by this home's own active socket unit, while the `::1`
    unit has failed and the daemon is idle: the settle step keeps the units and exits 0."""
    monkeypatch.setattr(_plan, "ipv6_loopback", lambda: True)
    w.module(DAEMONS=STARTED_BY_A_CONNECTION, ANNOUNCES="2")
    for change in units.plan("demo"):
        if change.digest is not None:
            _state.record("demo", change.name, change.digest)
    assert all(a.ok for a in units.apply(units.plan("demo"), say=w.lines.append))
    _settle.record_setup("demo", "0.1.0")
    w.sup.state(SERVICE)["active"] = False
    w.sup.props["moxi-demo-relay-1.socket"] = {"ActiveState": "failed"}
    monkeypatch.setattr(_plan, "answers",
                        lambda address, port, timeout=0.5: address == "127.0.0.1")
    code, out = settle(w, capsys, monkeypatch)
    assert code == 0, out
    assert "another port" not in out and "listens on" not in out


def test_a_dropped_socket_unit_takes_its_own_entry_out():
    def entry(unit):
        return units.Stopped("demo", "relay", unit, "fake", marked=True)

    stopped = [entry("moxi-demo-relay.socket"), entry("moxi-demo-relay-1.socket"),
              entry(SERVICE)]
    change = units.UnitChange("demo", "relay", "socket", "change", None,
                              (Path("/u/moxi-demo-relay.socket"),), None, "",
                              dropped=(Path("/u/moxi-demo-relay-1.socket"),))
    _settle._take_out(stopped, [units.Applied(change, ok=False)])
    assert len(stopped) == 3
    _settle._take_out(stopped, [units.Applied(change, ok=True)])
    assert [e.unit for e in stopped] == ["moxi-demo-relay.socket", SERVICE]


def test_only_a_daemons_or_its_sockets_change_takes_an_entry_out():
    def applied(kind, action, name="relay", paths=()):
        change = units.UnitChange("demo", name, kind, action, None, paths, None, "")
        return units.Applied(change, ok=True)

    def entry(name, unit):
        return units.Stopped("demo", name, unit, "fake", marked=True)

    stopped = [entry("relay", SERVICE), entry("relay", "moxi-demo-relay.socket"),
              entry("other", "moxi-demo-other.service")]
    _settle._take_out(stopped, [applied("timer", "remove"), applied("wrap", "remove")])
    assert [e.unit for e in stopped] == [SERVICE, "moxi-demo-relay.socket",
                                        "moxi-demo-other.service"]
    _settle._take_out(stopped, [applied("socket", "remove",
                                       paths=(Path("/u/moxi-demo-relay.socket"),))])
    assert [e.unit for e in stopped] == [SERVICE, "moxi-demo-other.service"]
    _settle._take_out(stopped, [applied("daemon", "remove")])
    assert [e.unit for e in stopped] == ["moxi-demo-other.service"]


def test_a_start_the_supervisor_refuses_is_reported_and_recorded(w, capsys, monkeypatch):
    w.installed(DAEMONS=ONE)
    w.legacy()
    w.sup.fail[("start", SERVICE)] = "Unit is masked."
    code, out = settle(w, capsys, monkeypatch, setup="fail")
    assert code == 1
    assert (f"demo: {SERVICE}: `systemctl --user start -- {SERVICE}` failed" in out
            and f"start it by hand: systemctl --user start -- {SERVICE}" in out), out
    records = json.loads((moxi.paths.Layout("demo").state_dir() / "doctor.json")
                         .read_text())
    assert records[f"resume:{SERVICE}"]["fix"] == f"systemctl --user start -- {SERVICE}"
    assert records[f"resume:{SERVICE}"]["text"] == (
        f"demo: {SERVICE}: `systemctl --user start -- {SERVICE}` failed: Unit is masked.")
    assert records[f"resume:{SERVICE}"]["problem"] == "Moxi could not restart the demo relay service"
    assert "fix_command" not in records[f"resume:{SERVICE}"]
    assert w.calls("enable") == []


def test_a_start_that_raises_is_recorded_with_its_by_hand_command(w, capsys, monkeypatch):
    w.installed(DAEMONS=ONE)
    w.legacy()

    def runner(cmd, **kw):
        if cmd[2:] == ["start", "--", SERVICE]:
            raise RuntimeError("the runner broke")
        return w.sup(cmd, **kw)

    monkeypatch.setattr(w.backend, "runner", runner)
    code, out = settle(w, capsys, monkeypatch, setup="fail")
    assert code == 1
    assert (f"demo: {SERVICE}: RuntimeError: the runner broke; start it by hand: "
            f"systemctl --user start -- {SERVICE}") in out, out
    records = json.loads((moxi.paths.Layout("demo").state_dir() / "doctor.json")
                         .read_text())
    assert records[f"resume:{SERVICE}"] | {"at": None} == {
        "text": f"demo: {SERVICE}: RuntimeError: the runner broke",
        "fix": f"systemctl --user start -- {SERVICE}", "at": None,
        "problem": "Moxi could not restart the demo relay service"}


@pytest.mark.parametrize(("backend", "name", "unit", "by_hand", "problem"), [
    ("systemd", "relay", "moxi-demo-relay.socket", "systemctl --user start -- moxi-demo-relay.socket",
     "Moxi could not restart the demo relay socket"),
    ("launchd", "socket", "moxi.demo.socket", "launchctl kickstart gui/1000/moxi.demo.socket",
     "Moxi could not restart the demo socket service"),
])
def test_a_failed_restart_names_the_kind_of_unit(w, monkeypatch, backend, name, unit, by_hand,
                                                 problem):
    from moxi.doctor import _run

    w.module(DAEMONS=SOCKET)
    step = _settle.Settle("demo", None, stopped=[
        units.Stopped("demo", name, unit, backend, marked=True)])
    monkeypatch.setattr(units, "resume", lambda _record: [
        units.Acted("demo", name, "start", ok=False,
                    lines=("start failed", f"start it by hand: {by_hand}"))])
    _settle._restart(step)
    key = f"resume:{unit}"
    row = next(row for row in _run.run(["demo"]) if row.name == f"record {key}")
    assert row.state == "fail"
    assert row.problem == problem
    assert row.fix == f"{by_hand}, then: moxi doctor --clear demo {key}"
    assert row.fix_command is None


def test_resume_records_clear_only_when_the_step_ends_clean(w, capsys, monkeypatch):
    w.installed(DAEMONS=ONE)
    doctor.record("demo", "old failure", key=f"resume:{SERVICE}", fix="x")
    doctor.record("demo", "other", key="other")
    path = moxi.paths.Layout("demo").state_dir() / "doctor.json"
    code, _ = settle(w, capsys, monkeypatch, setup="fail")
    assert code == 1 and f"resume:{SERVICE}" in json.loads(path.read_text())
    code, _ = settle(w, capsys, monkeypatch)
    assert code == 0
    assert set(json.loads(path.read_text())) == {"other"}


def resume_records():
    path = moxi.paths.Layout("demo").state_dir() / "doctor.json"
    return {k: v for k, v in json.loads(path.read_text()).items()
            if k.startswith("resume:")}


def test_a_resume_record_survives_a_clean_rerun_while_its_unit_is_down(
        w, capsys, monkeypatch):
    w.installed(DAEMONS=ONE)
    w.legacy()
    w.sup.fail[("start", SERVICE)] = "Unit is masked."
    code, _ = settle(w, capsys, monkeypatch)
    assert code == 1 and not w.active(SERVICE)
    record = resume_records()[f"resume:{SERVICE}"]
    assert record["problem"] == "Moxi could not restart the demo relay service"
    assert record["fix"] == f"systemctl --user start -- {SERVICE}"
    assert "fix_command" not in record
    # The re-run the failure line advises: nothing to move, the daemon planned keep.
    del w.sup.fail[("start", SERVICE)]
    code, _ = settle(w, capsys, monkeypatch)
    assert code == 0 and not w.active(SERVICE)
    assert resume_records()[f"resume:{SERVICE}"] == record
    # Started by hand: the next clean step clears it.
    w.sup.state(SERVICE)["active"] = True
    code, _ = settle(w, capsys, monkeypatch)
    assert code == 0 and resume_records() == {}


def test_a_failed_status_read_at_the_end_leaves_the_resume_record(w, capsys, monkeypatch):
    w.installed(DAEMONS=ONE)
    doctor.record("demo", "old failure", key=f"resume:{SERVICE}", fix="x")
    real = units.status

    def broken(*a, **k):
        raise RuntimeError("the supervisor did not answer")

    monkeypatch.setattr(units, "status", broken)
    code, _ = settle(w, capsys, monkeypatch)
    assert code == 0 and f"resume:{SERVICE}" in resume_records()
    monkeypatch.setattr(units, "status", real)
    code, _ = settle(w, capsys, monkeypatch)
    assert code == 0 and resume_records() == {}


def test_a_socket_s_resume_record_reads_the_socket_s_own_state(w, capsys, monkeypatch):
    w.installed(DAEMONS=SOCKET)
    sock = "moxi-demo-relay.socket"
    doctor.record("demo", "old failure", key=f"resume:{sock}", fix="x")
    w.sup.state(sock)["active"] = False
    code, _ = settle(w, capsys, monkeypatch)
    assert code == 0 and w.active(SERVICE)
    assert set(resume_records()) == {f"resume:{sock}"}
    w.sup.state(sock)["active"] = True
    code, _ = settle(w, capsys, monkeypatch)
    assert code == 0 and resume_records() == {}


@pytest.mark.parametrize("how", ["dropped", "switched off", "enabled false"])
def test_a_resume_record_for_a_unit_the_step_removed_or_disabled_clears(
        w, capsys, monkeypatch, tmp_path, how):
    tool = tmp_path / "tool"
    tool.write_text("")
    body = ("def units():\n    return {'daemons': {'aux': {'argv': [%r]%s}}}\n")
    w.installed(DAEMONS=ONE, units_from=body % (str(tool), ""))
    aux = "moxi-demo-aux.service"
    w.sup.state(aux)["active"] = False
    doctor.record("demo", "old failure", key=f"resume:{aux}", fix="x")
    if how == "dropped":
        w.module(DAEMONS=ONE)
    elif how == "switched off":
        w.module(DAEMONS=ONE,
                 units_from=body % (str(tool), ", 'switch': 'snapshot.enabled'"))
    else:
        w.module(DAEMONS=ONE, units_from=body % (str(tool), ", 'enabled': False"))
    code, out = settle(w, capsys, monkeypatch)
    assert code == 0, out
    assert resume_records() == {}


# -- a switch key other units also use ---------------------------------------------------

SHARED = ("{'relay': {'command': 'moxi-demo-relay', 'doc': 'the relay', "
          "'switch': 'snapshot.enabled'}}")
TIMER_TOO = ("{'snapshot': {'command': 'moxi-demo-relay', 'every': '5m', "
             "'doc': 'take a snapshot', 'switch': 'snapshot.enabled'}, "
             "'prune': {'command': 'moxi-demo-relay', 'every': '1h', "
             "'doc': 'prune', 'switch': 'snapshot.enabled'}}")
TIMER_FILE = "moxi-demo-snapshot.timer"


def shared_running(w, **names):
    """`relay` installed and running under switch snapshot.enabled, which reads on."""
    w.installed(DAEMONS=SHARED, **names)
    config.set_value("demo", "snapshot.enabled", value=True, by="test")
    assert w.active(SERVICE)
    w.sup.calls.clear()


def test_a_new_timer_sharing_a_running_daemon_s_switch_leaves_both_and_is_held(
        w, capsys, monkeypatch):
    shared_running(w)
    w.module(DAEMONS=SHARED, TIMERS=TIMER)
    before = moxi.paths.Layout("demo").config_file().read_bytes()
    code, out = settle(w, capsys, monkeypatch)
    assert code == 0, out
    assert moxi.paths.Layout("demo").config_file().read_bytes() == before
    assert w.active(SERVICE) and w.calls("stop", "disable") == []
    assert not (w.root / TIMER_FILE).exists()
    assert _state.recorded("demo", "snapshot") is None
    line = ("demo/snapshot: snapshot.enabled is also demo/relay's switch; set it with "
            "moxi config set demo snapshot.enabled; it is written while snapshot.enabled "
            "is false: moxi config set demo snapshot.enabled false, then: moxi install demo "
            "--units-only, then: moxi config set demo snapshot.enabled true")
    assert out.count(line) == 1, out
    assert "writes it, and asks" not in out
    from moxi.doctor import _run

    row = {r.name: r for r in _run.run(["demo"])}["timer snapshot"]
    assert (row.state, row.detail) == ("warn", "not installed")
    assert row.problem == "The demo snapshot timer has not been installed"
    assert row.fix_command is None
    assert row.fix_words == (
        "Turn off the shared setting, write the jobs, then turn it back on: "
        "moxi config set demo snapshot.enabled false, then: moxi install "
        "demo --units-only, then: moxi config set demo snapshot.enabled true")


def test_with_the_shared_key_off_the_timer_is_installed_off_and_the_key_left(
        w, capsys, monkeypatch):
    w.installed(DAEMONS=SHARED)
    w.module(DAEMONS=SHARED, TIMERS=TIMER)
    config_file = moxi.paths.Layout("demo").config_file()
    before = config_file.read_bytes() if config_file.exists() else None
    monkeypatch.setattr(_settle, "_ask", lambda q: pytest.fail("asked"))
    code, out = settle(w, capsys, monkeypatch)
    assert code == 0, out
    after = config_file.read_bytes() if config_file.exists() else None
    assert after == before
    assert (w.root / TIMER_FILE).exists()
    assert _state.recorded("demo", "snapshot") is not None
    assert units.written("demo", "snapshot").person is False
    assert ("demo/snapshot: snapshot.enabled is also demo/relay's switch; set it with "
            "moxi config set demo snapshot.enabled\n") in out
    assert "it is written while" not in out


def test_a_changed_timer_sharing_the_key_is_held_while_it_reads_on(w, capsys, monkeypatch):
    shared_running(w, TIMERS=TIMER)
    assert (w.root / TIMER_FILE).exists()
    text = (w.root / TIMER_FILE).read_text()
    w.module(DAEMONS=SHARED, TIMERS=TIMER.replace("'5m'", "'10m'"))
    code, out = settle(w, capsys, monkeypatch)
    assert code == 0, out
    assert (w.root / TIMER_FILE).read_text() == text
    assert w.active(SERVICE) and w.calls("stop", "disable") == []
    assert "it is written while snapshot.enabled is false" in out


def test_two_timers_on_one_key_never_reset_each_other(w, capsys, monkeypatch):
    one = ("{'snapshot': {'command': 'moxi-demo-relay', 'every': '5m', "
           "'doc': 'take a snapshot', 'switch': 'snapshot.enabled'}}")
    w.installed(TIMERS=one)
    config.set_value("demo", "snapshot.enabled", value=True, by="test")
    w.module(TIMERS=TIMER_TOO)
    code, out = settle(w, capsys, monkeypatch)
    assert code == 0, out
    assert config.load("demo", config.schema_for(moxi.modules.load("demo")))[
        "snapshot.enabled"] is True
    assert not (w.root / "moxi-demo-prune.timer").exists()
    assert "demo/prune: snapshot.enabled is also demo/snapshot's switch" in out


def test_setup_json_holds_the_version_and_a_new_version_restarts(w, capsys, monkeypatch):
    w.installed(DAEMONS=ONE)
    code, _ = settle(w, capsys, monkeypatch)
    assert code == 0 and w.calls("restart") == []
    w.module(DAEMONS=ONE, version="0.2.0")
    w.sup.calls.clear()
    code, _ = settle(w, capsys, monkeypatch)
    assert code == 0 and w.calls("restart") == [("restart", SERVICE)]
    assert _settle.setup_version("demo") == "0.2.0"
    code, _ = settle(w, capsys, monkeypatch, setup="fail")
    assert _settle.setup_version("demo") == "0.2.0"


@pytest.mark.parametrize("setup", ["fail", "exit"])
def test_a_failed_setup_leaves_setup_json_alone(w, capsys, monkeypatch, setup):
    w.installed(DAEMONS=ONE)
    before = _settle.setup_path().read_bytes()
    w.module(DAEMONS=ONE, version="0.2.0")
    code, out = settle(w, capsys, monkeypatch, setup=setup)
    assert code == 1 and "setup demo: failed" in out
    assert _settle.setup_path().read_bytes() == before
    assert _settle.setup_version("demo") == "0.1.0"


def test_a_module_without_setup_still_settles_and_is_recorded(w, capsys, monkeypatch):
    w.module(DAEMONS=ONE, SETUP="None")
    code, out = settle(w, capsys, monkeypatch)
    assert code == 0, out
    assert "setup demo" not in out
    assert _settle.setup_version("demo") == "0.1.0"


def test_setup_ran_reads_the_record_the_settle_step_keeps(w, capsys, monkeypatch):
    """`moxi.modules.setup_ran` is the record made public: False before any settle and
    after a failed one, True once `SETUP` ran (or there is none), False again once the
    uninstall forgets the module."""
    from moxi import modules

    w.module(DAEMONS=ONE)
    assert modules.setup_ran("demo") is False
    code, _ = settle(w, capsys, monkeypatch, setup="fail")
    assert code == 1 and modules.setup_ran("demo") is False
    code, _ = settle(w, capsys, monkeypatch)
    assert code == 0 and modules.setup_ran("demo") is True
    assert modules.setup_ran("other") is False
    _settle.forget_setup("demo")
    assert modules.setup_ran("demo") is False
    w.module(DAEMONS=ONE, SETUP="None")
    code, _ = settle(w, capsys, monkeypatch)
    assert code == 0 and modules.setup_ran("demo") is True


@pytest.mark.parametrize("text", ["not json", "[1, 2]", '{"demo": "0.1.0"}'])
def test_setup_ran_reads_a_broken_record_as_never_run(text):
    from moxi import modules

    _settle.setup_path().parent.mkdir(parents=True, exist_ok=True)
    _settle.setup_path().write_text(text)
    assert modules.setup_ran("demo") is False


# -- whether the step came to its end --------------------------------------------------------

@pytest.mark.parametrize("cut", ["units", "listeners"])
def test_a_step_cut_off_after_setup_stays_unfinished_until_one_ends(ear, capsys, monkeypatch,
                                                                    cut):
    ear.module(DAEMONS=ONE)
    listen(ear)
    real = units.plan

    def plan(*args, **kwargs):
        # A kill leaves the entry as it is here, and so does a signal.
        entry = _settle.setup_versions()["demo"]
        assert entry["version"] == "0.1.0" and entry["unfinished"] is True
        assert moxi.modules.setup_ran("demo") and not _settle.setup_finished("demo")
        if cut == "units":
            signal.raise_signal(TERM)
        return real(*args, **kwargs)
    with monkeypatch.context() as patch:
        patch.setattr(units, "plan", plan)
        if cut == "listeners":
            patch.setenv("MOXITEST_LISTEN_demo", "signal")
        _settle.install_handlers()
        code, out = settle(ear, capsys, monkeypatch)
    assert code == _settle.INTERRUPTED, out
    assert not _settle.setup_finished("demo")
    _settle._state.request = None
    # The setup alone leaves the units and the rest as they were left.
    assert setup_only(capsys, monkeypatch)[0] == 0
    assert not _settle.setup_finished("demo")
    code, out = settle(ear, capsys, monkeypatch)
    assert code == 0, out
    assert _settle.setup_finished("demo")
    assert setup_only(capsys, monkeypatch)[0] == 0 and _settle.setup_finished("demo")


def test_a_step_that_failed_came_to_its_end_all_the_same(ear, capsys, monkeypatch):
    """Its own line names the command to run again; no other module's install repeats it."""
    ear.module(DAEMONS=ONE)
    listen(ear)
    monkeypatch.setenv("MOXITEST_LISTEN_demo", "fail")
    code, _ = settle(ear, capsys, monkeypatch)
    assert code == 1 and _settle.setup_finished("demo")
    ear.module(DAEMONS=ONE, version="0.2.0")
    _settle.record_setup("demo", "0.1.0", unfinished=True)
    code, _ = settle(ear, capsys, monkeypatch, setup="fail")
    assert code == 1 and not _settle.setup_finished("demo")   # this one never got that far


def test_a_failed_setup_gives_the_flags_again(w, capsys, monkeypatch):
    w.module()
    monkeypatch.setenv("MOXITEST_SETUP", "fail")
    assert _settle.settle("demo", replace=True, accept_diff=True, install_skills=True) == 1
    assert ("The install stays; run `moxi install demo --replace --accept-diff --skills` again "
            "once the cause is fixed.\n") in capsys.readouterr().err
    assert _settle.settle("demo", install_skills=False) == 1
    assert "run `moxi install demo --no-skills` again" in capsys.readouterr().err


# -- the setup alone (`moxi install MODULE --setup-only`) ------------------------------------

def setup_only(capsys, monkeypatch, *, setup="ok", module="demo"):
    monkeypatch.setenv("MOXITEST_SETUP", setup)
    code = _settle.setup_only(module)
    out, err = capsys.readouterr()
    return code, out + err


def test_setup_only_runs_setup_and_records_the_version_and_nothing_else(w, capsys,
                                                                        monkeypatch):
    w.installed(DAEMONS=ONE)
    w.module(DAEMONS=TWO, version="0.2.0")      # a unit the full settle step would add
    old = w.legacy()
    code, out = setup_only(capsys, monkeypatch)
    assert code == 0, out
    assert "setup demo: running moxi_demo.setup:run" in out and "setup demo: done" in out
    assert _settle.setup_version("demo") == "0.2.0"
    assert w.sup.calls == []                     # no unit stopped, written or started
    assert (old / "data.txt").exists()           # no home move
    assert not (w.root / "moxi-demo-aux.service").exists()


@pytest.mark.parametrize("setup", ["fail", "exit"])
def test_a_failed_setup_only_exits_1_names_itself_and_records_nothing(w, capsys,
                                                                       monkeypatch, setup):
    w.installed(DAEMONS=ONE)
    before = _settle.setup_path().read_bytes()
    w.module(DAEMONS=ONE, version="0.2.0")
    code, out = setup_only(capsys, monkeypatch, setup=setup)
    assert code == 1
    assert "run `moxi install demo --setup-only` again once the cause is fixed" in out
    assert _settle.setup_path().read_bytes() == before


def test_setup_only_of_a_module_without_setup_says_so_and_records_nothing(w, capsys,
                                                                         monkeypatch):
    w.module(DAEMONS=ONE, SETUP="None")
    code, out = setup_only(capsys, monkeypatch)
    assert code == 0, out
    assert "setup demo: the module declares no SETUP; nothing ran and nothing was " \
           "recorded" in out
    assert not _settle.setup_path().exists()


def test_setup_only_of_a_module_not_installed_exits_1(w, capsys, monkeypatch):
    code, out = setup_only(capsys, monkeypatch, module="nothere")
    assert code == 1 and "setup nothere: not run, the module is absent" in out
    assert not _settle.setup_path().exists()


def test_the_setup_only_child_argv_and_its_parse():
    argv = _settle.child_argv("/py", "demo", setup_only=True)
    assert argv == ["/py", "-P", "-m", "moxi._settle", "--setup-only", "demo"]
    args = _settle._parse(argv[4:])
    assert args.setup_only and args.module == "demo" and not args.teardown
    assert _settle.setup_command("demo") == "moxi install demo --setup-only"


def test_only_a_setup_child_gets_the_store_upgrade_answer(monkeypatch):
    from moxi import CHECKOUT_STORE_UPGRADE_ENV

    monkeypatch.setattr(moxi, "_checkout_store_upgrade", True)
    base = {CHECKOUT_STORE_UPGRADE_ENV: "stale", "KEPT": "yes"}
    setup = _settle.child_argv("/py", "demo", setup_only=True)
    settle = _settle.child_argv("/py", "demo")
    units = _settle.child_argv("/py", "demo", units_only=True)
    teardown = _settle.child_argv("/py", "demo", teardown=True)

    assert _settle._child_env(setup, base)[CHECKOUT_STORE_UPGRADE_ENV] == "1"
    assert _settle._child_env(settle, base)[CHECKOUT_STORE_UPGRADE_ENV] == "1"
    assert CHECKOUT_STORE_UPGRADE_ENV not in _settle._child_env(units, base)
    assert CHECKOUT_STORE_UPGRADE_ENV not in _settle._child_env(teardown, base)
    assert _settle._child_env(setup, base)["KEPT"] == "yes"


@pytest.mark.parametrize("stood", [None, "1", "0"])
def test_every_child_is_told_whether_a_person_typed_the_install(stood):
    """Whatever stood in the install's own environment; without an answer it is a no."""
    base = {} if stood is None else {_install_person.INSTALL_PERSON_ENV: stood}
    for how in ({}, {"setup_only": True}, {"units_only": True}, {"teardown": True}):
        argv = _settle.child_argv("/py", "demo", **how)
        told = [_settle._child_env(argv, base, **given)[_install_person.INSTALL_PERSON_ENV]
                for given in ({"person": True}, {"person": False}, {})]
        assert told == ["1", "0", "0"]


def test_a_teardown_is_told_that_nobody_is_there(monkeypatch):
    from moxi import files, uninstall

    monkeypatch.setenv(_install_person.INSTALL_PERSON_ENV, "1")
    envs = []

    def start(argv, env, fd):
        envs.append(env)
        raise OSError("not started")
    monkeypatch.setattr(_settle, "_start", start)
    with files.lock(moxi.paths.core_lock()):
        uninstall.run_teardown("/py", "demo")
    assert [env[_install_person.INSTALL_PERSON_ENV] for env in envs] == ["0"]


@pytest.mark.parametrize("claimed, value, stdin, stdout, agent, typed, expected", [
    (True, "1", True, True, None, True, True),
    (True, "1", True, True, None, False, False),
    (False, "1", True, True, None, None, False),
    (True, "0", True, True, None, None, False),
    (True, None, True, True, None, None, False),
    (True, "yes", True, True, None, None, False),
    (True, "1", False, True, None, None, False),
    (True, "1", True, False, None, None, False),
    (True, "1", True, True, "claude", None, False)])
def test_a_child_has_a_person_only_by_the_claim_the_answer_and_its_own_look(
        monkeypatch, claimed, value, stdin, stdout, agent, typed, expected):
    """`typed` None: the walk to the install above is not made. Else it is made once."""
    from moxi.terminal import _record, _walk

    walks = []
    monkeypatch.setattr(_install_person, "_told", None)
    monkeypatch.setattr(_install_person, "_typed", None)
    monkeypatch.setattr(_walk, "under_typed_install", lambda: walks.append(1) or typed)
    monkeypatch.setattr("moxi.terminal.person", lambda: pytest.fail("the walk was asked"))
    monkeypatch.setattr("moxi.terminal.agent", lambda: agent)
    monkeypatch.setattr(_record, "_stream_terminal",
                        lambda stream, *, is_output: stdout if is_output else stdin)
    monkeypatch.delenv(_install_person.INSTALL_PERSON_ENV, raising=False)
    if value is not None:
        monkeypatch.setenv(_install_person.INSTALL_PERSON_ENV, value)
    _install_person.take(claimed=claimed)
    assert _install_person.INSTALL_PERSON_ENV not in os.environ
    assert walks == []
    assert _install_person.person() is expected and _install_person.person() is expected
    assert len(walks) == (0 if typed is None else 1)


@pytest.mark.parametrize("there", [True, False])
def test_outside_an_install_the_terminal_s_person_test_answers(monkeypatch, there):
    """Also with the answer in the environment: only a settle child reads it."""
    monkeypatch.setattr("moxi.terminal.person", lambda: there)
    monkeypatch.setenv(_install_person.INSTALL_PERSON_ENV, "0" if there else "1")
    assert _install_person.person() is there


def test_a_question_reaches_a_terminal_that_is_no_console(monkeypatch):
    """Git Bash's window gives a native program pipes, which the person test counts as a
    terminal, so the question must be asked there and not taken as a no."""
    monkeypatch.setattr(sys, "stdin", io.StringIO("y\n"))
    monkeypatch.setattr("builtins.input", lambda question: "y")
    assert _settle._ask("Move it? ") is False
    monkeypatch.setattr("moxi.terminal.keyboard", lambda stdin: True)
    assert _settle._ask("Move it? ") is True


@pytest.mark.parametrize("there", ["a person", "no terminal", "an agent's terminal"])
def test_a_new_switched_timer_is_off_whoever_runs_the_install(w, capsys, monkeypatch, there):
    w.module(TIMERS=TIMER)
    if there == "a person":
        at_terminal(monkeypatch)
    if there == "an agent's terminal":
        an_agent_at_a_terminal(monkeypatch)
    monkeypatch.setattr("builtins.input", lambda q: pytest.fail("asked"))
    code, out = settle(w, capsys, monkeypatch)
    assert code == 0, out
    assert "turn it on with" not in out
    assert value("snapshot.enabled") == (False, "file")
    assert _state.recorded("demo", "snapshot") is not None
    assert (w.root / "moxi-demo-snapshot.timer").exists()
    assert units.written("demo", "snapshot").person is False


def test_an_install_choice_that_is_a_timer_s_switch_is_settled_off(w, capsys, monkeypatch):
    """The timer's switch is written off after the choice is settled, by the install too,
    so it still reads as nobody's answer."""
    qmodule(w, {"snapshot.enabled": "Take snapshots"}, TIMERS=TIMER)
    code, out = settle(w, capsys, monkeypatch)
    assert code == 0, out
    assert value("snapshot.enabled") == (False, "file")
    assert entries() == {"snapshot.enabled": False}
    assert _settle.unanswered("demo", moxi.modules.load("demo")) == ["snapshot.enabled"]


def test_a_choice_a_new_install_turns_on_and_its_timer_sets_off_is_settled_off(
        w, capsys, monkeypatch):
    qmodule(w, {"snapshot.enabled": "Take snapshots"}, TIMERS=TIMER,
            QUESTIONS_YES="('snapshot.enabled',)")
    code, out = settle(w, capsys, monkeypatch)
    assert code == 0, out
    assert value("snapshot.enabled") == (False, "file")
    assert entries() == {"snapshot.enabled": False}


@pytest.mark.parametrize("person, by_hand, after", [
    ("true", False, False), ("false", False, "answered"), (None, True, False)],
    ids=["on", "off", "on by hand"])
def test_a_changed_timer_set_off_leaves_no_answer_of_the_install_s_own(
        w, capsys, monkeypatch, person, by_hand, after):
    from moxi import cli

    qmodule(w, {"snapshot.enabled": "Take snapshots"}, TIMERS=TIMER)
    settle(w, capsys, monkeypatch)
    if by_hand:
        config.set_value("demo", "snapshot.enabled", value=True, by="test")
    else:
        monkeypatch.setattr("moxi.units._turn_on.refusal", lambda *a, **k: None)
        assert cli.main(["config", "set", "demo", "snapshot.enabled", person]) == 0
        assert entries() == {"snapshot.enabled": "answered"}
    qmodule(w, {"snapshot.enabled": "Take snapshots"}, TIMERS=TIMER.replace("5m", "10m"))
    code, out = settle(w, capsys, monkeypatch)
    assert code == 0, out
    assert value("snapshot.enabled") == (False, "file")
    assert entries() == {"snapshot.enabled": after}
    mark = shown(capsys)["snapshot.enabled"]["install"]
    assert (mark["answered"], mark["settled"]) == (after == "answered", after is False)


def test_a_new_timer_set_off_over_a_switch_already_on_leaves_no_answer(w, capsys,
                                                                       monkeypatch):
    qmodule(w, {"snapshot.enabled": "Take snapshots"})
    config.set_value("demo", "snapshot.enabled", value=True, by="test")
    settle(w, capsys, monkeypatch)
    assert entries() == {"snapshot.enabled": "answered"}
    qmodule(w, {"snapshot.enabled": "Take snapshots"}, TIMERS=TIMER)
    code, out = settle(w, capsys, monkeypatch)
    assert code == 0, out
    assert value("snapshot.enabled") == (False, "file")
    assert entries() == {"snapshot.enabled": False}


def test_a_changed_timer_is_switched_off_again_and_an_unchanged_one_left(w, capsys,
                                                                       monkeypatch):
    w.module(TIMERS=TIMER)
    settle(w, capsys, monkeypatch)
    config.set_value("demo", "snapshot.enabled", value=True, by="test")
    code, out = settle(w, capsys, monkeypatch)
    assert code == 0 and "snapshot" not in out
    assert units.written("demo", "snapshot").person is False
    w.module(TIMERS=TIMER.replace("5m", "10m"))
    code, out = settle(w, capsys, monkeypatch)
    assert code == 0, out
    assert ("demo/snapshot changed (its schedule or command), so it is off again: moxi "
            "config set demo snapshot.enabled true") in out
    assert "false" in moxi.paths.Layout("demo").config_file().read_text()


# -- the units alone (`moxi install MODULE --units-only`) ---------------------------------------

#: A timer with no switch, declared at run time: it reads its own key when it runs.
SWITCHLESS = f"""
def units():
    return {{"timers": {{"tick": {{"argv": [{sys.executable!r}], "every": "5m"}}}}}}
"""
TICK_FILE = "moxi-demo-tick.timer"
WAITS = ("demo/snapshot would run as changed; ask the operator to run `moxi install demo "
         "--units-only` in their own terminal.")
#: The same hold with services installed: the approval path.
WAITS_SERVICES = ("demo/snapshot would run as changed. Run `moxi install demo`, which "
                  "writes it off, then `moxi services enable demo/snapshot`, which asks "
                  "the operator's approval.")


def units_only(capsys, *, replace=False):
    capsys.readouterr()
    code = _settle.units_only("demo", replace=replace)
    out, err = capsys.readouterr()
    return code, out + err


def an_agent_at_a_terminal(monkeypatch):
    monkeypatch.setattr(sys, "stdin", Tty())
    monkeypatch.setattr("moxi.terminal.agent", lambda *a, **k: "claude")
    monkeypatch.setattr("builtins.input", lambda q: pytest.fail("asked"))


def switched_on(w):
    """demo declaring TIMER, its switch reading on, no unit written and no entry."""
    w.module(TIMERS=TIMER)
    config.set_value("demo", "snapshot.enabled", value=True, by="test")


def test_units_only_writes_a_daemon_and_runs_nothing_else(w, capsys, monkeypatch):
    w.module(DAEMONS=ONE, QUESTIONS="{'relay.enabled': 'Run the relay?'}")
    old = w.legacy()
    monkeypatch.setattr("builtins.input", lambda q: pytest.fail("asked"))
    monkeypatch.setattr(_settle, "_later_steps", lambda step: pytest.fail("later steps"))
    code, out = units_only(capsys)
    assert code == 0, out
    assert (w.root / SERVICE).exists() and w.active(SERVICE)
    assert "setup demo" not in out and not _settle.setup_path().exists()
    assert (old / "data.txt").exists()
    assert recorded_questions() == {}


def test_units_only_restarts_nothing_for_a_version_and_a_rerun_does_nothing(
        w, capsys, monkeypatch):
    w.installed(DAEMONS=ONE)
    w.module(DAEMONS=ONE, version="0.2.0")
    code, out = units_only(capsys)
    assert code == 0, out
    assert w.sup.calls == [] and _settle.setup_version("demo") == "0.1.0"
    assert out == "demo: its units are current; nothing was written\n"
    w.module(DAEMONS=TWO, version="0.2.0")
    code, out = units_only(capsys)
    assert code == 0 and w.calls("restart") == [] and w.active("moxi-demo-aux.service")
    w.sup.calls.clear()
    code, out = units_only(capsys)
    assert code == 0 and w.sup.calls == []
    assert "its units are current" in out


def test_a_switched_timer_on_with_nobody_at_the_keyboard_is_held_with_one_line(
        w, capsys, monkeypatch):
    switched_on(w)
    code, out = units_only(capsys)
    assert code == 3
    assert out == WAITS + "\n"
    assert not (w.root / TIMER_FILE).exists()
    assert value("snapshot.enabled") == (True, "file")
    assert _state.recorded("demo", "snapshot") is None
    an_agent_at_a_terminal(monkeypatch)
    code, again = units_only(capsys)
    assert (code, again) == (3, out)
    assert not (w.root / TIMER_FILE).exists()


@pytest.mark.parametrize("answer, on", [("y", True), ("", True), ("n", False)])
def test_a_switched_timer_on_at_the_keyboard_is_asked(w, capsys, monkeypatch, answer, on):
    switched_on(w)
    asked = at_terminal(monkeypatch, answer)
    code, out = units_only(capsys)
    assert code == 0, out
    assert asked == ["demo/snapshot: take a snapshot, every 5 minutes. Its switch "
                     "demo.snapshot.enabled is on; write it and let it run? [Y/n] "]
    assert (w.root / TIMER_FILE).exists()
    assert value("snapshot.enabled")[0] is on
    assert _state.recorded("demo", "snapshot") is not None


def test_a_paused_timer_stays_paused_through_an_agents_and_the_operators_units_only(
        w, capsys, monkeypatch):
    switched_on(w)
    units.put_pause("demo", "snapshot", until=None, by={"name": "lead-a"}, why="an update")
    before = units.pauses("demo", "snapshot")
    code, out = units_only(capsys)
    assert code == 3 and units.pauses("demo", "snapshot") == before, out
    at_terminal(monkeypatch, "y")
    monkeypatch.setattr("moxi._install_person.person", lambda: True)
    code, out = units_only(capsys)
    assert code == 0 and (w.root / TIMER_FILE).exists(), out
    assert units.written("demo", "snapshot").person is True
    assert units.pauses("demo", "snapshot") == before


@pytest.mark.parametrize("answer, approved", [("y", True), ("n", False)])
def test_units_only_marks_only_a_persons_yes_to_write_and_run(
        w, capsys, monkeypatch, answer, approved):
    switched_on(w)
    at_terminal(monkeypatch, answer)
    monkeypatch.setattr("moxi._install_person.person", lambda: True)
    code, out = units_only(capsys)
    record = units.written("demo", "snapshot")
    assert code == 0, out
    assert record is not None and record.person is approved


def test_a_switched_timer_off_is_written_and_recorded_with_nobody_there(
        w, capsys, monkeypatch):
    w.module(TIMERS=TIMER)
    an_agent_at_a_terminal(monkeypatch)
    code, out = units_only(capsys)
    assert code == 0, out
    assert (w.root / TIMER_FILE).exists()
    assert _state.recorded("demo", "snapshot") is not None
    assert config_text() == ""
    assert units.written("demo", "snapshot").person is False


def test_a_switchless_timer_waits_for_the_person_and_is_written_on_a_yes(
        w, capsys, monkeypatch):
    w.module(units_from=SWITCHLESS)
    code, out = units_only(capsys)
    assert code == 3
    assert out == ("demo/tick would run as changed; ask the operator to run `moxi "
                   "install demo --units-only` in their own terminal.\n")
    assert not (w.root / TICK_FILE).exists()
    asked = at_terminal(monkeypatch, "y")
    code, out = units_only(capsys)
    assert code == 0, out
    assert asked == ["demo/tick: tick, every 5 minutes. It runs when demo reads it "
                     "on; write it? [Y/n] "]
    assert (w.root / TICK_FILE).exists()


@pytest.mark.parametrize("answer, approved", [("y", True), ("n", False)])
def test_units_only_marks_only_a_persons_yes_to_a_switchless_timer(
        w, capsys, monkeypatch, answer, approved):
    w.module(units_from=SWITCHLESS)
    at_terminal(monkeypatch, answer)
    monkeypatch.setattr("moxi._install_person.person", lambda: True)
    code, out = units_only(capsys)
    record = units.written("demo", "tick")
    assert code == 0, out
    if approved:
        assert record is not None and record.person is True
    else:
        assert record is None


def test_a_declined_switchless_timer_is_not_written_and_exits_0(w, capsys, monkeypatch):
    w.module(units_from=SWITCHLESS)
    at_terminal(monkeypatch, "n")
    code, out = units_only(capsys)
    assert code == 0, out
    assert not (w.root / TICK_FILE).exists()
    assert "waits for" not in out


@pytest.mark.parametrize("unit", [TICK_FILE, TIMER_FILE])
def test_an_agent_s_replace_over_a_foreign_timer_file_is_held(w, capsys, monkeypatch, unit):
    if unit == TICK_FILE:
        w.module(units_from=SWITCHLESS)
    else:
        w.module(TIMERS=TIMER)
    config.set_value("demo", "snapshot.enabled", value=True, by="test")
    (w.root / unit).write_text("[Timer]\nOnCalendar=daily\n")
    an_agent_at_a_terminal(monkeypatch)
    code, out = units_only(capsys, replace=True)
    assert code == 3
    name = "tick" if unit == TICK_FILE else "snapshot"
    assert out == (f"demo/{name} would run as changed; ask the operator to run `moxi "
                   f"install demo --units-only --replace` in their own terminal.\n")
    assert (w.root / unit).read_text() == "[Timer]\nOnCalendar=daily\n"


def test_a_changed_timer_switched_on_keeps_its_old_unit_while_held(w, capsys, monkeypatch):
    w.installed(TIMERS=TIMER)
    config.set_value("demo", "snapshot.enabled", value=True, by="test")
    text = (w.root / TIMER_FILE).read_text()
    w.module(TIMERS=TIMER.replace("'5m'", "'10m'"))
    code, out = units_only(capsys)
    assert (code, out) == (3, WAITS + "\n")
    assert (w.root / TIMER_FILE).read_text() == text
    asked = at_terminal(monkeypatch, "y")
    code, out = units_only(capsys)
    assert code == 0, out
    assert asked == ["demo/snapshot changed (its schedule or command); write the new one "
                     "and keep it on? [Y/n] "]
    assert (w.root / TIMER_FILE).read_text() != text
    assert value("snapshot.enabled")[0] is True


@pytest.mark.parametrize("answer, approved", [("y", True), ("n", False)])
def test_units_only_marks_only_a_persons_yes_to_keep_a_changed_timer_on(
        w, capsys, monkeypatch, answer, approved):
    w.installed(TIMERS=TIMER)
    config.set_value("demo", "snapshot.enabled", value=True, by="test")
    w.module(TIMERS=TIMER.replace("'5m'", "'10m'"))
    at_terminal(monkeypatch, answer)
    monkeypatch.setattr("moxi._install_person.person", lambda: True)
    code, out = units_only(capsys)
    record = units.written("demo", "snapshot")
    assert code == 0, out
    assert record is not None and record.person is approved


def test_a_terminal_that_fails_the_person_test_is_asked_nothing_and_holds_the_timer(
        w, capsys, monkeypatch):
    switched_on(w)
    at_terminal(monkeypatch, "y")
    monkeypatch.setattr("moxi._install_person.person", lambda: False)
    monkeypatch.setattr("builtins.input", lambda q: pytest.fail("asked"))
    code, out = units_only(capsys)
    assert (code, out) == (3, WAITS + "\n")
    assert not (w.root / TIMER_FILE).exists()
    assert _state.recorded("demo", "snapshot") is None


def test_a_full_install_without_the_person_writes_a_new_timer_off(w, capsys, monkeypatch):
    switched_on(w)
    at_terminal(monkeypatch, "y")
    monkeypatch.setattr("moxi._install_person.person", lambda: False)
    monkeypatch.setattr("builtins.input", lambda q: pytest.fail("asked"))
    code, out = settle(w, capsys, monkeypatch)
    assert code == 0, out
    assert "turn it on with" not in out
    assert value("snapshot.enabled")[0] is False


@pytest.mark.parametrize("replace", [False, True])
def test_with_services_a_held_switched_timer_names_the_approval_path(
        w, capsys, monkeypatch, replace):
    w.site.module("services")
    moxi.modules.reset()
    switched_on(w)
    if replace:
        (w.root / TIMER_FILE).write_text("[Timer]\nOnCalendar=daily\n")
    code, out = units_only(capsys, replace=replace)
    assert code == 3
    if replace:
        assert out == ("demo/snapshot would run as changed. Run `moxi config set demo "
                       "snapshot.enabled false` and `moxi install demo --units-only "
                       "--replace`, which write it off, then `moxi services enable "
                       "demo/snapshot`, which asks the operator's approval.\n")
    else:
        assert out == WAITS_SERVICES + "\n"


#: The hold of a timer with no switch, with services installed: its approval path, and
#: the operator's own run beside it.
WAITS_SWITCHLESS = ("demo/tick would run as changed. Run `moxi services enable demo/tick`, "
                    "which asks the operator's approval and then writes it, or ask the "
                    "operator to run `moxi install demo --units-only` in their own "
                    "terminal.")


@pytest.mark.parametrize("who", ["nobody", "an agent"])
def test_with_services_a_held_switchless_timer_names_the_approval_path(
        w, capsys, monkeypatch, who):
    w.site.module("services")
    moxi.modules.reset()
    w.module(units_from=SWITCHLESS)
    if who == "an agent":
        an_agent_at_a_terminal(monkeypatch)
    code, out = units_only(capsys)
    assert code == 3
    assert out == WAITS_SWITCHLESS + "\n"
    # The step itself writes and records nothing: the write waits for the approval.
    assert not (w.root / TICK_FILE).exists()
    assert units.written("demo", "tick") is None


def test_with_services_a_person_s_own_run_of_a_switchless_timer_is_as_before(
        w, capsys, monkeypatch):
    w.site.module("services")
    moxi.modules.reset()
    w.module(units_from=SWITCHLESS)
    asked = at_terminal(monkeypatch, "y")
    monkeypatch.setattr("moxi._install_person.person", lambda: True)
    code, out = units_only(capsys)
    assert code == 0, out
    assert asked == ["demo/tick: tick, every 5 minutes. It runs when demo reads it "
                     "on; write it? [Y/n] "]
    assert "moxi services" not in out
    assert (w.root / TICK_FILE).exists()
    assert units.written("demo", "tick").person is True


def test_with_services_a_replace_over_a_foreign_switchless_file_is_the_operators(
        w, capsys, monkeypatch):
    w.site.module("services")
    moxi.modules.reset()
    w.module(units_from=SWITCHLESS)
    (w.root / TICK_FILE).write_text("[Timer]\nOnCalendar=daily\n")
    an_agent_at_a_terminal(monkeypatch)
    code, out = units_only(capsys, replace=True)
    assert code == 3
    assert out == ("demo/tick would run as changed; ask the operator to run `moxi "
                   "install demo --units-only --replace` in their own terminal.\n")
    assert (w.root / TICK_FILE).read_text() == "[Timer]\nOnCalendar=daily\n"


def test_automatic_timer_writes_are_not_approved(w, capsys, monkeypatch):
    w.module(TIMERS=TIMER)
    at_terminal(monkeypatch, "y")
    monkeypatch.setattr("moxi._install_person.person", lambda: False)
    code, out = units_only(capsys)
    assert code == 0, out
    assert units.written("demo", "snapshot").person is False


def test_a_yes_is_not_marked_over_a_record_file_moxi_cannot_read(w, capsys, monkeypatch):
    w.module(units_from=SWITCHLESS)
    at_terminal(monkeypatch, "y")
    monkeypatch.setattr("moxi._install_person.person", lambda: True)
    bad = b'{"version": 9, "units": {"other/row": {"digest": "x", "person": true}}}'
    _written.path().parent.mkdir(parents=True, exist_ok=True)
    _written.path().write_bytes(bad)
    code, out = units_only(capsys)
    assert "your yes is not recorded" in out and str(_written.path()) in out
    assert "its write is not recorded" in out
    assert _written.path().read_bytes() == bad


def test_a_person_mark_waits_for_a_failed_write_of_the_same_digest(
        w, capsys, monkeypatch):
    w.module(units_from=SWITCHLESS)
    at_terminal(monkeypatch, "y")
    monkeypatch.setattr("moxi._install_person.person", lambda: True)
    real_apply = units.apply

    def fail(changes, **kwargs):
        return [units.Applied(change, ok=False) for change in changes]

    monkeypatch.setattr(units, "apply", fail)
    code, _ = units_only(capsys)
    assert code == 1 and units.written("demo", "tick") is None
    pending = _written._read()["demo/tick"]
    assert pending["person"] is True

    monkeypatch.setattr(units, "apply", real_apply)
    [change] = units.plan("demo")
    [done] = real_apply([change], cleared={change.unit})
    assert done.ok and units.written("demo", "tick").person is True


def test_a_timer_on_a_shared_switch_reading_on_is_held_with_the_shared_line(
        w, capsys, monkeypatch):
    shared_running(w)
    w.module(DAEMONS=SHARED, TIMERS=TIMER)
    at_terminal(monkeypatch)                       # asked nothing, even at the keyboard
    code, out = units_only(capsys)
    assert code == 3
    assert out == ("demo/snapshot: snapshot.enabled is also demo/relay's switch; set it "
                   "with moxi config set demo snapshot.enabled; it is written while "
                   "snapshot.enabled is false: moxi config set demo snapshot.enabled "
                   "false, then: moxi install demo --units-only, then: moxi config set "
                   "demo snapshot.enabled true\n")
    assert not (w.root / TIMER_FILE).exists()
    assert _state.recorded("demo", "snapshot") is None


@pytest.mark.parametrize("shared", [False, True])
def test_a_kept_timer_with_no_entry_is_recorded_and_nothing_written(w, capsys, monkeypatch,
                                                                     shared):
    names = {"DAEMONS": SHARED} if shared else {}
    w.installed(TIMERS=TIMER, **names)
    config.set_value("demo", "snapshot.enabled", value=True, by="test")
    _state.forget("demo")
    w.sup.calls.clear()
    code, out = units_only(capsys)
    assert code == 0, out
    assert _state.recorded("demo", "snapshot") is not None
    assert w.sup.calls == [] and "waits" not in out


@pytest.mark.parametrize("on", [True, False])
def test_a_timer_whose_entry_matches_the_plan_is_written_asking_nothing(
        w, capsys, monkeypatch, on):
    w.installed(TIMERS=TIMER)
    config.set_value("demo", "snapshot.enabled", value=on, by="test")
    for path in w.root.glob("moxi-demo-snapshot.*"):
        path.unlink()                              # removed by hand
    entry = _state.read()["demo/snapshot"]
    an_agent_at_a_terminal(monkeypatch)
    code, out = units_only(capsys)
    assert code == 0, out
    assert (w.root / TIMER_FILE).exists()
    assert "waits" not in out
    assert value("snapshot.enabled")[0] is on
    assert _state.read()["demo/snapshot"] == entry


def test_a_switch_that_cannot_be_read_clears_no_switched_timer_and_exits_1(
        w, capsys, monkeypatch):
    switched_on(w)
    moxi.paths.Layout("demo").config_file().write_text("snapshot = [not toml\n")
    code, out = units_only(capsys)
    assert code == 1
    assert out.count("\n") == 1 and out.startswith("demo: its config cannot be read, so "
                                                   "no switched timer was written: ")
    assert not (w.root / TIMER_FILE).exists()


def test_a_held_timer_and_a_failed_unit_exit_1(w, capsys, monkeypatch):
    w.module(DAEMONS=ONE, TIMERS=TIMER)
    config.set_value("demo", "snapshot.enabled", value=True, by="test")
    (w.root / SERVICE).write_text("[Service]\nExecStart=/bin/true\n")
    code, out = units_only(capsys)
    assert code == 1
    assert WAITS in out


def test_units_only_of_a_module_not_installed_exits_1(w, capsys):
    code = _settle.units_only("nothere")
    assert code == 1
    assert "nothere: units not written, the module is absent" in capsys.readouterr().err


def test_the_units_only_child_argv_and_its_parse():
    argv = _settle.child_argv("/py", "demo", units_only=True, replace=True)
    assert argv == ["/py", "-P", "-m", "moxi._settle", "demo", "--units-only", "--replace"]
    args = _settle._parse(argv[4:])
    assert args.units_only and args.replace and not args.setup_only
    assert units.write_fix("demo") == "moxi install demo --units-only"
    assert units.write_fix("demo", replace=True) == "moxi install demo --units-only --replace"
    assert units.write_fix("demo", shared="a.on") == (
        "moxi config set demo a.on false, then: moxi install demo --units-only, then: "
        "moxi config set demo a.on true")


# -- signals in this process -----------------------------------------------------------------

def test_a_signal_during_setup_abandons_it_and_the_finally_starts_the_record(
        w, capsys, monkeypatch):
    w.installed(DAEMONS=ONE)
    w.legacy()
    _settle.install_handlers()
    code, out = settle(w, capsys, monkeypatch, setup="signal")
    assert code == _settle.INTERRUPTED
    assert "setup demo: interrupted" in out
    assert "demo: interrupted; started again 1 of the 1 units the move stopped" in out
    assert w.calls("stop", "start") == [("stop", SERVICE), ("start", SERVICE)]
    assert _settle.setup_version("demo") == "0.1.0"   # the old entry; SETUP didn't finish


def test_a_setup_that_catches_interrupted_still_stops_when_it_returns(w, capsys, monkeypatch):
    w.installed(DAEMONS=ONE)
    _settle.install_handlers()
    code, out = settle(w, capsys, monkeypatch, setup="catch")
    assert code == _settle.INTERRUPTED
    assert "setup demo: done" not in out


def test_a_signal_inside_a_held_span_lets_the_move_finish(w, capsys, monkeypatch):
    w.installed(DAEMONS=TWO)
    old = w.legacy()
    _settle.install_handlers()

    def runner(cmd, **kw):
        if cmd[2:5] == ["stop", "--", SERVICE]:
            signal.raise_signal(signal.SIGINT)
        return w.sup(cmd, **kw)
    monkeypatch.setattr(w.backend, "runner", runner)
    code, out = settle(w, capsys, monkeypatch)
    assert code == _settle.INTERRUPTED, out
    assert not old.exists()                                   # the rename finished
    assert [c[1] for c in w.calls("stop")] == [SERVICE, "moxi-demo-aux.service"]
    assert [c[1] for c in w.calls("start")] == [SERVICE, "moxi-demo-aux.service"]
    assert "setup demo" not in out                            # no step after the move


def test_a_signal_after_the_steps_flag_is_cleared_cannot_skip_the_restart(
        w, capsys, monkeypatch):
    w.installed(DAEMONS=ONE)
    w.legacy()
    _settle.install_handlers()
    monkeypatch.setattr(_settle, "_after_steps",
                        lambda: signal.raise_signal(TERM))
    code, out = settle(w, capsys, monkeypatch)
    assert code == _settle.INTERRUPTED, out
    assert w.calls("start") == [("start", SERVICE)]


def test_signals_during_the_restart_only_set_the_request(w, capsys, monkeypatch):
    w.installed(DAEMONS=TWO)
    w.legacy()
    _settle.install_handlers()
    real = units.resume

    def resume(stopped, **kw):
        signal.raise_signal(signal.SIGINT)
        signal.raise_signal(signal.SIGINT)
        return real(stopped, **kw)
    monkeypatch.setattr(units, "resume", resume)
    code, out = settle(w, capsys, monkeypatch)
    assert code == _settle.INTERRUPTED
    assert len(w.calls("start")) == 2
    assert "started again 2 of the 2 units" in out


def test_a_signal_ignored_at_start_stays_ignored(monkeypatch):
    saved = {s: signal.getsignal(s) for s in _settle.signals()}
    try:
        # A `nohup` start's SIGHUP; Windows has none, so SIGBREAK stands in there.
        if hasattr(signal, "SIGHUP"):
            ignored, handled = signal.SIGHUP, signal.SIGTERM
        else:
            ignored, handled = signal.SIGBREAK, signal.SIGINT
        signal.signal(ignored, signal.SIG_IGN)
        _settle.install_handlers()
        assert signal.getsignal(ignored) == signal.SIG_IGN
        assert signal.getsignal(handled) == _settle._on_signal
    finally:
        for signum, handler in saved.items():
            signal.signal(signum, handler)


def test_say_drops_every_line_after_the_terminal_is_gone(monkeypatch):
    class Gone:
        writes = 0

        def write(self, text):
            Gone.writes += 1
            raise OSError(5, "Input/output error")

        def flush(self):
            pass
    monkeypatch.setattr(_settle, "_lines", _settle._Lines())
    monkeypatch.setattr(sys, "stdout", Gone())
    _settle.say("one")
    _settle.say("two")
    assert Gone.writes == 1
    guarded = _settle._Guarded(Gone())
    assert guarded.write("three") == 5


# -- the teardown --------------------------------------------------------------------------

def test_teardown_codes(w, capsys, monkeypatch):
    w.site.write("moxi_demo/down.py", textwrap.dedent("""
        import os
        from moxi.modules import Refused
        def run():
            how = os.environ.get("MOXITEST_DOWN")
            if how == "refuse":
                raise Refused("its store holds unsent mail")
            if how == "fail":
                raise RuntimeError("broken")
        """))
    w.module(TEARDOWN="'moxi_demo.down:run'")
    for how, code in (("ok", 0), ("refuse", 3), ("fail", 1)):
        monkeypatch.setenv("MOXITEST_DOWN", how)
        assert _settle.teardown("demo") == code
    assert "demo: its store holds unsent mail" in capsys.readouterr().err


def test_a_teardown_that_returns_text_is_said_as_it_is(w, capsys):
    w.site.write("moxi_demo/down.py", textwrap.dedent("""
        def run():
            return "demo: the mail store was not emptied\\ndemo: run it again to finish"
        """))
    w.module(TEARDOWN="'moxi_demo.down:run'")
    assert _settle.teardown("demo") == 1
    err = capsys.readouterr().err
    assert "demo: the mail store was not emptied\ndemo: run it again to finish" in err
    assert "failed (exit" not in err


@pytest.mark.parametrize("target", ["moxi_demo.gone:run", "moxi_demo.down:missing"])
def test_a_teardown_that_cant_be_loaded_never_runs(w, capsys, target):
    w.site.write("moxi_demo/down.py", "def run():\n    raise RuntimeError('ran')\n")
    w.module(TEARDOWN=repr(target))
    assert _settle.teardown("demo") == _settle.NOT_RUN
    err = capsys.readouterr().err
    assert f"teardown demo: {target} can't be loaded (" in err and "ran" not in err


# -- what the step leaves for the list the install ends with ----------------------------------

@pytest.mark.parametrize("was_on", [True, False])
def test_a_changed_timer_is_noted_for_the_list_only_where_it_was_on(w, capsys, monkeypatch,
                                                                    was_on):
    from moxi import _choice_list

    w.module(TIMERS=TIMER)
    assert settle(w, capsys, monkeypatch)[0] == 0
    config.set_value("demo", "snapshot.enabled", value=was_on, by="test")
    _choice_list._begin()
    w.module(TIMERS=TIMER.replace("5m", "30m"), version="0.2.0")
    code, out = settle(w, capsys, monkeypatch)
    assert code == 0 and "changed (its schedule or command), so it is off again" in out
    assert value("snapshot.enabled")[0] is False
    assert _choice_list._notes()["set_off"] == (
        {"demo": ["snapshot.enabled"]} if was_on else {})


def test_what_failed_is_noted_in_a_few_words(w, capsys, monkeypatch):
    from moxi import _choice_list

    _choice_list._begin()
    w.module(QUESTIONS="{'relay.nowhere': 'No such key'}")
    assert settle(w, capsys, monkeypatch, setup="fail")[0] == 1
    assert _choice_list._notes()["failed"] == {
        "demo": ["its setup failed", "an install choice was not settled"]}


# -- steps 4 to 6: skills, install choices, listeners -----------------------------------------

QSETTINGS = SETTINGS + """
[guard.push]
type = "bool"
default = false
doc = "Guard pushes."
read = "use"

[guard.force]
type = "bool"
default = false
doc = "Guard force pushes."
read = "use"

[guard.ask]
type = "bool"
default = false
doc = "Guard questions."
read = "use"

[guards]
type = "table"
items = "bool"
default = {}
doc = "Guards by name."
read = "use"

[count]
type = "int"
default = 0
doc = "A number."
read = "use"

[loud]
type = "bool"
default = true
doc = "On by default."
read = "use"

[envy]
type = "bool"
default = false
doc = "Read from the environment too."
read = "use"
env = "MOXI_DEMO_ENVY"
"""

LISTENER = """
import json, os

def _note(event, module, extra=None):
    with open(os.environ["MOXITEST_HEARD"], "a") as fh:
        fh.write(json.dumps({"who": WHO, "event": event, "module": module,
                             **(extra or {})}) + "\\n")

def on_install(module, found):
    from moxi import _questions
    how = os.environ.get("MOXITEST_LISTEN_" + WHO, "ok")
    seen = {"found": found.name, "questions": sorted(_questions.recorded(module))}
    _note("install", module, seen)
    if how == "fail":
        raise RuntimeError("no route")
    if how == "exit":
        raise SystemExit(2)
    if how == "signal":
        import signal
        signal.raise_signal(getattr(signal, "SIGBREAK", signal.SIGTERM))
    if how == "catch":
        import signal
        from moxi._settle import Interrupted
        try:
            signal.raise_signal(getattr(signal, "SIGBREAK", signal.SIGTERM))
        except Interrupted:
            _note("caught", module)

def on_uninstall(module):
    _note("uninstall", module)
"""


def qmodule(w, questions: dict, **names):
    """Module `demo` declaring `questions`, with switch-shaped keys and some that aren't."""
    w.module(QUESTIONS=repr(questions), **names)
    w.site.write("moxi_demo/settings.toml", QSETTINGS)


def listen(w, *, own=True, other=False):
    """`moxi.installs` listeners: module demo's own, and one of another module, ears."""
    if own:
        w.site.write("moxi_demo/installs.py", "WHO = 'demo'\n" + LISTENER)
        info = next(w.site.root.glob("moxi_demo-*.dist-info"))
        (info / "entry_points.txt").write_text(
            "[moxi.modules]\ndemo = moxi_demo.module\n"
            "[moxi.installs]\ndemo = moxi_demo.installs\n")
    if other:
        w.site.write("moxi_ears/__init__.py", "")
        w.site.write("moxi_ears/installs.py", "WHO = 'ears'\n" + LISTENER)
        w.site.write("moxi_ears-0.1.0.dist-info/METADATA",
                     "Metadata-Version: 2.1\nName: moxi-ears\nVersion: 0.1.0\n")
        w.site.write("moxi_ears-0.1.0.dist-info/entry_points.txt",
                     "[moxi.installs]\nears = moxi_ears.installs\n")
    moxi.modules.reset()


def heard(w) -> list[dict]:
    path = w.tmp / "heard.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines()]


@pytest.fixture
def ear(w, monkeypatch):
    monkeypatch.setenv("MOXITEST_HEARD", str(w.tmp / "heard.jsonl"))
    return w


class Tty:
    def isatty(self):
        return True


def at_terminal(monkeypatch, *answers):
    """Standard input a terminal and the person test passing, answering each question in
    turn; returns the questions asked."""
    asked: list[str] = []
    left = list(answers)
    monkeypatch.setattr(sys, "stdin", Tty())
    monkeypatch.setattr("moxi._install_person.person", lambda: True)
    monkeypatch.setattr("builtins.input", lambda q: asked.append(q) or left.pop(0))
    return asked


def config_text() -> str:
    path = moxi.paths.Layout("demo").config_file()
    return path.read_text() if path.exists() else ""


def value(key: str):
    """Key `key` of module demo as `moxi.config` reads it, and whether the file sets it."""
    settings = config.load("demo", config.schema_for(moxi.modules.load("demo")))
    return settings[key], settings.source(key)


def recorded_questions() -> dict:
    from moxi import _questions

    return _questions.read()


def entries() -> dict:
    """Module demo's record: each key's settled value, or "answered"."""
    return {key: entry.get("settled", "answered")
            for key, entry in recorded_questions().get("demo", {}).items()}


THREE = {"guard.push": "Guard pushes to main", "guard.force": "Guard force pushes",
         "guards.ask": "Guard questions"}


@pytest.mark.parametrize("there", ["a person", "no terminal", "an agent's terminal"])
def test_a_new_install_settles_each_choice_at_its_default_whoever_runs_it(
        w, capsys, monkeypatch, there):
    """Only the key the module suggests is turned on, as Enter at each question did."""
    qmodule(w, THREE, QUESTIONS_YES="('guard.push',)")
    if there == "a person":
        at_terminal(monkeypatch)
    if there == "an agent's terminal":
        an_agent_at_a_terminal(monkeypatch)
    monkeypatch.setattr("builtins.input", lambda q: pytest.fail("asked"))
    code, out = settle(w, capsys, monkeypatch)
    assert code == 0, out
    assert value("guard.push") == (True, "file")
    assert value("guard.force") == (False, "default")
    assert value("guards.ask")[0] is False and "ask" not in config_text()
    assert entries() == {"guard.push": True, "guard.force": False, "guards.ask": False}
    assert config.history("demo", "guard.push")[-1]["by"] == "moxi install"
    assert "guard" not in out
    before, record = config_text(), recorded_questions()
    code, out = settle(w, capsys, monkeypatch)
    assert code == 0 and config_text() == before and recorded_questions() == record


def test_the_choices_are_settled_before_setup(w, capsys, monkeypatch):
    qmodule(w, THREE, QUESTIONS_YES="('guard.push',)")
    seen = []
    real = _settle._setup
    monkeypatch.setattr(_settle, "_setup", lambda step: seen.append(entries()) or real(step))
    code, out = settle(w, capsys, monkeypatch)
    assert code == 0, out
    assert seen == [{"guard.push": True, "guard.force": False, "guards.ask": False}]


def test_an_update_writes_nothing_and_settles_what_it_adds_as_it_is(w, capsys, monkeypatch):
    qmodule(w, {"guard.force": "Guard force pushes"})
    settle(w, capsys, monkeypatch)
    qmodule(w, THREE, QUESTIONS_YES="('guard.push',)", version="0.2.0")
    before = config_text()
    code, out = settle(w, capsys, monkeypatch)
    assert code == 0, out
    assert config_text() == before and value("guard.push") == (False, "default")
    assert entries() == {"guard.push": False, "guard.force": False, "guards.ask": False}


@pytest.mark.parametrize("cut", ["before SETUP", "among the choices"])
def test_a_new_install_cut_off_is_still_a_new_install_the_next_time(
        w, capsys, monkeypatch, cut):
    qmodule(w, {"guard.force": "Guard force pushes", "guard.push": "Guard pushes to main"},
            QUESTIONS_YES="('guard.push',)")
    _settle.install_handlers()
    with monkeypatch.context() as patch:
        if cut == "before SETUP":
            patch.setattr(_settle, "_setup", lambda step: signal.raise_signal(TERM))
        else:
            from moxi import _questions
            real = _questions.record

            def record(*a, **k):
                real(*a, **k)
                signal.raise_signal(TERM)
            patch.setattr(_questions, "record", record)
        code, out = settle(w, capsys, monkeypatch)
        assert code == _settle.INTERRUPTED, out
        # The write and its record are one held span, so the stop came after both.
        assert entries() == ({"guard.force": False} if cut == "among the choices"
                             else {"guard.force": False, "guard.push": True})
    assert not moxi.modules.setup_ran("demo")
    _settle._state.request = None
    code, out = settle(w, capsys, monkeypatch)
    assert code == 0, out
    assert value("guard.push") == (True, "file")
    assert entries() == {"guard.force": False, "guard.push": True}


def test_a_key_the_config_file_already_sets_is_recorded_as_answered(w, capsys, monkeypatch):
    qmodule(w, THREE, QUESTIONS_YES="('guard.push',)")
    config.set_value("demo", "guard.push", value=False, by="test")
    config.set_value("demo", "guards.ask", value=True, by="test")
    before = config_text()
    lines = len(config.history("demo"))
    code, out = settle(w, capsys, monkeypatch)
    assert code == 0, out
    assert config_text() == before and len(config.history("demo")) == lines
    assert entries() == {"guard.push": "answered", "guard.force": False,
                         "guards.ask": "answered"}


def test_a_recorded_key_the_user_unsets_later_is_left(w, capsys, monkeypatch):
    qmodule(w, {"guard.push": "Guard pushes to main"}, QUESTIONS_YES="('guard.push',)")
    settle(w, capsys, monkeypatch)
    config.unset("demo", "guard.push", by="test")
    before = config_text()
    code, out = settle(w, capsys, monkeypatch)
    assert code == 0, out
    assert config_text() == before and value("guard.push") == (False, "default")
    assert entries() == {"guard.push": True}
    assert _settle.unanswered("demo", moxi.modules.load("demo")) == []


def test_a_choice_whose_setting_needs_an_absent_module_waits_for_it(w, capsys, monkeypatch):
    qmodule(w, {"guard.push": "Guard pushes to main", "guard.tray": "Guard the tray"},
            QUESTIONS_YES="('guard.tray',)")
    w.site.write("moxi_demo/settings.toml", QSETTINGS + """
[guard.tray]
type = "bool"
default = false
doc = "Guard the tray."
read = "use"
needs = "ears"
""")
    moxi.modules.reset()
    code, out = settle(w, capsys, monkeypatch)
    assert code == 0, out
    assert entries() == {"guard.push": False} and value("guard.tray") == (False, "default")
    assert _settle.unanswered("demo", moxi.modules.load("demo")) == ["guard.push",
                                                                     "guard.tray"]
    w.site.module("ears")
    moxi.modules.reset()
    # The module is set up already, so this is an update: settled, and not turned on.
    code, out = settle(w, capsys, monkeypatch)
    assert code == 0, out
    assert entries() == {"guard.push": False, "guard.tray": False}
    assert value("guard.tray") == (False, "default")


def test_a_crash_between_the_setting_and_its_record_keeps_what_was_written(
        w, capsys, monkeypatch):
    from moxi import _questions

    qmodule(w, {"guard.push": "Guard pushes to main"}, QUESTIONS_YES="('guard.push',)")
    with monkeypatch.context() as patch:
        patch.setattr(_questions, "record",
                      lambda *a, **k: (_ for _ in ()).throw(OSError("disk full")))
        code, out = settle(w, capsys, monkeypatch)
    assert code == 1 and "disk full" in out
    assert value("guard.push") == (True, "file") and recorded_questions() == {}
    code, out = settle(w, capsys, monkeypatch)
    assert code == 0, out
    assert value("guard.push") == (True, "file") and set(entries()) == {"guard.push"}


@pytest.mark.parametrize("key, why", [
    ("count", "switch count must be a bool setting read at use, with no env and default "
              "false"),
    ("loud", "switch loud must be a bool setting read at use"),
    ("envy", "switch envy must be a bool setting read at use"),
    ("nothere", "switch nothere is not a setting the module declares"),
])
def test_a_key_that_is_not_switch_shaped_is_not_settled_and_exits_1(
        w, capsys, monkeypatch, key, why):
    qmodule(w, {key: "A choice", "guard.push": "Guard pushes to main"})
    code, out = settle(w, capsys, monkeypatch)
    assert code == 1
    assert f"demo: install choice {key} not settled: {why}" in out
    # The good key is still settled, and setup ran.
    assert entries() == {"guard.push": False} and moxi.modules.setup_ran("demo")


# -- install choices on the Settings page: show --json's marks and moxi config answer ----------

def shown(capsys) -> dict:
    """`moxi config demo show --json`, by key, each key's entries by `<key>.<entry>`."""
    from moxi import cli

    capsys.readouterr()
    assert cli.main(["config", "demo", "show", "--json"]) == 0
    items = {}
    for item in json.loads(capsys.readouterr().out):
        items[item["name"]] = item
        for entry in item.get("entries", ()):
            items[f"{item['name']}.{entry['name']}"] = entry
    return items


def test_show_json_marks_each_install_question_and_records_nothing(w, capsys, monkeypatch):
    qmodule(w, {"guard.push": "Guard pushes to main", "guard.force": "Guard force pushes",
                "guards.ask": "Guard questions"}, QUESTIONS_YES="('guard.push',)")
    items = shown(capsys)
    assert items["guard.push"]["install"] == {"question": "Guard pushes to main",
                                              "answered": False, "suggested": True,
                                              "settled": False}
    assert items["guard.force"]["install"] == {"question": "Guard force pushes",
                                               "answered": False, "suggested": False,
                                               "settled": False}
    assert items["guards.ask"]["install"] == {"question": "Guard questions",
                                              "answered": False, "suggested": False,
                                              "settled": False}
    assert items["guard.ask"]["install"] is None and items["count"]["install"] is None
    assert recorded_questions() == {}


def test_a_key_the_file_sets_but_no_record_holds_shows_answered_and_stays_unrecorded(
        w, capsys, monkeypatch):
    qmodule(w, {"guard.push": "Guard pushes to main", "guard.force": "Guard force pushes"},
            QUESTIONS_YES="('guard.push',)")
    config.set_value("demo", "guard.push", value=False, by="test")
    items = shown(capsys)
    assert items["guard.push"]["install"]["answered"] is True
    assert items["guard.push"]["value"] is False and items["guard.push"]["source"] == "file"
    assert items["guard.force"]["install"]["answered"] is False
    assert recorded_questions() == {}
    assert _settle.unanswered("demo", moxi.modules.load("demo")) == ["guard.force"]


def test_a_settled_choice_shows_settled_until_somebody_answers_it(w, capsys, monkeypatch):
    from moxi import cli

    qmodule(w, THREE, QUESTIONS_YES="('guard.push',)")
    settle(w, capsys, monkeypatch)

    def marks() -> dict:
        items = shown(capsys)
        return {key: (items[key]["install"]["answered"], items[key]["install"]["settled"])
                for key in THREE}
    assert marks() == dict.fromkeys(THREE, (False, True))
    # Set to what it is already, set on and off again, and unset: each is an answer.
    for argv in (["set", "demo", "guard.force", "false"],
                 ["set", "demo", "guards.ask", "true"], ["set", "demo", "guards.ask", "false"],
                 ["unset", "demo", "guard.push"]):
        assert cli.main(["config", *argv]) == 0
    assert marks() == dict.fromkeys(THREE, (True, False))
    assert entries() == dict.fromkeys(THREE, "answered")
    code, out = settle(w, capsys, monkeypatch)
    assert code == 0, out
    assert entries() == dict.fromkeys(THREE, "answered")
    assert value("guard.push") == (False, "default")


def test_a_settled_choice_edited_in_the_file_shows_answered(w, capsys, monkeypatch):
    qmodule(w, THREE, QUESTIONS_YES="('guard.push',)")
    settle(w, capsys, monkeypatch)
    path = moxi.paths.Layout("demo").config_file()
    path.write_text(path.read_text().replace("push = true", "push = false"))
    items = shown(capsys)
    assert items["guard.push"]["install"] == {"question": "Guard pushes to main",
                                              "answered": True, "suggested": True,
                                              "settled": False}
    assert items["guard.force"]["install"]["answered"] is False


def test_a_refused_change_records_no_answer(w, capsys, monkeypatch):
    from moxi import cli

    qmodule(w, THREE)
    settle(w, capsys, monkeypatch)
    assert cli.main(["config", "set", "demo", "guard.push", "maybe"]) != 0
    assert entries()["guard.push"] is False
    assert cli.main(["config", "set", "demo", "count", "3"]) == 0
    assert set(entries()) == set(THREE)


def test_a_recorded_key_shows_answered(w, capsys, monkeypatch):
    from moxi import _questions

    qmodule(w, {"guard.push": "Guard pushes to main"})
    _questions.record("demo", "guard.push")
    assert shown(capsys)["guard.push"]["install"]["answered"] is True


@pytest.mark.parametrize("answer, on", [("on", True), ("off", False)])
def test_answer_sets_and_records_the_key(w, capsys, monkeypatch, answer, on):
    from moxi import cli

    qmodule(w, {"guard.push": "Guard pushes to main", "guards.ask": "Guard questions"})
    capsys.readouterr()
    assert cli.main(["config", "answer", "demo", "guard.push", answer, "--by", "ui"]) == 0
    assert capsys.readouterr().out == f"demo: guard.push answered {answer} (by ui)\n"
    assert value("guard.push") == (on, "file")
    assert set(recorded_questions()["demo"]) == {"guard.push"}
    assert config.history("demo", "guard.push")[-1]["by"] == "ui"
    assert shown(capsys)["guard.push"]["install"]["answered"] is True
    # A switch table's entry is answered the same way; --json says what changed.
    assert cli.main(["config", "answer", "demo", "guards.ask", answer, "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == {"changed": True, "problem": None,
                                                   "fix": None, "units": []}
    assert value("guards.ask") == (on, "file")
    assert set(recorded_questions()["demo"]) == {"guard.push", "guards.ask"}
    # A later install leaves both.
    monkeypatch.setattr("builtins.input", lambda q: pytest.fail("asked"))
    monkeypatch.setattr(sys, "stdin", Tty())
    code, out = settle(w, capsys, monkeypatch)
    assert code == 0, out


@pytest.mark.parametrize("module, key", [("demo", "count"), ("demo", "guard.force"),
                                         ("moxi", "guard.push"), ("nosuch", "guard.push")])
def test_answer_refuses_a_key_that_is_no_install_question(w, capsys, monkeypatch, module,
                                                         key):
    from moxi import cli

    qmodule(w, {"guard.push": "Guard pushes to main"})
    before = config_text()
    capsys.readouterr()
    assert cli.main(["config", "answer", module, key, "on"]) == 3
    assert f"moxi: config answer {module} {key}: " in capsys.readouterr().err
    assert cli.main(["config", "answer", module, key, "on", "--json"]) == 3
    said = json.loads(capsys.readouterr().out)
    assert said["changed"] is False and said["problem"]
    assert config_text() == before and recorded_questions() == {}


def test_answer_refuses_a_value_but_on_or_off(w, capsys):
    from moxi import cli

    qmodule(w, {"guard.push": "Guard pushes to main"})
    assert cli.main(["config", "answer", "demo", "guard.push", "true"]) == 2
    assert "invalid choice: 'true'" in capsys.readouterr().err
    assert recorded_questions() == {}


def test_answer_s_setting_and_record_are_one_held_span(w, capsys, monkeypatch):
    """A stop request while the answer is written lets the record follow it."""
    from moxi import cli

    qmodule(w, {"guard.push": "Guard pushes to main"})
    real = config._change

    def change_then_signal(*a, **k):
        done = real(*a, **k)
        _settle._on_signal(signal.SIGINT, None)   # what the handler does on a signal
        return done
    monkeypatch.setattr(config, "_change", change_then_signal)
    with pytest.raises(_settle.Interrupted):
        cli.main(["config", "answer", "demo", "guard.push", "on"])
    assert value("guard.push") == (True, "file")
    assert set(recorded_questions()["demo"]) == {"guard.push"}


# -- the listeners ----------------------------------------------------------------------------

def test_every_listener_hears_the_install_last_its_own_module_s_included(
        ear, capsys, monkeypatch):
    qmodule(ear, {"guard.push": "Guard pushes to main"}, DAEMONS=ONE)
    config.set_value("demo", "relay.enabled", value=True, by="test")
    listen(ear, other=True)
    at_terminal(monkeypatch, "n")
    code, out = settle(ear, capsys, monkeypatch)
    assert code == 0, out
    events = [e for e in heard(ear) if e["event"] == "install"]
    assert [(e["who"], e["module"]) for e in events] == [("demo", "demo"), ("ears", "demo")]
    # Each ran after the units and the questions: the unit file is written and the
    # question recorded by the time it was called.
    assert all(e["questions"] == ["guard.push"] and e["found"] == "demo" for e in events)
    assert (ear.root / SERVICE).exists()


def test_a_failing_listener_is_printed_the_rest_run_and_the_step_exits_1(
        ear, capsys, monkeypatch):
    ear.module()
    listen(ear, other=True)
    for how in ("fail", "exit"):
        monkeypatch.setenv("MOXITEST_LISTEN_demo", how)
        code, out = settle(ear, capsys, monkeypatch)
        assert code == 1, out
        why = "RuntimeError: no route" if how == "fail" else "SystemExit: 2"
        assert f"demo: the moxi.installs listener demo failed: {why}" in out
        assert [e["who"] for e in heard(ear) if e["event"] == "install"][-1] == "ears"


def test_a_listener_without_on_install_or_that_cannot_load_fails_the_step(
        ear, capsys, monkeypatch):
    ear.module()
    listen(ear, other=True)
    ear.site.write("moxi_ears/installs.py", "def on_uninstall(module):\n    pass\n")
    code, out = settle(ear, capsys, monkeypatch)
    assert code == 1
    assert "the moxi.installs listener ears failed: AttributeError" in out
    ear.site.write("moxi_ears/installs.py", "import no_such_module_here\n")
    drop_modules({"moxi_ears"})
    code, out = settle(ear, capsys, monkeypatch)
    assert code == 1
    assert "the moxi.installs listener ears failed: loading moxi_ears.installs" in out


@pytest.mark.parametrize("how", ["signal", "catch"])
def test_a_signal_in_a_listener_stops_the_step_before_the_next(ear, capsys, monkeypatch,
                                                               how):
    ear.module()
    listen(ear, other=True)
    monkeypatch.setenv("MOXITEST_LISTEN_demo", how)
    _settle.install_handlers()
    code, out = settle(ear, capsys, monkeypatch)
    assert code == _settle.INTERRUPTED
    assert "demo: interrupted; no later step ran" in out
    assert [e["who"] for e in heard(ear)] == (["demo"] if how == "signal"
                                              else ["demo", "demo"])


@pytest.mark.parametrize("path", ["setup", "refusal", "raised"])
def test_after_a_failed_setup_a_refused_move_or_an_exception_no_later_step_runs(
        ear, capsys, monkeypatch, path):
    qmodule(ear, {"guard.push": "Guard pushes to main"}, DAEMONS=ONE)
    listen(ear)
    if path == "refusal":
        ear.legacy()
        (ear.home / "state" / "demo").mkdir()
        (ear.home / "state" / "demo" / "x").write_text("x")
    if path == "raised":
        monkeypatch.setattr(units, "plan", lambda *a, **k: (_ for _ in ()).throw(
            KeyError("boom")))
    code, out = settle(ear, capsys, monkeypatch, setup="fail" if path == "setup" else "ok")
    assert code == 1, out
    assert heard(ear) == []
    # The choices are settled between the move and `SETUP`.
    assert entries() == ({} if path == "refusal" else {"guard.push": False})


@pytest.mark.parametrize("path", ["unit", "link"])
def test_a_refused_unit_or_a_relative_legacy_link_still_runs_the_later_steps(
        ear, capsys, monkeypatch, path):
    if path == "unit":
        moxi.paths.script("moxi-demo-relay").unlink()   # the plan refuses it
        qmodule(ear, {"guard.push": "Guard pushes to main"}, DAEMONS=ONE)
    else:
        ear.installed(DAEMONS=ONE)
        linked_legacy(ear, relative=True)
        qmodule(ear, {"guard.push": "Guard pushes to main"}, DAEMONS=ONE)
    listen(ear)
    code, out = settle(ear, capsys, monkeypatch)
    assert code == 1, out
    assert [e["who"] for e in heard(ear)] == ["demo"]
    assert set(recorded_questions()["demo"]) == {"guard.push"}


# -- the settings an install is given ---------------------------------------------------------

#: A `SETUP` that prints what it reads, as setup finds it.
READS = """
def run():
    from moxi import config, modules
    settings = config.load("demo", config.schema_for(modules.load("demo")))
    print("setup reads", settings["count"], settings["guard.push"])
"""


def set_values(capsys, *values):
    code = _settle.settle("demo", values=values)
    out, err = capsys.readouterr()
    return code, out + err


def test_the_set_values_are_passed_to_the_child_and_parsed_there():
    values = [("a.b", "x=y"), ("c", ""), ("d", "-1")]
    argv = _settle.child_argv("py", "demo", replace=True, values=values)
    assert argv[argv.index("--replace"):] == ["--replace", "--set=a.b=x=y", "--set=c=",
                                              "--set=d=-1"]
    assert _settle._parse(argv[4:]).values == values
    assert _settle._parse(["demo"]).values == []


def test_a_set_value_is_written_after_the_move_and_before_setup(w, capsys, monkeypatch):
    qmodule(w, {})
    w.site.write("moxi_demo/setup.py", READS)
    w.legacy()
    moved, real = [], _settle._set_value

    def write(step, key, value):
        moved.append((w.home / "state" / "demo" / "data.txt").exists())
        return real(step, key, value)
    monkeypatch.setattr(_settle, "_set_value", write)
    code, out = set_values(capsys, ("count", "7"), ("guard.push", "yes"))
    assert code == 0, out
    assert "demo: count set (by moxi install)\n" in out
    assert "setup reads 7 True" in out
    assert moved == [True, True]
    assert value("count") == (7, "file")
    assert config.history("demo", "count")[-1]["by"] == "moxi install"


@pytest.mark.parametrize("key, bad, why", [
    ("count", "many", "cannot be 'many', which is not an int"),
    ("cuont", "1", "is not a setting of demo; fix: did you mean 'count'?")])
def test_a_refused_set_value_stops_the_setup_and_what_follows(w, capsys, key, bad, why):
    qmodule(w, {"guard.push": "Guard pushes to main"}, DAEMONS=ONE)
    code, out = set_values(capsys, ("guard.ask", "true"), (key, bad), ("guard.force", "true"))
    assert code == 1
    assert f"demo: {key} not set: " in out and why in out
    assert f"setup demo: not run, because {key} was not set\n" in out
    assert "running moxi_demo.setup:run" not in out
    assert value("guard.ask") == (True, "file") and value("guard.force")[1] == "default"
    assert _settle.setup_version("demo") is None
    assert w.calls("start", "enable") == []


def test_a_refused_set_value_starts_again_what_the_move_stopped(w, capsys):
    w.installed(DAEMONS=ONE)
    w.legacy()
    code, out = set_values(capsys, ("port", "x"))
    assert code == 1, out
    assert w.calls("stop", "start") == [("stop", SERVICE), ("start", SERVICE)]


@pytest.mark.parametrize("person", [True, False])
@pytest.mark.parametrize("on", ["true", "false"])
def test_a_timer_s_switch_is_refused_at_the_settle_step(w, capsys, monkeypatch, person, on):
    """Also one that only `UNITS_FROM` declares, which the install can't tell ahead."""
    w.module(units_from=f"""
        def units():
            return {{"timers": {TIMER}}}
        """)
    monkeypatch.setattr("moxi.terminal.person", lambda *a, **k: person)
    code, out = set_values(capsys, ("snapshot.enabled", on))
    assert code == 1
    assert ("demo: snapshot.enabled not set: it is a timer's switch, and an install turns no "
            "timer on for you. Once the module is installed, run: "
            f"moxi config set demo snapshot.enabled {on}\n") in out
    assert config_text() == "" and "running moxi_demo.setup:run" not in out


def test_only_the_person_s_install_turns_a_daemon_on(w, capsys, monkeypatch):
    w.module(DAEMONS="{'relay': {'command': 'moxi-demo-relay', 'switch': 'relay.enabled'}}")
    monkeypatch.setattr("moxi.terminal.person", lambda *a, **k: False)
    code, out = set_values(capsys, ("relay.enabled", "true"))
    assert code == 1
    assert ("demo: relay.enabled not set: Turning a daemon on is for the operator, at their "
            "own terminal.") in out
    assert config_text() == "" and w.calls("enable") == []
    monkeypatch.setattr("moxi.terminal.person", lambda *a, **k: True)
    code, out = set_values(capsys, ("relay.enabled", "true"))
    assert code == 0, out
    assert w.active(SERVICE)


def test_a_set_value_the_module_keeps_for_the_operator_is_refused_to_an_agent(
        w, capsys, monkeypatch):
    qmodule(w, {}, CONFIG_FENCE="'moxi_demo.fence:fence'")
    w.site.write("moxi_demo/fence.py", "def fence(now, after):\n"
                                       "    return 'Raising the count' if after['count'] > "
                                       "now['count'] else None\n")
    monkeypatch.setattr("moxi.terminal.person", lambda *a, **k: False)
    code, out = set_values(capsys, ("count", "3"))
    assert code == 1
    assert "demo: count not set: Raising the count is for the operator" in out
    assert "at their own terminal:\nmoxi config set demo count 3\n" in out
    assert value("count")[1] == "default"


def test_an_install_choice_given_a_set_value_is_recorded_as_answered(w, capsys, monkeypatch):
    """On a new install and on an update, whether or not the value is the default."""
    qmodule(w, {**THREE, "guards.tag": "Guard tags"}, QUESTIONS_YES="('guard.push',)")
    code, out = set_values(capsys, ("guard.push", "false"), ("guards.tag", "true"))
    assert code == 0, out
    assert value("guard.push") == (False, "file")
    assert entries() == {"guard.push": "answered", "guards.tag": "answered",
                         "guard.force": False, "guards.ask": False}
    code, out = set_values(capsys, ("guard.force", "false"))
    assert code == 0, out
    assert entries()["guard.force"] == "answered" and entries()["guards.ask"] is False


def test_a_set_value_s_write_and_record_are_one_held_span(w, capsys, monkeypatch):
    from moxi import _questions

    qmodule(w, {"guard.push": "Guard pushes to main"})
    real = _questions.record

    def record(module, key, **k):
        signal.raise_signal(TERM)
        real(module, key, **k)
    monkeypatch.setattr(_questions, "record", record)
    _settle.install_handlers()
    code, out = set_values(capsys, ("guard.push", "true"))
    assert code == _settle.INTERRUPTED
    assert value("guard.push") == (True, "file")
    assert set(recorded_questions()["demo"]) == {"guard.push"}
    assert "running moxi_demo.setup:run" not in out


def test_a_set_value_for_a_table_s_row_goes_through_its_hook(w, capsys, monkeypatch):
    w.site.write("moxi_demo/rows.py", """
import json
from pathlib import Path

class _Rows:
    def file(self, env):
        return Path(env["DEMO_ROWS_FILE"])

    def change(self, row, op, value, *, by, env):
        self.file(env).write_text(json.dumps([row, op, value, by]))
        return True, ["a row nothing reads yet"]

TABLE = _Rows()
""")
    w.module(CONFIG_TABLES="{'rows': 'moxi_demo.rows:TABLE'}")
    rows = w.tmp / "rows.json"
    monkeypatch.setenv("DEMO_ROWS_FILE", str(rows))
    code, out = set_values(capsys, ("rows.one", "x"))
    assert code == 0, out
    assert json.loads(rows.read_text()) == ["one", "set", "x", "moxi install"]
    assert "demo: rows.one set (by moxi install)\nwarning: a row nothing reads yet\n" in out


@pytest.mark.parametrize("values, told", [
    ([("count", "7"), ("guard.push", "yes")], ["set", "set"]),
    ([("count", "7"), ("guard.push", "maybe"), ("guard.ask", "yes")], ["set", "refused"]),
    ([("cuont", "7"), ("count", "7")], ["refused"]),
    ([("snapshot.enabled", "false"), ("count", "7")], ["named"])])
def test_the_step_tells_the_install_what_became_of_each_value(w, capsys, values, told):
    """In states alone: the file holds no key and no value."""
    qmodule(w, {}, TIMERS=TIMER)
    set_values(capsys, *values)
    assert json.loads(_settle.values_path().read_text()) == told
    assert _settle.take_told() == told
    assert _settle.take_told() == [] and not _settle.values_path().exists()


def test_a_step_with_no_values_tells_nothing(w, capsys):
    qmodule(w, {})
    assert set_values(capsys)[0] == 0
    assert not _settle.values_path().exists()


def test_a_value_the_file_could_not_take_is_not_told_as_refused(w, capsys, monkeypatch):
    """Nothing is wrong with the value, so the way on gives it again as it was."""
    qmodule(w, {})
    path = moxi.paths.Layout("demo").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("count = = 1\n")
    code, out = set_values(capsys, ("count", "7"))
    assert code == 1 and "is not valid TOML" in out
    assert _settle.take_told() == ["left"]
    path.unlink()

    def change(*args, **kwargs):
        raise PermissionError("no writing here")
    monkeypatch.setattr(config, "_change", change)
    code, out = set_values(capsys, ("count", "7"))
    assert code == 1 and "the settle step failed: PermissionError: no writing here" in out
    assert _settle.take_told() == []


def test_a_step_stopped_between_two_values_tells_the_first(w, capsys, monkeypatch):
    qmodule(w, {})
    real = config._change

    def change(module, key, *args, **kwargs):
        if key == "count":
            signal.raise_signal(TERM)
        return real(module, key, *args, **kwargs)
    monkeypatch.setattr(config, "_change", change)
    _settle.install_handlers()
    code, out = set_values(capsys, ("count", "7"), ("guard.push", "true"))
    assert code == _settle.INTERRUPTED
    assert value("count") == (7, "file") and value("guard.push")[1] == "default"
    assert _settle.take_told() == ["set"]


def test_a_move_that_refuses_names_the_values_in_the_command_it_gives(w, capsys):
    """All but a timer's switch, which no install takes."""
    qmodule(w, {}, DAEMONS=ONE, TIMERS=TIMER)
    (w.root / SERVICE).write_text("[Service]\nExecStart=/bin/true\n")
    w.sup.reload()
    w.legacy()
    code, out = set_values(capsys, ("snapshot.enabled", "false"), ("count", "7"))
    assert code == 1
    assert ("was not written by moxi; `moxi install demo --replace --set count=7` moves it "
            "to DATA/moxi/displaced/\n") in out
    assert _settle.take_told() == []
    code, out = set_values(capsys)
    assert "`moxi install demo --replace` moves it" in out


@pytest.mark.parametrize("values, again", [
    ([], ""), ([("count", "7")], ""),
    ([("count", "7"), ("guard.push", "maybe"), ("guard.ask", "yes")],
     " --set guard.push --set guard.ask=yes")])
def test_a_move_left_undone_names_only_the_values_not_written(w, capsys, values, again):
    linked_legacy(w, relative=True)
    qmodule(w, {})
    code, out = set_values(capsys, *values)
    assert code == 1
    assert f"by hand, then run `moxi install demo{again}` again\n" in out


# -- the skills question and its flags --------------------------------------------------------

def test_the_skills_answer_is_passed_to_the_child_and_parsed_there():
    assert _settle.child_argv("py", "comms", install_skills=True)[-1] == "--skills"
    assert _settle.child_argv("py", "comms", replace=True, install_skills=False)[-2:] == [
        "--replace", "--no-skills"]
    assert _settle.child_argv("py", "comms")[-1] == "comms"
    assert _settle._parse(["comms", "--skills"]).skills is True
    assert _settle._parse(["comms", "--no-skills"]).skills is False
    assert _settle._parse(["comms"]).skills is None
    with pytest.raises(SystemExit):
        _settle._parse(["comms", "--skills", "--no-skills"])


def _step(skills=None):
    return _settle.Settle("comms", None, skills=skills)


def test_only_the_skills_flag_places_a_module_s_first_skills(capsys, monkeypatch):
    at_terminal(monkeypatch)
    monkeypatch.setattr("builtins.input", lambda q: pytest.fail("asked"))
    assert _settle.skills_wanted(_step(skills=True)) is True
    assert _settle.skills_wanted(_step(skills=False)) is False
    assert capsys.readouterr().out == ""
    assert _settle.skills_wanted(_step()) is False
    assert capsys.readouterr().out == ""


# -- step 4: the skills, placed ------------------------------------------------------------------

@pytest.fixture
def sk(w, monkeypatch):
    """`w` with a home of its own, so every harness folder is under tmp, and helpers for
    module demo's `SKILLS`. On Windows `auto` copies a skill folder, so `skills.form` is
    `link` there, which makes a junction; elsewhere `auto` links already."""
    from moxi import place

    if WINDOWS:
        config.set_value("moxi", "skills.form", "link", by="test")
    user = w.tmp / "user"
    user.mkdir()
    monkeypatch.setenv("HOME", str(user))
    monkeypatch.setenv("USERPROFILE", str(user))  # what `~` reads on Windows
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    monkeypatch.delenv("CODEX_HOME", raising=False)
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    w.user = user
    w.place = place
    w.pkg = w.site.root / "moxi_demo"

    def skills(*names, **more):
        """Module demo shipping `names` in `skills/`, and nothing else there."""
        skills_dir = w.pkg / "skills"
        if skills_dir.exists():
            import shutil

            shutil.rmtree(skills_dir)
        for name in names:
            w.site.write(f"moxi_demo/skills/{name}/SKILL.md", f"# {name}\n")
        w.module(SKILLS="'skills'", **more)

    def claude(name):
        return user / ".claude" / "skills" / name

    def codex(name):
        return user / ".codex" / "skills" / name

    w.skills, w.claude, w.codex = skills, claude, codex
    return w


def place_settle(w, capsys, *, skills=None, replace=False, accept_diff=False):
    code = _settle.settle("demo", replace=replace, accept_diff=accept_diff,
                          install_skills=skills)
    out, err = capsys.readouterr()
    return code, out + err


def owned(w, owner="demo") -> dict:
    ledger = w.place._read_ledger()
    return ledger.get(owner, {})


@pytest.mark.parametrize("there", ["a person", "nobody"])
def test_skills_are_not_placed_without_the_flag(sk, capsys, monkeypatch, there):
    """Nor at a second install, whoever runs it."""
    sk.skills("moxi-demo-send")
    if there == "a person":
        at_terminal(monkeypatch)
    monkeypatch.setattr("builtins.input", lambda q: pytest.fail("asked"))
    for _ in range(2):
        code, out = place_settle(sk, capsys)
        assert code == 0, out
        assert not os.path.lexists(sk.claude("moxi-demo-send"))
        assert sk.place.status("demo") == []


def test_skills_flag_places_each_skill_for_each_harness_as_links(sk, capsys):
    sk.skills("moxi-demo-send", "moxi-demo-read")
    code, out = place_settle(sk, capsys, skills=True)
    assert code == 0, out
    src = sk.pkg / "skills"
    for name in ("moxi-demo-read", "moxi-demo-send"):
        assert link_text(sk.claude(name)) == str(src / name)
        assert link_text(sk.codex(name)) == str(src / name)
        assert f"demo: placed skill {name} for claude ({sk.claude(name)})" in out
    assert len(sk.place.status("demo")) == 4


def test_the_flag_places_them_and_a_rerun_without_it_keeps_them(sk, capsys, monkeypatch):
    sk.skills("moxi-demo-send")
    code, out = place_settle(sk, capsys, skills=True)
    assert code == 0, out
    monkeypatch.setattr("builtins.input", lambda q: pytest.fail("asked"))
    code, out = place_settle(sk, capsys, skills=False)
    assert code == 0, out
    assert "placed" not in out and "not placed" not in out
    assert [p.state for p in sk.place.status("demo")] == ["ok", "ok"]


def test_an_upgrade_adds_and_removes_skills_as_the_package_says_without_asking(
        sk, capsys, monkeypatch):
    sk.skills("moxi-demo-send", "moxi-demo-old")
    place_settle(sk, capsys, skills=True)
    sk.skills("moxi-demo-send", "moxi-demo-new")
    monkeypatch.setattr("builtins.input", lambda q: pytest.fail("asked"))
    code, out = place_settle(sk, capsys)
    assert code == 0, out
    assert not os.path.lexists(sk.claude("moxi-demo-old"))
    assert is_link(sk.claude("moxi-demo-new"))
    assert is_link(sk.claude("moxi-demo-send"))
    assert (f"demo: removed skill moxi-demo-old for claude "
            f"({sk.claude('moxi-demo-old')})") in out
    # SKILLS dropped altogether: every placement of the package's goes.
    sk.module()
    code, out = place_settle(sk, capsys)
    assert code == 0, out
    assert sk.place.status("demo") == []
    assert not os.path.lexists(sk.claude("moxi-demo-send"))


def test_a_skill_handed_over_is_skipped_and_counts_as_placed(sk, capsys, monkeypatch):
    sk.skills("moxi-demo-send")
    place_settle(sk, capsys, skills=True)
    sk.place.adopt("demo", "loadout", sk.place.status("demo"), say=lambda line: None)
    monkeypatch.setattr("builtins.input", lambda q: pytest.fail("asked"))
    code, out = place_settle(sk, capsys)
    assert code == 0, out
    assert "demo: moxi-demo-send was handed to loadout; skipped" in out
    assert sk.place.status("demo") == []
    assert len(sk.place.status("loadout")) == 2
    assert is_link(sk.claude("moxi-demo-send"))


def test_a_skill_handed_to_an_owner_since_removed_is_placed_again(sk, capsys, monkeypatch):
    sk.skills("moxi-demo-send")
    place_settle(sk, capsys, skills=True)
    sk.place.adopt("demo", "loadout", sk.place.status("demo"), say=lambda line: None)
    sk.place.remove("loadout", say=lambda line: None)
    monkeypatch.setattr("builtins.input", lambda q: pytest.fail("asked"))
    code, out = place_settle(sk, capsys)
    assert code == 0, out
    assert (f"demo: placed skill moxi-demo-send for claude "
            f"({sk.claude('moxi-demo-send')})") in out
    assert [p.state for p in sk.place.status("demo")] == ["ok", "ok"]
    assert not owned(sk)["handed"]


def test_a_skill_handed_on_is_skipped_until_no_owner_holds_it(sk, capsys, monkeypatch):
    sk.skills("moxi-demo-send")
    place_settle(sk, capsys, skills=True)
    sk.place.adopt("demo", "loadout", sk.place.status("demo"), say=lambda line: None)
    sk.place.adopt("loadout", "tidy", sk.place.status("loadout"), say=lambda line: None)
    monkeypatch.setattr("builtins.input", lambda q: pytest.fail("asked"))
    code, out = place_settle(sk, capsys)
    assert code == 0, out
    assert "demo: moxi-demo-send was handed to loadout; skipped" in out
    assert "not placed" not in out and sk.place.status("demo") == []
    sk.place.remove("tidy", say=lambda line: None)
    code, out = place_settle(sk, capsys)
    assert code == 0, out
    assert [p.state for p in sk.place.status("demo")] == ["ok", "ok"]
    assert not owned(sk)["handed"]


def seed(w, name, *harnesses):
    """What another owner does to place a skill of demo's that the user chose there: place
    it as demo, then take it over, seeded."""
    place = w.place
    items = [place.Item(w.pkg / "skills" / name, h, name) for h in harnesses]
    steps = place.plan("demo", items)[:len(items)]
    done = place.apply(steps, say=lambda line: None)
    place.adopt("demo", "loadout", done, seeded=True, say=lambda line: None)


def test_with_only_seeded_hand_overs_the_flag_places_the_rest(sk, capsys,
                                                                         monkeypatch):
    sk.skills("moxi-demo-send", "moxi-demo-read")
    seed(sk, "moxi-demo-send", "claude", "codex")
    code, out = place_settle(sk, capsys, skills=True)
    assert code == 0, out
    assert "demo: moxi-demo-send was handed to loadout; skipped" in out
    assert sorted((p.name, p.harness) for p in sk.place.status("demo")) == [
        ("moxi-demo-read", "claude"), ("moxi-demo-read", "codex")]
    assert len(sk.place.status("loadout")) == 2
    assert all(e.get("seeded") for e in owned(sk)["handed"].values())


def test_with_only_seeded_hand_overs_nobody_there_places_nothing(sk, capsys, monkeypatch):
    """As on a clean machine: without the flag nothing is placed, and the line says so."""
    sk.skills("moxi-demo-send", "moxi-demo-read")
    seed(sk, "moxi-demo-send", "claude", "codex")
    handed = owned(sk)["handed"]
    monkeypatch.setattr("builtins.input", lambda q: pytest.fail("asked"))
    for _ in range(2):
        code, out = place_settle(sk, capsys)
        assert code == 0, out
        assert sk.place.status("demo") == [] and owned(sk)["handed"] == handed
    code, out = place_settle(sk, capsys, skills=False)
    assert code == 0 and sk.place.status("demo") == []
    code, out = place_settle(sk, capsys, skills=True)
    assert code == 0, out
    assert sorted(p.name for p in sk.place.status("demo")) == ["moxi-demo-read"] * 2
    assert owned(sk)["handed"] == handed


def test_a_seeded_hand_over_for_one_harness_leaves_the_other_to_the_flag(
        sk, capsys, monkeypatch):
    sk.skills("moxi-demo-send")
    seed(sk, "moxi-demo-send", "claude")
    code, out = place_settle(sk, capsys, skills=True)
    assert code == 0, out
    assert [p.harness for p in sk.place.status("demo")] == ["codex"]


def test_with_only_seeded_hand_overs_of_every_skill_nothing_is_asked(sk, capsys,
                                                                      monkeypatch):
    sk.skills("moxi-demo-send")
    seed(sk, "moxi-demo-send", "claude", "codex")
    monkeypatch.setattr("builtins.input", lambda q: pytest.fail("asked"))
    code, out = place_settle(sk, capsys)
    assert code == 0, out
    assert "skills not placed" not in out and sk.place.status("demo") == []


def test_an_unseeded_hand_over_beside_a_seeded_one_counts_as_placed(sk, capsys,
                                                                     monkeypatch):
    sk.skills("moxi-demo-send", "moxi-demo-read")
    seed(sk, "moxi-demo-send", "claude", "codex")
    place = sk.place
    items = [place.Item(sk.pkg / "skills" / "moxi-demo-read", h, "moxi-demo-read")
             for h in ("claude", "codex")]
    done = place.apply(place.plan("demo", items)[:2], say=lambda line: None)
    place.adopt("demo", "loadout", done, say=lambda line: None)
    monkeypatch.setattr("builtins.input", lambda q: pytest.fail("asked"))
    code, out = place_settle(sk, capsys)
    assert code == 0, out
    assert out.count("was handed to loadout; skipped") == 4
    assert "skills not placed" not in out and sk.place.status("demo") == []


def test_a_lapsed_seeded_hand_over_waits_for_the_flag(sk, capsys,
                                                                       monkeypatch):
    """The taker removed it, so the hand-over has lapsed: the skill plans `add`,
    and is placed as the module's own only with the flag."""
    sk.skills("moxi-demo-send")
    seed(sk, "moxi-demo-send", "claude", "codex")
    sk.place.remove("loadout", say=lambda line: None)
    monkeypatch.setattr("builtins.input", lambda q: pytest.fail("asked"))
    code, out = place_settle(sk, capsys)
    assert code == 0, out
    assert not os.path.lexists(sk.claude("moxi-demo-send"))
    code, out = place_settle(sk, capsys, skills=True)
    assert code == 0, out
    assert [p.state for p in sk.place.status("demo")] == ["ok", "ok"]
    assert not owned(sk)["handed"]


def test_a_broken_harness_row_keeps_its_placements_and_says_why(sk, capsys, monkeypatch):
    """A name in `skills.harnesses` whose row is skipped, or that has no row at all,
    still reaches the placer, which refuses it and leaves what it placed there. The
    install says the line and goes on: the doctor warns about the row."""
    from moxi.doctor import _run

    sk.skills("moxi-demo-send")
    place_settle(sk, capsys, skills=True)
    claude = sk.claude("moxi-demo-send")
    before = owned(sk)["placed"]
    assert str(claude) in before
    monkeypatch.setattr("builtins.input", lambda q: pytest.fail("asked"))
    config.set_value("moxi", "harnesses", [{"name": "claude", "skills": "relative/skills"},
                                     {"name": "codex"}], by="test")
    code, out = place_settle(sk, capsys)
    assert code == 0, out
    assert ("demo: moxi-demo-send for claude not placed: harness claude has no row in "
            "harnesses (some rows are skipped: moxi config moxi shows the table)") in out
    assert "removed skill" not in out
    assert is_link(claude) and owned(sk)["placed"] == before
    assert [(r.name, r.state) for r in _run._harness_rows()] == [
        ("harnesses", "warn"), ("skills.harnesses claude", "warn"), ("harness table", "ok")]

    config.unset("moxi", "harnesses", by="test")
    config.set_value("moxi", "skills.harnesses", ["claude", "codex", "cluade"], by="test")
    code, out = place_settle(sk, capsys)
    assert code == 0, out
    assert ("demo: moxi-demo-send for cluade not placed: harness cluade has no row in "
            "harnesses") in out
    assert "removed skill" not in out and owned(sk)["placed"] == before
    assert [r.name for r in _run._harness_rows()] == ["skills.harnesses cluade",
                                                       "harness table"]


def test_the_flag_places_for_the_harnesses_with_a_working_row(sk, capsys,
                                                                       monkeypatch):
    sk.skills("moxi-demo-send")
    config.set_value("moxi", "skills.harnesses", ["claude", "cluade", "codex"], by="test")
    code, out = place_settle(sk, capsys, skills=True)
    assert code == 0, out
    assert "moxi-demo-send for cluade not placed: harness cluade has no row" in out


def test_a_name_taken_out_of_skills_harnesses_removes_its_placements(sk, capsys,
                                                                     monkeypatch):
    sk.skills("moxi-demo-send")
    place_settle(sk, capsys, skills=True)
    monkeypatch.setattr("builtins.input", lambda q: pytest.fail("asked"))
    config.set_value("moxi", "skills.harnesses", ["codex"], by="test")
    code, out = place_settle(sk, capsys)
    assert code == 0, out
    assert (f"demo: removed skill moxi-demo-send for claude ({sk.claude('moxi-demo-send')})"
            in out)
    assert not os.path.lexists(sk.claude("moxi-demo-send"))
    assert [p.harness for p in sk.place.status("demo")] == ["codex"]
    # Its only placements on a broken row still count as its own: no question.
    config.set_value("moxi", "harnesses", [{"name": "codex", "skills": "relative"}], by="test")
    code, out = place_settle(sk, capsys)
    assert code == 0, out
    assert [p.harness for p in sk.place.status("demo")] == ["codex"]


def test_a_reinstall_keeps_placements_the_module_did_not_make_from_its_package(
        sk, capsys, monkeypatch, tmp_path):
    """A module that also places for a user (a project manager, say) owns placements
    whose source is not in its package: one another module handed it, and a project's
    own skill. Its re-install manages only its own and leaves those exactly as they are,
    even after its own SKILLS go."""
    need_symlinks()  # the project's own skill links as a symlink
    place = sk.place
    other = tmp_path / "comms-pkg" / "comms-send"
    other.mkdir(parents=True)
    (other / "SKILL.md").write_text("# comms\n")
    place.apply(place.plan("comms", [place.Item(other, "claude", "comms-send")]),
                say=lambda line: None)
    place.adopt("comms", "demo", place.status("comms"), say=lambda line: None)
    # A project folder named like the module's package is still not its package.
    project = tmp_path / "proj" / "moxi_demo"
    held = project / ".claude" / "skills" / "proj-skill"
    held.mkdir(parents=True)
    (held / "SKILL.md").write_text("# project\n")
    dest = project / ".codex" / "skills" / "proj-skill"
    item = place.Item(held, "codex", "proj-skill", dest=dest, held=True, root=project)
    place.apply(place.plan("demo", [place.Item(other, "claude", "comms-send"), item]),
                say=lambda line: None)
    keep = {str(sk.claude("comms-send")), str(dest)}
    assert {str(p.path) for p in place.status("demo")} == keep
    before = dict(owned(sk)["placed"])

    sk.skills("moxi-demo-send")
    code, out = place_settle(sk, capsys, skills=True)
    assert code == 0, out
    assert {str(p.path) for p in place.status("demo")} == keep | {
        str(sk.claude("moxi-demo-send")), str(sk.codex("moxi-demo-send"))}
    monkeypatch.setattr("builtins.input", lambda q: pytest.fail("asked"))
    for _ in range(2):                        # a re-run, then SKILLS dropped
        code, out = place_settle(sk, capsys)
        assert code == 0, out
        assert "removed skill comms-send" not in out and "proj-skill" not in out
        assert {k: owned(sk)["placed"][k] for k in keep} == before
        assert link_text(sk.claude("comms-send")) == str(other)
        assert link_text(dest) == os.path.relpath(held, dest.parent)
        sk.module()
    assert {str(p.path) for p in place.status("demo")} == keep


def test_an_occupant_is_refused_and_exits_1_and_replace_moves_it_aside(sk, capsys):
    sk.skills("moxi-demo-send")
    mine = sk.claude("moxi-demo-send")
    mine.mkdir(parents=True)
    (mine / "SKILL.md").write_text("# mine\n")
    code, out = place_settle(sk, capsys, skills=True)
    assert code == 1
    assert "demo: moxi-demo-send for claude not placed:" in out
    assert (mine / "SKILL.md").read_text() == "# mine\n"
    assert is_link(sk.codex("moxi-demo-send"))
    code, out = place_settle(sk, capsys, replace=True)
    assert code == 1 and "pass --accept-diff to replace it" in out
    assert (mine / "SKILL.md").read_text() == "# mine\n"
    code, out = place_settle(sk, capsys, replace=True, accept_diff=True)
    assert code == 0, out
    assert is_link(mine) and f"demo: moved {mine} to " in out
    displaced = moxi.paths.core().data_dir() / "displaced"
    assert [p.read_text() for p in displaced.rglob("SKILL.md")] == ["# mine\n"]


def test_an_occupant_git_tracks_is_refused_and_replace_moves_it_aside(sk, capsys,
                                                                     monkeypatch):
    import shutil
    import subprocess

    if shutil.which("git") is None:
        pytest.skip("no git")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(sk.tmp / "gitconfig"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    sk.skills("moxi-demo-send")
    mine = sk.claude("moxi-demo-send")
    mine.mkdir(parents=True)
    (mine / "SKILL.md").write_text("# mine\n")
    repo = sk.user / ".claude"
    for args in (["init", "-q", str(repo)], ["-C", str(repo), "add", "."]):
        subprocess.run(["git", *args], check=True, capture_output=True)
    code, out = place_settle(sk, capsys, skills=True)
    assert code == 1
    assert (f"demo: moxi-demo-send for claude not placed: {mine} is a folder the placer "
            f"did not mark, and git tracks it") in out
    code, out = place_settle(sk, capsys, replace=True, accept_diff=True)
    assert code == 0, out
    assert is_link(mine) and f"demo: moved {mine} to " in out
    assert f"demo: placed skill moxi-demo-send for claude ({mine})" in out


def test_at_a_terminal_a_different_occupant_is_asked_about_once(sk, capsys, monkeypatch):
    sk.skills("moxi-demo-send")
    mine = sk.claude("moxi-demo-send")
    mine.mkdir(parents=True)
    (mine / "SKILL.md").write_text("# mine\n")
    asked = []
    monkeypatch.setattr(sys, "stdin", Tty())
    monkeypatch.setattr("builtins.input", lambda q: asked.append(q) or "n")
    monkeypatch.setattr("moxi._install_person.person", lambda: False)
    code, out = place_settle(sk, capsys, skills=True, replace=True)
    assert code == 1 and asked == []           # an agent's terminal is nobody
    monkeypatch.setattr("moxi._install_person.person", lambda: True)
    code, out = place_settle(sk, capsys, skills=True, replace=True)
    assert code == 1 and len(asked) == 1
    assert asked[0].startswith(f"{mine} differs from what would be placed")
    assert (mine / "SKILL.md").read_text() == "# mine\n"
    monkeypatch.setattr("builtins.input", lambda q: asked.append(q) or "y")
    code, out = place_settle(sk, capsys, skills=True, replace=True)
    assert code == 0, out
    assert len(asked) == 2 and is_link(mine)


def test_a_skills_dir_not_on_disk_or_a_broken_ledger_fails_the_step(sk, capsys,
                                                                       monkeypatch):
    import importlib.resources

    sk.skills("moxi-demo-send")
    real = importlib.resources.files

    class Zipped:
        def joinpath(self, *parts):
            return self

    monkeypatch.setattr(importlib.resources, "files",
                        lambda pkg: Zipped() if pkg == "moxi_demo" else real(pkg))
    code, out = place_settle(sk, capsys, skills=True)
    assert code == 1
    assert ("demo: skills not placed: package moxi_demo is not a folder on disk, so its "
            "skills can't be placed") in out
    monkeypatch.setattr(importlib.resources, "files", real)
    ledger = moxi.paths.core().state_dir() / sk.place.LEDGER
    ledger.parent.mkdir(parents=True, exist_ok=True)
    ledger.write_text("{not json")
    code, out = place_settle(sk, capsys, skills=True)
    assert code == 1 and "demo: skills not placed:" in out
    assert not os.path.lexists(sk.claude("moxi-demo-send"))


RULE = ("'b' is not a Moxi skill name: a skill Moxi ships is named moxi-<name>, lower-case "
        "ASCII letters and digits in words joined by single hyphens, 64 characters at most")


def test_a_skill_not_named_moxi_name_is_not_placed_and_the_step_exits_1(sk, capsys,
                                                                       monkeypatch):
    sk.skills("moxi-a", "b")
    code, out = place_settle(sk, capsys, skills=True)
    assert code == 1, out
    assert out.count(f"demo: skill b not placed: {RULE}") == 1
    assert is_link(sk.claude("moxi-a")) and is_link(sk.codex("moxi-a"))
    assert not os.path.lexists(sk.claude("b")) and not os.path.lexists(sk.codex("b"))
    assert sorted(p.name for p in sk.place.status("demo")) == ["moxi-a", "moxi-a"]
    # Answered ahead, or with nothing else to place, the same.
    code, out = place_settle(sk, capsys, skills=True)
    assert code == 1 and f"demo: skill b not placed: {RULE}" in out
    sk.skills("b")
    code, out = place_settle(sk, capsys, skills=True)
    assert code == 1 and f"demo: skill b not placed: {RULE}" in out
    assert sk.place.status("demo") == []


def test_a_misnamed_skill_an_earlier_install_placed_is_removed(sk, capsys, monkeypatch):
    sk.skills("moxi-a", "b")
    src = sk.pkg / "skills" / "b"
    place = sk.place
    place.apply(place.plan("demo", [place.Item(src, h, "b") for h in ("claude", "codex")]),
                say=lambda line: None)
    assert is_link(sk.claude("b"))
    monkeypatch.setattr("builtins.input", lambda q: pytest.fail("asked"))
    code, out = place_settle(sk, capsys)
    assert code == 1, out
    assert f"demo: skill b not placed: {RULE}" in out
    assert f"demo: removed skill b for claude ({sk.claude('b')})" in out
    assert not os.path.lexists(sk.claude("b")) and not os.path.lexists(sk.codex("b"))
    assert sorted(p.name for p in place.status("demo")) == ["moxi-a", "moxi-a"]


COPY_SETUP = """
import os
from pathlib import Path

from moxi import place

def run():
    source = Path(__file__).parent / "plugin"
    dest = Path(os.environ["MOXITEST_DEST"])
    item = place.Item(source, "claude", "plugin", dest=dest, volatile=("endpoint.json",))
    # The plan treats its items as the owner's whole set: keep only this item's step,
    # so the skills the settle step placed for the same owner stay.
    place.apply([s for s in place.plan("demo", [item], form="copy") if s.item == item])
    (dest / "endpoint.json").write_text(os.environ.get("MOXITEST_ENDPOINT", "{}"))
"""


@pytest.fixture
def copying(sk, monkeypatch):
    """`sk` with module demo's `SETUP` placing a copy of its package's `plugin/` folder at
    a `dest` under tmp, as turns' places its Claude Code folder, then writing a file into
    the copy."""
    dest = sk.tmp / "data" / "demo" / "plugin"
    monkeypatch.setenv("MOXITEST_DEST", str(dest))
    sk.site.write("moxi_demo/placer.py", COPY_SETUP)
    sk.site.write("moxi_demo/plugin/plugin.json", '{"name": "plugin"}\n')
    sk.dest = dest
    return sk


def test_a_copy_setup_places_with_dest_survives_its_settle_and_the_next(
        copying, capsys, monkeypatch):
    """The module ships no `SKILLS`: the skills step finds the copy in the ledger, and
    leaves it."""
    copying.module(SETUP="'moxi_demo.placer:run'")
    monkeypatch.setattr("builtins.input", lambda q: pytest.fail("asked"))
    for endpoint in ('{"port": 1}', '{"port": 2}'):
        monkeypatch.setenv("MOXITEST_ENDPOINT", endpoint)
        code, out = place_settle(copying, capsys)
        assert code == 0, out
        assert "removed" not in out and "not placed" not in out
        assert (copying.dest / "endpoint.json").read_text() == endpoint
        assert [(p.path, p.state) for p in copying.place.status("demo")] == [
            (copying.dest, "ok")]
    assert not (copying.pkg / "plugin" / "endpoint.json").exists()


def test_the_skills_step_keeps_a_dest_copy_and_still_removes_a_dropped_skill(
        copying, capsys, monkeypatch):
    copying.skills("moxi-demo-send", "moxi-demo-old", SETUP="'moxi_demo.placer:run'")
    code, out = place_settle(copying, capsys, skills=True)
    assert code == 0, out
    assert is_link(copying.claude("moxi-demo-old"))
    copying.skills("moxi-demo-send", SETUP="'moxi_demo.placer:run'")
    monkeypatch.setattr("builtins.input", lambda q: pytest.fail("asked"))
    code, out = place_settle(copying, capsys)
    assert code == 0, out
    assert not os.path.lexists(copying.claude("moxi-demo-old"))
    assert is_link(copying.claude("moxi-demo-send"))
    assert (copying.dest / "plugin.json").exists()
    assert (copying.dest / "endpoint.json").exists()
    # `SKILLS` dropped altogether: every skill goes, and the copy stays.
    copying.module(SETUP="'moxi_demo.placer:run'")
    code, out = place_settle(copying, capsys)
    assert code == 0, out
    assert [p.path for p in copying.place.status("demo")] == [copying.dest]
    assert not os.path.lexists(copying.claude("moxi-demo-send"))
    ledger = owned(copying)["placed"]
    assert list(ledger) == [str(copying.dest)] and ledger[str(copying.dest)]["dest"] is True


def test_a_dest_placement_alone_places_no_skill_without_the_flag(copying, capsys, monkeypatch):
    """A module whose only placement is a `dest` one has none of the step's own, so a
    skill it ships later waits for the flag as on a first install."""
    copying.module(SETUP="'moxi_demo.placer:run'")
    place_settle(copying, capsys)
    copying.skills("moxi-demo-send", SETUP="'moxi_demo.placer:run'")
    code, out = place_settle(copying, capsys)
    assert code == 0, out
    assert [p.path for p in copying.place.status("demo")] == [copying.dest]


def test_the_step_counts_dirs_only_and_reads_no_skill_md(sk, capsys):
    """Dot-named folders, `__pycache__` and plain files in `SKILLS` are not skills, and a
    skill whose `SKILL.md` names it otherwise, or that has none, is still placed: the
    contract check holds the file before release."""
    sk.skills("moxi-a")
    skills_dir = sk.pkg / "skills"
    for name in (".hidden", "__pycache__"):
        (skills_dir / name).mkdir()
    (skills_dir / "README.md").write_text("not a skill\n")
    (skills_dir / "moxi-b").mkdir()
    (skills_dir / "moxi-a" / "SKILL.md").write_text("---\nname: other\n---\n")
    code, out = place_settle(sk, capsys, skills=True)
    assert code == 0, out
    assert sorted({p.name for p in sk.place.status("demo")}) == ["moxi-a", "moxi-b"]


def test_the_placer_s_apply_is_a_held_span(sk, capsys, monkeypatch):
    """A signal while the placer applies only sets the request: every placement is made
    and recorded, then the step stops before the listeners."""
    sk.skills("moxi-demo-send")
    real = sk.place.apply

    def apply(steps, **k):
        signal.raise_signal(TERM)
        return real(steps, **k)
    monkeypatch.setattr(sk.place, "apply", apply)
    monkeypatch.setattr(_settle, "_listeners", lambda step: pytest.fail("listened"))
    _settle.install_handlers()
    code, out = place_settle(sk, capsys, skills=True)
    assert code == _settle.INTERRUPTED, out
    assert "demo: interrupted; no later step ran" in out
    assert [p.state for p in sk.place.status("demo")] == ["ok", "ok"]
