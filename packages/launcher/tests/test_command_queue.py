"""Command jobs in the run queue: admission, the independent command lane, waiter
execution and ends, dependencies, presentation and tree-ending wall clocks."""

from __future__ import annotations

import os
import subprocess
import sys
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import exit as codes
from moxi import proc
from moxi_dev.testing import PROC_WAIT_S, wait_for

from moxi_launcher import cli, presets, queue, queue_store, store, targets, tick, waiter


@pytest.fixture(autouse=True)
def command_settings(monkeypatch):
    monkeypatch.setattr(queue, "_comms_installed", lambda comms: False)
    monkeypatch.setattr(tick, "_settings", lambda: {
        "queue.enabled": True,
        "queue.commands_max": 4,
        "queue.command_wall_clock_s": 14400,
    })


def script(tmp_path: Path, body: str) -> Path:
    path = tmp_path / f"command-{uuid.uuid4().hex}.py"
    path.write_text(body, encoding="utf-8")
    return path


def command_program(parent: Path, name: str, word: str = "ran") -> Path:
    """Make a native no-argument command that writes `word` to `ran.txt` in its working
    folder."""
    if sys.platform == "win32":
        path = parent / f"{name}.cmd"
        path.write_text(f"@echo {word}>ran.txt\n", encoding="utf-8")
    else:
        path = parent / name
        path.write_text(f"#!/bin/sh\nprintf {word} > ran.txt\n", encoding="utf-8")
        path.chmod(0o755)
    return path


def add_command(tmp_path: Path, job_id: str, program: Path, *args: str,
                cwd: Path | None = None, after: tuple[str, ...] = ()) -> queue_store.Job:
    work_dir = cwd or tmp_path / job_id
    work_dir.mkdir(parents=True, exist_ok=True)
    said = queue.add(queue.Asked(
        command=True, argv=(sys.executable, str(program), *args), job_id=job_id,
        cwd=str(work_dir), caller_cwd=str(tmp_path), after=after, notify="lead"))
    return queue_store.Job(**{**said.data["job"], "settings": said.data["job"]["settings"],
                              "runs": said.data["job"]["runs"]})


def find(job_id: str) -> queue_store.Job:
    conn = store.connect()
    try:
        found = queue_store.find(conn, job_id)
        assert found is not None
        return found
    finally:
        conn.close()


def wait_ended(job_id: str) -> queue_store.Job:
    wait_for(lambda: find(job_id).ended, timeout=30)
    return find(job_id)


def run_tick(**kwargs):
    """Run once the previous command waiter's settling has released the queue lock."""
    def available():
        done = tick.tick(room_api=None, teller=None, **kwargs)
        return done if done.data["outcome"] != "busy" else None

    return wait_for(available, timeout=30)


@pytest.mark.parametrize(("field", "value", "code"), [
    ("brief_file", "brief.md", "command-takes-no-brief"),
    ("harness", "codex", "command-takes-no-harness"),
    ("model", "a-model", "command-takes-no-model"),
    ("effort", "high", "command-takes-no-effort"),
    ("add_dir", ("more",), "command-takes-no-add-dir"),
    ("target", "headless", "command-takes-no-target"),
    ("pre_merge", ("main",), "command-takes-no-pre-merge"),
    ("preset", "seat.worker", "command-takes-no-preset"),
    ("run_limit_s", 60, "command-takes-no-run-limit-s"),
    ("run_limit_calls", 1, "command-takes-no-run-limit-calls"),
    ("max_budget_usd", 1.0, "command-takes-no-max-budget-usd"),
    ("hand_in_root", "notes", "command-takes-no-hand-in-root"),
    ("stop_at_commit", True, "command-takes-no-stop-at-commit"),
    ("keep_open", True, "command-takes-no-keep-open"),
    ("declaration", "d1", "command-takes-no-declaration"),
    ("round", "p/r", "command-takes-no-round"),
    ("step", "build", "command-takes-no-step"),
    ("stage", "B2", "command-takes-no-stage"),
])
def test_a_command_refuses_every_agent_only_row(tmp_path, field, value, code):
    with pytest.raises(queue.QueueRefused) as refused:
        queue.add(queue.Asked(command=True, argv=(sys.executable, "-c", "pass"),
                              caller_cwd=str(tmp_path), **{field: value}))
    assert refused.value.code == code
    conn = store.connect()
    try:
        assert queue_store.jobs(conn) == []
    finally:
        conn.close()


@pytest.mark.parametrize(("flag", "code"), [
    ("--max-budget-usd", "command-takes-no-max-budget-usd"),
    ("--run-limit-s", "command-takes-no-run-limit-s"),
    ("--run-limit-calls", "command-takes-no-run-limit-calls"),
])
def test_the_cli_refuses_zero_for_an_agent_only_command_flag(
        tmp_path, capsys, monkeypatch, flag, code):
    monkeypatch.chdir(tmp_path)
    assert cli.main([
        "queue", "add", "--command", flag, "0", "--",
        sys.executable, "-c", "pass",
    ]) == codes.USAGE
    assert f"[{code}]" in capsys.readouterr().err
    conn = store.connect()
    try:
        assert queue_store.jobs(conn) == []
    finally:
        conn.close()


def test_a_command_needs_argv_and_argv_needs_command(tmp_path):
    with pytest.raises(queue.QueueRefused) as no_argv:
        queue.add(queue.Asked(command=True, caller_cwd=str(tmp_path)))
    assert no_argv.value.code == "no-argv"
    with pytest.raises(queue.QueueRefused) as no_command:
        queue.add(queue.Asked(argv=(sys.executable, "-c", "pass"),
                              caller_cwd=str(tmp_path)))
    assert no_command.value.code == "argv-without-command"


def test_the_cli_keeps_every_word_after_the_command_separator(tmp_path, capsys):
    work_dir = tmp_path / "cli-work"
    work_dir.mkdir()
    program = script(tmp_path, "pass\n")
    assert cli.main([
        "queue", "add", "--command", "--id", "from-cli", "--cwd", str(work_dir),
        "--json", "--", sys.executable, str(program), "--a-command-flag", "two words",
    ]) == 0
    capsys.readouterr()
    queued = find("from-cli")
    assert queued.command == [
        sys.executable, str(program), "--a-command-flag", "two words",
    ]


def test_a_command_runs_without_a_rotation_entry_and_zero_ends_done(tmp_path):
    ran = tmp_path / "ran.txt"
    program = script(tmp_path, "import pathlib, sys\npathlib.Path(sys.argv[1]).write_text('yes')\n")
    job = add_command(tmp_path, "zero", program, str(ran))
    assert job.work == "command" and job.harness == "command"
    run_tick()
    ended = wait_ended("zero")
    assert ended.state == "done" and ran.read_text() == "yes"
    assert ended.last_run["end"]["status"] == 0
    conn = store.connect()
    try:
        notices = [event for event in queue_store.events(conn, ended.seq)
                   if event.kind == "notice"]
    finally:
        conn.close()
    assert len(notices) == 1
    assert "command" in notices[0].detail["text"]
    assert "done (exit 0)" in notices[0].detail["text"]
    assert "failed (exit" not in notices[0].detail["text"]


def test_missing_commands_each_end_once_with_no_chain_summary(tmp_path):
    for job_id in ("first", "second"):
        work_dir = tmp_path / job_id
        work_dir.mkdir()
        queue.add(queue.Asked(command=True, argv=("./missing",), job_id=job_id,
                              chain="missing-chain", cwd=str(work_dir),
                              caller_cwd=str(tmp_path), notify=f"{job_id}-lead"))

    run_tick()
    jobs = [find(job_id) for job_id in ("first", "second")]
    assert [job.state for job in jobs] == ["failed", "failed"]
    conn = store.connect()
    try:
        events = [event for job in queue_store.jobs(conn) for event in
                  queue_store.events(conn, job.seq)]
    finally:
        conn.close()
    notices = [event for event in events if event.kind == "notice"]
    assert len(notices) == 2
    assert [(event.job_id, event.detail["to"]) for event in notices] == [
        ("first", ["first-lead"]), ("second", ["second-lead"])]
    assert all(event.detail["text"].startswith(
        f"queue: missing-chain: {event.job_id} command ./missing failed (not-found")
        for event in notices)
    run_tick()
    conn = store.connect()
    try:
        assert sum(event.kind == "notice" for job in queue_store.jobs(conn)
                   for event in queue_store.events(conn, job.seq)) == 2
    finally:
        conn.close()


def test_removed_command_notice_names_removed(tmp_path):
    program = script(tmp_path, "pass\n")
    job = add_command(tmp_path, "removed", program)
    conn = store.connect()
    try:
        running = queue_store.update(
            conn, job.seq, expect=("waiting",), state="running", request_id="r-1",
            runs=[{"n": 1, "request_id": "r-1", "ended_by_hand": True}])
        ended = tick.settle(conn, running, None, {"status": -15, "signal": 15})
        notices = [event for event in queue_store.events(conn, ended.seq)
                   if event.kind == "notice"]
    finally:
        conn.close()
    assert ended.state == "removed"
    assert len(notices) == 1
    assert "command" in notices[0].detail["text"]
    assert "removed." in notices[0].detail["text"]
    assert "failed (exit" not in notices[0].detail["text"]


def test_a_relative_program_runs_from_the_job_cwd(tmp_path, monkeypatch):
    work_dir = tmp_path / "work"
    work_dir.mkdir()
    program = command_program(work_dir, "job-program")
    word = f".\\{program.name}" if sys.platform == "win32" else "./job-program"
    queue.add(queue.Asked(command=True, argv=(word,), job_id="relative",
                          cwd=str(work_dir), caller_cwd=str(tmp_path), notify="lead"))
    tick_dir = tmp_path / "tick"
    tick_dir.mkdir()
    monkeypatch.chdir(tick_dir)

    run_tick()
    ended = wait_ended("relative")
    conn = store.connect()
    try:
        launch = store.get(conn, ended.request_id)
    finally:
        conn.close()
    assert ended.state == "done" and (work_dir / "ran.txt").read_text().strip() == "ran"
    assert launch is not None and Path(launch.argv[0]).is_absolute()


def test_a_relative_path_entry_is_read_from_the_job_cwd(tmp_path, monkeypatch):
    work_dir = tmp_path / "work"
    bin_dir = work_dir / "bin"
    bin_dir.mkdir(parents=True)
    command_program(bin_dir, "path-tool")
    queue.add(queue.Asked(command=True, argv=("path-tool",), job_id="relative-path",
                          cwd=str(work_dir), caller_cwd=str(tmp_path), notify="lead"))
    tick_dir = tmp_path / "tick"
    tick_dir.mkdir()
    monkeypatch.chdir(tick_dir)

    run_tick(env={**os.environ, "PATH": "bin"})
    ended = wait_ended("relative-path")
    conn = store.connect()
    try:
        launch = store.get(conn, ended.request_id)
    finally:
        conn.close()
    assert ended.state == "done" and (work_dir / "ran.txt").read_text().strip() == "ran"
    assert launch is not None and Path(launch.argv[0]).is_absolute()


@pytest.mark.skipif(sys.platform == "win32",
                    reason="symlinks on Windows need a privilege the test runner may not have")
def test_a_relative_program_preserves_symlink_parent_components(tmp_path, monkeypatch):
    work_dir = tmp_path / "work"
    other_dir = tmp_path / "other"
    (other_dir / "subdir").mkdir(parents=True)
    work_dir.mkdir()
    (work_dir / "link").symlink_to(Path("../other/subdir"), target_is_directory=True)
    wrong = command_program(work_dir, "tool")
    wrong.write_text("#!/bin/sh\nprintf wrong > marker.txt\n", encoding="utf-8")
    wrong.chmod(0o755)
    intended = command_program(other_dir, "tool")
    intended.write_text("#!/bin/sh\nprintf intended > marker.txt\n", encoding="utf-8")
    intended.chmod(0o755)
    queue.add(queue.Asked(command=True, argv=("link/../tool",), job_id="symlink-program",
                          cwd=str(work_dir), caller_cwd=str(tmp_path), notify="lead"))
    tick_dir = tmp_path / "tick"
    tick_dir.mkdir()
    monkeypatch.chdir(tick_dir)

    run_tick()
    ended = wait_ended("symlink-program")
    assert ended.state == "done" and (work_dir / "marker.txt").read_text() == "intended"


@pytest.mark.skipif(sys.platform == "win32",
                    reason="symlinks on Windows need a privilege the test runner may not have")
def test_a_relative_path_entry_preserves_symlink_parent_components(tmp_path, monkeypatch):
    work_dir = tmp_path / "work"
    other_dir = tmp_path / "other"
    (other_dir / "subdir").mkdir(parents=True)
    work_dir.mkdir()
    (work_dir / "link").symlink_to(Path("../other/subdir"), target_is_directory=True)
    wrong = command_program(work_dir, "tool")
    wrong.write_text("#!/bin/sh\nprintf wrong > marker.txt\n", encoding="utf-8")
    wrong.chmod(0o755)
    intended = command_program(other_dir, "tool")
    intended.write_text("#!/bin/sh\nprintf intended > marker.txt\n", encoding="utf-8")
    intended.chmod(0o755)
    queue.add(queue.Asked(command=True, argv=("tool",), job_id="symlink-path",
                          cwd=str(work_dir), caller_cwd=str(tmp_path), notify="lead"))
    tick_dir = tmp_path / "tick"
    tick_dir.mkdir()
    monkeypatch.chdir(tick_dir)

    run_tick(env={**os.environ, "PATH": "link/.."})
    ended = wait_ended("symlink-path")
    assert ended.state == "done" and (work_dir / "marker.txt").read_text() == "intended"


def test_a_command_that_leaves_paths_uncommitted_is_not_read_or_told(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    for args in (("init", "-q", "-b", "main"),
                 ("-c", "user.name=t", "-c", "user.email=t@example.invalid",
                  "commit", "-q", "--allow-empty", "-m", "start")):
        subprocess.run(["git", "-C", str(work), *args], check=True, capture_output=True)
    program = script(tmp_path, "import pathlib\npathlib.Path('left.txt').write_text('x')\n")
    add_command(tmp_path, "leaves", program, cwd=work)
    run_tick()
    ended = wait_ended("leaves")
    assert ended.state == "done" and (work / "left.txt").exists()
    assert "dirty_at_start" not in ended.runs[0] and "uncommitted" not in ended.runs[0]
    conn = store.connect()
    try:
        texts = [event.detail["text"] for event in queue_store.events(conn, ended.seq)
                 if event.kind == "notice"]
    finally:
        conn.close()
    assert texts and not any("uncommitted" in text for text in texts)


def test_nonzero_fails_and_keeps_a_notice_with_argv_status_and_log(tmp_path):
    program = script(tmp_path, "raise SystemExit(7)\n")
    add_command(tmp_path, "seven", program)
    run_tick()
    ended = wait_ended("seven")
    assert ended.state == "failed" and ended.reason == "exit 7"
    conn = store.connect()
    try:
        notices = [event for event in queue_store.events(conn, ended.seq)
                   if event.kind == "notice"]
    finally:
        conn.close()
    assert len(notices) == 1
    text = notices[0].detail["text"]
    assert "seven command" in text and "exit 7" in text and "Run log:" in text


def test_a_missing_relative_program_ends_not_found(tmp_path, monkeypatch):
    work_dir = tmp_path / "missing"
    work_dir.mkdir()
    queue.add(queue.Asked(command=True, argv=("./nope",),
                          job_id="missing", cwd=str(work_dir), caller_cwd=str(tmp_path),
                          notify="lead"))
    tick_dir = tmp_path / "tick"
    tick_dir.mkdir()
    monkeypatch.chdir(tick_dir)
    run_tick()
    ended = find("missing")
    assert ended.state == "failed" and ended.reason == "not-found"
    conn = store.connect()
    try:
        [notice] = [event for event in queue_store.events(conn, ended.seq)
                    if event.kind == "notice"]
    finally:
        conn.close()
    assert "the command can't be started" in notice.detail["text"]


def _env_with_path(path: str | None) -> dict[str, str]:
    env = {key: value for key, value in os.environ.items() if key.upper() != "PATH"}
    return env if path is None else {**env, "PATH": path}


#: An empty `PATH` entry keeps the meaning it has always had on Linux and macOS.
ON_WINDOWS = pytest.mark.skipif(sys.platform != "win32",
                                reason="an empty PATH entry is skipped on Windows only")


@pytest.mark.parametrize("shape", [
    "plain",
    pytest.param("empty-first", marks=ON_WINDOWS),
    pytest.param("empty-last", marks=ON_WINDOWS),
    pytest.param("empty-between", marks=ON_WINDOWS),
])
def test_a_bare_name_is_looked_up_on_path(
        tmp_path, monkeypatch, shape):
    work_dir = tmp_path / "work"
    tools_dir = tmp_path / "tools"
    work_dir.mkdir()
    tools_dir.mkdir()
    command_program(work_dir, "madeupprog", "here")
    command_program(tools_dir, "madeupprog", "path")
    path = {"plain": str(tools_dir), "empty-first": os.pathsep + str(tools_dir),
            "empty-last": str(tools_dir) + os.pathsep,
            "empty-between": os.pathsep.join([str(tmp_path / "none"), "",
                                              str(tools_dir)])}[shape]
    queue.add(queue.Asked(command=True, argv=("madeupprog",), job_id="bare",
                          cwd=str(work_dir), caller_cwd=str(tmp_path), notify="lead"))
    monkeypatch.chdir(tmp_path)

    run_tick(env=_env_with_path(path))
    ended = wait_ended("bare")
    assert ended.state == "done" and (work_dir / "ran.txt").read_text().strip() == "path"


@pytest.mark.parametrize("path", [
    None,
    "{other}",
    pytest.param("", marks=ON_WINDOWS),
    pytest.param("{sep}", marks=ON_WINDOWS),
    pytest.param("{other}{sep}", marks=ON_WINDOWS),
])
def test_a_bare_name_only_in_the_job_cwd_is_refused_with_the_name_to_write(
        tmp_path, monkeypatch, path):
    work_dir = tmp_path / "work"
    other_dir = tmp_path / "other"
    work_dir.mkdir()
    other_dir.mkdir()
    program = command_program(work_dir, "madeupprog")
    if path is not None:
        path = path.format(sep=os.pathsep, other=other_dir)
    queue.add(queue.Asked(command=True, argv=("madeupprog",), job_id="folder-only",
                          cwd=str(work_dir), caller_cwd=str(tmp_path), notify="lead"))
    monkeypatch.chdir(tmp_path)

    run_tick(env=_env_with_path(path))
    ended = find("folder-only")
    assert ended.state == "failed" and ended.reason == "not-found"
    assert not (work_dir / "ran.txt").exists()
    conn = store.connect()
    try:
        [notice] = [event for event in queue_store.events(conn, ended.seq)
                    if event.kind == "notice"]
    finally:
        conn.close()
    text = notice.detail["text"]
    assert "madeupprog is not found on PATH; the command can't be started" in text
    if sys.platform == "win32":
        assert "write .\\madeupprog to run " in text
        assert program.name.lower() in text.lower()
    else:
        assert "write .\\" not in text


def test_the_refusal_of_a_bare_name_gives_the_form_to_write_only_on_windows(tmp_path):
    program = command_program(tmp_path, "madeupprog")
    refused = targets.NoCommand("madeupprog", "the command", cwd=str(tmp_path))
    plain = targets.NoCommand("madeupprog", "the command")
    assert plain.hint == "install madeupprog, or put it on PATH"
    if sys.platform == "win32":
        assert refused.hint == "write .\\madeupprog to run the one in its folder"
        assert program.name.lower() in refused.problem.lower()
    else:
        assert (refused.problem, refused.hint) == (plain.problem, plain.hint)
    named = targets.NoCommand(".\\madeupprog", "the command", cwd=str(tmp_path))
    assert named.hint == "install .\\madeupprog, or put it on PATH"


def test_a_dot_path_entry_still_reads_the_job_cwd(tmp_path, monkeypatch):
    work_dir = tmp_path / "work"
    work_dir.mkdir()
    command_program(work_dir, "madeupprog")
    queue.add(queue.Asked(command=True, argv=("madeupprog",), job_id="dot-entry",
                          cwd=str(work_dir), caller_cwd=str(tmp_path), notify="lead"))
    monkeypatch.chdir(tmp_path)

    run_tick(env=_env_with_path("."))
    ended = wait_ended("dot-entry")
    assert ended.state == "done" and (work_dir / "ran.txt").read_text().strip() == "ran"


def test_a_waiter_start_timeout_fails_the_launch_before_a_late_waiter_can_run(
        tmp_path, monkeypatch):
    ran = tmp_path / "ran.txt"
    program = script(tmp_path, "import pathlib, sys\npathlib.Path(sys.argv[1]).write_text('ran')\n")
    add_command(tmp_path, "late", program, str(ran))

    def timed_out(*args, **kwargs):
        raise TimeoutError("late waiter")

    monkeypatch.setattr(waiter, "start", timed_out)
    run_tick()
    ended = find("late")
    conn = store.connect()
    try:
        launch = store.get(conn, ended.request_id)
        assert ended.state == "failed" and ended.reason == "spawn-failed"
        assert launch is not None and launch.state == "failed"
        assert waiter.begin(conn, ended.request_id, ended.command, cwd=ended.cwd,
                            output=tmp_path / "late.log") is None
    finally:
        conn.close()
    assert not ran.exists()


def test_an_argv_past_the_launch_store_cap_fails_and_the_next_job_runs(tmp_path):
    oversized_dir = tmp_path / "oversized"
    oversized_dir.mkdir()
    queue.add(queue.Asked(
        command=True, argv=(sys.executable, "-c", "pass", "x" * store.CAP),
        job_id="oversized", cwd=str(oversized_dir), caller_cwd=str(tmp_path),
        notify="lead"))
    program = script(tmp_path, "pass\n")
    add_command(tmp_path, "valid", program)

    tick.tick(room_api=None, teller=None)
    oversized = find("oversized")
    assert oversized.state == "failed" and oversized.reason == "too-large"
    conn = store.connect()
    try:
        notices = [event for event in queue_store.events(conn, oversized.seq)
                   if event.kind == "notice"]
    finally:
        conn.close()
    assert len(notices) == 1 and "argv_json" in notices[0].detail["text"]
    assert wait_ended("valid").state == "done"
    run_tick()


def test_a_command_runs_the_resolved_batch_path_and_plain_spaces_stay_one_word(
        tmp_path, monkeypatch):
    work_dir = tmp_path / "resolved-work"
    work_dir.mkdir()
    resolved = tmp_path / "only-on-path.CMD"
    queue.add(queue.Asked(command=True, argv=("only-on-path", "two words"),
                          job_id="resolved", cwd=str(work_dir),
                          caller_cwd=str(tmp_path), notify="lead"))
    seen = {}
    monkeypatch.setattr(targets, "find",
                        lambda command, env, *, cwd=None: str(resolved))

    def start(launch, command, output):
        seen["command"] = list(command)
        store.set_state(launch.conn, launch.request_id, "started",
                        leaving=("spawning",), pid=999999, pid_started=1.0)
        return 999999

    monkeypatch.setattr(waiter, "start", start)
    run_tick()
    running = find("resolved")
    conn = store.connect()
    try:
        launch = store.get(conn, running.request_id)
    finally:
        conn.close()
    assert running.state == "running"
    assert seen["command"] == [str(resolved), "two words"]
    assert launch is not None and launch.argv == [str(resolved), "two words"]


@pytest.mark.parametrize("character", tuple('&|<>^%!"()\r\n'))
def test_a_batch_command_refuses_words_cmd_cannot_pass_safely(
        tmp_path, monkeypatch, character):
    work_dir = tmp_path / "batch-work"
    work_dir.mkdir()
    resolved = tmp_path / "unsafe.bat"
    queue.add(queue.Asked(command=True, argv=("unsafe", f"left{character}right"),
                          job_id="unsafe", cwd=str(work_dir),
                          caller_cwd=str(tmp_path), notify="lead"))
    monkeypatch.setattr(targets, "find",
                        lambda command, env, *, cwd=None: str(resolved))

    def must_not_start(*args, **kwargs):
        raise AssertionError("an unsafe batch argv was started")

    monkeypatch.setattr(waiter, "start", must_not_start)
    run_tick()
    ended = find("unsafe")
    conn = store.connect()
    try:
        notices = [event for event in queue_store.events(conn, ended.seq)
                   if event.kind == "notice"]
        assert store.get(conn, ended.request_id) is None
    finally:
        conn.close()
    assert ended.state == "failed" and ended.reason == "batch-argv"
    assert len(notices) == 1
    text = notices[0].detail["text"]
    assert str(resolved) in text and "run an .exe, or pass the words another way" in text


@pytest.mark.parametrize("check_status", [0, 9])
def test_after_runs_the_finish_only_after_a_done_check(tmp_path, check_status):
    checked = tmp_path / "checked.txt"
    finished = tmp_path / "finished.txt"
    check = script(tmp_path, "import pathlib, sys, time\npathlib.Path(sys.argv[1]).write_text('checked')\ntime.sleep(.2)\nraise SystemExit(int(sys.argv[2]))\n")
    finish = script(tmp_path, "import pathlib, sys\npathlib.Path(sys.argv[1]).write_text('finished')\n")
    add_command(tmp_path, "check", check, str(checked), str(check_status),
                cwd=tmp_path / "check-work")
    add_command(tmp_path, "finish", finish, str(finished), cwd=tmp_path / "finish-work",
                after=("check",))
    run_tick()
    assert find("finish").state == "waiting" and not finished.exists()
    wait_ended("check")
    run_tick()
    if check_status == 0:
        assert wait_ended("finish").state == "done" and finished.read_text() == "finished"
    else:
        held = find("finish")
        assert held.state == "waiting" and held.reason == "after-failed check"
        assert not finished.exists()


def test_commands_max_holds_the_next_command(tmp_path, monkeypatch):
    monkeypatch.setattr(tick, "_settings", lambda: {
        "queue.enabled": True, "queue.commands_max": 1,
        "queue.command_wall_clock_s": 14400,
    })
    sleeper = script(tmp_path, "import time\ntime.sleep(60)\n")
    add_command(tmp_path, "first", sleeper, cwd=tmp_path / "first-work")
    add_command(tmp_path, "second", sleeper, cwd=tmp_path / "second-work")
    run_tick()
    try:
        assert find("first").state == "running"
        assert find("second").reason == "commands-full"
        conn = store.connect()
        try:
            assert all(store.get(conn, one.request_id).harness != "command"
                       for one in store.candidates(conn))
        finally:
            conn.close()
    finally:
        queue.remove("first", end=True)
        wait_ended("first")
        queue.remove("second")


def test_a_watcher_counts_apart_holds_no_place_and_waits_watchers_full(tmp_path,
                                                                       monkeypatch):
    monkeypatch.setattr(tick, "_settings", lambda: {
        "queue.enabled": True, "queue.commands_max": 1, "queue.watchers_max": 1,
        "queue.command_wall_clock_s": 14400,
    })
    work = tmp_path / "shared"
    work.mkdir()
    sleeper = script(tmp_path, "import time\ntime.sleep(60)\n")
    stamp = script(tmp_path, "import os, sys, time\n"
                   "open(sys.argv[1], 'w').write(os.environ.get('MOXI_LAUNCHER_QUEUE_RUN', ''))\n"
                   "time.sleep(60)\n")
    for job_id in ("watch-1", "watch-2"):
        queue.add(queue.Asked(command=True, watcher=True, argv=(sys.executable, str(sleeper)),
                              job_id=job_id, cwd=str(work), caller_cwd=str(tmp_path),
                              notify="lead"))
    seen = tmp_path / "stamp.txt"
    add_command(tmp_path, "plain", stamp, str(seen), cwd=work)
    run_tick()
    try:
        assert find("watch-1").state == "running"
        assert find("watch-1").settings["count_apart"] is True
        assert find("watch-1").place is None
        assert find("watch-2").reason == "watchers-full"
        assert find("plain").state == "running"
        wait_for(seen.exists, timeout=30)
        wait_for(lambda: seen.read_text(encoding="utf-8") == find("plain").request_id,
                 timeout=30)
    finally:
        for job_id in ("watch-1", "plain"):
            queue.remove(job_id, end=True)
            wait_ended(job_id)
        queue.remove("watch-2")


def test_the_wall_clock_ends_a_command_process_tree(tmp_path, monkeypatch):
    # The bound is 3 s: on Linux a harness's start time reads up to 1 s early (the boot
    # time is kept in whole seconds), and the tree writes its child's pid well inside
    # the 2 s left (at most 0.12 s after its recorded start, 30 runs on a loaded machine).
    monkeypatch.setattr(tick, "COMMAND_WALL_CLOCK_S", (1, 86400))
    monkeypatch.setattr(tick, "_settings", lambda: {
        "queue.enabled": True, "queue.commands_max": 4,
        "queue.command_wall_clock_s": 3,
    })
    child_pid = tmp_path / "child.pid"
    tree = script(tmp_path, "import os, subprocess, sys, time\n"
                  "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
                  "open(sys.argv[1] + '.part', 'w').write(str(child.pid))\n"
                  "os.replace(sys.argv[1] + '.part', sys.argv[1])\n"
                  "time.sleep(60)\n")
    add_command(tmp_path, "bounded", tree, str(child_pid))
    stale_handoff = tick.handoff_path(find("bounded"), {"n": 1})
    stale_handoff.parent.mkdir(parents=True)
    stale_handoff.write_text("state: done\n", encoding="utf-8")
    run_tick()
    wait_for(child_pid.exists, timeout=PROC_WAIT_S, what=f"the child's pid in {child_pid}")
    ended = wait_ended("bounded")
    assert ended.state == "failed" and ended.reason == "wall-clock"
    pid = int(child_pid.read_text())
    wait_for(lambda: proc.identity(pid) is None, timeout=30)


class AgentLauncher:
    """An agent launch that records a running row without starting a process."""

    def __call__(self, request, *, env=None):
        conn = store.connect()
        try:
            store.insert(conn, request_id=request.request_id, by="queue", harness="codex",
                         target="headless", cwd=request.cwd, values={}, argv=["codex"],
                         env={}, posture="go")
            targets._on_started(conn, request.request_id, os.getpid())
        finally:
            conn.close()
        return SimpleNamespace(state="started", target="headless", reason=None)


@pytest.mark.parametrize("command_first", [False, True])
def test_command_jobs_and_agent_entries_take_no_room_from_each_other(
        tmp_path, command_first):
    presets.path().parent.mkdir(parents=True, exist_ok=True)
    presets.path().write_text("\n[rotation.codex]\nharness = \"codex\"\nmax_running = 1\n")
    sleeper = script(tmp_path, "import time\ntime.sleep(60)\n")
    brief = tmp_path / "brief.md"
    brief.write_text("Do the work.\n")
    acts = [lambda: add_command(tmp_path, "command-job", sleeper,
                                cwd=tmp_path / "command-work"),
            lambda: queue.add(queue.Asked(brief_file=str(brief), job_id="agent-job",
                                           harness="codex", cwd=str(tmp_path / "agent-work"),
                                           caller_cwd=str(tmp_path), notify="lead"))]
    (tmp_path / "agent-work").mkdir()
    if not command_first:
        acts.reverse()
    for act in acts:
        act()
    run_tick(launch=AgentLauncher())
    try:
        assert find("command-job").state == "running"
        assert find("agent-job").state == "running"
    finally:
        queue.remove("command-job", end=True)
        wait_ended("command-job")


def test_a_remove_whose_own_end_is_settled_first_is_not_refused(tmp_path, monkeypatch):
    sleeper = script(tmp_path, "import time\ntime.sleep(60)\n")
    add_command(tmp_path, "settled-first", sleeper)
    run_tick()
    assert find("settled-first").state == "running"
    real_end_run = queue.end_run

    def end_run_then_settle(conn, job, *, env=None):
        how = real_end_run(conn, job, env=env)
        wait_ended(job.job_id)
        return how

    monkeypatch.setattr(queue, "end_run", end_run_then_settle)
    said = queue.remove("settled-first", end=True)
    assert said.data["outcome"] == "removed" and "removed settled-first" in said.lines
    ended = find("settled-first")
    assert ended.state == "removed" and ended.reason == "removed by hand"
    conn = store.connect()
    try:
        kinds = [event.kind for event in queue_store.events(conn, ended.seq)]
    finally:
        conn.close()
    assert kinds.count("notice") == 1


def test_show_and_list_print_command_argv_status_and_log(tmp_path):
    program = script(tmp_path, "raise SystemExit(4)\n")
    add_command(tmp_path, "shown", program, "an argument")
    run_tick()
    wait_ended("shown")
    shown = queue.show("shown")
    text = "\n".join(shown.lines)
    assert "command" in text and "argv:" in text and "an argument" in text
    assert "exit status: exit 4" in text and "run log:" in text
    assert "hand-off" not in text and shown.data["handoffs"] == []
    listed = tick.listing()
    ended_line = next(line for line in listed.lines if "shown" in line)
    assert "command" in ended_line and Path(sys.executable).name in ended_line


def test_the_listing_shows_its_times_in_the_setting(tmp_path):
    from moxi_dev.testing import time_settings

    time_settings("Asia/Kolkata", "12-hour")
    program = script(tmp_path, "pass\n")
    add_command(tmp_path, "timed", program)
    run_tick()
    wait_ended("timed")
    listed = tick.listing()
    ended_line = next(line for line in listed.lines if "timed" in line)
    assert " at 20" in ended_line and "Z" not in ended_line.split(" at ", 1)[1]


def test_queue_first_ranks_lists_and_shows_a_command_job(tmp_path):
    program = script(tmp_path, "pass\n")
    add_command(tmp_path, "added-first", program)
    add_command(tmp_path, "moved-command", program)

    moved = queue.move_first(["moved-command"])
    assert moved.data["jobs"][0]["position"] == 1
    assert moved.data["jobs"][0]["first_rank"] is not None
    waiting = tick.listing().data["waiting"]
    assert [job["job_id"] for job in waiting] == ["moved-command", "added-first"]
    assert waiting[0]["moved_first"] is True
    shown = queue.show("moved-command")
    assert shown.data["position"] == 1 and shown.data["moved_first"] is True
    assert any("moved first (1st)" in line for line in shown.lines)


def test_again_copies_a_command_argv_and_settings(tmp_path):
    program = script(tmp_path, "pass\n")
    original = add_command(tmp_path, "original", program)
    conn = store.connect()
    try:
        queue_store.update(conn, original.seq, expect=("waiting",), state="done")
    finally:
        conn.close()
    copied = queue.add(queue.Asked(again="original", job_id="copied",
                                   caller_cwd=str(tmp_path), notify="lead"))
    assert copied.data["job"]["harness"] == "command"
    assert copied.data["job"]["settings"]["argv"] == [sys.executable, str(program)]
