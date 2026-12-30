"""The launch: `launch` and `check` end to end against a fake harness on PATH, in this
terminal and headless, the write order, a duplicate request, every refusal's exit code,
the scratch directory and the run-log sweep."""

from __future__ import annotations

import builtins
import json
import os
import shlex
import sqlite3
import stat
import sys
import time
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import config, exit as exits
from moxi import modules, proc, terminal, units
from moxi.config import ConfigError
from moxi_dev.testing import toml_string, wait_for

import launcher_fake_turns as fake_turns
import launcher_starts as starts
from launcher_fake_harness import Harness, run_child
from moxi_launcher import (api, catalog, children, cli, first, pagehandlers, presets, scratch, skills,
                           slots, store, targets)
from moxi_launcher import accounts as launch_accounts
from moxi_launcher.api import LaunchRequest, ReplayRequest
from moxi_launcher.compose import Context, claude, codex, common

TESTS = Path(__file__).resolve().parent
SID = "5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f"
BRIEF = "Read the design and start the build."

@pytest.fixture(autouse=True)
def no_turns(monkeypatch):
    """The installed turns hidden in every test here: a test that wants turns fakes it on
    the launcher's seam."""
    fake_turns.hide(monkeypatch)


@pytest.fixture
def harness(tmp_path, monkeypatch) -> Harness:
    return Harness.on_path(tmp_path, monkeypatch)


@pytest.fixture
def work(tmp_path) -> Path:
    path = tmp_path / "work"
    path.mkdir()
    return path


@pytest.fixture
def turns(tmp_path, monkeypatch):
    """The fake turns behind the launcher's seam."""
    turns_dir = tmp_path / "fake-turns"
    turns_dir.mkdir()
    monkeypatch.setenv(first.TURNS_ENV, "launcher_fake_turns")
    monkeypatch.setenv(fake_turns.DIR, str(turns_dir))
    monkeypatch.syspath_prepend(str(TESTS))
    return SimpleNamespace(dir=turns_dir,
                           calls=lambda name=None: [c for c in fake_turns.calls(turns_dir)
                                                    if name is None or c["call"] == name])


def request(work: Path, *, rid: str = "r1", sid: str | None = SID,
            **typed) -> LaunchRequest:
    return LaunchRequest(typed=typed, cwd=str(work), request_id=rid, session_id=sid,
                         actor="ann")


CHILD_PRESETS = """
[child.probe]
target = ["slot"]
trigger = "prompt-submit"
lifetime = "until-report"
brief = "look"

[seat.nested]
harness = "claude"

[seat.nested.child.probe]

[child.reporter]
target = ["slot"]
trigger = "prompt-submit"
hold = "until-report"
delivery = "with-prompt"
lifetime = "until-report"

[child.reporter.report]
to = "parent"

[seat.reporting]
harness = "claude"
identity = "planner"

[seat.reporting.child.reporter]
"""


@pytest.fixture
def child_presets(monkeypatch):
    path = presets.path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(CHILD_PRESETS, encoding="utf-8")
    monkeypatch.setattr(slots, "links", lambda name: name in {"comms", "slots", "turns"})
    monkeypatch.setattr(catalog, "CONDITIONS",
                        {**catalog.CONDITIONS, "slots-here": lambda harness: None})
    monkeypatch.setattr(api, "_identity_taken", lambda name, scope, replacing=None: None)


def row(rid: str = "r1") -> store.LaunchRow | None:
    if not store.path().exists():
        return None
    conn = store.connect(create=False)
    try:
        return store.get(conn, rid)
    finally:
        conn.close()


def nothing_written(rid: str = "r1") -> bool:
    return row(rid) is None and not targets.runs_dir().exists()


def replace_recorded_values(rid: str, values: dict[str, object]) -> store.LaunchRow:
    conn = store.connect(create=False)
    try:
        conn.execute("UPDATE launches SET values_json = ? WHERE request_id = ?",
                     (json.dumps(values), rid))
        conn.commit()
        found = store.get(conn, rid)
    finally:
        conn.close()
    assert found is not None
    return found


@pytest.mark.parametrize(("source", "text"), [
    ("the API", "the API"),
    ("the command line", "the command line"),
    ("the page", "the page"),
])
def test_a_fresh_request_refuses_a_bare_passed_word_before_writing(
        work, source, text):
    asked = LaunchRequest(typed={}, extra=("build it",), extra_source=source,
                          cwd=str(work), request_id="refused")
    with pytest.raises(catalog.PassedPrompt) as caught:
        api.launch(asked)
    assert text in caught.value.problem
    assert nothing_written("refused")


@pytest.mark.parametrize(("table", "source"), [
    ('[defaults]\nextra_flags = ["build it"]\n', "[defaults]"),
    ('[seat.worker]\nextra_flags = ["build it"]\n', "preset seat.worker"),
])
def test_a_layer_names_its_source_when_its_word_is_refused(work, table, source):
    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(table, encoding="utf-8")
    asked = LaunchRequest(seat="worker" if "seat.worker" in table else None,
                          cwd=str(work), request_id="refused")
    with pytest.raises(presets.BadPreset) as caught:
        api.preview(asked)
    assert source in caught.value.problem
    assert nothing_written("refused")


def test_the_rewritten_command_round_trips_the_request_and_puts_the_brief_first(work):
    prompt = "quote ' and \" plus $HOME and 100%\n-leading line\n/path line"
    asked = LaunchRequest(
        typed={"harness": "claude", "model": "opus"},
        extra=("--verbose", prompt), extra_source="the command line",
        cwd=str(work), request_id="refused")
    with pytest.raises(catalog.PassedPrompt) as caught:
        api.launch(asked)
    command = caught.value.rewritten
    if sys.platform == "win32":
        assert command is None   # no command is offered there for a text with a double quote
        return
    assert command is not None
    words = shlex.split(command)
    assert words[:3] == ["moxi", "launcher", "run"]
    assert words.index("--brief") < words.index("--")
    args = cli.parse(words[2:])
    replayed = cli._request(args)
    assert replayed.typed["brief"] == prompt
    assert replayed.typed["harness"] == "claude"
    assert replayed.typed["model"] == "opus"
    assert list(replayed.extra) == ["--verbose"]


@pytest.mark.parametrize("typed", [
    {"brief": "already"},
    {"brief_file": "/work/brief.md"},
    {"handoff": "/work/handoff.md"},
    {"posture": "with:lead"},
])
def test_no_rewritten_command_is_offered_when_the_text_has_no_safe_brief_place(
        work, typed, monkeypatch):
    if typed.get("posture") == "with:lead":
        monkeypatch.setattr(presets, "_avail", lambda available=None: lambda name: True)
    asked = LaunchRequest(typed=typed, extra=("build it",),
                          extra_source="the command line", cwd=str(work))
    with pytest.raises(catalog.PassedPrompt) as caught:
        api.preview(asked)
    assert caught.value.rewritten is None
    assert "run this command instead" not in caught.value.hint


def test_the_windows_command_runs_its_first_word_as_a_command():
    prompt = "quote ' and \" plus $HOME and 100%\n-leading line\n/path line"
    line = api._shell_command(["moxi", "launcher", "run", "--brief", prompt],
                              windows=True)
    assert line.startswith("moxi 'launcher' 'run' '--brief' 'quote '' and \"")
    assert "\n-leading line\n/path line'" in line
    spaced = api._shell_command(["C:\\Program Files\\moxi.exe", "x"], windows=True)
    assert spaced == "& 'C:\\Program Files\\moxi.exe' 'x'"


def test_an_unclear_word_prints_no_rewritten_command(work):
    asked = LaunchRequest(extra=("--new", "value"),
                          extra_source="the command line", cwd=str(work))
    with pytest.raises(catalog.PassedPrompt) as caught:
        api.preview(asked)
    assert caught.value.issue.reason == "unclear"
    assert caught.value.rewritten is None


@pytest.mark.parametrize("kind", ["relaunch", "resume", "fork"])
def test_a_replay_omits_complete_unsafe_spans_and_keeps_only_the_count(
        work, harness, no_exec, kind):
    api.launch(request(work, brief=BRIEF, extra_flags=["--verbose"]))
    old = row()
    values = dict(old.values)
    values["extra_flags"] = ["--new", "secret value", "--verbose", "secret task"]
    old = replace_recorded_values("r1", values)
    fields = {
        "relaunch": {"relaunch_of": "r1"},
        "resume": {"resume_of": "r1", "session_id": SID},
        "fork": {"fork_of": SID, "target": "terminal"},
    }[kind]
    resolved = api._resolve(ReplayRequest(old, request_id="r2", **fields))
    assert resolved.values["extra_flags"] == ["--verbose"]
    assert resolved.passed_words_left_out == 3
    [warning] = [line for line in resolved.warnings if "left out of this replay" in line]
    assert warning.startswith("3 passed-on words")
    assert "secret" not in warning and "--new" not in warning


def test_a_relaunch_records_the_count_stores_clean_words_and_keeps_the_handoff_first(
        work, harness, no_exec, tmp_path):
    api.launch(request(work, brief=BRIEF, extra_flags=["--verbose"]))
    old = row()
    values = dict(old.values)
    values["extra_flags"] = ["--mystery", "private", "--verbose", "private task"]
    old = replace_recorded_values("r1", values)
    handoff = tmp_path / "handoff.md"
    handoff.write_text("state: left\n\nKeep going.\n", encoding="utf-8")
    asked = ReplayRequest(old, relaunch_of="r1", request_id="r2", actor="ann",
                          handoff=str(handoff), posture="relaunched")
    composition = api.preview(asked)
    assert composition.prompt.startswith(
        f"Handoff from launcher, relaunched by ann: {handoff}\n\nstate: left")
    result = api.launch(asked)
    assert row("r2").values["extra_flags"] == ["--verbose"]
    assert any(line.startswith("3 passed-on words") for line in result.warnings)
    conn = store.connect(create=False)
    try:
        events = [event for event in store.events(conn, "r2")
                  if event.kind == api.PASSED_WORDS_LEFT_OUT]
    finally:
        conn.close()
    assert [event.detail for event in events] == [{"count": 3}]

    replayed = api._resolve(ReplayRequest(row("r2"), relaunch_of="r2",
                                          request_id="r3"))
    assert replayed.values["extra_flags"] == ["--verbose"]
    assert replayed.passed_words_left_out == 0
    assert not any("left out of this replay" in line for line in replayed.warnings)


def test_a_resume_launch_stores_clean_words_and_warns_once(work, harness, no_exec):
    api.launch(request(work, brief=BRIEF, extra_flags=["--verbose"]))
    old = row()
    values = dict(old.values)
    values["extra_flags"] = ["--mystery", "private", "--verbose", "private task"]
    old = replace_recorded_values("r1", values)
    conn = store.connect()
    try:
        conn.execute("UPDATE launches SET pid_started = 1.0 WHERE request_id = 'r1'")
        conn.commit()
    finally:
        conn.close()
    asked = ReplayRequest(old, resume_of="r1", session_id=SID, request_id="r2",
                          actor="ann")
    result = api.launch(asked)
    assert row("r2").values["extra_flags"] == ["--verbose"]
    assert any(line.startswith("3 passed-on words") for line in result.warnings)
    assert not any("private" in line for line in result.warnings)


def test_a_fresh_launch_records_its_resolved_children():
    child = SimpleNamespace(as_json=lambda: {"preset": "reviewer", "trigger": "prompt-submit"})
    resolved = SimpleNamespace(children=(child,), sources={}, model_pin=None)

    got = api._recorded(LaunchRequest(), resolved, {"harness": "claude"})

    assert got["children"] == [{"preset": "reviewer", "trigger": "prompt-submit"}]


# -- this terminal, end to end, in a process of its own ------------------------------------


def test_a_terminal_launch_becomes_the_harness(tmp_path, work, harness, monkeypatch):
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.setenv("LAUNCHER_FAKE_EXIT", "7")
    req = {"typed": {"brief": BRIEF, "model": "opus"}, "cwd": str(work),
           "request_id": "r1", "session_id": SID, "actor": "ann"}
    code, seen = run_child(tmp_path, req)
    run = harness.one()
    # exec: the harness has the launcher's pid, its exit code is the launch's, and it
    # runs in the launch's directory with the composed argv.
    assert code == 7, seen["stderr"]
    started = Path(run["argv"][0])
    assert (started.parent, started.stem) == (harness.bin, "claude")
    assert run["argv"][1:] == seen["preview"][1:] and seen["preview"][0] == "claude"
    assert run["cwd"] == str(work)
    assert run["argv"][1].startswith("Brief from launcher, launched by ann")
    # The environment: scrubbed, then stamped.
    assert run["env"]["MOXI_LAUNCHER_REQUEST"] == "r1" and "CLAUDECODE" not in run["env"]
    # The launch log is not left open in the harness.
    assert not [p for p in run["fds"].values() if p.endswith("launcher.db")]
    got = row()
    assert (got.state, got.pid, got.target) == ("started", run["pid"], "terminal")
    assert got.pid_started is not None and got.session_id == SID
    assert got.argv == seen["preview"]
    expected = {"MOXI_USAGE_WARN_AT": "2x", "MOXI_USAGE_CLI": "off",
                "MOXI_LAUNCHER_REQUEST": "r1", claude.DISABLE_AUTO_COMPACT_ENV: "1",
                "MOXI_LAUNCHER_SCRATCH": str(scratch.place_of("r1"))}
    if "MOXI_TRACKER_ACCESS" in modules.load("tracker").session_env:
        expected["MOXI_TRACKER_ACCESS"] = "off"
        assert run["env"]["MOXI_TRACKER_ACCESS"] == "off"
    assert got.env == expected
    prompt = common.prompt_path(targets.runs_dir(), "r1")
    assert Path(prompt).exists() and "--append-system-prompt-file" in run["argv"]
    if os.name == "posix":
        assert stat.S_IMODE(Path(prompt).stat().st_mode) == 0o600


def test_a_terminal_launch_records_the_process_that_runs_claude(tmp_path, work, harness):
    # A held claim moves only to an endpoint whose parent is the row's pid and
    # pid_started, so both must name the `claude` process itself: the launcher execs it,
    # which keeps the pid and the start time.
    req = {"typed": {"brief": BRIEF}, "cwd": str(work), "request_id": "r1",
           "session_id": SID, "actor": "ann"}
    code, seen = run_child(tmp_path, req)
    run = harness.one()
    assert code == 0, seen["stderr"]
    # The program, without the suffix a Windows search adds (`claude.EXE`).
    assert Path(run["argv"][0]).stem == "claude"
    got = row()
    assert got.pid == run["pid"]
    assert run["started"] is not None and got.pid_started is not None
    assert abs(got.pid_started - run["started"]) < 1.0


def test_a_terminal_launch_with_turns_starts_the_deliverer_before_it_execs(
        tmp_path, work, harness, turns):
    req = {"typed": {"brief": BRIEF}, "cwd": str(work), "request_id": "r2",
           "session_id": SID, "actor": "ann"}
    code, seen = run_child(tmp_path, req)
    run = harness.one()
    assert code == 0, seen["stderr"]
    # With turns the brief is the first turn, not on the argv, and the additions are.
    assert run["argv"][1:] == seen["preview"][1:]
    assert not any(word.startswith("Brief from launcher") for word in run["argv"])
    assert list(fake_turns.ADDITIONS) == run["argv"][5:7]
    assert run["env"]["MOXI_TURNS_COMMANDS"] == "exit"
    assert run["env"]["MOXI_TURNS_ENDPOINT"] == fake_turns.ENDPOINT, \
        "turns' endpoint command reaches the environment claude starts with"
    # The deliverer waited on the session by its minted id, given the harness's pid,
    # which is the launcher's own, and sent the brief once.
    wait_for(lambda: (row("r2").state == "first-sent"), timeout=60)
    [ready] = turns.calls("wait_ready")
    assert ready["session_id"] == SID
    [given] = turns.calls("deliver")
    assert given["ref"] == "launcher:r2" and BRIEF in given["text"]
    assert row("r2").pid == run["pid"]
    log = targets.run_log("r2")
    wait_for(lambda: log.exists() and "delivered" in log.read_text(), timeout=30)


def test_a_terminal_launch_with_an_identity_runs_comms_wrapper(tmp_path, work, harness):
    if not modules.available("comms"):
        pytest.skip("comms is not installed")
    req = {"typed": {"identity": "planner", "brief": BRIEF}, "cwd": str(work),
           "request_id": "r3", "session_id": SID, "actor": "ann"}
    code, seen = run_child(tmp_path, req, moxi="moxi-comms-fake", free_identity=True)
    run = harness.one()
    assert code == 0, seen["stderr"]
    assert seen["preview"][:5] == ["moxi-comms-fake", "comms", "claude", "--name",
                                   "planner"]
    assert run["argv"][1:] == seen["preview"][1:]
    assert row("r3").identity == "planner"


def test_a_terminal_launch_whose_harness_is_missing_writes_nothing(tmp_path, work):
    req = {"typed": {"brief": BRIEF}, "cwd": str(work), "request_id": "r4",
           "session_id": SID, "actor": "ann"}
    code, seen = run_child(tmp_path, req, env={"PATH": str(tmp_path / "empty")})
    assert code == exits.ERROR, seen["stderr"]
    assert seen["refused"]["type"] == "NoCommand"
    assert nothing_written("r4")


# -- this terminal, in process, with exec stood in for -------------------------------------


#: Linux and macOS: the terminal execs the harness. On Windows it starts the harness as a
#: child and waits for it, with its own tests below (`targets.WINDOWS` set).
EXECS = pytest.mark.skipif(sys.platform == "win32",
                           reason="Windows: the terminal starts a waited child, not exec")


@pytest.fixture
def no_exec(monkeypatch):
    """The terminal's start stood in for: records what it was handed, and the row as it
    was then."""
    seen = []
    starts.stand_in(monkeypatch, lambda command, argv, env, cwd: seen.append(
        {"command": command, "argv": argv, "env": env, "cwd": cwd,
         "row": row(env["MOXI_LAUNCHER_REQUEST"]), "order": "exec"}))
    here = os.getcwd()
    yield seen
    os.chdir(here)


@pytest.mark.parametrize(("unit", "queued"), [
    ("launcher/queue", True),
    ("demo/daemon", False),
])
def test_a_launch_records_the_asking_runs_unit(
        work, harness, no_exec, monkeypatch, unit, *, queued):
    monkeypatch.setenv("MOXI_LAUNCHER_REQUEST", "different-caller")
    env = {key: value for key, value in os.environ.items() if key != "MOXI_LAUNCHER_REQUEST"}
    env["MOXI_RUN_UNIT"] = f"{unit} 42 100.0"
    env["INVOCATION_ID"] = "systemd-owned"
    monkeypatch.setattr(proc, "alive", lambda ident: ident == proc.ProcId(42, 100.0))

    api.launch(replace(request(work), queued=queued), env=env)

    [started] = no_exec
    assert started["row"].values["run_unit"] == unit
    assert "MOXI_RUN_UNIT" not in started["env"]
    assert started["env"]["INVOCATION_ID"] == "systemd-owned"
    assert env["MOXI_RUN_UNIT"] == f"{unit} 42 100.0"


def test_a_queue_reuse_fork_records_the_asking_runs_unit(
        work, harness, monkeypatch, recyclable_slot):
    monkeypatch.setattr(targets.Headless, "start",
                        lambda self, launch: targets.Started("started", 0))
    write_presets('[defaults]\nrecycle_at_limit = "relaunch"\nwarn_at = "30%"\n')
    parent = replace(request(work, target="headless", brief="Build the base."),
                     stable_prefix=True, queued=True)
    api.launch(parent)
    fork = replace(parent, request_id="r2", session_id=None, actor="queue",
                   queued=True, reuse=api.Reuse(SID, "fork"))
    env = {key: value for key, value in os.environ.items() if key != "MOXI_LAUNCHER_REQUEST"}
    env["MOXI_RUN_UNIT"] = "launcher/queue 42 100.0"
    monkeypatch.setattr(proc, "alive", lambda ident: ident == proc.ProcId(42, 100.0))

    result = api.launch(fork, env=env)

    launched = row("r2")
    assert launched.fork_of == SID
    assert launched.values.get("run_unit") == "launcher/queue"
    assert launched.values["warn_at"] == "30%"
    assert launched.values["recycle_at_limit"] == "off"
    assert launched.values["sources"]["recycle_at_limit"] == presets.LEFT_OUT
    assert not any(line.startswith("recycle_at_limit") for line in result.warnings)


@pytest.mark.parametrize("parent", ["parent-request", ""])
def test_a_launch_from_a_session_does_not_look_up_the_unit(
        work, harness, no_exec, monkeypatch, parent):
    def unexpected(env):
        pytest.fail("a launch from a session asked for the unit")

    monkeypatch.setattr(units, "run_unit", unexpected)
    env = {**os.environ, "MOXI_LAUNCHER_REQUEST": parent, "MOXI_RUN_UNIT": "demo/run 42 100.0"}
    api.launch(request(work), env=env)

    assert "run_unit" not in row().values
    assert "MOXI_RUN_UNIT" not in no_exec[0]["env"]


@pytest.mark.parametrize("kind", ["relaunch", "resume", "fork", "replay"])
def test_a_replay_neither_copies_nor_looks_up_the_unit(
        work, harness, no_exec, monkeypatch, kind):
    monkeypatch.setattr(units, "run_unit", lambda env: "demo/run")
    api.launch(request(work))
    original = row()
    assert original.values["run_unit"] == "demo/run"
    with closing(store.connect()) as conn:
        store.set_facts(conn, "r1", pid_started=1.0)

    def unexpected(env):
        pytest.fail("the replay asked for the unit")

    monkeypatch.setattr(units, "run_unit", unexpected)
    options = {
        "relaunch": {"relaunch_of": "r1"},
        "resume": {"resume_of": "r1", "session_id": SID},
        "fork": {"fork_of": SID, "target": "terminal"},
        "replay": {},
    }
    api.launch(ReplayRequest(original, request_id="r2", actor="ann", **options[kind]),
               env={**os.environ, "MOXI_RUN_UNIT": "demo/other 42 100.0"})

    assert "run_unit" not in row("r2").values
    assert "MOXI_RUN_UNIT" not in no_exec[-1]["env"]
    assert row().values["run_unit"] == "demo/run"


def test_a_launch_from_another_machine_does_not_look_up_the_receiving_units_run(
        work, harness, monkeypatch):
    def unexpected(env):
        pytest.fail("the remote launch asked for the receiving unit")

    seen = []

    def start(self, launch):
        seen.append(launch.env)
        return targets.Started("started", 0)

    monkeypatch.setattr(units, "run_unit", unexpected)
    monkeypatch.setattr(api, "_remote_signin",
                        lambda composition, env: SimpleNamespace(
                            state="signed-in", as_dict=dict))
    monkeypatch.setattr(targets.Headless, "start", start)
    asked = request(work, target="headless", brief=BRIEF, cwd=str(work))
    api.launch(replace(asked, remote=api.Remote("far")),
               env={**os.environ, "MOXI_RUN_UNIT": "demo/receiver 42 100.0"})

    assert row().values["from_machine"] == "far"
    assert "run_unit" not in row().values
    assert "MOXI_RUN_UNIT" not in seen[0]


def test_a_failed_unit_read_leaves_the_launch_running(work, harness, no_exec, monkeypatch):
    def unreadable(env):
        raise OSError("unit read failed")

    monkeypatch.setattr(units, "run_unit", unreadable)
    api.launch(request(work), env={**os.environ, "MOXI_RUN_UNIT": "demo/run 42 100.0"})

    assert len(no_exec) == 1
    assert "run_unit" not in row().values


def test_an_older_core_without_unit_names_still_launches(work, harness, no_exec, monkeypatch):
    monkeypatch.delattr(units, "run_unit")
    monkeypatch.delattr(units, "RUN_UNIT_ENV")

    api.launch(request(work))

    assert len(no_exec) == 1
    assert "run_unit" not in row().values


def test_attribution_without_either_mark_does_not_load_process_readers(monkeypatch):
    importing = builtins.__import__

    def checked(name, global_ns=None, local_ns=None, fromlist=(), level=0):
        if name == "psutil" or "proc" in (fromlist or ()):
            pytest.fail(f"attribution without a mark tried to import {name} {fromlist}")
        return importing(name, global_ns, local_ns, fromlist, level)

    monkeypatch.setattr(builtins, "__import__", checked)
    assert api._asking_run_unit({}) is None


@pytest.fixture
def deliverers(monkeypatch):
    started = []

    def start(rid, *, pid=None, env=None):
        started.append({"rid": rid, "pid": pid, "row": row(rid)})
        return 4321

    monkeypatch.setattr(first, "start_deliverer", start)
    return started


@EXECS
def test_the_terminal_writes_its_pid_and_started_before_it_execs(work, harness, no_exec,
                                                                 deliverers):
    result = api.launch(request(work, brief=BRIEF))
    [handed] = no_exec
    assert handed["command"] == str(harness.bin / "claude")
    assert tuple(handed["argv"]) == result.argv and handed["cwd"] == str(work)
    assert handed["row"].state == "started" and handed["row"].pid == os.getpid()
    assert handed["row"].pid_started == pytest.approx(proc.identity(os.getpid()).started)
    # Without turns the brief is on the argv: no deliverer.
    assert deliverers == []
    assert result.state == "started" and result.exit_code == exits.OK
    # The harness is known as one Moxi started, whatever environment it was built from.
    assert handed["env"][terminal.STARTED_BY_ENV] == terminal.marked({})[terminal.STARTED_BY_ENV]


def test_the_profile_and_usage_roots_reach_the_launch_and_its_record(work, harness,
                                                                     no_exec, tmp_path):
    main_profile = str(tmp_path / "profiles" / "main")
    second_profile = str(tmp_path / "profiles" / "second")
    main_usage = str(tmp_path / "usage" / "main")
    second_usage = str(tmp_path / "usage" / "second")
    caller = {**os.environ, "CLAUDE_CONFIG_DIR": main_profile,
              "MOXI_USAGE_STATE_HOME": main_usage}
    api.launch(request(work, brief=BRIEF, profile_dir=second_profile,
                       usage_state_home=second_usage), env=caller)
    [handed] = no_exec
    assert handed["env"]["CLAUDE_CONFIG_DIR"] == second_profile
    assert handed["env"]["MOXI_USAGE_STATE_HOME"] == second_usage
    got = row()
    assert got.values["profile_dir"] == second_profile
    assert got.values["usage_state_home"] == second_usage
    assert got.base_env["CLAUDE_CONFIG_DIR"] == second_profile
    assert got.base_env["MOXI_USAGE_STATE_HOME"] == second_usage
    assert caller["CLAUDE_CONFIG_DIR"] == main_profile
    assert caller["MOXI_USAGE_STATE_HOME"] == main_usage


def test_the_list_default_wins_and_the_losing_inherited_dir_is_recorded(
        work, harness, no_exec, tmp_path):
    main = tmp_path / "profiles" / "main"
    backup = tmp_path / "profiles" / "backup"
    inherited = tmp_path / "profiles" / "inherited"
    config.set_value("moxi", "accounts", [
        {"id": "main", "harness": "claude", "name": "Main", "home": str(main)},
        {"id": "backup", "harness": "claude", "name": "Backup",
         "home": str(backup), "default": True},
    ], by="test")
    caller = {**os.environ, "CLAUDE_CONFIG_DIR": str(inherited)}
    result = api.launch(request(work, brief=BRIEF), env=caller)
    assert no_exec[-1]["env"]["CLAUDE_CONFIG_DIR"] == str(backup)
    values = row().values
    assert values[launch_accounts.ACCOUNT] == "backup"
    assert values[launch_accounts.INHERITED_PROFILE_DIR] == str(inherited)
    assert (f"inherited CLAUDE_CONFIG_DIR {inherited} not used; account backup from "
            "the accounts list's default") in result.line


def test_a_codex_launch_names_codex_home_when_the_inherited_home_loses(
        work, harness, no_exec, tmp_path):
    main = tmp_path / "profiles" / "main"
    backup = tmp_path / "profiles" / "backup"
    inherited = tmp_path / "profiles" / "inherited"
    config.set_value("moxi", "accounts", [
        {"id": "main", "harness": "codex", "name": "Main", "home": str(main)},
        {"id": "backup", "harness": "codex", "name": "Backup",
         "home": str(backup), "default": True},
    ], by="test")
    caller = {**os.environ, "CODEX_HOME": str(inherited)}
    result = api.launch(request(work, harness="codex", sid=None, brief=BRIEF),
                        env=caller)
    assert no_exec[-1]["env"]["CODEX_HOME"] == str(backup)
    values = row().values
    assert values[launch_accounts.ACCOUNT] == "backup"
    assert values[launch_accounts.INHERITED_PROFILE_DIR] == str(inherited)
    assert (f"inherited CODEX_HOME {inherited} not used; account backup from "
            "the accounts list's default") in result.line
    assert "CLAUDE_CONFIG_DIR" not in result.line


def test_a_typed_account_wins_and_an_unknown_id_lists_the_accounts(
        work, harness, no_exec, tmp_path):
    main = tmp_path / "profiles" / "main"
    backup = tmp_path / "profiles" / "backup"
    config.set_value("moxi", "accounts", [
        {"id": "main", "harness": "claude", "name": "Main", "home": str(main)},
        {"id": "backup", "harness": "claude", "name": "Backup",
         "home": str(backup), "default": True},
    ], by="test")
    api.launch(request(work, brief=BRIEF, account="main"))
    assert no_exec[-1]["env"]["CLAUDE_CONFIG_DIR"] == str(main)
    with pytest.raises(launch_accounts.UnknownAccount) as caught:
        api.launch(request(work, rid="unknown", brief=BRIEF, account="elsewhere"))
    assert "main, backup" in caught.value.hint


def test_a_launch_refuses_usage_state_home_without_usage_interface_7_and_keeps_inheritance(
        work, harness, no_exec, monkeypatch, tmp_path):
    from types import SimpleNamespace

    from moxi_launcher.catalog import NeedsModule

    main_usage = str(tmp_path / "usage" / "main")
    backup_usage = str(tmp_path / "usage" / "backup")
    caller = {**os.environ, "MOXI_USAGE_STATE_HOME": main_usage}
    real_load = modules.load
    monkeypatch.setattr(modules, "load", lambda name, **kw: (
        SimpleNamespace(ok=False, api=None) if name == "usage" and kw.get("interface") == 7
        else real_load(name, **kw)))
    with pytest.raises(NeedsModule) as caught:
        api.launch(request(work, rid="r-refused", brief=BRIEF,
                           usage_state_home=backup_usage), env=caller)
    assert caught.value.row == "usage_state_home"
    assert no_exec == []
    # Without an override, the launch still runs and inherits the caller's usage root.
    api.launch(request(work, rid="r-inherit", brief=BRIEF), env=caller)
    assert no_exec[-1]["env"]["MOXI_USAGE_STATE_HOME"] == main_usage


def test_the_warnings_are_given_before_the_session_starts(work, harness, no_exec,
                                                          monkeypatch):
    real = modules.available
    monkeypatch.setattr(modules, "available", lambda name: name != "comms" and real(name))
    said = []
    result = api.launch(request(work, brief=BRIEF, identity="planner"),
                        warn=lambda line: said.append((line, len(no_exec))))
    assert said == [("identity planner is ignored: comms is not installed", 0)]
    assert result.warnings == ("identity planner is ignored: comms is not installed",)


@EXECS
def test_the_deliverer_starts_after_started_and_before_exec(work, harness, no_exec,
                                                            deliverers, turns):
    api.launch(request(work, brief=BRIEF))
    [deliverer] = deliverers
    assert deliverer["pid"] == os.getpid() and deliverer["row"].state == "started"
    [handed] = no_exec
    assert handed["row"].state == "started"


def test_a_deliverer_that_fails_to_start_fails_the_terminal_launch(
        work, harness, no_exec, turns, monkeypatch):
    def broken(rid, *, pid=None, env=None):
        raise OSError("no such file")

    monkeypatch.setattr(first, "start_deliverer", broken)
    result = api.launch(request(work, brief=BRIEF))
    if targets.WINDOWS:
        assert len(no_exec) == 1
    else:
        assert no_exec == []
    assert (result.state, result.reason, result.exit_code) == (
        "failed", targets.NO_DELIVERER, exits.ERROR)
    assert row().state == "failed" and row().reason == targets.NO_DELIVERER


@EXECS
def test_an_exec_that_fails_ends_the_row_failed(work, harness, monkeypatch):
    def execve(command, argv, env):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(targets, "_execve", execve)
    here = os.getcwd()
    result = api.launch(request(work, brief=BRIEF))
    assert os.getcwd() == here
    assert (result.state, result.reason, result.exit_code) == (
        "failed", targets.SPAWN_FAILED, exits.ERROR)
    got = row()
    assert got.state == "failed" and got.reason == targets.SPAWN_FAILED
    [event] = [e for e in store.events(store.connect(), "r1") if e.kind == "start-failed"]
    assert "Permission denied" in event.detail["why"]


def test_on_windows_the_terminal_waits_for_its_child(work, harness, monkeypatch,
                                                     deliverers, turns):
    class Child:
        # Not the launcher's own pid, so a deliverer given that pid in place of the
        # child's is told apart.
        pid = os.getpid() + 7919

        def __init__(self, argv, env, cwd):
            Child.seen = {"argv": argv, "env": env, "cwd": cwd, "row": row()}

        def wait(self):
            return 5

    monkeypatch.setattr(targets, "WINDOWS", True)
    monkeypatch.setattr(targets, "_popen", Child)
    result = api.launch(request(work, brief=BRIEF))
    found = Path(Child.seen["argv"][0])
    assert found.parent == harness.bin and found.stem == "claude"
    assert Child.seen["argv"][1:] == list(result.argv[1:])
    assert Child.seen["cwd"] == str(work) and Child.seen["row"].state == "spawning"
    # Its pid recorded, then the deliverer given that pid, then the child's exit code.
    assert deliverers[0]["pid"] == Child.pid and deliverers[0]["row"].state == "started"
    assert result.exit_code == 5 and row().pid == Child.pid
    marked = terminal.marked({})[terminal.STARTED_BY_ENV]
    assert Child.seen["env"][terminal.STARTED_BY_ENV] == marked


def test_on_windows_a_child_that_cannot_start_ends_the_row_failed(work, harness,
                                                                  monkeypatch):
    def broken(argv, env, cwd):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(targets, "WINDOWS", True)
    monkeypatch.setattr(targets, "_popen", broken)
    result = api.launch(request(work, brief=BRIEF))
    assert (result.state, result.reason, result.exit_code) == (
        "failed", targets.SPAWN_FAILED, exits.ERROR)
    got = row()
    assert got.state == "failed" and got.reason == targets.SPAWN_FAILED
    [event] = [e for e in store.events(store.connect(), "r1") if e.kind == "start-failed"]
    assert "Permission denied" in event.detail["why"]


@pytest.mark.parametrize("argv", [
    (r"C:\env\Scripts\moxi-turns-codex-host.exe", "--model", "o3"),
    (r"C:\env\Scripts\moxi.exe", "comms", "codex", "--name", "worker",
     "--model", "o3"),
])
def test_on_windows_the_codex_host_runs_the_composed_command(work, monkeypatch, argv):
    seen = {}

    class Child:
        pid = os.getpid() + 7919

        def __init__(self, argv, env, cwd):
            seen.update(argv=argv, env=env, cwd=cwd)

        def wait(self):
            return 0

    composition = common.Composition(
        harness="codex", mode="host", target="terminal",
        argv=argv,
        env={}, values={}, first=BRIEF)
    launch = targets.Launch(
        conn=None, request_id="r1", composition=composition, argv=composition.argv,
        command=composition.argv[0], env={}, cwd=str(work))
    monkeypatch.setattr(targets, "_popen", Child)
    monkeypatch.setattr(targets, "_on_started", lambda conn, rid, pid: None)
    monkeypatch.setattr(targets, "_start_deliverer", lambda launch, pid: None)

    result = targets.Terminal()._start_child(launch)

    assert seen["argv"] == list(argv)
    assert result.pid == Child.pid


def test_on_windows_a_deliverer_that_fails_to_start_fails_the_launch_as_its_row(
        work, harness, monkeypatch, turns):
    class Child:
        pid = os.getpid() + 7919
        waited = False

        def __init__(self, argv, env, cwd):
            pass

        def wait(self):
            Child.waited = True
            return 5

    def broken(rid, *, pid=None, env=None):
        raise OSError("no such file")

    monkeypatch.setattr(targets, "WINDOWS", True)
    monkeypatch.setattr(targets, "_popen", Child)
    monkeypatch.setattr(first, "start_deliverer", broken)
    result = api.launch(request(work, brief=BRIEF))
    # The harness still runs to its end in the terminal; the launch then says what its
    # row says, as a retry of it would.
    assert Child.waited
    assert (result.state, result.reason, result.pid) == ("failed", targets.NO_DELIVERER,
                                                         Child.pid)
    assert (row().state, row().reason) == ("failed", targets.NO_DELIVERER)
    assert result.exit_code == targets.exit_of(row()) == exits.ERROR
    again = api.launch(request(work, brief=BRIEF))
    assert again.duplicate and (again.state, again.exit_code) == (result.state,
                                                                  result.exit_code)


# -- headless, end to end ------------------------------------------------------------------


@pytest.mark.parametrize("harness_name, head", [("claude", ["claude", "-p"]),
                                                ("codex", ["codex", "exec"])])
def test_a_headless_launch_starts_detached_and_returns(work, harness, harness_name, head,
                                                       monkeypatch):
    monkeypatch.setenv("CLAUDECODE", "1")
    req = request(work, sid=None if harness_name == "codex" else SID,
                  harness=harness_name, target="headless", brief=BRIEF)
    shown = api.preview(req)
    result = api.launch(req)
    assert list(result.argv[:2]) == head and result.argv == shown.argv
    assert result.state == "started" and result.exit_code == exits.OK
    run = harness.one()
    assert run["pid"] == result.pid and run["cwd"] == str(work)
    assert Path(run["argv"][0]).stem == harness_name and run["argv"][1:] == list(
        shown.argv[1:])
    assert run["env"]["MOXI_LAUNCHER_REQUEST"] == "r1" and "CLAUDECODE" not in run["env"]
    got = row()
    assert (got.state, got.pid, got.target, got.brief) == ("started", run["pid"],
                                                          "headless", BRIEF)
    assert got.pid_started is not None
    assert got.session_id == (SID if harness_name == "claude" else None)
    # Its output is appended to the run log, readable by its owner only.
    log = targets.run_log("r1")
    wait_for(lambda: log.exists() and "the fake harness ran" in log.read_text(), timeout=30)
    if os.name == "posix":
        assert stat.S_IMODE(log.stat().st_mode) == 0o600
    assert str(log) in result.line


def test_a_headless_launch_spawns_from_spawning_and_records_its_process(work, harness,
                                                                        monkeypatch):
    seen = []

    def spawn(argv, **kw):
        seen.append({"argv": argv, **kw, "row": row()})
        return os.getpid()

    monkeypatch.setattr(targets, "_spawn", spawn)
    result = api.launch(request(work, target="headless", brief=BRIEF))
    [handed] = seen
    assert handed["detached"] is True and handed["cwd"] == str(work)
    assert handed["output"] == targets.run_log("r1")
    # On Windows the program is started by the path found on PATH, not its bare name.
    assert tuple(handed["argv"][1:]) == result.argv[1:]
    assert Path(handed["argv"][0]).stem == result.argv[0]
    assert handed["env"]["MOXI_LAUNCHER_REQUEST"] == "r1"
    assert handed["row"].state == "spawning" and handed["row"].pid is None
    got = row()
    assert got.state == "started" and got.pid == os.getpid()
    assert got.pid_started == pytest.approx(proc.identity(os.getpid()).started)


def test_a_headless_run_log_goes_where_the_callers_env_puts_the_store(
        work, harness, tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(targets, "_spawn", lambda argv, **kw: seen.append(kw) or 99)
    env = {**os.environ, "MOXI_LAUNCHER_STATE_HOME": str(tmp_path / "other-state")}
    api.launch(request(work, target="headless", brief=BRIEF), env=env)
    [handed] = seen
    assert handed["output"] == targets.run_log("r1", env)
    assert handed["output"] != targets.run_log("r1")
    assert store.path(env).exists() and not store.path().exists()


def test_a_headless_spawn_that_fails_ends_the_row_failed(work, harness, monkeypatch):
    def spawn(argv, **kw):
        raise FileNotFoundError(2, "No such file or directory")

    monkeypatch.setattr(targets, "_spawn", spawn)
    result = api.launch(request(work, target="headless", brief=BRIEF))
    assert (result.state, result.reason, result.exit_code) == (
        "failed", targets.SPAWN_FAILED, exits.ERROR)
    assert row().state == "failed"


# -- the write order and the duplicate request ---------------------------------------------


def test_the_row_is_inserted_with_full_sync_before_the_start(work, harness, monkeypatch):
    """The insert is written with `synchronous = FULL`, and every later write is back at
    NORMAL; nothing starts before the insert, though the start may run inside a later
    NORMAL write."""
    real = store._writing
    writes = []

    def writing(conn):
        sync = conn.execute("PRAGMA synchronous").fetchone()[0]
        writes.append(("write", sync))
        return real(conn)

    def spawn(argv, **kw):
        writes.append(("spawn", None))
        return os.getpid()

    monkeypatch.setattr(store, "_writing", writing)
    monkeypatch.setattr(targets, "_spawn", spawn)
    api.launch(request(work, target="headless", brief=BRIEF))
    full, normal = 2, 1
    assert writes[0] == ("write", full)
    spawned = writes.index(("spawn", None))
    assert spawned > 0
    rest = [w for i, w in enumerate(writes) if i and w[0] == "write"]
    assert rest and all(w == ("write", normal) for w in rest)


def test_a_duplicate_request_starts_nothing_and_gives_the_stored_outcome(work, harness,
                                                                         monkeypatch):
    spawned = []
    monkeypatch.setattr(targets, "_spawn", lambda argv, **kw: spawned.append(argv) or 99)
    first_ = api.launch(request(work, target="headless", brief=BRIEF))
    again = api.launch(request(work, target="headless", brief="another brief"))
    assert len(spawned) == 1
    assert not first_.duplicate and again.duplicate
    assert (again.state, again.exit_code, again.pid) == ("started", exits.OK, 99)
    assert again.argv == first_.argv and "nothing was started again" in again.line
    assert row().brief == BRIEF


def test_a_duplicate_of_a_failed_launch_exits_as_it_failed(work, harness, monkeypatch):
    def spawn(argv, **kw):
        raise OSError("boom")

    monkeypatch.setattr(targets, "_spawn", spawn)
    api.launch(request(work, target="headless", brief=BRIEF))
    again = api.launch(request(work, target="headless", brief=BRIEF))
    assert again.duplicate and again.exit_code == exits.ERROR
    assert again.reason == targets.SPAWN_FAILED


def test_a_typed_child_is_in_preview_and_the_launch_row(
        work, harness, no_exec, child_presets):
    asked = LaunchRequest(typed={"brief": BRIEF}, cwd=str(work), request_id="r1",
                          session_id=SID, actor="ann", children=("probe",))
    previewed = api.preview(asked)
    (shown,) = previewed.values["children"]
    assert shown["preset"] == "probe" and shown["origin"] == "user"
    api.launch(asked)
    (recorded,) = row().values["children"]
    assert recorded == shown and recorded["trigger"] == "prompt-submit"


def test_a_preset_nested_child_is_in_the_launch_row(
        work, harness, no_exec, child_presets):
    asked = LaunchRequest(seat="nested", typed={"brief": BRIEF}, cwd=str(work),
                          request_id="r1", session_id=SID, actor="ann")
    api.launch(asked)
    assert [child["preset"] for child in row().values["children"]] == ["probe"]


def test_leaving_out_a_preset_nested_child_records_no_children(
        work, harness, no_exec, child_presets):
    asked = LaunchRequest(seat="nested", typed={"brief": BRIEF}, cwd=str(work),
                          request_id="r1", session_id=SID, actor="ann",
                          left_out=("child.probe",))
    api.launch(asked)
    assert "children" not in row().values


def test_a_launch_without_children_records_no_children(work, harness, no_exec):
    api.launch(request(work, brief=BRIEF))
    assert "children" not in row().values


def test_a_reporting_child_without_a_comms_name_is_refused_before_the_row(
        work, harness, no_exec, child_presets):
    asked = LaunchRequest(typed={"brief": BRIEF}, cwd=str(work), request_id="r1",
                          session_id=SID, actor="ann", children=("reporter",))
    with pytest.raises(children.ChildRefused) as caught:
        api.launch(asked)
    assert caught.value.code == "child-no-parent-name"
    assert "--identity NAME" in caught.value.hint
    assert "--leave-out child.reporter" in caught.value.hint
    assert nothing_written()


def test_a_typed_comms_name_lets_a_reporting_child_launch(
        work, harness, no_exec, child_presets):
    asked = LaunchRequest(typed={"brief": BRIEF, "identity": "planner"}, cwd=str(work),
                          request_id="r1", session_id=SID, actor="ann",
                          children=("reporter",))
    api.launch(asked)
    assert row().identity == "planner"
    assert [child["preset"] for child in row().values["children"]] == ["reporter"]


def test_a_preset_comms_name_lets_a_reporting_child_launch(
        work, harness, no_exec, child_presets):
    asked = LaunchRequest(seat="reporting", typed={"brief": BRIEF}, cwd=str(work),
                          request_id="r1", session_id=SID, actor="ann")
    api.launch(asked)
    assert row().identity == "planner"
    assert [child["preset"] for child in row().values["children"]] == ["reporter"]


def test_a_replay_keeps_the_children_its_source_launch_recorded(
        work, harness, no_exec, child_presets):
    asked = LaunchRequest(typed={"brief": BRIEF}, cwd=str(work), request_id="r1",
                          session_id=SID, actor="ann", children=("probe",))
    api.launch(asked)
    original = row()
    api.launch(ReplayRequest(original, relaunch_of="r1", request_id="r2", actor="ann"))
    assert row("r2").values["children"] == original.values["children"]


def test_a_fork_made_by_hand_keeps_the_children_its_source_launch_recorded(
        work, harness, no_exec, child_presets):
    asked = LaunchRequest(typed={"brief": BRIEF}, cwd=str(work), request_id="r1",
                          session_id=SID, actor="ann", children=("probe",))
    api.launch(asked)
    original = row()
    api.launch(ReplayRequest(original, fork_of=SID, target="terminal", request_id="r2",
                             actor="ann"))
    assert row("r2").values["children"] == original.values["children"]


@pytest.fixture
def recyclable_slot(monkeypatch):
    links = slots.links
    monkeypatch.setattr(slots, "links", lambda name: name in {"slots", "turns", "usage"}
                        or links(name))
    monkeypatch.setattr(catalog, "slots_here", lambda: True)
    available = modules.available
    monkeypatch.setattr(modules, "available", lambda name: name != "notes" and available(name))


@pytest.mark.parametrize(("target", "defaults", "override", "mark", "relaunch"), [
    ("slot", True, None, "30%", "relaunch"),
    ("slot", False, None, "", "off"),
    ("terminal", True, None, "30%", "off"),
    ("terminal", False, None, "", "off"),
    ("headless", True, None, "30%", "off"),
    ("headless", True, "1.5x", "1.5x", "off"),
])
def test_a_hand_fork_uses_the_two_launch_defaults(
        work, harness, no_exec, recyclable_slot, target, defaults, override, mark, relaunch):
    api.launch(request(work, warn_at="1x"))
    if defaults:
        write_presets('[defaults]\nwarn_at = "30%"\nrecycle_at_limit = "relaunch"\n')
    asked = ReplayRequest(row(), fork_of=SID, request_id="r2", target=target,
                          warn_at=override, brief=BRIEF if target == "headless" else None,
                          handoff_to=str(work / "handoff.md") if target == "headless" else None)

    got = api.preview(asked)

    assert (got.values["warn_at"], got.values["recycle_at_limit"]) == (mark, relaunch)
    assert got.env.get("MOXI_USAGE_WARN_AT", "") == mark
    if relaunch == "relaunch":
        assert got.env["MOXI_USAGE_CROSSING_AT"] == mark
    lines = [line for line in got.warnings if line.startswith("recycle_at_limit")]
    assert len(lines) == int(defaults and target != "slot")
    if lines:
        assert lines[0] == presets.RELAUNCH_LEFT_OUT.format(
            problem=f"runs in its {target}, and only a slot launch is relaunched")
    if target == "terminal":
        api.launch(asked)
        assert row("r2").values["recycle_at_limit"] == "off"
        assert "sources" not in row("r2").values
        assert api.REQUESTED_LEFT_OUT not in row("r2").values


def test_a_helper_fork_only_uses_its_own_marks(work, harness, no_exec, recyclable_slot):
    api.launch(request(work, warn_at="1x"))
    write_presets('[defaults]\nwarn_at = "30%"\nrecycle_at_limit = "relaunch"\n')
    child = api.ChildMark(of=SID, name="helper", lifetime="until-report",
                          rows={"warn_at": "1.5x"})
    asked = ReplayRequest(row(), fork_of=SID, request_id="r2", target="slot", child=child)

    got = api.preview(asked)

    assert (got.values["warn_at"], got.values["recycle_at_limit"]) == ("1.5x", "off")
    assert not any(line.startswith("recycle_at_limit") for line in got.warnings)


@pytest.mark.parametrize("left_out", [(), ("recycle_at_limit",)])
def test_run_again_in_a_slot_reconsiders_defaults_the_launcher_left_out(
        work, harness, no_exec, recyclable_slot, monkeypatch, left_out):
    write_presets('[defaults]\nrecycle_at_limit = "relaunch"\nwarn_at = "2x"\n'
                  'stop_at = "3x"\n')
    api.launch(replace(request(work, target="terminal"), left_out=left_out))
    recorded = row()
    assert recorded.values["sources"]["recycle_at_limit"] == presets.LEFT_OUT
    assert recorded.values["sources"]["stop_at"] == presets.LEFT_OUT
    assert recorded.values[api.REQUESTED_LEFT_OUT] == list(left_out)

    handed = pagehandlers.request_of(recorded, slots.links)
    assert handed["leave_out"] == list(left_out)
    older = replace(recorded, values_json=json.dumps({
        k: v for k, v in recorded.values.items() if k != api.REQUESTED_LEFT_OUT}))
    assert pagehandlers.request_of(older, slots.links)["leave_out"] == [
        "recycle_at_limit", "stop_at"]

    # The page resolves the slot it was asked to use. Stub the live slot check only.
    monkeypatch.setattr(targets.Slot, "check", lambda *args, **kwargs: [])
    again = pagehandlers._again_on(handed, "slot", None, slots.links)
    assert not isinstance(again, dict), again
    _, _, resolved, composition, _, _ = again
    assert resolved.values["recycle_at_limit"] == ("off" if left_out else "relaunch")
    assert resolved.values["stop_at"] == ("" if left_out else "3x")
    assert composition.env.get("MOXI_USAGE_CROSSING_AT") == (None if left_out else "2x")


@pytest.mark.parametrize("reason, code", [
    (targets.SPAWN_FAILED, exits.ERROR), (first.NO_READY, exits.ERROR),
    ("exited", exits.ERROR), (targets.TRY_AGAIN, exits.TEMPFAIL),
    ("dropped", exits.REFUSED), ("occupied", exits.REFUSED)])
def test_a_stored_failed_row_exits_by_its_reason(reason, code):
    got = SimpleNamespace(state="failed", reason=reason)
    assert targets.exit_of(got) == code
    assert targets.exit_of(SimpleNamespace(state="first-sent", reason="unconfirmed")) == 0


# -- refusals and their exit codes ---------------------------------------------------------


def write_presets(text: str) -> None:
    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text)


@pytest.mark.parametrize("make, code, kind", [
    (lambda w: LaunchRequest(seat="nobody", cwd=str(w)), 3, presets.UnknownPreset),
    (lambda w: request(w, nothing=1), 2, catalog.BadValue),
    (lambda w: request(w, permission_mode="bypassPermissions"), 3, presets.OffPosture),
    (lambda w: request(w / "missing"), 3, api.NoDirectory),
    (lambda w: request(w, target="headless"), 3, common.NoBrief),
    (lambda w: request(w, brief="x" * (store.CAP + 1)), 3, store.TooLarge),
    (lambda w: request(w, brief_file=str(w / "no-brief.md")), 3, common.Unreadable),
    (lambda w: request(w, harness="codex", sid=None, target="headless", brief="b",
                       approval="on-request"), 3, catalog.NotTaken),
    (lambda w: request(w, harness="codex", sid=None, extra_flags=["--permissions", "p"]),
     3, catalog.PostureFlag),
    (lambda w: LaunchRequest(typed={"extra_flags": ["--session-id", "x"]}, cwd=str(w)), 3,
     catalog.Owned),
    (lambda w: request(w, project="moxi"), 3, presets.NeedsProjects),
])
def test_a_refusal_before_the_row_writes_nothing_and_exits_with_its_code(
        work, harness, no_projects, make, code, kind):
    with pytest.raises(kind) as raised:
        api.launch(make(work))
    assert api.exit_code(raised.value) == code
    assert nothing_written()
    assert harness.runs() == []


def test_a_harness_not_on_path_is_refused_before_the_row(work, monkeypatch):
    monkeypatch.setenv("PATH", str(work))
    with pytest.raises(targets.NoCommand) as raised:
        api.launch(request(work, brief=BRIEF))
    assert api.exit_code(raised.value) == exits.ERROR and raised.value.code == "not-found"
    assert nothing_written()


def test_a_presets_file_that_cant_be_read_exits_2(work, harness):
    write_presets("[seat.a\n")
    with pytest.raises(ConfigError) as raised:
        api.launch(request(work, brief=BRIEF))
    assert api.exit_code(raised.value) == exits.USAGE and nothing_written()


def test_a_session_id_another_launch_holds_is_refused(work, harness, monkeypatch):
    monkeypatch.setattr(targets, "_spawn", lambda argv, **kw: 99)
    api.launch(request(work, target="headless", brief=BRIEF))
    with pytest.raises(store.SessionTaken) as raised:
        api.launch(request(work, rid="r2", target="headless", brief=BRIEF))
    assert api.exit_code(raised.value) == exits.REFUSED and row("r2") is None


def test_a_busy_launch_log_exits_75_and_writes_nothing(work, harness, monkeypatch):
    conn = store.connect()
    conn.execute("BEGIN IMMEDIATE")
    real = store.connect
    monkeypatch.setattr(store, "connect",
                        lambda *a, **kw: real(*a, **{**kw, "timeout": 0.1}))
    try:
        with pytest.raises(store.Busy) as raised:
            api.launch(request(work, target="headless", brief=BRIEF))
    finally:
        conn.rollback()
        conn.close()
    assert api.exit_code(raised.value) == exits.TEMPFAIL
    assert row() is None and harness.runs() == []


@pytest.mark.parametrize("failure", ["error", "value"])
def test_turns_failing_to_give_its_additions_is_a_refusal_before_the_row(
        work, harness, turns, failure):
    (turns.dir / "script.json").write_text(json.dumps({"additions": failure}))
    for call in (api.preview, api.launch):
        with pytest.raises(common.TurnsAdditions) as raised:
            call(request(work, brief=BRIEF))
        assert raised.value.code == "turns-additions"
        assert api.exit_code(raised.value) == exits.REFUSED
        assert "turns could not give this launch its additions" in raised.value.problem
    assert nothing_written() and harness.runs() == []


def test_a_passed_on_permissions_profile_is_refused_from_a_preset_too(work, harness):
    write_presets('[seat.coder]\nharness = "codex"\nextra_flags = ["--permissions", "p"]\n')
    with pytest.raises(catalog.Refused) as raised:
        api.launch(LaunchRequest(seat="coder", cwd=str(work), request_id="r1"))
    assert api.exit_code(raised.value) == exits.REFUSED and nothing_written()


def test_a_launch_with_a_handoff_key_makes_its_handoff_dir_after_the_row(
        work, harness, monkeypatch):
    from moxi_launcher import handoffs

    # Without notes, so the folder is the launcher's own.
    available = handoffs.modules.available
    monkeypatch.setattr(handoffs.modules, "available",
                        lambda name: name != "notes" and available(name))
    handoff_dir = handoffs.own_handoffs_dir(create=False)
    seen = []
    monkeypatch.setattr(targets, "_spawn", lambda argv, **kw: seen.append(
        (row(), handoff_dir.is_dir())) or 99)
    real = handoffs.own_handoffs_dir

    def own_handoffs_dir(env=None, *, create=True):
        if create:
            seen.append(("made", row() is not None))
        return real(env, create=create)

    monkeypatch.setattr(handoffs, "own_handoffs_dir", own_handoffs_dir)
    write_presets('[seat.lead]\ntarget = "headless"\n')
    api.launch(LaunchRequest(seat="lead", typed={"brief": BRIEF}, cwd=str(work),
                             request_id="r1"))
    # Made once the row is written, and there before the session starts.
    assert seen[0] == ("made", True)
    [(started_row, there)] = seen[1:]
    assert started_row.state == "spawning" and there


def test_a_refusal_from_the_composer_leaves_the_handoff_dir_unmade(work, harness):
    from moxi_launcher import handoffs

    write_presets('[seat.lead]\ntarget = "headless"\n')
    with pytest.raises(catalog.Refused):
        api.launch(LaunchRequest(seat="lead", cwd=str(work), request_id="r1"))
    assert nothing_written() and not handoffs.own_handoffs_dir(create=False).exists()


# -- projects ------------------------------------------------------------------------------


@pytest.fixture
def no_projects(monkeypatch):
    """projects not installed, whatever this environment holds."""
    real = modules.available
    monkeypatch.setattr(modules, "available", lambda name: name != "projects" and real(name))


class ProjectsError(Exception):
    def __init__(self, reason, fix=None):
        self.reason, self.fix = reason, fix
        super().__init__(reason)


class NotFound(ProjectsError):
    def __init__(self, key):
        self.key = key
        super().__init__(f"no project is named {key!r}", f"moxi projects add {key}")


class Unreadable(ProjectsError):
    pass


class TooNew(Unreadable):
    pass


class Busy(Unreadable):
    pass


@pytest.fixture
def projects(monkeypatch, work):
    """A fake projects installed, holding `moxi` at `work`; `fake.fail` makes calls raise.
    Only projects is faked: every other module loads as it is installed."""
    fake = SimpleNamespace(fail=None)

    def get(key):
        if fake.fail:
            raise fake.fail
        if key == "moxi":
            return SimpleNamespace(key="moxi", root=str(work), agents=("planner",))
        raise NotFound(key)

    def for_path(path):
        if fake.fail:
            raise fake.fail
        return get("moxi") if path == str(work) else None

    found = modules.Found(name="projects", state=modules.PRESENT,
                          interfaces=frozenset({1}), api=SimpleNamespace(
                              get=get, for_path=for_path, ProjectsError=ProjectsError,
                              NotFound=NotFound, Unreadable=Unreadable, TooNew=TooNew,
                              Busy=Busy))
    real_available, real_load = modules.available, modules.load
    monkeypatch.setattr(modules, "available",
                        lambda name: name == "projects" or real_available(name))
    monkeypatch.setattr(modules, "load", lambda name, interface=None: found
                        if name == "projects" else real_load(name, interface=interface))
    return fake


@pytest.mark.parametrize("fail, kind, code", [
    (None, presets.UnknownProject, exits.REFUSED),
    (Unreadable("the store is damaged", "moxi doctor"), presets.ProjectsUnreadable,
     exits.REFUSED),
    (TooNew("the store is at a newer schema", "upgrade it"), presets.ProjectsUnreadable,
     exits.REFUSED),
    (Busy("the store stayed locked", "try again"), presets.ProjectsBusy, exits.TEMPFAIL),
])
def test_a_project_lookup_that_fails_refuses_the_launch(work, harness, projects, fail,
                                                        kind, code):
    projects.fail = fail
    with pytest.raises(kind) as raised:
        api.launch(request(work, project="nope", brief=BRIEF))
    assert api.exit_code(raised.value) == code
    assert raised.value.hint and nothing_written()
    # check lists the same refusal, and writes nothing either.
    [listed] = api.check(request(work, project="nope", brief=BRIEF))
    assert type(listed) is kind and nothing_written()


def test_a_project_launch_records_its_key(work, harness, projects, monkeypatch):
    monkeypatch.setattr(targets, "_spawn", lambda argv, **kw: 99)
    api.launch(request(work, project="moxi", target="headless", brief=BRIEF))
    assert row().project_key == "moxi" and row().cwd == str(work)


@pytest.fixture
def real_projects(work, tmp_path):
    """The installed projects module, its registry in this test's own home, holding
    `Moxi` at `work` with lead `planner` and agent `builder`, made by its own verbs."""
    projects_cli = pytest.importorskip("moxi_projects.cli", reason="projects is not "
                                       "installed")
    for argv in (["add", "Moxi", "--root", str(work), "--lead", "planner"],
                 ["agents", "add", "Moxi", "builder"]):
        assert projects_cli.main(argv, prog="moxi projects") == 0
    nested = work / "src" / "pkg"
    nested.mkdir(parents=True)
    return SimpleNamespace(key="Moxi", nested=nested, api=modules.load(
        "projects", interface=1).api)


def test_a_launch_through_the_installed_projects_takes_its_key_root_and_agents(
        work, harness, real_projects, monkeypatch):
    monkeypatch.setattr(targets, "_spawn", lambda argv, **kw: 99)
    # A project key, typed in another case: projects' own spelling is recorded.
    resolved = presets.resolve(request(work, project="moxi", target="headless",
                                       brief=BRIEF))
    assert resolved.project_key == "Moxi" and resolved.cwd == str(work)
    assert resolved.agents == ("planner", "builder") and "projects" in resolved.links
    api.launch(request(work, project="moxi", target="headless", brief=BRIEF))
    assert row().project_key == "Moxi" and row().cwd == str(work)
    # A directory inside the project gets the project's key.
    api.launch(request(real_projects.nested, rid="r2", sid="9a8b7c6d-1111-4222-8333-"
                       "444455556666", target="headless", brief=BRIEF))
    assert row("r2").project_key == "Moxi" and row("r2").cwd == str(real_projects.nested)


def test_an_unknown_key_in_the_installed_projects_is_refused_with_its_hint(
        work, harness, real_projects):
    with pytest.raises(presets.UnknownProject) as raised:
        api.launch(request(work, project="nope", brief=BRIEF))
    assert api.exit_code(raised.value) == exits.REFUSED
    assert "moxi projects add nope" in raised.value.hint and nothing_written()


def test_a_projects_store_newer_than_the_installed_projects_is_refused_as_unreadable(
        work, harness, real_projects):
    conn = sqlite3.connect(real_projects.api._store_path())
    conn.execute("PRAGMA user_version = 99")
    conn.close()
    with pytest.raises(presets.ProjectsUnreadable) as raised:
        api.launch(request(work, target="headless", brief=BRIEF))
    assert api.exit_code(raised.value) == exits.REFUSED
    assert "newer" in raised.value.problem and "moxi install projects" in raised.value.hint
    assert nothing_written()


# -- check ---------------------------------------------------------------------------------


def test_check_lists_nothing_for_a_launch_that_can_go(work, harness):
    assert api.check(request(work, brief=BRIEF)) == []
    assert nothing_written()


def test_check_lists_the_live_refusals_and_writes_nothing(work):
    [missing] = api.check(request(work / "gone"))
    assert isinstance(missing, api.NoDirectory) and missing.exit_code == exits.REFUSED
    assert nothing_written()


class DaemonError(Exception):
    """Stands in for comms' DaemonError."""


def fake_comms(monkeypatch, answer):
    """A comms whose `identity_state` answers `answer` (a state, or an error it raises),
    and the asks it was given."""
    if not modules.available("comms"):
        pytest.skip("comms is not installed")
    asked = []

    def identity_state(name, scope=None):
        asked.append((name, scope))
        if isinstance(answer, BaseException):
            raise answer
        return answer

    monkeypatch.setattr(api, "_comms_api", lambda: SimpleNamespace(
        identity_state=identity_state, DaemonError=DaemonError))
    return asked


def state(name, **fields):
    return SimpleNamespace(**{"qualified": "planner@moxi", "state": name, "holder": None,
                              "module": None, "reason": None, **fields})


@pytest.mark.parametrize("answer, words", [
    (state("held", holder="claude session 1234"),
     "identity planner@moxi is held by claude session 1234"),
    (state("held"), "identity planner@moxi is held by a live session"),
    (state("reserved", module="launcher"), "identity planner@moxi is reserved for launcher"),
    (state("reserved"), "identity planner@moxi is reserved, and no module owns it"),
    (state("reserved", registered=True),
     "identity planner@moxi is a send-only name a program registered"),
    (state("retired", reason="planner@moxi is retired: use planner"),
     "identity planner@moxi is retired; comms says: planner@moxi is retired: use planner")])
def test_check_refuses_an_identity_that_is_held_reserved_or_retired(work, monkeypatch,
                                                                    answer, words):
    asked = fake_comms(monkeypatch, answer)
    [taken] = api.check(request(work, identity="planner", scope="moxi"))
    assert asked == [("planner", "moxi")]
    assert isinstance(taken, api.IdentityTaken) and taken.exit_code == exits.REFUSED
    assert taken.problem == words and taken.state == answer.state
    with pytest.raises(api.IdentityTaken):
        api.launch(request(work, identity="planner", scope="moxi"))
    assert nothing_written()


@pytest.mark.parametrize("name", ["free", "standing"])
def test_a_free_or_standing_identity_goes_on(work, monkeypatch, name):
    # A standing name is its standing identity's to bind.
    fake_comms(monkeypatch, state(name))
    assert api.check(request(work, identity="planner", scope="moxi")) == []


def test_a_name_comms_refuses_is_refused_with_comms_words(work, monkeypatch):
    fake_comms(monkeypatch, ValueError("'agent-3' is an agent-N name, which the daemon "
                                       "mints and no launch claims"))
    [refused] = api.check(request(work, identity="agent-3"))
    assert isinstance(refused, api.IdentityRefused) and refused.exit_code == exits.REFUSED
    assert refused.problem == ("comms refuses identity agent-3: 'agent-3' is an agent-N "
                               "name, which the daemon mints and no launch claims")
    with pytest.raises(api.IdentityRefused):
        api.launch(request(work, identity="agent-3"))
    assert nothing_written()


def test_an_answer_comms_cant_read_is_a_try_again_naming_the_daemon(work, monkeypatch):
    fake_comms(monkeypatch, DaemonError("a garbled answer"))
    [refused] = api.check(request(work, identity="planner", scope="moxi"))
    assert isinstance(refused, api.CommsUnanswered)
    assert refused.exit_code == exits.TEMPFAIL and refused.code == "try-again"
    assert "the comms daemon" in refused.problem and "a garbled answer" in refused.problem
    assert refused.hint.startswith("try again")
    assert nothing_written()


@pytest.mark.parametrize("reason", ["comms offline: no daemon socket", None])
def test_an_offline_comms_daemon_is_a_try_again_naming_the_daemon(work, monkeypatch,
                                                                    reason):
    # comms' wrapper exits before the harness starts when it can't reach its daemon.
    fake_comms(monkeypatch, state("offline", reason=reason))
    [refused] = api.check(request(work, identity="planner", scope="moxi"))
    assert isinstance(refused, api.CommsOffline)
    assert refused.exit_code == exits.TEMPFAIL and refused.code == "try-again"
    assert refused.problem == ("the comms daemon can't be asked about identity planner@moxi"
                               + (f": {reason}" if reason else ""))
    assert refused.hint.startswith("try again")
    with pytest.raises(api.CommsOffline):
        api.launch(request(work, identity="planner", scope="moxi"))
    assert nothing_written()


@pytest.mark.skipif(sys.platform == "win32",
                    reason="Windows: comms' wrapper forks, so no wrapped launch runs there "
                           "and the terminal starts no deliverer for one")
def test_a_retried_launch_whose_first_run_holds_the_name_gets_the_stored_outcome(
        work, harness, no_exec, deliverers, monkeypatch):
    first_asks = fake_comms(monkeypatch, state("free"))
    req = request(work, identity="planner", scope="moxi", brief=BRIEF)
    first_ = api.launch(req)
    # The first run's session now holds the name the retry asks for.
    again_asks = fake_comms(monkeypatch, state("held", holder=f"claude session {SID}"))
    again = api.launch(req)
    assert not first_.duplicate and again.duplicate
    assert (again.state, again.exit_code) == (first_.state, first_.exit_code) == (
        "started", exits.OK)
    # Nothing is asked or started again.
    assert first_asks == [("planner", "moxi")] and again_asks == []
    assert len(no_exec) == 1 and len(deliverers) == 1


def test_a_comms_without_the_identity_check_lets_the_wrapper_decide(work, monkeypatch):
    monkeypatch.setattr(api, "_comms_api", lambda: SimpleNamespace())
    assert api._identity_taken("planner", None) is None


# -- scratch -------------------------------------------------------------------------------


#: The name every scratch launch here gets: the shipped template at the tests' one time,
#: with no project and no agent.
SCRATCH_NAME = "20261108-1245"


def test_a_scratch_launch_makes_its_dir_and_never_removes_it(harness, tmp_path):
    req = LaunchRequest(typed={"harness": "codex", "scratch": True, "target": "headless",
                               "brief": BRIEF}, cwd=str(tmp_path), request_id="r9")
    where = common.scratch_dir(SCRATCH_NAME)
    assert not where.exists()
    api.preview(req)
    assert not where.exists()
    result = api.launch(req)
    assert row("r9").values["name"] == SCRATCH_NAME
    assert where.is_dir()
    if os.name == "posix":
        assert stat.S_IMODE(where.stat().st_mode) == 0o700
    run = harness.one()
    assert run["cwd"] == str(where) and "--skip-git-repo-check" in run["argv"]
    assert row("r9").cwd == str(where) and result.exit_code == exits.OK
    targets.sweep(store.connect(), keep_days=0, now=time.time() + 10)
    assert where.is_dir()


def test_a_scratch_launch_given_a_notes_dir_is_refused_by_name(harness, tmp_path):
    # A scratch launch has no notes home, and refuses a notes_dir by name.
    req = LaunchRequest(typed={"harness": "codex", "scratch": True, "target": "headless",
                               "brief": BRIEF, "notes_dir": str(tmp_path / "notes")},
                        cwd=str(tmp_path), request_id="r9")
    with pytest.raises(presets.ScratchNotes) as caught:
        api.preview(req)
    assert (caught.value.code, caught.value.row) == ("scratch-notes", "notes_dir")
    assert caught.value.problem == "a scratch launch keeps no notes, so it takes no notes_dir"
    [refused] = api.check(req)
    assert isinstance(refused, presets.ScratchNotes)
    with pytest.raises(presets.ScratchNotes):
        api.launch(req)
    assert nothing_written("r9") and not common.scratch_dir(SCRATCH_NAME).exists()


def test_a_go_launch_with_no_brief_is_refused_before_anything_is_written(harness,
                                                                          tmp_path):
    # A go launch with no brief is refused on preview and launch, before any row.
    req = LaunchRequest(typed={"harness": "codex", "posture": "go", "target": "headless"},
                        cwd=str(tmp_path), request_id="r9")
    with pytest.raises(presets.PostureBrief) as caught:
        api.preview(req)
    assert caught.value.code == "posture-brief"
    [refused] = api.check(req)
    assert isinstance(refused, presets.PostureBrief)
    with pytest.raises(presets.PostureBrief):
        api.launch(req)
    assert nothing_written("r9")


def test_a_notes_dir_from_the_defaults_is_left_out_of_a_scratch_launch(harness, tmp_path):
    write_presets(f'[defaults]\nnotes_dir = {toml_string(tmp_path / "notes")}\n')
    req = LaunchRequest(typed={"harness": "codex", "scratch": True, "target": "headless",
                               "brief": BRIEF}, cwd=str(tmp_path), request_id="r9")
    assert api.preview(req).values["notes_dir"] == ""


def test_a_scratch_dir_notes_would_give_a_home_is_refused(harness, tmp_path, monkeypatch):
    # The scratch folder is put to the notes resolver, and one that gets a home is refused.
    from moxi import modules

    homes = []

    def handoffs_dir(path, *, create=False, override=None):
        homes.append(path)
        return tmp_path / "notes-home" / "handoffs"

    found = SimpleNamespace(state=modules.PRESENT, ok=True, reason="",
                            api=SimpleNamespace(handoffs_dir=handoffs_dir))
    real, real_load = modules.available, modules.load
    monkeypatch.setattr(modules, "available", lambda name: name == "notes" or real(name))
    monkeypatch.setattr(modules, "load", lambda name, interface=None:
                        found if name == "notes" else real_load(name, interface=interface))
    req = LaunchRequest(typed={"harness": "codex", "scratch": True, "target": "headless",
                               "brief": BRIEF}, cwd=str(tmp_path), request_id="r9")
    with pytest.raises(presets.ScratchNotes) as caught:
        api.preview(req)
    assert (caught.value.code, caught.value.row) == ("scratch-notes", "scratch")
    assert f"resolves to a notes home ({tmp_path / 'notes-home'})" in caught.value.problem
    root = common.scratch_root()
    assert caught.value.hint == (f"keep notes out of {root} (moxi config set notes exclude "
                                 f"--add {root}), or launch in a folder of your own")
    assert homes == [str(common.scratch_dir(SCRATCH_NAME))]
    with pytest.raises(presets.ScratchNotes):
        api.launch(req)
    assert nothing_written("r9") and not common.scratch_dir(SCRATCH_NAME).exists()


#: The scratch parent's checks read a uid and mode bits. On Windows the parent is in the
#: user's own temporary folder, made with an access list, and nothing is read.
POSIX_SCRATCH = pytest.mark.skipif(
    sys.platform == "win32",
    reason="Windows: the scratch parent is checked by no uid, mode or link read")


@POSIX_SCRATCH
def test_scratch_launches_go_under_tmp_scratch_uid_whatever_tmpdir_says(
        tmp_path, monkeypatch, real_scratch_tmp):
    # The launcher's own parent, not the tests' stand-in: names only, nothing made.
    assert real_scratch_tmp == Path("/tmp")
    monkeypatch.setattr(common, "SCRATCH_TMP", real_scratch_tmp)
    for temp in ("/var/tmp", str(tmp_path / "elsewhere")):
        monkeypatch.setenv("TMPDIR", temp)
        assert common.scratch_root() == Path(f"/tmp/scratch-{os.getuid()}")
        assert common.scratch_dir("planner-1") == Path(f"/tmp/scratch-{os.getuid()}/planner-1")


def test_scratch_launches_go_under_temp_by_user_name_where_there_is_no_uid(
        tmp_path, monkeypatch):
    # Windows' parent: `scratch-<user name>` in TEMP (or TMP), the name made plain.
    monkeypatch.delattr(os, "getuid", raising=False)
    monkeypatch.setattr(common.getpass, "getuser", lambda: "Ada Lovelace")
    monkeypatch.setenv("TEMP", str(tmp_path / "temp"))
    assert common.scratch_root() == tmp_path / "temp" / "scratch-Ada_Lovelace"
    monkeypatch.delenv("TEMP")
    monkeypatch.setenv("TMP", str(tmp_path / "tmp2"))
    assert common.scratch_dir("planner-1") == tmp_path / "tmp2" / "scratch-Ada_Lovelace" / "planner-1"


@POSIX_SCRATCH
def test_scratch_launches_go_under_a_parent_of_this_users_own(harness, tmp_path,
                                                              own_scratch_tmp):
    root = common.scratch_root()
    assert root == own_scratch_tmp / f"scratch-{os.getuid()}"
    assert not root.exists()
    req = LaunchRequest(typed={"harness": "codex", "scratch": True, "target": "headless",
                               "brief": BRIEF}, cwd=str(tmp_path), request_id="r9")
    assert api.check(req) == []
    api.launch(req)
    # A missing parent is made private, and the launch's folder in it, by its name.
    assert stat.S_IMODE(root.stat().st_mode) == 0o700 and root.stat().st_uid == os.getuid()
    assert row("r9").cwd == str(root / SCRATCH_NAME)


def test_a_scratch_dir_is_named_by_the_session_name_and_a_second_launch_reuses_it(
        harness, tmp_path):
    typed = {"harness": "codex", "scratch": True, "target": "headless", "brief": BRIEF,
             "name": "spike-1"}
    api.launch(LaunchRequest(typed=typed, cwd=str(tmp_path), request_id="r1"))
    where = common.scratch_root() / "spike-1"
    assert row("r1").cwd == str(where) and where.is_dir()
    (where / "left.txt").write_text("from the first\n")
    api.launch(LaunchRequest(typed=typed, cwd=str(tmp_path), request_id="r2"))
    assert row("r2").cwd == str(where) and (where / "left.txt").exists()


@pytest.mark.parametrize(("name", "dir_name"), [
    ("my spike", "my-spike"), ("../x", "x"), ("a/b", "a-b"), ("..", "launch"),
    (".", "launch"), ("Fix: the  pager!", "fix-the-pager"), ("Foo_Bar", "foo-bar"),
    ("v1.2", "v1-2")])
def test_a_scratch_launch_folds_its_session_name_for_its_dir(
        harness, tmp_path, name, dir_name):
    req = LaunchRequest(typed={"harness": "codex", "scratch": True, "target": "headless",
                               "brief": BRIEF, "name": name}, cwd=str(tmp_path),
                        request_id="r9")
    shown = api.preview(req)
    where = common.scratch_root() / dir_name
    assert (shown.values["name"], shown.values["cwd"]) == (name, str(where))
    api.launch(req)
    # The session keeps its name; only the folder's is folded, and it stays in the parent.
    assert (row("r9").values["name"], row("r9").cwd) == (name, str(where))
    assert where.is_dir() and where.parent == common.scratch_root()


def scratch_request(tmp_path, rid: str = "r9") -> LaunchRequest:
    return LaunchRequest(typed={"harness": "codex", "scratch": True, "target": "headless",
                                "brief": BRIEF}, cwd=str(tmp_path), request_id=rid)


def refused_before_the_row(tmp_path, words: str) -> None:
    [refused] = api.check(scratch_request(tmp_path))
    assert isinstance(refused, api.ScratchRoot) and refused.code == "scratch-root"
    assert refused.exit_code == exits.REFUSED and words in refused.problem
    with pytest.raises(api.ScratchRoot):
        api.launch(scratch_request(tmp_path))
    assert row("r9") is None and not common.scratch_dir(SCRATCH_NAME).exists()


@POSIX_SCRATCH
def test_a_scratch_parent_open_to_other_users_refuses_the_launch_before_the_row(
        harness, tmp_path):
    root = common.scratch_root()
    root.mkdir(mode=0o700)
    root.chmod(0o755)
    refused_before_the_row(tmp_path, "lets other users in (mode 755)")
    # Left as it was: the launcher never takes over a folder it didn't make.
    assert stat.S_IMODE(root.stat().st_mode) == 0o755


@POSIX_SCRATCH
@pytest.mark.usefixtures("needs_symlinks")
def test_a_scratch_parent_that_is_a_link_refuses_the_launch(harness, tmp_path):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir(mode=0o700)
    common.scratch_root().symlink_to(elsewhere)
    refused_before_the_row(tmp_path, "is a symbolic link")
    assert list(elsewhere.iterdir()) == []


@POSIX_SCRATCH
def test_a_scratch_parent_another_user_owns_refuses_the_launch(harness, tmp_path,
                                                              monkeypatch):
    # The folder is the real user's; the launcher is told it runs as another uid.
    other = os.getuid() + 1
    monkeypatch.setattr(os, "getuid", lambda: other)
    common.scratch_root().mkdir(mode=0o700)
    refused_before_the_row(tmp_path, f"is owned by another user (uid {other - 1})")


@POSIX_SCRATCH
@pytest.mark.usefixtures("needs_symlinks")
def test_a_scratch_parent_taken_after_the_check_fails_the_row_and_makes_nothing(
        harness, tmp_path, monkeypatch):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir(mode=0o700)
    real_check = api._check

    def check_then_swap(*args, **kwargs):
        found = real_check(*args, **kwargs)
        common.scratch_root().symlink_to(elsewhere)
        return found

    monkeypatch.setattr(api, "_check", check_then_swap)
    result = api.launch(scratch_request(tmp_path))
    assert result.state == "failed" and result.reason == targets.SPAWN_FAILED
    assert "symbolic link" in result.line and list(elsewhere.iterdir()) == []
    assert harness.runs() == []


def recycling_scratch(monkeypatch, tmp_path, recycle: str) -> LaunchRequest:
    """A scratch slot launch set to recycle at its limit, on an install that offers it."""
    monkeypatch.setattr("moxi_launcher.slots.links", lambda module: True)
    monkeypatch.setattr(catalog, "slots_here", lambda: True)
    return LaunchRequest(typed={"scratch": True, "target": "slot",
                                "recycle_at_limit": recycle},
                         cwd=str(tmp_path), request_id="r9", session_id=SID)


def test_a_scratch_launch_set_to_recycle_itself_is_refused_before_the_row(
        harness, tmp_path, monkeypatch):
    req = recycling_scratch(monkeypatch, tmp_path, "relaunch")
    [refused] = [r for r in api.check(req) if r.code == "scratch-recycle"]
    assert isinstance(refused, api.ScratchRecycle) and refused.exit_code == exits.REFUSED
    assert refused.row == "recycle_at_limit"
    assert refused.problem == "a scratch launch can't recycle itself"
    assert refused.hint == "set recycle_at_limit off, or launch in a directory"
    # Ahead of the target's own checks, so the launch raises it.
    with pytest.raises(api.ScratchRecycle):
        api.launch(req)
    assert row("r9") is None and not common.scratch_dir("r9").exists()


def test_a_scratch_launch_whose_preset_sets_relaunch_is_refused(harness, tmp_path,
                                                                 monkeypatch):
    recycling_scratch(monkeypatch, tmp_path, "off")
    write_presets('[seat.s]\nscratch = true\ntarget = "slot"\n'
                  'recycle_at_limit = "relaunch"\n')
    req = LaunchRequest(seat="s", cwd=str(tmp_path), request_id="r9", session_id=SID)
    assert "scratch-recycle" in {r.code for r in api.check(req)}
    with pytest.raises(api.ScratchRecycle):
        api.launch(req)
    assert row("r9") is None and not common.scratch_dir("r9").exists()


def test_a_scratch_launch_holds_a_defaults_relaunch_off(harness, tmp_path, monkeypatch):
    monkeypatch.setattr("moxi_launcher.slots.links", lambda module: module != "comms")
    write_presets('[defaults]\nrecycle_at_limit = "relaunch"\n')
    req = scratch_request(tmp_path)
    assert api.check(req) == []
    result = api.launch(req)
    assert presets.RELAUNCH_LEFT_OUT.format(
        problem="is a codex launch, and only a Claude session can be exited and "
                "relaunched") in result.warnings
    assert row("r9").values["recycle_at_limit"] == "off"
    assert row("r9").values["sources"]["recycle_at_limit"] == presets.LEFT_OUT


def test_a_scratch_launch_set_off_is_not_refused(harness, tmp_path, monkeypatch):
    req = recycling_scratch(monkeypatch, tmp_path, "off")
    assert "scratch-recycle" not in {r.code for r in api.check(req)}


def test_a_launch_outside_a_scratch_may_recycle_itself(harness, work, monkeypatch):
    monkeypatch.setattr("moxi_launcher.slots.links", lambda module: True)
    monkeypatch.setattr(catalog, "slots_here", lambda: True)
    req = request(work, target="slot", recycle_at_limit="relaunch")
    assert "scratch-recycle" not in {r.code for r in api.check(req)}


# -- the run-log sweep ---------------------------------------------------------------------


def runs_file(name: str, data: bytes | str = "x\n", *, age_days: float = 0) -> Path:
    runs_dir = targets.runs_dir()
    runs_dir.mkdir(parents=True, exist_ok=True)
    path = runs_dir / name
    path.write_bytes(data.encode() if isinstance(data, str) else data)
    if age_days:
        then = time.time() - age_days * 86400
        os.utime(path, (then, then))
    return path


def running_row(conn, rid: str) -> None:
    store.insert(conn, request_id=rid, by="ann", harness="codex", target="headless",
                 cwd="/work", values={}, argv=["codex"], env={}, posture="")
    me = proc.identity(os.getpid())
    store.set_state(conn, rid, "started", pid=me.pid, pid_started=me.started)


def test_the_sweep_removes_old_run_files_and_keeps_the_rest():
    old_log = runs_file("old.log", age_days=31)
    old_prompt = runs_file("old.prompt.md", age_days=31)
    new_log = runs_file("new.log", age_days=29)
    other = runs_file("notes.txt", age_days=90)
    conn = store.connect()
    running_row(conn, "live")
    live = runs_file("live.log", age_days=31)
    swept = targets.sweep(conn, keep_days=30)
    assert sorted(swept.removed) == ["old.log", "old.prompt.md"]
    assert not old_log.exists() and not old_prompt.exists()
    assert new_log.exists() and other.exists() and live.exists()


def test_the_sweep_reads_how_long_to_keep_from_the_settings():
    runs_file("a.log", age_days=31)
    assert targets.sweep().removed == ("a.log",)


def test_the_sweep_cuts_a_long_run_log_from_the_front():
    lines = b"".join(b"line %06d\n" % i for i in range(300))
    path = runs_file("big.log", lines)
    swept = targets.sweep(cap=1000, keep_days=30)
    assert swept.cut == ("big.log",)
    kept = path.read_bytes()
    assert len(kept) <= 1000
    head, _, rest = kept.partition(b"\n")
    assert head.startswith(b"[the launcher cut ")
    assert head.endswith(b" bytes from the front of this log]")
    assert rest.endswith(b"line 000299\n") and rest.startswith(b"line ")
    assert lines.endswith(rest)
    assert int(head.split()[3]) == len(lines) - len(rest)
    if os.name == "posix":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    # A log at or under the cap, and a prompt file of any size, are left as they are.
    small = runs_file("small.log", b"y" * 1000)
    prompt = runs_file("p.prompt.md", b"z" * 5000)
    assert targets.sweep(cap=1000, keep_days=30).cut == ()
    assert small.stat().st_size == 1000 and prompt.stat().st_size == 5000


def test_the_sweep_leaves_the_log_of_a_launch_still_running():
    conn = store.connect()
    running_row(conn, "live")
    path = runs_file("live.log", b"x" * 5000)
    assert targets.sweep(conn, cap=1000, keep_days=30).cut == ()
    assert path.stat().st_size == 5000
    # Once its process is gone, the next sweep cuts it.
    store.set_facts(conn, "live", pid_started=1.0)
    assert targets.sweep(conn, cap=1000, keep_days=30).cut == ("live.log",)


def test_the_sweep_removes_old_skills_settings_files_and_keeps_the_rest():
    held = targets.skills_dir()
    held.mkdir(parents=True)
    old, fresh = held / f"{'a' * 64}.json", held / f"{'b' * 64}.json"
    other = held / "notes.json"
    then = time.time() - 31 * 86400
    for path in (old, fresh, other):
        path.write_text("{}\n", encoding="utf-8")
    for path in (old, other):
        os.utime(path, (then, then))
    swept = targets.sweep(keep_days=30)
    assert swept.removed == (f"{skills.SETTINGS_DIR}/{old.name}",)
    assert not old.exists() and fresh.exists() and other.exists()
    assert not targets.runs_dir().exists()


def test_the_sweep_with_no_runs_dir_does_nothing():
    assert targets.sweep() == targets.Swept()
    assert not targets.runs_dir().exists()


def test_a_launch_runs_the_sweep_and_caps_a_run_log_at_8_mib(work, harness, monkeypatch):
    monkeypatch.setattr(targets, "_spawn", lambda argv, **kw: 99)
    big = runs_file("earlier.log", b"o" * 100 + b"\n" + b"x" * (9 * 1024 * 1024))
    stale = runs_file("earlier.prompt.md", age_days=40)
    api.launch(request(work, target="headless", brief=BRIEF))
    assert big.stat().st_size <= targets.LOG_CAP == 8 * 1024 * 1024
    assert not stale.exists()


def test_a_refused_launch_runs_no_sweep(work):
    stale = runs_file("earlier.log", age_days=40)
    with pytest.raises(common.NoBrief):
        api.launch(request(work, target="headless"))
    assert stale.exists()


# -- the announcement ----------------------------------------------------------------------


def test_the_api_module_is_the_announced_one():
    found = modules.load("launcher")
    assert found.state == modules.PRESENT, found.reason
    assert found.api is api
    for name in ("launch", "check", "preview", "LaunchRequest", "LaunchResult"):
        assert hasattr(found.api, name)


@pytest.mark.parametrize("rid", ["../x", "a/b", "..", ".", "r 1"])
def test_a_request_id_that_is_not_a_plain_name_is_refused_before_anything(
        harness, tmp_path, rid):
    temp = Path(common.scratch_root()).parent
    before = stat.S_IMODE(temp.stat().st_mode)
    [refused] = api.check(scratch_request(tmp_path, rid))
    assert isinstance(refused, catalog.BadValue) and refused.row == "request_id"
    assert refused.exit_code == exits.USAGE
    with pytest.raises(catalog.BadValue):
        api.launch(scratch_request(tmp_path, rid))
    assert not store.path().exists() and harness.runs() == []
    # Nothing outside the launcher's own folders is touched.
    assert stat.S_IMODE(temp.stat().st_mode) == before
    assert not common.scratch_root().exists()


def test_the_scratch_dir_of_any_name_is_folded_into_the_parent():
    root = common.scratch_root()
    for name, dir_name in (("../x", "x"), ("a/b", "a-b"), ("a\\b", "a-b"),
                           ("..", "launch"), (".", "launch"), ("", "launch"),
                           ("-/-", "launch"), ("My Spike", "my-spike"),
                           ("x" * 70 + " y", "x" * 63), ("r-1.a_b", "r-1-a-b"),
                           ("Foo_Bar", "foo-bar"), ("_", "launch"),
                           ("planner-1", "planner-1")):
        assert common.scratch_dir(name) == root / dir_name


def test_preview_refuses_a_request_id_that_is_not_a_plain_name_as_launch_does(tmp_path):
    with pytest.raises(catalog.BadValue) as refused:
        api.preview(scratch_request(tmp_path, "../x"))
    assert refused.value.row == "request_id" and refused.value.exit_code == exits.USAGE


def test_a_request_keeps_its_rows_left_out_once_its_ids_are_minted():
    ids = api._with_ids(api.LaunchRequest(typed={"effort": "high"}, left_out=("model",)),
                        "claude")
    assert tuple(ids.left_out) == ("model",) and ids.request_id and ids.session_id


def test_a_preview_names_the_text_in_words_and_a_run_rewrites_it(work):
    asked = LaunchRequest(extra=("one task", "other task"),
                          extra_source="the command line", cwd=str(work))
    with pytest.raises(catalog.PassedPrompt) as caught:
        api.preview(asked)
    assert caught.value.rewritten is None
    assert "one task" in caught.value.problem and "other task" in caught.value.problem
    with pytest.raises(catalog.PassedPrompt) as caught:
        api.launch(asked)
    assert caught.value.rewritten is not None


def test_a_quoted_prompt_gets_no_windows_command(work, monkeypatch):
    monkeypatch.setattr(api.sys, "platform", "win32")
    asked = LaunchRequest(extra=('fix the "two words" bug',),
                          extra_source="the command line", cwd=str(work))
    with pytest.raises(catalog.PassedPrompt) as caught:
        api.launch(asked)
    assert caught.value.rewritten is None
    assert "--brief-file" in caught.value.hint


@pytest.mark.parametrize("kind", ["relaunch", "resume", "fork"])
def test_a_replay_of_a_recorded_word_the_launcher_cannot_judge(
        work, harness, no_exec, kind):
    api.launch(request(work, brief=BRIEF, extra_flags=["--verbose"]))
    old = row()
    values = dict(old.values)
    kept_flag = sorted(catalog.UNJUDGED_FLAGS["claude"])[0]
    values["extra_flags"] = ["--settings", '{"permissions": {"defaultMode": "plan"}}',
                             kept_flag, "--verbose"]
    old = replace_recorded_values("r1", values)
    fields = {
        "relaunch": {"relaunch_of": "r1"},
        "resume": {"resume_of": "r1", "session_id": SID},
        "fork": {"fork_of": SID, "target": "terminal"},
    }[kind]
    resolved = api._resolve(ReplayRequest(old, request_id="r2", **fields))
    assert "--settings" not in resolved.values["extra_flags"]
    assert kept_flag in resolved.values["extra_flags"]
    assert resolved.passed_words_left_out == 2
    kept_lines = [line for line in resolved.warnings if "is kept as" in line]
    assert kept_lines and kept_flag in kept_lines[0]


def test_a_launch_prints_and_records_each_word_it_cannot_judge(work, harness, no_exec):
    flag = sorted(catalog.UNJUDGED_FLAGS["claude"])[0]
    asked = LaunchRequest(typed={"brief": BRIEF, "extra_flags": [flag]},
                          off_posture=True, cwd=str(work), request_id="r1",
                          session_id=SID, actor="ann")
    result = api.launch(asked)
    assert any(flag in line for line in result.warnings)
    composition = api.preview(asked)
    assert any(flag in line for line in composition.warnings)
    conn = store.connect(create=False)
    try:
        events = [event for event in store.events(conn, "r1")
                  if event.kind == api.PASSED_WORDS_UNJUDGED]
    finally:
        conn.close()
    assert events and flag in events[0].detail["words"]


def test_the_settings_a_launch_was_judged_on_are_the_ones_it_gets(work, tmp_path):
    given = tmp_path / "given.json"
    given.write_text('{"apiKeyHelper": "helper"}', encoding="utf-8")
    presets.path().parent.mkdir(parents=True, exist_ok=True)
    presets.path().write_text(
        f"[project.helper]\nsettings = {toml_string(given)}\n", encoding="utf-8")
    requests = (
        LaunchRequest(typed={"settings": str(given)}, cwd=str(work), request_id="r7"),
        LaunchRequest(project_preset="helper", cwd=str(work), request_id="r8"),
        LaunchRequest(extra=("--settings", str(given)), cwd=str(work), request_id="r9"),
    )
    for request_ in requests:
        composition = api.preview(request_)
        assert composition.settings_file is not None
        assert composition.settings_file.path != str(given)
        assert json.loads(composition.settings_file.text)["apiKeyHelper"] == "helper"
        argv = list(composition.argv)
        assert str(given) not in argv
        assert composition.settings_file.path in argv


# -- the rows a launch takes on its target ------------------------------------------------

@pytest.fixture
def toy_acp(monkeypatch):
    """The toy plain harness with an `acp` mode whose `links` add comms, turns and cache,
    with comms, slots and projects installed."""
    from test_catalog_fields import ACP_MODE, no_acp_reads

    import launcher_plain_kit as kit

    meta = ACP_MODE.replace('"projects", "comms"]', '"projects", "comms", "turns", "cache"]')
    kit.install(monkeypatch, meta=meta)
    no_acp_reads(monkeypatch)
    monkeypatch.setattr(presets, "acp_profile", lambda _harness: object())
    monkeypatch.setattr(slots, "links", lambda name: name in {"comms", "projects", "slots"})
    monkeypatch.setattr(api, "_identity_taken", lambda name, scope, replacing=None: None)


def toy_request(work: Path, *argv: str) -> LaunchRequest:
    parsed = catalog.parse(["--harness", "toy", *argv], "toy")
    return LaunchRequest(typed=dict(parsed.values), cwd=str(work), request_id="r1",
                         actor="ann")


def test_a_preview_refuses_a_slot_launch_the_rows_its_target_doesnt_take(toy_acp, work):
    from moxi_launcher.compose import plain

    with pytest.raises(catalog.NeedsModule) as caught:
        api.preview(toy_request(work, "--target", "slot", "--slot", "1", "--director", "d"))
    assert (caught.value.problem, caught.value.hint) == (
        "director is not taken by toy launches",
        "leave director out: a toy launch uses slots, projects")
    with pytest.raises(plain.NotCarried) as caught:
        api.preview(toy_request(work, "--target", "slot", "--slot", "1", "--identity", "x"))
    assert caught.value.problem == ("toy launches take no comms name here: only a "
                                    "session on Moxi's own screen (--target acp) takes it")
    assert nothing_written()


def test_a_replayed_option_row_is_judged_on_the_replayed_launchs_target(monkeypatch,
                                                                        toy_acp):
    # `director`, since no ACP launch takes a cache-timer row, whatever its links.
    monkeypatch.setattr(slots, "links", lambda name: True)
    values = {"director": "ann"}
    assert api._unoffered_option("toy", "acp", values, "director") is None
    assert values == {"director": "ann"}
    said = api._unoffered_option("toy", "slot", values, "director")
    assert said == "director ann is not applied: director is not taken by toy launches"
    assert values == {"director": catalog.row("toy", "director").default}
