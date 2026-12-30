"""What a project leaves out of its agents' start: projects' list joins the launch's own
`start_text_off`, which can only add to it; `start_text_off = []` brings none back; the
launcher's own entry in a project's list is passed over and the launch goes on; every road
(a run, a queued run, a child, a resume and a relaunch) reads the list as it is then; and
a projects too old, none, or one whose config can't be read leaves nothing out. A preview
names what comes from the project, and the passed-over launcher in one line."""

from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import modules
from moxi.paths import Layout

import launcher_fake_turns as fake_turns
import launcher_starts as starts
from launcher_fake_harness import Harness
from moxi_launcher import api, catalog, cli, fork, presets, start_text, store
from moxi_launcher.api import LaunchRequest, ReplayRequest
from moxi_launcher.compose import common

SID = "5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f"
BRIEF = "Read the design and start the build."
ROW, PROJECT_ROW = start_text.ROW, start_text.PROJECT_ROW
OFF_ENV = "MOXI_TURNS_START_TEXT_OFF"


@pytest.fixture
def no_turns(monkeypatch):
    """The installed turns hidden, for a launch: a test that previews keeps it."""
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
def no_exec(monkeypatch, no_turns):
    """The terminal's start stood in for, with turns hidden: records what it was
    handed."""
    seen = []
    starts.stand_in(monkeypatch, lambda command, argv, env, cwd: seen.append(
        {"command": command, "argv": argv, "env": env}))
    here = os.getcwd()
    yield seen
    os.chdir(here)


@pytest.fixture
def project(work):
    """The installed projects, its registry and config in this test's own home, holding
    `Kestrel` at `work`; `leave_out` writes the names it leaves out."""
    projects_cli = pytest.importorskip("moxi_projects.cli", reason="projects is not "
                                       "installed")
    assert projects_cli.main(["add", "Kestrel", "--root", str(work)],
                             prog="moxi projects") == 0
    config = Layout("projects").config_dir() / "config.toml"

    def leave_out(*names: str) -> None:
        config.parent.mkdir(parents=True, exist_ok=True)
        config.write_text("[packages.left_out_by_project]\nKestrel = "
                          f"{json.dumps(list(names))}\n", encoding="utf-8")

    return SimpleNamespace(key="Kestrel", leave_out=leave_out, config=config)


def row(rid: str) -> store.LaunchRow:
    conn = store.connect(create=False)
    try:
        found = store.get(conn, rid)
    finally:
        conn.close()
    assert found is not None
    return found


def launch(work: Path, rid: str = "r1", **fields) -> api.LaunchResult:
    typed = {"brief": BRIEF, **fields.pop("typed", {})}
    return api.launch(LaunchRequest(typed=typed, cwd=str(work), request_id=rid,
                                    session_id=SID if rid == "r1" else None, actor="ann",
                                    **fields))


def stamp(monkeypatch, values) -> list[str] | None:
    """What a launch of `values` stamps under turns' variable, with a turns that takes it."""
    real = modules.load
    turns_api = SimpleNamespace(START_TEXT_OFF_ENV=OFF_ENV)

    def load(name, *, interface=None):
        if name == "turns":
            return SimpleNamespace(ok=True, api=turns_api, state=modules.PRESENT,
                                   session_env={}, reason="")
        return real(name, interface=interface)

    with monkeypatch.context() as patched:
        patched.setattr(modules, "load", load)
        got = common.option_stamps(values)
    return json.loads(got[OFF_ENV]) if OFF_ENV in got else None


def projects_as(monkeypatch, found) -> None:
    """projects at interface 5 as `modules.load` gives it: `found` is its API, or None for
    a projects that doesn't offer the interface."""
    real = modules.load

    def load(name, *, interface=None):
        if name == "projects" and interface == start_text.PROJECTS_INTERFACE:
            if found is None:
                return SimpleNamespace(ok=False, api=None, state="old", session_env={},
                                       reason="too old")
            return SimpleNamespace(ok=True, api=found, state=modules.PRESENT,
                                   session_env={}, reason="")
        return real(name, interface=interface)

    monkeypatch.setattr(modules, "load", load)


# -- the names -----------------------------------------------------------------------------


def test_the_projects_names_join_the_launchs_own_each_once():
    values = {ROW: ["comms", "notes"], PROJECT_ROW: ["machines", "notes"]}
    assert start_text.names(values) == ("comms", "notes", "machines")
    assert start_text.own_names(values) == ("comms", "notes")
    assert start_text.project_names(values) == ("machines", "notes")


@pytest.mark.parametrize("own", [[], None, [""]])
def test_an_empty_launch_list_brings_none_of_the_projects_back(monkeypatch, own):
    values = {ROW: own, PROJECT_ROW: ["machines"]}
    assert start_text.names(values) == ("machines",)
    assert stamp(monkeypatch, values) == ["machines"]


def test_the_launchers_entry_in_a_projects_list_is_passed_over_and_refuses_nothing(
        monkeypatch):
    values = {ROW: [], PROJECT_ROW: ["launcher", "machines"]}
    start_text.refuse(values)
    assert start_text.names(values) == ("machines",)
    assert stamp(monkeypatch, values) == ["machines"]
    # The launch's own list that names it is refused as before.
    with pytest.raises(start_text.LauncherText):
        start_text.refuse({ROW: ["launcher"], PROJECT_ROW: ["machines"]})


def test_a_project_name_that_is_not_installed_warns_of_nothing(monkeypatch):
    real = modules.load
    listed = SimpleNamespace(start_plan=lambda harness, env=None: SimpleNamespace(
        entries=[SimpleNamespace(name="memory")], skipped=[]), START_TEXT_OFF_ENV=OFF_ENV)
    monkeypatch.setattr(modules, "load", lambda name, *, interface=None: SimpleNamespace(
        ok=True, api=listed, state=modules.PRESENT, session_env={}, reason="")
        if name == "turns" else real(name, interface=interface))
    monkeypatch.setattr(modules, "present", lambda name: False)
    assert start_text.warnings({PROJECT_ROW: ["easel"]}) == ()
    assert start_text.warnings({ROW: ["easel"]}) == (start_text.UNKNOWN.format(name="easel"),)


# -- reading the project's list ------------------------------------------------------------


def test_the_list_is_read_from_projects(monkeypatch):
    asked = []
    projects_as(monkeypatch, SimpleNamespace(packages_left_out=lambda key: (
        asked.append(key) or ("launcher", "machines", "machines", "notes"))))
    got = start_text.project_off("Kestrel")
    assert (got.names, got.passed, got.warning) == (("machines", "notes"), ("launcher",),
                                                    None)
    assert asked == ["Kestrel"]
    assert start_text.project_off(None) == start_text.ProjectOff() and asked == ["Kestrel"]


@pytest.mark.parametrize("found", [None, SimpleNamespace()], ids=["old", "no-function"])
def test_a_projects_too_old_leaves_nothing_out(monkeypatch, found):
    projects_as(monkeypatch, found)
    assert start_text.project_off("Kestrel") == start_text.ProjectOff()


def test_no_projects_leaves_nothing_out(monkeypatch):
    real = modules.load
    monkeypatch.setattr(modules, "load", lambda name, *, interface=None: SimpleNamespace(
        ok=False, api=None, state="absent", session_env={}, reason="")
        if name == "projects" else real(name, interface=interface))
    assert start_text.project_off("Kestrel") == start_text.ProjectOff()


def test_a_config_that_cant_be_read_leaves_nothing_out_and_says_why(monkeypatch, caplog):
    class Unread(Exception):
        reason, fix = "config.toml is not TOML", "fix the file"

    def broken(key):
        raise Unread

    projects_as(monkeypatch, SimpleNamespace(packages_left_out=broken))
    got = start_text.project_off("Kestrel")
    assert got.names == () and got.passed == ()
    assert got.warning == start_text.UNREAD.format(
        key="Kestrel", reason="config.toml is not TOML; fix the file")
    assert "config.toml is not TOML" in caplog.text


# -- the roads -----------------------------------------------------------------------------


def test_a_run_in_the_project_goes_without_what_it_leaves_out(
        work, harness, no_exec, project, monkeypatch):
    project.leave_out("machines")
    resolved = presets.resolve(LaunchRequest(typed={"brief": BRIEF}, cwd=str(work)))
    assert resolved.project_off.names == ("machines",)
    launch(work)
    assert row("r1").values[PROJECT_ROW] == ["machines"]
    assert stamp(monkeypatch, row("r1").values) == ["machines"]


def test_start_text_off_empty_on_the_launch_still_leaves_the_projects_out(
        work, harness, no_exec, project, monkeypatch):
    project.leave_out("machines")
    launch(work, typed={ROW: []})
    assert stamp(monkeypatch, row("r1").values) == ["machines"]
    launch(work, "r2", typed={ROW: ["notes"]})
    assert stamp(monkeypatch, row("r2").values) == ["notes", "machines"]


def test_the_launcher_in_the_projects_list_is_passed_over_and_the_launch_goes_on(
        work, harness, no_exec, project, monkeypatch):
    project.leave_out("launcher", "machines")
    result = launch(work)
    assert result.exit_code == 0
    assert stamp(monkeypatch, row("r1").values) == ["machines"]


def test_a_queued_run_reads_the_list(work, harness, no_exec, project, monkeypatch):
    project.leave_out("memory")
    launch(work, queued=True, queue_job="job-1")
    assert stamp(monkeypatch, row("r1").values) == ["memory"]


def test_a_launch_outside_every_project_reads_no_list(tmp_path, harness, no_exec, project):
    project.leave_out("machines")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    launch(elsewhere)
    assert PROJECT_ROW not in row("r1").values


def test_a_resume_and_a_relaunch_read_the_list_as_it_is_then(
        work, harness, no_exec, project, monkeypatch, tmp_path):
    project.leave_out("machines")
    launch(work)
    conn = store.connect()
    try:
        conn.execute("UPDATE launches SET pid_started = 1.0 WHERE request_id = 'r1'")
        conn.commit()
    finally:
        conn.close()
    project.leave_out("notes")
    api.launch(ReplayRequest(row("r1"), resume_of="r1", session_id=SID, request_id="r2",
                             actor="ann"))
    assert stamp(monkeypatch, row("r2").values) == ["notes"]
    project.leave_out()
    handoff = tmp_path / "handoff.md"
    handoff.write_text("state: left\n\nKeep going.\n", encoding="utf-8")
    api.launch(ReplayRequest(row("r1"), relaunch_of="r1", request_id="r3", actor="ann",
                             handoff=str(handoff), posture="relaunched"))
    assert PROJECT_ROW not in row("r3").values
    assert stamp(monkeypatch, row("r3").values) is None


def test_a_child_reads_the_list_as_it_is_then(work, harness, no_exec, project, monkeypatch):
    project.leave_out("machines")
    launch(work, typed={"name": "lead"})
    project.leave_out("memory")
    mark = api.ChildMark(of=SID, name="sub", lifetime="until-report",
                         session_name="sub-lead")
    result, _ = fork.start(SID, request_id="r2", child=mark, brief="Find it.")
    assert result.exit_code == 0
    assert row("r2").values[PROJECT_ROW] == ["memory"]
    assert stamp(monkeypatch, row("r2").values) == ["memory"]


def test_a_config_that_cant_be_read_warns_and_the_launch_goes_on(
        work, harness, no_exec, project):
    project.leave_out("machines")
    project.config.write_text("[packages.left_out_by_project\n", encoding="utf-8")
    result = launch(work)
    assert result.exit_code == 0 and PROJECT_ROW not in row("r1").values
    assert any(line.startswith("the packages project Kestrel leaves out can't be read")
               for line in result.warnings)


def test_an_older_projects_launches_as_before(work, harness, no_exec, project, monkeypatch):
    project.leave_out("machines")
    projects_as(monkeypatch, None)
    assert launch(work).exit_code == 0
    assert PROJECT_ROW not in row("r1").values


def test_the_row_is_no_catalog_row():
    assert PROJECT_ROW not in catalog.launcher()


# -- what a preview says -------------------------------------------------------------------


def composed(values, *, key="Kestrel"):
    return SimpleNamespace(values={"project": key, **values}, harness="claude",
                           mode="print", target="terminal")


@pytest.fixture
def reached(monkeypatch):
    monkeypatch.setattr(start_text, "reached", lambda composition: True)
    monkeypatch.setattr(start_text, "turns_takes_it", lambda: True)


@pytest.mark.parametrize(("values", "said"), [
    ({PROJECT_ROW: ["machines"]}, "start text off: from project Kestrel: machines"),
    ({ROW: [], PROJECT_ROW: ["machines"]}, "start text off: from project Kestrel: machines"),
    ({ROW: ["notes", "machines"], PROJECT_ROW: ["machines", "memory"]},
     "start text off: notes; from project Kestrel: machines, memory"),
    ({ROW: ["notes"]}, "start text off: notes"),
    ({PROJECT_ROW: ["launcher"]}, None),
    ({ROW: []}, None),
])
def test_a_preview_names_what_comes_from_the_project(reached, values, said):
    assert start_text.line(composed(values)) == said


def test_a_preview_where_no_start_text_reaches_has_nothing_to_take_away(monkeypatch):
    monkeypatch.setattr(start_text, "reached", lambda composition: False)
    assert start_text.line(composed({PROJECT_ROW: ["machines"]})) == start_text.NOTHING


def test_the_passed_over_launcher_is_one_line():
    assert start_text.passed_line(composed({PROJECT_ROW: ["launcher", "machines"]})) == (
        "project Kestrel leaves out launcher, which is passed over: its text tells the "
        "agent who it is and what it was started for")
    assert start_text.passed_line(composed({PROJECT_ROW: ["machines"]})) is None
    assert start_text.passed_line(composed({ROW: ["machines"]})) is None


@pytest.mark.parametrize("own", [None, []])
def test_moxi_launcher_preview_in_the_project_says_it_leaves_machines_out(
        work, project, monkeypatch, capsys, own):
    project.leave_out("machines", "launcher")
    if own is not None:
        presets.path().parent.mkdir(parents=True, exist_ok=True)
        presets.path().write_text(f"[defaults]\n{ROW} = []\n", encoding="utf-8")
    monkeypatch.chdir(work)
    assert cli.main(["preview"]) == 0
    captured = capsys.readouterr()
    out = captured.out.splitlines()
    assert "start text off: from project Kestrel: machines" in out
    assert [line for line in out if line.startswith("project Kestrel leaves out")] == [
        start_text.PASSED.format(key="Kestrel", name="launcher")]
    [env_line] = [line for line in out if line.strip().startswith(f"{OFF_ENV}=")]
    assert json.loads(env_line.split("=", 1)[1].strip("'")) == ["machines"]
