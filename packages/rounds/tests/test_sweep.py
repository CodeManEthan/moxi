"""The sweep of leftover folders: candidates only from ended builds' records on this
machine, the removal rule's two halves and the sweep's own rules (every log read, no
process using the folder, quiet for the grace), armed as it ships and a dry run once
switched off, one run at a time, and a log line for each removal and each trash rename
and delete."""

from __future__ import annotations

import contextlib
import errno
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from unittest.mock import Mock

import pytest
from moxi import git as core_git
from moxi import times as moxi_times
from moxi import files, owned
from moxi_dev.testing import PROC_WAIT_S

from moxi_rounds import (batching, builds, checking, cli, commissioning, doctor, folders,
                         gitreads, log, opening, places, removal, sweeping)
from moxi_rounds import settings as own
from moxi_rounds import state as states

ROUND = "proj-a/a-round"
OTHER = "proj-a/b-round"
POINTER = "comms:1234567"
ARMED = "[sweep]\narmed = true\n"
UNARMED = "[sweep]\narmed = false\n"


@pytest.fixture
def repo(git_repo, tmp_path):
    from moxi import cli as moxi_cli

    assert moxi_cli.main(["projects", "add", "proj-a", "--root", str(git_repo.root)]) == 0
    assert moxi_cli.main(["projects", "set", "proj-a", "--notes-root",
                          str(tmp_path / "notes")]) == 0
    exclude = git_repo.root / ".git" / "info" / "exclude"
    exclude.parent.mkdir(parents=True, exist_ok=True)
    exclude.write_text(".venv\n__pycache__\n.env\n", encoding="utf-8")
    return git_repo


@pytest.fixture
def later(monkeypatch):
    """Read the sweep's clock three hours on, so what a test just made is quiet."""
    monkeypatch.setattr(sweeping, "_now", lambda: time.time() + 3 * 3600)


@pytest.fixture
def made(repo, tmp_path, write_config):
    """B1 commissioned on `work` with one commit of work, still open. Returns `(log,
    worktree repo, commission event)`."""
    write_config("")
    opening.open_round(ROUND, description="a placeholder round", by="planner",
                       flow="fix")
    path = log.round_log(tmp_path / "notes" / "rounds" / "a-round")
    log.append(path, "stage.declared",
               {"id": "B1", "repo": "proj-a", "branch": "work", "after": []},
               by="planner")
    commissioning.commission(ROUND, "B1", builder="coder", by="planner")
    event = commission(path)
    tree = type(repo)(placed(event, "worktree"))
    tree.commit("work.txt", "the work")
    return path, tree, event


@pytest.fixture
def ended(made, later):
    """`made`, dropped by a drop that stopped before it removed anything: both folders
    are left."""
    path, _tree, _event = made
    log.append(path, "build.dropped", {"stage": "B1", "by": "lead", "record": POINTER},
               by="planner")
    return made


def commission(path: Path) -> dict:
    state = states.fold(log.read_round(path))
    return checking.commission_of(state, builds.current(state, "B1"))


def placed(event: dict, kind: str) -> Path:
    """The place B1's commission `event` records for `kind`, read as rounds reads it: a
    record holds a place under the home folder from `~` (on Windows rounds' own folders
    are under it)."""
    return Path(places.expand_home(event[kind]))


def dry():
    return sweeping.account(settings=own.load())


def fates(swept) -> dict[str, tuple]:
    """Each leftover by kind: its fate and the check that kept it."""
    return {one.candidate.kind: (one.fate, None if one.kept is None else one.kept.check)
            for one in swept.leftovers}


def lines():
    return files.read_records(sweeping.log_file())


# -- what is a candidate ---------------------------------------------------------------------

def test_the_dry_run_names_both_dirs_of_an_ended_build_and_changes_nothing(ended):
    _path, _tree, event = ended

    swept = dry()

    assert fates(swept) == {"worktree": ("would go", None), "scratch": ("would go", None)}
    assert placed(event, "worktree").is_dir() and placed(event, "scratch").is_dir()
    assert not sweeping.log_file().exists() and not sweeping.lock_file().exists()


def test_a_deadline_dry_run_reads_git_side_by_side_and_keeps_candidate_order(
        ended, tmp_path, monkeypatch):
    _path, tree, _event = ended
    opening.open_round(OTHER, description="a placeholder round", by="planner", flow="fix")
    path = log.round_log(tmp_path / "notes" / "rounds" / "b-round")
    log.append(path, "stage.declared",
               {"id": "B1", "repo": "proj-a", "branch": "other", "after": []},
               by="planner")
    commissioning.commission(OTHER, "B1", builder="coder", by="planner")
    other = commission(path)
    log.append(path, "build.dropped", {"stage": "B1", "by": "lead", "record": POINTER},
               by="planner")
    expected = dry().leftovers
    first, second = tree.root.resolve(), placed(other, "worktree").resolve()
    reads = threading.Barrier(2)
    second_read = threading.Event()
    real_run, real_judge = core_git.run, removal.judge
    read_roots = set()
    monkeypatch.setattr(sweeping.os, "cpu_count", lambda: 2)
    deadline = time.monotonic() + PROC_WAIT_S

    def run(root, *args, **kwargs):
        if args[-3:] == ("ls-files", "-v", "-z") and Path(root).resolve() in (first, second):
            assert gitreads.sweep_deadline.get() == deadline
            assert 0 < kwargs["timeout_s"] <= PROC_WAIT_S and kwargs["grace_s"] == 0
            read_roots.add(Path(root).resolve())
            reads.wait(timeout=PROC_WAIT_S)
            if Path(root).resolve() == first:
                assert second_read.wait(PROC_WAIT_S)
        return real_run(root, *args, **kwargs)

    def judge(name, commissioned, kind, **kwargs):
        found = real_judge(name, commissioned, kind, **kwargs)
        if name == OTHER and kind == removal.WORKTREE:
            second_read.set()
        return found

    monkeypatch.setattr(core_git, "run", run)
    monkeypatch.setattr(removal, "judge", judge)
    assert sweeping.account(deadline=deadline).leftovers == expected
    assert read_roots == {first, second}
    assert second_read.is_set() and first.is_dir() and second.is_dir()


def test_a_git_read_that_uses_the_sweeps_deadline_leaves_the_scan_unanswered(
        ended, monkeypatch):
    _path, tree, _event = ended
    real_run = core_git.run
    deadline = time.monotonic() + PROC_WAIT_S
    monkeypatch.setattr(gitreads, "GIT_TIMEOUT_S", PROC_WAIT_S * 2)

    def run(root, *args, **kwargs):
        if Path(root).resolve() == tree.root.resolve():
            assert gitreads.sweep_deadline.get() == deadline
            assert 0 < kwargs["timeout_s"] <= PROC_WAIT_S
            return core_git.Answer(("git", *args), core_git.TIMED_OUT, None, b"", b"",
                                   kwargs["timeout_s"])
        return real_run(root, *args, **kwargs)

    monkeypatch.setattr(core_git, "run", run)
    with pytest.raises(gitreads.SweepDeadline):
        sweeping.account(deadline=deadline)


def test_the_removing_sweep_reads_the_next_dir_only_after_removing_the_first(
        ended, write_config, monkeypatch):
    _path, _tree, event = ended
    write_config(ARMED)
    real_judge = removal.judge
    reader = threading.current_thread()
    seen = []

    def judge(name, commissioned, kind, **kwargs):
        assert gitreads.sweep_deadline.get() is None
        assert threading.current_thread() is reader
        if kind == removal.SCRATCH:
            assert not placed(event, removal.WORKTREE).exists()
        seen.append(kind)
        return real_judge(name, commissioned, kind, **kwargs)

    monkeypatch.setattr(removal, "judge", judge)
    swept = sweeping.run(remove=True)

    assert seen == [removal.WORKTREE, removal.WORKTREE, removal.SCRATCH, removal.SCRATCH]
    assert fates(swept) == {"worktree": ("removed", None), "scratch": ("removed", None)}


def test_an_open_build_is_never_a_candidate(made, later, write_config):
    write_config(ARMED)
    swept = sweeping.run(remove=True)
    assert swept.leftovers == () and swept.clear
    assert placed(made[2], "worktree").is_dir() and placed(made[2], "scratch").is_dir()


def test_an_open_build_recording_the_same_place_keeps_an_ended_ones_dir(ended,
                                                                              tmp_path):
    _path, _tree, event = ended
    opening.open_round(OTHER, description="a placeholder round", by="planner",
                       flow="fix")
    fields = {key: value for key, value in event.items()
              if key not in ("v", "n", "at", "actor", "type")}
    log.append(log.round_log(tmp_path / "notes" / "rounds" / "b-round"),
               "build.commissioned", fields, by="planner")

    found = fates(dry())

    assert found == {"worktree": ("kept", "A1"), "scratch": ("kept", "A1")}


def test_a_record_from_another_host_is_kept_and_named(ended, monkeypatch):
    monkeypatch.setattr(places, "host", lambda: "box-1")
    assert fates(dry()) == {"worktree": ("kept", "A1"), "scratch": ("kept", "A1")}


def test_a_dir_no_record_names_is_never_a_candidate(ended, write_config):
    _path, _tree, event = ended
    write_config(ARMED)
    stray = placed(event, "worktree").parent / "not-recorded"
    stray.mkdir()
    (stray / ".rounds-build").write_text(
        (placed(event, "scratch") / ".rounds-build").read_text(encoding="utf-8"),
        encoding="utf-8")

    swept = sweeping.run(remove=True)

    assert {one.place for one in swept.leftovers} == {placed(event, "worktree"),
                                                      placed(event, "scratch")}
    assert (stray / ".rounds-build").is_file()


def test_the_lander_s_queue_worktree_is_never_a_candidate(ended, repo, write_config):
    _path, _tree, event = ended
    write_config(ARMED)
    place = batching.place_of(own.load(), "proj-a")
    assert place.parent == placed(event, "worktree").parent
    repo.git("worktree", "add", "--quiet", "--detach", str(place))

    swept = sweeping.run(remove=True)

    assert place not in {one.place for one in swept.leftovers}
    assert fates(swept) == {"worktree": ("removed", None), "scratch": ("removed", None)}
    assert (place / ".git").is_file()


def test_a_dir_already_gone_is_not_in_the_account(ended):
    _path, _tree, event = ended
    removal.delete(placed(event, "scratch"))
    assert set(fates(dry())) == {"worktree"}


# -- the removal rule's halves, in the account ------------------------------------------------

def test_an_unmarked_dir_is_named_and_never_removed(ended, write_config):
    _path, _tree, event = ended
    write_config(ARMED)
    (placed(event, "scratch") / ".rounds-build").unlink()

    swept = sweeping.run(remove=True)

    [scratch] = [one for one in swept.leftovers if one.candidate.kind == "scratch"]
    assert (scratch.fate, scratch.kept.check) == ("kept", "A4")
    assert "unmarked" in scratch.line()
    assert placed(event, "scratch").is_dir()


def test_a_worktree_holding_an_ignored_env_is_kept_and_its_paths_named(ended,
                                                                         write_config):
    _path, tree, event = ended
    write_config(ARMED)
    (tree.root / ".env").write_text("TOKEN=only here\n", encoding="utf-8")

    swept = sweeping.run(remove=True)

    [kept] = [one for one in swept.leftovers if one.candidate.kind == "worktree"]
    assert (kept.kept.check, kept.kept.work) == ("B3", (".env",))
    assert (tree.root / ".env").is_file()


def test_a_finish_with_no_merge_keeps_the_worktree_until_its_branch_is_on_the_target(
        made, later, repo):
    path, _tree, event = made
    log.append(path, "finish.done", {"stage": "B1", "tip": repo.rev("work")},
               by="planner")

    assert fates(dry())["worktree"] == ("kept", "B6")

    repo.merge("work")
    assert fates(dry())["worktree"] == ("would go", None)


# -- C, D, E ---------------------------------------------------------------------------------

def test_a_log_that_cant_be_read_keeps_every_dir_and_is_named(ended, tmp_path,
                                                                 write_config):
    _path, _tree, event = ended
    write_config(ARMED)
    opening.open_round(OTHER, description="a placeholder round", by="planner",
                       flow="fix")
    with log.round_log(tmp_path / "notes" / "rounds" / "b-round").open("ab") as fh:
        fh.write(b"not an event\n")

    row = doctor._leftovers()
    assert row.state == "warn"
    assert (row.problem, row.fix_words, row.fix_command) == (
        "The sweep found leftovers it cannot safely remove",
        "Review the reason the sweep kept each leftover and address it before retrying",
        None)

    swept = sweeping.run(remove=True)

    assert fates(swept) == {"worktree": ("kept", "C"), "scratch": ("kept", "C")}
    assert len(swept.unreadable) == 1 and "b-round" in swept.unreadable[0]
    assert placed(event, "worktree").is_dir() and placed(event, "scratch").is_dir()


# Each user prints its own pid: on Windows a venv's python.exe runs the interpreter as its
# child, so the process using the folder is not the one `Popen` started.
_USERS = {
    "working folder": ("import os, sys, time; os.chdir(sys.argv[1]); print('up', "
                       "os.getpid(), flush=True); time.sleep(60)", {}),
    "open file": ("import os, sys, time; held = open(sys.argv[1] + '/held.txt', 'w'); "
                  "print('up', os.getpid(), flush=True); time.sleep(60)", {}),
    "argument word": ("import os, time; print('up', os.getpid(), flush=True); "
                      "time.sleep(60)", {}),
    "environment value": ("import os, time; print('up', os.getpid(), flush=True); "
                          "time.sleep(60)", {"PLACE_FOR_TEST": "{place}/bin"}),
}
_LINUX_USERS = {
    "mapped file": ("import mmap, os, sys, time; f = open(sys.argv[1] + '/mapped.bin', "
                    "'r+b'); m = mmap.mmap(f.fileno(), 0); f.close(); print('up', "
                    "os.getpid(), flush=True); time.sleep(60)", {}),
}


@pytest.mark.parametrize("use", [*_USERS, *(_LINUX_USERS if sys.platform == "linux"
                                             else {})])
def test_a_process_using_the_dir_keeps_it(ended, use):
    _path, _tree, event = ended
    place = placed(event, "scratch")
    (place / "mapped.bin").write_bytes(b"\0" * 4096)
    code, more = {**_USERS, **_LINUX_USERS}[use]
    env = {**os.environ, **{key: value.format(place=place) for key, value in more.items()}}
    argv = [sys.executable, "-c", code, str(place)]
    if use == "environment value":
        argv = argv[:3]
    process = subprocess.Popen(argv, env=env, stdout=subprocess.PIPE, text=True)
    try:
        said, own_pid = process.stdout.readline().split()
        assert said == "up"
        [scratch] = [one for one in dry().leftovers if one.candidate.kind == "scratch"]
    finally:
        process.kill()
        process.communicate(timeout=30)
    assert (scratch.fate, scratch.kept.check) == ("kept", "D")
    assert any(line.startswith(f"pid {own_pid} ") for line in scratch.kept.work)


@pytest.fixture
def file_holder(tmp_path):
    """A process whose one tie to `<tmp>/place` is a file it holds open there: it reads
    the path from stdin, so no argument word, environment value or working folder
    names the place. Yields the place and the holder's own pid."""
    place = tmp_path / "place"
    place.mkdir()
    code = ("import os, sys, time; held = open(sys.stdin.readline().strip(), 'w'); "
            "print('up', os.getpid(), flush=True); time.sleep(60)")
    process = subprocess.Popen([sys.executable, "-c", code], stdin=subprocess.PIPE,
                               stdout=subprocess.PIPE, text=True)
    try:
        process.stdin.write(f"{place / 'held.txt'}\n")
        process.stdin.flush()
        said, own_pid = process.stdout.readline().split()
        assert said == "up"
        yield place, own_pid
    finally:
        process.kill()
        process.communicate(timeout=30)


def test_where_open_files_are_read_apart_a_child_reads_them_and_this_process_never(
        file_holder, monkeypatch):
    import psutil

    place, own_pid = file_holder
    read_here = []
    monkeypatch.setattr(psutil.Process, "open_files",
                        lambda self: read_here.append(self.pid) or [])
    monkeypatch.setattr(owned, "_OPEN_FILES_APART", True)

    users = owned.Processes(reads=(owned.open_files,)).using([place])

    assert read_here == []
    assert [one.split(" (")[0] for one in users] == [f"pid {own_pid}"]
    assert users[0].endswith(str(place / "held.txt"))


def test_in_these_tests_the_read_apart_reads_only_the_test_s_own_processes(
        own_processes_only, tmp_path, monkeypatch):
    import psutil

    place = tmp_path / "place"
    place.mkdir()
    # The holder's parent ends once the holder is up, so it runs under no process of this
    # test's, as another xdist worker's processes do.
    holder = ("import os, sys, time; held = open(sys.argv[1], 'w'); "
              "print('up', os.getpid(), flush=True); time.sleep(60)")
    starter = ("import subprocess, sys; held = subprocess.Popen([sys.executable, '-c', "
               "sys.argv[1], sys.argv[2]], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, "
               "stderr=subprocess.DEVNULL, text=True); "
               "print(held.stdout.readline().strip(), flush=True)")
    started = subprocess.run([sys.executable, "-c", starter, holder, str(place / "held.txt")],
                             capture_output=True, text=True, timeout=60, check=True)
    said, own_pid = started.stdout.split()
    assert said == "up"
    try:
        monkeypatch.setattr(owned, "_OPEN_FILES_APART", True)
        own = owned.Processes(reads=(owned.open_files,)).using([place])
        monkeypatch.setattr(owned, "_OPEN_FILES_READ", own_processes_only)
        every = owned.Processes(reads=(owned.open_files,)).using([place])
    finally:
        with contextlib.suppress(psutil.NoSuchProcess):
            psutil.Process(int(own_pid)).kill()

    assert own == []
    assert [one.split(" (")[0] for one in every] == [f"pid {own_pid}"]


def test_an_open_files_read_apart_that_outlasts_its_time_counts_as_nothing(
        file_holder, monkeypatch):
    place, _own_pid = file_holder
    monkeypatch.setattr(owned, "_OPEN_FILES_APART", True)
    monkeypatch.setattr(owned, "_OPEN_FILES_READ", "import time; time.sleep(120)")
    monkeypatch.setattr(owned, "OPEN_FILES_TIMEOUT_S", 2.0)
    began = time.monotonic()

    users = owned.Processes(reads=(owned.open_files,)).using([place])

    assert users == []
    assert time.monotonic() - began < 30


@pytest.mark.skipif(sys.platform == "win32",
                    reason="the child reads Windows' handle table, not psutil's open files")
def test_a_process_whose_open_files_do_not_answer_costs_the_read_only_that_process(
        file_holder, monkeypatch):
    place, own_pid = file_holder
    stuck = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        never = ("import psutil, threading\n"
                 "real = psutil.Process.open_files\n"
                 "def open_files(self):\n"
                 f"    if self.pid == {stuck.pid}:\n"
                 "        threading.Event().wait()\n"
                 "    return real(self)\n"
                 "psutil.Process.open_files = open_files\n")
        monkeypatch.setattr(owned, "_OPEN_FILES_APART", True)
        monkeypatch.setattr(owned, "_OPEN_FILES_READ", never + owned._OPEN_FILES_READ)
        monkeypatch.setattr(owned, "OPEN_FILES_TIMEOUT_S", 20.0)
        began = time.monotonic()

        users = owned.Processes(reads=(owned.open_files,)).using([place])

        assert time.monotonic() - began < 20
        assert [one.split(" (")[0] for one in users] == [f"pid {own_pid}"]
    finally:
        stuck.kill()
        stuck.communicate(timeout=30)


# A folder watched as a watcher such as watchdog watches it on Windows: a synchronous
# ReadDirectoryChangesW waits on the folder's handle, and the holder says it is up once a
# name asked of that handle doesn't answer, so the watch is pending.
WATCHER = r"""import ctypes, os, sys, threading
from ctypes import wintypes as w
kernel = ctypes.WinDLL("kernel32", use_last_error=True)
kernel.CreateFileW.restype = w.HANDLE
handle = kernel.CreateFileW(sys.argv[1], 1, 7, None, 3, 0x02000000, None)
buffer = ctypes.create_string_buffer(4096)
got = w.DWORD()
threading.Thread(target=lambda: kernel.ReadDirectoryChangesW(
    w.HANDLE(handle), buffer, 4096, True, 1, ctypes.byref(got), None, None),
    daemon=True).start()
name = ctypes.create_unicode_buffer(32768)
while True:
    asked = threading.Thread(target=lambda: kernel.GetFinalPathNameByHandleW(
        w.HANDLE(handle), name, 32768, 0), daemon=True)
    asked.start()
    asked.join(0.2)
    if asked.is_alive():
        break
print("up", os.getpid(), flush=True)
threading.Event().wait()
"""


@pytest.mark.skipif(sys.platform != "win32", reason="a synchronous folder watch is Windows'")
def test_a_watched_place_s_handle_costs_the_read_only_that_handle(file_holder):
    place, own_pid = file_holder
    (place / "watched").mkdir()
    watcher = subprocess.Popen([sys.executable, "-c", WATCHER, str(place / "watched")],
                               stdout=subprocess.PIPE, text=True)
    try:
        said, _watcher_pid = watcher.stdout.readline().split()
        assert said == "up"
        began = time.monotonic()

        users = owned.Processes(reads=(owned.open_files,)).using([place])

        assert time.monotonic() - began < owned.OPEN_FILES_TIMEOUT_S / 3
        assert f"pid {own_pid}" in [one.split(" (")[0] for one in users]
    finally:
        watcher.kill()
        watcher.communicate(timeout=30)


def test_a_read_that_fails_as_a_process_changes_costs_only_that_read(tmp_path, monkeypatch):
    import psutil

    place = tmp_path / "place"
    place.mkdir()
    env = {**os.environ, "HELD_AT": str(place)}
    sleeper = [sys.executable, "-c", "import time; time.sleep(60)"]
    started = [subprocess.Popen(sleeper, cwd=place, env=env) for _ in range(3)]
    unread_env, unread_name, read = (one.pid for one in started)
    try:
        real_env_read, real_name = psutil.Process.environ, psutil.Process.name

        def env_read(self):
            if self.pid == unread_env:
                raise SystemError("<built-in function proc_environ> returned a result "
                                  "with an exception set")
            return real_env_read(self)

        def name(self):
            if self.pid == unread_name:
                raise SystemError("<built-in function proc_name> returned a result "
                                  "with an exception set")
            return real_name(self)

        monkeypatch.setattr(psutil.Process, "environ", env_read)
        monkeypatch.setattr(psutil.Process, "name", name)

        cwd = psutil.Process(unread_env).cwd()
        table = {pid: used for pid, _name, used in owned.process_table(
            reads=(owned.env_values, owned.cwd))}
        users = owned.Processes(reads=(owned.env_values,)).using([place])
    finally:
        for one in started:
            one.kill()
            one.communicate(timeout=30)

    assert unread_name not in table
    assert table[unread_env] == (cwd,)
    assert str(place) in table[read]
    found = {int(one.split()[1]) for one in users}
    assert unread_env not in found
    assert unread_name not in found
    assert read in found


def test_a_file_changed_within_the_grace_keeps_the_dir(ended):
    _path, _tree, event = ended
    written = placed(event, "scratch") / "out.log"
    written.write_text("still being written\n", encoding="utf-8")
    soon = time.time() + 2.5 * 3600
    os.utime(written, (soon, soon))

    [scratch] = [one for one in dry().leftovers if one.candidate.kind == "scratch"]

    assert scratch.kept.check == "E"
    assert scratch.kept.why == f"{written} changed within the grace of 2 hours"


def test_a_marker_written_within_the_grace_keeps_the_dir(ended):
    _path, _tree, event = ended
    marker = placed(event, "scratch") / ".rounds-build"
    data = json.loads(marker.read_text(encoding="utf-8"))
    data["at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + 2.5 * 3600))
    marker.write_text(json.dumps(data) + "\n", encoding="utf-8")

    [scratch] = [one for one in dry().leftovers if one.candidate.kind == "scratch"]

    assert scratch.kept.check == "E" and "marker was written" in scratch.kept.why
    assert moxi_times.moment(data["at"]) in scratch.kept.why
    assert data["at"] not in scratch.kept.why


@pytest.mark.skipif(sys.platform == "win32", reason="the change time is POSIX's")
def test_a_modified_time_set_back_still_reads_by_the_change_time(made, monkeypatch):
    path, _tree, event = made
    log.append(path, "build.dropped", {"stage": "B1", "by": "lead", "record": POINTER},
               by="planner")
    place = placed(event, "scratch")
    marker = place / ".rounds-build"
    data = json.loads(marker.read_text(encoding="utf-8"))
    data["at"] = "2020-01-01T00:00:00Z"
    marker.write_text(json.dumps(data) + "\n", encoding="utf-8")
    (place / "out.log").write_text("written now\n", encoding="utf-8")
    old = time.time() - 86400
    for one in (place / "out.log", marker, place):
        os.utime(one, (old, old))
    monkeypatch.setattr(sweeping, "_now", time.time)

    [scratch] = [one for one in dry().leftovers if one.candidate.kind == "scratch"]

    assert scratch.kept.check == "E" and "changed within the grace" in scratch.kept.why


# -- the arm ---------------------------------------------------------------------------------

def test_unarmed_remove_prints_the_dry_run_and_refuses_and_the_doctor_lists_the_same(
        ended, write_config, capsys):
    _path, _tree, event = ended
    write_config(UNARMED)

    assert cli.main(["drop", "--leftovers", "--remove"]) == 3

    said = capsys.readouterr()
    assert "dry run: sweep.armed is false" in said.out
    assert f"would go {placed(event, 'worktree')}" in said.out
    assert f"would go {placed(event, 'scratch')}" in said.out
    assert "sweep.armed is false" in said.err and "armed = true" in said.err
    assert placed(event, "worktree").is_dir() and placed(event, "scratch").is_dir()
    row = next(row for row in doctor.rows() if row.name == "leftovers")
    assert row.state == "warn"
    assert f"would go {placed(event, 'worktree')}" in row.detail
    assert f"would go {placed(event, 'scratch')}" in row.detail
    assert (row.problem, row.fix_words, row.fix_command) == (
        "The sweep found leftovers to clean up after ended builds",
        "The sweep is switched off (sweep.armed is false). The command only previews what "
        "the sweep would remove. To remove the leftovers, set armed = true under [sweep] "
        "in rounds' config and run moxi rounds drop --leftovers --remove",
        "moxi rounds drop --leftovers")
    assert not sweeping.log_file().exists() and not sweeping.started_file().exists()


def test_with_nothing_set_remove_takes_the_quiet_scratch_and_keeps_a_changed_worktree(
        ended, repo, capsys):
    _path, tree, event = ended
    (tree.root / "work.txt").write_text("changed and not committed", encoding="utf-8")

    assert cli.main(["drop", "--leftovers", "--remove"]) == 0

    said = capsys.readouterr().out
    assert "dry run" not in said
    assert f"removed {placed(event, 'scratch')}" in said
    assert not os.path.lexists(placed(event, "scratch"))
    assert (tree.root / "work.txt").read_text(encoding="utf-8") == "changed and not committed"
    assert f"kept {placed(event, 'worktree')}" in said and "work.txt" in said
    assert repo.git("worktree", "list", "--porcelain").count("worktree ") == 2


@pytest.fixture
def session_start(monkeypatch):
    """A session's start whose sweep runs here, in this process, where the test's clock
    reaches it: `start()` calls turns' `ready` listener and returns each command line it
    ran."""
    from moxi_rounds import listener

    ran = []

    def spawn():
        ran.append(listener.ARGV)
        assert cli.main(list(listener.ARGV[1:])) == 0
        return 0

    monkeypatch.setattr(listener, "_spawn", spawn)

    def start():
        assert listener.ready(object()) is None
        return ran

    return start


def test_with_nothing_set_a_session_s_start_takes_the_quiet_scratch_and_keeps_changed_work(
        ended, repo, session_start, capsys):
    _path, tree, event = ended
    (tree.root / "new.txt").write_text("new and not committed", encoding="utf-8")

    assert session_start() == [("rounds", "drop", "--leftovers", "--remove")]

    assert not os.path.lexists(placed(event, "scratch"))
    assert (tree.root / "new.txt").read_text(encoding="utf-8") == "new and not committed"
    assert repo.git("worktree", "list", "--porcelain").count("worktree ") == 2
    acts = [(one["act"], one["kind"]) for one in lines()]
    assert acts == [("renamed", "scratch"), ("deleted", "scratch")]
    assert f"kept {placed(event, 'worktree')}" in capsys.readouterr().out


def test_switched_off_by_the_config_command_a_session_s_start_takes_nothing(
        ended, session_start, capsys):
    from moxi import cli as moxi_cli

    _path, _tree, event = ended
    assert moxi_cli.main(["config", "set", "rounds", "sweep.armed", "false"]) == 0
    assert own.load()["sweep.armed"] is False

    assert session_start() == []
    assert cli.main(["drop", "--leftovers", "--remove"]) == 3
    assert f"would go {placed(event, 'scratch')}" in capsys.readouterr().out

    assert placed(event, "worktree").is_dir() and placed(event, "scratch").is_dir()
    assert not sweeping.log_file().exists() and not sweeping.started_file().exists()


# -- the hourly timer's run -----------------------------------------------------------------

@pytest.fixture
def no_turns(monkeypatch):
    """turns not installed: importing it fails, and Moxi finds no turns module."""
    from moxi import modules

    for name in [name for name in sys.modules if name.split(".")[0] == "moxi_turns"]:
        monkeypatch.delitem(sys.modules, name)
    monkeypatch.setitem(sys.modules, "moxi_turns", None)
    modules.reset()
    yield
    modules.reset()


@pytest.fixture
def no_refs(monkeypatch):
    """CI's refs on the remotes, which no run that starts by itself reads."""
    from moxi_rounds import ci_refs

    def account(*args, **kwargs):
        raise AssertionError("a run that starts by itself reached CI's refs on a remote")

    monkeypatch.setattr(ci_refs, "account", account)


def test_with_nothing_set_and_turns_not_installed_a_timer_run_takes_the_quiet_scratch(
        ended, repo, no_turns, no_refs, monkeypatch, capsys):
    import moxi.proc

    from moxi_rounds import sweep_timer

    _path, tree, event = ended
    # The pass runs in the timer's own process: it starts no other.
    monkeypatch.setattr(moxi.proc, "spawn", Mock(side_effect=AssertionError("spawned")))
    (tree.root / "new.txt").write_text("new and not committed", encoding="utf-8")
    from moxi import modules

    assert modules.load("turns").state != modules.PRESENT

    assert sweep_timer.main([]) == 0

    assert not os.path.lexists(placed(event, "scratch"))
    assert (tree.root / "new.txt").read_text(encoding="utf-8") == "new and not committed"
    assert repo.git("worktree", "list", "--porcelain").count("worktree ") == 2
    assert [(one["act"], one["kind"]) for one in lines()] == [("renamed", "scratch"),
                                                              ("deleted", "scratch")]
    said = capsys.readouterr().out
    assert f"kept {placed(event, 'worktree')}" in said
    assert "moxi-rounds-sweep: removed 1, kept 1, left 0" in said
    assert sweeping.started_file().is_file()


@pytest.mark.parametrize("key", ["armed", "at_start"])
def test_with_either_key_off_a_timer_run_removes_nothing_and_says_so(
        ended, write_config, monkeypatch, capsys, key):
    from moxi_rounds import sweep_timer

    _path, _tree, event = ended
    write_config(f"[sweep]\n{key} = false\n")
    monkeypatch.setattr(sweeping, "run", Mock(side_effect=AssertionError("it swept")))

    assert sweep_timer.main([]) == 0

    assert (f"sweep.{key} is false, so the sweep does not run; nothing removed"
            in capsys.readouterr().out)
    assert placed(event, "worktree").is_dir() and placed(event, "scratch").is_dir()
    assert not sweeping.log_file().exists() and not sweeping.started_file().exists()


def test_switched_off_by_the_config_command_a_timer_run_removes_nothing(ended, capsys):
    from moxi import cli as moxi_cli

    from moxi_rounds import sweep_timer

    _path, _tree, event = ended
    assert moxi_cli.main(["config", "set", "rounds", "sweep.armed", "false"]) == 0

    assert sweep_timer.main([]) == 0

    assert "sweep.armed is false" in capsys.readouterr().out
    assert placed(event, "worktree").is_dir() and placed(event, "scratch").is_dir()
    assert not sweeping.log_file().exists() and not sweeping.started_file().exists()


@pytest.mark.parametrize("route", ["session start", "timer", "by hand"])
def test_within_ten_minutes_of_a_removing_pass_by_any_route_a_timer_run_does_nothing(
        ended, session_start, monkeypatch, capsys, route):
    from moxi_rounds import sweep_timer

    if route == "session start":
        assert session_start() == [("rounds", "drop", "--leftovers", "--remove")]
    elif route == "timer":
        assert sweep_timer.main([]) == 0
    else:
        assert cli.main(["drop", "--leftovers", "--remove"]) == 0
    began = sweeping.started_file().read_text(encoding="utf-8")
    capsys.readouterr()
    real_run = sweeping.run
    monkeypatch.setattr(sweeping, "run", Mock(side_effect=AssertionError("it swept")))

    assert sweep_timer.main([]) == 0

    assert ("a removing sweep began less than 10 minutes ago, so this run does not "
            "sweep; nothing removed") in capsys.readouterr().out
    assert sweeping.started_file().read_text(encoding="utf-8") == began
    monkeypatch.setattr(sweeping, "run", real_run)
    eleven = time.time() - 11 * 60
    files.atomic_write(sweeping.started_file(), log.stamp(eleven) + "\n")

    assert sweep_timer.main([]) == 0

    assert sweeping.started_file().read_text(encoding="utf-8") != log.stamp(eleven) + "\n"


def test_while_another_pass_holds_the_lock_a_timer_run_removes_nothing(
        ended, holder, capsys):
    from moxi_rounds import sweep_timer

    _path, _tree, event = ended
    sweeping.lock_file().parent.mkdir(parents=True, exist_ok=True)
    held = holder(sweeping.lock_file())

    assert sweep_timer.main([]) == 75

    said = capsys.readouterr().out
    assert f"pid {held.own_pid}" in said and "nothing removed" in said
    assert placed(event, "worktree").is_dir() and placed(event, "scratch").is_dir()
    assert not sweeping.log_file().exists() and not sweeping.started_file().exists()


def test_a_timer_run_never_passes_refs_even_with_refs_armed(
        ended, write_config, no_refs, capsys):
    from moxi_rounds import sweep_timer

    _path, _tree, event = ended
    write_config("[sweep]\nrefs_armed = true\n")

    assert sweep_timer.main([]) == 0
    assert not os.path.lexists(placed(event, "scratch"))
    with pytest.raises(SystemExit) as refused:
        sweep_timer.main(["--refs"])
    assert refused.value.code == 2
    assert "unrecognized arguments: --refs" in capsys.readouterr().err


def test_with_a_config_it_can_t_read_a_timer_run_removes_nothing_and_fails(
        ended, write_config, capsys):
    from moxi_rounds import sweep_timer

    _path, _tree, event = ended
    write_config("[sweep\narmed = true\n")

    assert sweep_timer.main([]) == 1

    said = capsys.readouterr()
    assert "moxi-rounds-sweep: rounds' config can't be read (" in said.err
    assert "nothing removed" in said.err and said.out == ""
    assert placed(event, "worktree").is_dir() and placed(event, "scratch").is_dir()
    assert not sweeping.log_file().exists() and not sweeping.started_file().exists()


def test_with_nothing_set_the_doctor_s_fix_is_the_removing_command(ended):
    row = next(row for row in doctor.rows() if row.name == "leftovers")

    assert (row.state, row.fix_command) == ("warn", "moxi rounds drop --leftovers --remove")


def test_switched_off_in_the_file_no_run_removes_anything(ended, write_config, capsys):
    _path, _tree, event = ended
    write_config(UNARMED)

    swept = sweeping.run(remove=True)

    assert (swept.armed, swept.removing) == (False, False)
    assert fates(swept) == {"worktree": ("would go", None), "scratch": ("would go", None)}
    assert cli.main(["drop", "--leftovers"]) == 0
    said = capsys.readouterr().out
    assert f"would go {placed(event, 'scratch')}" in said
    assert f"then: set armed = true under [sweep] in rounds' config, then: {sweeping.REMOVE}" in said
    assert placed(event, "worktree").is_dir() and placed(event, "scratch").is_dir()
    assert not sweeping.log_file().exists() and not sweeping.started_file().exists()


def test_the_doctor_folds_only_logs_that_name_a_place_here_with_the_same_answer(
        ended, monkeypatch):
    _path, _tree, event = ended
    opening.open_round(OTHER, description="a placeholder round", by="planner", flow="fix")
    whole = dry()
    read, real = [], sweeping.log.read_round
    monkeypatch.setattr(sweeping.log, "read_round", lambda path: read.append(path) or real(path))
    homes, _unresolved = folders.homes()
    readable: dict = {}
    assert [row.state for row in doctor._logs(homes, readable)] == ["ok"]
    assert set(readable.values()) == {False} and len(readable) == 2

    known = sweeping.account(settings=own.load(), readable=readable)

    assert (known.leftovers, known.unreadable) == (whole.leftovers, whole.unreadable)
    assert {one.place for one in known.leftovers} == {placed(event, "worktree"),
                                                      placed(event, "scratch")}
    assert [path.parent.name for path in read] == ["a-round"]


def test_a_log_not_known_to_be_readable_is_read_and_named(ended):
    _path, _tree, _event = ended
    opening.open_round(OTHER, description="a placeholder round", by="planner", flow="fix")
    homes, _unresolved = folders.homes()
    broken = log.round_log(homes[0].round_dir("b-round"))
    with broken.open("ab") as fh:
        fh.write(b"cut")
    readable: dict = {}
    list(doctor._logs(homes, readable))
    assert broken not in readable
    [reason] = sweeping.account(settings=own.load(), readable=readable).unreadable
    assert "cut short" in reason


def test_the_doctor_row_is_ok_with_nothing_left(made):
    row = next(row for row in doctor.rows() if row.name == "leftovers")
    assert (row.state, row.fix) == ("ok", None)


def test_the_doctor_offers_a_dry_run_after_a_sweep_scan_error(monkeypatch):
    monkeypatch.setattr(sweeping, "account", Mock(side_effect=OSError("scan broke")))

    row = doctor._leftovers()

    assert row.state == "warn"
    assert "scan broke" in row.detail
    assert (row.problem, row.fix_words, row.fix_command) == (
        "The sweep could not check for leftovers from ended builds",
        "Address the reported error, then retry the sweep in dry-run mode",
        "moxi rounds drop --leftovers")


def test_armed_a_worktree_goes_by_git_its_branch_stays_and_scratch_goes_through_the_trash(
        ended, repo, write_config):
    _path, _tree, event = ended
    write_config(ARMED)

    row = doctor._leftovers()
    assert row.state == "warn"
    assert (row.problem, row.fix_words, row.fix_command) == (
        "The sweep found leftovers to clean up after ended builds",
        "Remove the leftovers that the sweep can safely clean up",
        "moxi rounds drop --leftovers --remove")

    swept = sweeping.run(remove=True)

    assert fates(swept) == {"worktree": ("removed", None), "scratch": ("removed", None)}
    assert not os.path.lexists(placed(event, "worktree")) and not os.path.lexists(placed(event, "scratch"))
    assert "work" in repo.git("branch", "--list", "work")
    assert repo.git("worktree", "list", "--porcelain").count("worktree ") == 1
    assert os.listdir(removal.trash_dir()) == []
    acts = [(one["act"], one["kind"], one.get("entry")) for one in lines()]
    assert acts == [("removed", "worktree", None),
                    ("renamed", "scratch", event["build"]),
                    ("deleted", "scratch", event["build"])]
    for one in lines():
        assert (one["round"], one["stage"], one["repo"], one["branch"], one["build"]) == (
            ROUND, "B1", "proj-a", "work", event["build"])
        assert one["proven"] == ["A", "B", "C", "D", "E"]
    assert sweeping.started_file().is_file()


def test_the_command_removes_and_prints_json(ended, write_config, capsys):
    _path, _tree, event = ended
    write_config(ARMED)

    assert cli.main(["drop", "--leftovers", "--remove", "--json"]) == 0

    found = json.loads(capsys.readouterr().out)
    assert (found["armed"], found["removing"]) == (True, True)
    assert {(one["kind"], one["fate"], one["place"]) for one in found["leftovers"]} == {
        ("worktree", "removed", str(placed(event, "worktree"))),
        ("scratch", "removed", str(placed(event, "scratch")))}


def test_a_rename_into_a_trash_on_another_disk_keeps_the_dir(ended, write_config,
                                                                monkeypatch):
    _path, _tree, event = ended
    write_config(ARMED)

    def across(*_args):
        raise OSError(errno.EXDEV, "Invalid cross-device link")

    monkeypatch.setattr(removal.os, "rename", across)
    swept = sweeping.run(remove=True)

    assert fates(swept)["scratch"] == ("kept", "removal")
    assert placed(event, "scratch").is_dir()


def test_a_trash_entry_a_stopped_run_left_is_deleted_by_the_next_and_others_are_left(
        made, write_config):
    write_config(ARMED)
    trash = removal.trash_dir()
    (trash / "0123456789abcdef" / "inner").mkdir(parents=True)
    (trash / "0123456789abcdef" / "inner" / "out.log").write_text("x", encoding="utf-8")
    (trash / "not-the-sweeps").mkdir()
    files.append_record(sweeping.log_file(), {
        "at": "2026-01-01T00:00:00Z", "act": "renamed", "place": "/nowhere",
        "round": ROUND, "stage": "B1", "repo": "proj-a", "branch": "work",
        "build": "0123456789abcdef", "kind": "scratch", "entry": "0123456789abcdef"})

    assert {one.name: one.fate for one in dry().trash} == {
        "0123456789abcdef": "would delete", "not-the-sweeps": "left"}
    swept = sweeping.run(remove=True)

    assert {one.name: one.fate for one in swept.trash} == {
        "0123456789abcdef": "deleted", "not-the-sweeps": "left"}
    assert sorted(os.listdir(trash)) == ["not-the-sweeps"]
    assert lines()[-1]["act"] == "deleted" and lines()[-1]["entry"] == "0123456789abcdef"


def test_a_second_run_while_one_holds_the_lock_stops(ended, holder, capsys):
    sweeping.lock_file().parent.mkdir(parents=True, exist_ok=True)
    held = holder(sweeping.lock_file())

    assert cli.main(["drop", "--leftovers"]) == 3

    assert f"pid {held.own_pid}" in capsys.readouterr().err


def test_a_run_starts_no_removal_after_its_time_limit(ended, write_config, monkeypatch):
    _path, _tree, event = ended
    write_config(ARMED)
    clock = iter([0.0] + [sweeping.TIME_LIMIT_S + 1] * 10)
    monkeypatch.setattr(sweeping, "_monotonic", lambda: next(clock))

    swept = sweeping.run(remove=True)

    assert swept.timed_out
    assert fates(swept) == {"worktree": ("left", None), "scratch": ("left", None)}
    assert placed(event, "worktree").is_dir() and placed(event, "scratch").is_dir()


def test_the_sweep_takes_no_round_and_no_pointer(capsys):
    assert cli.main(["drop", "proj-a/a-round", "--leftovers"]) == 2
    assert cli.main(["drop", "--leftovers", "--by", "lead", "--record", POINTER]) == 2
    assert cli.main(["drop", "--remove"]) == 2
    assert "--leftovers" in capsys.readouterr().err


# -- the settings ----------------------------------------------------------------------------

def test_the_sweep_settings_default_to_armed_at_start_two_hours_and_no_refs(write_config):
    write_config("")
    found = own.load()
    assert (found["sweep.armed"], found["sweep.at_start"], found["sweep.grace_hours"],
            found["sweep.refs_armed"]) == (True, True, 2, False)


@pytest.mark.parametrize("key", ["armed", "at_start"])
def test_a_file_that_sets_a_sweep_key_keeps_its_value(write_config, key):
    write_config(f"[sweep]\n{key} = false\n")
    found = own.load()
    other = "at_start" if key == "armed" else "armed"
    assert (found[f"sweep.{key}"], found[f"sweep.{other}"]) == (False, True)


@pytest.mark.parametrize("hours", [0, -1])
def test_a_grace_below_one_hour_is_refused(hours):
    from moxi.config import ConfigError

    with pytest.raises(ConfigError, match="sweep.grace_hours"):
        own.check_text(f"[sweep]\ngrace_hours = {hours}\n")


def test_a_trash_entry_the_sweep_deleted_once_is_left_and_named(made, write_config):
    write_config(ARMED)
    entry = removal.trash_dir() / "0123456789abcdef"
    (entry / "inner").mkdir(parents=True)
    (entry / "inner" / "out.log").write_text("x", encoding="utf-8")
    for act in ("renamed", "deleted"):
        files.append_record(sweeping.log_file(), {
            "at": "2026-01-01T00:00:00Z", "act": act, "place": "/nowhere",
            "round": ROUND, "stage": "B1", "repo": "proj-a", "branch": "work",
            "build": "0123456789abcdef", "kind": "scratch", "entry": "0123456789abcdef"})

    swept = sweeping.run(remove=True)

    [found] = swept.trash
    assert (found.name, found.fate) == ("0123456789abcdef", "left")
    assert "deleted it once" in found.why
    assert (entry / "inner" / "out.log").is_file()


def test_the_sweep_reads_the_work_again_before_it_removes(ended, write_config,
                                                           monkeypatch):
    _path, tree, _event = ended
    write_config(ARMED)
    judge = sweeping._judge

    def judge_then_write(candidate, *args, **kwargs):
        found = judge(candidate, *args, **kwargs)
        if candidate.kind == removal.WORKTREE:
            # Written after the first read and before the removal: git's own removal
            # takes an ignored file, so only the sweep's second read can keep it.
            (tree.root / ".env").write_text("TOKEN=only here\n", encoding="utf-8")
        return found

    monkeypatch.setattr(sweeping, "_judge", judge_then_write)
    swept = sweeping.run(remove=True)

    [kept] = [one for one in swept.leftovers if one.candidate.kind == "worktree"]
    assert (kept.fate, kept.kept.check, kept.kept.work) == ("kept", "B3", (".env",))
    assert (tree.root / ".env").read_text(encoding="utf-8") == "TOKEN=only here\n"


# -- the removal rule, each half whole --------------------------------------------------------

def _untracked_hidden_by_config(repo, tree, tmp_path):
    repo.git("config", "status.showUntrackedFiles", "no")
    (tree.root / "notes.txt").write_text("n", encoding="utf-8")
    return lambda: (tree.root / "notes.txt").read_text(encoding="utf-8") == "n"


def _skip_worktree(repo, tree, tmp_path):
    tree.commit("tracked.txt", "as committed")
    tree.git("update-index", "--skip-worktree", "tracked.txt")
    (tree.root / "tracked.txt").write_text("c", encoding="utf-8")
    return lambda: (tree.root / "tracked.txt").read_text(encoding="utf-8") == "c"


def _ignored(repo, tree, tmp_path):
    (tree.root / ".env").write_text("e", encoding="utf-8")
    return lambda: (tree.root / ".env").read_text(encoding="utf-8") == "e"


def _commit_no_ref_holds(repo, tree, tmp_path):
    tree.git("switch", "-q", "--detach")
    commit = tree.commit("detached.txt", "d")
    return lambda: (tree.root / "detached.txt").is_file() and bool(
        repo.git("cat-file", "-t", commit))


def _submodule(repo, tree, tmp_path):
    sub = type(repo)(tmp_path / "sub")
    sub.root.mkdir()
    sub.git("init", "-q", "-b", "main")
    sub.commit("inside.txt", "s")
    tree.git("-c", "protocol.file.allow=always", "submodule", "add", "-q",
             str(sub.root), "sub")
    tree.git("commit", "-q", "-m", "add a submodule")
    return lambda: (tree.root / "sub" / "inside.txt").read_text(encoding="utf-8") == "s\n"


def _locked(repo, tree, tmp_path):
    repo.git("worktree", "lock", "--reason", "kept by hand", str(tree.root))
    return lambda: (tree.root / "work.txt").is_file()


def _mounted(repo, tree, tmp_path, monkeypatch):
    (tree.root / "node_modules").mkdir()
    (tree.root / "node_modules" / "m").write_text("m", encoding="utf-8")
    monkeypatch.setattr(owned, "_mount_table",
                        lambda: [os.path.realpath(tree.root / "node_modules"), "/"])
    return lambda: (tree.root / "node_modules" / "m").read_text(encoding="utf-8") == "m"


@pytest.mark.parametrize("plant", [_untracked_hidden_by_config, _skip_worktree, _ignored,
                                   _commit_no_ref_holds, _submodule, _locked, _mounted])
def test_no_drop_or_sweep_takes_work_or_a_dir_rounds_did_not_make(
        made, later, repo, write_config, tmp_path, monkeypatch, plant):
    from moxi_rounds import dropping

    _path, tree, event = made
    write_config(ARMED)
    worktrees = places.worktree_dir(own.load())
    unmade = [worktrees / "proj-a" / "made-by-hand", tmp_path / "beside"]
    for one in unmade:
        one.mkdir(parents=True)
        (one / "keep.txt").write_text("k", encoding="utf-8")
    given = {"monkeypatch": monkeypatch} if plant is _mounted else {}
    still = plant(repo, tree, tmp_path, **given)

    dropping.drop_build(ROUND, "B1", by="operator", record=POINTER, run_by="planner")
    sweeping.run(remove=True)

    assert still() and tree.root.is_dir()
    assert all((one / "keep.txt").read_text(encoding="utf-8") == "k" for one in unmade)
    assert "work" in repo.git("branch", "--list", "work")
