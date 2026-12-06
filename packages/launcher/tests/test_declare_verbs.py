"""The declare check in the verbs: `run` and `queue add` of an agent job refuse an agent's
launch with no `--declaration` while `declare_guard.enabled` is on and comms can be asked,
writing nothing; a command job, a process with no tool mark, the setting off and comms
absent let it through, and so do the launches the launcher makes itself."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import exit as exits
from moxi import harnesses
from moxi.paths import Layout

import launcher_fake_turns as fake_turns
from launcher_fake_harness import Harness
from moxi_launcher import (api, catalog, cli, declare, declare_guard, presets, queue, queue_store,
                           store, targets, tick)
from moxi_launcher.api import LaunchRequest, ReplayRequest

SID = "5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f"
SID2 = "0b1c2d3e-4f50-4617-8899-aabbccddeeff"
#: A comms that can be asked about a name, and says each is free.
ASKS = SimpleNamespace(identity_state=lambda name, scope=None: SimpleNamespace(
    state="free", qualified=name, holder=None))
#: Every tool mark a shipped harness row names.
TOOL_MARKS = frozenset(mark for row in harnesses.built_in().values() for mark in row.tool_marks)


@pytest.fixture(autouse=True)
def no_turns(monkeypatch):
    fake_turns.hide(monkeypatch)


@pytest.fixture(autouse=True)
def started_with(monkeypatch):
    """Set the tool marks the check reads this process's start environment as holding:
    none at first, as in your own terminal, whatever the test run's own marks."""

    def put(*marks: str) -> None:
        monkeypatch.setattr(declare_guard, "agent_marks", lambda: tuple(marks))

    put()
    return put


@pytest.fixture
def comms(monkeypatch):
    """comms installed and askable, as the check reads it."""
    monkeypatch.setattr(presets, "comms_api", lambda: ASKS)
    return ASKS


@pytest.fixture
def check_on():
    path = Layout("launcher").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("[declare_guard]\nenabled = true\n", encoding="utf-8")


@pytest.fixture
def harness(tmp_path, monkeypatch) -> Harness:
    return Harness.on_path(tmp_path, monkeypatch)


@pytest.fixture
def work(tmp_path) -> Path:
    path = tmp_path / "work"
    path.mkdir()
    return path


@pytest.fixture
def no_exec(monkeypatch):
    seen = []
    monkeypatch.setattr(targets, "_execve", lambda command, argv, env: seen.append(argv))
    here = os.getcwd()
    yield seen
    os.chdir(here)


@pytest.fixture
def seat(harness):
    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text('[seat.ops-lead]\nharness = "claude"\n')
    return "ops-lead"


@pytest.fixture
def brief(tmp_path) -> Path:
    path = tmp_path / "fix-typo.md"
    path.write_text("Fix the typo.\n")
    return path


@pytest.fixture
def quiet_queue(monkeypatch):
    monkeypatch.setattr(queue, "_comms_installed", lambda comms: False)
    monkeypatch.setattr(tick, "_settings", lambda: {"queue.enabled": True})


def launches() -> list:
    conn = store.connect()
    try:
        return list(store.log(conn, limit=10))
    finally:
        conn.close()


def jobs() -> list:
    conn = store.connect()
    try:
        return [job for job in queue_store.jobs(conn) if not job.ended]
    finally:
        conn.close()


# -- the check itself ----------------------------------------------------------------------

def test_an_agent_with_no_declaration_is_refused_in_the_refusal_s_words():
    with pytest.raises(declare.Undeclared) as caught:
        declare_guard.refuse_undeclared(None, marks=("CLAUDECODE",), enabled=True,
                                        comms=ASKS)
    assert caught.value.problem == declare_guard.REFUSAL
    assert "moxi launcher declare" in caught.value.problem
    assert (caught.value.code, caught.value.exit_code) == ("no-declaration", exits.REFUSED)


@pytest.mark.parametrize("declaration, marks, enabled, comms_api", [
    ("4be1a07c93d2", ("CLAUDECODE",), True, ASKS),
    (None, (), True, ASKS),
    (None, ("CODEX_THREAD_ID",), False, ASKS),
    (None, ("CLAUDECODE",), True, None),
    (None, ("CLAUDECODE",), True, SimpleNamespace()),
], ids=["declared", "no-mark", "setting-off", "comms-absent", "comms-cant-be-asked"])
def test_what_the_check_lets_through(declaration, marks, enabled, comms_api):
    declare_guard.refuse_undeclared(declaration, marks=marks, enabled=enabled,
                                    comms=comms_api)


def test_your_own_terminal_reads_neither_the_setting_nor_comms(monkeypatch):
    from moxi_launcher import settings

    monkeypatch.setattr(settings, "current", lambda: pytest.fail("setting read"))
    monkeypatch.setattr(presets, "comms_api", lambda: pytest.fail("comms read"))
    declare_guard.refuse_undeclared(None, marks=())


def _marks_read_by_a_process_started_with(*marks: str) -> str:
    env = {name: value for name, value in os.environ.items()
           if name.upper() not in {mark.upper() for mark in TOOL_MARKS}}
    env.update(dict.fromkeys(marks, "1"))
    done = subprocess.run(
        [sys.executable, "-c",
         "from moxi_launcher import declare_guard; print(declare_guard.agent_marks())"],
        env=env, capture_output=True, text=True, timeout=120, check=True)
    return done.stdout.strip()


@pytest.mark.parametrize("mark", ["CLAUDECODE", "CODEX_THREAD_ID", "OPENCODE"])
def test_an_agent_is_told_by_the_harness_table_s_tool_marks(mark):
    assert mark in TOOL_MARKS
    assert _marks_read_by_a_process_started_with() == "()"
    assert _marks_read_by_a_process_started_with(mark) == repr((mark,))


def test_the_setting_is_read_where_the_caller_is_an_agent(check_on, comms, started_with):
    declare_guard.refuse_undeclared(None)
    started_with("CLAUDECODE")
    with pytest.raises(declare.Undeclared):
        declare_guard.refuse_undeclared(None)


def test_the_setting_ships_off(comms, started_with):
    started_with("CLAUDECODE")
    declare_guard.refuse_undeclared(None)


# -- run -----------------------------------------------------------------------------------

def test_run_by_an_agent_with_no_declaration_is_refused_writing_nothing(
        work, seat, no_exec, check_on, comms, started_with, capsys, monkeypatch):
    monkeypatch.chdir(work)
    started_with("CLAUDECODE")
    assert cli.main(["run", "--seat", "ops-lead"]) == exits.REFUSED
    err = capsys.readouterr().err
    assert declare_guard.REFUSAL in err and "[no-declaration]" in err
    assert launches() == [] and no_exec == []


@pytest.mark.parametrize("mark", ["CLAUDECODE", "CODEX_THREAD_ID"])
def test_the_check_is_made_however_the_agent_ran_the_verb(
        work, seat, no_exec, check_on, comms, started_with, monkeypatch, mark):
    """A variable, a substitution or a script file all end in this process; only its start
    environment's marks count."""
    monkeypatch.chdir(work)
    started_with(mark)
    monkeypatch.setattr(api, "launch", lambda *a, **kw: pytest.fail("launched"))
    assert cli.main(["run", "--seat", "ops-lead"]) == exits.REFUSED


@pytest.fixture
def launched(monkeypatch) -> list:
    """`api.launch` as a stand-in that keeps each request and says it launched."""
    asked: list = []

    def launch(request, *, warn=None, env=None):
        asked.append(request)
        return SimpleNamespace(exit_code=exits.OK, line="launched", outcome=None)

    monkeypatch.setattr(api, "launch", launch)
    return asked


def test_run_in_your_own_terminal_launches(work, seat, check_on, comms, launched,
                                           monkeypatch):
    monkeypatch.chdir(work)
    assert cli.main(["run", "--seat", "ops-lead"]) == exits.OK
    assert [r.seat for r in launched] == ["ops-lead"]


def test_run_by_an_agent_with_the_setting_off_launches(work, seat, comms, launched,
                                                       started_with, monkeypatch):
    monkeypatch.chdir(work)
    started_with("CLAUDECODE")
    assert cli.main(["run", "--seat", "ops-lead"]) == exits.OK
    assert len(launched) == 1


def test_run_by_an_agent_without_comms_launches(work, seat, check_on, launched,
                                                started_with, monkeypatch):
    monkeypatch.setattr(presets, "comms_api", lambda: None)
    monkeypatch.chdir(work)
    started_with("CLAUDECODE")
    assert cli.main(["run", "--seat", "ops-lead"]) == exits.OK
    assert len(launched) == 1


def test_run_by_an_agent_with_a_declaration_goes_on_to_its_check(
        work, seat, check_on, comms, launched, started_with, monkeypatch):
    monkeypatch.chdir(work)
    started_with("CLAUDECODE")
    assert cli.main(["run", "--seat", "ops-lead", "--declaration", "4be1a07c93d2"]) \
        == exits.OK
    assert [r.declaration for r in launched] == ["4be1a07c93d2"]


@pytest.fixture
def launched_on(monkeypatch) -> list:
    """`api.launch_on` as a stand-in that keeps each machine and its words."""
    asked: list = []

    def launch_on(machine, words, *, brief=None, request_id=None):
        asked.append((machine, tuple(words)))
        return SimpleNamespace(out=("launched",), err=(), exit_code=exits.OK)

    monkeypatch.setattr(api, "launch_on", launch_on)
    return asked


def test_run_on_another_machine_by_an_agent_with_no_declaration_is_refused(
        check_on, comms, started_with, launched_on, capsys):
    started_with("CLAUDECODE")
    assert cli.main(["run", "--machine", "box-a", "--harness", "claude", "--target",
                     "headless", "--brief", "hi"]) == exits.REFUSED
    err = capsys.readouterr().err
    assert declare_guard.REFUSAL in err and "[no-declaration]" in err
    assert launched_on == []


@pytest.mark.parametrize("words, marks", [
    (["--declaration", "4be1a07c93d2"], ("CLAUDECODE",)),
    (["--declaration=4be1a07c93d2"], ("CLAUDECODE",)),
    ([], ()),
])
def test_run_on_another_machine_declared_or_in_your_own_terminal_goes_on(
        check_on, comms, started_with, launched_on, words, marks):
    started_with(*marks)
    assert cli.main(["run", "--machine", "box-a", "--brief", "hi", *words]) == exits.OK
    assert launched_on == [("box-a", ("--brief", "hi", *words))]


def test_a_declaration_after_the_double_dash_is_not_the_launch_s(
        check_on, comms, started_with, launched_on, capsys):
    started_with("CLAUDECODE")
    assert cli.main(["run", "--machine", "box-a", "--brief", "hi", "--",
                     "--declaration", "4be1a07c93d2"]) == exits.REFUSED
    assert "[no-declaration]" in capsys.readouterr().err
    assert launched_on == []


def test_run_help_is_not_refused(check_on, comms, started_with, capsys):
    started_with("CLAUDECODE")
    with pytest.raises(SystemExit) as caught:
        cli.main(["run", "--help"])
    assert caught.value.code == 0
    assert "[no-declaration]" not in capsys.readouterr().err


def test_the_launcher_s_own_launches_are_not_refused(work, seat, no_exec, check_on, comms,
                                                    started_with, monkeypatch):
    """The tick, a relaunch, keep-warm, a recycle, a resume and a fired child call
    `api.launch`, which never makes the check."""
    started_with("CLAUDECODE")
    checked = []
    monkeypatch.setattr(declare_guard, "refuse_undeclared",
                        lambda *a, **kw: checked.append(a))
    first = LaunchRequest(seat="ops-lead", cwd=str(work), request_id="r1", session_id=SID,
                          actor="queue")
    api.launch(first)
    conn = store.connect()
    try:
        row = store.get(conn, "r1")
    finally:
        conn.close()
    assert row is not None
    api.launch(ReplayRequest(row, relaunch_of="r1", request_id="r2", actor="ann"))
    assert checked == []


# -- queue add -----------------------------------------------------------------------------

def test_queue_add_of_an_agent_job_by_an_agent_is_refused_writing_nothing(
        brief, check_on, comms, started_with, quiet_queue, capsys):
    started_with("CLAUDECODE")
    assert cli.main(["queue", "add", "--brief-file", str(brief)]) == exits.REFUSED
    assert "[no-declaration]" in capsys.readouterr().err
    assert jobs() == []


def test_queue_add_of_an_agent_job_in_your_own_terminal_is_queued(
        brief, check_on, comms, quiet_queue):
    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text('[rotation.claude]\nharness = "claude"\n')
    assert cli.main(["queue", "add", "--brief-file", str(brief)]) == exits.OK
    assert [j.job_id for j in jobs()] == ["fix-typo-1"]


def test_queue_add_of_a_command_job_by_an_agent_is_queued(
        tmp_path, check_on, comms, started_with, quiet_queue):
    started_with("CLAUDECODE")
    assert cli.main(["queue", "add", "--id", "build-docs", "--command", "--",
                     sys.executable, "-c", "pass"]) == exits.OK
    assert [j.job_id for j in jobs()] == ["build-docs"]


def test_again_of_a_command_job_by_an_agent_is_queued(
        tmp_path, check_on, comms, started_with, quiet_queue):
    said = queue.add(queue.Asked(command=True, argv=(sys.executable, "-c", "pass"),
                                 job_id="build-docs", caller_cwd=str(tmp_path)))
    conn = store.connect()
    try:
        job = queue_store.find(conn, said.data["job"]["job_id"])
        queue_store.update(conn, job.seq, state="done")
    finally:
        conn.close()
    started_with("CLAUDECODE")
    assert cli.main(["queue", "add", "--again", "build-docs", "--id", "build-docs-2"]) \
        == exits.OK
    assert [j.job_id for j in jobs()] == ["build-docs-2"]


def test_the_tick_launches_a_queued_job_with_no_declaration_from_an_agent_s_process(
        brief, tmp_path, check_on, comms, started_with, quiet_queue, monkeypatch):
    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text('\n[rotation.lane-a]\nharness = "claude"\nmax_running = 1\n'
                    '\n[rotation.lane-a.limit]\nmarks = [{ window = "5h", percent = 90 }]\n')
    work_dir = tmp_path / "job-work"
    work_dir.mkdir()
    queue.add(queue.Asked(brief_file=str(brief), job_id="fix-typo", cwd=str(work_dir),
                          caller_cwd=str(tmp_path)))
    started_with("CLAUDECODE")
    checked = []
    monkeypatch.setattr(declare_guard, "refuse_undeclared",
                        lambda *a, **kw: checked.append(a))
    asked = []

    def launch(request, *, env=None):
        asked.append(request)
        raise catalog.BadValue("model", "no such model", "stop after the launch was asked")

    room = SimpleNamespace(
        room=lambda harness, rule: {"has_room": True, "wrap": False, "reason": "room",
                                    "why": "room"},
        check_rule=lambda harness, rule: [], windows=lambda harness: ("5h",))
    tick.tick(room_api=room, teller=None, launch=launch)
    assert [r.declaration for r in asked] == [None]
    assert checked == []
