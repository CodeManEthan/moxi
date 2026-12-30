"""The doctor's runner: `moxi doctor`'s checks, `moxi.doctor.health` and the costs, on fake
modules, the fake backend and its simulated supervisor."""

from __future__ import annotations

import importlib
import json
import os
import shutil
import stat
import subprocess
import sys
import textwrap
import threading
import time
import types
from pathlib import Path

import pytest

import moxi.config
import moxi.paths
import moxi.proc
import moxi.run
from moxi import cli, doctor, files, modules, place, strays, terminal, units
from moxi.doctor import Row, _run
from moxi.units import _backend, _path, _state
from moxi.units._launchd import LaunchdBackend
from moxi.units._types import PathSource, UnitChange, UnitState, Wrapped
from moxi_dev.testing import PROC_WAIT_S, console_script, need_symlinks, time_settings, wait_for

from fake_backend import FakeBackend, FakeSupervisor

#: Unit names here are the default home's, which carry no tag (`moxi.units.home_tag`).
pytestmark = pytest.mark.usefixtures("default_home")

#: A platform this one isn't, for a unit declared for another system only.
OTHER_PLATFORM = "linux" if sys.platform == "win32" else "win32"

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

[rows]
type = "table"
items = "bool"
default = {}
doc = "One switch per row."
read = "use"

[peer]
type = "string"
default = ""
doc = "A peer, through the other module."
read = "use"
needs = "other"
"""

DAEMON = "{'relay': {'command': 'moxi-demo-relay', 'doc': 'the relay'}}"
SOCKET = ("{'relay': {'command': 'moxi-demo-relay', "
          "'socket': {'setting': 'port', 'addresses': ['127.0.0.1']}}}")
TIMER = ("{'snapshot': {'command': 'moxi-demo-snap', 'every': '5m', "
         "'switch': 'snapshot.enabled'}}")
EDITABLE = {"url": "file:///src", "dir_info": {"editable": True}}


@pytest.fixture
def d(site, tmp_path, monkeypatch):
    """A fake module `demo` with settings, a scripts directory, the fake backend, and no
    strays."""
    scripts = tmp_path / "bin"
    scripts.mkdir()
    monkeypatch.setattr(moxi.paths, "_scripts", lambda: scripts)
    monkeypatch.setattr(strays, "find", lambda *a, **k: [])
    root = tmp_path / "units"
    root.mkdir()
    supervisor = FakeSupervisor(root)
    backend = FakeBackend(root, runner=supervisor)

    def script(name):
        return console_script(scripts, name)

    def module(name="demo", *, settings=SETTINGS, files_=None, **names):
        pkg = f"moxi_{name}"
        if settings is not None:
            site.write(f"{pkg}/settings.toml", settings)
            names.setdefault("SETTINGS", "'settings.toml'")
        for rel, text in (files_ or {}).items():
            site.write(f"{pkg}/{rel}", textwrap.dedent(text))
        site.module(name, **names)
        modules.reset()
        for loaded in [m for m in sys.modules if m.split(".")[0] == pkg]:
            del sys.modules[loaded]

    def installed(name="demo", **names):
        for entry in ("moxi-demo-relay", "moxi-demo-snap"):
            script(entry)
        module(name, **names)
        for change in units.plan(name):
            if change.digest is not None:
                _state.record(name, change.name, change.digest)
        assert all(a.ok for a in units.apply(units.plan(name), say=lambda line: None))
        supervisor.calls.clear()

    def run(*names, **kw):
        return _run.run(list(names) or None, **kw)

    def rows(*names, **kw):
        return {(r.module, r.name): r for r in run(*names, **kw)}

    def state_dir(name="demo"):
        return moxi.paths.Layout(name).state_dir()

    with _backend.use(backend):
        yield types.SimpleNamespace(site=site, scripts=scripts, root=root, sup=supervisor,
                                    backend=backend, script=script, module=module,
                                    installed=installed,
                                    run=run, rows=rows, state_dir=state_dir, tmp=tmp_path)


def states(rows):
    return {key: row.state for key, row in rows.items()}


# -- 1. modules --------------------------------------------------------------------------------

def test_present_broken_and_missing_required_modules(d):
    d.module("demo", requires=("moxi-gone>=0.1", "moxi", "requests"))
    d.site.module("bad", dist="other-dist")
    modules.reset()
    got = d.rows()
    assert got[("demo", "module")].state == "ok"
    assert got[("bad", "module")].state == "fail"
    assert "its distribution must be moxi-bad" in got[("bad", "module")].detail
    assert got[("bad", "module")].problem == "Moxi could not load the bad module"
    assert got[("bad", "module")].fix_command is None
    gone = got[("demo", "requires gone")]
    assert (gone.state, gone.fix_command) == ("fail", "moxi install gone")
    assert gone.problem == "The demo module needs gone to be installed"
    assert "moxi-gone>=0.1" in gone.detail
    assert not any(name.startswith("requires") and name != "requires gone"
                   for _, name in got)


def test_a_named_module_that_is_not_installed_fails(d):
    got = d.rows("nothere")
    assert got[("nothere", "module")].state == "fail"
    assert got[("nothere", "module")].problem == "The nothere module is missing from this installation"
    assert got[("nothere", "module")].fix_command == "moxi install nothere"


# -- 2. settings -------------------------------------------------------------------------------

def test_a_config_file_that_fails_its_schema_fails(d):
    d.module()
    path = moxi.paths.Layout("demo").config_file()
    path.parent.mkdir(parents=True)
    path.write_text("port = 'x'\n")
    row = d.rows()[("demo", "settings")]
    assert row.state == "fail" and "port" in row.detail and row.fix
    assert row.problem == "Moxi could not load the settings for demo"
    assert row.fix_command is None


def test_an_unreadable_settings_definition_has_its_own_sentence(d):
    d.module(settings="not a settings definition")
    row = d.rows("demo")[("demo", "settings")]
    assert row.state == "fail"
    assert row.detail.startswith("its settings schema cannot be read:")
    assert row.problem == "Moxi could not read the settings definition for demo"
    assert row.fix_command is None


def test_a_key_set_for_an_absent_module_warns(d):
    d.module()
    path = moxi.paths.Layout("demo").config_file()
    path.parent.mkdir(parents=True)
    path.write_text("peer = 'x'\n")
    got = d.rows()
    assert got[("demo", "settings")].state == "ok"
    row = got[("demo", "setting peer")]
    assert row.state == "warn" and "other" in row.detail
    assert row.problem == "A setting for demo has no effect without the other module"
    assert row.fix_command == "moxi install other"
    assert row.fix_words == "Install other, or remove the setting with moxi config unset demo peer"
    d.module("other", settings=None)
    assert ("demo", "setting peer") not in d.rows()


def test_the_core_s_own_settings_are_checked(d):
    got = d.rows("moxi")
    assert got[("moxi", "settings")].state == "ok"


# -- 3. extensions -----------------------------------------------------------------------------

def entry_points(site, dist, text):
    site.write(f"{dist.replace('-', '_')}-0.1.0.dist-info/entry_points.txt",
               textwrap.dedent(text))


def test_an_entry_whose_owner_is_absent_warns_or_is_off_when_optional(d):
    d.module("demo", settings=None, OPTIONAL="{'turns': 'listen to turns'}")
    d.module("plain", settings=None)
    entry_points(d.site, "moxi-demo", """\
        [moxi.modules]
        demo = moxi_demo.module
        [moxi.turns]
        demo = moxi_demo.module:x
        [moxi.turns.hooks]
        demo = moxi_demo.module:u
        [moxi.cache.timers]
        demo = moxi_demo.module:y
        [moxi.doctor]
        demo = moxi_demo.module:z
        [moxi.git_hooks]
        demo = moxi_demo.module:w
        [moxi.plain]
        demo = moxi_demo.module:v
        """)
    modules.reset()
    got = {k: r for k, r in d.rows().items() if k[1].startswith("extension")}
    turns = got[("demo", "extension moxi.turns demo")]
    assert (turns.state, turns.needs) == ("off", "turns")
    assert turns.fix == "moxi install demo --with turns"
    hooks = got[("demo", "extension moxi.turns.hooks demo")]
    assert (hooks.state, hooks.needs) == ("off", "turns")
    cache = got[("demo", "extension moxi.cache.timers demo")]
    assert (cache.state, cache.fix_command, cache.needs) == ("warn", "moxi install cache", None)
    assert cache.problem == "An extension from demo has no effect without the cache module"
    # The core's groups, a group named by no module, and a present owner: no row.
    assert len(got) == 3


# -- 4. units ----------------------------------------------------------------------------------

def test_written_running_units_are_ok_with_the_switch_and_no_run_yet(d):
    d.installed(DAEMONS=DAEMON, TIMERS=TIMER)
    got = d.rows("demo")
    relay = got[("demo", "daemon relay")]
    assert relay.state == "ok" and relay.detail.startswith("up to date; active")
    assert "pid 4242" in relay.detail
    assert got[("demo", "timer snapshot")].state == "ok"
    switch = got[("demo", "timer snapshot switch")]
    assert (switch.state, switch.fix) == ("off", "moxi config set demo snapshot.enabled true")
    assert got[("demo", "timer snapshot last run")].detail == "no run yet"
    # No HEALTH declared: the active daemon's health row says so.
    assert got[("demo", "daemon relay health")].detail == "no health check declared"


def test_an_installed_and_running_module_exits_0_and_a_fail_row_exits_1(d, capsys):
    d.installed(DAEMONS=DAEMON)
    assert cli.main(["doctor", "demo"]) == 0
    out = capsys.readouterr().out
    assert "ok    demo  daemon relay  up to date; active" in out
    doctor.record("demo", "the committer failed", key="commit", fix="repo check")
    assert cli.main(["doctor", "demo"]) == 1
    out = capsys.readouterr().out
    assert ("fail  demo  record commit  A recorded problem for demo is still open  "
            "the committer failed (at " in out
            and "fix: repo check, then: moxi doctor --clear demo commit" in out)
    assert cli.main(["doctor", "--clear", "demo", "commit"]) == 0
    assert cli.main(["doctor", "demo"]) == 0


def test_json_prints_the_rows_as_a_list_of_objects(d, capsys):
    d.installed(DAEMONS=DAEMON)
    assert cli.main(["doctor", "demo", "--json"]) == 0
    listed = json.loads(capsys.readouterr().out)
    assert {"module": "demo", "name": "module", "state": "ok",
            "detail": "present: moxi-demo 0.1.0", "fix": None} in listed
    assert all(set(item) == {"module", "name", "state", "detail", "fix"} for item in listed)


def test_json_writes_needs_only_on_a_row_that_carries_it(d, capsys, monkeypatch):
    d.installed(DAEMONS=DAEMON)
    marked = Row("demo", "projects", "off", "projects is not installed",
                 "moxi install projects", needs="projects")
    plain = Row("demo", "switch", "off", "it is switched off")
    monkeypatch.setattr(_run, "_check_doctors", lambda ctx: [marked, plain])
    assert cli.main(["doctor", "demo", "--json"]) == 0
    listed = json.loads(capsys.readouterr().out)
    assert {name: value for name, value in marked._asdict().items()
            if name not in ("problem", "fix_words", "fix_command")} in listed
    assert {"module": "demo", "name": "switch", "state": "off",
            "detail": "it is switched off", "fix": None} in listed
    assert [item["name"] for item in listed if "needs" in item] == ["projects"]
    # The plain report is the same with or without the mark.
    assert cli.main(["doctor", "demo"]) == 0
    out = capsys.readouterr().out
    assert ("off   demo  projects  projects is not installed  fix: moxi install projects\n"
            in out) and "needs" not in out


def test_json_writes_the_problem_and_the_fix_s_parts_only_on_a_row_that_carries_them(
        d, capsys, monkeypatch):
    d.installed(DAEMONS=DAEMON)
    parted = Row("demo", "relay", "warn", "relay.enabled is false", problem="The relay is off",
                 fix_words="Turn it on",
                 fix_command=["moxi", "config", "set", "demo", "relay.enabled", "true"])
    plain = Row("demo", "switch", "warn", "it is switched off", "run x")
    monkeypatch.setattr(_run, "_check_doctors", lambda ctx: [parted, plain])
    assert cli.main(["doctor", "demo", "--json"]) == 0
    listed = json.loads(capsys.readouterr().out)
    line = "moxi config set demo relay.enabled true"
    assert {"module": "demo", "name": "relay", "state": "warn",
            "detail": "relay.enabled is false", "fix": f"Turn it on. Run: {line}",
            "problem": "The relay is off", "fix_words": "Turn it on",
            "fix_command": line} in listed
    assert {"module": "demo", "name": "switch", "state": "warn",
            "detail": "it is switched off", "fix": "run x"} in listed
    assert _run.as_json(Row("demo", "n", "ok", "d")) == {
        "module": "demo", "name": "n", "state": "ok", "detail": "d", "fix": None}


def test_the_text_line_shows_the_problem_before_the_detail():
    row = Row("demo", "relay", "warn", "relay.enabled is false", problem="The relay is off",
              fix_words="Turn it on")
    assert _run.line(row) == ("warn  demo  relay  The relay is off  relay.enabled is false"
                              "  fix: Turn it on")
    assert _run.line(row._replace(problem=None)) == (
        "warn  demo  relay  relay.enabled is false  fix: Turn it on")
    assert _run.line(Row("demo", "relay", "fail", "The relay is off",
                         problem="The relay is off")) == "fail  demo  relay  The relay is off"


def test_module_names_restrict_the_rows(d):
    d.installed(DAEMONS=DAEMON)
    d.module("other", settings=None)
    assert {r.module for r in d.run("other")} == {"other"}
    assert {r.module for r in d.run("moxi")} == {"moxi"}
    assert {r.module for r in d.run()} >= {"demo", "other", "moxi"}


def test_the_bad_argument_lists_exit_2(d, capsys):
    assert cli.main(["doctor", "Not_A_Module"]) == 2
    assert cli.main(["doctor", "--clear", "demo"]) == 2
    assert cli.main(["doctor", "--clear", "demo", "k", "--json"]) == 2
    assert cli.main(["doctor", "--clear", "Bad!", "k"]) == 2


def test_plan_actions_map_to_rows(d):
    d.module(DAEMONS=DAEMON, TIMERS=TIMER)
    got = d.rows("demo")
    # Not written: no script for either.
    assert got[("demo", "daemon relay")].state == "fail"
    assert "no moxi-demo-relay" in got[("demo", "daemon relay")].detail
    assert got[("demo", "daemon relay")].problem == "The demo relay service has a command Moxi cannot run"
    assert got[("demo", "daemon relay")].fix_command is None
    d.installed(DAEMONS=DAEMON, TIMERS=TIMER)
    (d.root / "moxi-demo-snapshot.timer").unlink()
    (d.root / "moxi-demo-snapshot.service").unlink()
    (d.root / "moxi-demo-relay.service").write_text("[Service]\nExecStart=/bin/other\n")
    got = d.rows("demo")
    timer = got[("demo", "timer snapshot")]
    assert (timer.state, timer.detail) == ("warn", "not installed")
    assert timer.problem == "The demo snapshot timer has not been installed"
    assert timer.fix_command == "moxi install demo --units-only"
    foreign = got[("demo", "daemon relay")]
    assert foreign.state == "warn"
    assert foreign.problem == "Moxi does not own the existing file for the demo relay service"
    assert foreign.fix_command == "moxi install demo --units-only --replace"
    assert foreign.detail == "moxi-demo-relay.service exists and was not written by moxi"
    # The timer is not written, so it has no switch or last-run row.
    assert ("demo", "timer snapshot switch") not in got


def test_a_unit_no_longer_declared_and_a_stale_one_warn(d):
    d.installed(DAEMONS=DAEMON, TIMERS=TIMER)
    path = d.root / "moxi-demo-relay.service"
    path.write_text(path.read_text() + "extra = 1\n")
    d.module(DAEMONS=DAEMON)
    got = d.rows("demo")
    assert got[("demo", "daemon relay")].detail.startswith("stale; active")
    assert got[("demo", "daemon relay")].state == "warn"
    gone = got[("demo", "timer snapshot")]
    assert (gone.state, gone.fix_command) == ("warn", "moxi install demo --units-only")
    assert gone.problem == "The demo snapshot timer is installed but no longer declared"
    assert got[("demo", "daemon relay")].problem == "The demo relay service needs to be updated"
    assert got[("demo", "daemon relay")].fix_command == "moxi install demo --units-only"
    assert gone.detail.startswith("no longer declared")


def test_a_stale_socket_names_the_written_port_and_the_setting(d):
    d.installed(DAEMONS=SOCKET)
    path = moxi.paths.Layout("demo").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("port = 8471\n")
    got = d.rows("demo")
    assert got[("demo", "socket relay")].detail.startswith(
        "port 8470 written, setting says 8471")
    assert got[("demo", "socket relay")].problem == "The demo relay socket is still set to use the old port"
    assert got[("demo", "socket relay")].fix_command == "moxi install demo --units-only"


@pytest.fixture
def path_dirs(monkeypatch):
    existing: set[str] = set()
    monkeypatch.setattr(_path, "_is_dir", existing.__contains__)
    monkeypatch.setattr(_path, "_is_venv_scripts", lambda entry: False)
    return existing


@pytest.fixture
def path_anchor(fence, monkeypatch):
    monkeypatch.setenv(moxi.paths.ANCHOR_HOME_ENV, str(fence.anchor_home))


@pytest.mark.parametrize(("case", "detail", "fault"), [
    ("older", "PATH written from an older terminal record", "uses an older copy of your terminal's PATH"),
    ("new", "PATH not written yet", "does not yet use the PATH from your terminal"),
    ("unwanted", "PATH written, no longer wanted: your environment.d (50-path.conf) sets PATH",
     "still sets a PATH it no longer needs"),
])
def test_a_path_only_change_is_named(d, path_dirs, path_anchor, case, detail, fault):
    first = "/opt/a/bin"
    second = first + ":/opt/b/bin"
    path_dirs.update(second.split(":"))
    d.script("moxi-demo-relay")
    d.module(DAEMONS=DAEMON)
    if case != "new":
        terminal.write({"PATH": first})
    d.installed(DAEMONS=DAEMON)
    if case == "unwanted":
        d.backend._path_source = PathSource("your environment.d (50-path.conf)")
    else:
        terminal.write({"PATH": first if case == "new" else second})
    row = d.rows("demo")[("demo", "daemon relay")]
    assert row.detail.startswith(detail)
    assert row.problem == f"The demo relay service {fault}"
    assert row.fix_command == "moxi install demo --units-only"


def test_any_other_change_with_path_stays_stale(d, path_dirs, path_anchor):
    first = "/opt/a/bin"
    second = first + ":/opt/b/bin"
    path_dirs.update(second.split(":"))
    terminal.write({"PATH": first})
    d.installed(DAEMONS=DAEMON)
    d.script("moxi-demo-other")
    d.module(DAEMONS="{'relay': {'command': 'moxi-demo-other', 'doc': 'the relay'}}")
    terminal.write({"PATH": second})
    assert d.rows("demo")[("demo", "daemon relay")].detail.startswith("stale; active")


@pytest.mark.parametrize("case", ["older", "new"])
def test_a_path_only_change_is_named_on_launchd(d, path_dirs, path_anchor, case):
    first = "/opt/a/bin"
    second = first + ":/opt/b/bin"
    path_dirs.update(second.split(":"))
    d.script("moxi-demo-relay")
    d.module(DAEMONS=DAEMON)
    agents = d.tmp / "LaunchAgents"
    agents.mkdir()
    backend = LaunchdBackend(agents=agents, uid=501, gate=str(d.scripts / "moxi"),
                             runner=lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, "", ""))
    with _backend.use(backend):
        if case == "older":
            terminal.write({"PATH": first})
        [written] = units.plan("demo")
        files.atomic_write(written.paths[0], written.text)
        terminal.write({"PATH": second if case == "older" else first})
        [change] = units.plan("demo")
        row = _run._unit_row(change, None)
    expected = ("PATH written from an older terminal record" if case == "older"
                else "PATH not written yet")
    assert change.action == "change"
    assert row.detail == expected
    assert row.problem == ("The demo relay service uses an older copy of your terminal's PATH"
                           if case == "older"
                           else "The demo relay service does not yet use the PATH from your terminal")
    assert row.fix_command == "moxi install demo --units-only"


@pytest.mark.parametrize(("case", "state", "detail"), [
    ("registry", "ok", "left to the registry: your system then user PATH, read at each start"),
    ("env-d", "ok", "left to your environment.d (50-path.conf): units start with the "
     "user manager's PATH"),
    ("env-d-problem", "warn", "x could not be read: denied; units keep the PATH line they "
     "have, and a unit written new gets none, until Moxi can read it"),
    ("taken", "ok", "written into each unit from your terminal record: 2 folders; left "
     "out: ~/bin (relative)"),
    ("no-record", "warn", "there is no terminal record"),
    ("unreadable", "warn", "can't be read"),
    ("newer", "warn", "written by a newer moxi (9.9)"),
    ("no-path", "warn", "holds no PATH"),
    ("empty", "warn", "PATH is empty"),
    ("nothing", "warn", "no folder on the terminal record's PATH can be taken"),
    ("over-bound", "warn", "65537 bytes, over the 65536-byte bound"),
    ("launchd-taken", "ok", "written into each unit from your terminal record: 1 folder"),
    ("launchd-no-record", "warn", "launchd's default PATH: there is no terminal record"),
    ("no-backend", "none", ""),
])
def test_units_path_row_per_system_and_case(
        d, path_dirs, path_anchor, monkeypatch, case, state, detail):
    record = moxi.paths.terminal_record()
    problem_file = d.tmp / "cfg" / "environment.d"
    if case == "registry":
        d.backend.supervisor = "schtasks"
        d.backend._path_source = PathSource(
            "the registry: your system then user PATH, read at each start")
    elif case == "env-d":
        d.backend._path_source = PathSource("your environment.d (50-path.conf)")
    elif case == "env-d-problem":
        d.backend._path_source = PathSource(
            "the user manager", "x could not be read: denied", problem_file)
    elif case in ("taken", "launchd-taken"):
        value = "/a:~/bin:/b" if case == "taken" else "/a"
        path_dirs.update(("/a", "/b"))
        terminal.write({"PATH": value})
    elif case == "unreadable":
        error = PermissionError(13, "denied")
        monkeypatch.setattr(terminal, "read", lambda: terminal.Unreadable(record, error))
    elif case == "newer":
        record.parent.mkdir(parents=True, exist_ok=True)
        record.write_text(json.dumps({"format": 99, "moxi": "9.9", "env": {}}))
    elif case == "no-path":
        terminal.write({})
    elif case == "empty":
        terminal.write({"PATH": ""})
    elif case == "nothing":
        terminal.write({"PATH": "/gone"})
    elif case == "over-bound":
        value = "/" + "a" * 65_536
        path_dirs.add(value)
        terminal.write({"PATH": value})
    if case.startswith("launchd"):
        d.backend.name = "launchd"
        d.backend.supervisor = "launchd"
    if case == "no-backend":
        monkeypatch.setattr(_backend, "implementation", lambda: None)

    row = _run.units_path_row()
    if state == "none":
        assert row is None
        return
    assert row is not None and row.state == state
    assert detail in row.detail
    if state == "ok":
        assert (row.problem, row.fix, row.fix_command) == (None, None, None)
    elif case == "env-d-problem":
        assert row.problem == "Moxi could not read the system settings that supply PATH to background jobs"
        assert row.fix_words == f"Make {problem_file} readable"
        assert row.fix_command is None
    elif case in ("no-record", "newer", "launchd-no-record"):
        assert row.problem == "Background jobs use the system's PATH because there is no usable terminal record"
        assert row.fix_words == ("Record your PATH from your own terminal, then run "
                                 "moxi install <module> --units-only for each module that has units")
        assert row.fix_command == "moxi modules"
    elif case == "unreadable":
        assert row.problem == "Background jobs use the system's PATH because the terminal record is unreadable"
        assert row.fix_words == ("Fix the record's permissions or remove it, then type "
                                 "moxi modules in your own terminal")
        assert row.fix_command is None
    else:
        assert row.problem == "Background jobs use the system's PATH because the terminal record has no usable PATH"
        assert row.fix_words.startswith("Give your terminal a PATH of full folder paths")
        assert row.fix_command is None
    if case == "env-d":
        assert d.rows("moxi")[("moxi", "units PATH")] == row


def test_a_daemon_switched_off_is_off_and_still_installed_warns(d):
    switched = ("{'relay': {'command': 'moxi-demo-relay', 'switch': 'relay.enabled'}}")
    d.script("moxi-demo-relay")
    d.module(DAEMONS=switched)
    row = d.rows("demo")[("demo", "daemon relay")]
    assert (row.state, row.detail, row.fix) == (
        "off", "switched off", "moxi config set demo relay.enabled true")
    moxi.config.set_value("demo", "relay.enabled", value=True, by="test")
    d.installed(DAEMONS=switched)
    moxi.config._change("demo", "relay.enabled", "set", value=False, by="test")
    row = d.rows("demo")[("demo", "daemon relay")]
    assert row.state == "warn" and row.detail.startswith("switched off, unit still installed")
    assert row.problem == "The demo relay service is still installed after you turned it off"
    assert row.fix_command == "moxi install demo --units-only"


def test_an_editable_install_s_units_are_information_and_exit_0(d, capsys):
    d.script("moxi-demo-relay")
    d.module(DAEMONS=DAEMON, direct_url=EDITABLE)
    row = d.rows("demo")[("demo", "daemon relay")]
    assert (row.state, row.detail) == ("ok", "editable install: units are not written here")
    assert cli.main(["doctor", "demo"]) == 0


def test_an_off_platform_unit_and_no_supervisor_are_off(d, monkeypatch):
    d.script("moxi-demo-relay")
    d.module(DAEMONS="{'relay': {'command': 'moxi-demo-relay', 'platforms': "
                     f"['{OTHER_PLATFORM}']}}}}")
    row = d.rows("demo")[("demo", "daemon relay")]
    assert row.state == "off" and "not on this system" in row.detail
    d.module(DAEMONS=DAEMON)
    monkeypatch.setattr(_backend, "implementation", lambda: None)
    row = d.rows("demo")[("demo", "daemon relay")]
    assert row.state == "off" and "no supervisor" in row.detail


def test_health_runs_only_for_an_active_daemon(d, monkeypatch):
    d.installed(DAEMONS=DAEMON, HEALTH="{'relay': 'moxi_demo.health:counted'}",
                files_={"health.py": """\
                    import os
                    from moxi.doctor import Row
                    def counted():
                        with open(os.environ["HEALTH_CALLS"], "a") as handle:
                            handle.write("called\\n")
                        return Row("demo", "x", "ok", "fine")
                    """})
    calls = d.tmp / "health-calls"
    monkeypatch.setenv("HEALTH_CALLS", str(calls))
    assert d.rows("demo")[("demo", "daemon relay health")].detail == "fine"
    assert calls.read_text() == "called\n"
    d.sup.state("moxi-demo-relay.service")["active"] = False
    got = d.rows("demo")
    assert got[("demo", "daemon relay")].detail.startswith("up to date; inactive")
    assert ("demo", "daemon relay health") not in got
    assert calls.read_text() == "called\n"


def test_a_failing_units_from_and_a_bad_health_key_are_reported(d):
    d.installed(DAEMONS=DAEMON, HEALTH="{'relay': 'moxi_demo.health:ok', 'typo': 'x.y:z'}",
                UNITS_FROM="'moxi_demo.runtime:units'",
                files_={"health.py": """\
                    from moxi.doctor import Row
                    def ok():
                        return Row("demo", "x", "ok", "fine")
                    """, "runtime.py": "def units():\n    return {}\n"})
    got = d.rows("demo")
    bad = got[("demo", "health typo")]
    assert bad.state == "warn" and "'typo'" in bad.detail
    assert got[("demo", "daemon relay health")].detail == "fine"
    d.module(DAEMONS=DAEMON, UNITS_FROM="'moxi_demo.runtime:units'",
             files_={"runtime.py": "def units():\n    raise RuntimeError('no rows')\n"})
    row = d.rows("demo")[("demo", "UNITS_FROM")]
    assert row.state == "fail" and "RuntimeError: no rows" in row.detail
    assert bad.problem == "A health check for demo names a service it does not define"
    assert bad.fix_command is None
    assert row.problem == "Moxi could not load the background jobs supplied by demo"
    assert row.fix_words == "Fix moxi_demo.runtime:units, then run moxi install demo --units-only"
    assert row.fix_command is None


def test_a_plan_exception_has_its_own_sentence(d, monkeypatch):
    d.module(DAEMONS=DAEMON)

    def broken_plan(*args, **kwargs):
        raise RuntimeError("bad plan")

    monkeypatch.setattr(units, "plan", broken_plan)
    row = d.rows("demo")[("demo", "units")]
    assert row.state == "fail" and row.detail.endswith("RuntimeError: bad plan")
    assert row.problem == "Moxi could not plan how to install the background jobs for demo"
    assert row.fix_command is None


def test_a_timer_s_newest_run_line_is_its_row(d):
    time_settings("UTC", "24-hour")
    d.installed(TIMERS=TIMER)
    runs = d.state_dir() / "runs.jsonl"
    for result, code in (("ran", 0), ("ran", 2)):
        files.append_record(runs, {"unit": "demo/snapshot", "at": "2026-10-30T10:00:00Z",
                                   "seconds": 1.5, "result": result, "exit": code})
    row = d.rows("demo")[("demo", "timer snapshot last run")]
    assert (row.state, row.detail) == ("warn", "ran at 2026-10-30 10:00, exit 2")
    assert row.fix == "journalctl --user -u moxi-demo-snapshot.timer"
    assert row.problem == "The demo snapshot timer ran and returned an error"
    assert row.fix_command is None
    files.append_record(runs, {"unit": "demo/snapshot", "at": "2026-10-30T11:00:00Z",
                               "seconds": 0.0, "result": "unreadable", "exit": 3})
    row = d.rows("demo")[("demo", "timer snapshot last run")]
    assert (row.state, row.fix_command) == ("fail", "moxi config demo check")
    assert row.problem == "The demo snapshot timer could not run because its settings were unreadable"


@pytest.mark.parametrize("line, state, problem", [
    ({"result": "ran", "exit": 0, "at": "t", "seconds": 1.2}, "ok", None),
    ({"result": "off", "exit": 0, "at": "t"}, "ok", None),
    ({"result": "not-started", "exit": 127, "at": "t"}, "fail",
     "The demo t timer could not start its command"),
    ({"result": "other"}, "warn", "Moxi could not tell what happened in the last run of the demo t timer"),
    (None, "ok", None),
])
def test_run_line_states(line, state, problem):
    row = _run._last_row("demo", "timer t", line, None)
    assert (row.state, row.problem, row.fix_command) == (state, problem, None)
    if line == {"result": "other"}:
        assert row.detail == "at an unknown time: result 'other', exit None"


def unit_change(action="keep", cause=None, kind="daemon", **kw):
    return UnitChange("demo", "relay", kind, action, cause, (), None, "r", **kw)


@pytest.mark.parametrize("seen, state, problem, command", [
    ("failed", "fail", "The demo relay service failed", None),
    ("inactive", "warn", "The demo relay service is inactive", None),
    ("missing", "warn", "The system has not loaded the demo relay service", "moxi install demo"),
    ("unknown", "warn", "Moxi could not tell whether the demo relay service is active", None),
    ("active", "ok", None, None),
])
def test_the_supervisor_s_state_folds_into_a_written_unit_s_row(seen, state, problem, command):
    read = UnitState("demo", "relay", "daemon", "systemd", seen, log="journalctl x")
    row = _run._unit_row(unit_change(), read)
    assert (row.state, row.problem, row.fix_command) == (state, problem, command)
    if seen in ("failed", "inactive"):
        assert row.fix == "journalctl x"
    assert row.detail.startswith("up to date; ")


@pytest.mark.parametrize("kind", ["daemon", "timer"])
def test_on_launchd_a_unit_written_and_not_loaded_is_fixed_by_the_units_only_install(kind):
    read = UnitState("demo", "relay", kind, "launchd", "inactive", detail="not loaded",
                     log="/state/logs/relay.log", enabled=True)
    row = _run._unit_row(unit_change(kind=kind), read)
    assert (row.state, row.detail) == ("warn", "up to date; inactive (not loaded)")
    what = "service" if kind == "daemon" else "timer"
    assert row.problem == f"The demo relay {what} is not loaded"
    assert row.fix_words == "Load the background jobs for demo again"
    assert row.fix_command == "moxi install demo --units-only"
    assert "relay.log" not in row.fix


@pytest.mark.parametrize("read", [
    # One the person disabled stays down: the units-only install doesn't load it.
    UnitState("demo", "relay", "daemon", "launchd", "inactive", detail="not loaded",
              log="/state/logs/relay.log", enabled=False),
    # Loaded and not running: another inactive, which keeps its log.
    UnitState("demo", "relay", "daemon", "launchd", "inactive", detail="loaded",
              log="/state/logs/relay.log", enabled=True),
    UnitState("demo", "relay", "daemon", "systemd", "inactive", detail="not loaded",
              log="/state/logs/relay.log", enabled=True),
])
def test_an_inactive_unit_that_is_not_launchds_unloaded_one_keeps_its_log(read):
    row = _run._unit_row(unit_change(), read)
    assert row.state == "warn" and row.problem == "The demo relay service is inactive"
    assert (row.fix, row.fix_command) == ("/state/logs/relay.log", None)


def test_a_daemon_declared_not_to_start_is_ok_inactive():
    read = UnitState("demo", "relay", "daemon", "systemd", "inactive")
    row = _run._unit_row(unit_change(entry={"argv": ["/x"], "enabled": False}), read)
    assert (row.state, row.detail) == ("ok", "up to date; inactive: declared enabled = false")


@pytest.mark.parametrize("action, cause, reason, state, problem, words", [
    ("refuse", "command", "no x here", "fail", "The demo relay service has a command Moxi cannot run", None),
    ("refuse", "switch", "demo/relay: bad switch", "fail",
     "The demo relay service has a setting Moxi cannot use to turn it on or off", None),
    ("refuse", "socket", "bad socket", "fail", "The demo relay service cannot listen on its configured address", None),
    ("refuse", "locator", "custom store; fix: unset the overrides", "fail",
     "The demo relay service cannot be installed with a custom store location", "Unset the overrides"),
    ("refuse", "declaration", "rejected", "fail", "The demo relay service has a definition Moxi cannot use", None),
    ("skip", "declaration", "UNITS_FROM failed: x; left as they are", "fail",
     "Moxi left the demo relay service in place because the job definitions failed to load", None),
    ("skip", "platform", "not on this system", "off", None, None),
    ("skip", "nobackend", "no supervisor", "off", None, None),
])
def test_refusals_and_skips_map_to_rows(action, cause, reason, state, problem, words):
    change = UnitChange("demo", "relay", "daemon", action, cause, (), None, reason)
    row = _run._unit_row(change, None)
    assert (row.state, row.detail, row.problem) == (state, reason, problem)
    assert (row.fix_words, row.fix_command) == (words, None)


def test_a_failed_supervisor_read_is_a_fail_row_and_the_plan_rows_stay(d):
    d.installed(DAEMONS=DAEMON)
    d.sup.fail[("show", None)] = "Failed to connect to bus"
    got = d.rows("demo")
    assert got[("demo", "daemon relay")].state == "warn"
    assert "unknown" in got[("demo", "daemon relay")].detail
    assert got[("demo", "daemon relay")].problem == "Moxi could not tell whether the demo relay service is active"
    assert got[("demo", "daemon relay")].fix_command is None


def test_a_failed_supervisor_read_makes_every_unit_row_warn_unknown(d):
    d.installed(DAEMONS=DAEMON, TIMERS=TIMER)
    d.sup.fail[("show", None)] = "Failed to connect to bus"
    got = d.rows("demo")
    for label in ("daemon relay", "timer snapshot"):
        row = got[("demo", label)]
        assert row.state == "warn" and row.fix is None
        assert row.detail.startswith("up to date; its state is unknown: ")
        assert row.detail.endswith("failed: Failed to connect to bus")
        kind, name = label.split()
        noun = "service" if kind == "daemon" else kind
        assert row.problem == f"Moxi could not tell whether the demo {name} {noun} is active"
        assert row.fix_command is None
    assert ("demo", "daemon relay health") not in got


def test_an_armed_timer_whose_last_run_failed_is_ok_and_its_run_line_warns(d):
    time_settings("UTC", "24-hour")
    d.installed(TIMERS=TIMER)
    d.sup.props["moxi-demo-snapshot.service"] = {"ActiveState": "failed",
                                                 "Result": "exit-code", "ExecMainStatus": 2}
    files.append_record(d.state_dir() / "runs.jsonl",
                        {"unit": "demo/snapshot", "at": "2026-10-30T10:00:00Z",
                         "seconds": 1.0, "result": "ran", "exit": 2})
    got = d.rows("demo")
    unit = got[("demo", "timer snapshot")]
    assert unit.state == "ok" and unit.detail.startswith("up to date; active")
    last = got[("demo", "timer snapshot last run")]
    assert (last.state, last.detail) == ("warn", "ran at 2026-10-30 10:00, exit 2")
    assert last.problem == "The demo snapshot timer ran and returned an error"
    assert last.fix_command is None


RUN_LINE = {"unit": "demo/snap", "at": "t", "seconds": 1.0, "result": "ran", "exit": 2}


@pytest.mark.parametrize("backend, supervisor", [
    ("systemd", {"result": "exit-code", "status": "2"}),
    ("launchd", {"status": 2}),
    ("schtasks", None),
])
def test_an_armed_timer_s_rows_are_the_same_on_every_backend(backend, supervisor):
    """What each backend's `status` gives an armed timer whose last run exited 2: the
    unit row is `ok`, and only the run-line row shows the failure."""
    last = dict(RUN_LINE, **({"supervisor": supervisor} if supervisor else {}))
    read = UnitState("demo", "snap", "timer", backend, "active", last=last, enabled=True)
    change = UnitChange("demo", "snap", "timer", "keep", None, (), None, "r")
    assert _run._unit_row(change, read).state == "ok"
    row = _run._last_row("demo", "timer snap", _run._run_line(read, "demo", "snap"), None)
    assert (row.state, row.detail) == ("warn", "ran at t, exit 2")
    assert row.problem == "The demo snap timer ran and returned an error"
    assert row.fix_command is None


@pytest.mark.parametrize("enabled, state", [(True, "warn"), (False, "ok")])
def test_a_disabled_timer_warns_unless_declared_disabled(enabled, state):
    read = UnitState("demo", "snap", "timer", "launchd", "inactive", enabled=False)
    entry = {"argv": ["/x"], "every": "5m"} if enabled else {"argv": ["/x"], "every": "5m",
                                                             "enabled": False}
    change = UnitChange("demo", "snap", "timer", "keep", None, (), None, "r", entry=entry)
    assert _run._unit_row(change, read).state == state


# -- a daemon's sockets ------------------------------------------------------------------------

STEM = "moxi-demo-relay"


def sockets(*addresses):
    return ("{'relay': {'command': 'moxi-demo-relay', 'socket': {'setting': 'port', "
            f"'addresses': {list(addresses)!r}}}}}}}")


@pytest.fixture
def ipv6(monkeypatch):
    """This box has no IPv6 loopback, so a test that renders `::1` says whether one is
    there."""
    held = {"loopback": True}
    monkeypatch.setattr(units._plan, "ipv6_loopback", lambda: held["loopback"])
    return held


def test_an_idle_daemon_under_a_listening_socket_is_ok_with_no_health_row(d, ipv6):
    d.installed(DAEMONS=sockets("127.0.0.1", "::1"),
                HEALTH="{'relay': 'moxi_demo.health:ok'}",
                files_={"health.py": """\
                    from moxi.doctor import Row
                    def ok():
                        return Row("demo", "x", "ok", "fine")
                    """})
    # The install started the service; it exits and waits on its sockets.
    d.sup.state(f"{STEM}.service")["active"] = False
    got = d.rows("demo")
    relay = got[("demo", "daemon relay")]
    assert (relay.state, relay.detail, relay.fix) == (
        "ok", "up to date; idle, socket listening", None)
    sock = got[("demo", "socket relay")]
    assert sock.state == "ok" and sock.detail.startswith("up to date; active")
    assert ("demo", "daemon relay health") not in got
    # A connection starts it: active, with its health row.
    d.sup.state(f"{STEM}.service")["active"] = True
    got = d.rows("demo")
    assert got[("demo", "daemon relay")].detail.startswith("up to date; active")
    assert got[("demo", "daemon relay health")].detail == "fine"
    assert cli.main(["doctor", "demo"]) == 0


def test_a_failed_socket_unit_is_a_fail_socket_row_naming_it(d, ipv6):
    d.installed(DAEMONS=sockets("127.0.0.1", "::1"))
    d.sup.state(f"{STEM}.service")["active"] = False
    d.sup.props[f"{STEM}-1.socket"] = {"ActiveState": "failed"}
    got = d.rows("demo")
    sock = got[("demo", "socket relay")]
    assert (sock.state, sock.detail) == ("fail", f"up to date; failed: {STEM}-1.socket")
    assert sock.fix == f"journalctl --user -u {STEM}.socket -u {STEM}-1.socket"
    assert sock.problem == "The demo relay socket failed"
    assert sock.fix_command is None
    # Its service is inactive under a socket that isn't active: still warn.
    relay = got[("demo", "daemon relay")]
    assert relay.state == "warn" and relay.detail.startswith("up to date; inactive")
    assert cli.main(["doctor", "demo"]) == 1


#: Shaped like ui's shell: two addresses, started by a connection while its switch is off.
STARTED_BY_A_CONNECTION = (
    "{'relay': {'command': 'moxi-demo-relay', 'socket': {'setting': 'port', "
    "'addresses': ['127.0.0.1', '::1'], 'start': {'login': 'relay.enabled'}}}}")


def test_a_failed_ipv6_socket_unit_leaves_the_idle_daemons_row_unrefused(d, ipv6,
                                                                         monkeypatch):
    """127.0.0.1 answers, its own socket unit holding it, while the `::1` unit has
    failed and the daemon is idle: the daemon's row isn't refused for its port; the
    socket's row fails naming the failed unit."""
    d.installed(DAEMONS=STARTED_BY_A_CONNECTION, ANNOUNCES="2")
    d.sup.state(f"{STEM}.service")["active"] = False
    d.sup.props[f"{STEM}-1.socket"] = {"ActiveState": "failed"}
    monkeypatch.setattr(units._plan, "answers",
                        lambda address, port, timeout=0.5: address == "127.0.0.1")
    got = d.rows("demo")
    relay = got[("demo", "daemon relay")]
    assert "another port" not in (relay.fix or "") and "listens on" not in relay.detail
    assert relay.detail.startswith("up to date; inactive")
    sock = got[("demo", "socket relay")]
    assert (sock.state, sock.detail) == ("fail", f"up to date; failed: {STEM}-1.socket")
    assert relay.problem == "The demo relay service is inactive"
    assert sock.problem == "The demo relay socket failed"
    assert relay.fix_command is sock.fix_command is None


def test_an_inactive_socket_names_the_units_not_active(d, ipv6):
    d.installed(DAEMONS=sockets("127.0.0.1", "::1"))
    d.sup.state(f"{STEM}-1.socket")["active"] = False
    sock = d.rows("demo")[("demo", "socket relay")]
    assert (sock.state, sock.detail) == (
        "warn", f"up to date; inactive (not active: {STEM}-1.socket)")
    assert sock.problem == "The demo relay socket is not listening"
    assert sock.fix_command is None


def test_a_daemon_failed_under_a_listening_socket_still_fails(d, ipv6):
    d.installed(DAEMONS=sockets("127.0.0.1"))
    d.sup.props[f"{STEM}.service"] = {"ActiveState": "failed"}
    got = d.rows("demo")
    relay = got[("demo", "daemon relay")]
    assert relay.state == "fail" and relay.detail.startswith("up to date; failed")
    assert relay.problem == "The demo relay service failed"
    assert relay.fix_command is None
    assert got[("demo", "socket relay")].state == "ok"


def test_an_address_taken_out_names_the_unit_the_set_drops(d, ipv6):
    d.installed(DAEMONS=sockets("127.0.0.1", "::1"))
    d.module(DAEMONS=sockets("127.0.0.1"))
    got = d.rows("demo")
    sock = got[("demo", "socket relay")]
    assert sock.state == "warn" and sock.fix_command == "moxi install demo --units-only"
    assert sock.problem == "The demo relay socket needs to be updated"
    assert sock.detail.startswith(f"stale (drops {STEM}-1.socket); active")
    assert got[("demo", "daemon relay")].detail.startswith("stale; ")


def test_a_changed_port_and_a_dropped_unit_in_one_row(d, ipv6):
    d.installed(DAEMONS=sockets("127.0.0.1", "::1"))
    path = moxi.paths.Layout("demo").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("port = 8471\n")
    d.module(DAEMONS=sockets("127.0.0.1"))
    sock = d.rows("demo")[("demo", "socket relay")]
    assert sock.detail.startswith(
        f"port 8470 written, setting says 8471 (drops {STEM}-1.socket); active")
    assert sock.problem == "The demo relay socket is still set to use the old port"
    assert sock.fix_command == "moxi install demo --units-only"


def test_an_ipv6_address_left_out_says_so_in_each_row(d, ipv6):
    ipv6["loopback"] = False
    note = "; ::1 left out: no IPv6 loopback on this system"
    d.script("moxi-demo-relay")
    d.module(DAEMONS=sockets("127.0.0.1", "::1"))
    got = d.rows("demo")
    for label in ("daemon relay", "socket relay"):
        assert (got[("demo", label)].state, got[("demo", label)].detail) == (
            "warn", "not installed" + note)
    d.installed(DAEMONS=sockets("127.0.0.1", "::1"))
    assert [p.name for p in units.plan("demo")[1].paths] == [f"{STEM}.socket"]
    got = d.rows("demo")
    for label in ("daemon relay", "socket relay"):
        assert got[("demo", label)].state == "ok"
        assert got[("demo", label)].detail.startswith("up to date" + note + "; active")
    # The loopback back: the set grows by the unit for ::1, and the note goes.
    ipv6["loopback"] = True
    sock = d.rows("demo")[("demo", "socket relay")]
    assert sock.state == "warn" and sock.detail.startswith("stale; active")


def test_a_daemon_left_with_no_address_fails(d, ipv6):
    ipv6["loopback"] = False
    d.script("moxi-demo-relay")
    d.module(DAEMONS=sockets("::1"))
    got = d.rows("demo")
    relay = got[("demo", "daemon relay")]
    assert relay.state == "fail" and relay.fix is None
    assert relay.problem == "The demo relay service cannot listen on its configured address"
    assert relay.fix_command is None
    assert relay.detail == ("demo/relay: its socket has no address left to listen on "
                            "(::1 left out: no IPv6 loopback on this system)")
    assert ("demo", "socket relay") not in got


def launchd_rows(d, monkeypatch, daemon: UnitState, socket: UnitState) -> dict:
    """The doctor's rows for a socket daemon whose plan and status are launchd's: one
    `daemon` change and no `socket` change, and the two states its print gives."""
    d.script("moxi-demo-relay")
    d.module(DAEMONS=sockets("127.0.0.1", "::1"))
    keep = UnitChange("demo", "relay", "daemon", "keep", None, (), None, "up to date",
                      entry={"argv": ["/x"], "socket": {"setting": "port",
                                                        "addresses": ["127.0.0.1"]}})
    monkeypatch.setattr(units, "plan", lambda module: [keep])
    monkeypatch.setattr(units, "status", lambda *a, **k: [daemon, socket])
    return {k: r for k, r in d.rows("demo").items() if k[1].startswith(("daemon", "socket"))}


def launchd(kind, state, **kw):
    return UnitState("demo", "relay", kind, "launchd", state,
                     log="/state/logs/relay.log", **kw)


def test_on_launchd_a_loaded_idle_label_is_ok_and_there_is_no_socket_row(d, monkeypatch):
    got = launchd_rows(d, monkeypatch, launchd("daemon", "inactive", detail="loaded"),
                       launchd("socket", "active", detail="loaded"))
    assert set(got) == {("demo", "daemon relay")}
    assert (got[("demo", "daemon relay")].state, got[("demo", "daemon relay")].detail) == (
        "ok", "up to date; idle, socket listening")


def test_on_launchd_a_socket_daemon_whose_last_exit_was_not_zero_fails(d, monkeypatch):
    # No KeepAlive: killed, it stays so until its next connection starts it.
    got = launchd_rows(d, monkeypatch,
                       launchd("daemon", "failed", detail="loaded, last exit 9"),
                       launchd("socket", "active", detail="loaded"))
    row = got[("demo", "daemon relay")]
    assert (row.state, row.fix) == ("fail", "/state/logs/relay.log")
    assert row.problem == "The demo relay service failed"
    assert row.fix_command is None
    assert set(got) == {("demo", "daemon relay")}


def test_on_launchd_a_label_not_loaded_shows_its_socket_in_the_daemon_row(d, monkeypatch):
    got = launchd_rows(d, monkeypatch,
                       launchd("daemon", "inactive", detail="not loaded"),
                       launchd("socket", "inactive", detail="not loaded"))
    row = got[("demo", "daemon relay")]
    assert (row.state, row.detail) == (
        "warn", "up to date; inactive (not loaded); its socket: inactive (not loaded)")
    assert row.fix_command == "moxi install demo --units-only"


def test_on_launchd_the_recorded_print_of_an_idle_label_gives_the_same_rows(d, tmp_path,
                                                                           monkeypatch):
    """The launchd backend's own plan and status, its `status` reading the recorded
    print of a loaded socket daemon that has not run yet: the daemon row is `ok`, idle
    with its socket listening, and there is no socket row."""
    monkeypatch.syspath_prepend(str(Path(__file__).parent))
    from test_units_launchd import SOCKETS_PRINTED, UID

    calls = []

    def run(cmd, *, env=None, timeout=None):
        calls.append(cmd)
        assert cmd == ["launchctl", "print", f"gui/{UID}"]
        return subprocess.CompletedProcess(cmd, 0, SOCKETS_PRINTED, "")

    agents = tmp_path / "LaunchAgents"
    agents.mkdir()
    d.script("moxi-demo-relay")
    d.module(DAEMONS="{'idle': {'command': 'moxi-demo-relay', 'socket': {'setting': 'port', "
                     "'addresses': ['127.0.0.1']}}}")
    with _backend.use(LaunchdBackend(agents=agents, uid=UID, runner=run)):
        [change] = units.plan("demo")
        assert (change.kind, change.action) == ("daemon", "add")
        files.atomic_write(change.paths[0], change.text)
        got = {k: r for k, r in d.rows("demo", runner=run).items()
               if k[1].startswith(("daemon", "socket"))}
    assert set(got) == {("demo", "daemon idle")}
    assert (got[("demo", "daemon idle")].state, got[("demo", "daemon idle")].detail) == (
        "ok", "up to date; idle, socket listening")
    # One print is the doctor's status read; the other is its plan's, whose port check
    # finds the daemon's own job naming the address and reads that it is loaded.
    assert calls == [["launchctl", "print", f"gui/{UID}"]] * 2


@pytest.mark.parametrize("seen, state", [("inactive", "warn"), ("active", "ok"),
                                         ("failed", "fail")])
def test_on_task_scheduler_the_daemon_row_is_any_daemon_s(seen, state):
    """The socket is `off` there (the daemon binds its own) and has no row; the daemon's
    row reads as if it had no socket."""
    off = UnitState("demo", "relay", "socket", "schtasks", "off",
                    detail="the socket is skipped on Windows; the daemon binds its own")
    read = UnitState("demo", "relay", "daemon", "schtasks", seen, log="C:/logs/relay.log")
    change = unit_change(entry={"argv": ["/x"], "socket": {"setting": "port",
                                                           "addresses": ["127.0.0.1"]}})
    with_socket = _run._unit_row(change, read, socket=off, socket_row=False)
    assert with_socket == _run._unit_row(change, read)
    assert with_socket.state == state


# -- HEALTH ------------------------------------------------------------------------------------

HEALTHS = """\
import time
from moxi.doctor import Row
def good():
    return Row("demo", "anything", "warn", "slow replies", "restart it")
def needing():
    return Row("demo", "anything", "off", "its peer is not installed", "moxi install peer",
               needs="peer")
def raises():
    raise RuntimeError("socket refused")
def slow():
    time.sleep(2)
def wrong():
    return ["not a row"]
def downgraded():
    return needing()._replace(state="warn")
def parted():
    return Row("demo", "anything", "fail", "the socket is closed", problem="The relay is down",
               fix_words="Start the relay", fix_command=["moxi", "units", "start", "demo"])
"""


@pytest.mark.parametrize("target, state, words", [
    ("good", "warn", "slow replies"),
    ("raises", "fail", "moxi_demo.health:raises raised RuntimeError: socket refused"),
    ("slow", "fail", "moxi_demo.health:slow did not finish in 0.2 s"),
    ("wrong", "fail", "returned list, not a moxi.doctor.Row"),
    ("downgraded", "fail", "raised ValueError: only an off row carries needs, not a warn"),
])
def test_health_runs_one_target_in_a_worker_thread(d, monkeypatch, target, state, words):
    # Only the case about the bound gets a short one; the others keep the module's own,
    # so a slow machine's start of the target never reads as running past it.
    if target == "slow":
        monkeypatch.setattr(_run, "HEALTH_SECONDS", 0.2)
    d.module(DAEMONS=DAEMON, HEALTH=f"{{'relay': 'moxi_demo.health:{target}'}}",
             files_={"health.py": HEALTHS})
    row = doctor.health("demo", "relay")
    assert (row.module, row.name, row.state) == ("demo", "daemon relay health", state)
    assert words in row.detail
    if target == "good":
        assert row.fix == "restart it"
    else:
        fault = {"slow": "did not finish in time",
                 "wrong": "returned a result the doctor cannot use"}.get(target, "stopped with an error")
        assert row.problem == f"The health check for the demo relay service {fault}"
    assert row.fix_command is None


def test_health_carries_the_row_s_needs(d):
    d.module(DAEMONS=DAEMON, HEALTH="{'relay': 'moxi_demo.health:needing'}",
             files_={"health.py": HEALTHS})
    assert doctor.health("demo", "relay") == Row(
        "demo", "daemon relay health", "off", "its peer is not installed",
        "moxi install peer", needs="peer")
    d.module(DAEMONS=DAEMON, HEALTH="{'relay': 'moxi_demo.health:good'}",
             files_={"health.py": HEALTHS})
    assert doctor.health("demo", "relay").needs is None


def test_health_keeps_the_problem_and_the_fix_in_parts_under_its_own_name(d):
    d.module(DAEMONS=DAEMON, HEALTH="{'relay': 'moxi_demo.health:parted'}",
             files_={"health.py": HEALTHS})
    row = doctor.health("demo", "relay")
    assert row == Row("demo", "daemon relay health", "fail", "the socket is closed",
                      problem="The relay is down", fix_words="Start the relay",
                      fix_command=["moxi", "units", "start", "demo"])
    assert row.fix_command == terminal.pasted_line(["moxi", "units", "start", "demo"])
    assert row.fix == f"Start the relay. Run: {row.fix_command}"


def test_a_refused_health_row_fails_its_own_row_not_the_units_check(d):
    d.installed(DAEMONS=DAEMON, HEALTH="{'relay': 'moxi_demo.health:downgraded'}",
                files_={"health.py": HEALTHS})
    got = d.rows("demo")
    health = got[("demo", "daemon relay health")]
    assert health.state == "fail" and "only an off row carries needs" in health.detail
    assert health.problem == "The health check for the demo relay service stopped with an error"
    assert health.fix_command is None
    assert ("demo", "daemon relay") in got
    assert not any(name == "check units" for _, name in got)


def test_health_with_no_target_and_an_unknown_daemon(d):
    d.module(DAEMONS=DAEMON)
    assert doctor.health("demo", "relay") == Row("demo", "daemon relay health", "ok",
                                                 "no health check declared")
    with pytest.raises(ValueError, match="no daemon 'other'"):
        doctor.health("demo", "other")
    with pytest.raises(ValueError):
        doctor.health("absent", "relay")


def test_health_reaches_a_daemon_units_from_declares(d, tmp_path):
    tool = tmp_path / "tool"
    tool.write_text("")
    d.module(HEALTH="{'extra': 'moxi_demo.health:good'}", UNITS_FROM="'moxi_demo.rt:units'",
             files_={"health.py": HEALTHS,
                     "rt.py": f"def units():\n    return {{'daemons': {{'extra': "
                              f"{{'argv': [{str(tool)!r}]}}}}}}\n"})
    assert doctor.health("demo", "extra").detail == "slow replies"


# -- the wrap of a foreign timer ---------------------------------------------------------------

def test_a_wrap_shows_the_timer_s_state_its_key_and_its_last_run(d):
    time_settings("UTC", "24-hour")
    d.installed(DAEMONS=DAEMON)
    d.sup.extra |= {"backup.timer", "backup-run.service"}
    d.sup.triggers["backup.timer"] = "backup-run.service"
    d.sup.reload()
    d.sup.state("backup.timer").update(active=True, enabled=True)
    assert units.wrap("backup.timer", module="demo", key="rows.backup", name="backup").ok
    got = d.rows("demo")
    assert got[("demo", "wrap backup.timer")].state == "ok"
    key = got[("demo", "wrap backup.timer switch")]
    assert (key.state, key.fix) == ("off", "moxi config set demo rows.backup true")
    assert got[("demo", "wrap backup.timer last run")].detail == "no run yet"
    files.append_record(d.state_dir() / "runs.jsonl",
                        {"unit": "demo/backup", "at": "2026-10-30T10:00:00Z",
                         "seconds": 3, "result": "ran", "exit": 0})
    moxi.config.set_value("demo", "rows.backup", value=True, by="test")
    got = d.rows("demo")
    assert got[("demo", "wrap backup.timer switch")].state == "ok"
    assert got[("demo", "wrap backup.timer last run")].detail == (
        "ran at 2026-10-30 10:00, exit 0 in 3 s")
    d.sup.state("backup.timer").update(active=False)
    row = d.rows("demo")[("demo", "wrap backup.timer")]
    assert row.state == "warn"
    assert row.problem == "The system timer managed by demo is inactive, so nothing will run it"
    assert row.fix_command is None


def test_a_hand_edited_wrap_ref_costs_only_its_own_row(d):
    d.installed(DAEMONS=DAEMON)
    d.sup.state("moxi-demo-relay.service")["active"] = True
    dropin = d.root / "own.service.d" / "50-moxi-demo.conf"
    dropin.parent.mkdir()
    dropin.write_text("# moxi wrap: demo/backup\n"
                      "# moxi: timer = moxi-demo-relay.timer, if = demo.rows.backup\n")
    got = d.rows("demo")
    assert ("demo", "units") not in got
    assert got[("demo", "daemon relay")].state == "ok"
    wrap = got[("demo", "wrap moxi-demo-relay.timer")]
    assert wrap.state == "warn" and "moxi's own unit namespace" in wrap.detail


@pytest.mark.parametrize("seen, state", [("missing", "warn"), ("failed", "fail"),
                                          ("unknown", "warn")])
def test_a_wrap_whose_timer_is_gone_or_failed(d, seen, state):
    d.module()
    wrapped = Wrapped("demo", "rows.backup", "backup")
    read = UnitState(None, "backup.timer", "timer", "systemd", seen, wrapped=wrapped)
    rows = _run._wrap_rows("demo", "backup.timer", wrapped, read)
    assert [r.name for r in rows] == ["wrap backup.timer", "wrap backup.timer switch",
                                      "wrap backup.timer last run"]
    assert rows[0].state == state
    assert rows[0].problem == {
        "missing": "The system timer managed by demo is no longer loaded but still has Moxi's changes",
        "failed": "The system timer managed by demo failed",
        "unknown": "Moxi could not confirm that the system timer managed by demo is active",
    }[seen]
    assert rows[0].fix_command is None


# -- a timer's pause ---------------------------------------------------------------------------

PAUSER = {"name": "agent-a"}


def test_a_paused_timer_shows_its_pause_after_its_switch(d):
    time_settings("UTC", "24-hour")
    d.installed(TIMERS=TIMER)
    assert ("demo", "timer snapshot pause") not in d.rows("demo")
    until = time.time() + 3600
    units.put_pause("demo", "snapshot", until=until, by=PAUSER, why="update")
    [state] = [s for s in units.status("demo") if s.name == "snapshot"]
    assert state.pause.level == "off" and state.pause.text.startswith("paused until ")
    names = [r.name for r in d.run("demo") if r.name.startswith("timer snapshot")]
    assert names == ["timer snapshot", "timer snapshot switch", "timer snapshot pause",
                     "timer snapshot last run"]
    row = d.rows("demo")[("demo", "timer snapshot pause")]
    assert (row.state, row.detail, row.fix) == ("off", state.pause.text, None)
    units.put_pause("demo", "snapshot", until=None, by=PAUSER, why="the proof failed")
    row = d.rows("demo")[("demo", "timer snapshot pause")]
    assert row.state == "warn" and row.detail.endswith(
        "; kept off by agent-a: the proof failed")
    assert row.problem == "This demo job is paused until you resume it"
    assert row.fix_command is None
    units.end_all_pauses("demo", "snapshot")
    assert ("demo", "timer snapshot pause") not in d.rows("demo")
    units.put_pause("demo", "snapshot", until=time.time() - 1, by=PAUSER, why="")
    assert ("demo", "timer snapshot pause") not in d.rows("demo")     # it ran out


def test_a_pause_record_that_cant_be_read_fails_and_names_its_file(d):
    time_settings("UTC", "24-hour")
    d.installed(TIMERS=TIMER)
    path = moxi.run.pause_path("demo", "snapshot")
    files.atomic_write(path, "{")
    files.append_record(d.state_dir() / "runs.jsonl",
                        {"unit": "demo/snapshot", "at": "2026-10-30T11:00:00Z",
                         "seconds": 0.0, "result": "unreadable", "exit": 3,
                         "pause_file": str(path)})
    got = d.rows("demo")
    pause = got[("demo", "timer snapshot pause")]
    assert (pause.state, pause.fix_words) == ("fail", f"Fix or remove {path}")
    assert pause.problem == "Moxi could not read the pause record for this demo job"
    assert pause.fix_command is None
    assert str(path) in pause.detail
    last = got[("demo", "timer snapshot last run")]
    assert last.state == "fail" and last.fix_words == f"Fix or remove {path}"
    assert last.problem == "The demo snapshot timer could not run because its pause record was unreadable"
    assert last.fix_command is None
    assert last.detail == (f"at 2026-10-30 11:00: its pause record {path} could not be "
                           "read, so it did not run")


def test_a_paused_run_line_is_no_failure():
    time_settings("UTC", "24-hour")
    row = _run._last_row("demo", "timer t", {"result": "paused", "exit": 0,
                                             "at": "2026-10-30T10:00:00Z"}, None)
    assert (row.state, row.detail) == ("ok", "at 2026-10-30 10:00: paused, so it did not run")


def test_a_wrap_s_pause_is_read_under_its_record_name(d):
    d.installed(DAEMONS=DAEMON)
    d.sup.extra |= {"backup.timer", "backup-run.service"}
    d.sup.triggers["backup.timer"] = "backup-run.service"
    d.sup.reload()
    d.sup.state("backup.timer").update(active=True, enabled=True)
    assert units.wrap("backup.timer", module="demo", key="rows.backup", name="backup").ok
    units.put_pause("demo", "backup", until=None, by=PAUSER, why="held")
    names = [r.name for r in d.run("demo") if r.name.startswith("wrap")]
    assert names == ["wrap backup.timer", "wrap backup.timer switch",
                     "wrap backup.timer pause", "wrap backup.timer last run"]
    row = d.rows("demo")[("demo", "wrap backup.timer pause")]
    assert (row.state, row.detail) == ("warn", "kept off by agent-a: held")
    assert row.problem == "This demo job is paused until you resume it"
    assert row.fix_command is None


def test_with_no_state_read_the_pause_comes_from_the_record(d):
    d.module()
    units.put_pause("demo", "backup", until=None, by=PAUSER, why="held")
    wrapped = Wrapped("demo", "rows.backup", "backup")
    rows = _run._wrap_rows("demo", "backup.timer", wrapped, None)
    assert [r.name for r in rows] == ["wrap backup.timer", "wrap backup.timer switch",
                                      "wrap backup.timer pause",
                                      "wrap backup.timer last run"]
    assert rows[0].problem == "Moxi could not read the status of the system timer managed by demo"
    assert rows[0].fix_command is None
    assert rows[2].problem == "This demo job is paused until you resume it"
    assert rows[2].fix_command is None


# -- 5. stores ---------------------------------------------------------------------------------

STORES = ("{'record': {'root': 'state', 'path': 'record.db', 'kind': 'sqlite', "
          "'private': True, 'retention': 'keep'}, "
          "'feed': {'root': 'state', 'path': 'feed.jsonl', 'kind': 'jsonl', 'lazy': True, "
          "'retention': '1K'}, "
          "'blobs': {'root': 'cache', 'path': 'blobs', 'kind': 'dir'}}")


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permission bits")
def test_store_existence_mode_and_size(d):
    d.module(STORES=STORES, settings=None)
    got = d.rows("demo")
    assert got[("demo", "store record")].state == "warn"
    assert got[("demo", "store record")].detail.endswith("record.db is missing")
    assert got[("demo", "store feed")].detail.endswith("not created yet")
    assert got[("demo", "store feed")].state == "ok"
    state = d.state_dir()
    state.mkdir(parents=True)
    record = state / "record.db"
    record.write_bytes(b"x")
    record.chmod(0o644)
    feed_path = state / "feed.jsonl"
    feed_path.write_bytes(b"y" * 2048)
    feed_path.chmod(0o644)
    blobs = moxi.paths.Layout("demo").cache_dir() / "blobs"
    blobs.mkdir(parents=True)
    blobs.chmod(0o755)
    got = d.rows("demo")
    row = got[("demo", "store record")]
    assert row.state == "warn" and "others can read it (mode 0644)" in row.detail
    assert row.problem == "The record store for demo grants access to other users"
    assert row.fix_words == "Limit access to your account"
    assert row.fix_command == terminal.pasted_line(["chmod", "600", str(record)])
    feed = got[("demo", "store feed")]
    assert feed.state == "warn" and "past its cap of 1.0 KB" in feed.detail
    assert feed.problem == "The feed store for demo grants access to other users and is over its size limit"
    assert feed.fix_command == terminal.pasted_line(["chmod", "600", str(feed_path)])
    feed_path.chmod(0o600)
    feed = d.rows("demo")[("demo", "store feed")]
    assert feed.problem == "The feed store for demo is over its size limit"
    assert feed.fix_command is None
    blob_row = got[("demo", "store blobs")]
    assert blob_row.problem == "The blobs store for demo grants access to other users"
    assert blob_row.fix_command == terminal.pasted_line(["chmod", "700", str(blobs)])
    record.chmod(0o600)
    assert d.rows("demo")[("demo", "store record")].state == "ok"


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permission bits")
def test_the_core_s_stores_in_a_module_s_state_dir(d):
    d.module(settings=None)
    assert not any(name.startswith("store") for _, name in d.rows("demo"))
    state = d.state_dir()
    state.mkdir(parents=True)
    (state / "runs.jsonl").write_bytes(b"{}\n" * 400_000)
    (state / "logs").mkdir(mode=0o700)
    doctor.record("demo", "x", key="k")
    got = d.rows("demo")
    assert got[("demo", "store runs.jsonl")].state == "warn"
    assert "past its cap" in got[("demo", "store runs.jsonl")].detail
    assert got[("demo", "store logs")].state == "ok"
    assert got[("demo", "store doctor.json")].state == "ok"


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permission bits")
@pytest.mark.skipif(not modules.available("comms"), reason="comms is not installed")
def test_comms_world_readable_record_warns_with_its_chmod(monkeypatch, tmp_path):
    """comms' own STORES line: a record others can read is a warn row with its fix."""
    monkeypatch.setenv("MOXI_COMMS_STATE_HOME", str(tmp_path / "state"))
    found = modules.load("comms")
    assert found.ok
    record = tmp_path / "state" / "comms" / "comms.db"
    record.parent.mkdir(parents=True)
    record.write_bytes(b"")
    record.chmod(0o644)
    row = {r.name: r for r in _run.store_rows(found)}["store comms"]
    assert row.state == "warn"
    assert row.problem == "The comms store for comms grants access to other users"
    assert row.fix_command == terminal.pasted_line(["chmod", "600", str(record)])


@pytest.mark.skipif(not modules.available("cache"), reason="cache is not installed")
def test_a_store_that_cannot_be_inspected_has_its_own_sentence(tmp_path, monkeypatch):
    store = tmp_path / "feed"
    stat_path = os.stat

    def denied(path, *args, **kwargs):
        if path == store:
            raise PermissionError("cannot inspect the store")
        return stat_path(path, *args, **kwargs)

    monkeypatch.setattr(os, "stat", denied)
    row = _run._store_row("demo", "store feed", store, kind="file", private=True,
                          lazy=False, cap=None)
    assert row.state == "warn" and row.detail.endswith("cannot inspect the store")
    assert row.problem == "Moxi could not check the feed store for demo"
    assert row.fix_command is None


def test_cache_has_no_separate_doctor_rows():
    found = modules.load("cache")
    assert found.ok and found.doctor is None


# -- 6 to 9: home, strays, setup versions, records ---------------------------------------------

def test_a_state_dir_read_in_place_under_a_host_dir_warns(d, monkeypatch):
    d.module(settings=None)
    monkeypatch.setenv("MOXI_DEMO_DEVICE", "oldhost")
    legacy = moxi.paths.Layout("demo").state_root() / "oldhost" / "demo"
    legacy.mkdir(parents=True)
    row = d.rows("demo")[("demo", "home state")]
    assert (row.state, row.fix_command) == ("warn", "moxi install demo")
    assert row.problem == "The demo state folder still uses the old location"
    assert str(legacy) in row.detail


@pytest.mark.usefixtures("needs_symlinks")
def test_a_legacy_link_to_a_relative_path_names_the_link_fix(d, monkeypatch, tmp_path):
    d.module(settings=None)
    monkeypatch.setenv("MOXI_DEMO_DEVICE", "oldhost")
    root = moxi.paths.Layout("demo").state_root()
    legacy = root / "oldhost" / "demo"
    legacy.parent.mkdir(parents=True)
    (tmp_path / "kept").mkdir()
    legacy.symlink_to(os.path.relpath(tmp_path / "kept", legacy.parent))
    row = d.rows("demo")[("demo", "home state")]
    assert row.state == "warn"
    assert row.problem == "The demo state folder still uses the old location"
    assert row.fix_command is None
    assert row.fix_words == (f"Make {legacy} an absolute link, or move the folder to "
                       f"{root / 'demo'} by hand, then run `moxi install demo` again")


def test_a_stray_warns_with_both_commands(d, monkeypatch):
    stray = strays.Stray("demo", "0.0.9", "/tools/moxi-demo", "tool", "moxi-demo")
    monkeypatch.setattr(strays, "find", lambda *a, **k: [stray])
    row = d.rows()[("demo", "stray")]
    assert row.state == "warn" and 'uv tool "moxi-demo"' in row.detail
    assert row.problem == "Moxi cannot see the copy of demo installed elsewhere"
    assert row.fix_words == "Install demo here, then remove the other copy with uv tool uninstall moxi-demo"
    assert row.fix_command == "moxi install demo"


#: A `SETUP` that does nothing, for a module whose setup version the doctor reads.
SETUP = {"setup.py": "def run():\n    return None\n"}
WITH_SETUP = dict(settings=None, files_=SETUP, SETUP="'moxi_demo.setup:run'")


@pytest.mark.parametrize("held", [{"demo": "0.0.9"}, {"demo": {"version": "0.0.9"}}])
def test_a_setup_version_that_differs_warns(d, held):
    d.module(**WITH_SETUP)
    path = moxi.paths.core().state_dir() / "setup.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(held))
    row = d.rows("demo")[("demo", "setup version")]
    assert (row.state, row.fix_command) == ("warn", "moxi install demo --setup-only")
    assert row.problem == "The setup for demo last ran on another version"
    path.write_text(json.dumps({"demo": "0.1.0"}))
    assert ("demo", "setup version") not in d.rows("demo")


def test_a_setup_record_that_cannot_be_read_has_its_own_sentence(d):
    from moxi import _settle

    path = _settle.setup_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{")
    row = d.rows("moxi")[("moxi", "setup versions")]
    assert row.state == "warn" and "cannot be read" in row.detail
    assert row.problem == "Moxi could not read its record of completed setup runs"
    assert row.fix_command is None


def test_the_doctor_reads_the_setup_version_the_settle_step_writes(d, monkeypatch):
    from moxi import _settle

    d.module(**WITH_SETUP)
    _settle.record_setup("demo", "0.0.9")
    assert d.rows("demo")[("demo", "setup version")].state == "warn"
    moved = d.tmp / "elsewhere" / "setup.json"
    moved.parent.mkdir()
    monkeypatch.setattr(_settle, "setup_path", lambda: moved)
    assert ("demo", "setup version") not in d.rows("demo")
    _settle.record_setup("demo", "0.0.8")
    assert "0.0.8" in d.rows("demo")[("demo", "setup version")].detail


def test_the_setup_only_fix_quiets_the_setup_version_row(d, capsys):
    """The row's fix, run as it says, records the installed version, and the row goes."""
    from moxi import _settle

    d.module(**WITH_SETUP)
    _settle.record_setup("demo", "0.0.9")
    assert d.rows("demo")[("demo", "setup version")].fix_command == _settle.setup_command("demo")
    assert _settle.setup_only("demo") == 0, capsys.readouterr()
    assert ("demo", "setup version") not in d.rows("demo")


def test_a_module_that_declares_no_setup_has_no_setup_version_row(d):
    """Its setup can't be run again, so a version an earlier install recorded for it
    never warns."""
    from moxi import _settle

    d.module(settings=None)
    _settle.record_setup("demo", "0.0.9")
    assert ("demo", "setup version") not in d.rows("demo")


@pytest.mark.parametrize("text, problem", [
    ("{", "Moxi could not read the recorded problems for demo"),
    ("[]", "The file of recorded problems for demo has the wrong format"),
])
def test_a_doctor_records_file_must_be_a_json_object(d, text, problem):
    d.module(settings=None)
    path = doctor._path("demo")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    row = d.rows("demo")[("demo", "records")]
    assert (row.state, row.problem, row.fix_command) == ("warn", problem, None)


def test_records_are_fail_rows_until_cleared(d):
    d.module(settings=None)
    doctor.record("demo", "resume failed", key="resume:moxi-demo-relay.service")
    doctor.record("moxi", "core note", key="k")
    got = d.rows()
    row = got[("demo", "record resume:moxi-demo-relay.service")]
    assert row.state == "fail"
    assert row.problem == "A recorded problem for demo is still open"
    assert row.fix == row.fix_command == "moxi doctor --clear demo resume:moxi-demo-relay.service"
    assert got[("moxi", "record k")].state == "fail"
    doctor.clear("moxi", "k")
    assert ("moxi", "record k") not in d.rows()


@pytest.mark.parametrize(("windows", "word", "quoted"), [
    (True, "c:\\a b\\r\\.git::piece::demo/watch",
     '"c:\\a b\\r\\.git::piece::demo/watch"'),
    (False, "c:\\a b\\r\\.git::piece::demo/watch",
     "'c:\\a b\\r\\.git::piece::demo/watch'"),
    (True, "commit", "commit"),
    (False, "commit", "commit"),
])
def test_a_command_word_is_quoted_for_this_systems_shell(monkeypatch, windows, word,
                                                         quoted):
    monkeypatch.setattr(_run, "_WINDOWS", windows)
    assert _run._command_word(word) == quoted


def test_a_records_clear_hint_quotes_a_key_with_a_space(d):
    d.module(settings=None)
    key = "c:\\a b\\r\\.git::piece::demo/watch"
    doctor.record("demo", "watch broke", key=key, fix="disable it")
    row = d.rows()[("demo", f"record {key}")]
    quoted = ('"c:\\a b\\r\\.git::piece::demo/watch"' if sys.platform == "win32"
              else "'c:\\a b\\r\\.git::piece::demo/watch'")
    assert row.fix == f"disable it, then: moxi doctor --clear demo {quoted}"


def clear_line(key):
    return terminal.pasted_line(["moxi", "doctor", "--clear", "demo", key])


def test_a_records_command_is_its_rows_command_and_its_words_name_the_clear(d):
    d.module(settings=None)
    command = ["moxi", "repo", "check", "/r a/b", "it's"]
    doctor.record("demo", "the pass failed", key="k b", problem="Commits stopped",
                  fix_words="Check the repo", fix_command=command)
    row = d.rows()[("demo", "record k b")]
    assert row.problem == "Commits stopped"
    assert row.fix_command == terminal.pasted_line(command)
    assert row.fix_words == f"Check the repo, then clear this record: {clear_line('k b')}"
    assert row.fix == f"{row.fix_words}. Run: {row.fix_command}"
    assert row.detail.startswith("the pass failed (at ")


def test_a_records_command_without_words_says_to_clear_it_afterwards(d):
    d.module(settings=None)
    doctor.record("demo", "t", key="k", fix_command=["moxi", "repo", "check"])
    row = d.rows()[("demo", "record k")]
    assert row.fix_command == terminal.pasted_line(["moxi", "repo", "check"])
    assert row.fix_words == f"Clear this record afterwards: {clear_line('k')}"
    assert row.problem == "A recorded problem for demo is still open"


def test_a_records_words_alone_end_by_naming_the_clear_and_give_no_command(d):
    """As a stale lock's record: nothing to run but the person's own check."""
    d.module(settings=None)
    words = "If no git is running in /r, remove /r/.git/index.lock"
    doctor.record("demo", "a stale index.lock", key="commit:/r", fix_words=words)
    row = d.rows()[("demo", "record commit:/r")]
    assert row.fix_command is None
    assert row.fix_words == f"{words}, then clear this record: {clear_line('commit:/r')}"
    assert row.fix == row.fix_words
    assert row.fix_words.endswith(clear_line("commit:/r"))


def test_a_records_ready_made_fix_reads_as_today_with_its_words_above(d):
    d.module(settings=None)
    key = "c:\\a b\\r"
    doctor.record("demo", "watch broke", key=key, fix="disable it",
                  fix_words="Turn the watch off", problem="The watch stopped")
    row = d.rows()[("demo", f"record {key}")]
    assert row.fix == f"disable it, then: moxi doctor --clear demo {_run._command_word(key)}"
    assert (row.fix_words, row.fix_command, row.problem) == ("Turn the watch off", None,
                                                             "The watch stopped")


def test_a_record_with_no_fix_has_the_clear_command_as_its_command(d):
    d.module(settings=None)
    doctor.record("demo", "t", key="k")
    row = d.rows()[("demo", "record k")]
    assert row.fix == row.fix_command == "moxi doctor --clear demo k"
    assert (row.fix_words, row.problem) == (None, "A recorded problem for demo is still open")


def test_a_stored_value_of_the_wrong_kind_is_read_as_not_given(d, capsys):
    d.module(settings=None)
    doctor.record("demo", "t", key="bad", fix="run x")
    doctor.record("demo", "t", key="list", fix_words="Check it", fix_command=["moxi", "x"])
    path = doctor._path("demo")
    held = json.loads(path.read_text())
    held["bad"].update(fix_command="moxi x", problem=5, fix_words=["a"])
    held["list"].update(fix_command=["moxi", 3])
    held["empty"] = {"text": "t", "fix": None, "fix_command": [], "fix_words": ""}
    path.write_text(json.dumps(held))
    got = d.rows()
    bad = got[("demo", "record bad")]
    assert (bad.fix, bad.problem, bad.fix_words, bad.fix_command) == (
        "run x, then: moxi doctor --clear demo bad",
        "A recorded problem for demo is still open", None, None)
    listed = got[("demo", "record list")]
    assert listed.fix == (f"Check it. Run: {terminal.pasted_line(['moxi', 'x'])}, then: "
                          "moxi doctor --clear demo list")
    assert (listed.fix_words, listed.fix_command) == ("Check it", None)
    assert got[("demo", "record empty")].fix == "moxi doctor --clear demo empty"
    assert cli.main(["doctor", "demo"]) == 1
    assert "record bad" in capsys.readouterr().out


def refuse_for_demo(tmp_path, monkeypatch):
    """A checkout refused one step of a store, by code of module `demo`."""
    from moxi import _store_claim, store

    checkout = tmp_path / "checkout"
    checkout.mkdir()
    path = tmp_path / "demo.db"
    conn = store.connect(path)
    conn.execute("PRAGMA user_version = 1")
    conn.close()
    monkeypatch.setattr(_store_claim, "source",
                        lambda: _store_claim.Source("checkout", str(checkout)))
    monkeypatch.setattr(_store_claim, "_test_owns", lambda path: False)
    monkeypatch.setattr(_store_claim, "_checkout_store_upgrade", False)
    namespace = {"__name__": "moxi_demo.store", "store": store, "path": str(path)}
    exec(textwrap.dedent("""
        def open_store():
            conn = store.connect(path)
            try:
                store.migrate(conn, ["SELECT 1", "SELECT 2"])
            finally:
                conn.close()
    """), namespace)
    with pytest.raises(store.StoreUpgradeRefused) as caught:
        namespace["open_store"]()
    return caught.value


@pytest.mark.parametrize("windows", [False, True])
def test_a_refused_store_upgrade_is_a_fail_row_with_the_command_and_the_answer(
        d, tmp_path, monkeypatch, windows):
    from moxi import store

    d.module(settings=None)
    monkeypatch.setattr(sys, "orig_argv", ["python", "-m", "moxi_demo", "two words"])
    refused = refuse_for_demo(tmp_path, monkeypatch)
    monkeypatch.setattr(_run, "_WINDOWS", windows)

    got = d.rows()
    row = got[("demo", f"store refused {refused.path}")]
    assert row.state == "fail"
    assert row.detail.startswith(str(refused) + " (last refused ")
    assert row.problem == "Moxi blocked an upgrade to the demo store because it needed your approval"
    assert row.fix_command is None
    words = " ".join(_run._command_word(word) for word in sys.orig_argv)
    if windows:
        assert row.fix.startswith(f"cd {_run._command_word(os.getcwd())}; ")
        assert ("$env:MOXI_CHECKOUT_STORE_UPGRADE='1'; & " + words) in row.fix
        assert row.fix.endswith("; Remove-Item Env:MOXI_CHECKOUT_STORE_UPGRADE")
    else:
        assert row.fix == (f"cd {_run._command_word(os.getcwd())} && "
                           f"MOXI_CHECKOUT_STORE_UPGRADE=1 {words}")
    assert not any(name.startswith("store refused") for _, name in d.rows("moxi"))

    conn = store.connect(refused.path)
    conn.execute("PRAGMA user_version = 2")
    conn.close()
    assert not any(name.startswith("store refused") for _, name in d.rows())


def test_a_refusal_with_no_command_names_the_answer(d, tmp_path, monkeypatch):
    d.module(settings=None)
    monkeypatch.setattr(sys, "orig_argv", [])
    refused = refuse_for_demo(tmp_path, monkeypatch)
    row = d.rows("demo")[("demo", f"store refused {refused.path}")]
    assert row.fix == ("run the refused command again with "
                       "MOXI_CHECKOUT_STORE_UPGRADE=1 set")


# -- 10. placements ------------------------------------------------------------------------------

@pytest.fixture
def pl(d, tmp_path, monkeypatch):
    """`d` with a home of its own, so the harness folders are under tmp, and module `demo`
    shipping skill `demo-send` in its package."""
    home = tmp_path / "user-home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))  # what `~` reads on Windows
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    d.module(settings=None, SKILLS="'skills'",
             files_={"skills/demo-send/SKILL.md": "# send\n"})
    d.home = home
    d.source = d.site.root / "moxi_demo" / "skills" / "demo-send"
    d.claude = home / ".claude" / "skills" / "demo-send"
    return d


#: The form that makes a placement a link: a symlink, or a junction on Windows, where a
#: folder is copied by default.
LINK = "link"


def place_demo(pl, *, owner="demo", form=None, source=None):
    source = source or pl.source
    steps = place.plan(owner, [place.Item(source, "claude", "demo-send")], form=form)
    place.apply(steps, say=lambda line: None)
    return pl.home / ".claude" / "skills" / "demo-send"


def placement_rows(rows):
    return {key: row for key, row in rows.items()
            if key[1].startswith("placement") or key[1] == "placements"}


def test_placements_as_placed_are_one_ok_row_per_owner(pl):
    place_demo(pl)
    got = placement_rows(pl.rows())
    assert got == {("demo", "placements"): Row("demo", "placements", "ok",
                                                "1 placement, each as placed")}


def test_a_gone_source_warns_source_missing_and_the_dangling_link_is_left(pl, capsys):
    target = place_demo(pl, form=LINK)
    shutil.rmtree(pl.source)
    ledger = (moxi.paths.core().state_dir() / place.LEDGER).read_bytes()
    row = pl.rows()[("demo", "placement claude demo-send")]
    assert row.state == "warn"
    assert row.detail == f"source missing: {pl.source} (placed at {target})"
    assert row.problem == "The installed demo-send skill no longer has a source"
    assert row.fix_command == "moxi install demo"
    assert ("demo", "placements") not in pl.rows()
    # The doctor only reads: the link still dangles there and the ledger is as it was.
    assert os.path.lexists(target) and not target.exists()
    assert (moxi.paths.core().state_dir() / place.LEDGER).read_bytes() == ledger
    assert cli.main(["doctor", "demo"]) == 0


def test_a_missing_placement_warns(pl):
    target = place_demo(pl, form=LINK)
    target.unlink()
    row = pl.rows()[("demo", "placement claude demo-send")]
    assert (row.state, row.detail) == ("warn", f"{target} is gone")
    assert row.problem == "The installed demo-send skill is missing"
    assert row.fix_command == "moxi install demo"


def test_an_edited_copy_warns_modified_with_the_replace_line(pl):
    target = place_demo(pl, form="copy")
    (target / "SKILL.md").write_text("# mine now\n")
    row = pl.rows()[("demo", "placement claude demo-send")]
    assert row.state == "warn"
    assert row.detail == f"{target} was edited after it was copied"
    displaced = moxi.paths.core().data_dir() / "displaced"
    assert row.problem == "The installed demo-send skill was edited after installation"
    assert row.fix_words == f"Replace this skill, moving the edited copy to {displaced}"
    assert row.fix_command == "moxi install demo --replace"
    assert (target / "SKILL.md").read_text() == "# mine now\n"


def test_a_copy_whose_source_changed_is_stale(pl):
    target = place_demo(pl, form="copy")
    (pl.source / "SKILL.md").write_text("# send v2\n")
    row = pl.rows()[("demo", "placement claude demo-send")]
    assert row.state == "warn"
    assert row.detail == (f"{target} is stale: its source {pl.source} changed after it "
                          "was copied")
    assert row.problem == "The installed demo-send skill is out of date because its source changed"
    assert row.fix_command == "moxi install demo"
    assert (target / "SKILL.md").read_text() == "# send\n"


def test_a_link_pointed_elsewhere_warns_modified(pl, tmp_path):
    target = place_demo(pl, form=LINK)
    need_symlinks()
    target.unlink()
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    target.symlink_to(elsewhere)
    row = pl.rows()[("demo", "placement claude demo-send")]
    assert row.detail == f"{target} no longer points at its source {pl.source}"
    assert row.problem == "The link for demo-send now points somewhere else"
    assert row.fix_command == "moxi install demo --replace"


def test_another_owner_s_placement_has_no_install_fix(pl, tmp_path):
    other = tmp_path / "project" / "skills" / "demo-send"
    other.mkdir(parents=True)
    (other / "SKILL.md").write_text("# project\n")
    place_demo(pl, owner="loadout", source=other)
    shutil.rmtree(other)
    row = pl.rows()[("loadout", "placement claude demo-send")]
    assert row.state == "warn" and row.detail.startswith(f"source missing: {other}")
    assert row.fix is None


def test_a_placement_whose_source_is_outside_its_owner_s_package_has_no_fix(pl, tmp_path):
    other = tmp_path / "elsewhere" / "demo-send"
    other.mkdir(parents=True)
    (other / "SKILL.md").write_text("# x\n")
    target = place_demo(pl, source=other, form=LINK)
    target.unlink()
    assert pl.rows()[("demo", "placement claude demo-send")].fix is None


def test_module_names_restrict_the_placement_rows(pl):
    target = place_demo(pl, form=LINK)
    target.unlink()
    assert ("demo", "placement claude demo-send") in pl.rows("demo")
    assert not placement_rows(pl.rows("moxi"))


def test_a_ledger_that_is_not_json_is_one_fail_row_and_the_rest_run(pl):
    path = moxi.paths.core().state_dir() / place.LEDGER
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{not json")
    got = pl.rows()
    row = got[("moxi", "placements")]
    assert row.state == "fail"
    assert row.detail.startswith(f"{path} does not read as JSON (")
    assert "move it aside" not in row.detail
    assert row.problem == "Moxi cannot manage skills because their placement record has the wrong format"
    assert row.fix_command is None
    assert row.fix_words.startswith(f"Move {path} aside, then run moxi install <module> "
                              "--replace")
    assert "reads as unmarked without its ledger entry" in row.fix
    assert ("moxi", "check placements") not in got
    assert got[("demo", "module")].state == "ok"
    assert path.read_text() == "{not json"
    path.write_text("[]")
    row = pl.rows()[("moxi", "placements")]
    assert (row.state, row.detail) == ("fail", f"{path} is not a JSON object")
    # a ledger that can't be opened at all fails the same way
    path.unlink()
    path.mkdir()
    row = pl.rows()[("moxi", "placements")]
    assert row.state == "fail" and str(path) in row.detail
    assert row.problem == "Moxi could not read the record of where it placed skills"
    assert row.fix_command is None


def test_a_harness_name_with_no_row_and_a_skipped_row_warn_on_moxi(pl, capsys):
    moxi.config.set_value("moxi", "skills.harnesses", ["claude", "opencode"], by="test")
    moxi.config.add_item("moxi", "harnesses", {"name": "Bad Name", "skills": "/x"},
                         by="test")
    got = pl.rows()
    row = got[("moxi", "skills.harnesses opencode")]
    assert row.state == "warn"
    assert row.detail == "skills.harnesses names opencode, which has no row in harnesses"
    assert row.problem == "Moxi cannot place skills for opencode without its agent settings"
    assert row.fix_command == "moxi config set moxi skills.harnesses --remove opencode"
    assert "harnesses --add '{name = \"opencode\"" in row.fix
    skipped = got[("moxi", "harnesses")]
    assert skipped.state == "warn"
    assert skipped.detail.startswith("harnesses row 3 is skipped: its name 'Bad Name'")
    assert skipped.problem == "Moxi skipped a row of the agent settings"
    assert skipped.fix_command is None
    assert str(moxi.config.load("moxi", moxi.config._core_schema()).file) in skipped.fix_words
    assert ("moxi", "harnesses") not in pl.rows("demo")
    assert cli.main(["doctor"]) == 0


def harness_rows(pl):
    return [row for row in _run._harness_rows() if row.name == "harnesses"]


def test_the_harness_table_s_skipped_keys_warn_on_moxi(pl):
    moxi.config.set_value("moxi", "harnesses", [
        {"name": "claude", "skills": "", "agents": "", "own_dir": "/else"},
        {"name": "codex", "programs": ["codex.exe"]},
        {"name": "kilo", "programs": ["kilo"], "tool_marks": "KILO"},
    ], by="test")
    where = moxi.config.load("moxi", moxi.config._core_schema()).file
    rows = harness_rows(pl)
    assert [(row.state, row.detail) for row in rows] == [
        ("warn", "harnesses row 1 (claude): its own_dir is not read, since Claude Code's "
                 "comes with Moxi"),
        ("warn", "harnesses row 2 (codex): its programs is not a list of bare process "
                 "names, so it is not read"),
        ("warn", "harnesses row 3 is skipped: its tool_marks is not a list of variable "
                 "names")]
    assert all(row.problem == "Moxi skipped part of the agent settings" for row in rows)
    assert all(row.fix_command is None for row in rows)
    assert all(row.fix_words == f"Edit or remove that row of harnesses in {where}" for row in rows)


@pytest.mark.parametrize("has_file", [True, False], ids=["file", "no-file"])
def test_a_row_of_yours_with_no_program_and_no_mark_warns(pl, monkeypatch, has_file):
    moxi.config.add_item("moxi", "harnesses", {"name": "mine", "skills": "/x"}, by="test")
    settings = place._core_settings()
    if not has_file:
        settings = moxi.config.Settings(settings.module, None, settings.schema,
                                        settings.values, settings.sources)
        monkeypatch.setattr(place, "_core_settings", lambda env=None: settings)
    [row] = harness_rows(pl)
    assert (row.state, row.detail) == (
        "warn", "harnesses row mine gives no program and no tool mark, so the agent test "
                "never names it")
    assert row.problem == "Moxi has no program name or tool marker to recognize mine"
    if has_file:
        assert row.fix_words == f"Set programs or tool_marks for that agent in {settings.file}"
        assert row.fix_command is None
    else:
        assert row.fix_words == ("Show the Moxi settings to find the agent entry, "
                                 "then give it a program name or tool marker")
        assert row.fix_command == "moxi config moxi"


def test_a_program_in_this_tree_or_a_mark_in_this_start_env_warns(pl, monkeypatch):
    from moxi import _mark
    from moxi.terminal import _walk

    moxi.config.set_value("moxi", "harnesses", [
        {"name": "kilo", "display_name": "Kilo CLI", "programs": ["bash", "kilo"],
         "tool_marks": ["PATH", "KILO_RUN"]},
        {"name": "claude", "programs": ["tmux"]}], by="test")
    asked = []

    def held(programs, view=None, pid=None):
        asked.append(list(programs))
        return ("bash", "tmux")

    monkeypatch.setattr(_walk, "held_programs", held)
    monkeypatch.setattr(_mark, "start_names", frozenset({"PATH", "LANG"}))
    where = moxi.config.load("moxi", moxi.config._core_schema()).file
    rows = harness_rows(pl)
    assert asked == [["tmux", "bash", "kilo"]]
    assert [row.detail for row in rows] == [
        "harnesses row claude: every command run here reads as Claude Code's (program tmux "
        "is in this terminal's process tree)",
        "harnesses row kilo: every command run here reads as Kilo CLI's (program "
        "bash is in this terminal's process tree)",
        "harnesses row kilo: every command run here reads as Kilo CLI's (tool mark "
        "PATH is in this command's environment)"]
    assert [row.problem for row in rows] == [
        "Moxi treats every command in this terminal as coming from Claude Code",
        "Moxi treats every command in this terminal as coming from Kilo CLI",
        "A tool marker makes Moxi treat every command here as coming from Kilo CLI"]
    assert all(row.fix_command is None for row in rows)
    assert rows[1].fix_words == f"If this terminal does not belong to Kilo CLI, edit that row in {where}"


def test_a_shipped_program_or_mark_is_never_judged_for_a_lock_out(pl, monkeypatch):
    from moxi import _mark
    from moxi.terminal import _walk

    monkeypatch.setattr(_walk, "held_programs", lambda programs, **kw: tuple(programs))
    monkeypatch.setattr(_mark, "start_names", frozenset({"CLAUDECODE"}))
    moxi.config.set_value("moxi", "harnesses", [
        {"name": "claude", "programs": ["claude"], "tool_marks": ["CLAUDECODE"]}], by="test")
    assert harness_rows(pl) == []


def test_the_ok_row_lists_the_known_harnesses(pl):
    row = pl.rows()[("moxi", "harness table")]
    assert (row.state, row.detail) == (
        "ok", "harnesses: Claude Code, Codex, Copilot CLI, OpenCode, Grok Build, "
        "Muse Code, Antigravity, Pi")
    moxi.config.set_value("moxi", "harnesses", [
        {"name": "codex", "display_name": "My Codex"},
        {"name": "kilo", "display_name": "Kilo CLI", "programs": ["kilo"]}],
        by="test")
    row = pl.rows()[("moxi", "harness table")]
    assert row.detail == ("harnesses: Claude Code, My Codex, Copilot CLI, OpenCode, Grok Build, "
                          "Muse Code, Antigravity, Pi; yours: Kilo CLI")


def test_the_default_harness_table_gives_no_harness_rows(pl):
    got = pl.rows()
    assert not [key for key in got if key[1].startswith(("harnesses", "skills.harnesses"))]


# -- 10, 11: moxi.doctor entries and DOCTOR --------------------------------------------------------

CHECKS = """\
import time
from moxi.doctor import Row
def rows():
    yield Row("demo", "mine", "ok", "fine")
    yield Row("other", "about other", "warn", "other needs a look")
def raises():
    raise ValueError("bad state")
def slow():
    time.sleep(2)
    return []
def one_row():
    return Row("demo", "x", "ok", "y")
def mixed():
    return [Row("demo", "x", "ok", "y"), "z"]
"""


@pytest.mark.parametrize("target, words", [
    ("raises", "moxi_demo.checks:raises raised ValueError: bad state"),
    ("slow", "moxi_demo.checks:slow did not finish in 0.2 s"),
    ("one_row", "returned Row, not an iterable of moxi.doctor.Row"),
    ("mixed", "returned a str among its rows"),
])
def test_a_doctor_target_that_fails_is_one_fail_row(d, monkeypatch, target, words):
    # Only the case about the bound gets a short one; the others keep the module's own,
    # so a slow machine's start of the target never reads as running past it.
    if target == "slow":
        monkeypatch.setattr(_run, "DOCTOR_SECONDS", 0.2)
    d.module(settings=None, DOCTOR=f"'moxi_demo.checks:{target}'",
             files_={"checks.py": CHECKS})
    row = d.rows("demo")[("demo", "DOCTOR")]
    assert row.state == "fail" and words in row.detail
    fault = {"raises": "stopped with an error", "slow": "did not finish in time"}.get(
        target, "returned a result the doctor cannot use")
    assert row.problem == f"The doctor check for demo {fault}"
    assert row.fix_command is None


CUT_OFF = """\
import threading
import time
from moxi.doctor import Row
go_on, ended = threading.Event(), threading.Event()
def wait():
    go_on.wait(60)
def one_by_one():
    yield Row("demo", "first", "ok", "fine")
    yield Row("demo", "second", "ok", "fine too")
    wait()
    yield Row("demo", "late", "ok", "too late")
    ended.set()
def at_the_end():
    out = [Row("demo", "first", "ok", "fine")]
    wait()
    return out
"""


@pytest.fixture
def cut_off(d, monkeypatch):
    """Install a module whose `DOCTOR` waits past a bound of `seconds`, and give the target's
    own module, whose `go_on` lets it run to its end."""
    held = []

    def install(target: str, seconds: float):
        monkeypatch.setattr(_run, "DOCTOR_SECONDS", seconds)
        d.module(settings=None, DOCTOR=f"'moxi_demo.checks:{target}'",
                 files_={"checks.py": CUT_OFF})
        # Imported here, so that the bound times the check and not a slow machine's import.
        held.append(importlib.import_module("moxi_demo.checks"))
        return held[-1]

    yield install
    for checks in held:
        checks.go_on.set()


def test_a_check_cut_off_after_good_rows_keeps_them_and_still_fails(d, cut_off):
    checks = cut_off("one_by_one", 1)
    rows = d.run("demo")
    assert rows[-3:] == [
        Row("demo", "first", "ok", "fine"),
        Row("demo", "second", "ok", "fine too"),
        Row("demo", "DOCTOR", "fail", "moxi_demo.checks:one_by_one did not finish in 1 s; 2 rows "
            "came in that time, and the rest was not looked at",
            problem="The doctor check for demo did not finish in time")]
    before = list(rows)
    checks.go_on.set()
    assert checks.ended.wait(30)
    assert rows == before


def test_a_row_given_after_the_overrun_is_not_seen_or_counted(d, cut_off, monkeypatch):
    checks = cut_off("one_by_one", 1)
    call = _run._call

    def release_after_overrun(*args, **kwargs):
        result = call(*args, **kwargs)
        assert result == ("overran", None)
        checks.go_on.set()
        assert checks.ended.wait(30)
        return result

    monkeypatch.setattr(_run, "_call", release_after_overrun)
    rows = d.run("demo")
    assert all(row.name != "late" for row in rows)
    assert rows[-3:] == [
        Row("demo", "first", "ok", "fine"),
        Row("demo", "second", "ok", "fine too"),
        Row("demo", "DOCTOR", "fail", "moxi_demo.checks:one_by_one did not finish in 1 s; 2 rows "
            "came in that time, and the rest was not looked at",
            problem="The doctor check for demo did not finish in time")]


def test_a_row_given_after_the_overrun_is_dropped_by_a_clock_that_moves_in_steps(monkeypatch):
    """A clock with steps, as Windows' is, can still read the deadline once the wait for it
    has ended; the wait goes on until the clock is past it, so no late row counts as one
    given in time."""
    step = 0.25
    clock = types.SimpleNamespace(monotonic=lambda: time.monotonic() // step * step)
    monkeypatch.setattr(_run, "time", clock)
    # Two steps exactly: the clock stands on the deadline for a whole step.
    monkeypatch.setattr(_run, "DOCTOR_SECONDS", 2 * step)
    go_on, ended = threading.Event(), threading.Event()
    call = _run._call

    def rows():
        yield Row("demo", "first", "ok", "fine")
        go_on.wait(30)
        yield Row("demo", "late", "ok", "too late")
        ended.set()

    def release_after_overrun(*args, **kwargs):
        result = call(*args, **kwargs)
        go_on.set()
        assert ended.wait(30)
        return result

    monkeypatch.setattr(_run, "_call", release_after_overrun)
    got = _run._rows_of("demo:rows", lambda: rows, "demo", "DOCTOR")
    assert [row.name for row in got] == ["first", "DOCTOR"]
    assert "1 row came in that time" in got[-1].detail


def test_a_check_cut_off_after_good_rows_makes_the_command_fail(cut_off, capsys):
    cut_off("one_by_one", 1)
    assert _run.main(["demo", "--json"]) == 1
    states = {row["name"]: row["state"] for row in json.loads(capsys.readouterr().out)}
    assert (states["first"], states["second"], states["DOCTOR"]) == ("ok", "ok", "fail")


def test_a_check_that_gives_its_rows_only_at_the_end_is_one_fail_row_when_cut_off(d, cut_off):
    cut_off("at_the_end", 0.2)
    assert [r for r in d.run("demo") if r.name in ("first", "DOCTOR")] == [
        Row("demo", "DOCTOR", "fail", "moxi_demo.checks:at_the_end did not finish in 0.2 s; no "
            "row came in that time, so nothing it checks is shown",
            problem="The doctor check for demo did not finish in time")]


def test_the_row_of_a_check_cut_off_counts_one_row_in_the_singular():
    assert _run._came(1) == "; 1 row came in that time, and the rest was not looked at"


def test_doctor_rows_and_entries_keep_their_own_modules(d):
    d.module(settings=None, DOCTOR="'moxi_demo.checks:rows'", files_={"checks.py": CHECKS})
    d.module("other", settings=None)
    entry_points(d.site, "moxi-other", """\
        [moxi.modules]
        other = moxi_other.module
        [moxi.doctor]
        other = moxi_demo.checks:rows
        other.broken = moxi_demo.checks:raises
        """)
    modules.reset()
    run = d.run()
    assert run.count(Row("demo", "mine", "ok", "fine")) == 2
    assert Row("other", "about other", "warn", "other needs a look") in run
    failed = [r for r in run if r.name == "moxi.doctor other.broken"]
    assert failed and failed[0].module == "other" and failed[0].state == "fail"
    assert all(r.module == "other" for r in d.run("other"))


def test_a_check_that_breaks_is_one_fail_row_and_the_rest_still_run(d, monkeypatch):
    d.module(settings=None)

    def _check_home(ctx):
        raise RuntimeError("boom")

    monkeypatch.setattr(_run, "_check_home", _check_home)
    got = d.rows("demo")
    assert got[("moxi", "check home")].state == "fail"
    assert got[("moxi", "check home")].problem == "Moxi could not complete its home check"
    assert got[("moxi", "check home")].fix_command is None
    assert got[("demo", "module")].state == "ok"


# -- 12. costs ---------------------------------------------------------------------------------

def test_the_idle_rate_takes_the_sample_nearest_an_hour_old():
    now = 1_000_000.0
    stamp = _run._stamp
    samples = [{"unit": "demo/relay", "at": stamp(now - 300), "cpu_s": 9.9},
               {"unit": "demo/relay", "at": stamp(now - 3000), "cpu_s": 4.0},
               {"unit": "demo/relay", "at": stamp(now - 7200), "cpu_s": 1.0},
               {"unit": "demo/other", "at": stamp(now - 3600), "cpu_s": 0.0}]
    rate, how = _run.idle_rate(samples, "demo/relay", 10.0, now, None)
    assert rate == pytest.approx(6.0 / 3000) and how == "over the last 50 min"


def test_the_idle_rate_falls_back_to_uptime_after_a_restart_or_without_samples():
    now = 1_000_000.0
    old = [{"unit": "demo/relay", "at": _run._stamp(now - 3600), "cpu_s": 50.0}]
    # The daemon started after the sample: the sample is another run's.
    rate, how = _run.idle_rate(old, "demo/relay", 2.0, now, now - 1000)
    assert rate == pytest.approx(2.0 / 1000) and how.startswith("since it started")
    assert _run.idle_rate([], "demo/relay", 2.0, now, None) == (None, "not measured")
    legacy = [{"unit": "demo/relay", "at": _run._stamp(now - 3600),
               "cpu_seconds": 1.0}]
    assert _run.idle_rate(legacy, "demo/relay", 2.0, now, None) == (None, "not measured")


def test_the_cgroup_read(tmp_path, monkeypatch):
    proc, cgroup = tmp_path / "proc", tmp_path / "cgroup"
    (proc / "77" / "fd").mkdir(parents=True)
    (proc / "78" / "fd").mkdir(parents=True)
    for n in range(3):
        (proc / "77" / "fd" / str(n)).write_text("")
    (proc / "78" / "fd" / "0").write_text("")
    (proc / "77" / "cgroup").write_text(
        "0::/user.slice/app.slice/moxi-demo-relay.service\n")
    group = cgroup / "user.slice" / "app.slice" / "moxi-demo-relay.service"
    group.mkdir(parents=True)
    (group / "cpu.stat").write_text("usage_usec 2500000\nuser_usec 2000000\n")
    (group / "memory.current").write_text("1048576\n")
    (group / "memory.swap.current").write_text("4096\n")
    (group / "cgroup.procs").write_text("77\n78\n")
    monkeypatch.setattr(_run, "_PROC", proc)
    monkeypatch.setattr(_run, "_CGROUP", cgroup)
    got = _run.cgroup_measure(77)
    assert (got.cpu, got.memory, got.fds) == (2.5, 1048576 + 4096, 4)
    assert _run.cgroup_measure(99) is None


def test_the_process_read_counts_a_real_child():
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        got = _run.process_measure(child.pid)
        opened = got.handles if _run._WINDOWS else got.fds
        assert got.memory > 0 and opened >= 0 and got.cpu >= 0
        assert (got.fds is None, got.handles is None) == (_run._WINDOWS, not _run._WINDOWS)
        assert got.started == pytest.approx(time.time(), abs=60)
    finally:
        child.kill()
        child.wait()
    assert isinstance(_run.process_measure(child.pid), str)


@pytest.mark.skipif(sys.platform == "win32", reason="a zombie is POSIX")
def test_the_process_read_does_not_measure_an_ended_child_still_listed():
    import psutil

    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        child.kill()  # not reaped: psutil still lists it, as a zombie
        wait_for(lambda: psutil.Process(child.pid).status() == psutil.STATUS_ZOMBIE,
                 PROC_WAIT_S, what="the killed child to be a zombie")
        assert _run.process_measure(child.pid) == f"process {child.pid}: has ended"
    finally:
        child.wait(PROC_WAIT_S)


def test_costs_rows_against_budgets_and_the_samples_kept(d, monkeypatch):
    d.installed(DAEMONS=DAEMON, BUDGETS="{'idle_cpu': 0.01, 'rss': '1M', 'fds': 64}")
    monkeypatch.setattr(_run, "floor_ms", lambda: 12.5)
    monkeypatch.setattr(_run, "measure",
                        lambda state: _run.Measure(18.0, 2 * 1024 * 1024, 10,
                                                   time.time() - 3600))
    got = d.rows("demo", "moxi", costs=True)
    assert got[("moxi", "floor")].detail == "python -I -c pass starts in 12.5 ms (median of 5)"
    cpu = got[("demo", "cost idle_cpu")]
    assert cpu.state == "ok" and cpu.detail.startswith("0.50% of one core, since it started")
    rss = got[("demo", "cost rss")]
    assert rss.state == "warn" and "over its budget 1M" in rss.detail
    assert rss.problem == "The demo services exceed their budget for memory and swap"
    assert rss.fix_command is None
    assert got[("demo", "cost fds")].state == "ok"
    samples = files.read_records(moxi.paths.core().state_dir() / "costs.jsonl")
    assert [(s["unit"], s["cpu_s"]) for s in samples] == [("demo/relay", 18.0)]
    # Without --costs nothing is measured or kept.
    assert not any(name.startswith("cost") for _, name in d.rows("demo"))


class _FakeProcess:
    """A psutil process as `process_measure` reads it, with one child: each has 50 open
    fds, or 116 open handles where psutil counts handles."""

    def __init__(self, pid):
        self.pid = pid

    def children(self, *, recursive):
        return [_FakeProcess(self.pid + 1)] if self.pid == 50 else []

    def create_time(self):
        return 1000.0

    def oneshot(self):
        import contextlib

        return contextlib.nullcontext()

    def cpu_times(self):
        return types.SimpleNamespace(user=1.0, system=0.5)

    def memory_info(self):
        return types.SimpleNamespace(rss=1024)

    def memory_full_info(self):
        return types.SimpleNamespace(swap=0)

    def num_fds(self):
        return 50

    def num_handles(self):
        return 116


@pytest.mark.parametrize(("windows", "fds", "handles"), [(True, None, 232), (False, 100, None)])
def test_a_windows_measure_has_handles_and_no_fds(monkeypatch, windows, fds, handles):
    import psutil

    monkeypatch.setattr(psutil, "Process", _FakeProcess)
    monkeypatch.setattr(moxi.proc, "alive", lambda proc: True)
    monkeypatch.setattr(_run, "_WINDOWS", windows)
    got = _run.process_measure(50)
    assert (got.fds, got.handles) == (fds, handles)
    assert (got.cpu, got.memory, got.started) == (3.0, 2048, 1000.0)


def _costs_with(d, monkeypatch, got):
    d.installed(DAEMONS=DAEMON, BUDGETS="{'fds': 64}")
    monkeypatch.setattr(_run, "floor_ms", lambda: 12.5)
    monkeypatch.setattr(_run, "measure", lambda state: got)
    return d.rows("demo", costs=True)


def test_open_handles_far_over_the_fds_budget_read_as_handles_and_never_warn(d, monkeypatch):
    got = _costs_with(d, monkeypatch, _run.Measure(1.0, 1024, None, time.time() - 3600,
                                                   handles=232))
    handles = got[("demo", "cost handles")]
    assert (handles.state, handles.detail) == ("ok", "232 open handles")
    assert ("demo", "cost fds") not in got
    assert [row.name for row in got.values() if "fds" in row.detail] == []


def test_open_fds_over_the_fds_budget_still_warn(d, monkeypatch):
    got = _costs_with(d, monkeypatch, _run.Measure(1.0, 1024, 232, time.time() - 3600))
    fds = got[("demo", "cost fds")]
    assert (fds.state, fds.detail) == ("warn", "232 open files, over its budget 64")
    assert fds.problem == "The demo services exceed their budget for open files"
    assert fds.fix_command is None
    assert ("demo", "cost handles") not in got


def test_floor_ms_is_measured_once(monkeypatch):
    monkeypatch.setattr(_run, "_floor", [])
    calls = []
    real = subprocess.run

    def counted(*a, **k):
        calls.append(a[0])
        return real(*a, **k)

    monkeypatch.setattr(subprocess, "run", counted)
    first = doctor.floor_ms()
    assert first > 0 and doctor.floor_ms() == first
    assert len(calls) == 5 and all(c[1:] == ["-I", "-c", "pass"] for c in calls)


def test_importing_moxi_doctor_does_not_import_the_runner():
    code = "import sys, moxi.doctor; print('moxi.doctor._run' in sys.modules)"
    out = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True,
                         check=True).stdout.strip()
    assert out == "False"


def test_a_supervisor_read_that_raises_is_a_fail_row_per_module(d, monkeypatch):
    d.installed(DAEMONS=DAEMON)

    def refused(*a, **k):
        raise RuntimeError("the bus is gone")

    monkeypatch.setattr(units, "status", refused)
    got = d.rows("demo")
    row = got[("demo", "units")]
    assert row.state == "fail" and "RuntimeError: the bus is gone" in row.detail
    assert row.problem == "Moxi could not read the system's service status for demo"
    assert row.fix_command is None
    assert got[("demo", "daemon relay")] == Row("demo", "daemon relay", "ok", "up to date")


def test_the_install_fix_follows_the_placer_s_own_package_test(pl, tmp_path):
    """A project folder named like the owner's package is not its package, so no
    `moxi install` fix; a source where an older install of the package lay is."""
    project = tmp_path / "proj" / "moxi_demo" / "skills" / "demo-send"
    project.mkdir(parents=True)
    (project / "SKILL.md").write_text("# project\n")
    target = place_demo(pl, source=project, form=LINK)
    target.unlink()
    assert pl.rows()[("demo", "placement claude demo-send")].fix is None
    place.remove("demo", say=lambda line: None)
    old = (tmp_path / "old" / "lib" / "python3.11" / "site-packages" / "moxi_demo"
           / "skills" / "demo-send")
    old.mkdir(parents=True)
    (old / "SKILL.md").write_text("# send\n")
    place_demo(pl, source=old)
    shutil.rmtree(old)
    row = pl.rows()[("demo", "placement claude demo-send")]
    assert row.detail.startswith(f"source missing: {old}")
    assert row.problem == "The installed demo-send skill no longer has a source"
    assert row.fix_command == "moxi install demo"


# -- the memory cap rows ------------------------------------------------------------------------

def memory_rows(rows) -> dict[str, Row]:
    return {row.name: row for row in rows if row.name.startswith("memory cap")}


def test_the_memory_cap_row_names_the_backend_and_that_every_cap_ships_off():
    from moxi.doctor import _run

    rows = memory_rows(_run.run(["moxi"]))
    row = rows["memory cap"]
    assert (row.module, row.state) == ("moxi", "ok")
    assert "required off; caps on: none" in row.detail
    assert row.detail.split()[0] in ("scope", "job", "watch")


def test_a_memory_cap_figure_below_zero_fails_its_row():
    from moxi.doctor import _run

    moxi.config.set_value("moxi", "memory_cap.tests_max_mib", -5, by="test")
    row = memory_rows(_run.run(["moxi"]))["memory cap"]
    assert row.state == "fail"
    assert "below 0" in row.detail and row.fix == "set it to 0 or more MiB"
    assert row.problem == "Moxi could not use its memory cap settings"
    assert row.fix_command is None


def test_required_on_a_machine_with_no_job_scope_backend_warns():
    from moxi import _cap

    moxi.config.set_value("moxi", "memory_cap.required", value=True, by="test")
    rows = _cap.doctor_rows(system=_cap.System(env={}, platform="darwin"))
    assert [row.name for row in rows] == ["memory cap"]
    assert rows[0].state == "warn"
    assert "no job-scope backend" in rows[0].detail
    assert "every queue job, session and pane start is refused" in rows[0].detail
    assert rows[0].problem == (
        "The required memory cap is unavailable, so jobs, sessions and panes cannot start")
    assert rows[0].fix_command is None


def scope_host(tmp_path, units: dict[str, str]):
    """A host with a delegating user manager whose `moxi-*.scope` units are `units`
    (name: description), each active."""
    from moxi import _cap

    root = tmp_path / "cgroup"
    manager = root / "user.slice/user-1000.slice/user@1000.service"
    manager.mkdir(parents=True)
    (manager / "cgroup.subtree_control").write_text("memory\n")
    (manager / "memory.stat").write_text("anon 1\nshmem 1\nkernel 1\nslab_reclaimable 1\n")
    acts = []

    def output(argv):
        if argv == ["systemd-run", "--version"]:
            return 0, "systemd 259\n"
        args = argv[2:]
        if "--property=Version" in args:
            return 0, "259\n"
        if args[:2] == ["show", "--property=ControlGroup"]:
            return 0, "/user.slice/user-1000.slice/user@1000.service\n"
        if args[0] == "list-units":
            return 0, "".join(f"{name} loaded active running x\n" for name in units)
        if args[0] == "show" and "--property=MemoryMax,ControlGroup" in args:
            return 0, f"MemoryMax={12608 << 20}\nControlGroup=\n"
        if args[0] == "show":
            return 0, "\n\n".join(f"Id={name}\nDescription={words}\nControlGroup=\n"
                                  f"ActiveState=active" for name, words in units.items()
                                  if name in args) + "\n"
        acts.append(args)
        return 0, ""

    return _cap.System(env={}, platform="linux", output=output, which=lambda name: name,
                       cgroup_root=root), acts


def test_on_the_scope_backend_the_doctor_shows_the_group_and_lists_an_orphan(tmp_path):
    from moxi import _cap

    moxi.config.set_value("moxi", "memory_cap.tests_max_mib", 12608, by="test")
    system, acts = scope_host(tmp_path, {"moxi-test-aaaaaaaaaaaa.scope":
                                         "moxi cap; waiter 4194305:1"})
    rows = {row.name: row for row in _cap.doctor_rows(system=system)}
    assert rows["memory cap"].detail.startswith("scope (")
    assert "caps on: memory_cap.tests_max_mib" in rows["memory cap"].detail
    group = rows["memory cap tests group"]
    assert group.state == "ok"
    assert "memory_cap.tests_max_mib 12608 MiB, the slice reads 12608 MiB" in group.detail
    orphan = rows["memory cap scopes"]
    assert orphan.state == "warn"
    assert orphan.problem == "Moxi found leftover process groups whose starting process has ended"
    assert orphan.fix_words == "Stop the leftover processes"
    assert orphan.fix_command == "moxi doctor --fix"
    assert orphan.fix == "Stop the leftover processes. Run: moxi doctor --fix"
    assert "moxi-test-aaaaaaaaaaaa.scope (waiter 4194305:1)" in orphan.detail
    assert acts == []
    fixed = {row.name: row for row in _cap.doctor_rows(system=system, fix=True)}
    assert fixed["memory cap scopes"].state == "ok"
    assert fixed["memory cap scopes"].detail.startswith("ended 1: moxi-test-aaaaaaaaaaaa")
    assert ["stop", "moxi-test-aaaaaaaaaaaa.scope"] in acts


def test_doctor_fix_reaches_the_memory_cap_rows(monkeypatch, capsys):
    from moxi import _cap
    from moxi.doctor import _run

    seen = []
    monkeypatch.setattr(_cap, "doctor_rows", lambda *, fix: seen.append(fix) or [])
    assert _run.main(["moxi", "--fix"]) in (0, 1)
    assert _run.main(["moxi"]) in (0, 1)
    assert seen == [True, False]
    with pytest.raises(SystemExit):
        _run.main(["--clear", "moxi", "key", "--fix"])
