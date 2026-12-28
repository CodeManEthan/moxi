from __future__ import annotations

import io
import json
import os
import shutil
import signal
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

import moxi_turns
from fake_harness import FakeHarness
from moxi import code as core_code
from moxi import modules
from moxi import terminal
from moxi.config import ConfigError
from moxi_dev.testing import PROC_WAIT_S
from moxi_turns import claude_endpoint
from moxi_turns import code as turns_code
from moxi_turns import doctor, listeners, module
from moxi_turns import endpoint as endpoint_mod
from moxi_turns import endpoint as turns_endpoint
from moxi_turns import old_code as turns_old_code
from moxi_turns import pi_endpoint
from moxi_turns.endpoint import OLD_CODE_FLOOR_ROW

#: A plugin copy's file name with a space and a letter outside ASCII in it.
ODD_NAME = "plugin copé.ts"


class Reading:
    def __init__(self, harness, env, *, plugin_file=None):
        self.harness = harness
        self.plugin_file = plugin_file
        self.was_closed = False

    def look(self):
        return {"state": "current", "packages": [], "since": None, "why": None}

    def close(self):
        self.was_closed = True


@pytest.mark.parametrize("route", [
    "claude endpoint",
    "claude host",
    "codex host",
    "opencode host",
    "pi endpoint",
    "ACP host",
])
def test_each_long_lived_process_reports_its_code(route, make_endpoint, monkeypatch):
    made = []

    def reading(*args, **kwargs):
        found = Reading(*args, **kwargs)
        made.append(found)
        return found

    monkeypatch.setattr(turns_code, "Held", reading)
    harness = FakeHarness()
    harness.name = route.split()[0].lower() if route != "ACP host" else "sample"
    endpoint, _ = make_endpoint(harness)

    assert endpoint.session()["code"] == {
        "state": "current", "packages": [], "since": None, "why": None,
        "asked": [], "asks": False}
    endpoint.stop("test")
    assert made[0].was_closed


def test_with_no_plugin_file_named_the_placed_copy_is_part_of_the_reading(
        tmp_path, monkeypatch):
    monkeypatch.setattr(core_code, "SETTLE_S", 0.0)
    monkeypatch.setattr(turns_code, "LOOK_EVERY_S", 0.0)
    # Only the placed copy is read. The installed packages stay out: a RECORD the test
    # run's own sync wrote moments before this process started reads as an update.
    monkeypatch.setattr(core_code, "_all_distributions", lambda: [])
    config = tmp_path / "config home"
    env = {"XDG_CONFIG_HOME": str(config)}
    plugin = turns_code._plugin_file("opencode", env)
    assert plugin.is_relative_to(config)
    plugin.parent.mkdir(parents=True)
    plugin.write_text("first\n")
    held = turns_code.Held("opencode", env)
    try:
        assert held.look()["state"] == "current"
        plugin.write_text("second\n")
        held.look()
        comparison = held.core._comparison
        if comparison is not None:
            comparison.join(10)
            assert not comparison.is_alive()
        answer = held.look()
        assert (answer["state"], answer["packages"], answer["why"]) == (
            "old", ["turns"], None)
    finally:
        held.close()


def _wait_compared(held):
    """Look once, then wait for the comparison that look started, if any."""
    held.look()
    comparison = held.core._comparison
    if comparison is not None:
        comparison.join(10)
        assert not comparison.is_alive()


@pytest.fixture
def placed_only(monkeypatch):
    """Readings that see only the plugin copies, at once: a RECORD the test run's own sync
    wrote moments before this process started would read as an update."""
    monkeypatch.setattr(core_code, "SETTLE_S", 0.0)
    monkeypatch.setattr(turns_code, "LOOK_EVERY_S", 0.0)
    monkeypatch.setattr(core_code, "_all_distributions", lambda: [])


def test_a_named_plugin_file_is_part_of_the_reading(tmp_path, placed_only):
    plugin = tmp_path / "a dir é" / ODD_NAME
    plugin.parent.mkdir()
    plugin.write_text("first\n", "utf-8")
    held = turns_code.Held("pi", {"XDG_CONFIG_HOME": str(tmp_path / "config")},
                           plugin_file=str(plugin))
    try:
        assert held.look()["state"] == "current"
        plugin.write_text("second\n", "utf-8")
        _wait_compared(held)
        answer = held.look()
        assert (answer["state"], answer["packages"], answer["why"]) == (
            "old", ["turns"], None)
    finally:
        held.close()


def test_a_named_plugin_file_wins_over_the_placed_copy(tmp_path, placed_only):
    env = {"XDG_CONFIG_HOME": str(tmp_path / "config home")}
    placed = turns_code._plugin_file("opencode", env)
    placed.parent.mkdir(parents=True)
    placed.write_text("first\n")
    named = tmp_path / ODD_NAME
    named.write_text("first\n", "utf-8")
    held = turns_code.Held("opencode", env, plugin_file=named)
    try:
        assert held.look()["state"] == "current"
        placed.write_text("second\n")
        _wait_compared(held)
        assert held.look()["state"] == "current"
    finally:
        held.close()


@pytest.mark.parametrize("kind", ["missing", "a folder"])
def test_a_named_plugin_file_that_cannot_be_read_stops_nothing(tmp_path, placed_only, kind):
    named = tmp_path / ODD_NAME
    if kind == "a folder":
        named.mkdir()
    held = turns_code.Held("claude", {}, plugin_file=named)
    try:
        assert held.look()["state"] in ("current", "unknown")
    finally:
        held.close()


@pytest.mark.parametrize("named", [True, False])
def test_an_endpoint_hands_its_plugin_file_to_its_reading(tmp_path, turns_env, monkeypatch,
                                                          named):
    made = []

    def reading(*args, **kwargs):
        made.append(Reading(*args, **kwargs))
        return made[-1]

    monkeypatch.setattr(turns_code, "Held", reading)
    plugin = tmp_path / ODD_NAME if named else None
    ep = turns_endpoint.Endpoint(FakeHarness(), registry=listeners.Registry(),
                                 session_id="s-1", plugin_file=plugin).open()
    try:
        assert [(r.harness, r.plugin_file) for r in made] == [("fake", plugin)]
    finally:
        ep.stop("test")
        assert ep.wait_closed(10)
    assert made[0].was_closed


@pytest.fixture
def made_endpoints(monkeypatch):
    """Each `Endpoint` an entry point makes, by its arguments; it refuses to start, so the
    entry point ends there. The process's own streams and signals stay as they were."""
    made = []

    def endpoint(harness, **kwargs):
        made.append((harness.name, kwargs))
        raise ConfigError(None, "test", "this test stops here", "none")

    monkeypatch.setattr(turns_endpoint, "Endpoint", endpoint)
    monkeypatch.setattr(os, "dup", lambda fd: fd)
    monkeypatch.setattr(os, "dup2", lambda fd, fd2: None)
    monkeypatch.setattr(os, "fdopen", lambda *a, **kw: io.BytesIO())
    monkeypatch.setattr(sys, "stdout", sys.stdout)
    monkeypatch.setattr(signal, "signal", lambda *a: None)
    monkeypatch.setattr("logging.basicConfig", lambda **kw: None)
    return made


@pytest.mark.parametrize("named", [True, False])
def test_the_endpoint_command_passes_its_plugin_file_on(tmp_path, made_endpoints, named):
    plugin = str(tmp_path / ODD_NAME)
    extra = ["--plugin-file", plugin] if named else []
    assert claude_endpoint.main(extra) == 2
    assert made_endpoints == [("claude", {"plugin_file": plugin if named else None})]


@pytest.mark.parametrize("named", [True, False])
def test_the_pi_endpoint_passes_its_plugin_file_on(tmp_path, made_endpoints, monkeypatch,
                                                    named):
    plugin = str(tmp_path / ODD_NAME)
    extra = ["--plugin-file", plugin] if named else []
    ran = []
    real_run = pi_endpoint.run

    def run(**kwargs):
        ran.append(kwargs)
        return real_run(**kwargs)

    monkeypatch.setattr(pi_endpoint, "run", run)
    assert claude_endpoint.main(["--harness", "pi", *extra, "--headless"]) == 2
    expected = plugin if named else None
    assert ran == [{"headless": True, "plugin_file": expected}]
    assert made_endpoints == [("pi", {"plugin_file": expected})]


@pytest.mark.parametrize(("harness", "fix"), [
    ("claude", "resume it in Claude Code"),
    ("codex", "start or resume it"),
    ("opencode", "start or resume it"),
    ("pi", "start or resume it"),
    ("sample", "where it was started"),
])
def test_doctor_words_an_old_endpoint_and_how_to_restart_it(monkeypatch, harness, fix):
    monkeypatch.setattr(doctor.times, "moment", lambda at: "2:57 PM")
    value = {"state": "old", "packages": ["launcher", "usage"],
             "since": 100.0, "why": None}
    words = doctor._code_warning(value, {}, None)
    assert words == ("runs Moxi from before the update at 2:57 PM "
                     "(launcher and usage changed)")
    value["asked"] = []
    assert doctor._code_warning(value, {}, None) == words
    assert fix in doctor._restart_words(harness)


def test_doctor_words_an_unknown_reading_and_an_endpoint_from_before_the_feature(
        monkeypatch):
    unknown = {"state": "unknown", "packages": [], "since": None,
               "why": "the RECORD cannot be read"}
    assert doctor._code_warning(unknown, {}, None) is None
    assert doctor._code_detail(unknown) == (
        "whether its held Moxi code is current is not known: the RECORD cannot be read")
    monkeypatch.setattr(doctor.times, "moment", lambda at: "3:00 PM")
    assert doctor._code_warning(None, {"started": 100.0}, 200.0) == (
        "started before the last update at 3:00 PM; which parts changed is not known")
    assert doctor._code_warning(None, {"started": 300.0}, 200.0) is None


@pytest.mark.parametrize(("code_state", "trouble", "sentence"), [
    ("old", None, "A live session still runs from before the last Moxi update"),
    ("old", "plugin is not answering",
     "A live session runs from before the last Moxi update and reports another problem"),
    ("current", "plugin is not answering", "A live session reports a problem"),
    (None, None, "A live session still runs from before the last Moxi update"),
], ids=["old", "both", "trouble", "started before the update"])
def test_a_live_endpoint_row_says_what_went_wrong(monkeypatch, code_state, trouble, sentence):
    info = {"endpoint_version": "0.2.12", "mod_version": "0.1.0",
            "started": 100.0, "trouble": trouble}
    if code_state is not None:
        info["code"] = {"state": code_state, "packages": ["turns"], "since": 200.0}
    session = SimpleNamespace(info=info, session_id="s-1", capabilities=frozenset(),
                              harness="claude", pid=41, dir=Path("/made/up/claude"))
    monkeypatch.setattr(doctor.client, "sessions", lambda: [session])
    monkeypatch.setattr(doctor.client, "runtime_dir", lambda: Path("/made/up"))
    monkeypatch.setattr(doctor, "_acp_agent_records", lambda: [])
    monkeypatch.setattr(doctor, "_acp_rows", lambda settings, records: ())
    monkeypatch.setattr(doctor, "_orphaned_acp_rows", lambda records, live: ())
    monkeypatch.setattr(doctor.protocol, "v1_endpoint_dirs", lambda root: ())
    monkeypatch.setattr(turns_code, "newest_record_mtime", lambda: 200.0)
    monkeypatch.setattr(doctor.times, "moment", lambda at: "2:57 PM")

    rows = list(doctor._endpoint_rows())
    row = next(row for row in rows if row.name == "endpoint claude pid 41")
    assert row.state == "warn"
    assert row.problem == sentence
    if trouble:
        assert trouble in row.detail
    if code_state == "old":
        assert "runs Moxi from before the update" in row.detail
    elif code_state is None:
        assert "which parts changed is not known" in row.detail
    if code_state == "current":
        assert row.fix_words is None
    else:
        assert row.fix_words == "Exit the session, then resume it in Claude Code"
    assert row.fix_command is None


def test_an_unknown_code_reading_keeps_the_endpoint_row_healthy(monkeypatch):
    info = {"endpoint_version": "0.2.12", "mod_version": "0.1.0",
            "started": 100.0, "code": {
                "state": "unknown", "packages": [], "since": None,
                "why": "this Moxi core has no held-code reader", "asked": []}}
    session = SimpleNamespace(info=info, session_id="s-1", capabilities=frozenset(),
                              harness="claude", pid=41, dir=Path("/made/up/claude"))
    monkeypatch.setattr(doctor.client, "sessions", lambda: [session])
    monkeypatch.setattr(doctor.client, "runtime_dir", lambda: Path("/made/up"))
    monkeypatch.setattr(doctor, "_acp_agent_records", lambda: [])
    monkeypatch.setattr(doctor, "_acp_rows", lambda settings, records: ())
    monkeypatch.setattr(doctor, "_orphaned_acp_rows", lambda records, live: ())
    monkeypatch.setattr(doctor.protocol, "v1_endpoint_dirs", lambda root: ())
    monkeypatch.setattr(turns_code, "newest_record_mtime", lambda: 200.0)

    row = next(row for row in doctor._endpoint_rows()
               if row.name == "endpoint claude pid 41")
    assert row.state == "ok" and "not known" in row.detail and row.fix is None


#: The old-code line a test's launch stamps.
OLD_LINE = "Finish what you are doing, write your handoff, then restart."


class OldReading:
    """A held-code reading the test turns old by setting `STATE["value"]`."""

    STATE = {"value": "current"}

    def __init__(self, harness, env, *, plugin_file=None):
        pass

    def look(self):
        old = self.STATE["value"] == "old"
        return {"state": self.STATE["value"], "packages": ["turns"] if old else [],
                "since": 100.0 if old else None, "why": None}

    def close(self):
        pass


@pytest.fixture
def old_launch(monkeypatch):
    """A launch stamped with `OLD_LINE`, no agent harness above it, its code read old."""
    OldReading.STATE["value"] = "old"
    monkeypatch.setattr(turns_code, "Held", OldReading)
    monkeypatch.setattr(turns_old_code, "harness_above", lambda pid, env, view=None: None)
    monkeypatch.setenv(turns_old_code.OLD_CODE_LINE_ENV, OLD_LINE)
    return OldReading.STATE


def test_the_old_code_line_is_a_per_launch_stamp_at_interface_10():
    assert moxi_turns.OLD_CODE_LINE_ENV == "MOXI_TURNS_OLD_CODE_LINE"
    assert moxi_turns.OLD_CODE_LINE_ENV in module.INTERNAL_ENV
    assert moxi_turns.OLD_CODE_LINE_ENV in module.SESSION_ENV
    assert 10 in module.INTERFACES
    modules.reset()
    found = modules.load("turns", interface=10)
    assert found.state == modules.PRESENT, found.reason
    assert found.api.OLD_CODE_LINE_ENV == moxi_turns.OLD_CODE_LINE_ENV
    assert moxi_turns.OLD_CODE_LINE_ENV in found.session_env


@pytest.mark.parametrize("value", [None, ""])
def test_with_no_line_stamped_nothing_is_ever_asked(make_endpoint, monkeypatch, value):
    OldReading.STATE["value"] = "old"
    monkeypatch.setattr(turns_code, "Held", OldReading)
    if value is None:
        monkeypatch.delenv(turns_old_code.OLD_CODE_LINE_ENV, raising=False)
    else:
        monkeypatch.setenv(turns_old_code.OLD_CODE_LINE_ENV, value)
    endpoint, _ = make_endpoint()
    assert endpoint.after_tool("Read") is None
    assert endpoint.prompt("hi", "composer") is None
    assert OLD_CODE_FLOOR_ROW not in endpoint.gate_floors()
    code = endpoint.session()["code"]
    assert (code["asks"], code["asked"]) == (False, [])


def test_a_prompt_answered_with_no_loan_gives_the_line_when_it_returns_in_time(
        make_endpoint, old_launch):
    """Pi's endpoint and the Codex, headless Claude and ACP hosts call `prompt` with no
    loan: the line counts as given once the answer returns inside the wait. A caller
    that does not pass the answer on (an ACP stop reason) takes none."""
    endpoint, _ = make_endpoint()
    assert OLD_CODE_FLOOR_ROW in endpoint.gate_floors()
    assert endpoint.session()["code"]["asks"] is True
    assert endpoint.prompt("held on", "stop", opens=False, passed_on=False) is None
    assert endpoint.session()["code"]["asked"] == []
    context, later = endpoint.prompt("hi", "composer", hold_later=True)
    assert (context, later) == (OLD_LINE, None)
    assert len(endpoint.session()["code"]["asked"]) == 1
    assert OLD_CODE_FLOOR_ROW not in endpoint.gate_floors()
    assert endpoint.prompt("again", "composer") is None


def test_a_late_no_loan_prompt_answer_leaves_the_line_owed(make_endpoint, old_launch,
                                                          monkeypatch):
    endpoint, _ = make_endpoint()
    margin = endpoint_mod.RUNNER_ASK_MARGIN_S
    monkeypatch.setattr(endpoint_mod, "RUNNER_ASK_MARGIN_S", -endpoint.prompt_wait_s - 1.0)
    assert endpoint.prompt("hi", "composer") is None
    monkeypatch.setattr(endpoint_mod, "RUNNER_ASK_MARGIN_S", margin)
    assert endpoint.session()["code"]["asked"] == []
    assert endpoint.after_tool("Read") == OLD_LINE


def test_a_session_that_is_not_old_owes_no_line(make_endpoint, old_launch):
    old_launch["value"] = "current"
    endpoint, _ = make_endpoint()
    assert endpoint.after_tool("Read") is None
    assert OLD_CODE_FLOOR_ROW not in endpoint.gate_floors()
    assert endpoint.session()["code"]["asks"] is True


@pytest.fixture
def walks(monkeypatch):
    """The core's agent test, answering `found["harness"]` (or raising it), with each run
    it was asked about kept in `found["runs"]`."""
    found = {"harness": None, "runs": []}

    def agent(view=None, run=None):
        found["runs"].append(run)
        if isinstance(found["harness"], BaseException):
            raise found["harness"]
        return found["harness"]

    monkeypatch.setattr(terminal, "agent", agent)
    return found


@pytest.mark.parametrize("above", ["claude", "codex", "opencode"])
def test_a_harness_above_the_sessions_own_drops_the_line(walks, above):
    walks["harness"] = above
    env = {turns_old_code.OLD_CODE_LINE_ENV: OLD_LINE}
    assert turns_old_code.read_line(env, 4321) is None


def test_the_walk_starts_at_the_sessions_own_harness_not_at_the_turns_process(walks):
    """A Claude or Pi endpoint's own harness is its parent: the walk starts there and
    reads only what is above it, so that harness drops nothing."""
    env = {turns_old_code.OLD_CODE_LINE_ENV: OLD_LINE,
           terminal.TEST_RUN_PID_ENV: "77"}
    assert turns_old_code.read_line(env, 4321) == OLD_LINE
    [run] = walks["runs"]
    assert (run.pid, run.tool_marks, run.started_by) == (4321, (), None)
    assert run.pid != os.getpid() and run.test_run_pid == "77"


def test_a_process_tree_that_cant_be_read_drops_nothing(walks):
    env = {turns_old_code.OLD_CODE_LINE_ENV: OLD_LINE}
    walks["harness"] = OSError("the walk has no process reader here")
    assert turns_old_code.read_line(env, 4321) == OLD_LINE
    walks["harness"] = RuntimeError("a read failed")
    assert turns_old_code.read_line(env, 4321) == OLD_LINE


def test_the_walk_is_asked_only_with_a_line_stamped(walks):
    assert turns_old_code.read_line({}, 4321) is None
    assert turns_old_code.read_line({turns_old_code.OLD_CODE_LINE_ENV: ""}, 4321) is None
    assert walks["runs"] == []


def test_an_endpoint_looks_above_its_harness_once_as_it_starts(make_endpoint,
                                                               monkeypatch):
    OldReading.STATE["value"] = "old"
    monkeypatch.setattr(turns_code, "Held", OldReading)
    monkeypatch.setenv(turns_old_code.OLD_CODE_LINE_ENV, OLD_LINE)
    looked = []

    def above(pid, env, view=None):
        looked.append(pid)
        return "claude"

    monkeypatch.setattr(turns_old_code, "harness_above", above)
    harness = FakeHarness(pid=4321)
    endpoint, _ = make_endpoint(harness)
    assert looked == [4321]
    assert endpoint.session()["code"]["asks"] is False
    assert endpoint.after_tool("Read") is None
    assert looked == [4321]


def test_the_line_is_owed_twice_at_most_by_the_clock_given():
    clock = [50.0]
    line = turns_old_code.Line(OLD_LINE, clock=lambda: clock[0])
    assert not line.owed()
    line.saw({"state": "old"})
    line.saw({"state": "current"})
    assert line.owed() and line.take() == OLD_LINE and not line.owed()
    line.back()
    assert line.take() == OLD_LINE
    line.given()
    assert line.asked == [50.0] and not line.owed()
    clock[0] += turns_old_code.SECOND_AFTER_S
    assert line.take() == OLD_LINE
    line.given()
    clock[0] += 100 * turns_old_code.SECOND_AFTER_S
    assert not line.owed() and line.take() is None
    assert line.asked == [50.0, 50.0 + turns_old_code.SECOND_AFTER_S]


@pytest.mark.parametrize(("code", "words"), [
    ({"asks": True, "asked": []}, "it will be asked when it next runs"),
    ({"asks": True, "asked": [300.0]}, "asked at 3:00 PM to restart at its next pause"),
    ({"asks": True, "asked": [300.0, 7500.0]},
     "asked twice, the last at 5:00 PM, and still running: restart it when it suits you"),
    ({"asks": False, "asked": []}, None),
    ({"asked": []}, None),
])
def test_doctor_words_what_became_of_an_old_sessions_line(monkeypatch, code, words):
    monkeypatch.setattr(doctor.times, "moment",
                        lambda at: {300.0: "3:00 PM", 7500.0: "5:00 PM"}[at])
    value = {"state": "old", "packages": ["turns"], "since": 300.0, "why": None, **code}
    base = "runs Moxi from before the update at 3:00 PM (turns changed)"
    assert doctor._code_warning(value, {}, None) == (f"{base}; {words}" if words else base)
    assert "resume it in Claude Code" in doctor._restart_words("claude")


#: Run in a child process: an endpoint started from a copy of turns, whose module files
#: are then replaced by broken ones, still looks at its code and gives the line.
BROKEN_FILES = r"""
import importlib, json, pathlib, sys
copy, tests = pathlib.Path(sys.argv[1]), sys.argv[2]
sys.path[:0] = [str(copy), tests]
from moxi_turns import code as turns_code
from moxi_turns import endpoint as endpoint_mod
from moxi_turns import listeners, old_code
assert pathlib.Path(endpoint_mod.__file__).is_relative_to(copy), endpoint_mod.__file__
from fake_harness import FakeHarness

looks = []

class Reading:
    def __init__(self, harness, env, *, plugin_file=None):
        pass

    def look(self):
        looks.append(1)
        return {"state": "old" if len(looks) > 1 else "current", "packages": ["turns"],
                "since": 1.0, "why": None}

    def close(self):
        pass

turns_code.Held = Reading
old_code.harness_above = lambda pid, env, view=None: None
ep = endpoint_mod.Endpoint(FakeHarness(), registry=listeners.Registry(), session_id="s-1",
                           env={**__import__("os").environ,
                                old_code.OLD_CODE_LINE_ENV: "restart now"}).open()
try:
    for path in sorted((copy / "moxi_turns").rglob("*.py")):
        path.write_text("raise ImportError('a broken turns file')\n")
    importlib.invalidate_caches()
    before = len(looks)
    code = ep.refresh_code()
    print(json.dumps({"looked": len(looks) > before, "state": code["state"],
                      "asks": code["asks"], "floor": endpoint_mod.OLD_CODE_FLOOR_ROW
                      in ep.gate_floors(), "given": ep.after_tool("Read"),
                      "asked": len(ep.session()["code"]["asked"])}))
finally:
    ep.stop("the test ended")
"""


def test_an_endpoint_whose_turns_files_break_still_looks_and_gives_the_line(tmp_path):
    copy = tmp_path / "copy"
    shutil.copytree(Path(moxi_turns.__file__).parent, copy / "moxi_turns",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "node_modules"))
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    done = subprocess.run([sys.executable, "-c", BROKEN_FILES, str(copy),
                           str(Path(__file__).parent)], capture_output=True, text=True,
                          env=env, timeout=PROC_WAIT_S * 4)
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout.strip().splitlines()[-1]) == {
        "looked": True, "state": "old", "asks": True, "floor": True,
        "given": "restart now", "asked": 1}
