"""rounds' doctor rows: git, each project's rounds folder, each log and the index, each
failing and passing; and that looking changes nothing."""

from __future__ import annotations

import json
import os
import sqlite3
import sys
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock

import pytest
from moxi_dev.testing import console_script, toml_string
from moxi import cli, config, modules, units
from moxi import git as core_git
from moxi.doctor import Row

from test_check_slots import POSIX, a_tag, hold, never, record, started  # noqa: F401 -- fixture

from moxi_rounds import asking, check_line, checking, doctor, index, log, opening, paths
from moxi_rounds.cli import main
from moxi_rounds.errors import RoundsError

A = "proj-a/a-round"
B = "proj-a/b-round"
SAID = "Do agent-read times follow the settings?"
T1, T2 = "2026-01-02T03:04:01Z", "2026-01-02T03:04:02Z"


@pytest.fixture
def rounds(tmp_path, add_project, capsys):
    """The project `proj-a` with the rounds `a-round` and `b-round`, one question
    asked. Returns its rounds folder."""
    add_project("proj-a", notes_root=tmp_path / "notes-a")
    for name in (A, B):
        opening.open_round(name, description="a placeholder round", by="planner",
                           flow="fix", at=T1)
    asking.ask(A, SAID, by="scout", origin="comms:11", at=T2)
    capsys.readouterr()
    return tmp_path / "notes-a" / "rounds"


@pytest.fixture
def git_says(tmp_path, monkeypatch):
    """`git_says(line, code=0)`: the only git on PATH is one that prints `line` and
    exits `code`. `git_says(None)`: no git is on PATH."""

    def stand_in(line: str | None, code: int = 0) -> None:
        bin_dir = tmp_path / "bin"
        bin_dir.mkdir(exist_ok=True)
        if line is not None:
            console_script(bin_dir, "git", f"print({line!r})\nraise SystemExit({code})\n")
        monkeypatch.setenv("PATH", str(bin_dir))

    return stand_in


def by_name() -> dict[str, Row]:
    found = {}
    for row in doctor.rows():
        assert isinstance(row, Row) and row.module == "rounds"
        assert row.name not in found, row.name
        found[row.name] = row
    return found


def everything(tmp_path):
    """Every file the test's rounds, projects and settings are kept in, with its bytes
    and the time it was last written."""
    return {str(path): (path.read_bytes(), path.stat().st_mtime_ns)
            for root_dir in {tmp_path, Path.home(), paths.data_dir(), paths.state_dir()}
            for path in sorted(root_dir.rglob("*")) if path.is_file()}


def elsewhere(rounds, slug="a-round"):
    """A line another machine's verb appended, which the index here has not seen."""
    log.append(log.round_log(rounds / slug), "question.asked",
               {"id": "Q9", "text": SAID, "from": "comms:13", "blocks": "all",
                "state": "open", "asked_by": "helper", "asked_at": T2}, by="helper")


def spoil(path):
    with path.open("ab") as fh:
        fh.write(b"not an event\n")


# -- the announcement ----------------------------------------------------------------------

def test_the_announcement_names_the_doctor_and_the_core_runs_it(rounds, capsys, monkeypatch):
    # The fence's MOXI_ROUNDS_HOME is a locator, which fails the timer row wherever the
    # system has a supervisor (Task Scheduler, launchd). This row is not about units, so
    # each unit is skipped as on Linux with no systemd user manager.
    planned = units.plan
    monkeypatch.setattr(units, "plan", lambda module, **kw: [
        replace(change, action="skip", cause="nobackend", reason=units.NO_SUPERVISOR)
        for change in planned(module, **kw)])
    found = modules.load("rounds")
    assert found.state == modules.PRESENT, found.reason
    assert found.doctor == "moxi_rounds.doctor:rows"

    assert cli.main(["doctor", "rounds"]) == 0
    lines = capsys.readouterr().out.splitlines()
    ours = [line.split()[2:] for line in lines if line.split()[:2] == ["ok", "rounds"]]
    for name in (["git"], ["rounds", "folders"], ["logs"], ["index"]):
        assert any(words[:len(name)] == name for words in ours), (name, lines)
    assert not any("DOCTOR" in line for line in lines)


def test_with_no_project_every_row_is_fine():
    found = by_name()
    assert list(found) == ["git", "rounds folders", "logs", "index", "finish locks",
                           "check lock", "private files", "leftovers"]
    assert all(row.state == "ok" for row in found.values()), found


def assert_remedy(row, problem, words=None, command=None):
    assert (row.problem, row.fix_words, row.fix_command) == (problem, words, command)


# -- git -------------------------------------------------------------------------------------

@pytest.mark.parametrize("line", [
    "git version 2.17.0", "git version 2.17.1", "git version 2.56.0",
    "git version 2.39.3 (Apple Git-146)", "git version 2.45.1.windows.1",
    "git version 3.0.0", "git version 2.17"])
def test_a_git_at_the_floor_or_newer_is_fine(git_says, line):
    git_says(line)

    row = by_name()["git"]
    assert (row.state, row.fix) == ("ok", None)
    assert row.detail == f"{line}, which is 2.17 or later"


@pytest.mark.parametrize("line", [
    "git version 2.16.6", "git version 2.9.5", "git version 1.9.5.msysgit.1",
    "git version 2.16"])
def test_a_git_older_than_the_floor_fails_and_says_what_it_lacks(git_says, line):
    git_says(line)

    row = by_name()["git"]
    assert row.state == "fail"
    assert row.detail.startswith(f"{line}, which is older than 2.17")
    assert "git worktree remove" in row.detail
    assert_remedy(row, "This version of Git is too old for Rounds to remove build worktrees",
                  "Install Git 2.17 or later and put it first on PATH")


def test_no_git_on_path_fails(git_says):
    git_says(None)

    row = by_name()["git"]
    assert row.state == "fail"
    assert row.detail == "no git is on PATH; rounds needs git 2.17 or later"
    assert_remedy(row, "Rounds cannot find Git on PATH",
                  "Install Git 2.17 or later and put it first on PATH")


def test_git_that_cannot_start_fails(monkeypatch):
    answer = core_git.Answer(("git", "version"), core_git.NOT_RUN, None, b"", b"",
                             doctor.GIT_TIMEOUT_S, error=PermissionError("access denied"))
    monkeypatch.setattr(core_git, "run", Mock(return_value=answer))

    row = doctor._git()

    assert row.state == "fail"
    assert "access denied" in row.detail
    assert_remedy(row, "Rounds could not start the Git it found on PATH",
                  "Install Git 2.17 or later and put it first on PATH")


@pytest.mark.parametrize("line, code", [("no version here", 0),
                                        ("git version 2.56.0", 1), ("", 0)])
def test_a_git_that_gives_no_version_fails(git_says, line, code):
    git_says(line, code)

    row = by_name()["git"]
    assert row.state == "fail"
    assert_remedy(row, "Git did not return a usable version",
                  "Install Git 2.17 or later and put it first on PATH")
    assert f"`git version` exited {code} and gave no version" in row.detail


def test_a_git_that_does_not_answer_fails(git_says, tmp_path, monkeypatch):
    git_says("unused")
    console_script(tmp_path / "bin", "git", "import time\ntime.sleep(30)\n")
    monkeypatch.setattr(doctor, "GIT_TIMEOUT_S", 0.2)

    row = by_name()["git"]
    assert row.state == "fail"
    assert row.detail.startswith("`git version` gave no answer in 0.2 seconds")
    assert_remedy(row, "Git took too long to report its version",
                  "Try the rounds checks again. If Git still takes too long, "
                  "check the Git executable on PATH",
                  "moxi doctor rounds")


def test_the_git_that_is_asked_sees_no_git_variable(git_says, tmp_path, monkeypatch):
    git_says("unused")
    console_script(tmp_path / "bin", "git",
                   "import os\nprint('git version 2.50.0', os.environ.get('GIT_DIR', 'unset'),"
                   " os.environ.get('KEPT', ''))\n")
    monkeypatch.setenv("GIT_DIR", "/a/placeholder/dir")
    monkeypatch.setenv("KEPT", "kept")

    assert doctor.git_version() == ((2, 50, 0), "git version 2.50.0 unset kept")


def test_the_floor_is_the_git_that_first_removes_a_worktree():
    assert doctor.GIT_FLOOR == (2, 17)


# -- the rounds folders ------------------------------------------------------------------------

def test_a_project_whose_rounds_dir_cant_be_worked_out_is_named_with_the_fix(
        rounds, add_project, without_notes):
    add_project("proj-b")

    found = by_name()
    assert "rounds folders" not in found
    row = found["rounds folder proj-b"]
    assert row.state == "warn"
    assert "the rounds folder of the project 'proj-b' can't be worked out" in row.detail
    assert "[projects.proj-b]" in row.fix
    assert "moxi projects set proj-b --notes-root DIR" in row.fix
    assert_remedy(row, "Rounds could not determine which folder holds the project's rounds")
    # The projects that do have one are still looked at.
    assert found["logs"].state == "ok" and found["index"].state == "ok"


def test_a_dir_given_by_the_setting_is_fine(rounds, add_project, without_notes,
                                               write_config, tmp_path):
    add_project("proj-b")
    write_config(f"""
        [projects.proj-b]
        dir = {toml_string(tmp_path / 'elsewhere')}
        """)

    row = by_name()["rounds folders"]
    assert row.state == "ok"
    assert row.detail == "the rounds folder of each of 2 projects can be worked out"


def test_settings_that_cant_be_read_are_one_failing_row(rounds, write_config):
    write_config("""
        no_such_key = 1
        """)

    found = by_name()
    assert list(found) == ["git", "rounds folders"]
    row = found["rounds folders"]
    assert row.state == "fail" and "no_such_key" in row.detail and row.fix
    assert_remedy(row, "Rounds could not read its settings or the project list")


def test_a_project_list_error_gives_one_rounds_dir_failure(monkeypatch):
    error = RoundsError("the projects list can't be read", "Restore the projects list")
    monkeypatch.setattr(doctor.folders, "homes", Mock(side_effect=error))

    found = by_name()

    assert list(found) == ["git", "rounds folders"]
    row = found["rounds folders"]
    assert row.state == "fail"
    assert row.fix == "Restore the projects list"
    assert_remedy(row, "Rounds could not get the project list to find its folders")


def test_two_projects_sharing_a_rounds_dir_each_get_a_warning(
        rounds, add_project, write_config):
    add_project("proj-b")
    write_config(f"[projects.proj-b]\ndir = {toml_string(rounds)}\n")
    homes, unresolved = doctor.folders.homes()

    assert not homes
    first, second = doctor._round_dirs(len(homes), unresolved)
    assert (first.name, second.name) == ("rounds folder proj-a", "rounds folder proj-b")
    for row, project, other in ((first, "proj-a", "proj-b"), (second, "proj-b", "proj-a")):
        assert row.state == "warn"
        assert row.fix == (
            'give one of the two a folder of its own: set dir = "/an/absolute/folder" '
            f"under [projects.{project}] or [projects.{other}] in rounds' config, or "
            f"give one another notes folder with `moxi projects set {project} --notes-root DIR`")
        assert_remedy(row, "Two projects share a rounds folder, so Rounds cannot use it")


# -- the logs ----------------------------------------------------------------------------------

def test_logs_that_can_be_read_are_fine(rounds):
    row = by_name()["logs"]
    assert (row.state, row.detail) == ("ok", "every log of 1 project can be read")


def test_logs_that_cannot_be_opened_give_a_project_failure(rounds, monkeypatch):
    homes, _ = doctor.folders.homes()
    monkeypatch.setattr(index, "rounds", Mock(side_effect=PermissionError("access denied")))

    (row,) = doctor._logs(homes, {})

    assert (row.name, row.state) == ("log proj-a", "fail")
    assert "access denied" in row.detail
    assert_remedy(row, "Rounds could not open a project's logs",
                  "Give your account read access to the rounds folder and its files")


def test_a_log_in_a_newer_format_gives_the_upgrade_remedy(rounds):
    path = log.round_log(rounds / "a-round")
    first, *rest = path.read_bytes().splitlines(keepends=True)
    event = json.loads(first)
    event["v"] += 1
    path.write_bytes(json.dumps(event).encode() + b"\n" + b"".join(rest))
    paths.index_file().unlink()

    row = by_name()[f"log {A}"]

    assert row.state == "fail"
    assert row.fix == "upgrade moxi-rounds on this machine to the version that wrote it"
    assert_remedy(row, "This log uses a format this version of Rounds cannot read")


def test_a_round_log_that_does_not_parse_is_named_with_its_file_and_line(rounds):
    path = log.round_log(rounds / "a-round")
    spoil(path)

    found = by_name()
    assert "logs" not in found and f"log {B}" not in found
    row = found[f"log {A}"]
    assert row.state == "fail"
    assert row.detail.startswith(f"{path} line 3 ")
    assert "restore one machine's copy of this file whole from git" in row.fix
    assert_remedy(row, "Rounds cannot read this log to tell where the work stands")


def test_a_log_whose_numbers_skip_one_is_named(rounds):
    path = log.round_log(rounds / "b-round")
    with path.open("ab") as fh:
        fh.write(path.read_bytes().splitlines(keepends=True)[0])

    row = by_name()[f"log {B}"]
    assert row.state == "fail" and row.detail.startswith(f"{path} line 2 ")
    assert_remedy(row, "Rounds cannot read this log to tell where the work stands")


def test_a_projects_own_log_that_does_not_parse_is_named(rounds):
    asking.ask("proj-a", SAID, by="scout", origin="comms:11", at=T2)
    path = log.project_log(rounds)
    spoil(path)

    row = by_name()["log proj-a"]
    assert row.state == "fail" and row.detail.startswith(f"{path} line 2 ")
    assert_remedy(row, "Rounds cannot read this log to tell where the work stands")


def test_every_log_that_cant_be_read_has_a_row_of_its_own(rounds):
    spoil(log.round_log(rounds / "a-round"))
    spoil(log.round_log(rounds / "b-round"))

    found = by_name()
    for name in (A, B):
        row = found[f"log {name}"]
        assert row.state == "fail"
        assert_remedy(row, "Rounds cannot read this log to tell where the work stands")


@pytest.mark.parametrize("content", [b"", b'{"v":1,"n":1,"at":"2026-01-02T03:04:05Z",'
                                          b'"actor":"pilot","type":"repair"}\n'])
def test_a_log_that_opened_no_round_has_a_failing_row_with_the_way_out(rounds, content):
    (rounds / "c-round").mkdir()
    file = log.round_log(rounds / "c-round")
    file.write_bytes(content)

    row = by_name()["log proj-a/c-round"]
    assert row.state == "fail" and row.detail.startswith(f"{file} line 1 ")
    assert_remedy(row, "Rounds cannot read this log to tell where the work stands")
    assert "remove the file" in row.fix and "restore this file" in row.fix


def test_a_log_is_named_the_same_with_no_index(rounds):
    spoil(log.round_log(rounds / "a-round"))
    with_index = by_name()[f"log {A}"]
    assert_remedy(with_index, "Rounds cannot read this log to tell where the work stands")
    paths.index_file().unlink()

    assert by_name()[f"log {A}"] == with_index


# -- the index ---------------------------------------------------------------------------------

def test_an_index_the_writes_made_agrees_with_the_logs(rounds):
    row = by_name()["index"]
    assert (row.state, row.fix) == ("ok", None)
    assert row.detail == f"{paths.index_file()} says what the logs say"


def test_an_index_comparison_error_gives_the_refresh_remedy(rounds, monkeypatch):
    monkeypatch.setattr(index, "compared", Mock(side_effect=sqlite3.Error("read failed")))

    row = doctor._index([])

    assert row.state == "warn"
    assert "read failed" in row.detail
    assert_remedy(row, "Rounds could not compare the index with the logs",
                  "Address the reported error, then refresh the index from the logs",
                  "moxi rounds list")


def test_a_line_appended_elsewhere_makes_the_index_differ_until_a_listing(
        rounds, capsys):
    elsewhere(rounds)

    row = by_name()["index"]
    assert row.state == "warn"
    assert row.detail == ("the index differs from the logs on 1 log: "
                          f"{A} has a log that changed since the index last read it")
    assert_remedy(row, "The index disagrees with the logs",
                  "Refresh the index from the logs", "moxi rounds list")

    assert main(["list"]) == 0
    capsys.readouterr()
    assert by_name()["index"].state == "ok"


def test_an_index_with_retired_rows_is_rebuilt_and_the_doctor_reads_it_clean(
        rounds, capsys):
    conn = sqlite3.connect(paths.index_file())
    with conn:
        conn.execute("UPDATE logs SET derived = 29 WHERE project = ? AND slug = ?",
                     ("proj-a", "a-round"))
        conn.execute("INSERT INTO items (project, slug, kind, id, position, body) "
                     "VALUES (?, ?, ?, ?, ?, ?)",
                     ("proj-a", "a-round", "read-back", "C1", 99, "{}"))
    conn.close()

    assert index.DERIVED > 29
    assert index.read("proj-a", rounds, "a-round").of("read-back") == ()
    row = by_name()["index"]
    assert row.state == "warn"
    assert_remedy(row, "The index disagrees with the logs",
                  "Refresh the index from the logs", "moxi rounds list")
    assert main(["list"]) == 0
    capsys.readouterr()
    assert by_name()["index"].state == "ok"


def test_every_log_the_index_differs_on_is_named(rounds, capsys):
    elsewhere(rounds)
    elsewhere(rounds, "b-round")
    (rounds / "c-round").mkdir()
    log.append(log.round_log(rounds / "c-round"), "round.opened",
               {"description": "a placeholder round", "flow": "fix", "steps": []},
               by="planner")

    row = by_name()["index"]
    assert row.state == "warn"
    assert row.detail.startswith("the index differs from the logs on 3 logs: ")
    assert "proj-a/c-round has a log and no row in the index" in row.detail
    assert_remedy(row, "The index disagrees with the logs",
                  "Refresh the index from the logs", "moxi rounds list")


def test_a_row_whose_log_is_gone_makes_the_index_differ(rounds):
    log.round_log(rounds / "b-round").unlink()

    row = by_name()["index"]
    assert row.state == "warn"
    assert f"{B} has a row in the index and no log" in row.detail
    assert_remedy(row, "The index disagrees with the logs",
                  "Refresh the index from the logs", "moxi rounds list")


def test_no_index_yet_is_fine(rounds):
    paths.index_file().unlink()

    row = by_name()["index"]
    assert (row.state, row.fix) == ("ok", None)
    assert row.detail.startswith(f"no index yet at {paths.index_file()}")
    assert not paths.index_file().exists()


def test_an_index_of_another_schema_is_named_and_the_logs_still_answer(rounds):
    conn = sqlite3.connect(paths.index_file())
    conn.execute("PRAGMA user_version = 99")
    conn.commit()
    conn.close()

    found = by_name()
    assert found["index"].state == "warn"
    assert "is not an index this version of moxi-rounds reads" in found["index"].detail
    assert_remedy(found["index"], "Rounds cannot use the index and is reading from the logs",
                  "Refresh the index from the logs. If a newer version wrote the index, upgrade moxi-rounds",
                  "moxi rounds list")
    assert found["logs"].state == "ok"


# -- the check lock ----------------------------------------------------------------------------

def hold_check_lock(output: Path, **fields) -> dict:
    """A holder record for this process, as the run that holds the check lock writes
    it, its output `output`; returns it."""
    record = {**check_line.me(), "round": "proj-a/x", "stage": "B1", "step": "check",
              "repo": "proj-a", **fields}
    check_line.write_holder(checking.lock_file(), {**record, "output": str(output)})
    return record


def wait_in_line(name: str, stage: str, **times):
    return check_line.take(checking.lock_file(),
                           {**check_line.me(), "round": name, "stage": stage,
                            "step": "check", "repo": "proj-a", **times})


def test_the_doctors_memory_words_name_the_room_kept_while_reserving(
        write_config, holder, monkeypatch):
    write_config("[check_lock]\nat_once = 2\nneed_mib = 2048\nreserve_growth = true\n")
    held = hold(holder, 1, memory_mib=1024)
    record = check_line.read_holder(checking.lock_file())
    check_line.holder_file(checking.lock_file()).write_text(
        json.dumps({**record, "expect_mib": 3072, "use_mib": 1024}), encoding="utf-8")
    wait_in_line("proj-a/w", "B1", memory_mib=1024)
    monkeypatch.setattr(check_line, "available_mib", lambda: 3072)

    detail = by_name()["check lock"].detail
    held.stdin.close()

    assert detail.endswith("; the first in line waits for memory: 3.0G available, 2.0G "
                           "kept for the running checks to grow, 2.0G needed")
    how = ("PSS, each page counted once (check.peaks.pss.json)"
           if check_line.system_measure() == "pss"
           else "RSS, a shared page counted once per process (check.peaks.json)")
    assert f"; expected peaks are read in {how}; " in detail


def test_the_doctors_memory_words_name_the_first_in_lines_own_need(
        write_config, holder, monkeypatch):
    write_config("[check_lock]\nat_once = 2\nneed_mib = 14336\nby_package = true\n"
                 "reserve_mib = 1024\ngrowth_mib = 512\npeak_runs = 3\npeak_min_runs = 2\n")
    path = checking.lock_file()
    for peak in (2048, 3072):
        check_line.remember_peak(path, "proj-a", "check", peak, peak_runs=3, measure=check_line.system_measure())
        check_line.remember_parts(path, "proj-a", "check", {"": 512, "a": peak - 1024},
                                  peak_runs=3, measure=check_line.system_measure())
    held = hold(holder, 1, memory_mib=1024)
    wait_in_line("proj-a/w", "B1", memory_mib=1024, pick=["a"], pick_folder="{name}")
    monkeypatch.setattr(check_line, "available_mib", lambda: 3072)

    detail = by_name()["check lock"].detail
    held.stdin.close()

    assert detail.endswith("; the first in line waits for memory: 3.0G available, 3.5G "
                           "needed (its pick's estimate 2.0G, 1.0G reserve and 0.5G for the "
                           "rest of the machine)")


def test_the_doctors_memory_words_name_the_first_in_lines_declared_figure(
        write_config, holder, monkeypatch):
    write_config("[check_lock]\nat_once = 2\nneed_mib = 14336\nby_package = true\n"
                 "reserve_mib = 1024\ngrowth_mib = 512\n")
    held = hold(holder, 1, memory_mib=1024)
    wait_in_line("proj-a/w", "B1", memory_mib=2048)
    monkeypatch.setattr(check_line, "available_mib", lambda: 3072)

    detail = by_name()["check lock"].detail
    held.stdin.close()

    assert detail.endswith("; the first in line waits for memory: 3.0G available, 3.5G "
                           "needed (declared 2.0G, 1.0G reserve and 0.5G for the rest of "
                           "the machine)")


def with_fields(k: int, **fields) -> None:
    """Add `fields` to the holder record of place `k`."""
    place = check_line.slot_path(checking.lock_file(), k)
    record = check_line.read_holder(place)
    check_line.holder_file(place).write_text(json.dumps({**record, **fields}),
                                             encoding="utf-8")


def test_the_doctor_says_places_follow_memory_with_no_pressure_limit_read(
        write_config, holder, monkeypatch):
    write_config("[check_lock]\nneed_mib = 4096\nby_memory = true\nworkers_max = 16\n")
    monkeypatch.setattr(check_line, "cpu_count", lambda: 12)
    first = hold(holder, 1, memory_mib=1024, name="proj-a/one")
    second = hold(holder, 2, memory_mib=1024, name="proj-a/two")
    with_fields(1, workers=4)

    detail = by_name()["check lock"].detail
    first.stdin.close()
    second.stdin.close()

    assert detail.startswith("check lock 1: held by pid ")
    assert "; check lock 2: held by pid " in detail
    assert "check lock 1 of" not in detail and "check lock 2 of" not in detail
    assert ("; places follow memory (check_lock.by_memory): check_lock.at_once is not read "
            "and the room for the running checks to grow is always kept; no memory "
            "pressure limit is read (the core's memory_gate.psi_some_avg60_max is 0); test "
            "workers: 16 of 16 in use (check_lock.workers_max)") in detail


@pytest.mark.parametrize("reading, words", [
    (3.5, "memory pressure 3.5, at most 10.0 (the core's memory_gate.psi_some_avg60_max)"),
    (None, "memory pressure is not read: the core memory gate reads none on this "
           f"{'kernel' if sys.platform.startswith('linux') else 'system'}, so its limit "
           "(10.0, the core's memory_gate.psi_some_avg60_max) passes"),
    (OSError("no some line"), "memory pressure can't be read (no some line), so no run "
     "starts beside others (at most 10.0, the core's memory_gate.psi_some_avg60_max)"),
], ids=["read", "none-here", "unreadable"])
def test_the_doctor_gives_the_pressure_against_the_core_figure(
        write_config, monkeypatch, reading, words):
    write_config("[check_lock]\nneed_mib = 4096\nby_memory = true\n")
    config.set_value("moxi", "memory_gate.psi_some_avg60_max", 10.0, by="test")

    def pressure() -> float | None:
        if isinstance(reading, BaseException):
            raise reading
        return reading

    monkeypatch.setattr(check_line, "pressure_now", pressure)
    assert by_name()["check lock"].detail.endswith(
        "; places follow memory (check_lock.by_memory): check_lock.at_once is not read "
        f"and the room for the running checks to grow is always kept; {words}")


def test_the_doctor_says_the_core_config_cant_be_read_and_the_first_waits(
        write_config, holder, monkeypatch):
    from moxi import paths

    write_config("[check_lock]\nneed_mib = 2048\nby_memory = true\n")
    core_file = paths.core().config_file()
    core_file.parent.mkdir(parents=True, exist_ok=True)
    core_file.write_text("[memory_gate\n", encoding="utf-8")
    held = hold(holder, 1, memory_mib=1024)
    wait_in_line("proj-a/w", "B1", memory_mib=1024)
    monkeypatch.setattr(check_line, "available_mib", lambda: 8192)
    monkeypatch.setattr(check_line, "pressure_now", never_read)

    row = by_name()["check lock"]
    held.stdin.close()

    assert row.state == "ok"
    assert "; the memory pressure limit is not read: the core's config can't be read (" \
        in row.detail
    assert ("), so a run that has read no figure starts beside no others; the first in line "
            "waits for memory pressure: its limit, the core's "
            "memory_gate.psi_some_avg60_max, can't be read (") in row.detail


def test_the_doctor_reads_no_pressure_with_by_memory_off(write_config, monkeypatch):
    write_config("[check_lock]\nat_once = 2\nneed_mib = 4096\n")
    config.set_value("moxi", "memory_gate.psi_some_avg60_max", 10.0, by="test")
    monkeypatch.setattr(check_line, "pressure_now", never_read)
    assert "pressure" not in by_name()["check lock"].detail


def never_read():
    raise AssertionError("read with by_memory off")


def test_the_doctor_names_a_wait_for_memory_pressure(write_config, holder, monkeypatch):
    write_config("[check_lock]\nneed_mib = 2048\nby_memory = true\n")
    config.set_value("moxi", "memory_gate.psi_some_avg60_max", 10.0, by="test")
    held = hold(holder, 1, memory_mib=1024)
    wait_in_line("proj-a/w", "B1", memory_mib=1024)
    monkeypatch.setattr(check_line, "available_mib", lambda: 8192)
    monkeypatch.setattr(check_line, "pressure_now", lambda: 14.0)

    detail = by_name()["check lock"].detail
    held.stdin.close()

    assert detail.endswith("; memory pressure 14.0 over 10.0 (the core's "
                           "memory_gate.psi_some_avg60_max); the first in line waits for "
                           "memory pressure: 14.0 over 10.0")


@pytest.mark.parametrize("text, words", [
    ("need_mib = 0\nby_memory = true",
     "check_lock.by_memory is on but not read while check_lock.need_mib is 0"),
    ("workers_max = 16",
     "check_lock.workers_max is not read while one run holds the lock at a time"),
])
def test_the_doctor_says_when_a_limit_is_set_but_not_read(write_config, text, words):
    write_config(f"[check_lock]\n{text}\n")
    assert by_name()["check lock"].detail.endswith(f"; {words}")


def test_the_doctor_names_a_wait_for_test_workers(write_config, holder, monkeypatch):
    write_config("[check_lock]\nat_once = 2\nneed_mib = 2048\nworkers_max = 16\n")
    held = hold(holder, 1, memory_mib=1024)
    with_fields(1, workers=12)
    wait_in_line("proj-a/w", "B1", memory_mib=1024, workers=8)
    monkeypatch.setattr(check_line, "available_mib", lambda: 8192)

    detail = by_name()["check lock"].detail
    held.stdin.close()

    assert detail.endswith("; test workers: 12 of 16 in use (check_lock.workers_max); the "
                           "first in line waits for test workers: 12 of 16 in use, its 8")


def test_the_doctor_gives_the_free_disk_where_the_first_in_line_runs(
        write_config, holder, monkeypatch, tmp_path):
    write_config("[check_lock]\nat_once = 2\nneed_mib = 2048\ndisk_need_mib = 2048\n")
    read: list = []

    def disk_free_mib(path) -> int:
        read.append(path)
        return 1536

    monkeypatch.setattr(check_line, "disk_free_mib", disk_free_mib)
    monkeypatch.setattr(check_line, "available_mib", lambda: 8192)
    held = hold(holder, 1, memory_mib=1024)
    with_fields(1, cwd=str(tmp_path / "held"))
    running = by_name()["check lock"].detail
    wait_in_line("proj-a/w", "B1", memory_mib=1024, cwd=str(tmp_path / "waits"))

    detail = by_name()["check lock"].detail
    held.stdin.close()

    assert running.endswith("; disk: 1.5G free where the running checks run, a check "
                            "needs 2.0G (check_lock.disk_need_mib)")
    assert detail.endswith("; disk: 1.5G free where the first in line runs, a check needs "
                           "2.0G (check_lock.disk_need_mib); the first in line waits for "
                           "disk: 1.5G free where it runs, a check needs 2.0G")
    assert read[0] == tmp_path / "held" and set(read[1:]) == {tmp_path / "waits"}


def test_the_doctor_reads_no_disk_with_one_run_at_a_time(write_config, monkeypatch):
    write_config("[check_lock]\ndisk_need_mib = 2048\n")
    monkeypatch.setattr(check_line, "disk_free_mib", never)
    assert by_name()["check lock"].detail.endswith(
        "; check_lock.disk_need_mib is not read while one run holds the lock at a time")


def test_the_doctor_names_a_holder_that_runs_alone_and_the_wait_on_it(
        write_config, holder, monkeypatch):
    write_config("[check_lock]\nat_once = 3\nneed_mib = 2048\n")
    monkeypatch.setattr(check_line, "available_mib", never)
    held = hold(holder, 1, memory_mib=1024)
    with_fields(1, alone=True)
    wait_in_line("proj-a/w", "B1", memory_mib=1024)
    detail = by_name()["check lock"].detail
    with_fields(1, alone=False)
    for one in check_line.tickets(checking.lock_file()):
        check_line.remove(one.path)
    wait_in_line("proj-a/w", "B1", memory_mib=1024, alone=True)
    own = by_name()["check lock"].detail
    held.stdin.close()

    assert ", runs alone) for " in detail
    assert detail.endswith("; the first in line waits: proj-a/other B1 runs alone")
    assert own.endswith("; the first in line waits: it runs alone, so it starts once no "
                        "place is held")


def test_the_doctor_says_the_check_lock_is_free():
    row = by_name()["check lock"]

    assert (row.state, row.detail) == ("ok", "free; 0 waiting")


def test_the_doctor_shows_the_holder_and_the_line_in_order(tmp_path):
    output = tmp_path / "check-3.log"
    output.write_bytes(b"x" * 2048)
    hold_check_lock(output)
    for name, stage in (("proj-a/y", "B2"), ("proj-a/z", "B1")):
        wait_in_line(name, stage)

    row = by_name()["check lock"]

    pid = os.getpid()
    assert row.state == "ok", row
    assert row.detail.startswith(f"held by pid {pid} (proj-a/x B1, repo proj-a) for 0 min; "
                                 "its output check-3.log, 2.0 KB, last written ")
    assert row.detail.endswith(f"; 2 waiting: 1. pid {pid} proj-a/y B2 for 0 min; "
                               f"2. pid {pid} proj-a/z B1 for 0 min")


def test_the_doctor_names_a_holders_pick(tmp_path):
    output = tmp_path / "check-1.log"
    output.write_text("running", encoding="utf-8")
    hold_check_lock(output, pick=["a", "b"], pick_folder="packages/{name}")

    row = by_name()["check lock"]

    assert row.state == "ok", row
    assert "(proj-a/x B1, repo proj-a, pick a, b)" in row.detail


def test_the_doctor_warns_of_a_quiet_holder(tmp_path):
    import time

    output = tmp_path / "check-3.log"
    output.write_text("the last line\n", encoding="utf-8")
    then = time.time() - check_line.QUIET_S - 60
    os.utime(output, (then, then))
    hold_check_lock(output)

    row = by_name()["check lock"]

    assert row.state == "warn" and row.detail.endswith("; 0 waiting; it may be hung")
    assert "last written 31 min ago" in row.detail
    assert_remedy(row, "A running check has gone quiet and may be stuck",
                  f"Inspect process {os.getpid()} and its output ({output}). "
                  "If it is stuck, end it to free the place for the next check")


def hold_by_hand(**more) -> None:
    """A command held a place by hand for longer than a quiet output is given."""
    import time

    path = checking.lock_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    check_line.holder_file(path).write_text(json.dumps({
        **check_line.me(), "step": "hold", "name": "static", "repo": "proj-a",
        "since": log.stamp(time.time() - check_line.QUIET_S - 60), **more}),
        encoding="utf-8")


def test_the_doctor_names_a_held_command_and_never_calls_it_hung_from_its_start_alone():
    hold_by_hand()
    ticket = check_line.take(checking.lock_file(), {
        **check_line.me(), "step": "hold", "name": "other", "repo": "proj-a"})

    row = by_name()["check lock"]
    check_line.remove(ticket)

    pid = os.getpid()
    assert (row.state, row.detail) == (
        "ok", f"held by pid {pid} (hold static, repo proj-a) for 31 min; its output is its "
        f"caller's own; 1 waiting: 1. pid {pid} hold other for 0 min")


def test_the_doctor_names_a_held_command_whose_holder_is_gone(monkeypatch):
    hold_by_hand(pid=-1, run_tag="gone-check")
    monkeypatch.setattr(check_line, "run_alive", lambda record: True)

    row = by_name()["check lock"]

    assert row.state == "warn" and "pid -1 (hold static), is gone" in row.detail
    assert_remedy(row, "A check is still running and holding its place after its owner exited",
                  "Inspect the processes carrying its tag gone-check (hold static). "
                  "If the check is stuck, end all its processes to free the place")


def test_the_doctor_counts_an_empty_output_from_when_the_lock_was_taken(tmp_path):
    import time

    output = tmp_path / "check-3.log"
    output.touch()
    hold_check_lock(output)
    record = json.loads(check_line.holder_file(checking.lock_file()).read_text())
    record["since"] = log.stamp(time.time() - check_line.QUIET_S - 60)
    check_line.holder_file(checking.lock_file()).write_text(json.dumps(record))

    row = by_name()["check lock"]
    assert row.state == "warn"
    assert_remedy(row, "A running check has gone quiet and may be stuck",
                  f"Inspect process {os.getpid()} and its output ({output}). "
                  "If it is stuck, end it to free the place for the next check")


def test_the_doctor_warns_of_a_stale_ticket():
    import time

    ticket = wait_in_line("proj-a/y", "B2")
    then = time.time() - check_line.TICKET_STALE_S - 30
    os.utime(ticket, (then, then))

    row = by_name()["check lock"]

    pid = os.getpid()
    assert row.state == "warn", row
    assert row.detail.startswith(f"free; 1 waiting: 1. pid {pid} proj-a/y B2 for 0 min; "
                                 f"the ticket of pid {pid} has not been touched for ")
    assert_remedy(row, "The check queue is skipping a ticket that stopped updating",
                  f"Resume process {pid} to restore its place in line, or end it")


def test_the_doctor_warns_of_a_lock_held_with_no_holder_record(holder):
    held = holder(checking.lock_file())

    row = by_name()["check lock"]
    held.stdin.close()

    assert (row.state, row.detail) == ("warn", f"held by pid {held.own_pid}, which wrote no "
                                       "holder record; 0 waiting; a check that keeps no "
                                       "holder record holds it")
    assert_remedy(row, "A process holds a place in the check queue without identifying its run",
                  f"Inspect process {held.own_pid}. The lock is released when that process exits")


def test_the_doctor_combines_distinct_check_lock_warnings(holder):
    held = holder(checking.lock_file())
    stale_ticket(wait_in_line("proj-a/y", "B2"))

    row = doctor._check_lock()
    held.stdin.close()

    assert row.state == "warn"
    assert_remedy(row, "Several problems affect running or waiting checks",
                  f"Inspect process {held.own_pid}. The lock is released when that process exits. "
                  f"Resume process {os.getpid()} to restore its place in line, or end it")


def test_the_doctor_names_each_place_of_two_and_their_holders(holder, write_config):
    write_config("[check_lock]\nat_once = 2\n")
    first = hold(holder, 1, memory_mib=100, name="proj-a/one")
    second = hold(holder, 2, memory_mib=100, name="proj-a/two")

    row = by_name()["check lock"]

    assert row.state == "ok", row
    assert row.detail == (
        f"check lock 1 of 2: held by pid {first.own_pid} (proj-a/one B1, repo proj-a) for "
        "0 min; its output is not there yet; check lock 2 of 2: held by pid "
        f"{second.own_pid} (proj-a/two B1, repo proj-a) for 0 min; its output is not there "
        "yet; 0 waiting")


def test_the_doctor_reads_a_held_place_above_at_once(holder):
    held = hold(holder, 2, memory_mib=100, record=False)

    row = by_name()["check lock"]

    assert row.state == "warn"
    assert row.detail.startswith(f"check lock 1 of 1: free; check lock 2, above "
                                 f"check_lock.at_once: held by pid {held.own_pid}, which "
                                 "wrote no holder record; 0 waiting; ")
    assert row.detail.endswith("check lock 2, above check_lock.at_once: a check that "
                               "keeps no holder record holds it")
    assert_remedy(row, "A process holds a place in the check queue without identifying its run",
                  f"Inspect process {held.own_pid}. The lock is released when that process exits")


def test_the_doctor_gives_the_reading_and_need_the_first_in_line_waits_on(
        holder, write_config, monkeypatch):
    write_config("[check_lock]\nat_once = 2\n")
    hold(holder, 1, memory_mib=100, name="proj-a/one")
    wait_in_line("proj-a/y", "B2", memory_mib=150)
    monkeypatch.setattr(check_line, "available_mib", lambda: 200)

    row = by_name()["check lock"]

    assert row.state == "ok", row
    assert row.detail.endswith(f"check lock 2 of 2: free; 1 waiting: 1. pid {os.getpid()} "
                               "proj-a/y B2 for 0 min; the first in line waits for "
                               "memory: 0.2G available, 0.2G needed")


def test_the_doctor_puts_a_landers_ticket_first_in_the_line():
    wait_in_line("proj-a/y", "B2")
    wait_in_line("queue/proj-a", "b3", first=True)

    detail = by_name()["check lock"].detail

    assert detail.index("queue/proj-a b3") < detail.index("proj-a/y B2")


@POSIX
def test_the_doctor_warns_of_an_orphans_run_naming_its_pid(started):
    import time

    tag = a_tag()
    run = started([sys.executable, "-c", "import time; time.sleep(120)"], tag=tag,
                  setsid=True)
    dead = started([sys.executable, "-c", "pass"])
    dead.wait(timeout=30)
    check_line.write_holder(checking.lock_file(), {
        "pid": dead.pid, "created": time.time() - 50, "round": "proj-a/gone",
        "stage": "B1", "check_lock": 1, **record(run, tag=tag)})

    row = by_name()["check lock"]

    assert row.state == "warn"
    assert row.detail == (f"its holder, pid {dead.pid} (proj-a/gone B1), is gone, but its "
                          "run still runs, so it stays taken; 0 waiting; the run of a "
                          f"gone holder still runs: pid {run.pid}")
    assert_remedy(row, "A check is still running and holding its place after its owner exited",
                  f"Inspect pid {run.pid} (proj-a/gone B1). "
                  "If the check is stuck, end all its processes to free the place")


# -- looking changes nothing -------------------------------------------------------------------

@pytest.mark.parametrize("index", ["fresh", "stale", "none"])
def test_the_doctor_changes_no_byte_or_time_of_any_file(rounds, tmp_path, capsys,
                                                        index):
    spoil(log.round_log(rounds / "b-round"))
    if index == "fresh":
        assert main(["list"]) == 0   # brings the index up to every log
        capsys.readouterr()
    elif index == "stale":
        elsewhere(rounds)
    else:
        paths.index_file().unlink()
    before = everything(tmp_path)
    assert any(path.endswith(".jsonl") for path in before)

    found = by_name()
    states = {name: row.state for name, row in found.items()}
    assert_remedy(found[f"log {B}"], "Rounds cannot read this log to tell where the work stands")
    if index == "stale":
        assert_remedy(found["index"], "The index disagrees with the logs",
                      "Refresh the index from the logs", "moxi rounds list")

    assert everything(tmp_path) == before
    assert states == {"git": "ok", "rounds folders": "ok", f"log {B}": "fail",
                      "index": "warn" if index == "stale" else "ok", "finish locks": "ok",
                      "check lock": "ok", "private files": "ok", "leftovers": "ok"}
    assert os.path.exists(paths.index_file()) == (index != "none")


def test_a_legacy_drift_ignore_has_a_warn_row_with_its_fix(write_config):
    write_config('[projects.proj-a]\ndrift_ignore = ["docs/ledger.tsv"]\n')
    row = by_name()["bookkeeping proj-a"]
    assert row.state == "warn" and "docs/ledger.tsv" in row.detail
    assert_remedy(row, "The project still uses the old setting for bookkeeping file patterns",
                  "Move its patterns to bookkeeping.paths and remove drift_ignore")
    write_config('[projects.proj-a]\nbookkeeping = { paths = ["docs/ledger.tsv"] }\n')
    assert not any(name.startswith("bookkeeping") for name in by_name())


@pytest.mark.parametrize("tail", [b'{"event": "run", "sta', b'{"event": "run"}'])
def test_the_doctor_names_a_queue_file_that_ends_in_a_line_with_no_line_end(
        monkeypatch, tail):
    from moxi_rounds import lander, queue_file

    monkeypatch.setattr(lander, "queue_repos", lambda: ["proj-a"])
    path = queue_file.queue_file("proj-a")
    assert "no line end" not in repr(list(doctor._queues()))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(tail)
    (row,) = doctor._queues()
    assert "no line end" in row.detail
    assert_remedy(row, "The merge queue ends with an incomplete line, so builds cannot join or land",
                  f"Repair or remove the last line of {path}")


def test_the_index_row_says_when_only_the_newest_logs_were_compared_whole(monkeypatch):
    monkeypatch.setattr(doctor.index, "usable", lambda: True)
    monkeypatch.setattr(doctor.os.path, "getsize", lambda _path: 1)
    monkeypatch.setattr(doctor.index, "compared", lambda homes, *, newest:
                        doctor.index.Compared([], 70, newest))
    row = doctor._index([])
    assert row.state == "ok"
    assert row.detail == (f"{paths.index_file()} was made from the 70 logs as they are now, "
                          f"and says what the {doctor.WHOLE_LOGS} written last say")


@pytest.mark.parametrize("bad, why", [
    (b"not json", "not JSON"),
    (b'["a", "list"]', "JSON but no object"),
    (b'{"event": "run", "note": "\xff\xfe"}', "not UTF-8"),
], ids=["not-json", "no-object", "not-utf8"])
def test_the_doctor_names_a_queue_file_it_cant_read_and_goes_on(monkeypatch, bad, why):
    from moxi_rounds import lander, queue_file

    monkeypatch.setattr(lander, "queue_repos", lambda: ["proj-a", "proj-b"])
    path = queue_file.queue_file("proj-a")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b'{"event": "run"}\n' + bad + b'\n{"event": "run"}\n')
    with pytest.raises((ValueError, AttributeError)):
        queue_file.read("proj-a")   # the lander still stops at the line

    found = by_name()

    row = found["queue proj-a"]
    assert row.state == "warn", row
    assert f"line 2 of the queue file can't be read ({why})" in row.detail
    assert_remedy(row, "The merge queue cannot advance because it cannot read an entry",
                  f"Repair or remove line 2 of {path}")
    assert found["queue proj-b"].state == "ok"
    assert {"check lock", "private files", "leftovers"} <= set(found)


def test_the_doctor_names_a_queue_file_whose_fields_dont_fold(monkeypatch):
    from moxi_rounds import lander, queue_file

    monkeypatch.setattr(lander, "queue_repos", lambda: ["proj-a"])
    path = queue_file.queue_file("proj-a")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b'{"event": "batch", "state": "built", "members": 5}\n')

    (row,) = doctor._queues()

    assert row.state == "warn" and "the queue file can't be read (TypeError" in row.detail
    assert_remedy(row, "An entry has invalid fields, so the merge queue cannot advance",
                  f"Find the entry with invalid fields in {path} and repair or remove it")



def test_with_the_timer_off_a_queue_with_no_lander_says_nobody_is_told(
        monkeypatch, write_config):
    from moxi_rounds import lander, queue_file

    monkeypatch.setattr(lander, "queue_repos", lambda: ["proj-a"])
    monkeypatch.setattr(lander, "seen_running", lambda repo, env=None: False)
    queue_file.append("proj-a", {"event": queue_file.JOIN, "round": "proj-a/r",
                                 "stage": "B1", "tip": "a" * 40, "main": "b" * 40,
                                 "urgent": False, "by": "coder"})
    (row,) = doctor._queues()
    assert row.state == "warn" and "notices.timer is off, so nobody is told" in row.detail
    assert_remedy(row, "Builds are waiting in the merge queue and no lander is running",
                  "Start the lander for this merge queue", "moxi rounds queue --repo proj-a")
    write_config("[notices]\ntimer = true\n")
    (row,) = doctor._queues()
    assert row.detail == "1 member(s) wait and no lander runs"
    assert_remedy(row, "Builds are waiting in the merge queue and no lander is running",
                  "Start the lander for this merge queue", "moxi rounds queue --repo proj-a")


def timer_failed(count: int) -> None:
    from moxi_rounds import pass_record

    for _ in range(count):
        pass_record.begin("notices")
        pass_record.end("notices", failed=("small fixes", "KeyError: x"))


def test_the_notice_timer_row_shows_its_failed_passes_and_with_the_timer_off_no_warning(
        write_config):
    timer_failed(2)
    (row,) = doctor._notice_timer()
    assert row.state == "ok" and "notices.timer is off, so no pass runs" in row.detail
    assert "2 failed pass(es) in a row (the newest at the step small fixes)" in row.detail
    write_config("[notices]\ntimer = true\n")
    (row,) = doctor._notice_timer()
    assert row.state == "warn" and row.detail.startswith("the timer's 2 pass(es) in a row")
    assert "KeyError: x" in row.detail
    assert_remedy(row, "The notice timer has failed",
                  "Read the notice timer log and fix the reported error. "
                  "The timer tries again every 15 minutes")
    assert "notice timer" in by_name()


@pytest.mark.parametrize("timer_on", [False, True], ids=["driver", "timer-and-driver"])
def test_the_notice_timer_row_names_the_rounds_due_with_an_error(write_config, timer_on):
    from moxi_rounds import driving

    if timer_on:
        write_config("[notices]\ntimer = true\n")
        timer_failed(2)

    def seed(found):
        found["rounds"]["proj-a/one"] = 1.0
        found.setdefault("failed", {})["proj-a/one"] = {
            "count": 4, "since": "2026-12-01T10:00:00Z", "id": "a1", "told": [],
            "words": "OSError: the log can't be written"}
        return found

    driving._update_due(seed)
    (row,) = doctor._notice_timer()
    assert row.state == "warn"
    assert ("1 round(s) stay due for the driver with an error: proj-a/one, 4 in a row: "
            "OSError: the log can't be written, and nobody is named to hear of it") in (
        row.detail)
    drive_words = ("Fix the reported error for each round, then retry it with "
                   "moxi rounds drive ROUND using its round name in place of ROUND")
    if timer_on:
        assert_remedy(row, "The notice timer has failed and some rounds could not advance",
                      "Read the notice timer log and fix the reported error. "
                      f"The timer tries again every 15 minutes. {drive_words}")
    else:
        assert_remedy(row, "Some rounds could not advance when the driver tried them", drive_words)

# -- the first in line, read as the line reads it ------------------------------------------

def stale_ticket(path: Path) -> None:
    """Make the ticket at `path` read as untouched for longer than a ticket stays fresh."""
    import time

    then = time.time() - check_line.TICKET_STALE_S - 30
    os.utime(path, (then, then))


def test_a_lander_first_beside_a_pre_check_parts_place_is_not_said_to_wait_on_it(
        write_config, holder, monkeypatch):
    write_config("[check_lock]\nat_once = 2\nneed_mib = 2048\n")
    monkeypatch.setattr(check_line, "available_mib", lambda: 8192)
    held = hold(holder, 1, memory_mib=1024)
    with_fields(1, step=check_line.PRECHECK_STEP, part="lint", alone=True)
    lander = wait_in_line("queue/proj-a", "b3", memory_mib=1024, first=True)
    by_lander = by_name()["check lock"].detail
    check_line.remove(lander)
    wait_in_line("proj-a/w", "B1", memory_mib=1024)
    by_check = by_name()["check lock"].detail
    held.stdin.close()

    assert "the first in line waits" not in by_lander
    assert by_check.endswith("; the first in line waits: proj-a/other B1 runs alone")


@pytest.mark.parametrize("beside", [False, True], ids=["none-held", "beside"])
@pytest.mark.parametrize("gate, words", [
    ("start_free_mib = 4096",
     "waiting for free memory: 2.0G available, any start needs 4.0G"),
    ('start_spacing_s = { "2" = 30 }',
     "waiting for the machine's load: 5.0, a start needs it under 2"),
], ids=["floor", "load"])
def test_the_doctor_names_the_gate_that_holds_the_first_in_line(
        write_config, holder, monkeypatch, gate, words, beside):
    write_config(f"[check_lock]\nat_once = 2\n{gate}\n")
    monkeypatch.setattr(check_line, "available_mib", lambda: 2048)
    monkeypatch.setattr(check_line, "load_now", lambda: 5.0)
    held = hold(holder, 1, memory_mib=100) if beside else None
    wait_in_line("proj-a/w", "B1", memory_mib=100)

    detail = by_name()["check lock"].detail
    if held is not None:
        held.stdin.close()

    assert detail.endswith(
        f"; the first in line is held by the gate before any start: {words}")


def test_the_doctor_names_the_spacing_while_the_last_start_holds_its_place(
        write_config, holder, monkeypatch):
    import time

    write_config('[check_lock]\nat_once = 2\nstart_spacing_s = { "8" = 600 }\n')
    monkeypatch.setattr(check_line, "available_mib", lambda: 8192)
    monkeypatch.setattr(check_line, "load_now", lambda: 1.0)
    path = checking.lock_file()
    tag = a_tag()
    wait_in_line("proj-a/w", "B1", memory_mib=100)
    check_line.last_start_file(path).write_text(
        json.dumps({"at_s": time.time() - 5, "k": 1, "run_tag": tag}), encoding="utf-8")
    gone = by_name()["check lock"].detail
    held = hold(holder, 1, memory_mib=100)
    with_fields(1, run_tag=tag)

    detail = by_name()["check lock"].detail
    held.stdin.close()

    assert "held by the gate" not in gone   # the run started last holds no place
    assert ("; the first in line is held by the gate before any start: waiting between "
            "starts: 600 s apart at load 1.0, the last ") in detail


def test_a_stale_ticket_at_the_head_is_not_the_first_in_line_described(
        write_config, holder, monkeypatch):
    write_config("[check_lock]\nat_once = 2\nworkers_max = 16\n")
    monkeypatch.setattr(check_line, "available_mib", lambda: 8192)
    held = hold(holder, 1, memory_mib=100)
    with_fields(1, workers=12)
    stale_ticket(wait_in_line("proj-a/s", "B1", memory_mib=100, workers=2))
    wait_in_line("proj-a/w", "B1", memory_mib=100, workers=8)

    row = by_name()["check lock"]
    held.stdin.close()

    assert ("; the first in line waits for test workers: 12 of 16 in use, its 8; "
            in row.detail)
    assert_remedy(row, "The check queue is skipping a ticket that stopped updating",
                  f"Resume process {os.getpid()} to restore its place in line, or end it")


def test_the_doctor_says_the_window_after_a_whole_check_holds_the_first_in_line(
        write_config):
    import time

    write_config("[check_lock]\nat_once = 2\nbetween_checks_s = 600\n")
    wait_in_line("proj-a/w", "B1")
    check_line.window_file(checking.lock_file()).write_text(
        json.dumps({"at_s": time.time()}), encoding="utf-8")
    held_back = by_name()["check lock"].detail
    wait_in_line("proj-a/p", "B2", step=check_line.PRECHECK_STEP, part="lint")

    detail = by_name()["check lock"].detail

    assert ("; the first in line is a whole check waiting for the window after a whole "
            "check (check_lock.between_checks_s): runs that are not whole checks may "
            "start first for ") in held_back
    assert detail.index("proj-a/p B2") < detail.index("proj-a/w B1")
    assert "waiting for the window" not in detail


def test_a_poll_of_the_line_and_the_doctor_find_the_same_first_and_reason(
        write_config, holder, monkeypatch):
    from test_check_slots import fields

    from moxi_rounds import settings as own

    write_config("[check_lock]\nat_once = 2\nworkers_max = 16\n")
    monkeypatch.setattr(check_line, "available_mib", lambda: 8192)
    held = hold(holder, 1, memory_mib=100)
    with_fields(1, workers=12)
    stale_ticket(wait_in_line("proj-a/s", "B1", memory_mib=100, workers=2))
    fronts: list = []
    if hasattr(check_line, "front"):
        reading = check_line.front
        monkeypatch.setattr(check_line, "front",
                            lambda *args, **kwargs: fronts.append(
                                reading(*args, **kwargs)) or fronts[-1])
    seen: dict = {}

    class Polled(Exception):
        pass

    def on_poll(ticket: Path) -> None:
        row = by_name()["check lock"]
        assert_remedy(row, "The check queue is skipping a ticket that stopped updating",
                      f"Resume process {os.getpid()} to restore its place in line, or end it")
        seen.update(ticket=ticket, detail=row.detail,
                    reason=check_line.ticket_at(ticket).fields[check_line.WAITING_ON])
        raise Polled

    with pytest.raises(Polled), check_line.slot(
            checking.lock_file(), fields("proj-a/w"), memory_mib=100, workers=8,
            limits=lambda: checking.lock_limits(own.load()), available=lambda: 8192,
            on_poll=on_poll):
        pass
    held.stdin.close()

    assert seen["reason"] == "workers"
    assert ("; the first in line waits for test workers: 12 of 16 in use, its 8; "
            in seen["detail"])
    (found,) = fronts
    assert found.ticket.path == seen["ticket"]
    assert found.decision.reason == seen["reason"]
