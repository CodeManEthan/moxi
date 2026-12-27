"""A queue session keeps its work in the foreground: the queue-foreground guard, the
queue-job stamp it reads, and the notice of what a done job left uncommitted."""

from __future__ import annotations

import importlib
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import modules
from moxi.config import ConfigError
from moxi.paths import Layout

from moxi_launcher import compose, queue, queue_foreground, rotation, settings, tick
from moxi_launcher.compose import common
from test_queue_marks import (brief, commit, git, quiet, run_tick, started,  # noqa: F401
                              usage, write_handoff)
from test_tick import HARNESS_A, Comms, Launcher, add, end_row, find, write_rotation

STAMPED = {queue_foreground.QUEUE_JOB_ENV: "j"}


def call(tool, *, env=STAMPED, harness="claude", **tool_input):
    return SimpleNamespace(harness=harness, tool=tool, input=tool_input, env=env,
                           session_id="s", agent_id=None)


# -- the guard -----------------------------------------------------------------------------

@pytest.mark.parametrize(("tool", "tool_input", "refusal"), [
    ("Bash", {"command": "make", "run_in_background": True}, queue_foreground.SHELL),
    ("PowerShell", {"command": "x", "run_in_background": True}, queue_foreground.SHELL),
    ("Monitor", {"command": "tail -f x"}, queue_foreground.MONITOR),
    ("Agent", {"prompt": "p"}, queue_foreground.SUBAGENT),
    ("Agent", {"prompt": "p", "run_in_background": True}, queue_foreground.SUBAGENT),
    ("Task", {"prompt": "p"}, queue_foreground.SUBAGENT),
])
def test_a_queue_session_is_refused_background_work_with_what_to_do(tool, tool_input,
                                                                     refusal):
    assert queue_foreground.decide(call(tool, **tool_input)) == refusal


@pytest.mark.parametrize(("tool", "tool_input"), [
    ("Bash", {"command": "make"}),
    ("Bash", {"command": "make", "run_in_background": False}),
    ("Agent", {"prompt": "p", "run_in_background": False}),
    ("Task", {"prompt": "p", "run_in_background": "false"}),
    ("Read", {"file_path": "x"}),
])
def test_foreground_work_passes(tool, tool_input):
    assert queue_foreground.decide(call(tool, **tool_input)) is None


@pytest.mark.parametrize("tool", ["Bash", "Monitor", "Agent"])
def test_without_the_stamp_nothing_is_refused(tool):
    assert queue_foreground.decide(call(tool, env={}, run_in_background=True)) is None


def test_codex_is_not_judged():
    assert queue_foreground.decide(call("Bash", harness="codex",
                                        run_in_background=True)) is None


def test_the_refusals_say_what_to_do_instead():
    assert "longer timeout" in queue_foreground.SHELL
    assert "poll its output file" in queue_foreground.MONITOR
    assert "run_in_background set to false" in queue_foreground.SUBAGENT


def test_on_for_needs_the_stamp_and_the_setting():
    assert queue_foreground.on_for(STAMPED) is True
    assert queue_foreground.on_for({}) is False
    path = Layout("launcher").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("[foreground_guard]\nenabled = false\n", encoding="utf-8")
    assert queue_foreground.on_for(STAMPED) is False


def test_a_wrong_relaunch_key_does_not_turn_it_back_on():
    [wrong] = settings.FORBIDDEN_RELAUNCH_ENV
    path = Layout("launcher").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('[foreground_guard]\nenabled = false\n'
                    f'[relaunch]\npass_env = ["{wrong}"]\n', encoding="utf-8")
    with pytest.raises(ConfigError):
        settings.current()
    assert queue_foreground.on_for(STAMPED) is False


def test_the_guard_is_declared_as_turns_reads_it():
    from moxi_launcher.guards import GUARDS

    (g,) = [g for g in GUARDS if g.name == "queue-foreground"]
    assert (g.who, g.judge, g.sessions, g.on_error, g.switch) == (
        "any", "moxi_launcher.queue_foreground:judge",
        "moxi_launcher.queue_foreground:on_for", "allow", None)
    assert g.calls == {"claude": ("Agent", "Bash", "Monitor", "PowerShell", "Task")}
    assert g.problems() == []
    assert queue_foreground.GUARD_ID == "launcher.queue-foreground"


def test_turns_runs_it_and_denies_with_its_text():
    guards = importlib.import_module("moxi_turns.guards")
    loaded = guards.load(on=["launcher.queue-foreground"],
                         sessions=lambda target: (False, None))
    run = importlib.import_module("moxi_turns.guards.run")
    runner = run.GuardRunner("claude", settings=lambda: ([], 3000), load=lambda on: loaded,
                             record=lambda *a: None, clear=lambda key: None)
    try:
        runner.reload()
        made = guards.ToolCall(harness="claude", session_id="s", agent_id=None,
                               tool="Monitor", input={"command": "x"}, env=STAMPED)
        answer = runner.ask(made, ["launcher.queue-foreground"])
        assert answer.deny is not None
        assert queue_foreground.MONITOR in str(answer.deny)
        plain = guards.ToolCall(harness="claude", session_id="s", agent_id=None,
                                tool="Monitor", input={"command": "x"}, env={})
        assert runner.ask(plain, ["launcher.queue-foreground"]).deny is None
    finally:
        runner.close()


# -- the stamp -----------------------------------------------------------------------------

def _job(tmp_path, target):
    return SimpleNamespace(job_id="j7", settings={"target": target}, runs=[], brief="b",
                           actor="t", cwd=str(tmp_path), seq=1, notify=None,
                           created_at="2035-06-15T12:00:00.000001Z")


@pytest.mark.parametrize("marked", [True, False])
def test_every_headless_queue_request_carries_its_job_id(tmp_path, monkeypatch, marked):
    monkeypatch.setattr(tick, "mark_choice",
                        lambda job, item, **_kw: tick.MarkChoice(intended=marked))
    monkeypatch.setattr(tick, "handoff_path", lambda job, run: tmp_path / "h.md")
    item = rotation.entry("a1", {"harness": "claude"})
    request = tick.launch_request(_job(tmp_path, "headless"), item, "r1", first=True)
    assert request.queue_job == "j7"
    slot = tick.launch_request(_job(tmp_path, "slot"), item, "r2", first=True)
    assert slot.queue_job is None


def test_the_stamp_goes_on_a_queued_runs_session_and_on_no_other():
    values: dict[str, object] = {}
    queued = common.Context(request_id="r", queue_job="j7").options(values)
    assert queued[queue_foreground.QUEUE_JOB_ENV] == "j7"
    assert queue_foreground.QUEUE_JOB_ENV not in common.Context(request_id="r").options(
        values)


def test_a_requests_job_id_reaches_the_sessions_context():
    stamped = compose._stamped(SimpleNamespace(queue_job="j7"))
    assert stamped is not None and stamped["queue_job"] == "j7"
    made = common.Context(request_id="r", **stamped)
    assert made.options({})[queue_foreground.QUEUE_JOB_ENV] == "j7"
    assert compose._stamped(SimpleNamespace(queue_job=None)) is None


def test_a_launch_from_inside_a_queue_session_scrubs_the_stamp():
    caller = {"PATH": "/usr/bin", queue_foreground.QUEUE_JOB_ENV: "j7"}
    assert queue_foreground.QUEUE_JOB_ENV in modules.session_env()
    assert common.scrub(caller, modules.session_env(), is_windows=False) == {
        "PATH": "/usr/bin"}


# -- the worktree notice -------------------------------------------------------------------

def uncommitted_notices(comms: Comms) -> list[str]:
    return [text for _, _, text in comms.sent if "uncommitted paths" in text]


def test_a_done_job_that_left_paths_uncommitted_is_told_once(usage, brief, tmp_path):
    job = started(usage, brief, tmp_path, git_dir=True)
    assert job.runs[0]["dirty_at_start"] == 0
    work = Path(job.cwd)
    (work / "new.py").write_text("x\n")
    commit(work, "one commit")
    end_row(job.request_id, 0)
    comms = Comms()
    run_tick(usage, comms=comms)
    job = find("j")
    assert job.state == "done"
    assert job.runs[0]["uncommitted"] == {"count": 1, "first": ["new.py"]}
    [told] = uncommitted_notices(comms)
    assert f"ended done with 1 uncommitted paths in {work} (first: new.py)" in told
    assert "commit them or drop them" in told


def test_a_clean_end_sends_nothing(usage, brief, tmp_path):
    job = started(usage, brief, tmp_path, git_dir=True)
    end_row(job.request_id, 0)
    comms = Comms()
    run_tick(usage, comms=comms)
    assert find("j").runs[0]["uncommitted"]["count"] == 0
    assert uncommitted_notices(comms) == []


def test_a_job_whose_worktree_was_dirty_at_launch_is_not_read(usage, brief, tmp_path):
    write_rotation(("a1", HARNESS_A, 1))
    work = tmp_path / "work" / "j"
    work.mkdir(parents=True)
    git(work, "init", "-q", "-b", "main")
    commit(work, "start")
    (work / "theirs.txt").write_text("x\n")
    add(brief, tmp_path, "--id", "j", "--notify", "lead", "--harness", HARNESS_A)
    run_tick(usage)
    job = find("j")
    assert job.runs[0]["dirty_at_start"] == 1
    end_row(job.request_id, 0)
    comms = Comms()
    run_tick(usage, comms=comms)
    job = find("j")
    assert job.state == "done" and "uncommitted" not in job.runs[0]
    assert uncommitted_notices(comms) == []


def test_the_baseline_is_read_before_the_pre_merge(usage, brief, tmp_path):
    write_rotation(("a1", HARNESS_A, 1))
    work = tmp_path / "work" / "j"
    work.mkdir(parents=True)
    git(work, "init", "-q", "-b", "main")
    git(work, "config", "user.name", "t")
    git(work, "config", "user.email", "t@example.invalid")
    commit(work, "start")
    git(work, "checkout", "-q", "-b", "topic")
    (work / "topic.txt").write_text("topic\n")
    git(work, "add", "topic.txt")
    commit(work, "topic")
    git(work, "checkout", "-q", "main")
    queue.add(queue.Asked(brief_file=str(brief), cwd=str(work), job_id="j", notify="lead",
                          pre_merge=("topic",), caller_cwd=str(tmp_path)))
    run_tick(usage)
    job = find("j")
    assert job.state == "running", (job.state, job.reason)
    assert tick._git(str(work), "rev-parse", "MERGE_HEAD"), "the merge is left staged"
    assert tick.uncommitted(str(work)) == (1, ["topic.txt"])
    assert job.runs[0]["dirty_at_start"] == 0, "read before the merge made the folder dirty"


def test_a_two_run_job_is_read_against_its_first_runs_baseline(usage, brief, tmp_path):
    job = started(usage, brief, tmp_path, git_dir=True)
    work = Path(job.cwd)
    (work / "half.py").write_text("x\n")
    write_handoff(job, "state: left")
    end_row(job.request_id, 0)
    comms = Comms()
    run_tick(usage, comms=comms)
    job = find("j")
    assert job.state == "running" and len(job.runs) == 2
    assert job.runs[1]["dirty_at_start"] == 0, "the job's baseline, not the run's"
    assert uncommitted_notices(comms) == [], "a left run sends nothing"
    end_row(job.request_id, 0)
    run_tick(usage, comms=comms)
    job = find("j")
    assert job.state == "done"
    [told] = uncommitted_notices(comms)
    assert "1 uncommitted paths" in told and "half.py" in told


def test_a_job_not_ending_done_sends_none(usage, brief, tmp_path):
    job = started(usage, brief, tmp_path, git_dir=True)
    (Path(job.cwd) / "x.py").write_text("x\n")
    write_handoff(job, "state: blocked: no access")
    end_row(job.request_id, 0)
    comms = Comms()
    run_tick(usage, comms=comms)
    job = find("j")
    assert job.state == "failed" and job.runs[0]["uncommitted"]["count"] == 1
    assert uncommitted_notices(comms) == []


def test_a_failing_git_status_records_and_sends_nothing(usage, brief, tmp_path,
                                                        monkeypatch):
    job = started(usage, brief, tmp_path, git_dir=True)
    (Path(job.cwd) / "x.py").write_text("x\n")
    monkeypatch.setattr(tick, "uncommitted", lambda work_dir, reads=None: None)
    end_row(job.request_id, 0)
    comms = Comms()
    run_tick(usage, comms=comms)
    job = find("j")
    assert job.state == "done" and "uncommitted" not in job.runs[0]
    assert uncommitted_notices(comms) == []


def test_the_status_reader_counts_renames_once_and_fails_outside_git(tmp_path):
    assert tick.uncommitted(str(tmp_path)) is None
    work = tmp_path / "w"
    work.mkdir()
    git(work, "init", "-q", "-b", "main")
    (work / "a.txt").write_text("a\n")
    git(work, "add", "a.txt")
    git(work, "commit", "-q", "-m", "a")
    git(work, "mv", "a.txt", "b.txt")
    (work / " spaced.txt").write_text("s\n")
    assert tick.uncommitted(str(work)) == (2, ["b.txt", " spaced.txt"])


def test_the_status_reader_counts_a_worktree_rename_once(tmp_path):
    work = tmp_path / "w"
    work.mkdir()
    git(work, "init", "-q", "-b", "main")
    (work / "a.txt").write_text("a\n")
    git(work, "add", "a.txt")
    git(work, "commit", "-q", "-m", "a")
    (work / "a.txt").rename(work / "b.txt")
    git(work, "add", "-N", "b.txt")
    assert tick.uncommitted(str(work)) == (1, ["b.txt"])


def test_the_status_reader_reads_paths_that_are_not_ascii(tmp_path):
    work = tmp_path / "w"
    work.mkdir()
    git(work, "init", "-q", "-b", "main")
    commit(work, "start")
    (work / "\u00c1.txt").write_text("x\n", encoding="utf-8")
    (work / "\u4e2d\u6587.txt").write_text("x\n", encoding="utf-8")
    assert tick.uncommitted(str(work)) == (2, ["\u00c1.txt", "\u4e2d\u6587.txt"])


@pytest.mark.skipif(sys.platform in ("win32", "darwin"),
                    reason="a file name that is not UTF-8 needs a byte file system")
def test_the_status_reader_reads_a_path_that_is_not_utf8(tmp_path):
    work = tmp_path / "w"
    work.mkdir()
    git(work, "init", "-q", "-b", "main")
    commit(work, "start")
    with open(os.path.join(os.fsencode(work), b"\xff.txt"), "wb") as fh:
        fh.write(b"x\n")
    assert tick.worktree_baseline(str(work)) == {"dirty_at_start": 1}
    assert tick.uncommitted(str(work)) == (1, ["\ufffd.txt"])
