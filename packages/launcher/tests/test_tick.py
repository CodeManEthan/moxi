"""The run queue's tick: the lock, the walk over a job's harnesses and their entries with
its reasons in order, the holds before it, the launch with a stored request id, the reap
and the settling of an ended run by its outcomes, notices kept once, stalls told once per
cause, a waiter settling its own job, and `queue list`."""

from __future__ import annotations

import contextlib
import dataclasses
import json
import os
import subprocess
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import config
from moxi import exit as codes, modules, proc
from moxi_dev.testing import time_settings

from moxi_launcher import (api, brief as brief_result, catalog, cli, module, presets,
                           queue, queue_store, quota, rotation, round_step, scratch, store,
                           targets, tick, usage_client, waiter)

REAL_UNDER_WAITER = targets._under_waiter
CLAUDE_SUPPORT = tick.claude_stable_prefix_supported

HARNESS_A, HARNESS_B = "claude", "codex"
RULE = '\n[rotation.{name}.limit]\nmarks = [{{ window = "5h", percent = 90 }}]\n'


class Usage:
    """usage's room interface, answering per harness."""

    def __init__(self) -> None:
        self.full: set[str] = set()
        self.at_limit: set[str] = set()
        self.why: dict[str, str] = {}
        self.asked: list[str] = []
        self.asked_accounts: list[str | None] = []

    def room(self, harness, rule, *, usage_account=None):
        self.asked_accounts.append(usage_account)
        if any(m.get("percent") == 100 for m in rule.get("marks", [])):
            return {"reason": "at-mark" if harness in self.at_limit else "below"}
        self.asked.append(harness)
        if harness in self.full:
            return {"has_room": False, "wrap": False, "reason": "at-mark",
                    "why": self.why.get(harness, "5h at 93%"), "room_at": "14:20"}
        return {"has_room": True, "wrap": False, "reason": "room", "why": "room"}

    def check_rule(self, harness, rule):
        return []

    def windows(self, harness):
        return ("5h",)


class Teller:
    """comms' teller: every tell sent, unless a name is in `refuse` or `raise_with`
    says what to raise; each call keeps the names it was given and its `heads_up`."""

    def __init__(self) -> None:
        self.sent: list[tuple[str, list[str], str]] = []
        self.calls: list[dict] = []
        self.retried: list = []
        self.refuse: set[str] = set()
        self.raise_with: BaseException | None = None
        self.owner = ""

    def tell(self, module_name, name, key, to, text, *, split, to_queue_owner,
             retry_reserved, why_nobody, heads_up=None):
        if self.raise_with is not None:
            raise self.raise_with
        self.calls.append({"module": module_name, "key": key, "split": split,
                           "to_queue_owner": to_queue_owner,
                           "retry_reserved": retry_reserved, "to": list(to or []),
                           "heads_up": heads_up})
        sends = []
        recipients = list(dict.fromkeys(([self.queue_owner()]
                                         if to_queue_owner and self.queue_owner() else [])
                                        + list(to or [])))
        for one in recipients:
            if one in self.refuse:
                sends.append(SimpleNamespace(to=[one], state="refused", code="unknown-name",
                                             why="no such name"))
            else:
                self.sent.append((name, [one], text))
                sends.append(SimpleNamespace(to=[one], state="sent", code=None, why=None))
        state = "incomplete" if any(x.state != "sent" for x in sends) else "sent"
        return SimpleNamespace(key=key, state=state, sends=sends)

    def retry_told(self, module_name, *, prefix):
        self.retried.append((module_name, prefix))
        return ()

    def queue_owner(self):
        return self.owner


Comms = Teller


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    monkeypatch.setattr(queue, "_comms_installed", lambda comms: False)
    monkeypatch.setattr(tick, "_settings", lambda: {"queue.enabled": True})
    monkeypatch.setattr(tick, "claude_stable_prefix_supported", lambda: True)


@pytest.fixture
def usage():
    return Usage()


@pytest.fixture
def brief(tmp_path):
    path = tmp_path / "job.md"
    path.write_text("Do the work.\n")
    return path


def write_rotation(*entries: tuple[str, str, int], rules: bool = True) -> None:
    """Entries as (name, harness, max_running), each with a limit rule."""
    text = ""
    for name, harness, most in entries:
        text += (f"\n[rotation.{name}]\nharness = \"{harness}\"\nmax_running = {most}\n")
        if rules:
            text += RULE.format(name=name)
    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text)


def add(brief, tmp_path, *argv: str) -> queue_store.Job:
    work_dir = tmp_path / "work" / (argv[argv.index("--id") + 1] if "--id" in argv
                                    else "job")
    work_dir.mkdir(parents=True, exist_ok=True)
    said = queue.add(queue.Asked(brief_file=str(brief), cwd=str(work_dir),
                                 caller_cwd=str(tmp_path), **_flags(argv)))
    return find(said.data["job"]["job_id"])


def _flags(argv) -> dict:
    out, items = {}, list(argv)
    while items:
        flag = items.pop(0).lstrip("-").replace("-", "_")
        value = items.pop(0)
        if flag == "id":
            flag = "job_id"
        if flag == "after":
            out.setdefault("after", []).append(value)
        elif flag == "add_dir":
            out.setdefault("add_dir", []).append(value)
        elif flag == "max_budget_usd":
            out[flag] = float(value)
        elif flag in ("wall_clock_s", "run_limit_s", "run_limit_calls"):
            out[flag] = int(value)
        else:
            out[flag] = value
    return out


def find(job_id: str) -> queue_store.Job:
    conn = store.connect()
    try:
        return queue_store.find(conn, job_id)
    finally:
        conn.close()


class Launcher:
    """The launcher's `launch`: writes the row and starts nothing; the row's pid is this
    test process, so the run reads as running until a test ends it."""

    def __init__(self, argv=("x",)) -> None:
        self.requests: list = []
        self.envs: list[dict | None] = []
        self.argv = list(argv)

    def __call__(self, request, *, env=None):
        self.requests.append(request)
        self.envs.append(env)
        conn = store.connect()
        try:
            if store.get(conn, request.request_id) is None:
                store.insert(conn, request_id=request.request_id, by="queue",
                             harness=request.typed["harness"],
                             target=request.typed["target"], cwd=request.cwd,
                             values={waiter.BOUND: request.wall_clock_s}
                             if request.wall_clock_s else {},
                             argv=self.argv, env={}, posture="go",
                             session_id=str(uuid.uuid4())
                             if request.typed["harness"] == "claude" else None)
                targets._on_started(conn, request.request_id, os.getpid())
        finally:
            conn.close()
        return SimpleNamespace(state="started", target=request.typed["target"],
                               reason=None)

    def harnesses(self) -> list[str]:
        return [r.typed["harness"] for r in self.requests]


def run_tick(usage, launcher=None, comms=None, at=None) -> tick.Ticked:
    return tick.tick(room_api=usage, teller=comms, launch=launcher or Launcher(), at=at)


def end_row(request_id: str, status: int | None = 0, *, lost: bool = False) -> None:
    """End a launch: the waiter's `ended` event, or with `lost`, a dead pid and no
    event."""
    conn = store.connect()
    try:
        done = subprocess.run([sys.executable, "-c", "pass"], check=True)
        assert done.returncode == 0
        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()
        conn.execute("UPDATE launches SET pid = ?, pid_started = NULL WHERE request_id = ?",
                     (dead.pid, request_id))
        conn.commit()
        if not lost:
            store.add_event(conn, "ended", {"status": status, "signal": None,
                                            "at": store.now()}, request_id=request_id)
    finally:
        conn.close()


def write_run_log(request_id: str, text: str) -> None:
    path = targets.run_log(request_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def write_brief_result(request_id: str, outcome: str, error: str | None = None) -> None:
    path = brief_result.result_path(request_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"outcome": outcome, "error": error, "turn": "brief",
                                "brief_completed": outcome == "answer"}) + "\n")


def write_later_result(request_id: str, outcome: str, error: str | None = None) -> None:
    path = brief_result.result_path(request_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"outcome": outcome, "error": error, "turn": "later",
                                "brief_completed": True}) + "\n")


@pytest.mark.parametrize(("harness", "native", "error"), [
    ("claude", '{"type":"result","is_error":true,"api_error_status":529,'
               '"result":"API Error: 529 overloaded"}\n', "API Error: 529 overloaded"),
    ("codex", "exceeded retry limit, last status: 429 Too Many Requests\n",
     "exceeded retry limit, last status: 429 Too Many Requests"),
    ("grok", '{"error":{"message":"server_overloaded"}}\n', "server_overloaded"),
    ("muse", '{"type":"error","message":"rate_limit exceeded"}\n',
     "rate_limit exceeded"),
    ("codex", "Selected model is at capacity\n", "Selected model is at capacity"),
])
def test_each_native_harness_rate_limit_has_one_turn_result(harness, native, error):
    request_id = f"native-{harness}"
    write_run_log(request_id, native)
    result = brief_result.from_end(request_id, argv=(harness,), status=1, signal=None)
    assert (result.completed, result.error, result.rate_limited, result.reported) == (
        False, error, True, True)


@pytest.mark.parametrize("native", [
    '{"type":"result","is_error":false,"result":"All tests passed"}\n',
    "Fixed error handling; 0 failed tests.\n",
    '{"type":"message","message":"Work completed"}\n',
    "429 tests passed.\n",
    "529 passed in 5.0s\n",
    "API Error: 529 overloaded\n",
    "Selected model is at capacity\n",
    '{"error":{"message":"server_overloaded"}}\n',
])
def test_successful_native_output_settles_done(
        usage, brief, tmp_path, native):
    job = launched(usage, brief, tmp_path)
    write_run_log(job.request_id, native)
    end_row(job.request_id, 0)
    run_tick(usage)
    job = find("j")
    assert (job.state, job.reason, job.runs[0]["end"]["outcome"]) == (
        "done", None, "done")


@pytest.mark.parametrize(("native", "error"), [
    ('{"type":"error","message":"authentication failed"}\n',
     "authentication failed"),
    ('{"type":"result","is_error":true,"result":"permission denied"}\n',
     "permission denied"),
])
def test_structured_native_error_overrides_a_successful_exit(native, error):
    request_id = "structured-native-error"
    write_run_log(request_id, native)
    result = brief_result.from_end(request_id, argv=("claude",), status=0, signal=None)
    assert (result.completed, result.error, result.rate_limited, result.reported) == (
        False, error, False, True)


@pytest.mark.parametrize("native", [
    '{"type":"result","is_error":true}\n',
    '{"type":"error","message":""}\n',
    '{"type":"error","message":null}\n',
    '{"type":"error","code":0}\n',
])
def test_structured_error_without_detail_fails_a_successful_run(
        usage, brief, tmp_path, native):
    job = launched(usage, brief, tmp_path)
    write_run_log(job.request_id, native)
    end_row(job.request_id, 0)
    run_tick(usage)
    job = find("j")
    assert (job.state, job.reason, job.runs[0]["end"]["outcome"],
            job.runs[0]["end"]["error"]) == (
        "failed", "brief-failed", "brief-failed", "error with no detail")


WRAPPED_CLAUDE = ("moxi", "comms", "claude", "--headless")

_LIMIT_ALLOWED = ('{"type":"rate_limit_event","rate_limit_info":{"status":"allowed",'
                  '"resetsAt":1797051600,"rateLimitType":"seven_day","overageStatus":'
                  '"rejected","overageDisabledReason":"out_of_credits","isUsingOverage":'
                  'false,"unifiedWindows":{"seven_day":{"utilization":0.37,'
                  '"resetsAt":1797051600,"status":"allowed"}}}}\n')
_ENDED_TURN = ('{"type":"result","subtype":"success","is_error":false,"stop_reason":'
               '"end_turn","terminal_reason":"completed","num_turns":4,'
               '"api_error_status":null,"result":"done","permission_denials":[]}\n')
_HOST_LINES = ("session 49216af2-5fc8-436e-b0bf-d0709f3ed421\n"
               "  headless   no window; ends on done, exit-session, or its host or "
               "adapter ending\n"
               "moxi-turns-claude-host[1] INFO moxi.turns.claude.host run 1 started\n")
# A headless Claude run whose one Bash call a guard refused: an error tool_result, then
# the session wrote its file and ended its turn.
GUARD_REFUSED_LOG = (
    _HOST_LINES
    + '{"type":"assistant","message":{"role":"assistant","content":[{"type":"tool_use",'
      '"id":"toolu_1","name":"Bash","input":{"command":"systemd-run --user --scope -- '
      'sleep 1"}}],"stop_reason":null}}\n'
    + _LIMIT_ALLOWED
    + '{"type":"user","message":{"role":"user","content":[{"type":"tool_result",'
      '"content":"<tool_use_error>This call runs systemd-run --user outside a Moxi '
      'slice, so it did not run</tool_use_error>","is_error":true,"tool_use_id":'
      '"toolu_1"}]}}\n'
    + '{"type":"user","message":{"role":"user","content":[{"tool_use_id":"toolu_2",'
      '"type":"tool_result","content":"File created successfully"}]}}\n'
    + "moxi-turns-claude-host[1] INFO moxi.turns.claude.host Stop: background []\n"
    + _ENDED_TURN
    + "moxi-turns-claude-host[1] INFO moxi.turns.claude.host run 1 exited with 143\n")
# A headless Claude run that ran one plain echo: its only limit line is the
# informational notice, status `allowed`.
PLAIN_ECHO_LOG = (
    _HOST_LINES
    + '{"type":"assistant","message":{"role":"assistant","content":[{"type":"tool_use",'
      '"id":"toolu_1","name":"Bash","input":{"command":"echo host-probe-ok"}}],'
      '"stop_reason":null}}\n'
    + _LIMIT_ALLOWED
    + '{"type":"user","message":{"role":"user","content":[{"tool_use_id":"toolu_1",'
      '"type":"tool_result","content":"(Bash completed with no output)",'
      '"is_error":false}]}}\n'
    + _ENDED_TURN
    + "moxi-turns-claude-host[1] INFO moxi.turns.claude.host run 1 exited with 143\n")


@pytest.mark.parametrize("log", [GUARD_REFUSED_LOG, PLAIN_ECHO_LOG],
                         ids=["guard-refused", "plain-echo"])
def test_a_wrapped_claude_run_that_ended_its_turn_completed(log):
    """With no adapter record, a log whose last result ended the turn is a completed
    brief, whatever its tool results said and however many allowed notices it holds."""
    request_id = "wrapped-ended"
    write_run_log(request_id, log)
    result = brief_result.from_end(request_id, argv=WRAPPED_CLAUDE, status=0, signal=None)
    assert (result.completed, result.error, result.rate_limited) == (True, None, False)
    assert result.brief_completed


def test_an_error_tool_result_and_an_allowed_notice_are_no_harness_error():
    """A wrapped run cut before its result fails as a host stopped, not as the error
    inside a tool's result, and not as a rate limit."""
    request_id = "wrapped-cut"
    write_run_log(request_id, GUARD_REFUSED_LOG.split(_ENDED_TURN)[0])
    result = brief_result.from_end(request_id, argv=WRAPPED_CLAUDE, status=0, signal=None)
    assert (result.completed, result.error, result.rate_limited) == (
        False, "host stopped before its first turn completed", False)


def test_only_a_rate_limit_event_that_refuses_reads_as_rate_limited():
    request_id = "wrapped-refused"
    write_run_log(request_id, _HOST_LINES + _LIMIT_ALLOWED.replace(
        '"status":"allowed","resetsAt"', '"status":"rejected","resetsAt"').replace(
        '"rateLimitType":"seven_day"', '"rateLimitType":"five_hour"'))
    result = brief_result.from_end(request_id, argv=WRAPPED_CLAUDE, status=0, signal=None)
    assert (result.completed, result.error, result.rate_limited) == (
        False, "rate limit rejected (five_hour)", True)


@pytest.mark.parametrize("log", [GUARD_REFUSED_LOG, PLAIN_ECHO_LOG],
                         ids=["guard-refused", "plain-echo"])
def test_a_wrapped_claude_run_that_ended_its_turn_is_done(usage, brief, tmp_path, log):
    write_rotation(("c1", HARNESS_B, 1))
    add(brief, tmp_path, "--id", "j", "--harness", HARNESS_B, "--notify", "lead")
    launcher = Launcher(argv=WRAPPED_CLAUDE)
    run_tick(usage, launcher)
    job = find("j")
    write_run_log(job.request_id, log)
    end_row(job.request_id, 0)
    run_tick(usage, launcher)
    job = find("j")
    assert (job.state, job.reason, job.runs[0]["end"]["outcome"]) == ("done", None, "done")


@contextlib.contextmanager
def held_lock():
    """The queue's lock held by another process for the block."""
    holder = subprocess.Popen(
        [sys.executable, "-c", "import sys; from moxi import files\n"
         "with files.lock(sys.argv[1], timeout_s=0):\n"
         "    print('held', flush=True); sys.stdin.read()", str(tick.lock_path())],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        assert holder.stdout.readline().strip() == "held"
        yield
    finally:
        holder.stdin.close()
        holder.wait(timeout=30)


# -- the timer --------------------------------------------------------------------------


def test_the_launcher_declares_the_queue_timer_with_its_switch_and_stop():
    assert module.ANNOUNCES == 6
    assert module.TIMERS["queue"] == {
        "command": "moxi-launcher-queue", "every": "1m", "switch": "queue.enabled",
        "stop": "process", "doc": "run the next queued jobs that have room",
        "title": "Run queue",
        "purpose": "Starts the next queued jobs that have room, once a minute."}


def test_a_tick_finding_the_lock_held_does_nothing(usage, brief, tmp_path):
    write_rotation(("a", HARNESS_A, 1))
    add(brief, tmp_path, "--id", "j")
    launcher = Launcher()
    with held_lock():
        done = run_tick(usage, launcher)
    assert done.data["outcome"] == "busy" and launcher.requests == []
    assert find("j").state == "waiting"


def test_with_the_switch_off_a_tick_launches_nothing(usage, brief, tmp_path,
                                                     monkeypatch):
    monkeypatch.setattr(tick, "_settings", lambda: {"queue.enabled": False})
    write_rotation(("a", HARNESS_A, 1))
    add(brief, tmp_path, "--id", "j")
    launcher = Launcher()
    done = run_tick(usage, launcher)
    assert launcher.requests == [] and "nothing launched" in done.lines[-1]


# -- the walk ---------------------------------------------------------------------------


def test_a_two_harness_job_goes_to_its_second_harness_when_the_first_has_no_room(
        usage, brief, tmp_path):
    write_rotation(("a1", HARNESS_A, 1), ("b1", HARNESS_B, 1))
    usage.full = {HARNESS_A}
    add(brief, tmp_path, "--id", "j", "--harness", f"{HARNESS_A},{HARNESS_B}")
    launcher = Launcher()
    run_tick(usage, launcher)
    job = find("j")
    assert (job.state, job.entry, launcher.harnesses()) == ("running", "b1", [HARNESS_B])
    assert job.runs[0]["entry"] == "b1" and job.runs[0]["harness"] == HARNESS_B
    request = launcher.requests[0]
    assert (request.request_id, request.typed["posture"], request.typed["brief"]) == (
        job.request_id, "go", "Do the work.\n")


def test_a_job_skips_a_harness_that_cannot_take_its_setting(
        usage, brief, tmp_path):
    write_rotation(("g1", "grok", 1), ("c1", "claude", 1))
    add(brief, tmp_path, "--id", "j", "--harness", "grok,claude", "--add-dir",
        str(tmp_path))
    launcher = Launcher()
    run_tick(usage, launcher)
    job = find("j")
    found = presets.read()
    grok = next(item for item in rotation.entries(found) if item.name == "g1")
    assert (job.state, job.entry, launcher.harnesses()) == ("running", "c1", ["claude"])
    assert tick.row_refused(job, grok, found) == "add_dir"


def test_a_job_skips_a_mode_that_cannot_compose_its_setting(
        usage, brief, tmp_path):
    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(
        '[rotation.slot]\n'
        'harness = "claude"\n'
        'target = "slot"\n'
        '[rotation.headless]\n'
        'harness = "claude"\n'
        'target = "headless"\n'
    )
    add(brief, tmp_path, "--id", "j", "--harness", "claude", "--max-budget-usd", "5")
    launcher = Launcher()
    run_tick(usage, launcher)
    job = find("j")
    found = presets.read()
    slot = next(item for item in rotation.entries(found) if item.name == "slot")
    assert (job.state, job.entry, launcher.harnesses()) == (
        "running", "headless", ["claude"])
    assert tick.row_refused(job, slot, found) == "max_budget_usd"


def test_a_job_falls_through_from_codex_to_claude_for_effort(
        usage, brief, tmp_path):
    write_rotation(("c1", "codex", 1), ("a1", "claude", 1))
    add(brief, tmp_path, "--id", "j", "--harness", "codex,claude", "--effort", "high")
    launcher = Launcher()
    run_tick(usage, launcher)
    job = find("j")
    assert (job.state, job.entry, launcher.harnesses()) == ("running", "a1", ["claude"])


def test_a_two_harness_job_goes_on_when_its_first_harness_is_full(usage, brief, tmp_path):
    write_rotation(("a1", HARNESS_A, 1), ("b1", HARNESS_B, 1))
    add(brief, tmp_path, "--id", "first", "--harness", HARNESS_A)
    add(brief, tmp_path, "--id", "second", "--harness", f"{HARNESS_A},{HARNESS_B}")
    launcher = Launcher()
    run_tick(usage, launcher)
    assert (find("first").entry, find("second").entry) == ("a1", "b1")


def test_a_job_with_no_entry_waits_with_every_reason_in_its_order(usage, brief, tmp_path):
    write_rotation(("a1", HARNESS_A, 1), ("a2", HARNESS_A, 1), ("b1", HARNESS_B, 1))
    usage.full = {HARNESS_A, HARNESS_B}
    add(brief, tmp_path, "--id", "j", "--harness", f"{HARNESS_B},{HARNESS_A}")
    done = run_tick(usage)
    job = find("j")
    assert job.state == "waiting"
    assert job.reason == ("no-room b1: 5h at 93% (room expected 14:20); "
                          "no-room a1: 5h at 93% (room expected 14:20); "
                          "no-room a2: 5h at 93% (room expected 14:20)")
    assert done.data["waiting"][0]["reasons"][0].startswith("no-room b1")


def test_a_one_harness_job_never_leaves_its_harness(usage, brief, tmp_path):
    write_rotation(("a1", HARNESS_A, 1), ("b1", HARNESS_B, 1))
    usage.full = {HARNESS_A}
    add(brief, tmp_path, "--id", "j", "--harness", HARNESS_A)
    launcher = Launcher()
    run_tick(usage, launcher)
    assert launcher.requests == [] and find("j").reason.startswith("no-room a1")


def test_any_walks_every_entry_in_rotation_order(usage, brief, tmp_path):
    write_rotation(("b1", HARNESS_B, 1), ("a1", HARNESS_A, 1))
    usage.full = {HARNESS_B}
    add(brief, tmp_path, "--id", "j")
    launcher = Launcher()
    run_tick(usage, launcher)
    assert find("j").entry == "a1"
    assert usage.asked == [HARNESS_B, HARNESS_A]


def test_a_harness_with_no_entry_is_skipped_and_held_only_when_none_has_one(
        usage, brief, tmp_path):
    write_rotation(("a1", HARNESS_A, 1))
    add(brief, tmp_path, "--id", "j", "--harness", f"{HARNESS_B},{HARNESS_A}")
    launcher = Launcher()
    run_tick(usage, launcher)
    assert find("j").entry == "a1"
    write_rotation(("other", HARNESS_A, 1))
    conn = store.connect()
    try:
        conn.execute("DELETE FROM queue_jobs")
        conn.commit()
    finally:
        conn.close()
    write_rotation(("x", HARNESS_A, 1))
    rotation.save("x", {"in_rotation": False})
    add(brief, tmp_path, "--id", "k", "--harness", f"{HARNESS_B},{HARNESS_A}")
    run_tick(usage, launcher)
    held = find("k")
    assert (held.state, held.reason) == (
        "waiting", f"harness-not-in-rotation {HARNESS_B} {HARNESS_A}")


def test_a_skipped_harness_keeps_its_reason_at_its_place(usage, brief, tmp_path):
    write_rotation(("a1", HARNESS_A, 1))
    usage.full = {HARNESS_A}
    add(brief, tmp_path, "--id", "j", "--harness", f"{HARNESS_B},{HARNESS_A}")
    run_tick(usage)
    assert find("j").reason == (f"harness-not-in-rotation {HARNESS_B}; "
                                "no-room a1: 5h at 93% (room expected 14:20)")


def test_a_row_the_catalog_dropped_after_add_passes_that_entry_over(usage, brief,
                                                                     tmp_path):
    write_rotation(("b1", HARNESS_B, 1), ("a1", HARNESS_A, 1))
    job = add(brief, tmp_path, "--id", "j", "--harness", f"{HARNESS_B},{HARNESS_A}")
    conn = store.connect()
    try:
        queue_store.update(conn, job.seq, settings={**job.settings, "effort": "high"})
    finally:
        conn.close()
    launcher = Launcher()
    run_tick(usage, launcher)
    assert find("j").entry == "a1"
    assert usage.asked == [HARNESS_A]
    assert launcher.requests[0].typed["effort"] == "high"


def test_a_continuing_job_is_picked_first_and_walks_the_same_way(usage, brief, tmp_path):
    write_rotation(("a1", HARNESS_A, 1), ("b1", HARNESS_B, 1))
    add(brief, tmp_path, "--id", "early")
    later = add(brief, tmp_path, "--id", "later", "--harness",
                f"{HARNESS_A},{HARNESS_B}")
    conn = store.connect()
    try:
        queue_store.update(conn, later.seq, state="continuing", reason="cut-off")
    finally:
        conn.close()
    usage.full = {HARNESS_A}
    launcher = Launcher()
    run_tick(usage, launcher)
    assert find("later").entry == "b1"
    assert find("early").state == "waiting"


def test_jobs_moved_first_are_walked_first_by_their_rank(usage, brief, tmp_path):
    write_rotation(("a1", HARNESS_A, 1))
    for job_id in ("a", "b", "c", "d"):
        add(brief, tmp_path, "--id", job_id)
    queue.move_first(["c", "a"])
    launcher = Launcher()
    run_tick(usage, launcher)
    assert find("c").state == "running"
    assert launcher.requests[0].request_id == find("c").request_id
    assert all(find(job_id).state == "waiting" for job_id in ("a", "b", "d"))


def test_an_urgent_job_added_last_launches_first_when_a_lane_frees(usage, brief, tmp_path):
    write_rotation(("a1", HARNESS_A, 1))
    for job_id in ("a", "b", "c"):
        add(brief, tmp_path, "--id", job_id)
    launcher = Launcher()
    run_tick(usage, launcher)
    a = find("a")
    assert a.state == "running"
    queue.move_first(["c"])
    work_dir = tmp_path / "work" / "fix"
    work_dir.mkdir(parents=True)
    queue.add(queue.Asked(brief_file=str(brief), cwd=str(work_dir), job_id="fix",
                          caller_cwd=str(tmp_path), urgent=True))
    run_tick(usage, launcher)
    assert find("fix").state == "waiting"
    end_row(a.request_id, 0)
    run_tick(usage, launcher)
    assert find("fix").state == "running"
    assert launcher.requests[-1].request_id == find("fix").request_id
    assert all(find(job_id).state == "waiting" for job_id in ("b", "c"))


def test_a_held_moved_job_is_passed_over_and_goes_first_once_released(
        usage, brief, tmp_path):
    write_rotation(("a1", HARNESS_A, 1))
    for job_id in ("a", "b", "c", "d"):
        add(brief, tmp_path, "--id", job_id)
    queue.hold("c")
    queue.move_first(["c"])
    assert (find("c").state, find("c").reason) == ("held", "held by hand")
    launcher = Launcher()
    run_tick(usage, launcher)
    a = find("a")
    assert a.state == "running"
    queue.release("c")
    end_row(a.request_id, 0)
    run_tick(usage, launcher)
    assert find("a").state == "done" and find("c").state == "running"
    assert all(find(job_id).state == "waiting" for job_id in ("b", "d"))
    queue.move_first(["b"])
    rank = find("b").first_rank
    queue.hold("b")
    assert find("b").first_rank == rank
    queue.release("b")
    assert find("b").first_rank == rank


def test_a_moved_job_waiting_on_after_is_passed_over_until_its_job_ends_done(
        usage, brief, tmp_path):
    write_rotation(("a1", HARNESS_A, 1))
    for job_id in ("x", "a", "b"):
        add(brief, tmp_path, "--id", job_id)
    add(brief, tmp_path, "--id", "c", "--after", "x")
    queue.move_first(["c"])
    launcher = Launcher()
    run_tick(usage, launcher)
    assert find("c").reason == "after x" and find("x").state == "running"
    end_row(find("x").request_id, 0)
    run_tick(usage, launcher)
    assert find("c").state == "running"
    assert all(find(job_id).state == "waiting" for job_id in ("a", "b"))


def test_a_continuation_goes_before_a_moved_job_at_the_pick(usage, brief, tmp_path):
    write_rotation(("a1", HARNESS_A, 1))
    a = add(brief, tmp_path, "--id", "a")
    add(brief, tmp_path, "--id", "b")
    queue.move_first(["b"])
    conn = store.connect()
    try:
        queue_store.update(conn, a.seq, state="continuing")
    finally:
        conn.close()
    run_tick(usage)
    assert find("a").state == "running" and find("b").state == "waiting"


def test_a_ticks_settings_write_from_before_a_move_keeps_the_rank(
        usage, brief, tmp_path, monkeypatch):
    write_rotation(("a1", HARNESS_A, 1))
    usage.full = {HARNESS_A}
    add(brief, tmp_path, "--id", "a")
    add(brief, tmp_path, "--id", "b")
    real_waits = tick._Tick._waits
    moved = False

    def waits(self, job, reasons):
        nonlocal moved
        if job.job_id == "b" and not moved:
            queue_store.write_first_ranks(self.conn, ["b"])
            moved = True
        return real_waits(self, job, reasons)

    monkeypatch.setattr(tick._Tick, "_waits", waits)
    run_tick(usage)
    b = find("b")
    assert b.first_rank is not None and b.settings.get("waits_since")


# -- holds before the walk ----------------------------------------------------------------


def test_after_holds_a_job_until_its_job_ends_done(usage, brief, tmp_path):
    write_rotation(("a1", HARNESS_A, 2))
    add(brief, tmp_path, "--id", "first")
    add(brief, tmp_path, "--id", "second", "--after", "first", "--after", "nobody")
    launcher = Launcher()
    run_tick(usage, launcher)
    second = find("second")
    assert second.reason == "after first; after-unknown nobody"
    conn = store.connect()
    try:
        events = queue_store.events(conn, second.seq)
    finally:
        conn.close()
    notices = [e for e in events if e.kind == "notice"]
    assert len(notices) == 1 and "waits on nobody, which no job has" in \
        notices[0].detail["text"]
    run_tick(usage, launcher)
    assert len([e for e in queue_store_events(second.seq) if e.kind == "notice"]) == 1


def queue_store_events(seq: int):
    conn = store.connect()
    try:
        return queue_store.events(conn, seq)
    finally:
        conn.close()


def notice_texts(seq: int) -> list[str]:
    return [event.detail["text"] for event in queue_store_events(seq)
            if event.kind == "notice"]


def test_a_job_whose_place_is_held_waits_busy(usage, brief, tmp_path):
    write_rotation(("a1", HARNESS_A, 3))
    shared_dir = tmp_path / "shared"
    shared_dir.mkdir()
    for job_id in ("one", "two"):
        queue.add(queue.Asked(brief_file=str(brief), cwd=str(shared_dir), job_id=job_id,
                              one_per=queue.ONE_PER[1], caller_cwd=str(tmp_path)))
    launcher = Launcher()
    run_tick(usage, launcher)
    assert find("one").state == "running"
    assert (find("two").state, find("two").reason) == ("waiting", "folder-busy one")


def test_work_no_entry_accepts_holds_the_job(usage, brief, tmp_path):
    write_rotation(("a1", HARNESS_A, 1))
    add(brief, tmp_path, "--id", "j")
    rotation.save("a1", {"accepts": ["check"]})
    run_tick(usage)
    assert find("j").reason == "no-entry-accepts build"


# -- launch -------------------------------------------------------------------------------


def test_a_plain_harness_run_carries_no_start_posture(usage, brief, tmp_path):
    write_rotation(("a1", HARNESS_A, 1))
    job = add(brief, tmp_path, "--id", "j")
    assert tick.launch_request(job, rotation.entry("a1", {"harness": HARNESS_A}), "r",
                               first=True).typed["posture"] == "go"
    plains = [h for h in catalog.HARNESSES if catalog.plain(h)]
    assert plains, "no plain harness ships to test with"
    for harness in plains:
        typed = tick.launch_request(job, rotation.entry("p1", {"harness": harness}), "r",
                                    first=True).typed
        assert "posture" not in typed and typed["brief"] == job.brief, harness


def test_a_run_carries_the_name_its_job_notifies_as_its_lead(usage, brief, tmp_path,
                                                             monkeypatch):
    from moxi_launcher import lead

    write_rotation(("a1", HARNESS_A, 1))
    entry = rotation.entry("a1", {"harness": HARNESS_A})
    told = add(brief, tmp_path, "--id", "j1", "--notify", "site-lead")
    request = tick.launch_request(told, entry, "r1", first=True)
    assert request.notify == "site-lead" and request.queued
    resolved = SimpleNamespace(identity="builder", scope=None, values={})
    assert lead.find(request, resolved, env={}, comms=None) == "site-lead"
    monkeypatch.setattr(queue, "_notify_default", lambda: "ops")
    assert tick.launch_request(add(brief, tmp_path, "--id", "j2"), entry, "r2",
                               first=True).notify == "ops"
    monkeypatch.setattr(queue, "_notify_default", lambda: "")
    none = tick.launch_request(add(brief, tmp_path, "--id", "j3"), entry, "r3", first=True)
    assert none.notify is None
    assert lead.find(none, resolved, env={}, comms=None) is None


def test_a_claude_queue_run_uses_the_stable_prefix_and_context_warning(
        usage, brief, tmp_path):
    write_rotation(("a1", HARNESS_A, 1))
    job = add(brief, tmp_path, "--id", "j")
    request = tick.launch_request(
        job, rotation.entry("a1", {"harness": HARNESS_A}), "r", first=True)
    assert request.stable_prefix
    assert request.append_flags == (tick.CLAUDE_STABLE_PREFIX_FLAG,)
    assert (request.typed["warn_at"], request.typed["stop_at"]) == ("1x", "1.5x")
    assert request.context_handoff == tick.CONTEXT_HANDOFF
    assert request.queue_stop == request.typed["handoff_to"]


def test_a_claude_without_stable_prefix_support_records_no_layout(
        usage, brief, tmp_path, monkeypatch):
    monkeypatch.setattr(tick, "claude_stable_prefix_supported", lambda: False)
    write_rotation(("a1", HARNESS_A, 1))
    job = add(brief, tmp_path, "--id", "j")
    request = tick.launch_request(
        job, rotation.entry("a1", {"harness": HARNESS_A}), "r", first=True)
    assert request.stable_prefix is False
    assert request.append_flags == ()


@pytest.mark.parametrize(
    "text, expected",
    [("Options:\n  --exclude-dynamic-system-prompt-sections  stable prompt\n", True),
     ("Options:\n  --other-flag  another option\n", False)],
    ids=["supported", "unsupported"],
)
def test_claude_stable_prefix_support_caches_one_successful_read(
        text, expected, tmp_path, monkeypatch):
    executable = tmp_path / "claude"
    executable.write_text("stand-in")
    calls = []

    def read(argv, *, remove):
        calls.append((tuple(argv), tuple(remove)))
        return 0, text

    monkeypatch.setattr(catalog, "_read_help", read)
    monkeypatch.setattr(targets, "find", lambda command, env: str(executable))
    tick._CLAUDE_STABLE_PREFIX_SUPPORT.clear()
    env = {"PATH": "stand-in"}
    assert CLAUDE_SUPPORT(env) is expected
    assert CLAUDE_SUPPORT(env) is expected
    assert [argv for argv, _ in calls] == [(str(executable), "--help")]


@pytest.mark.parametrize(
    "failed",
    [None, OSError("cannot run"), subprocess.TimeoutExpired(("claude", "--help"), 20.0),
     (1, "Options:\n  --exclude-dynamic-system-prompt-sections  stable prompt\n"),
     (2, "Error: something broke\n"), (0, ""), (0, "\n  \n")],
    ids=["missing", "os-error", "timeout", "nonzero-with-flag", "nonzero-error-text",
         "empty", "blank"],
)
def test_claude_stable_prefix_support_retries_a_failed_read(
        failed, tmp_path, monkeypatch):
    executable = tmp_path / "claude"
    executable.write_text("stand-in")
    results = [failed,
               (0, "Options:\n  --exclude-dynamic-system-prompt-sections  stable prompt\n")]
    calls = []

    def read(argv, *, remove):
        calls.append((tuple(argv), tuple(remove)))
        result = results.pop(0)
        if isinstance(result, BaseException):
            raise result
        return result

    monkeypatch.setattr(catalog, "_read_help", read)
    monkeypatch.setattr(targets, "find", lambda command, env: str(executable))
    tick._CLAUDE_STABLE_PREFIX_SUPPORT.clear()
    env = {"PATH": "stand-in"}
    assert not CLAUDE_SUPPORT(env)
    assert CLAUDE_SUPPORT(env)
    assert CLAUDE_SUPPORT(env)
    assert [argv for argv, _ in calls] == [
        (str(executable), "--help"), (str(executable), "--help")]


FAILING_HELP = """#!/bin/sh
echo "Options:"
echo "  --exclude-dynamic-system-prompt-sections  stable prompt"
echo "fatal: cannot start" >&2
exit 1
"""


@pytest.mark.skipif(sys.platform == "win32", reason="the stand-in claude is a sh script")
def test_claude_stable_prefix_support_does_not_cache_a_real_nonzero_exit(
        tmp_path, monkeypatch):
    executable = tmp_path / "claude"
    executable.write_text(FAILING_HELP)
    executable.chmod(0o755)
    monkeypatch.setattr(targets, "find", lambda command, env: str(executable))
    reads = []
    real = catalog._read_help

    def counted(argv, *, remove):
        read = real(argv, remove=remove)
        reads.append(read)
        return read

    monkeypatch.setattr(catalog, "_read_help", counted)
    tick._CLAUDE_STABLE_PREFIX_SUPPORT.clear()
    env = {"PATH": "stand-in"}
    assert not CLAUDE_SUPPORT(env)
    assert not CLAUDE_SUPPORT(env)
    assert [status for status, _ in reads] == [1, 1]
    assert tick._CLAUDE_STABLE_PREFIX_SUPPORT == {}


def test_a_probe_request_never_reads_the_jobs_stored_declaration(usage, brief, tmp_path):
    write_rotation(("a1", HARNESS_A, 1))
    job = add(brief, tmp_path, "--id", "j")
    conn = store.connect()
    try:
        queue_store.update(conn, job.seq, settings={**job.settings, "declaration": "d1"})
    finally:
        conn.close()
    item = rotation.entry("a1", {"harness": HARNESS_A})
    job = find("j")
    assert tick.launch_request(job, item, "r", first=True).declaration is None
    assert tick.launch_request(job, item, "r", first=False).declaration is None


def test_each_run_gets_its_own_hand_off_destination(usage, brief, tmp_path):
    write_rotation(("a1", HARNESS_A, 1))
    job = add(brief, tmp_path, "--id", "j")
    item = rotation.entry("a1", {"harness": HARNESS_A})
    first_request = tick.launch_request(job, item, "r1", first=True, run_n=1)
    second_request = tick.launch_request(job, item, "r2", first=False, run_n=2)
    assert first_request.typed["handoff_to"] == str(tick.state_dir() / "queue/j/1.md")
    assert second_request.typed["handoff_to"] == str(tick.state_dir() / "queue/j/2.md")


def test_an_antigravity_run_composes_its_hand_off_parent_dir_as_an_added_dir(
        usage, brief, tmp_path):
    write_rotation(("agy", "antigravity", 1))
    rotation.save("agy", {"target": "slot"})
    add(brief, tmp_path, "--id", "j")

    class ComposingLauncher(Launcher):
        def __init__(self):
            super().__init__()
            self.composition = None

        def __call__(self, request, *, env=None):
            self.composition = api.preview(request, env=env)
            self.argv = list(self.composition.argv)
            return super().__call__(request, env=env)

    launcher = ComposingLauncher()
    run_tick(usage, launcher)
    assert launcher.composition is not None
    job = find("j")
    handoff_dir = tick.handoff_path(job, job.runs[0]).parent
    argv = launcher.composition.argv
    own = scratch.place_of("x", scratch.JobOwner(job.seq, job.job_id, job.created_at))
    assert [argv[at + 1] for at, word in enumerate(argv) if word == "--add-dir"] == [
        str(handoff_dir), str(own)]
    assert launcher.composition.values["reach"]["dirs"] == [str(handoff_dir)]


def _round_job(job, cwd, *, stage="B3", brief_text=None):
    settings = {**job.settings, "cwd": str(cwd),
                round_step.ROUND_STEP: {"round": "p/r", "stage": stage,
                                        "step": "build", "role": "builder"}}
    return dataclasses.replace(job, settings=settings,
                               brief=job.brief if brief_text is None else brief_text)


def _stage_api(monkeypatch, built, calls):
    def stage_build(round_name, stage):
        calls.append((round_name, stage))
        if isinstance(built, BaseException):
            raise built
        return built

    monkeypatch.setattr(round_step, "stage_build_api",
                        lambda: SimpleNamespace(stage_build=stage_build))


def test_a_round_job_in_its_worktree_passes_its_scratch_dir(
        usage, brief, tmp_path, monkeypatch):
    write_rotation(("agy", "antigravity", 1))
    job = add(brief, tmp_path, "--id", "j")
    worktree = tmp_path / "worktree"
    scratch_dir = tmp_path / "scratch"
    worktree.mkdir()
    scratch_dir.mkdir()
    job = _round_job(job, worktree)
    calls = []
    _stage_api(monkeypatch, {"state": "building", "worktree": str(worktree),
                             "scratch": str(scratch_dir)}, calls)
    request = tick.launch_request(
        job, rotation.entry("agy", {"harness": "antigravity"}), "r", first=True)
    assert request.queue_dirs == (str(scratch_dir),)
    assert request.queue_dirs_line is None
    assert calls == [("p/r", "B3")]


def test_a_round_job_from_its_brief_line_passes_its_scratch_dir(
        usage, brief, tmp_path, monkeypatch):
    write_rotation(("agy", "antigravity", 1))
    job = add(brief, tmp_path, "--id", "j")
    worktree = tmp_path / "worktree"
    scratch_dir = tmp_path / "scratch"
    worktree.mkdir()
    scratch_dir.mkdir()
    round_name = "p/r"
    text = (f"Brief for round {round_name}, stage B3, role build; lead lead-a; "
            f"round folder {tmp_path}.\nDo it.\n")
    job = dataclasses.replace(
        job, settings={**job.settings, "cwd": str(worktree)}, brief=text)
    _stage_api(monkeypatch, {"state": "empty", "worktree": str(worktree),
                             "scratch": str(scratch_dir)}, [])
    request = tick.launch_request(
        job, rotation.entry("agy", {"harness": "antigravity"}), "r", first=True)
    assert request.queue_dirs == (str(scratch_dir),)


@pytest.mark.parametrize("case,built,words", [
    ("elsewhere", {"state": "building"}, "not the build's worktree"),
    ("missing", {"state": "building"}, "is not a folder"),
    ("finished", {"state": "finished"}, "its build is finished"),
    ("no-folders", {"state": "building"}, "names no worktree"),
])
def test_a_round_job_passes_no_scratch_dir_with_its_line(
        case, built, words, usage, brief, tmp_path, monkeypatch):
    write_rotation(("agy", "antigravity", 1))
    job = add(brief, tmp_path, "--id", "j")
    worktree = tmp_path / "worktree"
    scratch_dir = tmp_path / "scratch"
    worktree.mkdir()
    if case != "missing":
        scratch_dir.mkdir()
    cwd = tmp_path / "elsewhere" if case == "elsewhere" else worktree
    if case == "elsewhere":
        cwd.mkdir()
    job = _round_job(job, cwd)
    full = {"worktree": str(worktree), "scratch": str(scratch_dir), **built}
    if case == "no-folders":
        full = {"state": "building", "worktree": None, "scratch": None}
    _stage_api(monkeypatch, full, [])
    request = tick.launch_request(
        job, rotation.entry("agy", {"harness": "antigravity"}), "r", first=True)
    assert request.queue_dirs == ()
    assert request.queue_dirs_line is not None and words in request.queue_dirs_line


def test_a_round_job_with_no_rounds_passes_no_scratch_dir_with_its_line(
        usage, brief, tmp_path, monkeypatch):
    write_rotation(("agy", "antigravity", 1))
    job = _round_job(add(brief, tmp_path, "--id", "j"), tmp_path)
    monkeypatch.setattr(round_step, "stage_build_api", lambda: None)
    request = tick.launch_request(
        job, rotation.entry("agy", {"harness": "antigravity"}), "r", first=True)
    assert request.queue_dirs == ()
    assert "interface 7 is not available" in request.queue_dirs_line


def test_a_round_job_whose_rounds_raises_passes_no_scratch_dir_with_its_line(
        usage, brief, tmp_path, monkeypatch):
    write_rotation(("agy", "antigravity", 1))
    job = _round_job(add(brief, tmp_path, "--id", "j"), tmp_path)
    _stage_api(monkeypatch, RuntimeError("boom"), [])
    request = tick.launch_request(
        job, rotation.entry("agy", {"harness": "antigravity"}), "r", first=True)
    assert request.queue_dirs == ()
    assert "could not read its build" in request.queue_dirs_line


def test_a_harness_without_reach_is_not_read_for_a_scratch_dir(
        usage, brief, tmp_path, monkeypatch):
    write_rotation(("a1", HARNESS_A, 1))
    job = _round_job(add(brief, tmp_path, "--id", "j"), tmp_path)
    calls = []
    monkeypatch.setattr(round_step, "stage_build_api",
                        lambda: calls.append(1) or None)
    request = tick.launch_request(
        job, rotation.entry("a1", {"harness": HARNESS_A}), "r", first=True)
    assert request.queue_dirs == () and request.queue_dirs_line is None
    assert calls == []


def _step_job(job, cwd, *, step="verify-design"):
    settings = {**job.settings, "cwd": str(cwd),
                round_step.ROUND_STEP: {"round": "p/r", "stage": None, "step": step,
                                        "role": None}}
    return dataclasses.replace(job, settings=settings)


def _step_api(monkeypatch, made, calls):
    def make_step_scratch(round_name, step):
        calls.append((round_name, step))
        if isinstance(made, BaseException):
            raise made
        return made

    monkeypatch.setattr(round_step, "step_scratch_api",
                        lambda: SimpleNamespace(make_step_scratch=make_step_scratch))


def test_a_rounds_own_step_in_its_round_dir_passes_its_scratch_dir(
        usage, brief, tmp_path, monkeypatch):
    write_rotation(("agy", "antigravity", 1))
    round_dir = tmp_path / "round"
    step_dir = tmp_path / "step-scratch"
    round_dir.mkdir()
    step_dir.mkdir()
    job = _step_job(add(brief, tmp_path, "--id", "j"), round_dir)
    calls, built = [], []
    _step_api(monkeypatch, {"round": "p/r", "step": "verify-design", "state": "open",
                            "why": "made", "round_dir": str(round_dir),
                            "scratch": str(step_dir)}, calls)
    _stage_api(monkeypatch, RuntimeError("not asked"), built)
    request = tick.launch_request(
        job, rotation.entry("agy", {"harness": "antigravity"}), "r", first=True)
    assert request.queue_dirs == (str(step_dir),)
    assert request.queue_dirs_line is None
    assert calls == [("p/r", "verify-design")]
    assert built == []


@pytest.mark.parametrize("case,words", [
    ("no-rounds", "p/r verify-design: rounds with interface 8 is not available"),
    ("raises", "p/r verify-design: rounds could not make its folder"),
    ("ended", "p/r verify-design: rounds reads it round ended: p/r has ended"),
    ("foreign", "p/r verify-design: rounds reads it foreign"),
    ("elsewhere", "not the round's folder"),
    ("missing", "is not a folder"),
    ("no-step", "no scratch folder for p/r: its mark names no step"),
])
def test_a_rounds_own_step_passes_no_scratch_dir_with_its_line(
        case, words, usage, brief, tmp_path, monkeypatch):
    write_rotation(("agy", "antigravity", 1))
    round_dir = tmp_path / "round"
    step_dir = tmp_path / "step-scratch"
    round_dir.mkdir()
    if case != "missing":
        step_dir.mkdir()
    cwd = round_dir
    if case == "elsewhere":
        cwd = tmp_path / "elsewhere"
        cwd.mkdir()
    job = _step_job(add(brief, tmp_path, "--id", "j"), cwd,
                    step=None if case == "no-step" else "verify-design")
    made = {"round": "p/r", "step": "verify-design", "state": "open", "why": "made",
            "round_dir": str(round_dir), "scratch": str(step_dir)}
    if case == "ended":
        made = {**made, "state": "round ended", "why": "p/r has ended",
                "scratch": None}
    if case == "foreign":
        made = {**made, "state": "foreign", "why": None, "scratch": None}
    calls = []
    if case == "no-rounds":
        monkeypatch.setattr(round_step, "step_scratch_api", lambda: None)
    else:
        _step_api(monkeypatch, RuntimeError("boom") if case == "raises" else made,
                  calls)
    request = tick.launch_request(
        job, rotation.entry("agy", {"harness": "antigravity"}), "r", first=True)
    assert request.queue_dirs == ()
    assert request.queue_dirs_line is not None and words in request.queue_dirs_line
    if case == "no-step":
        assert calls == []


def test_a_harness_without_reach_is_not_asked_for_a_steps_scratch_dir(
        usage, brief, tmp_path, monkeypatch):
    write_rotation(("a1", HARNESS_A, 1))
    job = _step_job(add(brief, tmp_path, "--id", "j"), tmp_path)
    calls = []
    monkeypatch.setattr(round_step, "step_scratch_api",
                        lambda: calls.append(1) or None)
    request = tick.launch_request(
        job, rotation.entry("a1", {"harness": HARNESS_A}), "r", first=True)
    assert request.queue_dirs == () and request.queue_dirs_line is None
    assert calls == []


def test_a_continuation_starts_fresh_with_the_last_written_hand_off(
        usage, brief, tmp_path):
    job = launched(usage, brief, tmp_path)
    first_handoff = tick.handoff_path(job, job.last_run)
    first_handoff.write_text("state: left\n\nContinue with the tests.\n")
    end_row(job.request_id, 0)
    launcher = Launcher()
    run_tick(usage, launcher=launcher)
    job = find("j")
    [request] = launcher.requests
    assert request.typed["brief"] == "Do the work.\n"
    assert request.typed["handoff"] == str(first_handoff)
    assert request.typed["handoff_to"] == str(tick.state_dir() / "queue/j/2.md")
    assert request.declaration is None
    assert len(job.runs) == 2 and job.request_id == request.request_id


def test_a_continuation_with_no_written_hand_off_carries_none(
        usage, brief, tmp_path):
    job = launched(usage, brief, tmp_path)
    end_row(job.request_id, lost=True)
    launcher = Launcher()
    run_tick(usage, launcher=launcher)
    [request] = launcher.requests
    assert "handoff" not in request.typed
    assert request.typed["brief"] == "Do the work.\n"


def test_a_refused_launch_ends_the_job_failed_and_told(usage, brief, tmp_path):
    from moxi_launcher import catalog

    write_rotation(("a1", HARNESS_A, 1))
    add(brief, tmp_path, "--id", "j")

    def refuse(request, *, env=None):
        raise catalog.BadValue("model", "no such model", "give another")

    tick.tick(room_api=usage, teller=None, launch=refuse)
    job = find("j")
    assert (job.state, job.reason) == ("failed", "bad-value")
    texts = [e.detail["text"] for e in queue_store_events(job.seq) if e.kind == "notice"]
    assert len(texts) == 1 and "j failed (bad-value: no such model)" in texts[0]


def test_pre_merge_runs_before_the_first_launch_only(usage, brief, tmp_path):
    write_rotation(("a1", HARNESS_A, 1))
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    git(repo_dir, "init", "-q", "-b", "main")
    git(repo_dir, "config", "user.name", "t")
    git(repo_dir, "config", "user.email", "t@t")
    (repo_dir / "base.txt").write_text("base\n")
    git(repo_dir, "add", "base.txt")
    git(repo_dir, "commit", "-q", "-m", "base")
    git(repo_dir, "checkout", "-q", "-b", "topic")
    (repo_dir / "topic.txt").write_text("topic\n")
    git(repo_dir, "add", "topic.txt")
    git(repo_dir, "commit", "-q", "-m", "topic")
    git(repo_dir, "checkout", "-q", "main")
    queue.add(queue.Asked(brief_file=str(brief), cwd=str(repo_dir), job_id="j",
                          pre_merge=("topic",), caller_cwd=str(tmp_path)))
    launcher = Launcher()
    run_tick(usage, launcher)
    job = find("j")
    assert (repo_dir / "topic.txt").read_text() == "topic\n"
    assert tick._git(str(repo_dir), "rev-parse", "MERGE_HEAD")
    assert job.runs[0]["head"] == tick._git(str(repo_dir), "rev-parse", "HEAD")
    tick.handoff_path(job, job.last_run).write_text("state: left\n")
    end_row(job.request_id, 0)
    run_tick(usage, launcher)
    assert len(launcher.requests) == 2
    assert tick._git(str(repo_dir), "rev-parse", "MERGE_HEAD")


def test_a_pre_merge_failure_ends_the_job_without_launching(usage, brief, tmp_path):
    write_rotation(("a1", HARNESS_A, 1))
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    git(repo_dir, "init", "-q", "-b", "main")
    git(repo_dir, "config", "user.name", "t")
    git(repo_dir, "config", "user.email", "t@t")
    git(repo_dir, "commit", "-q", "--allow-empty", "-m", "base")
    queue.add(queue.Asked(brief_file=str(brief), cwd=str(repo_dir), job_id="j", notify="lead",
                          pre_merge=("missing-ref",), caller_cwd=str(tmp_path)))
    launcher = Launcher()
    comms = Comms()
    run_tick(usage, launcher, comms=comms)
    job = find("j")
    assert launcher.requests == []
    assert (job.state, job.reason) == ("failed", "pre-merge-failed")
    assert any("pre-merge-failed" in text and "missing-ref" in text
               for _, _, text in comms.sent)
    assert len(comms.sent) == 1 and comms.sent[0][1] == ["lead"]


def test_a_pre_merge_conflict_is_left_for_the_run(usage, brief, tmp_path):
    write_rotation(("a1", HARNESS_A, 1))
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    git(repo_dir, "init", "-q", "-b", "main")
    git(repo_dir, "config", "user.name", "t")
    git(repo_dir, "config", "user.email", "t@t")
    (repo_dir / "same.txt").write_text("base\n")
    git(repo_dir, "add", "same.txt")
    git(repo_dir, "commit", "-q", "-m", "base")
    git(repo_dir, "checkout", "-q", "-b", "topic")
    (repo_dir / "same.txt").write_text("topic\n")
    git(repo_dir, "commit", "-q", "-am", "topic")
    git(repo_dir, "checkout", "-q", "main")
    (repo_dir / "same.txt").write_text("main\n")
    git(repo_dir, "commit", "-q", "-am", "main")
    queue.add(queue.Asked(brief_file=str(brief), cwd=str(repo_dir), job_id="j",
                          pre_merge=("topic",), caller_cwd=str(tmp_path)))
    launcher = Launcher()
    run_tick(usage, launcher)
    assert find("j").state == "running" and len(launcher.requests) == 1
    assert tick._git(str(repo_dir), "ls-files", "-u")


def test_a_launching_job_with_no_row_launches_again_with_its_request_id(
        usage, brief, tmp_path):
    write_rotation(("a1", HARNESS_A, 1))
    job = add(brief, tmp_path, "--id", "j")
    conn = store.connect()
    try:
        queue_store.update(conn, job.seq, state="launching", request_id="rid-1",
                           entry="a1", runs=[{"n": 1, "request_id": "rid-1",
                                              "entry": "a1", "harness": HARNESS_A}])
    finally:
        conn.close()
    launcher = Launcher()
    run_tick(usage, launcher)
    assert [r.request_id for r in launcher.requests] == ["rid-1"]
    job = find("j")
    assert (job.state, len(job.runs)) == ("running", 1)


# -- settling -----------------------------------------------------------------------------


def launched(usage, brief, tmp_path, *argv: str) -> queue_store.Job:
    write_rotation(("a1", HARNESS_A, 1))
    add(brief, tmp_path, "--id", "j", "--notify", "lead", *argv)
    run_tick(usage)
    job = find("j")
    assert job.state == "running"
    return job


@pytest.mark.parametrize("target", ["headless", "slot"])
def test_launch_request_marks_queued(usage, brief, tmp_path, target):
    write_rotation(("a1", HARNESS_A, 1))
    add(brief, tmp_path, "--id", "j", "--target", target)
    launcher = Launcher()
    run_tick(usage, launcher)
    [asked] = launcher.requests
    assert asked.queued is True
    # The queue-foreground stamp stays a headless run's alone.
    assert asked.queue_job == ("j" if target == "headless" else None)
    # It survives the copy a launch is made from, and no other launch carries it.
    assert api._with_ids(asked, HARNESS_A, target).queued is True
    assert api.LaunchRequest().queued is False


def test_immediate_failed_launch_notice_carries_line(usage, brief, tmp_path):
    write_rotation(("a1", HARNESS_A, 1))
    add(brief, tmp_path, "--id", "j", "--notify", "lead")
    comms = Teller()

    def launch(request, *, env=None):
        rid = request.request_id
        return SimpleNamespace(
            state="failed", target="slot", reason="folder-untrusted", duplicate=False,
            line=f"launch {rid} failed: the folder /w is not trusted; run: fix it")

    run_tick(usage, launch, comms)
    job = find("j")
    assert (job.state, job.reason) == ("failed", "folder-untrusted")
    [told] = [text for _, _, text in comms.sent if "j failed" in text]
    assert ("(folder-untrusted: its launch failed: folder-untrusted: the folder /w is not "
            "trusted; run: fix it)") in told


@pytest.mark.parametrize("why, outcome, words", [
    ("the CLAUDE_WELCOME screen showed in slot 2", "its session was ended, so slot 2 is free",
     ": the CLAUDE_WELCOME screen showed in slot 2; its session was ended, so slot 2 is "
     "free)"),
    ("the folder /w is not trusted", None, ": the folder /w is not trusted)"),
    (None, None, "its launch failed: screen-not-answered)")])
def test_later_failed_launch_notice_carries_start_failed_why(usage, brief, tmp_path, why,
                                                             outcome, words):
    job = launched(usage, brief, tmp_path)
    request_id = job.runs[-1]["request_id"]
    conn = store.connect()
    try:
        store.set_state(conn, request_id, "failed", reason="screen-not-answered",
                        leaving=("started",))
        if why:
            store.add_event(conn, "start-failed", {"why": why}, request_id=request_id)
        if outcome:
            store.add_event(conn, targets.SCREEN_ENDED, {"outcome_why": outcome},
                            request_id=request_id)
    finally:
        conn.close()
    comms = Teller()
    run_tick(usage, comms=comms)
    assert (find("j").state, find("j").reason) == ("failed", "screen-not-answered")
    [told] = [text for _, _, text in comms.sent if "j failed" in text]
    assert words in told


def test_reap_learns_an_opencode_run_session_from_its_log(
        usage, brief, tmp_path):
    write_rotation(("o1", "opencode", 1))
    add(brief, tmp_path, "--id", "j")
    run_tick(usage, Launcher(argv=("opencode", "run", "hi")))
    job = find("j")
    assert job.state == "running"
    conn = store.connect()
    try:
        conn.execute("UPDATE launches SET values_json = ? WHERE request_id = ?",
                     (json.dumps({"mode": "run", "output_format": "json"}),
                      job.request_id))
        conn.commit()
    finally:
        conn.close()
    write_run_log(job.request_id,
                  '{"type":"step_start","sessionID":"ses_from_reap"}\n')

    run_tick(usage)

    conn = store.connect()
    try:
        assert store.get(conn, job.request_id).session_id == "ses_from_reap"
    finally:
        conn.close()


def test_a_run_ending_zero_is_done_and_its_chain_told(usage, brief, tmp_path):
    job = launched(usage, brief, tmp_path)
    end_row(job.request_id, 0)
    comms = Comms()
    run_tick(usage, comms=comms)
    job = find("j")
    assert (job.state, job.runs[0]["end"]["outcome"]) == ("done", "done")
    assert [t for _, _, t in comms.sent] == ["queue: j: j ended done."]
    assert [sent[:2] for sent in comms.sent] == [("console", ["lead"])]


def test_a_queue_run_is_stamped_home_selected_and_bracketed(brief, tmp_path):
    class AccountUsage(Usage):
        ACCOUNT_ENV = "MOXI_USAGE_ACCOUNT"
        JobStart = SimpleNamespace

        def __init__(self):
            super().__init__()
            self.begun = []
            self.finished = []

        def account_home(self, harness, account, *, env=None):
            assert (harness, account) == ("claude", "max")
            return SimpleNamespace(usage_account_id="max", harness=harness,
                                   variable="CLAUDE_CONFIG_DIR", value="/accounts/max",
                                   source_root="/accounts/max/projects")

        def state_home(self, *, env=None):
            return "/state/usage"

        def begin_job(self, run_id, entry, harness, account, work, model, started_at,
                      *, env=None):
            values = dict(run_id=run_id, usage_account_id=account, harness=harness,
                          source_root="/accounts/max/projects", started_at=started_at)
            self.begun.append((entry, work, values))
            return SimpleNamespace(as_dict=lambda: values)

        def finish_job(self, start, ended_at, outcome, session_id, *, env=None):
            self.finished.append((start, outcome, session_id))
            values = {"run_id": start.run_id, "session_state": "joined",
                      "telemetry_state": "complete", "tokens": 1, "windows": 1,
                      "error": None}
            return SimpleNamespace(as_dict=lambda: values)

    usage = AccountUsage()
    write_rotation(("a1", HARNESS_A, 1), rules=False)
    rotation.save("a1", {"usage_account": "max"},
                  check_account=lambda harness, account: [])
    add(brief, tmp_path, "--id", "j")
    launcher = Launcher()
    run_tick(usage, launcher)
    job = find("j")
    assert job.runs[0]["usage_account"] == "max"
    assert launcher.requests[0].stamps == {"MOXI_USAGE_ACCOUNT": "max"}
    assert launcher.envs[0]["CLAUDE_CONFIG_DIR"] == "/accounts/max"
    assert usage.begun[0][:2] == ("a1", "build")
    assert job.runs[0]["usage_started_at"] == usage.begun[0][2]["started_at"]
    assert usage_client.recorded_state_home() == "/state/usage"
    end_row(job.request_id, 0)
    run_tick(usage)
    job = find("j")
    assert job.runs[0]["usage_result"]["telemetry_state"] == "complete"
    assert usage.finished[0][1] == "done"
    assert usage.finished[0][2]


def test_the_queue_rooms_and_launches_on_the_core_default_without_a_usage_row(
        brief, tmp_path):
    main = tmp_path / "accounts" / "main"
    backup = tmp_path / "accounts" / "backup"
    config.set_value("moxi", "accounts", [
        {"id": "main", "harness": "claude", "name": "Main", "home": str(main)},
        {"id": "backup", "harness": "claude", "name": "Backup",
         "home": str(backup), "default": True},
    ], by="test")
    usage = Usage()
    write_rotation(("a1", HARNESS_A, 1))
    add(brief, tmp_path, "--id", "j")
    launcher = Launcher()
    run_tick(usage, launcher)
    job = find("j")
    assert job.state == "running"
    assert job.last_run["usage_account"] == "backup"
    assert job.last_run["account_env"] == {"CLAUDE_CONFIG_DIR": str(backup)}
    assert usage.asked_accounts == ["backup"]
    assert launcher.requests[0].account_choice.id == "backup"
    assert launcher.requests[0].stamps == {}


def test_the_room_check_asks_accountless_when_no_core_row_is_configured(
        brief, tmp_path):
    class StrictUsage(Usage):
        def room(self, harness, rule, *, usage_account=None):
            if usage_account not in (None, "ultra", "max"):
                raise ValueError(f"unknown usage account {usage_account!r}")
            return super().room(harness, rule, usage_account=usage_account)

    usage = StrictUsage()
    write_rotation(("a1", HARNESS_A, 1))
    add(brief, tmp_path, "--id", "j")
    launcher = Launcher()
    run_tick(usage, launcher)
    job = find("j")
    assert job.state == "running"
    assert usage.asked_accounts == [None]


def test_the_room_check_asks_with_the_rotation_usage_account_when_no_core_row(
        brief, tmp_path):
    class StrictUsage(Usage):
        ACCOUNT_ENV = "MOXI_USAGE_ACCOUNT"

        def account_home(self, harness, account, *, env=None):
            if account != "max":
                raise ValueError(f"unknown usage account {account!r}")
            return SimpleNamespace(usage_account_id="max", harness=harness,
                                   variable="CLAUDE_CONFIG_DIR", value="/accounts/max",
                                   source_root="/accounts/max/projects")

        def room(self, harness, rule, *, usage_account=None):
            if usage_account not in (None, "ultra", "max"):
                raise ValueError(f"unknown usage account {usage_account!r}")
            self.asked_accounts.append(usage_account)
            return {"has_room": False, "wrap": False, "reason": "at-mark",
                    "why": "5h at 93%", "room_at": "14:20"}

    usage = StrictUsage()
    write_rotation(("a1", HARNESS_A, 1))
    rotation.save("a1", {"usage_account": "max"},
                  check_account=lambda harness, account: [])
    add(brief, tmp_path, "--id", "j")
    run_tick(usage, Launcher())
    job = find("j")
    assert job.state != "running"
    assert usage.asked_accounts == ["max"]
    assert "usage-error" not in (job.reason or "")


def test_a_cross_plan_rooms_on_the_plan_account_but_launches_on_the_lane_account(
        brief, tmp_path):
    class CrossPlanUsage(Usage):
        ACCOUNT_ENV = "MOXI_USAGE_ACCOUNT"
        JobStart = SimpleNamespace

        def account_home(self, harness, account, *, env=None):
            assert (harness, account) == ("opencode", "lane")
            return SimpleNamespace(
                usage_account_id="lane", harness=harness,
                variable="OPENCODE_CONFIG_DIR", value="/accounts/lane",
                source_root="/accounts/lane")

        def begin_job(self, run_id, entry, harness, account, work, model, started_at,
                      *, env=None):
            values = dict(run_id=run_id, usage_account_id=account, harness=harness,
                          source_root="/accounts/lane", started_at=started_at)
            return SimpleNamespace(as_dict=lambda: values)

    usage = CrossPlanUsage()
    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(
        '[rotation.open]\nharness = "opencode"\nusage_account = "lane"\n'
        '[rotation.open.limit]\nplan = "codex"\n'
        'marks = [{ window = "5h", percent = 90 }]\n')
    add(brief, tmp_path, "--id", "j")
    launcher = Launcher()
    run_tick(usage, launcher)

    job = find("j")
    assert job.state == "running", (job.state, job.reason)
    assert job.last_run["usage_account"] == "lane"
    assert usage.asked_accounts == [None]
    assert launcher.requests[0].account_choice.id == "lane"
    assert launcher.requests[0].stamps == {"MOXI_USAGE_ACCOUNT": "lane"}


def test_one_tick_asks_a_floor_entry_once_for_each_work_label(brief, tmp_path):
    class FloorUsage(Usage):
        def __init__(self):
            super().__init__()
            self.works = []

        def room(self, harness, rule, *, usage_account=None, work=None):
            self.works.append(work)
            fits = work == "check"
            return {"has_room": fits, "wrap": False,
                    "reason": "under" if fits else "usage-points",
                    "why": f"{work}'s share"}

    usage = FloorUsage()
    write_rotation(("a1", HARNESS_A, 3), rules=False)
    with presets.path().open("a", encoding="utf-8") as fh:
        fh.write("\n[rotation.a1.limit]\nmin_usage_points_left = 5\n")
    add(brief, tmp_path, "--id", "large", "--work", "build")
    add(brief, tmp_path, "--id", "alike", "--work", "build")
    add(brief, tmp_path, "--id", "small", "--work", "check")
    run_tick(usage)
    # the refused label is asked once for its two jobs, the other for its own
    assert usage.works[:2] == ["build", "check"]
    assert usage.works.count("build") == 1
    assert find("small").state == "running"
    for held in ("large", "alike"):
        assert find(held).state != "running"
        assert "build's share" in find(held).reason


def test_an_unlisted_queue_launch_applies_the_rule_over_no_readings(brief, tmp_path):
    main = tmp_path / "accounts" / "main"
    outside = tmp_path / "outside"
    config.set_value("moxi", "accounts", [
        {"id": "main", "harness": "claude", "name": "Main", "home": str(main)},
    ], by="test")
    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(
        f'[seat.outside]\nprofile_dir = {catalog.toml_literal(outside)}\n'
        '[rotation.a1]\nharness = "claude"\npreset = "seat.outside"\n'
        '[rotation.a1.limit]\n'
        'marks = [{ window = "5h", percent = 90 }]\nwhen_unknown = "go"\n')
    usage = Usage()
    add(brief, tmp_path, "--id", "j")
    launcher = Launcher()
    run_tick(usage, launcher)
    job = find("j")
    assert job.state == "running" and job.last_run["usage_account"] == "unlisted"
    assert job.last_run["account_env"] == {"CLAUDE_CONFIG_DIR": str(outside)}
    assert usage.asked == []


def test_a_wrap_check_keeps_the_running_rows_recorded_account(brief, tmp_path):
    main = tmp_path / "accounts" / "main"
    backup = tmp_path / "accounts" / "backup"
    rows = [
        {"id": "main", "harness": "claude", "name": "Main", "home": str(main)},
        {"id": "backup", "harness": "claude", "name": "Backup",
         "home": str(backup), "default": True},
    ]
    config.set_value("moxi", "accounts", rows, by="test")
    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(
        '[rotation.a1]\nharness = "claude"\n'
        '[rotation.a1.limit]\nmarks = [{ window = "5h", percent = 90 }]\n'
        'wrap_marks = [{ window = "5h", percent = 95 }]\n')
    usage = Usage()
    add(brief, tmp_path, "--id", "j")
    launcher = Launcher()
    run_tick(usage, launcher)
    assert find("j").last_run["usage_account"] == "backup"
    rows[0]["default"] = True
    rows[1].pop("default")
    config.set_value("moxi", "accounts", rows, by="test")
    run_tick(usage, launcher)
    assert len(usage.asked_accounts) >= 2
    assert set(usage.asked_accounts) == {"backup"}


def test_an_accountless_run_keeps_its_harness_home_and_skips_usage(
        brief, tmp_path, monkeypatch):
    real_usage = modules.load("usage", interface=12).api

    backup = tmp_path / "claude-backup"
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(backup))
    implicit = real_usage.account_home("claude")
    assert implicit.usage_account_id == "claude"
    # usage folds a root's case where the system does (Windows).
    assert implicit.source_root == os.path.normcase(backup / "projects")
    assert implicit.value is None

    class InstalledUsage(Usage):
        ACCOUNT_ENV = real_usage.ACCOUNT_ENV
        JobStart = real_usage.JobStart

        def __init__(self):
            super().__init__()
            self.accounts = []

        def account_home(self, harness, account, *, env=None):
            self.accounts.append((harness, account))
            return real_usage.account_home(harness, account, env=env)

        def state_home(self, *, env=None):
            return real_usage.state_home(env=env)

        def begin_job(self, *args, **kwargs):
            raise OSError("usage store unavailable")

    usage = InstalledUsage()
    write_rotation(("a1", HARNESS_A, 1), rules=False)
    add(brief, tmp_path, "--id", "j")
    launcher = Launcher()
    run_tick(usage, launcher)

    job = find("j")
    assert job.state == "running" and job.runs[0]["usage_account"] == "claude"
    assert job.runs[0]["account_env"] == {"CLAUDE_CONFIG_DIR": str(backup)}
    assert usage.accounts == []
    assert launcher.requests[0].stamps == {}
    assert launcher.requests[0].account_choice.id == "claude"
    assert launcher.envs == [None]
    assert os.environ["CLAUDE_CONFIG_DIR"] == str(backup)


def test_a_default_account_removes_the_harness_home_override():
    selected = usage_client.Selected(
        "ultra", "claude", "CLAUDE_CONFIG_DIR", None, "/accounts/ultra/projects",
        "MOXI_USAGE_ACCOUNT")
    env = usage_client.launch_env(
        selected, {"CLAUDE_CONFIG_DIR": "/wrong-account", "KEPT": "yes"})
    assert env == {"KEPT": "yes"}


def test_a_recovered_launch_keeps_the_account_recorded_on_its_run(
        brief, tmp_path):
    class ChangedUsage(Usage):
        ACCOUNT_ENV = "MOXI_USAGE_ACCOUNT"
        JobStart = SimpleNamespace

        def __init__(self):
            super().__init__()
            self.accounts = []
            self.begun = []

        def account_home(self, harness, account, *, env=None):
            self.accounts.append(account)
            root = f"/accounts/{account}"
            return SimpleNamespace(usage_account_id=account, harness=harness,
                                   variable="CLAUDE_CONFIG_DIR", value=root,
                                   source_root=f"{root}/projects")

        def state_home(self, *, env=None):
            return "/state/usage"

        def begin_job(self, run_id, entry, harness, account, work, model, started_at,
                      *, env=None):
            values = {"run_id": run_id, "usage_account_id": account,
                      "harness": harness, "source_root": f"/accounts/{account}/projects",
                      "started_at": started_at}
            self.begun.append(values)
            return SimpleNamespace(as_dict=lambda: values)

    usage = ChangedUsage()
    write_rotation(("a1", HARNESS_A, 1), rules=False)
    rotation.save("a1", {"usage_account": "new"},
                  check_account=lambda harness, account: [])
    job = add(brief, tmp_path, "--id", "j")
    conn = store.connect()
    try:
        queue_store.update(
            conn, job.seq, state="launching", request_id="rid-1", entry="a1",
            runs=[{"n": 1, "request_id": "rid-1", "entry": "a1",
                   "harness": HARNESS_A, "usage_account": "old",
                   "usage_started_at": 100.0}])
    finally:
        conn.close()
    launcher = Launcher()
    run_tick(usage, launcher)
    assert usage.accounts == ["new", "old"]
    assert usage.begun[0]["started_at"] == 100.0
    assert launcher.requests[0].stamps == {"MOXI_USAGE_ACCOUNT": "old"}
    assert launcher.envs[0]["CLAUDE_CONFIG_DIR"] == "/accounts/old"


def test_a_failure_after_usage_begin_closes_the_observation(
        usage, brief, tmp_path, monkeypatch):
    selected = usage_client.Selected(
        "max", HARNESS_A, "CLAUDE_CONFIG_DIR", "/accounts/max",
        "/accounts/max/projects", "MOXI_USAGE_ACCOUNT")
    finished = []
    monkeypatch.setattr(usage_client, "select", lambda *args, **kwargs: selected)
    monkeypatch.setattr(
        usage_client, "begin",
        lambda *args, **kwargs: {"run_id": "run", "source_root": selected.source_root})
    monkeypatch.setattr(
        usage_client, "finish",
        lambda api, handle, ended_at, outcome, session_id, **kwargs:
        finished.append((handle, outcome, session_id)) or {"telemetry_state": "unavailable"})
    monkeypatch.setattr(
        tick, "clear_handoff",
        lambda *args, **kwargs: (_ for _ in ()).throw(OSError("read only")))
    write_rotation(("a1", HARNESS_A, 1), rules=False)
    rotation.save("a1", {"usage_account": "max"},
                  check_account=lambda harness, account: [])
    add(brief, tmp_path, "--id", "j")
    launcher = Launcher()
    run_tick(usage, launcher)
    job = find("j")
    assert launcher.requests == []
    assert (job.state, job.reason) == ("failed", "handoff-folder")
    assert finished[0][1:] == ("launch-failed", None)
    assert job.runs[0]["usage_result"]["telemetry_state"] == "unavailable"


# -- a run that selects no account is watched under the account its own root belongs to --

#: The harnesses whose sessions usage reads (usage's `session_readers`).
SESSION_HARNESSES = ("claude", "codex", "opencode", "muse", "grok", "antigravity", "pi",
                     "copilot")
#: Those a queued run takes: Copilot runs over ACP only, which the queue doesn't launch.
QUEUED_HARNESSES = tuple(name for name in SESSION_HARNESSES if name != "copilot")
#: A harness's home variable, as a caller's environment names it, for the harnesses whose
#: launch home a caller names in these tests.
CALLER_HOMES = {"claude": "CLAUDE_CONFIG_DIR", "codex": "CODEX_HOME", "grok": "GROK_HOME",
                "muse": "MUSE_SESSIONS_DIR"}
FRESH_ID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"


class Watching(Usage):
    """usage with the account and job interface. With `observes`, it offers
    `observed_account` and answers every launch with `account`; `resolve_fault`,
    `begin_fault` and `finish_fault` are raised by those calls. Each call is kept."""

    ACCOUNT_ENV = "MOXI_USAGE_ACCOUNT"
    JobStart = SimpleNamespace

    def __init__(self, *, observes=True, account="seen", source_root="/accounts/seen",
                 resolve_fault=None, begin_fault=None, finish_fault=None):
        super().__init__()
        self.account, self.source_root = account, source_root
        self.resolve_fault, self.begin_fault = resolve_fault, begin_fault
        self.finish_fault = finish_fault
        self.observed, self.begun, self.finished, self.selected = [], [], [], []
        if observes:
            self.observed_account = self._observed_account

    def session_readers(self):
        return SESSION_HARNESSES

    def state_home(self, *, env=None):
        return "/state/usage"

    def account_home(self, harness, account, *, env=None):
        self.selected.append((harness, account))
        raise ValueError(f"unknown usage account {account!r}")

    def _observed_account(self, harness, *, env=None, launch_env=None):
        self.observed.append({"harness": harness, "env": env, "launch_env": launch_env})
        if self.resolve_fault is not None:
            raise self.resolve_fault
        return SimpleNamespace(usage_account_id=self.account, harness=harness,
                               variable=None, value=None, source_root=self.source_root)

    def begin_job(self, run_id, entry, harness, account, work, model, started_at,
                  *, env=None):
        self.begun.append({"run_id": run_id, "entry": entry, "harness": harness,
                           "account": account, "work": work, "model": model,
                           "started_at": started_at})
        if self.begin_fault is not None:
            raise self.begin_fault
        values = {"run_id": run_id, "usage_account_id": account, "harness": harness,
                  "source_root": self.source_root, "started_at": started_at}
        return SimpleNamespace(as_dict=lambda: values)

    def finish_job(self, start, ended_at, outcome, session_id, *, env=None):
        self.finished.append({"run_id": start.run_id, "outcome": outcome,
                              "session_id": session_id})
        if self.finish_fault is not None:
            raise self.finish_fault
        values = {"run_id": start.run_id, "session_state": "matched",
                  "telemetry_state": "complete", "tokens": 1, "windows": 0, "error": None}
        return SimpleNamespace(as_dict=lambda: values)


class Recording:
    """The installed usage, with each observation, begin and finish call kept."""

    def __init__(self):
        self.real = modules.load("usage", interface=17).api
        self.observed, self.begun, self.finished = [], [], []

    def __getattr__(self, name):
        return getattr(self.real, name)

    def observed_account(self, harness, **kwargs):
        found = self.real.observed_account(harness, **kwargs)
        self.observed.append((harness, found))
        return found

    def begin_job(self, *args, **kwargs):
        self.begun.append(args)
        return self.real.begin_job(*args, **kwargs)

    def finish_job(self, *args, **kwargs):
        self.finished.append(args)
        return self.real.finish_job(*args, **kwargs)


class Composing(Launcher):
    """The launcher's `launch` stand-in, which also keeps what `api.preview` composes from
    the request and environment it is given, and gives a session id to each harness the
    launcher mints one for. A request the preview refuses keeps the refusal."""

    def __init__(self) -> None:
        super().__init__()
        self.compositions: list = []

    def __call__(self, request, *, env=None):
        if request.typed["harness"] in store.MINTED and request.session_id is None:
            minted = dataclasses.replace(request, session_id=str(uuid.uuid4()))
        else:
            minted = request
        try:
            self.compositions.append(api.preview(minted, env=env))
        except (ValueError, catalog.Refused) as exc:
            self.compositions.append(repr(exc))
        self.requests.append(request)
        self.envs.append(env)
        conn = store.connect()
        try:
            if store.get(conn, request.request_id) is None:
                store.insert(conn, request_id=request.request_id, by="queue",
                             harness=request.typed["harness"],
                             target=request.typed["target"], cwd=request.cwd,
                             values={}, argv=self.argv, env={}, posture="go",
                             session_id=minted.session_id)
                targets._on_started(conn, request.request_id, os.getpid())
        finally:
            conn.close()
        return SimpleNamespace(state="started", target=request.typed["target"],
                               reason=None)


def entry_for(harness: str) -> None:
    """One rotation entry `e1` for `harness`, on a target its launches take: a slot for
    Antigravity, and on Windows for Pi, whose headless launch is refused there."""
    write_rotation(("e1", harness, 1), rules=False)
    if harness == "antigravity" or (harness == "pi" and os.name == "nt"):
        rotation.save("e1", {"target": "slot"})


def the_launch(job: queue_store.Job, launcher: Composing) -> str:
    """Everything one launch was: the request given to `launch_call`, its environment,
    what the preview composes from them, the launch row, and the run's account fields;
    with each id fresh for the run, the job's own scratch folder, and the row's times,
    set equal."""
    import re

    request, env = launcher.requests[-1], launcher.envs[-1]
    conn = store.connect()
    try:
        row = store.get(conn, request.request_id)
    finally:
        conn.close()
    row = dataclasses.replace(row, created_at="at", updated_at="at", pid_started=0.0)
    run = {key: job.runs[-1].get(key)
           for key in ("usage_account", "account_env", "account_source")}
    whole = repr((request, env, launcher.compositions[-1], row, run))
    if request.declaration is not None:
        whole = whole.replace(request.declaration, "<declaration>")
    # the scratch folder is the job's, named by its number and creation time
    owner = scratch.JobOwner(job.seq, job.job_id, job.created_at)
    assert request.scratch_job == owner
    whole = whole.replace(repr(owner), "<scratch job>")
    whole = whole.replace(scratch.place_of(request.request_id, owner).name, "<scratch dir>")
    return re.sub(FRESH_ID, "<id>", whole)


def run_and_settle(usage, brief, tmp_path, *argv: str):
    """Add job `j`, launch it with `usage`, end its run with status 0 and settle it;
    returns the job as launched, the whole launch (`the_launch`) and the job as it
    ended."""
    add(brief, tmp_path, "--id", "j", "--work", "build", *argv)
    launcher = Composing()
    run_tick(usage, launcher)
    launched = find("j")
    assert launched.state == "running", (launched.state, launched.reason)
    whole = the_launch(launched, launcher)
    end_row(launched.request_id, 0)
    run_tick(usage)
    ended = find("j")
    assert ended.state == "done", (ended.state, ended.reason)
    return launched, whole, ended


def test_the_session_harnesses_here_are_the_ones_usage_reads():
    found = modules.load("usage", interface=9)
    if not found.ok:
        pytest.skip("usage is not installed")
    assert tuple(found.api.session_readers()) == SESSION_HARNESSES


@pytest.mark.parametrize("harness", QUEUED_HARNESSES)
def test_watching_a_run_leaves_its_whole_launch_as_it_is(
        brief, tmp_path, monkeypatch, harness):
    monkeypatch.setattr(tick, "start_slot_waiter", lambda request_id, **kwargs: None)
    entry_for(harness)
    usages = {
        "lacking": Watching(observes=False),
        "observing": Watching(),
        "resolving-raises": Watching(resolve_fault=OSError("usage config unreadable")),
        "begin-raises": Watching(begin_fault=OSError("usage store unavailable")),
    }
    launches, ends = {}, {}
    for name, usage in usages.items():
        _, launches[name], ended = run_and_settle(usage, brief, tmp_path)
        ends[name] = (ended.state, ended.runs[-1]["end"]["outcome"])
        assert "Composition(" in launches[name]
    first = launches.pop("lacking")
    assert launches == dict.fromkeys(launches, first)
    assert set(ends.values()) == {("done", "done")}
    assert [len(usage.observed) for usage in usages.values()] == [0, 1, 1, 1]
    assert [len(usage.begun) for usage in usages.values()] == [0, 1, 0, 1]
    assert usages["observing"].finished[0]["outcome"] == "done"
    assert all(call["launch_env"] is None for usage in usages.values()
               for call in usage.observed)


@pytest.mark.parametrize("harness", sorted(CALLER_HOMES))
def test_a_run_into_the_callers_home_is_watched_under_that_roots_account(
        brief, tmp_path, monkeypatch, harness):
    home = tmp_path / "named-home"
    monkeypatch.setenv(CALLER_HOMES[harness], str(home))
    config.set_value("usage", "usage_account", [
        {"id": "named", "name": "Named", "harness": harness, "home": str(home)}],
        by="test")
    entry_for(harness)
    _, plain, _ = run_and_settle(Watching(observes=False), brief, tmp_path)
    usage = Recording()
    watched, whole, ended = run_and_settle(usage, brief, tmp_path)
    assert whole == plain
    assert watched.runs[0]["usage_account"] == harness
    assert watched.runs[0]["usage_job"]["usage_account_id"] == "named"
    assert [found.usage_account_id for _, found in usage.observed] == ["named"]
    assert len(usage.begun) == 1 and len(usage.finished) == 1
    assert "usage_error" not in ended.runs[0]
    assert os.environ[CALLER_HOMES[harness]] == str(home)


@pytest.mark.parametrize(("harness", "session_learned"), [
    ("claude", True), ("grok", False), ("muse", False)])
def test_the_watch_is_begun_and_finished_with_the_runs_own_facts(
        brief, tmp_path, harness, session_learned):
    entry_for(harness)
    usage = Watching()
    launched, _, ended = run_and_settle(usage, brief, tmp_path, "--harness", harness,
                                        "--model", "model-a")
    run = launched.runs[0]
    assert usage.begun == [{
        "run_id": launched.request_id, "entry": "e1", "harness": harness,
        "account": "seen", "work": "build", "model": "model-a",
        "started_at": run["usage_started_at"]}]
    conn = store.connect()
    try:
        session_id = store.get(conn, launched.request_id).session_id
    finally:
        conn.close()
    assert bool(session_id) is session_learned
    assert usage.finished == [{"run_id": launched.request_id, "outcome": "done",
                               "session_id": session_id}]
    assert ended.runs[0]["usage_result"]["telemetry_state"] == "complete"


def test_a_learned_grok_session_is_the_one_its_watch_is_finished_with(brief, tmp_path):
    entry_for("grok")
    usage = Watching()
    add(brief, tmp_path, "--id", "j", "--work", "build")
    run_tick(usage, Composing())
    job = find("j")
    learned = "-".join(("grok", "session", "seen"))
    conn = store.connect()
    try:
        store.learn_session(conn, job.request_id, learned, "acp")
    finally:
        conn.close()
    end_row(job.request_id, 0)
    run_tick(usage)
    assert usage.finished[0]["session_id"] == learned


@pytest.mark.parametrize("core_rows", [True, False])
def test_a_preset_home_outside_every_account_is_not_watched(
        brief, tmp_path, core_rows):
    outside = tmp_path / "outside"
    if core_rows:
        config.set_value("moxi", "accounts", [
            {"id": "main", "harness": "claude", "name": "Main",
             "home": str(tmp_path / "accounts" / "main")}], by="test")
    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(
        f'[seat.outside]\nprofile_dir = {catalog.toml_literal(outside)}\n'
        '[rotation.e1]\nharness = "claude"\npreset = "seat.outside"\n')
    _, plain, _ = run_and_settle(Watching(observes=False), brief, tmp_path)
    usage = Recording()
    watched, whole, ended = run_and_settle(usage, brief, tmp_path)
    assert watched.runs[0]["usage_account"] == "unlisted"
    assert whole == plain
    assert [found for _, found in usage.observed] == [None]
    assert usage.begun == [] and "usage_error" not in ended.runs[0]
    assert "usage_job" not in ended.runs[0]


def test_a_preset_home_a_usage_row_names_is_watched_under_that_row(brief, tmp_path):
    named = tmp_path / "named"
    config.set_value("usage", "usage_account", [
        {"id": "named", "name": "Named", "harness": "claude", "home": str(named)}],
        by="test")
    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(
        f'[seat.named]\nprofile_dir = {catalog.toml_literal(named)}\n'
        '[rotation.e1]\nharness = "claude"\npreset = "seat.named"\n')
    _, plain, _ = run_and_settle(Watching(observes=False), brief, tmp_path)
    usage = Recording()
    watched, whole, _ = run_and_settle(usage, brief, tmp_path)
    assert watched.runs[0]["usage_account"] == "unlisted"
    assert watched.runs[0]["account_env"] == {"CLAUDE_CONFIG_DIR": str(named)}
    assert watched.runs[0]["usage_job"]["usage_account_id"] == "named"
    assert whole == plain and "MOXI_USAGE_ACCOUNT" not in whole


def test_a_tick_run_inside_a_launched_session_watches_as_any_tick(
        brief, tmp_path, monkeypatch):
    named = tmp_path / "named"
    config.set_value("usage", "usage_account", [
        {"id": "named", "name": "Named", "harness": "claude", "home": str(named)}],
        by="test")
    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(
        f'[seat.named]\nprofile_dir = {catalog.toml_literal(named)}\n'
        '[rotation.e1]\nharness = "claude"\npreset = "seat.named"\n')
    monkeypatch.setenv("MOXI_USAGE_ACCOUNT", "someone-else")
    usage = Recording()
    watched, _, _ = run_and_settle(usage, brief, tmp_path)
    assert watched.runs[0]["usage_job"]["usage_account_id"] == "named"


def test_a_root_set_in_sessions_config_is_the_one_a_plain_launch_is_watched_by(
        brief, tmp_path, monkeypatch):
    monkeypatch.delenv("CODEX_HOME", raising=False)
    kept = tmp_path / "kept" / "sessions"
    config.set_value("sessions", "codex.sessions", str(kept), by="test")
    config.set_value("usage", "usage_account", [
        {"id": "kept", "name": "Kept", "harness": "codex",
         "home": str(tmp_path / "kept")}], by="test")
    entry_for("codex")
    usage = Recording()
    watched, _, _ = run_and_settle(usage, brief, tmp_path)
    assert [found.usage_account_id for _, found in usage.observed] == ["kept"]
    assert watched.runs[0]["usage_job"]["usage_account_id"] == "kept"
    assert watched.runs[0]["usage_job"]["source_root"] == os.path.normcase(
        os.path.abspath(kept))


@pytest.mark.parametrize("fault", [OSError("usage store unavailable"), OSError()])
@pytest.mark.parametrize("place", ["resolve", "begin", "finish"])
def test_a_usage_fault_is_kept_on_the_run_and_the_job_goes_on(
        brief, tmp_path, place, fault):
    entry_for("grok")
    _, plain_launch, plain = run_and_settle(Watching(observes=False), brief, tmp_path)
    usage = Watching(**{f"{place}_fault": fault})
    _, whole, ended = run_and_settle(usage, brief, tmp_path)
    assert whole == plain_launch
    run = ended.runs[0]
    assert run["usage_error"] == (str(fault) or "OSError")
    assert ({**run["end"], "at": None}, ended.state) == (
        {**plain.runs[0]["end"], "at": None}, plain.state)
    assert ("usage_job" in run) is (place == "finish")
    assert ("usage_result" in run) is False


def held_store(path):
    """A connection to the store at `path` that holds its write lock."""
    import sqlite3

    conn = sqlite3.connect(path, isolation_level=None)
    conn.execute("BEGIN IMMEDIATE")
    return conn


def test_a_usage_held_until_its_own_limit_is_recorded_and_the_job_goes_on(
        brief, tmp_path, monkeypatch):
    """usage's store held by another connection's write lock: usage waits out its own
    busy timeout (shortened here through `moxi.store.connect`'s `timeout_s`), raises,
    and the run keeps the fault and goes on, at the finish call and then at the begin."""
    import functools
    import time

    import moxi.store

    monkeypatch.setattr(moxi.store, "connect",
                        functools.partial(moxi.store.connect, timeout_s=0.5))
    usage = Recording()
    readings_store = Path(usage.state_home()) / "readings.db"
    entry_for("codex")
    add(brief, tmp_path, "--id", "j", "--work", "build")
    run_tick(usage, Composing())
    held_finish = find("j")
    assert "usage_job" in held_finish.runs[0] and readings_store.is_file()
    end_row(held_finish.request_id, 0)
    lock = held_store(readings_store)
    try:
        started = time.monotonic()
        run_tick(usage)
        finish_s = time.monotonic() - started
    finally:
        lock.close()
    ended = find("j")
    assert ended.state == "done"
    assert "locked" in ended.runs[0]["usage_error"]
    assert "usage_result" not in ended.runs[0]

    add(brief, tmp_path, "--id", "j", "--work", "build")
    lock = held_store(readings_store)
    try:
        started = time.monotonic()
        run_tick(usage, Composing())
        begin_s = time.monotonic() - started
    finally:
        lock.close()
    held_begin = find("j")
    assert held_begin.state == "running"
    assert "locked" in held_begin.runs[0]["usage_error"]
    assert "usage_job" not in held_begin.runs[0]
    end_row(held_begin.request_id, 0)
    run_tick(usage)
    assert find("j").state == "done"
    assert begin_s >= 0.5 and finish_s >= 0.5
    print(f"held begin took {begin_s:.2f} s, held finish {finish_s:.2f} s")


def test_a_watched_launch_that_fails_before_settlement_closes_its_watch(
        brief, tmp_path, monkeypatch):
    monkeypatch.setattr(
        tick, "clear_handoff",
        lambda *args, **kwargs: (_ for _ in ()).throw(OSError("read only")))
    entry_for("grok")
    usage = Watching()
    add(brief, tmp_path, "--id", "j", "--work", "build")
    run_tick(usage, Composing())
    job = find("j")
    assert (job.state, job.reason) == ("failed", "handoff-folder")
    assert [call["outcome"] for call in usage.finished] == ["launch-failed"]
    assert job.runs[0]["usage_result"]["telemetry_state"] == "complete"


def crashed_launch(brief, tmp_path, harness, **run_fields):
    """Job `j` left `launching` on its stored request id, as a tick that died mid-launch
    leaves it, with `run_fields` on its run."""
    entry_for(harness)
    job = add(brief, tmp_path, "--id", "j", "--work", "build")
    request_id = str(uuid.uuid4())
    conn = store.connect()
    try:
        queue_store.update(
            conn, job.seq, state="launching", request_id=request_id, entry="e1",
            runs=[{"n": 1, "request_id": request_id, "entry": "e1", "harness": harness,
                   **run_fields}])
    finally:
        conn.close()
    return request_id


def test_a_launch_made_again_keeps_its_watch_and_its_start_time(brief, tmp_path):
    handle = {"run_id": "kept", "usage_account_id": "seen", "harness": "grok",
              "source_root": "/accounts/seen", "started_at": 100.0}
    crashed_launch(brief, tmp_path, "grok", usage_started_at=100.0, usage_job=handle)
    usage = Watching()
    run_tick(usage, Composing())
    job = find("j")
    assert job.state == "running"
    assert usage.begun == [] and job.runs[0]["usage_job"] == handle
    assert "usage_error" not in job.runs[0]


def test_a_launch_made_again_without_a_watch_begins_at_its_stored_start(brief, tmp_path):
    request_id = crashed_launch(brief, tmp_path, "grok", usage_started_at=100.0,
                                usage_error="usage store unavailable")
    usage = Watching()
    run_tick(usage, Composing())
    job = find("j")
    assert job.state == "running"
    assert [(call["run_id"], call["started_at"]) for call in usage.begun] == [
        (request_id, 100.0)]
    assert job.runs[0]["usage_job"]["started_at"] == 100.0
    assert "usage_error" not in job.runs[0]


def test_a_launch_made_again_after_its_root_changed_says_so_and_launches(
        brief, tmp_path):
    handle = {"run_id": "kept", "usage_account_id": "seen", "harness": "grok",
              "source_root": "/accounts/before", "started_at": 100.0}
    crashed_launch(brief, tmp_path, "grok", usage_started_at=100.0, usage_job=handle)
    usage = Watching(source_root="/accounts/after")
    launcher = Composing()
    run_tick(usage, launcher)
    job = find("j")
    assert job.state == "running" and len(launcher.requests) == 1
    assert job.runs[0]["usage_job"] == handle and usage.begun == []
    assert "source root changed" in job.runs[0]["usage_error"]


def test_a_launch_that_selects_an_account_is_never_watched(brief, tmp_path):
    class Selecting(Watching):
        def account_home(self, harness, account, *, env=None):
            self.selected.append((harness, account))
            return SimpleNamespace(usage_account_id="max", harness=harness,
                                   variable="CLAUDE_CONFIG_DIR", value="/accounts/max",
                                   source_root="/accounts/max/projects")

    usage = Selecting()
    entry_for("claude")
    rotation.save("e1", {"usage_account": "max"},
                  check_account=lambda harness, account: [])
    launched, whole, _ = run_and_settle(usage, brief, tmp_path)
    assert usage.observed == []
    assert launched.runs[0]["usage_job"]["usage_account_id"] == "max"
    assert "'CLAUDE_CONFIG_DIR': '/accounts/max'" in whole


def test_a_core_listed_harness_whose_selection_fails_is_never_watched(brief, tmp_path):
    config.set_value("moxi", "accounts", [
        {"id": "main", "harness": "claude", "name": "Main",
         "home": str(tmp_path / "accounts" / "main")}], by="test")
    usage = Watching()
    entry_for("claude")
    launched, _, ended = run_and_settle(usage, brief, tmp_path)
    assert usage.selected == [("claude", "main")]
    assert usage.observed == [] and usage.begun == []
    assert launched.runs[0]["usage_account"] == "main"
    assert "usage_error" not in ended.runs[0]


def test_a_harness_usage_reads_no_sessions_of_is_never_watched():
    """usage reads every harness the launcher launches, so this one reads Grok's sessions
    alone, as an older usage names fewer than the launcher knows."""
    usage = Watching()
    usage.session_readers = lambda: ("grok",)
    assert usage_client.observe("copilot", api=usage) is None
    assert usage_client.observe("copilot", api=usage, launch_env={}) is None
    assert usage.observed == []
    assert usage_client.observe("grok", api=usage).id == "seen"
    assert [call["harness"] for call in usage.observed] == ["grok"]


def test_a_command_job_is_never_watched(tmp_path, monkeypatch):
    monkeypatch.setattr(tick.waiter, "start", lambda launch, command, output: os.getpid())
    usage = Watching()
    work_dir = tmp_path / "work" / "c"
    work_dir.mkdir(parents=True)
    queue.add(queue.Asked(command=True, argv=(sys.executable, "-c", "pass"),
                          job_id="c", cwd=str(work_dir), caller_cwd=str(tmp_path)))
    run_tick(usage, Composing())
    assert find("c").state == "running"
    assert usage.observed == [] and usage.begun == []


@pytest.mark.parametrize(("again", "new_id"), [
    (True, "j"),
    (False, "j"),
    (True, "j-2"),
])
def test_a_job_readded_after_remove_gets_its_own_done_notice_once(
        usage, brief, tmp_path, again, new_id):
    write_rotation(("a1", HARNESS_A, 1))
    removed = add(brief, tmp_path, "--id", "j", "--notify", "old-lead")
    queue.remove("j")
    if again:
        queue.add(queue.Asked(again="j", job_id=new_id, notify="new-lead",
                              caller_cwd=str(tmp_path)))
    else:
        add(brief, tmp_path, "--id", new_id, "--notify", "new-lead")

    teller = Teller()
    run_tick(usage, comms=teller)
    job = find(new_id)
    assert job.state == "running" and job.seq != removed.seq
    end_row(job.request_id, 0)
    run_tick(usage, comms=teller)
    run_tick(usage, comms=teller)

    job = find(new_id)
    assert job.state == "done"
    expected = [
        ("new-lead", f"queue: {new_id}: {new_id} ended done."),
    ]
    assert [(to[0], text) for _, to, text in teller.sent] == expected
    conn = store.connect()
    try:
        assert queue_store.get(conn, removed.seq).state == "removed"
        removed_notices = [event for event in queue_store.events(conn, removed.seq)
                           if event.kind == "notice"]
        events = queue_store.events(conn, job.seq)
        notices = [event for event in events
                   if event.kind == "notice"]
    finally:
        conn.close()
    assert "launch" in [event.kind for event in events]
    assert "ended" in [event.kind for event in events]
    assert len(removed_notices) == 1
    assert all(event.told == {"state": "not-sent", "why": tick.NEEDS_NOTHING_WHY}
               for event in removed_notices)
    assert len(notices) == 1
    assert all(event.told["state"] == "sent" for event in notices)
    assert queue.show(new_id).data["job"]["seq"] == job.seq
    ended_seqs = {row["seq"] for row in tick.listing().data["ended"]}
    assert {removed.seq, job.seq} <= ended_seqs


@pytest.mark.parametrize(("statuses", "states"), [
    ((0, 0, 0), ("done", "done", "done")),
    ((3, 4, 5), ("failed", "failed", "failed")),
    ((3, 0, 0), ("failed", "done", "done")),
], ids=("all-success", "all-failure", "failure-first"))
def test_each_chain_member_end_is_its_one_notice_and_the_chain_sends_no_summary(
        usage, brief, tmp_path, statuses, states):
    write_rotation(("a1", HARNESS_A, 3))
    for job_id in ("a", "b", "c"):
        add(brief, tmp_path, "--id", job_id, "--chain", "shared",
            "--notify", f"{job_id}-lead")

    teller = Teller()
    run_tick(usage, comms=teller)
    jobs = [find(job_id) for job_id in ("a", "b", "c")]
    assert all(job.state == "running" for job in jobs)

    for job, status in zip(jobs, statuses, strict=True):
        before = len(teller.sent)
        end_row(job.request_id, status)
        run_tick(usage, comms=teller)
        assert [sent[1] for sent in teller.sent[before:]] == [[f"{job.job_id}-lead"]]

    assert [to for _, to, _ in teller.sent] == [["a-lead"], ["b-lead"], ["c-lead"]]
    for (_, _, text), job_id, state in zip(teller.sent, ("a", "b", "c"), states,
                                           strict=True):
        assert text.startswith(f"queue: shared: {job_id} ")
        assert ("ended done." in text) == (state == "done")

    conn = store.connect()
    try:
        notices = [event for job in queue_store.jobs(conn)
                   for event in queue_store.events(conn, job.seq)
                   if event.kind == "notice"]
    finally:
        conn.close()
    assert [event.job_id for event in notices] == ["a", "b", "c"]
    assert [find(job_id).state for job_id in ("a", "b", "c")] == list(states)
    sent = list(teller.sent)
    run_tick(usage, comms=teller)
    assert teller.sent == sent


def test_readded_members_of_a_chain_each_send_their_own_end_notice(
        usage, brief, tmp_path):
    write_rotation(("a1", HARNESS_A, 2))
    add(brief, tmp_path, "--id", "A", "--chain", "shared", "--notify", "old-lead")
    queue.remove("A")
    add(brief, tmp_path, "--id", "B", "--chain", "shared", "--notify", "b-lead")

    teller = Teller()
    run_tick(usage, comms=teller)
    b = find("B")
    for number, status in ((1, 0), (2, 3)):
        queue.add(queue.Asked(again="A", job_id="A", chain="shared",
                              notify=f"a{number}-lead", caller_cwd=str(tmp_path)))
        run_tick(usage, comms=teller)
        end_row(find("A").request_id, status)
        run_tick(usage, comms=teller)
    end_row(b.request_id, 0)
    run_tick(usage, comms=teller)

    assert [(to[0], text.split(". ")[0]) for _, to, text in teller.sent] == [
        ("a1-lead", "queue: shared: A ended done."),
        ("a2-lead", "queue: shared: A failed (exit 3)"),
        ("b-lead", "queue: shared: B ended done."),
    ]
    sent = list(teller.sent)
    run_tick(usage, comms=teller)
    assert teller.sent == sent


def test_a_run_ending_non_zero_fails_told_with_its_exit_and_run_log(
        usage, brief, tmp_path):
    job = launched(usage, brief, tmp_path)
    add(brief, tmp_path, "--id", "k", "--after", "j")
    write_run_log(job.request_id, "authentication failed\n")
    end_row(job.request_id, 3)
    comms = Comms()
    run_tick(usage, comms=comms)
    job = find("j")
    assert (job.state, job.reason) == ("failed", "exit 3")
    [(_, to, text)] = comms.sent
    assert to == ["lead"] and "failed (exit 3)." in text
    assert "Held behind it: 1 job(s), first k." in text
    assert "Run log:" in text
    assert find("k").reason == "after-failed j"
    comms2 = Comms()
    run_tick(usage, comms=comms2)
    assert comms2.sent == []


def test_a_running_job_removed_by_hand_has_its_end_and_chain_told(
        usage, brief, tmp_path):
    job = launched(usage, brief, tmp_path)
    conn = store.connect()
    try:
        job = queue_store.mark_last_run(conn, job.seq, expect=("running",),
                                        ended_by_hand=True)
    finally:
        conn.close()
    end_row(job.request_id, 0)
    teller = Teller()
    run_tick(usage, comms=teller)

    assert find("j").state == "removed"
    assert teller.sent == []
    events = queue_store_events(job.seq)
    removed = [event for event in events if event.kind == "ended"]
    notices = [event for event in events if event.kind == "notice"]
    assert len(removed) == 1 and len(notices) == 1
    assert removed[0].id < notices[0].id
    assert notices[0].detail["text"] == "queue: j: j ended removed."
    assert notices[0].told == {"state": "not-sent", "why": tick.NEEDS_NOTHING_WHY}


def test_a_blocked_hand_off_fails_before_other_outcomes(usage, brief, tmp_path):
    job = launched(usage, brief, tmp_path)
    path = tick.handoff_path(job, job.last_run)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("state: blocked: waiting for access\n\nWhat remains.\n")
    end_row(job.request_id, 0)
    comms = Comms()
    run_tick(usage, comms=comms)
    job = find("j")
    assert (job.state, job.reason, job.runs[0]["end"]["outcome"]) == (
        "failed", "blocked", "blocked")
    assert any("blocked: waiting for access" in text for _, _, text in comms.sent)


def test_three_unasked_hand_offs_end_the_job(usage, brief, tmp_path):
    job = launched(usage, brief, tmp_path)
    launcher = Launcher()
    for run_n in range(1, 4):
        path = tick.handoff_path(job, job.last_run)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"state: left\n\nRun {run_n} left.\n")
        end_row(job.request_id, 0)
        comms = Comms()
        run_tick(usage, launcher=launcher, comms=comms)
        job = find("j")
    assert (job.state, job.reason) == ("failed", "hand-off-loop")
    assert [run["end"]["outcome"] for run in job.runs] == [
        "left", "left", "hand-off-loop"]
    assert any("hand-off-loop" in text for _, _, text in comms.sent)


def _git(work: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(work), "-c", "user.name=t", "-c",
                           "user.email=t@example.invalid", *args], check=True,
                          capture_output=True, text=True).stdout.strip()


def _hand_off_runs(usage, brief, tmp_path, made: str) -> queue_store.Job:
    """Job `j` in a git folder whose runs each hand off `state: left` unasked, run n
    committing when `made[n]` is "c" and not when it is "."."""
    work = tmp_path / "work" / "j"
    work.mkdir(parents=True)
    _git(work, "init", "-q", "-b", "main")
    _git(work, "commit", "-q", "--allow-empty", "-m", "start")
    job = launched(usage, brief, tmp_path)
    launcher = Launcher()
    for run_n, mark in enumerate(made, 1):
        if mark == "c":
            _git(work, "commit", "-q", "--allow-empty", "-m", f"slice {run_n}")
        path = tick.handoff_path(job, job.last_run)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"state: left\n\nRun {run_n} left.\n")
        end_row(job.request_id, 0)
        run_tick(usage, launcher=launcher, comms=Comms())
        job = find("j")
    return job


@pytest.mark.parametrize(("made", "looped"), [
    ("ccc", False),
    ("...", True),
    (".c..", False),
    (".c...", True),
    ("..c..", False),
])
def test_an_unasked_hand_off_counts_only_from_a_run_with_no_commit(
        usage, brief, tmp_path, made, looped):
    job = _hand_off_runs(usage, brief, tmp_path, made)
    assert [bool(run["commits"]) for run in job.runs[:len(made)]] == [
        mark == "c" for mark in made]
    if looped:
        assert (job.state, job.reason) == ("failed", "hand-off-loop")
        assert job.runs[-1]["end"]["outcome"] == "hand-off-loop"
        assert len(job.runs) == len(made)
    else:
        assert job.state == "running" and len(job.runs) == len(made) + 1
        assert all(run["end"]["outcome"] == "left" for run in job.runs[:-1])


def test_the_loop_s_words_say_no_run_had_a_known_commit(usage, brief, tmp_path):
    comms = Comms()
    job = launched(usage, brief, tmp_path)
    launcher = Launcher()
    for run_n in range(1, 4):
        path = tick.handoff_path(job, job.last_run)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"state: left\n\nRun {run_n} left.\n")
        end_row(job.request_id, 0)
        run_tick(usage, launcher=launcher, comms=comms)
        job = find("j")
    assert any("hand-off-loop: 3 runs in a row handed off without being asked, none "
               "with a known commit" in text for _, _, text in comms.sent)
    paths = ", ".join(str(tick.handoff_path(job, run)) for run in job.runs)
    assert any(f"Read their hand-offs first: {paths}." in text
               for _, _, text in comms.sent)


@pytest.mark.parametrize("earlier", [
    # Recorded before commits were read: no `commits` key, so it counts.
    {"end": {"outcome": "left"}},
    # Commits that couldn't be listed: `end_head` alone, so it counts.
    {"end": {"outcome": "left"}, "end_head": "0" * 40},
    {"end": {"outcome": "left"}, "commits": []},
])
def test_an_earlier_run_with_no_known_commit_counts(usage, brief, tmp_path, earlier):
    job = launched(usage, brief, tmp_path)
    _seed_runs(job, [{"n": 1, "request_id": "old-1", **earlier},
                     {"n": 2, "request_id": "old-2", **earlier}])
    path = tick.handoff_path(job, find("j").last_run)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("state: left\n")
    end_row(job.request_id, 0)
    run_tick(usage, comms=Comms())
    job = find("j")
    assert (job.state, job.reason) == ("failed", "hand-off-loop")
    assert "commits" not in job.runs[-1], "its folder is outside git"


@pytest.mark.parametrize("breaker", [
    {"end": {"outcome": "left"}, "wrap_asked": True},
    {"end": {"outcome": "left"}, "commits": ["a" * 40]},
])
def test_an_asked_or_committed_hand_off_breaks_the_row(usage, brief, tmp_path, breaker):
    job = launched(usage, brief, tmp_path)
    unasked = {"end": {"outcome": "left"}}
    _seed_runs(job, [{"n": 1, "request_id": "old-1", **unasked},
                     {"n": 2, "request_id": "old-2", **unasked},
                     {"n": 3, "request_id": "old-3", **breaker},
                     {"n": 4, "request_id": "old-4", **unasked}])
    path = tick.handoff_path(job, find("j").last_run)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("state: left\n")
    end_row(job.request_id, 0)
    run_tick(usage, launcher=Launcher(), comms=Comms())
    job = find("j")
    assert job.state == "running" and job.runs[-2]["end"]["outcome"] == "left"


def _seed_runs(job: queue_store.Job, earlier: list[dict]) -> None:
    """Put `earlier` runs before `job`'s running one, which becomes run len+1."""
    conn = store.connect()
    try:
        queue_store.update(conn, job.seq, runs=[
            *earlier, {**job.last_run, "n": len(earlier) + 1}])
    finally:
        conn.close()


def fired_usage(monkeypatch, *, notice=None, stop=None, ok=True, seen=None):
    """Make usage's `fired_purposes` answer `notice` and `stop` as the fired times, and
    note in `seen` what it was asked."""
    def fired_purposes(session_id, *, harness=None, env=None):
        if seen is not None:
            seen.update(session_id=session_id, harness=harness, env=env)
        times = {tick.NOTICE_PURPOSE: notice, tick.QUEUE_STOP_PURPOSE: stop}
        return SimpleNamespace(purpose=lambda name: SimpleNamespace(fired_at=times[name]))

    real_load = tick.modules.load

    def load(name, **kw):
        if name == "usage" and kw.get("interface") == tick.MARK_USAGE_INTERFACE:
            if seen is not None:
                seen["usage_interface"] = kw["interface"]
            return SimpleNamespace(ok=ok, api=SimpleNamespace(fired_purposes=fired_purposes))
        return real_load(name, **kw)

    monkeypatch.setattr(tick.modules, "load", load)


def test_a_usage_verified_context_hand_off_uses_its_own_total_counter(
        usage, brief, tmp_path, monkeypatch):
    job = launched(usage, brief, tmp_path)
    path = tick.handoff_path(job, job.last_run)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("state: left\n\nContinue later.\n")
    conn = store.connect()
    try:
        row = store.get(conn, job.request_id)
        started = store.parse_time(row.created_at)
        fired_at = started.timestamp() + 0.5
        ended_at = store.stamp(started + timedelta(seconds=1))
        fired_usage(monkeypatch, notice=fired_at)
        new = tick.settle(
            conn, job, row,
            {"status": 0, "signal": None, "at": ended_at}, room_api=usage)
    finally:
        conn.close()
    run = new.runs[-1]
    assert (new.state, new.reason) == ("continuing", "left")
    assert run["wrap_asked"] is True
    assert run["context_handoff"] == {"notice_at": fired_at}


def test_fired_marks_are_read_under_the_launch_rows_env(
        usage, brief, tmp_path, monkeypatch):
    job = launched(usage, brief, tmp_path)
    conn = store.connect()
    try:
        row = store.get(conn, job.request_id)
    finally:
        conn.close()
    row = dataclasses.replace(
        row, env_json=json.dumps({"MOXI_USAGE_STATE_HOME": str(tmp_path / "usage")}))
    started_at = store.parse_time(row.created_at).timestamp()
    end = {"at": store.stamp(datetime.fromtimestamp(
        started_at + 2, tz=timezone.utc))}
    seen = {}
    fired_usage(monkeypatch, notice=started_at + 1, stop=started_at + 1.5, seen=seen)
    assert tick.marks_fired(row, end) == tick.MarksFired(started_at + 1, started_at + 1.5)
    assert seen == {"usage_interface": 9, "session_id": row.session_id,
                    "harness": row.harness, "env": api.launch_env(row)}


@pytest.mark.parametrize(("case", "notice_s", "stop_s", "usage_ok", "expected"), [
    ("before-run", -1.0, -1.0, True, (None, None)),
    ("after-run", 3.0, 3.0, True, (None, None)),
    ("neither-fired", None, None, True, (None, None)),
    ("notice-only", 1.0, None, True, (1.0, None)),
    ("stop-only", None, 1.0, True, (None, 1.0)),
    ("both", 0.5, 1.0, True, (0.5, 1.0)),
    ("usage-before-interface-9", 1.0, 1.0, False, (None, None)),
])
def test_fired_marks_count_only_in_run_evidence(
        usage, brief, tmp_path, monkeypatch, case, notice_s, stop_s, usage_ok, expected):
    job = launched(usage, brief, tmp_path)
    conn = store.connect()
    try:
        row = store.get(conn, job.request_id)
    finally:
        conn.close()
    started_at = store.parse_time(row.created_at).timestamp()
    end = {"at": store.stamp(datetime.fromtimestamp(
        started_at + 2, tz=timezone.utc))}
    fired_usage(monkeypatch, ok=usage_ok,
                notice=None if notice_s is None else started_at + notice_s,
                stop=None if stop_s is None else started_at + stop_s)
    fired = tick.marks_fired(row, end)
    assert (fired.notice, fired.stop) == tuple(
        None if at is None else started_at + at for at in expected), case


def test_context_hand_offs_are_counted_across_other_outcomes():
    runs = [
        {"context_handoff": {"fired_at": 1.0}},
        {"end": {"outcome": "cut-off"}},
        {"context_handoff": {"fired_at": 2.0}},
    ]
    assert tick._context_handoffs(runs) == 2


@pytest.mark.parametrize("configured", [1, 3, 5])
def test_context_hand_off_ends_the_job_at_its_configured_total(
        usage, brief, tmp_path, monkeypatch, configured):
    monkeypatch.setattr(tick, "_settings", lambda: {
        "queue.enabled": True, "queue.context_handoffs": configured,
    })
    job = launched(usage, brief, tmp_path)
    previous = [
        {"n": n, "request_id": f"old-{n}",
         "context_handoff": {"fired_at": float(n)},
         "end": {"outcome": "left"}}
        for n in range(1, configured)
    ]
    current = {**job.last_run, "n": configured}
    conn = store.connect()
    try:
        queue_store.update(conn, job.seq, runs=[*previous, current])
    finally:
        conn.close()
    job = find("j")
    path = tick.handoff_path(job, job.last_run)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("state: left\n")
    conn = store.connect()
    try:
        row = store.get(conn, job.request_id)
        started = store.parse_time(row.created_at)
        fired_at = started.timestamp() + 0.5
        ended_at = store.stamp(started + timedelta(seconds=1))
        fired_usage(monkeypatch, notice=fired_at)
        new = tick.settle(
            conn, job, row,
            {"status": 0, "signal": None, "at": ended_at}, room_api=usage)
    finally:
        conn.close()
    assert (new.state, new.reason) == ("failed", "context-handoff-loop")
    assert tick._context_handoffs(new.runs) == configured


@pytest.mark.parametrize(("state", "expected"), [
    ("blocked: no token", ("failed", "blocked")),
    ("done", ("done", None)),
])
def test_wall_clock_reads_blocked_and_done_before_continuing(
        usage, brief, tmp_path, state, expected):
    job = launched(usage, brief, tmp_path)
    path = tick.handoff_path(job, job.last_run)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"state: {state}\n")
    conn = store.connect()
    try:
        row = store.get(conn, job.request_id)
        end = {"status": None, "signal": 15, "cause": waiter.WALL_CLOCK,
               "bound_s": 60, "by": "waiter", "at": store.now()}
        new = tick.settle(conn, job, row, end, room_api=usage)
    finally:
        conn.close()
    assert (new.state, new.reason) == expected


def test_a_wall_clock_cut_off_stays_a_cut_off_when_the_context_notice_fired(
        usage, brief, tmp_path, monkeypatch):
    job = launched(usage, brief, tmp_path)
    path = tick.handoff_path(job, job.last_run)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("state: left\n")
    monkeypatch.setattr(tick, "marks_fired", lambda *a, **kw: tick.MarksFired(1.0, 2.0))
    conn = store.connect()
    try:
        row = store.get(conn, job.request_id)
        end = {"status": None, "signal": 15, "cause": waiter.WALL_CLOCK,
               "bound_s": 60, "by": "waiter", "at": store.now()}
        new = tick.settle(conn, job, row, end, room_api=usage)
    finally:
        conn.close()
    assert (new.state, new.reason) == ("continuing", "cut-off (wall-clock)")
    assert new.runs[-1]["end"]["outcome"] == "cut-off"
    assert "context_handoff" not in new.runs[-1]


def test_an_unidentified_non_zero_end_at_the_limit_is_a_cut_off(
        usage, brief, tmp_path):
    job = launched(usage, brief, tmp_path)
    usage.at_limit = {HARNESS_A}
    end_row(job.request_id, 1)
    run_tick(usage, launcher=Launcher())
    job = find("j")
    assert job.runs[0]["end"]["outcome"] == "cut-off"


def test_a_cross_plan_run_ending_at_the_plan_limit_is_a_cut_off(brief, tmp_path):
    class PlanUsage(Usage):
        def __init__(self) -> None:
            super().__init__()
            self.windows_asked: list[str] = []

        def windows(self, harness):
            self.windows_asked.append(harness)
            return super().windows(harness)

    usage = PlanUsage()
    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(
        '[rotation.open]\nharness = "opencode"\n'
        '[rotation.open.limit]\nplan = "codex"\n'
        'marks = [{ window = "5h", percent = 90 }]\n')
    add(brief, tmp_path, "--id", "j")
    launcher = Launcher()
    run_tick(usage, launcher)
    job = find("j")
    assert job.state == "running", (job.state, job.reason)
    usage.windows_asked.clear()
    usage.asked_accounts.clear()
    usage.at_limit = {"codex"}
    end_row(job.request_id, 1)
    run_tick(usage, launcher)
    job = find("j")
    assert job.runs[0]["end"]["outcome"] == "cut-off"
    assert usage.windows_asked == ["codex"]
    assert usage.asked_accounts and set(usage.asked_accounts) == {None}


def test_a_rate_limited_brief_retries_after_backoff_then_completes(
        usage, brief, tmp_path):
    write_rotation(("c1", HARNESS_B, 1))
    add(brief, tmp_path, "--id", "j", "--harness", HARNESS_B, "--notify", "lead")
    add(brief, tmp_path, "--id", "k", "--harness", HARNESS_B)
    launcher = Launcher(argv=("moxi", "comms", "codex", "--headless"))
    start = datetime.now(timezone.utc)
    run_tick(usage, launcher, at=start)
    job = find("j")
    write_brief_result(job.request_id, "error", "429 Too Many Requests")
    handoff = tick.handoff_path(job, job.last_run)
    handoff.write_text("state: left\n\nstale work from the failed attempt\n")
    end_row(job.request_id, 0)
    run_tick(usage, launcher, at=start)
    job = find("j")
    assert job.state == "waiting" and job.reason.startswith("backoff c1 until ")
    assert len(job.runs) == 1 and find("k").state == "waiting"
    run_tick(usage, launcher, at=start + timedelta(seconds=59))
    assert len(find("j").runs) == 1
    run_tick(usage, launcher, at=start + timedelta(seconds=60))
    job = find("j")
    assert job.state == "running" and len(job.runs) == 2
    assert "handoff" not in launcher.requests[-1].typed, "a retry starts its brief afresh"
    write_brief_result(job.request_id, "answer")
    end_row(job.request_id, 0)
    run_tick(usage, launcher, at=start + timedelta(seconds=61))
    assert find("j").state == "done"
    assert find("k").state == "running", "the completed brief reset the lane backoff"
    conn = store.connect()
    try:
        retries = [e for e in queue_store.events(conn, job.seq) if e.kind == "retry"]
    finally:
        conn.close()
    assert [(e.detail["attempt"], e.detail["delay_s"], e.detail["error"])
            for e in retries] == [(1, 60, "429 Too Many Requests")]


def test_six_rate_limited_attempts_fail_and_hold_the_lane_at_the_cap(
        usage, brief, tmp_path, monkeypatch):
    # With re-queueing off: test_requeue.py has it on.
    monkeypatch.setattr(tick, "_settings",
                        lambda: {"queue.enabled": True, "queue.requeue_max": 0})
    write_rotation(("c1", HARNESS_B, 1))
    add(brief, tmp_path, "--id", "j", "--harness", HARNESS_B, "--notify", "lead")
    add(brief, tmp_path, "--id", "k", "--harness", HARNESS_B)
    launcher = Launcher(argv=("moxi", "comms", "codex", "--headless"))
    now = datetime.now(timezone.utc)
    run_tick(usage, launcher, at=now)
    delays = [60, 120, 240, 480, 900]
    for attempt in range(1, 7):
        job = find("j")
        error = f"HTTP 429 Too Many Requests, attempt {attempt}"
        write_brief_result(job.request_id, "error", error)
        end_row(job.request_id, 0)
        comms = Comms()
        run_tick(usage, launcher, comms=comms, at=now)
        job = find("j")
        if attempt == 6:
            assert (job.state, job.reason) == ("failed", "brief-failed")
            assert error in comms.sent[0][2]
            assert find("k").state == "waiting"
            break
        assert job.state == "waiting"
        now += timedelta(seconds=delays[attempt - 1])
        run_tick(usage, launcher, at=now)
        assert find("j").state == "running"
    conn = store.connect()
    try:
        retries = [e for e in queue_store.events(conn, job.seq) if e.kind == "retry"]
        backoffs = [e for e in queue_store.events(conn, job.seq)
                    if e.kind == "lane-backoff"]
        until = tick.lane_backoff(conn, "c1", at=now)
    finally:
        conn.close()
    assert [e.detail["delay_s"] for e in retries] == delays
    assert [e.detail["delay_s"] for e in backoffs] == [*delays, 900]
    assert until == now + timedelta(seconds=900)
    run_tick(usage, launcher, at=now + timedelta(seconds=899))
    assert find("k").state == "waiting"
    run_tick(usage, launcher, at=now + timedelta(seconds=900))
    assert find("k").state == "running"


def test_a_later_turn_error_from_the_adapter_settles_failed(
        usage, brief, tmp_path):
    job = launched(usage, brief, tmp_path)
    write_later_result(job.request_id, "error", "the tool server crashed")
    end_row(job.request_id, 0)
    run_tick(usage)
    job = find("j")
    assert (job.state, job.reason, job.runs[0]["end"]["error"]) == (
        "failed", "turn-failed", "the tool server crashed")


@pytest.mark.parametrize("handoff_state", ["done", "left"])
def test_a_plain_harness_error_takes_precedence_over_its_hand_off(
        usage, brief, tmp_path, handoff_state):
    job = launched(usage, brief, tmp_path)
    tick.handoff_path(job, job.last_run).write_text(f"state: {handoff_state}\n")
    write_run_log(job.request_id, "API Error: 529 overloaded\n")
    end_row(job.request_id, 1)
    now = datetime.now(timezone.utc)
    run_tick(usage, at=now)
    job = find("j")
    assert (job.state, job.reason, job.runs[0]["end"]["outcome"]) == (
        "waiting", "backoff a1 until " + store.stamp(now + timedelta(seconds=60)),
        "rate-limited")


def test_an_ordinary_nonzero_exit_takes_precedence_over_a_left_hand_off(
        usage, brief, tmp_path):
    job = launched(usage, brief, tmp_path)
    tick.handoff_path(job, job.last_run).write_text("state: left\n")
    write_run_log(job.request_id, "")
    end_row(job.request_id, 1)
    run_tick(usage)
    job = find("j")
    assert (job.state, job.reason, job.runs[0]["end"]["outcome"]) == (
        "failed", "exit 1", "exit 1")


def test_a_wrapped_host_stopped_before_its_brief_fails(usage, brief, tmp_path):
    write_rotation(("c1", HARNESS_B, 1))
    add(brief, tmp_path, "--id", "j", "--harness", HARNESS_B, "--notify", "lead")
    launcher = Launcher(argv=("moxi", "comms", "codex", "--headless"))
    run_tick(usage, launcher)
    job = find("j")
    end_row(job.request_id, 0)
    comms = Comms()
    run_tick(usage, launcher, comms=comms)
    assert (find("j").state, find("j").reason) == ("failed", "brief-failed")
    assert "host stopped before its first turn completed" in comms.sent[0][2]


def test_a_later_turn_error_fails_after_the_brief_completed(usage, brief, tmp_path):
    write_rotation(("c1", HARNESS_B, 1))
    add(brief, tmp_path, "--id", "j", "--harness", HARNESS_B, "--notify", "lead")
    launcher = Launcher(argv=("moxi", "comms", "codex", "--headless"))
    run_tick(usage, launcher)
    job = find("j")
    write_later_result(job.request_id, "error", "the tool server crashed")
    end_row(job.request_id, 0)
    comms = Comms()
    run_tick(usage, launcher, comms=comms)
    assert (find("j").state, find("j").reason) == ("failed", "turn-failed")
    assert "turn-failed: the tool server crashed" in comms.sent[0][2]


def test_server_overloaded_after_the_brief_retries_from_sixty_seconds(
        usage, brief, tmp_path):
    write_rotation(("c1", HARNESS_B, 1))
    add(brief, tmp_path, "--id", "j", "--harness", HARNESS_B)
    launcher = Launcher(argv=("moxi", "comms", "codex", "--headless"))
    now = datetime.now(timezone.utc)
    run_tick(usage, launcher, at=now)
    job = find("j")
    write_later_result(job.request_id, "error", "server_overloaded: model is at capacity")
    end_row(job.request_id, 0)
    run_tick(usage, launcher, at=now)
    job = find("j")
    conn = store.connect()
    try:
        [retry] = [event for event in queue_store.events(conn, job.seq)
                   if event.kind == "retry"]
    finally:
        conn.close()
    assert job.state == "waiting" and retry.detail["delay_s"] == 60


def test_a_run_lost_once_continues_and_twice_fails(usage, brief, tmp_path, monkeypatch):
    # With re-queueing off: test_requeue.py has it on.
    monkeypatch.setattr(tick, "_settings",
                        lambda: {"queue.enabled": True, "queue.requeue_max": 0})
    job = launched(usage, brief, tmp_path)
    end_row(job.request_id, lost=True)
    launcher = Launcher()
    run_tick(usage, launcher)
    job = find("j")
    assert job.runs[0]["end"]["outcome"] == "lost"
    assert (job.state, len(job.runs)) == ("running", 2)
    assert launcher.requests[0].declaration is None
    end_row(job.request_id, lost=True)
    run_tick(usage, launcher)
    job = find("j")
    assert (job.state, job.reason) == ("failed", "lost")


def test_a_run_ended_by_hand_is_removed(usage, brief, tmp_path):
    job = launched(usage, brief, tmp_path)
    conn = store.connect()
    try:
        runs = [dict(r) for r in job.runs]
        runs[-1]["ended_by_hand"] = True
        queue_store.update(conn, job.seq, runs=runs)
    finally:
        conn.close()
    end_row(job.request_id, -15)
    run_tick(usage)
    assert find("j").state == "removed"


def git(repo_dir, *args):
    subprocess.run(["git", "-C", str(repo_dir), *args], check=True, capture_output=True,
                   env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
                        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"})


def test_a_run_that_leaves_its_branch_fails_off_branch(usage, brief, tmp_path):
    write_rotation(("a1", HARNESS_A, 1))
    repo = tmp_path / "work" / "j"
    repo.mkdir(parents=True)
    git(repo, "init", "-q", "-b", "main")
    git(repo, "commit", "-q", "--allow-empty", "-m", "one")
    add(brief, tmp_path, "--id", "j")
    run_tick(usage)
    job = find("j")
    assert job.runs[0]["branch"] == "main" and job.runs[0]["head"]
    git(repo, "checkout", "-q", "-b", "elsewhere")
    end_row(job.request_id, 0)
    run_tick(usage)
    job = find("j")
    assert (job.state, job.reason) == ("failed", "off-branch")


def head_of(repo_dir) -> str:
    return subprocess.run(["git", "-C", str(repo_dir), "rev-parse", "HEAD"], check=True,
                          capture_output=True, text=True).stdout.strip()


def commit_empty(repo_dir, message: str) -> str:
    git(repo_dir, "commit", "-q", "--allow-empty", "-m", message)
    return head_of(repo_dir)


def began_in_git(usage, brief, tmp_path) -> tuple[Path, str]:
    """Job `j` running in a repository that held `zero` and `one` when it began: the
    repository and `one`'s id."""
    write_rotation(("a1", HARNESS_A, 1))
    repo = tmp_path / "work" / "j"
    repo.mkdir(parents=True)
    git(repo, "init", "-q", "-b", "main")
    commit_empty(repo, "zero")
    one = commit_empty(repo, "one")
    add(brief, tmp_path, "--id", "j", "--notify", "lead")
    run_tick(usage)
    return repo, one


def second_run(usage) -> queue_store.Job:
    """End `j`'s run lost, so the same tick launches its second."""
    end_row(find("j").request_id, lost=True)
    run_tick(usage)
    job = find("j")
    assert (job.state, len(job.runs)) == ("running", 2)
    return job


@pytest.mark.parametrize("rewrite", ["amend", "squash"])
def test_a_job_that_rewrites_its_own_commits_in_a_later_run_settles_on_its_end(
        usage, brief, tmp_path, rewrite):
    repo, _ = began_in_git(usage, brief, tmp_path)
    started_at = commit_empty(repo, "two")
    if rewrite == "squash":
        started_at = commit_empty(repo, "three")
    job = second_run(usage)
    assert job.runs[1]["head"] == started_at
    if rewrite == "amend":
        git(repo, "commit", "-q", "--allow-empty", "--amend", "-m", "two, again")
    else:
        git(repo, "reset", "-q", "--soft", "HEAD~2")
        commit_empty(repo, "two and three")
    end_row(job.request_id, 0)
    comms = Comms()
    run_tick(usage, comms=comms)
    job = find("j")
    assert (job.state, job.reason) == ("done", None)
    assert job.runs[1]["rewrote"] is True and "rewrote" not in job.runs[0]
    assert tick.job_commits(job.runs) == [head_of(repo)]
    assert not any("where one is expected" in text for _, _, text in comms.sent)


@pytest.mark.parametrize("when", ["first-run", "later-run"])
def test_a_job_that_loses_a_commit_from_before_it_began_fails_off_branch(
        usage, brief, tmp_path, when):
    repo, one = began_in_git(usage, brief, tmp_path)
    if when == "first-run":
        git(repo, "commit", "-q", "--allow-empty", "--amend", "-m", "one, again")
    else:
        commit_empty(repo, "two")
        second_run(usage)
        git(repo, "reset", "-q", "--hard", "HEAD~2")
        commit_empty(repo, "instead")
    end_row(find("j").request_id, 0)
    comms = Comms()
    run_tick(usage, comms=comms)
    job = find("j")
    assert (job.state, job.reason) == ("failed", "off-branch")
    assert any(f"main's history lost {one[:12]}, the HEAD the job began on" in text
               for _, _, text in comms.sent)


def test_a_run_on_a_branch_someone_rewrote_before_it_lost_nothing(usage, brief, tmp_path):
    repo, one = began_in_git(usage, brief, tmp_path)
    git(repo, "commit", "-q", "--allow-empty", "--amend", "-m", "one, by someone else")
    run = {"branch": "main", "head": head_of(repo), "cwd": str(repo)}
    two = commit_empty(repo, "two")
    assert tick.off_branch(run, one) is None
    assert tick.run_commits(run, one) == {"end_head": two, "commits": [two]}
    git(repo, "reset", "-q", "--hard", "HEAD~2")
    commit_empty(repo, "instead")
    assert f"lost {one[:12]}" in tick.off_branch(run, one)


@pytest.mark.parametrize(("case", "said"), [
    ("branch", "its folder moved from main to elsewhere"),
    ("no-git", "its folder is no longer in a git repository"),
])
def test_a_later_run_that_leaves_its_branch_or_repository_fails_off_branch(
        usage, brief, tmp_path, case, said):
    repo, _ = began_in_git(usage, brief, tmp_path)
    commit_empty(repo, "two")
    job = second_run(usage)
    if case == "branch":
        git(repo, "checkout", "-q", "-b", "elsewhere")
    else:
        (repo / ".git").rename(tmp_path / "moved.git")
    end_row(job.request_id, 0)
    comms = Comms()
    run_tick(usage, comms=comms)
    job = find("j")
    assert (job.state, job.reason) == ("failed", "off-branch")
    assert any(f"failed (off-branch: {said})" in text for _, _, text in comms.sent)


def test_an_again_copy_that_amends_its_source_jobs_commit_fails_off_branch(
        usage, brief, tmp_path):
    repo, _ = began_in_git(usage, brief, tmp_path)
    two = commit_empty(repo, "two")
    end_row(find("j").request_id, 0)
    run_tick(usage)
    assert find("j").state == "done"
    copied = queue.add(queue.Asked(again="j", caller_cwd=str(tmp_path)))
    copy_id = copied.data["job"]["job_id"]
    run_tick(usage)
    assert find(copy_id).runs[0]["head"] == two
    git(repo, "commit", "-q", "--allow-empty", "--amend", "-m", "two, again")
    end_row(find(copy_id).request_id, 0)
    run_tick(usage)
    assert (find(copy_id).state, find(copy_id).reason) == ("failed", "off-branch")


def test_a_run_that_commits_on_its_branch_is_done(usage, brief, tmp_path):
    write_rotation(("a1", HARNESS_A, 1))
    repo = tmp_path / "work" / "j"
    repo.mkdir(parents=True)
    git(repo, "init", "-q", "-b", "main")
    git(repo, "commit", "-q", "--allow-empty", "-m", "one")
    add(brief, tmp_path, "--id", "j")
    run_tick(usage)
    git(repo, "commit", "-q", "--allow-empty", "-m", "two")
    end_row(find("j").request_id, 0)
    run_tick(usage)
    assert find("j").state == "done"


def test_a_failure_tells_the_chains_held_behind_it(usage, brief, tmp_path):
    write_rotation(("a1", HARNESS_A, 1))
    add(brief, tmp_path, "--id", "j", "--notify", "lead")
    add(brief, tmp_path, "--id", "k", "--after", "j", "--notify", "other")
    run_tick(usage)
    end_row(find("j").request_id, 2)
    comms = Comms()
    run_tick(usage, comms=comms)
    told = {to[0]: text for _, to, text in comms.sent if ": j failed (" in text}
    assert set(told) == {"lead", "other"}
    assert "Held behind it: 1 job(s), first k." in told["lead"]
    assert find("k").reason == "after-failed j"


def test_a_waiter_settles_its_own_job_under_the_lock(usage, brief, tmp_path):
    job = launched(usage, brief, tmp_path)
    end_row(job.request_id, 0)
    conn = store.connect()
    try:
        new = tick.on_run_end(conn, job.request_id, {"status": 0, "signal": None},
                              lock=tick.lock_path(), room_api=usage, teller=None)
        again = tick.on_run_end(conn, job.request_id, {"status": 0, "signal": None},
                                lock=tick.lock_path(), room_api=usage, teller=None)
        with held_lock():
            held = tick.on_run_end(conn, "no-such", {}, lock=tick.lock_path(),
                                   wait_s=0)
    finally:
        conn.close()
    assert new.state == "done" and again is None and held is None


@pytest.mark.parametrize("answers, outcome", [(True, "done"), (False, "lost")])
def test_a_slot_runs_waiter_writes_its_end_only_while_its_server_answers(
        usage, brief, tmp_path, monkeypatch, answers, outcome):
    """A live waiter that sees the session gone while the slot's server answers writes
    the run's one end, slot and no status: done. With the server gone too (a crash, a
    restart) it writes nothing, and the run, gone unseen, reads lost."""
    monkeypatch.setattr(tick, "start_slot_waiter", lambda request_id, **kw: None)
    monkeypatch.setattr(tick, "slot_server_answers", lambda row: answers)
    job = launched(usage, brief, tmp_path, "--target", "slot")
    end_row(job.request_id, lost=True)
    settled = []
    code = tick.follow_slot(job.request_id, db=str(store.path()), poll_s=0.05,
                            after=lambda conn, rid, end: settled.append(end))
    assert code == codes.OK
    conn = store.connect()
    try:
        ended = [e.detail for e in store.events(conn, job.request_id) if e.kind == "ended"]
    finally:
        conn.close()
    if answers:
        assert [(e["slot"], e["status"]) for e in ended] == [(True, None)]
        assert settled == ended
    else:
        assert ended == [] and settled == []
    conn = store.connect()
    try:  # the waiter, this test's process, has exited
        store.add_values(conn, job.request_id, **{waiter.WAITER: {"pid": 0}})
    finally:
        conn.close()
    run_tick(usage, Launcher())
    assert find("j").runs[0]["end"]["outcome"] == outcome


def test_the_tick_records_a_slot_waiter_as_it_spawns_it(tmp_path, monkeypatch):
    sleeping = sleeper()
    try:
        monkeypatch.setattr(targets, "_spawn", lambda argv, **kw: sleeping.pid)
        conn = store.connect()
        try:
            store.insert(conn, request_id="r-slot", by="queue", harness=HARNESS_B,
                         target="slot", cwd=str(tmp_path), values={}, argv=["x"], env={},
                         posture="go")
            tick.start_slot_waiter("r-slot", conn=conn)
            row = store.get(conn, "r-slot")
        finally:
            conn.close()
        assert row.values[waiter.WAITER]["pid"] == sleeping.pid
        assert tick.waiter_alive(row)
    finally:
        sleeping.kill()
        sleeping.wait(timeout=30)


# -- stalls -------------------------------------------------------------------------------


def test_a_stall_is_told_once_per_cause_whatever_usage_says(usage, brief, tmp_path):
    write_rotation(("a1", HARNESS_A, 1))
    usage.full = {HARNESS_A}
    add(brief, tmp_path, "--id", "j", "--notify", "lead")
    start = datetime.now(timezone.utc)
    comms = Comms()
    run_tick(usage, comms=comms, at=start)
    assert comms.sent == []
    usage.why[HARNESS_A] = "5h at 95%"
    run_tick(usage, comms=comms, at=start + timedelta(minutes=61))
    usage.why[HARNESS_A] = "5h at 97%"
    run_tick(usage, comms=comms, at=start + timedelta(minutes=62))
    assert [t for _, _, t in comms.sent] == [
        "queue: j: 1 job(s) wait on a1: 5h at 95% (room expected 14:20), and the queue "
        "starts the job by itself then."]


def test_a_stall_on_busy_run_slots_says_so_and_not_full():
    """`full` is the lane's run slots, never an account: the notice says which, and a
    no-room answer with no time promises no start."""
    assert tick._stall_words("full a1") == "a1: all of a1's run slots are busy"
    assert tick._stall_words("no-room a1: 5h at 95%") == "a1: 5h at 95%"
    assert tick._stall_words("no-room a1: 5h at 95% (room expected 14:20)") == (
        "a1: 5h at 95% (room expected 14:20), and the queue starts the job by itself then")
    assert tick._stall_words("row-refused a1: model") == "a1: row-refused: model"


def test_a_job_held_by_an_entry_is_stall_told_with_the_jobs_behind_it(usage, brief,
                                                                       tmp_path):
    """A hold no entry can lift is a stall like no room; the count is the job and the
    jobs held behind it."""
    write_rotation(("a1", HARNESS_A, 1))
    add(brief, tmp_path, "--id", "j", "--harness", HARNESS_A, "--notify", "lead")
    add(brief, tmp_path, "--id", "k", "--after", "j", "--notify", "lead")
    write_rotation(("b1", HARNESS_B, 1))
    start = datetime.now(timezone.utc)
    comms = Comms()
    run_tick(usage, comms=comms, at=start)
    run_tick(usage, comms=comms, at=start + timedelta(minutes=61))
    assert [t for _, _, t in comms.sent if "wait on" in t] == [
        f"queue: j: 2 job(s) wait on {HARNESS_A}: harness-not-in-rotation."]


def test_a_job_no_entry_takes_is_told_within_ten_minutes_then_hourly(usage, brief,
                                                                    tmp_path):
    """An entry taken out of rotation after the job was added: the job is told on its own
    clock, naming the entry out of rotation, and never also as a stall."""
    write_rotation(("a1", HARNESS_A, 1), ("a2", HARNESS_A, 1))
    rotation.save("a1", {"accepts": ["check"]})
    add(brief, tmp_path, "--id", "j", "--harness", HARNESS_A, "--notify", "lead")
    add(brief, tmp_path, "--id", "k", "--after", "j", "--notify", "lead")
    rotation.save("a2", {"in_rotation": False})
    start = datetime.now(timezone.utc)
    comms = Comms()

    def told_at(minutes):
        run_tick(usage, comms=comms, at=start + timedelta(minutes=minutes))
        return [(to, t) for _, to, t in comms.sent
                if t.startswith("queue: j:") and ("waits on" in t or "wait on" in t)]

    assert told_at(0) == []
    assert find("j").reason == "no-entry-accepts build"
    assert told_at(tick.NO_ENTRY_FIRST_MINUTES - 1) == []
    text = (f"queue: j: j waits on no-entry-accepts build: no entry in rotation can take "
            f"work build on harness {HARNESS_A}; out of rotation, a2 ({HARNESS_A}) would "
            "take it. Held behind it: 1 job(s), first k.")
    assert told_at(tick.NO_ENTRY_FIRST_MINUTES) == [(["lead"], text)]
    assert tick.NO_ENTRY_FIRST_MINUTES <= 10
    # k waits on j too, and could not run after it either: it is told on its own.
    assert [t for _, _, t in comms.sent if t.startswith("queue: k: k waits on after j; "
                                                         "no-entry-accepts build")]
    for minutes in (30, 61, tick.NO_ENTRY_FIRST_MINUTES + 59):
        assert len(told_at(minutes)) == 1
    assert told_at(tick.NO_ENTRY_FIRST_MINUTES + 60) == [(["lead"], text)] * 2
    assert len(told_at(tick.NO_ENTRY_FIRST_MINUTES + 119)) == 2
    assert len(told_at(tick.NO_ENTRY_FIRST_MINUTES + 120)) == 3
    rotation.save("a1", {"accepts": ["build"]})
    run_tick(usage, comms=comms, at=start + timedelta(minutes=130))
    assert find("j").state == "running"
    assert "no_entry_since" not in find("j").settings


def test_a_job_whose_hold_lifts_stops_its_no_entry_clock(usage, brief, tmp_path):
    write_rotation(("a1", HARNESS_A, 1))
    add(brief, tmp_path, "--id", "j", "--notify", "lead")
    rotation.save("a1", {"accepts": ["check"]})
    start = datetime.now(timezone.utc)
    comms = Comms()
    run_tick(usage, comms=comms, at=start)
    assert find("j").settings["no_entry_since"]
    usage.full.add(HARNESS_A)
    rotation.save("a1", {"accepts": ["build"]})
    run_tick(usage, comms=comms, at=start + timedelta(minutes=1))
    assert find("j").reason.startswith("no-room a1")
    assert "no_entry_since" not in find("j").settings
    rotation.save("a1", {"accepts": ["check"]})
    run_tick(usage, comms=comms, at=start + timedelta(minutes=2))
    run_tick(usage, comms=comms, at=start + timedelta(minutes=6))
    assert [t for _, _, t in comms.sent if "waits on" in t] == []
    run_tick(usage, comms=comms, at=start + timedelta(minutes=7))
    assert [t for _, _, t in comms.sent if "waits on" in t] == [
        "queue: j: j waits on no-entry-accepts build: no entry in rotation can take work "
        "build on any harness; no entry out of rotation takes it either. Held behind it: "
        "0 job(s)."]


def test_a_job_held_by_its_chain_by_hand_or_by_a_busy_place_is_no_stall(
        usage, brief, tmp_path):
    write_rotation(("a1", HARNESS_A, 1))
    add(brief, tmp_path, "--id", "j", "--after", "never", "--notify", "lead")
    add(brief, tmp_path, "--id", "first", "--notify", "lead")
    add(brief, tmp_path, "--id", "next", "--after", "first", "--notify", "lead")
    add(brief, tmp_path, "--id", "mine", "--notify", "lead")
    queue.hold("mine")
    shared_dir = tmp_path / "shared"
    shared_dir.mkdir()
    for job_id in ("one", "two"):
        queue.add(queue.Asked(brief_file=str(brief), cwd=str(shared_dir), job_id=job_id,
                              one_per=queue.ONE_PER[1], caller_cwd=str(tmp_path),
                              notify="lead"))
    write_rotation(("a1", HARNESS_A, 3))
    start = datetime.now(timezone.utc)
    comms = Comms()
    run_tick(usage, comms=comms, at=start)
    assert find("two").reason == "folder-busy one"
    for minutes in (61, 1500):
        run_tick(usage, comms=comms, at=start + timedelta(minutes=minutes))
    assert [t for _, _, t in comms.sent if "wait on" in t and "job(s)" in t] == []


def test_a_manual_hold_tells_immediately_and_reminds_once_until_release(
        usage, brief, tmp_path):
    write_rotation(("a1", HARNESS_A, 1))
    add(brief, tmp_path, "--id", "j", "--notify", "lead")
    teller = Teller()
    teller.owner = "owner"
    queue.hold("j", reason="waiting on review", teller=teller)
    # the hold needs nothing: kept, sent to no one; its reminder needs the tender
    assert teller.sent == []
    assert notice_texts(find("j").seq) == ["queue: j: j held by hand: waiting on review."]
    conn = store.connect()
    try:
        held = queue_store.last_event(conn, find("j").seq, "held")
    finally:
        conn.close()
    start = store.parse_time(held.at)
    run_tick(usage, comms=teller, at=start + timedelta(minutes=61))
    run_tick(usage, comms=teller, at=start + timedelta(minutes=62))
    reminders = [(to, text) for _, to, text in teller.sent if "remains held" in text]
    assert reminders == [
        (["owner"], "queue: j: j remains held by hand after 60 minutes: waiting on review."),
    ]

    queue.release("j")
    queue.hold("j", reason="waiting again", teller=teller)
    assert sum("held by hand: waiting again" in text for _, _, text in teller.sent) == 0


def test_the_owner_is_primary_and_deduplicated_with_a_named_copy(
        usage, brief, tmp_path):
    job = launched(usage, brief, tmp_path)
    end_row(job.request_id, 3)
    teller = Teller()
    teller.owner = "lead"
    run_tick(usage, comms=teller)
    [notice] = [event for event in queue_store_events(job.seq)
                if event.kind == "notice"]
    assert [(to, text) for _, to, text in teller.sent] == [
        (["lead"], notice.detail["text"]),
    ]
    assert notice.told["resolved"] is True
    assert notice.told["owner"] == {"name": "lead", "state": "sent"}
    assert notice.told["copies"] == []
    assert "; owner lead sent" in queue_store.event_line(notice)


@pytest.mark.parametrize(("refused", "resolved"), [
    ("lead", True),
    ("owner", False),
])
def test_owner_delivery_controls_resolution_while_named_failures_stay_history(
        usage, brief, tmp_path, refused, resolved):
    job = launched(usage, brief, tmp_path)
    end_row(job.request_id, 3)
    teller = Teller()
    teller.owner = "owner"
    teller.refuse = {refused}
    run_tick(usage, comms=teller)
    [notice] = [event for event in queue_store_events(job.seq)
                if event.kind == "notice"]
    assert notice.told["state"] == "incomplete"
    assert notice.told["resolved"] is resolved


@pytest.mark.parametrize(("status", "owner", "told"), [
    (0, "owner", [["owner"]]),
    (3, "owner", [["owner"], ["lead"]]),
    (0, "", [["lead"]]),
])
def test_notify_on_failed_tells_a_done_end_to_the_owner_alone_while_one_is_set(
        usage, brief, tmp_path, status, owner, told):
    job = launched(usage, brief, tmp_path, "--notify-on", "failed")
    assert job.settings[queue.NOTIFY_ON] == "failed"
    end_row(job.request_id, status)
    teller = Teller()
    teller.owner = owner
    run_tick(usage, comms=teller)
    [notice] = [event for event in queue_store_events(job.seq) if event.kind == "notice"]
    assert notice.detail["to"] == ["lead"]
    assert notice.detail["needs"] == ("tender" if status == 0 else "lead")
    assert [to for _, to, _ in teller.sent] == told
    assert all(text == notice.detail["text"] for _, _, text in teller.sent)


def test_a_job_without_notify_on_tells_its_done_end_to_the_owner_and_its_name(
        usage, brief, tmp_path):
    job = launched(usage, brief, tmp_path)
    end_row(job.request_id, 0)
    teller = Teller()
    teller.owner = "owner"
    run_tick(usage, comms=teller)
    [notice] = [event for event in queue_store_events(job.seq) if event.kind == "notice"]
    assert notice.detail["needs"] == "lead"
    assert [to for _, to, _ in teller.sent] == [["owner"], ["lead"]]


@pytest.mark.parametrize("offered", [True, False])
def test_a_stall_tell_passes_its_heads_up_only_where_comms_takes_one(
        usage, brief, tmp_path, monkeypatch, offered):
    monkeypatch.setattr(tick, "heads_up_offered", lambda teller: offered)
    write_rotation(("a1", HARNESS_A, 1))
    usage.full = {HARNESS_A}
    add(brief, tmp_path, "--id", "j", "--notify", "lead")
    start = datetime.now(timezone.utc)
    comms = Comms()
    run_tick(usage, comms=comms, at=start)
    run_tick(usage, comms=comms, at=start + timedelta(minutes=61))
    [stall] = [event for event in queue_store_events(find("j").seq)
               if event.kind == "notice" and event.once_key.startswith("stall:")]
    assert stall.detail["heads_up"] == "queue job j waiting on no-room a1"
    [call] = comms.calls
    assert call["to"] == ["lead"]
    assert call["heads_up"] == (stall.detail["heads_up"] if offered else None)


def test_an_end_notice_carries_no_heads_up_even_where_comms_takes_one(
        usage, brief, tmp_path, monkeypatch):
    monkeypatch.setattr(tick, "heads_up_offered", lambda teller: True)
    job = launched(usage, brief, tmp_path)
    end_row(job.request_id, 3)
    teller = Teller()
    run_tick(usage, comms=teller)
    [call] = teller.calls
    assert call["heads_up"] is None


def test_a_teller_that_is_not_comms_at_its_heads_up_interface_takes_none():
    assert tick.heads_up_offered(None) is False
    assert tick.heads_up_offered(Teller()) is False


def test_the_cause_holds_codes_and_names_not_words():
    assert tick.cause(["no-room a1: 5h at 93% (room expected 14:20)", "full b1",
                       "row-refused c1: effort"]) == ["no-room a1", "full b1",
                                                      "row-refused c1"]


# -- queue tick and list ------------------------------------------------------------------


def test_queue_list_shows_entries_then_jobs(usage, brief, tmp_path, capsys):
    write_rotation(("a1", HARNESS_A, 1), ("b1", HARNESS_B, 1))
    usage.full = {HARNESS_B}
    add(brief, tmp_path, "--id", "j", "--harness", HARNESS_A)
    add(brief, tmp_path, "--id", "k", "--harness", HARNESS_B)
    run_tick(usage)
    assert cli.main(["queue", "list"]) == codes.OK
    out = capsys.readouterr().out
    assert "  a1  claude, in rotation, running 1 of 1, room" in out
    assert "  b1  codex, in rotation, running 0 of 1, no room: 5h at 93%, room " \
           "expected 14:20" in out
    assert "  j  on a1" in out and "  k  waiting, position 1 of 1, work build, " \
        "harness codex, project (none): no-room b1" in out
    assert cli.main(["queue", "list", "--json"]) == codes.OK
    data = json.loads(capsys.readouterr().out)
    assert [e["name"] for e in data["entries"]] == ["a1", "b1"]


def test_queue_list_shows_a_headless_codex_wrap_note(monkeypatch, capsys):
    from moxi_launcher import compose

    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text("""\
[project.codex-queue]
harness = "codex"
identity = "coder"

[rotation.codex]
harness = "codex"
preset = "project.codex-queue"

[rotation.codex.limit]
wrap_marks = [{ window = "5h", percent = 92 }]
""")
    monkeypatch.setattr(compose, "installed", lambda: frozenset({"comms", "turns"}))
    monkeypatch.setattr(compose, "host_script", lambda: "/host")

    assert cli.main(["queue", "list"]) == codes.OK
    assert "wrap_marks can't reach its runs: headless Codex runs as codex exec" in \
        capsys.readouterr().out


def test_queue_tick_by_hand_with_the_switch_off(capsys, monkeypatch):
    monkeypatch.setattr(tick, "_settings", lambda: {"queue.enabled": False})
    monkeypatch.setattr(tick, "teller_api", lambda: None)
    assert cli.main(["queue", "tick", "--json"]) == codes.OK
    data = json.loads(capsys.readouterr().out)
    assert (data["outcome"], data["enabled"]) == ("ticked", False)


# -- a real run under its real waiter -------------------------------------------------------


QUICK = """#!/bin/sh
exec {python} -c "print('done')"
"""


@pytest.mark.skipif(sys.platform == "win32", reason="the fake harness is a script run by "
                                                    "its #! line")
def test_a_queued_headless_run_is_settled_by_its_own_waiter(usage, brief, tmp_path,
                                                            monkeypatch):
    from moxi_dev.testing import wait_for

    monkeypatch.setattr(targets, "_under_waiter", REAL_UNDER_WAITER)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake = bin_dir / "claude"
    fake.write_text(QUICK.format(python=sys.executable))
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    write_rotation(("a1", HARNESS_A, 1), rules=False)
    add(brief, tmp_path, "--id", "j", "--harness", HARNESS_A)
    done = tick.tick(room_api=usage, teller=None)
    assert done.data["launched"][0]["job"] == "j"
    wait_for(lambda: find("j").state == "done", timeout=30)
    job = find("j")
    assert job.runs[0]["end"]["outcome"] == "done"
    assert [e.kind for e in queue_store_events(job.seq)][-1] in ("ended", "notice")


# -- telling ------------------------------------------------------------------------------


def test_each_notice_is_told_once_through_the_teller_keyed_by_its_event(usage, brief,
                                                                       tmp_path):
    job = launched(usage, brief, tmp_path)
    end_row(job.request_id, 3)
    teller = Teller()
    run_tick(usage, comms=teller)
    notices = [event for event in queue_store_events(job.seq) if event.kind == "notice"]
    assert len(teller.calls) == len(notices) == 1
    for call, notice in zip(teller.calls, notices, strict=True):
        assert call == {"module": "launcher",
                        "key": ("queue", str(notice.id), notice.at),
                        "split": True, "to_queue_owner": True,
                        "retry_reserved": True, "to": ["lead"], "heads_up": None}
        assert notice.told == {
            "key": ["queue", str(notice.id), notice.at], "state": "sent",
            "resolved": True,
            "owner": {"name": "", "state": "not-configured"},
            "copies": [{"name": "lead", "state": "sent"}]}
    assert teller.retried == [("launcher", ("queue",))]
    run_tick(usage, comms=teller)
    assert len(teller.calls) == 1 and len(teller.retried) == 2


def test_a_send_ended_without_a_post_is_logged_and_counts_as_told(usage, brief,
                                                                  tmp_path):
    job = launched(usage, brief, tmp_path)
    end_row(job.request_id, 3)
    teller = Teller()
    teller.refuse = {"lead"}
    run_tick(usage, comms=teller)
    events = queue_store_events(job.seq)
    refused = [event for event in events if event.kind == "notice-refused"]
    notices = [event for event in events if event.kind == "notice"]
    assert len(refused) == len(notices) == 1
    assert {event.detail["event"] for event in refused} == {
        event.id for event in notices}
    assert all(event.detail["to"] == ["lead"] and
               event.detail["state"] == "refused" and
               event.detail["code"] == "unknown-name" and
               event.detail["words"] == "no such name" for event in refused)
    assert all(event.told["state"] == "incomplete" for event in notices)
    run_tick(usage, comms=teller)
    assert len(teller.calls) == 1


def test_a_tell_that_raises_before_its_key_is_told_at_the_next_tick(usage, brief,
                                                                   tmp_path):
    job = launched(usage, brief, tmp_path)
    end_row(job.request_id, 3)
    teller = Teller()
    teller.raise_with = OSError("record not writable")
    run_tick(usage, comms=teller)
    notices = [event for event in queue_store_events(job.seq) if event.kind == "notice"]
    assert len(notices) == 1 and all(event.told is None for event in notices)
    teller.raise_with = None
    run_tick(usage, comms=teller)
    assert len(teller.calls) == 1 and [sent[1] for sent in teller.sent] == [["lead"]]


def test_a_name_the_teller_refuses_outright_stays_an_open_notice(usage, brief, tmp_path):
    job = launched(usage, brief, tmp_path)
    end_row(job.request_id, 3)
    teller = Teller()
    teller.raise_with = ValueError("bad name")
    run_tick(usage, comms=teller)
    events = queue_store_events(job.seq)
    assert [event.detail["words"] for event in events
            if event.kind == "notice-refused"] == ["bad name"]
    [notice] = [event for event in events if event.kind == "notice"]
    assert notice.told["state"] == "incomplete"
    assert notice.told["resolved"] is False


def test_without_a_teller_notices_are_kept_not_sent(usage, brief, tmp_path):
    job = launched(usage, brief, tmp_path)
    end_row(job.request_id, 3)
    run_tick(usage, comms=None)
    notices = [event for event in queue_store_events(job.seq) if event.kind == "notice"]
    assert len(notices) == 1
    assert all(event.told["state"] == "not-sent" for event in notices)
    assert "failed (exit 3)" in notices[0].detail["text"]
    teller = Teller()
    run_tick(usage, comms=teller)
    assert teller.calls == []


def test_the_teller_seam_loads_comms_teller_interface():
    assert tick.TELLER_INTERFACE == 5
    found = tick.teller_api()
    assert found is not None
    assert callable(found.tell) and callable(found.retry_told)


def test_one_bad_name_does_not_drop_the_notice_for_the_rest(usage, brief, tmp_path):
    write_rotation(("a1", HARNESS_A, 1))
    add(brief, tmp_path, "--id", "j", "--notify", "lead")
    add(brief, tmp_path, "--id", "k", "--after", "j", "--notify", "bad name")
    run_tick(usage)
    end_row(find("j").request_id, 2)

    class Picky(Teller):
        def tell(self, module_name, name, key, to, text, *, split, to_queue_owner,
                 retry_reserved, why_nobody):
            if "bad name" in to:
                raise ValueError("a name comms refuses")
            return super().tell(module_name, name, key, to, text, split=split,
                                to_queue_owner=to_queue_owner,
                                retry_reserved=retry_reserved, why_nobody=why_nobody)

    teller = Picky()
    run_tick(usage, comms=teller)
    assert [to for _, to, text in teller.sent if ": j failed (" in text] == [["lead"]]
    events = queue_store_events(find("j").seq)
    [refused] = [e for e in events if e.kind == "notice-refused"]
    assert refused.detail["to"] == ["bad name"]
    [notice] = [e for e in events
                if e.kind == "notice" and ": j failed (" in e.detail["text"]]
    assert notice.told["state"] == "incomplete"
    assert teller.calls[0]["key"][-1] == "lead"


def test_a_retried_name_of_a_notice_told_name_by_name_keeps_the_notice_whole(
        usage, brief, tmp_path):
    write_rotation(("a1", HARNESS_A, 1))
    add(brief, tmp_path, "--id", "j", "--notify", "lead")
    add(brief, tmp_path, "--id", "k", "--after", "j", "--notify", "other")
    add(brief, tmp_path, "--id", "m", "--after", "j", "--notify", "bad name")
    run_tick(usage)
    end_row(find("j").request_id, 2)

    class Picky(Teller):
        def tell(self, module_name, name, key, to, text, *, split, to_queue_owner,
                 retry_reserved, why_nobody):
            if "bad name" in to:
                raise ValueError("a name comms refuses")
            told = super().tell(module_name, name, key, to, text, split=split,
                                to_queue_owner=to_queue_owner,
                                retry_reserved=retry_reserved, why_nobody=why_nobody)
            if "lead" in to:
                return SimpleNamespace(key=key, state="trying", sends=[
                    SimpleNamespace(to=["lead"], state="trying", code="offline", why=None)])
            return told

    teller = Picky()
    run_tick(usage, comms=teller)
    [notice] = [e for e in queue_store_events(find("j").seq)
                if e.kind == "notice" and ": j failed (" in e.detail["text"]]
    assert notice.told["each"] is True and notice.told["state"] == "trying"
    whole = tuple(notice.told["key"])
    assert len(whole) == 3

    lead_key = (*whole, "lead")
    ended = SimpleNamespace(key=lead_key, state="incomplete", sends=[
        SimpleNamespace(to=["lead"], state="unsent", code="offline", why="past its bound")])
    teller.retry_told = lambda module_name, *, prefix: (ended,)
    teller.told_records = lambda module_name, *, key=None, prefix=None: (
        ended, SimpleNamespace(key=(*whole, "other"), state="sent", sends=[]))
    run_tick(usage, comms=teller)
    events = queue_store_events(find("j").seq)
    [notice] = [e for e in events
                if e.kind == "notice" and ": j failed (" in e.detail["text"]]
    assert notice.told["each"] is True and tuple(notice.told["key"]) == whole
    assert notice.told["state"] == "incomplete"
    assert {tuple(e.detail["to"]) for e in events if e.kind == "notice-refused"} >= {
        ("bad name",), ("lead",)}


def test_a_send_still_trying_is_read_again_from_the_teller(usage, brief, tmp_path):
    job = launched(usage, brief, tmp_path)
    end_row(job.request_id, 3)

    class Slow(Teller):
        def __init__(self):
            super().__init__()
            self.ended = False

        def tell(self, module_name, name, key, to, text, *, split, to_queue_owner,
                 retry_reserved, why_nobody):
            self.calls.append({"key": key})
            return SimpleNamespace(key=key, state="trying", sends=[
                SimpleNamespace(to=list(to), state="trying", code="offline", why=None)])

        def told_records(self, module_name, *, key=None, prefix=None):
            if not self.ended:
                return ()
            return (SimpleNamespace(key=key, state="incomplete", sends=[
                SimpleNamespace(to=["lead"], state="unsent", code="offline",
                                why="past its bound")]),)

    teller = Slow()
    run_tick(usage, comms=teller)
    notices = [event for event in queue_store_events(job.seq) if event.kind == "notice"]
    assert len(notices) == 1 and all(event.told["state"] == "trying"
                                     for event in notices)
    teller.ended = True
    run_tick(usage, comms=teller)
    events = queue_store_events(job.seq)
    notices = [event for event in events if event.kind == "notice"]
    assert all(event.told["state"] == "incomplete" for event in notices)
    assert [event.detail["state"] for event in events
            if event.kind == "notice-refused"] == ["unsent"]
    assert len(teller.calls) == 1


def test_with_the_switch_off_held_sends_are_still_tried(usage, brief, tmp_path,
                                                       monkeypatch):
    monkeypatch.setattr(tick, "_settings", lambda: {"queue.enabled": False})
    teller = Teller()
    tick.tick(room_api=usage, teller=teller, launch=Launcher())
    assert teller.retried == [("launcher", ("queue",))]


# -- the wall-clock bound -----------------------------------------------------------------


def write_bounded(bound: int) -> None:
    text = f"\n[rotation.a1]\nharness = \"{HARNESS_A}\"\nwall_clock_s = {bound}\n"
    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text)


@pytest.mark.parametrize("own, bound, source", [
    (None, 600, "entry"), ("120", 120, "job"), ("1200", 1200, "job")])
def test_each_run_is_launched_under_the_jobs_bound_else_its_entrys(usage, brief, tmp_path,
                                                                   own, bound, source):
    write_bounded(600)
    add(brief, tmp_path, "--id", "j", *(("--wall-clock-s", own) if own else ()))
    launcher = Launcher()
    run_tick(usage, launcher)
    assert launcher.requests[0].wall_clock_s == bound
    run = find("j").runs[0]
    assert (run["bound_s"], run["bound_from"]) == (bound, source)
    row = _row(run["request_id"])
    assert run["ends_by"] == store.stamp(datetime.fromtimestamp(row.pid_started + bound,
                                                                tz=timezone.utc))


def end_at_wall_clock(request_id: str, by: str = "waiter") -> None:
    conn = store.connect()
    try:
        store.add_event(conn, "ended", {"status": None, "signal": 15, "cause": "wall-clock",
                                        "bound_s": 600, "by": by, "at": store.now()},
                        request_id=request_id)
    finally:
        conn.close()


def test_a_run_ended_at_its_bound_is_a_cut_off_told_and_continued(usage, brief, tmp_path):
    write_bounded(600)
    add(brief, tmp_path, "--id", "j", "--notify", "lead")
    run_tick(usage)
    job = find("j")
    end_at_wall_clock(job.request_id)
    end_row_dead(job.request_id)
    comms = Comms()
    launcher = Launcher()
    run_tick(usage, launcher, comms=comms)
    job = find("j")
    assert job.runs[0]["end"]["outcome"] == "cut-off"
    assert job.runs[0]["end"]["reason"] == "wall-clock"
    [cut] = [e for e in queue_store_events(job.seq) if e.kind == "cut-off"]
    assert (cut.detail["reason"], cut.detail["bound_s"], cut.detail["from"],
            cut.detail["by"]) == ("wall-clock", 600, "entry", "waiter")
    # a continuation needs nothing: kept, sent to no one
    assert ("queue: j: j was cut off at its wall-clock limit (600 s, from its entry) on a1; "
            "it continues at the next tick with room.") in notice_texts(job.seq)
    assert not any("cut off" in t for _, _, t in comms.sent)
    # the continuation: the same tick picked it again, fresh, under a new bound
    assert (job.state, len(job.runs)) == ("running", 2)
    assert launcher.requests[0].declaration is None


def end_row_dead(request_id: str) -> None:
    """The row's pid a process that has ended, so the run reads ended."""
    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait()
    conn = store.connect()
    try:
        conn.execute("UPDATE launches SET pid = ?, pid_started = NULL WHERE request_id = ?",
                     (dead.pid, request_id))
        conn.commit()
    finally:
        conn.close()


def test_a_run_at_its_bound_whose_hand_off_says_done_is_done(usage, brief, tmp_path):
    write_bounded(600)
    add(brief, tmp_path, "--id", "j")
    run_tick(usage)
    job = find("j")
    handoff = tick.handoff_path(job, job.runs[0])
    handoff.parent.mkdir(parents=True, exist_ok=True)
    handoff.write_text("state: done\nall of it\n")
    end_at_wall_clock(job.request_id)
    end_row_dead(job.request_id)
    run_tick(usage)
    job = find("j")
    assert (job.state, job.runs[0]["end"]["reason"]) == ("done", "wall-clock")
    handoff.write_text("state: left\n")
    assert tick.handoff_result(job, job.runs[0]).state == "left"


def test_a_quota_card_end_wins_over_a_left_hand_off_and_wall_clock(
        usage, brief, tmp_path, monkeypatch):
    # With re-queueing off: test_requeue.py has it on.
    monkeypatch.setattr(tick, "_settings",
                        lambda: {"queue.enabled": True, "queue.requeue_max": 0})
    write_bounded(600)
    add(brief, tmp_path, "--id", "j")
    run_tick(usage)
    job = find("j")
    handoff = tick.handoff_path(job, job.runs[0])
    handoff.parent.mkdir(parents=True, exist_ok=True)
    handoff.write_text("state: left\n\nContinue later.\n")
    at = datetime.now(timezone.utc)
    conn = store.connect()
    try:
        queue_store.add_event(
            conn,
            job,
            quota.EVENT,
            quota.detail(
                harness=HARNESS_A,
                usage_account=job.runs[0].get("usage_account"),
                entry="a1",
                room_at=(at + timedelta(hours=1)).timestamp(),
                seen_at=store.stamp(at),
                slot="3",
                request_id=job.request_id,
                card_text="Individual quota reached",
            ),
        )
    finally:
        conn.close()
    end_at_wall_clock(job.request_id)
    end_row_dead(job.request_id)
    launcher = Launcher()
    run_tick(usage, launcher)
    ended = find("j")
    assert (ended.state, ended.reason, ended.runs[0]["end"]["outcome"],
            ended.runs[0]["end"]["reason"]) == (
                "failed", "quota-card", "quota-card", "quota-card")
    assert launcher.requests == []


def _add_held_end(job, *, screen="AGY_FILE_ACCESS") -> None:
    conn = store.connect()
    try:
        queue_store.add_event(
            conn, job, "held-screen-ended",
            {"screen": screen, "slot": "3", "request_id": job.request_id,
             "held_since": "2026-01-01T00:00:00Z", "bound_s": 1800,
             "at": store.now()},
            once_key=f"held-screen-ended:{job.request_id}")
    finally:
        conn.close()


def test_settle_held_screen_end_fails_job(usage, brief, tmp_path):
    write_bounded(600)
    add(brief, tmp_path, "--id", "j")
    run_tick(usage)
    job = find("j")
    handoff = tick.handoff_path(job, job.runs[0])
    handoff.parent.mkdir(parents=True, exist_ok=True)
    handoff.write_text("state: done\nall of it\n")
    _add_held_end(job)
    end_at_wall_clock(job.request_id)
    end_row_dead(job.request_id)
    launcher = Launcher()
    run_tick(usage, launcher)
    ended = find("j")
    assert (ended.state, ended.reason, ended.runs[0]["end"]["outcome"],
            ended.runs[0]["end"]["reason"],
            ended.runs[0]["end"]["screen"]) == (
                "failed", "held-screen", "held-screen", "held-screen",
                "AGY_FILE_ACCESS")
    assert launcher.requests == []
    ended_line = next(line for line in tick.listing().lines if line.startswith("  j  "))
    assert "failed, any harness (held-screen) at AGY_FILE_ACCESS at " in ended_line


def test_settle_removed_by_hand_wins_over_held_end(usage, brief, tmp_path):
    write_bounded(600)
    add(brief, tmp_path, "--id", "j")
    run_tick(usage)
    job = find("j")
    _add_held_end(job)
    conn = store.connect()
    try:
        fresh = queue_store.find(conn, "j")
        runs = [dict(r) for r in fresh.runs]
        runs[-1]["ended_by_hand"] = True
        queue_store.update(conn, fresh.seq, runs=runs)
    finally:
        conn.close()
    end_at_wall_clock(job.request_id)
    end_row_dead(job.request_id)
    run_tick(usage, Launcher())
    ended = find("j")
    assert (ended.state, ended.reason, ended.runs[0]["end"]["outcome"]) == (
        "removed", "removed by hand", "removed")
    ended_line = next(line for line in tick.listing().lines if line.startswith("  j  "))
    assert "removed, any harness (removed by hand) at " in ended_line
    assert "AGY_FILE_ACCESS" not in ended_line


def test_held_screen_end_setting_bounds():
    assert tick.held_screen_end_s({"queue.held_screen_end_s": -5}) == 0
    assert tick.held_screen_end_s({"queue.held_screen_end_s": 0}) == 0
    assert tick.held_screen_end_s({"queue.held_screen_end_s": 30}) == 60
    assert tick.held_screen_end_s({"queue.held_screen_end_s": 90000}) == 86400
    assert tick.held_screen_end_s({"queue.held_screen_end_s": "soon"}) == 1800
    assert tick.held_screen_end_s({}) == 1800


def test_listing_held_row_names_end_time(usage, brief, tmp_path):
    write_bounded(14400)
    add(brief, tmp_path, "--id", "j")
    run_tick(usage)
    job = find("j")
    conn = store.connect()
    try:
        queue_store.add_event(
            conn, job, "held-screen",
            {"screen": "AGY_FILE_ACCESS", "slot": "3",
             "request_id": job.request_id, "at": store.now()})
    finally:
        conn.close()
    lines = "\n".join(tick.listing().lines)
    assert "held at AGY_FILE_ACCESS since" in lines
    assert ", ends " in lines


def test_listing_unread_held_bound_names_no_end_and_reads_once(
        usage, brief, tmp_path, monkeypatch):
    from moxi_launcher import settings

    write_rotation(("a1", HARNESS_A, 2))
    add(brief, tmp_path, "--id", "j1")
    add(brief, tmp_path, "--id", "j2")
    run_tick(usage)
    jobs = [find("j1"), find("j2")]
    conn = store.connect()
    try:
        for job in jobs:
            queue_store.add_event(
                conn, job, "held-screen",
                {"screen": "AGY_FILE_ACCESS", "slot": "3",
                 "request_id": job.request_id, "at": store.now()})
    finally:
        conn.close()
    reads = []

    def unread():
        reads.append(True)
        raise OSError("settings unavailable")

    monkeypatch.setattr(settings, "current", unread)
    running_lines = [line for line in tick.listing().lines
                     if "held at AGY_FILE_ACCESS since" in line]
    assert len(running_lines) == 2
    assert all(line.count(", ends ") == 1 and ", ends by " in line
               for line in running_lines)
    assert reads == [True]


def test_listing_reads_held_end_events_only_for_shown_rows(
        brief, tmp_path, monkeypatch):
    jobs = []
    conn = store.connect()
    try:
        for number in range(tick.LIST_ENDED + 1):
            job = queue_store.add(
                conn, job_id=f"j{number}", by="test", work="draft",
                harness=HARNESS_A, chain=f"j{number}", notify=None,
                cwd=str(tmp_path), brief=str(brief), settings={},
                at=f"2026-01-01T00:00:{number:02d}Z")
            job = queue_store.update(
                conn, job.seq, state="failed", reason="held-screen",
                at=f"2026-01-01T00:01:{number:02d}Z")
            queue_store.add_event(
                conn, job, "held-screen-ended",
                {"screen": "AGY_FILE_ACCESS", "request_id": job.request_id})
            jobs.append(job)
    finally:
        conn.close()
    real_events = queue_store.events
    read_seqs = []

    def read_events(conn, seq):
        read_seqs.append(seq)
        return real_events(conn, seq)

    monkeypatch.setattr(queue_store, "events", read_events)
    tick.listing()
    assert len(read_seqs) == tick.LIST_ENDED
    assert jobs[0].seq not in read_seqs


def sleeper() -> subprocess.Popen:
    return subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"],
                            start_new_session=os.name != "nt")


def as_harness(request_id: str, process: subprocess.Popen, *, bound: int, waiter_of=None):
    """Make `process` the run's harness, with the bound `bound` and the waiter
    `waiter_of` (none: its waiter is gone). Returns the harness's identity."""
    from moxi import proc

    ident = proc.identity(process.pid)
    conn = store.connect()
    try:
        conn.execute("UPDATE launches SET pid = ?, pid_started = ? WHERE request_id = ?",
                     (process.pid, ident.started, request_id))
        conn.commit()
        values = {waiter.BOUND: bound}
        if waiter_of is not None:
            values[waiter.WAITER] = waiter_of
        store.add_values(conn, request_id, **values)
    finally:
        conn.close()
    return ident


def test_a_tick_ends_a_run_past_its_bound_only_when_its_waiter_is_gone(usage, brief,
                                                                      tmp_path):
    from moxi import proc
    from moxi_dev.testing import wait_for

    write_bounded(600)
    add(brief, tmp_path, "--id", "j", "--notify", "lead")
    run_tick(usage)
    job = find("j")
    harness = sleeper()
    try:
        me = proc.identity(os.getpid())
        ident = as_harness(job.request_id, harness, bound=1,
                           waiter_of={"pid": os.getpid(), "started": me.started})
        wait_for(lambda: waiter.past_bound(_row(job.request_id)), timeout=30)
        tick_off = run_tick(usage)
        assert find("j").state == "running" and proc.alive(ident)
        as_harness(job.request_id, harness, bound=1,
                   waiter_of={"pid": 0, "started": None})
        run_tick(usage, Launcher())
        wait_for(lambda: not proc.alive(ident), timeout=30)
    finally:
        if harness.poll() is None:
            harness.kill()
        harness.wait(timeout=30)
    job = find("j")
    assert (job.runs[0]["end"]["outcome"], job.runs[0]["end"]["by"]) == ("cut-off", "tick")
    conn = store.connect()
    try:
        [ended] = [e for e in store.events(conn, job.runs[0]["request_id"])
                   if e.kind == "ended"]
    finally:
        conn.close()
    assert (ended.detail["cause"], ended.detail["by"]) == ("wall-clock", "tick")
    assert tick_off.exit_code == codes.OK


def _row(request_id: str):
    conn = store.connect()
    try:
        return store.get(conn, request_id)
    finally:
        conn.close()


def test_a_slot_runs_waiter_ends_it_at_its_bound(usage, brief, tmp_path, monkeypatch):
    from moxi import proc

    monkeypatch.setattr(tick, "start_slot_waiter", lambda request_id, **kw: None)
    write_bounded(600)
    add(brief, tmp_path, "--id", "j", "--target", "slot")
    run_tick(usage)
    job = find("j")
    harness = sleeper()
    ends = []
    try:
        ident = as_harness(job.request_id, harness, bound=1)
        code = tick.follow_slot(job.request_id, db=str(store.path()), poll_s=0.1,
                                after=lambda conn, rid, end: ends.append(
                                    tick.on_run_end(conn, rid, end, lock=tick.lock_path(),
                                                    room_api=usage, teller=None)))
        assert code == codes.OK and not proc.alive(ident)
    finally:
        if harness.poll() is None:
            harness.kill()
        harness.wait(timeout=30)
    [new] = ends
    assert (new.state, new.reason) == ("continuing", "cut-off (wall-clock)")
    assert _row(job.request_id).values[waiter.WAITER]["pid"] == os.getpid()


def _hold_log():
    """Another process's hold of the launch log's write lock, let go with `rollback()`."""
    import sqlite3

    lock_conn = sqlite3.connect(str(store.path()), timeout=10, isolation_level=None)
    lock_conn.execute("BEGIN IMMEDIATE")
    return lock_conn


def _waiter_pauses(monkeypatch, on_pause) -> list[int]:
    """The waiter's pauses between two tries of an end the log is busy for, `on_pause`
    called with the count at each; its clock stands still."""
    pauses: list[int] = []

    def pause(_seconds: float) -> None:
        pauses.append(len(pauses) + 1)
        on_pause(len(pauses))

    monkeypatch.setattr(waiter, "_pause", pause)
    monkeypatch.setattr(waiter, "_monotonic", lambda: 0.0)
    return pauses


def test_a_tick_while_the_waiter_waits_on_a_busy_log_leaves_the_run_running(
        usage, brief, tmp_path, monkeypatch):
    """The harness has ended and its waiter lives, trying to write the end while the log
    is busy: a tick between two tries reads the run as running, neither lost nor queued
    again, and the end the waiter then writes settles it once."""
    from moxi import proc

    job = launched(usage, brief, tmp_path)
    rid = job.request_id
    gone = subprocess.Popen([sys.executable, "-c", "pass"])
    gone.wait()
    me = proc.identity(os.getpid())
    conn = store.connect()
    try:
        conn.execute("UPDATE launches SET pid = ?, pid_started = ? WHERE request_id = ?",
                     (gone.pid, 1.0, rid))
        conn.commit()
        store.add_values(conn, rid, **{waiter.WAITER: {"pid": me.pid,
                                                       "started": me.started}})
    finally:
        conn.close()
    lock_conn = _hold_log()
    seen = []

    def on_pause(count: int) -> None:
        if count == 1:
            lock_conn.rollback()
            ticked = run_tick(usage, Launcher())
            row = _row(rid)
            read_conn = store.connect()
            try:
                end = tick.end_of(read_conn, row)
            finally:
                read_conn.close()
            seen.append((ticked.exit_code, find("j").state, len(find("j").runs), end))
            lock_conn.execute("BEGIN IMMEDIATE")
        else:
            lock_conn.rollback()

    pauses = _waiter_pauses(monkeypatch, on_pause)
    waiter_conn = store.connect(timeout=0.05)
    try:
        waiter.follow(waiter_conn, rid, gone.pid, status=lambda _pid: 0)
    finally:
        waiter_conn.close()
        lock_conn.close()
    assert pauses == [1, 2]
    assert seen == [(codes.OK, "running", 1, None)]
    run_tick(usage, Launcher())
    first = find("j").runs[0]["end"]
    assert first["outcome"] != "lost" and first.get("status") == 0, first
    conn = store.connect()
    try:
        ended = [e for e in store.events(conn, rid) if e.kind == waiter.ENDED]
    finally:
        conn.close()
    assert [e.detail["status"] for e in ended] == [0]


def test_a_slot_runs_waiter_writes_its_end_at_its_bound_after_a_busy_log(
        usage, brief, tmp_path, monkeypatch):
    """The slot waiter ends its run's tree at the bound, meets a busy log, and writes the
    one end once it is let go, then settles it."""
    from moxi import proc

    monkeypatch.setattr(tick, "start_slot_waiter", lambda request_id, **kw: None)
    write_bounded(600)
    add(brief, tmp_path, "--id", "j", "--target", "slot")
    run_tick(usage)
    job = find("j")
    harness = sleeper()
    held = []
    real_end = waiter.end_at_bound

    def end_then_lock(row, **kw):
        real_end(row, **kw)
        held.append(_hold_log())

    def on_pause(count: int) -> None:
        if count == 2:
            held[0].rollback()

    monkeypatch.setattr(waiter, "end_at_bound", end_then_lock)
    pauses = _waiter_pauses(monkeypatch, on_pause)
    real_connect = store.connect
    monkeypatch.setattr(store, "connect",
                        lambda db=None, **kw: real_connect(db, **{**kw, "timeout": 0.05}))
    ends = []
    try:
        ident = as_harness(job.request_id, harness, bound=1)
        code = tick.follow_slot(job.request_id, db=str(store.path()), poll_s=0.1,
                                after=lambda conn, rid, end: ends.append(
                                    tick.on_run_end(conn, rid, end, lock=tick.lock_path(),
                                                    room_api=usage, teller=None)))
        assert code == codes.OK and not proc.alive(ident)
    finally:
        for lock_conn in held:
            lock_conn.close()
        if harness.poll() is None:
            harness.kill()
        harness.wait(timeout=30)
    assert pauses == [1, 2]
    [new] = ends
    assert (new.state, new.reason) == ("continuing", "cut-off (wall-clock)")
    conn = real_connect()
    try:
        ended = [e for e in store.events(conn, job.request_id) if e.kind == waiter.ENDED]
    finally:
        conn.close()
    assert [(e.detail["cause"], e.detail["slot"]) for e in ended] == [(waiter.WALL_CLOCK,
                                                                       True)]


def test_an_entry_whose_bound_undercuts_the_jobs_run_limit_is_passed_over(usage, brief,
                                                                          tmp_path):
    write_bounded(600)
    job = add(brief, tmp_path, "--id", "j")
    conn = store.connect()
    try:
        queue_store.update(conn, job.seq, settings={**job.settings, "run_limit_s": 600})
    finally:
        conn.close()
    done = run_tick(usage)
    assert find("j").state == "waiting"
    assert "row-refused a1: run_limit_s" in json.dumps(done.data)


def write_limited(bound: int, limit: int) -> None:
    """Entry a1 on claude at `bound` seconds, its own preset setting run_limit_s
    `limit`: a pair `presets check` warns of."""
    text = (f"\n[project.limited]\nharness = \"{HARNESS_A}\"\nrun_limit_s = {limit}\n"
            f"\n[rotation.a1]\nharness = \"{HARNESS_A}\"\npreset = \"project.limited\"\n"
            f"wall_clock_s = {bound}\n")
    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text)


def test_a_jobs_own_bound_above_the_entrys_preset_limit_is_added_and_run_on_it(
        usage, brief, tmp_path):
    write_limited(600, 600)
    add(brief, tmp_path, "--id", "j", "--wall-clock-s", "900")
    launcher = Launcher()
    done = run_tick(usage, launcher)
    assert find("j").state == "running"
    assert launcher.requests[0].wall_clock_s == 900
    assert "a1: wall_clock_s 600 would end each run" in "\n".join(done.lines)


def test_a_job_with_no_side_of_its_own_is_added_and_passed_over_on_a_warned_entry(
        usage, brief, tmp_path):
    write_limited(600, 600)
    add(brief, tmp_path, "--id", "j")
    done = run_tick(usage)
    assert find("j").state == "waiting"
    assert "row-refused a1: run_limit_s" in json.dumps(done.data)


def test_a_jobs_own_bound_at_the_entrys_preset_limit_is_refused_at_add(brief, tmp_path):
    write_limited(1200, 600)
    with pytest.raises(queue.QueueRefused) as refused:
        add(brief, tmp_path, "--id", "j", "--wall-clock-s", "600")
    assert refused.value.code == "wall-clock-under-run-limit"
    assert "rotation entry a1" in str(refused.value)


def test_a_jobs_own_run_limit_over_the_entrys_bound_is_refused_and_one_under_it_runs(
        usage, brief, tmp_path):
    write_bounded(600)
    with pytest.raises(queue.QueueRefused) as refused:
        add(brief, tmp_path, "--id", "j", "--run-limit-s", "600")
    assert refused.value.code == "wall-clock-under-run-limit"
    add(brief, tmp_path, "--id", "j", "--run-limit-s", "300", "--run-limit-calls", "40")
    launcher = Launcher()
    run_tick(usage, launcher)
    typed = launcher.requests[0].typed
    assert (typed["run_limit_s"], typed["run_limit_calls"]) == (300, 40)


def test_a_rotation_change_after_add_passes_the_entry_over_at_the_pick(usage, brief,
                                                                       tmp_path):
    write_bounded(1200)
    add(brief, tmp_path, "--id", "j", "--run-limit-s", "600")
    write_bounded(600)
    done = run_tick(usage)
    assert find("j").state == "waiting"
    assert "row-refused a1: run_limit_s" in json.dumps(done.data)


def test_wall_clock_cut_offs_in_a_row_end_the_job_at_the_cap(usage, brief, tmp_path,
                                                             monkeypatch):
    monkeypatch.setattr(tick, "_settings", lambda: {"queue.enabled": True,
                                                    "queue.wall_clock_cutoffs": 2})
    write_bounded(600)
    add(brief, tmp_path, "--id", "j", "--notify", "lead")
    run_tick(usage)
    comms = Comms()
    for _ in range(2):
        job = find("j")
        end_at_wall_clock(job.request_id)
        end_row_dead(job.request_id)
        run_tick(usage, comms=comms)
    job = find("j")
    assert (job.state, job.reason, len(job.runs)) == ("failed", "wall-clock-loop", 2)
    assert any("j failed (wall-clock-loop: 2 runs in a row cut off at 600 s)." in t
               for _, _, t in comms.sent)


def test_a_run_that_ended_another_way_breaks_the_row():
    cut = {"end": {"outcome": "cut-off", "reason": "wall-clock"}}
    other = {"end": {"outcome": "cut-off", "reason": "limit"}}
    assert tick._wall_clock_row([cut, cut]) == 2
    assert tick._wall_clock_row([cut, other, cut]) == 1
    assert tick._wall_clock_row([cut, other]) == 0
    assert tick.wall_clock_cutoffs() == 3


@pytest.mark.parametrize("seen", [False, True])
def test_a_run_gone_with_no_end_and_no_live_waiter_is_lost_slot_included(
        usage, brief, tmp_path, monkeypatch, seen):
    """A machine restart takes the session and its waiter with no end written: lost. An
    end a live waiter wrote when it saw the session end is the slot's own: done."""
    monkeypatch.setattr(tick, "start_slot_waiter", lambda request_id, **kw: None)
    job = launched(usage, brief, tmp_path, "--target", "slot")
    end_row(job.request_id, lost=True)
    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait()
    conn = store.connect()
    try:
        store.add_values(conn, job.request_id,
                         **{waiter.WAITER: {"pid": dead.pid, "started": 1.0}})
        if seen:
            store.add_event(conn, "ended", {"status": None, "signal": None, "slot": True,
                                            "at": store.now()}, request_id=job.request_id)
    finally:
        conn.close()
    run_tick(usage, Launcher())
    assert find("j").runs[0]["end"]["outcome"] == ("done" if seen else "lost")


def listed(number=2, state="ended", *, crashed=False, **more):
    """One slot as slots' listing gives it."""
    return SimpleNamespace(number=number, state=state, crashed=crashed,
                           **{"pane_id": None, "pane_pid": None, **more})


def test_a_slots_server_answers_only_when_its_slot_is_listed_live_and_not_crashed(
        monkeypatch):
    """A registered slot reads `missing` with no tmux server up, never crashed: that is
    a server gone, not one answering."""
    from moxi_launcher import slots

    row = SimpleNamespace(slot=2)
    for listing, answers in (
            (SimpleNamespace(ok=True, slots=[listed()]), True),
            (SimpleNamespace(ok=True, slots=[listed(state="occupied")]), True),
            (SimpleNamespace(ok=True, slots=[listed(crashed=True)]), False),
            (SimpleNamespace(ok=True, slots=[listed(state="missing")]), False),
            (SimpleNamespace(ok=True, slots=[listed(number=1)]), False),
            (SimpleNamespace(ok=False, slots=[]), False)):
        monkeypatch.setattr(slots, "api", lambda listing=listing: SimpleNamespace(
            list_slots=lambda: listing))
        assert tick.slot_server_answers(row) is answers
    monkeypatch.setattr(slots, "api", lambda: None)
    assert tick.slot_server_answers(row) is False


# -- a slot run's end against a real tmux server --------------------------------------------


@pytest.fixture
def own_tmux(monkeypatch):
    """slots, on a tmux server of the test's own whose socket is under the test's short
    temp dir, reached by the launcher through its slots seam. Skipped where tmux or
    slots is not there. At teardown the server, its process group and its socket go."""
    import shutil
    import signal

    from moxi import config, paths
    from moxi_dev.testing import wait_for

    if sys.platform == "win32":
        pytest.skip("this runs slots on a tmux server; on native Windows slots runs on "
                    "WezTerm")
    tmux = shutil.which("tmux")
    if tmux is None:
        pytest.skip("tmux is not on PATH")
    pytest.importorskip("moxi_slots.api")
    from moxi_launcher import slots as launcher_slots

    for name in [n for n in os.environ if n.startswith("MOXI_SLOTS_")] + ["TMUX",
                                                                          "TMUX_PANE"]:
        monkeypatch.delenv(name, raising=False)
    # The server runs in the fence's scratch home: no keychain of the machine's is
    # reached from it.
    monkeypatch.setenv("PYTHON_KEYRING_BACKEND", "keyring.backends.null.Keyring")
    monkeypatch.delenv("DBUS_SESSION_BUS_ADDRESS", raising=False)
    monkeypatch.setenv(launcher_slots.SLOTS_ENV, "moxi_slots.api")
    socket = paths.socket_path("slots", "tmux")
    monkeypatch.setenv("TMUX_TMPDIR", os.path.dirname(socket))
    config.set_value("slots", "tmux", tmux, by="launcher queue test")
    config.set_value("slots", "tmux_conf", os.devnull, by="launcher queue test")
    server = subprocess.Popen([str(paths.script("moxi-slots-server"))], env=dict(os.environ),
                              stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, start_new_session=True)

    def call(*args: str) -> subprocess.CompletedProcess:
        return subprocess.run([tmux, "-S", socket, *args], capture_output=True, text=True,
                              env=dict(os.environ), timeout=10)

    try:
        wait_for(lambda: call("display-message", "-p", "#{pid}").returncode == 0,
                 timeout=20, interval=0.1, what="the test's own tmux server")
        yield call
    finally:
        call("kill-server")
        if server.poll() is None:
            try:
                os.killpg(server.pid, signal.SIGTERM)
            except OSError:
                pass
            try:
                server.wait(timeout=10)
            except subprocess.TimeoutExpired:
                os.killpg(server.pid, signal.SIGKILL)
                server.wait(timeout=10)
        if os.path.exists(socket):
            os.remove(socket)


def _slot_harness(call) -> tuple[str, int]:
    """A run window in a new slot 2 running `sleep`, made as a slot start makes one
    (marked, kept when its pane dies); returns its pane id and pid."""
    real_slots = pytest.importorskip("moxi_slots.slots")

    assert real_slots.create([2]) == [2]
    made = call("new-window", "-d", "-P", "-F", "#{window_id} #{pane_id} #{pane_pid}",
                "-t", "=slot-2:", "sleep", "300")
    window, pane, pid = made.stdout.split()
    call("set-option", "-w", "-t", window, "@moxi_slot_run", "on", ";",
         "set-option", "-w", "-t", window, "remain-on-exit", "on")
    return pane, int(pid)


@pytest.mark.parametrize("server_lives, outcome", [(True, "done"), (False, "lost")])
def test_a_slot_run_whose_tmux_server_went_down_reads_lost_with_its_waiter_alive(
        usage, brief, tmp_path, monkeypatch, own_tmux, server_lives, outcome):
    """Against a real tmux server: a harness that exits while its slot's server answers
    is an end its live waiter saw, `done`; the server going down takes the harness with
    it, and slots then lists the slot `missing`, so the waiter writes nothing and the run
    reads `lost`."""
    from moxi import proc
    from moxi_dev.testing import wait_for

    monkeypatch.setattr(tick, "start_slot_waiter", lambda request_id, **kw: None)
    job = launched(usage, brief, tmp_path, "--target", "slot")
    pane, pid = _slot_harness(own_tmux)
    ident = proc.identity(pid)
    conn = store.connect()
    try:
        store.set_facts(conn, job.request_id, pid=pid, pid_started=ident.started,
                        slot="2", pane_id=pane)
    finally:
        conn.close()
    row = _row(job.request_id)
    assert tick.slot_server_answers(row) is True
    if server_lives:
        os.kill(pid, 15)
    else:
        own_tmux("kill-server")
    wait_for(lambda: not proc.alive(ident), timeout=20, interval=0.05,
             what="the slot's harness to end")
    assert tick.slot_server_answers(row) is server_lives
    settled = []
    assert tick.follow_slot(job.request_id, db=str(store.path()), poll_s=0.05,
                            after=lambda conn, rid, end: settled.append(end)) == codes.OK
    conn = store.connect()
    try:
        ended = [e.detail for e in store.events(conn, job.request_id) if e.kind == "ended"]
        store.add_values(conn, job.request_id, **{waiter.WAITER: {"pid": 0}})
    finally:
        conn.close()
    assert [(e["slot"], e["status"]) for e in ended] == ([(True, None)] if server_lives
                                                         else [])
    assert settled == ended
    run_tick(usage, Launcher())
    assert find("j").runs[0]["end"]["outcome"] == outcome


# -- a slot row that recorded no pid ---------------------------------------------------------


def _no_pid_slot_job(usage, brief, tmp_path, monkeypatch):
    monkeypatch.setattr(tick, "start_slot_waiter", lambda request_id, **kw: None)
    job = launched(usage, brief, tmp_path, "--target", "slot")
    conn = store.connect()
    try:
        conn.execute("UPDATE launches SET pid = NULL, pid_started = NULL, slot = '2', "
                     "pane_id = '%7' WHERE request_id = ?", (job.request_id,))
        conn.commit()
    finally:
        conn.close()
    return job


def _listing(monkeypatch, *found) -> list:
    """slots answering with each listing in turn, the last one for ever."""
    from moxi_launcher import slots

    seen = list(found)

    def list_slots():
        return seen.pop(0) if len(seen) > 1 else seen[0]

    monkeypatch.setattr(slots, "api", lambda: SimpleNamespace(list_slots=list_slots))
    return seen


def _ended(request_id: str) -> list[dict]:
    conn = store.connect()
    try:
        return [e.detail for e in store.events(conn, request_id) if e.kind == "ended"]
    finally:
        conn.close()


def test_a_slot_row_with_no_pid_takes_its_harness_pid_from_the_slot(usage, brief, tmp_path,
                                                                    monkeypatch):
    """The waiter does not read a row with no pid as a harness gone: it reads the pid
    from the slot's run pane, writes it on the row, and waits on it."""
    from moxi import proc

    job = _no_pid_slot_job(usage, brief, tmp_path, monkeypatch)
    harness = sleeper()
    try:
        _listing(monkeypatch, SimpleNamespace(ok=False, slots=[]),
                 SimpleNamespace(ok=True, slots=[listed(state="occupied", pane_id="%7",
                                                        pane_pid=harness.pid)]))
        seen = {}

        def poll_then_end(conn, rid, end):
            seen["end"] = end

        import threading

        follow = threading.Thread(target=tick.follow_slot, args=(job.request_id,),
                                  kwargs={"db": str(store.path()), "poll_s": 0.05,
                                          "after": poll_then_end})
        follow.start()
        try:
            from moxi_dev.testing import wait_for

            wait_for(lambda: _row(job.request_id).pid == harness.pid, timeout=20,
                     interval=0.05, what="the waiter to write the pane's pid")
            assert _ended(job.request_id) == []
            row = _row(job.request_id)
            assert row.pid_started == proc.identity(harness.pid).started
        finally:
            harness.kill()
            harness.wait(timeout=30)
            follow.join(timeout=30)
        assert not follow.is_alive()
    finally:
        if harness.poll() is None:
            harness.kill()
            harness.wait(timeout=30)
    assert [(e["slot"], e["status"]) for e in _ended(job.request_id)] == [(True, None)]


@pytest.mark.parametrize("slot, written", [
    (listed(state="ended", pane_id="%7"), True),
    (listed(state="occupied", pane_id="%9", pane_pid=os.getpid()), True),
    (listed(state="missing"), False)])
def test_a_slot_row_with_no_pid_ends_only_by_its_pane_seen_ended(usage, brief, tmp_path,
                                                                 monkeypatch, slot, written):
    """With no pid, an end is seen only from the pane: dead, or no longer the row's, while
    its server answers. A server gone (every slot `missing`) is no end seen."""
    job = _no_pid_slot_job(usage, brief, tmp_path, monkeypatch)
    _listing(monkeypatch, SimpleNamespace(ok=True, slots=[slot]))
    assert tick.follow_slot(job.request_id, db=str(store.path()), poll_s=0.05) == codes.OK
    assert len(_ended(job.request_id)) == (1 if written else 0)


# -- a waiter that can't take the lock -------------------------------------------------------


def test_a_waiter_that_wrote_its_end_but_not_the_lock_is_settled_by_the_next_tick(
        usage, brief, tmp_path):
    job = launched(usage, brief, tmp_path)
    end_row(job.request_id, 0)
    conn = store.connect()
    try:
        with held_lock():
            left = tick.on_run_end(conn, job.request_id, {"status": 0, "signal": None},
                                   lock=tick.lock_path(), room_api=usage, teller=None,
                                   wait_s=0)
            assert find("j").state == "running"
    finally:
        conn.close()
    assert left is None
    run_tick(usage)
    job = find("j")
    assert (job.state, job.runs[0]["end"]["outcome"]) == ("done", "done")


# -- a launch left spawning ------------------------------------------------------------------


@pytest.mark.parametrize("age_s, outcome", [(5, None), (tick.SPAWN_GRACE_S + 60, "lost")])
def test_a_launch_left_spawning_with_no_pid_is_lost_past_its_grace(usage, brief, tmp_path,
                                                                   age_s, outcome):
    job = launched(usage, brief, tmp_path)
    written = store.stamp(datetime.now(timezone.utc) - timedelta(seconds=age_s))
    conn = store.connect()
    try:
        conn.execute("UPDATE launches SET state = 'spawning', pid = NULL, "
                     "pid_started = NULL, updated_at = ? WHERE request_id = ?",
                     (written, job.request_id))
        conn.commit()
    finally:
        conn.close()
    run_tick(usage, Launcher())
    end = find("j").runs[0].get("end")
    assert (end or {}).get("outcome") == outcome


# -- the switch off ----------------------------------------------------------------------------


def test_a_tick_by_hand_with_the_switch_off_launches_no_job_again(usage, brief, tmp_path,
                                                                  monkeypatch):
    write_rotation(("a1", HARNESS_A, 1))
    job = add(brief, tmp_path, "--id", "j")
    conn = store.connect()
    try:
        queue_store.update(conn, job.seq, state="launching", request_id="rid-1",
                           entry="a1", runs=[{"n": 1, "request_id": "rid-1",
                                              "entry": "a1", "harness": HARNESS_A}])
    finally:
        conn.close()
    monkeypatch.setattr(tick, "_settings", lambda: {"queue.enabled": False})
    launcher = Launcher()
    run_tick(usage, launcher)
    assert launcher.requests == [] and find("j").state == "launching"
    monkeypatch.setattr(tick, "_settings", lambda: {"queue.enabled": True})
    run_tick(usage, launcher)
    assert [r.request_id for r in launcher.requests] == ["rid-1"]


# -- a job with no --cwd and its preset's folder ---------------------------------------------


def test_two_jobs_with_no_cwd_never_share_the_place_their_preset_resolves_to(usage, brief, tmp_path):
    shared_dir = tmp_path / "shared"
    shared_dir.mkdir()
    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(f'[project.web]\nharness = "{HARNESS_A}"\n'
                    f'cwd = {catalog.toml_literal(shared_dir)}\n\n'
                    f'[rotation.a1]\nharness = "{HARNESS_A}"\nmax_running = 3\n'
                    'preset = "project.web"\n')
    for job_id in ("one", "two"):
        here = tmp_path / "added" / job_id
        here.mkdir(parents=True)
        queue.add(queue.Asked(brief_file=str(brief), job_id=job_id, caller_cwd=str(here),
                              one_per=queue.ONE_PER[1]))
    launcher = Launcher()
    run_tick(usage, launcher)
    assert find("one").state == "running"
    assert (find("two").state, find("two").reason) == ("waiting", "folder-busy one")
    assert len(launcher.requests) == 1


# -- usage's room_at, as printed -------------------------------------------------------------


def test_room_expected_is_printed_as_a_time_and_told_on_a_limit_cut_off(usage, brief,
                                                                         tmp_path):
    from moxi_launcher import room

    time_settings("UTC", "24-hour")
    at = datetime(2026, 11, 29, 14, 20, tzinfo=timezone.utc)
    assert room.expected(at.timestamp()) == "2026-11-29 14:20"
    assert room.expected(at) == "2026-11-29 14:20"
    assert room.expected("14:20") == "14:20"

    class Epoch(Usage):
        def room(self, harness, rule, *, usage_account=None):
            found = super().room(harness, rule, usage_account=usage_account)
            if "room_at" in found or found.get("reason") == "at-mark":
                found["room_at"] = at.timestamp()
            return found

    epoch = Epoch()
    job = launched(epoch, brief, tmp_path)
    epoch.at_limit = {HARNESS_A}
    end_row(job.request_id, 1)
    comms = Comms()
    run_tick(epoch, Launcher(), comms=comms)
    assert any("j was cut off by claude's limit; it continues when room returns "
               "(expected 2026-11-29 14:20)." in t for t in notice_texts(job.seq))
    epoch.full = {HARNESS_A}
    add(brief, tmp_path, "--id", "k", "--harness", HARNESS_A)
    write_rotation(("a1", HARNESS_A, 3))
    run_tick(epoch, Launcher())
    assert find("k").reason == "no-room a1: 5h at 93% (room expected 2026-11-29 14:20)"


@pytest.mark.parametrize("card_text", [
    "Individual quota reached.",
    "You've reached your Google AI Pro quota limit.",
])
def test_a_quota_card_holds_every_entry_on_its_account_and_listing_shows_it(
        brief, tmp_path, card_text):
    from moxi_launcher import room

    class AccountUsage(Usage):
        ACCOUNT_ENV = "MOXI_USAGE_ACCOUNT"
        JobStart = SimpleNamespace

        def __init__(self):
            super().__init__()
            self.accounts = []
            self.begun = []

        def account_home(self, harness, account, *, env=None):
            self.accounts.append((harness, account))
            root = f"/accounts/{account}"
            return SimpleNamespace(
                usage_account_id=account,
                harness=harness,
                variable="AGY_CONFIG_HOME",
                value=root,
                source_root=f"{root}/projects",
            )

        def state_home(self, *, env=None):
            return "/state/usage"

        def begin_job(self, run_id, entry, harness, account, work, model, started_at,
                      *, env=None):
            self.begun.append((entry, account))
            values = {
                "run_id": run_id,
                "usage_account_id": account,
                "harness": harness,
                "source_root": f"/accounts/{account}/projects",
                "started_at": started_at,
            }
            return SimpleNamespace(as_dict=lambda: values)

    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text("""\
[rotation.neon-one]
harness = "antigravity"
target = "slot"
usage_account = "neon"

[rotation.neon-two]
harness = "antigravity"
target = "slot"
usage_account = "neon"

[rotation.other]
harness = "antigravity"
target = "slot"
usage_account = "other"
""")
    job = add(brief, tmp_path, "--id", "j")
    at = datetime.now(timezone.utc)
    room_at = at + timedelta(hours=2)
    conn = store.connect()
    try:
        queue_store.add_event(
            conn,
            job,
            quota.EVENT,
            quota.detail(
                harness="antigravity",
                usage_account="neon",
                entry="neon-one",
                room_at=room_at.timestamp(),
                seen_at=store.stamp(at),
                slot="3",
                request_id="r-old",
                card_text=card_text,
            ),
        )
    finally:
        conn.close()
    add(brief, tmp_path, "--id", "k")

    usage = AccountUsage()
    launcher = Launcher()
    run_tick(usage, launcher, at=at)
    current = find("j")
    assert current.state == "running" and current.entry == "other", (
        current.state, current.reason, usage.asked_accounts)
    assert {account for _, account in usage.accounts} == {"neon", "other"}
    assert usage.begun == [("other", "other")]
    expected = room.expected(room_at.timestamp())
    assert current.runs[0]["usage_account"] == "other"
    assert len(launcher.requests) == 1
    lines = "\n".join(tick.listing(room_api=usage).lines)
    for entry in ("neon-one", "neon-two"):
        assert (f"{entry}  antigravity, in rotation, running 0 of 1, no room: "
                f"agy's quota card: {card_text}, room expected {expected}") \
            in lines
    assert "other  antigravity, in rotation, running 1 of 1, room" in lines
    waiting = find("k")
    assert waiting.state == "waiting", (waiting.state, waiting.reason)
    assert f"agy's quota card: {card_text} (room expected {expected})" \
        in waiting.reason


# -- queue remove --end and a waiter settling meanwhile --------------------------------------


def test_a_hand_end_never_overwrites_an_end_settled_meanwhile(usage, brief, tmp_path,
                                                              monkeypatch):
    job = launched(usage, brief, tmp_path)
    stale = find("j")
    end_row(job.request_id, 0)
    run_tick(usage)
    settled = find("j")
    assert settled.state == "done"
    monkeypatch.setattr(queue, "end_tree", lambda *a, **kw: pytest.fail("ended again"))
    conn = store.connect()
    try:
        assert queue.end_run(conn, stale) == "its run had already ended"
    finally:
        conn.close()
    after = find("j")
    assert after.runs == settled.runs and "ended_by_hand" not in after.runs[-1]


# -- a run's own hand-off ------------------------------------------------------------------


@pytest.mark.parametrize("handoff_exists", [True, False])
def test_a_replacement_fix_jobs_first_run_inherits_the_old_jobs_hand_off(
        usage, tmp_path, handoff_exists):
    write_rotation(("a1", HARNESS_A, 1))
    fixed = tmp_path / "fix.md"
    round_name = "site/fix"
    fixed.write_text(
        f"Brief for round {round_name}, stage B2, role fix; lead site-lead; round folder "
        f"{tmp_path / 'round'}.\n\nFix it.\n")
    old = add(fixed, tmp_path, "--id", "old-fix")
    conn = store.connect()
    try:
        old = queue_store.update(conn, old.seq, state="continuing", runs=[{"n": 1}])
    finally:
        conn.close()
    assert old is not None
    inherited = tick.handoff_path(old, old.last_run or {"n": 1})
    inherited.parent.mkdir(parents=True, exist_ok=True)
    inherited.write_text("state: left\n\nContinue.\n")
    new = add(fixed, tmp_path, "--id", "new-fix", "--handoff-of", "old-fix")
    if not handoff_exists:
        inherited.unlink()

    launcher = Launcher()
    run_tick(usage, launcher)
    [request] = launcher.requests
    if handoff_exists:
        assert request.typed["handoff"] == str(inherited)
    else:
        assert "handoff" not in request.typed
    conn = store.connect()
    try:
        launch = next(event for event in queue_store.events(conn, new.seq)
                      if event.kind == "launch")
    finally:
        conn.close()
    assert launch.detail["handoff"] == str(inherited)
    assert bool(launch.detail.get("handoff_missing")) == (not handoff_exists)


@pytest.mark.parametrize(("ended", "inherits"), [
    ((), True),
    (("rate-limited", "rate-limited"), True),
    (("synthetic-error",), True),
    (("rate-limited", "synthetic-error"), True),
    (("synthetic-error", "done"), False),
    (("done", "rate-limited"), False),
    (("rate-limited", "done"), False),
])
def test_one_earlier_run_that_carried_the_work_on_ends_the_inherited_hand_off(
        ended, inherits):
    runs = [{"n": n, "end": {"outcome": outcome}} for n, outcome in enumerate(ended, 1)]
    run_n = len(runs) + 1
    job = SimpleNamespace(settings={queue.HANDOFF_OF: {"handoff": "old.md"}},
                          runs=[*runs, {"n": run_n}])
    assert tick._inherited_handoff(job, run_n) == ("old.md" if inherits else None)


def test_a_replacement_fix_job_keeps_the_old_hand_off_until_a_run_is_not_rate_limited(
        usage, tmp_path):
    write_rotation(("c1", HARNESS_B, 1))
    fixed = tmp_path / "fix.md"
    round_name = "site/fix"
    fixed.write_text(
        f"Brief for round {round_name}, stage B2, role fix; lead site-lead; round folder "
        f"{tmp_path / 'round'}.\n\nFix it.\n")
    old = add(fixed, tmp_path, "--id", "old-fix", "--harness", HARNESS_B)
    conn = store.connect()
    try:
        old = queue_store.update(conn, old.seq, state="continuing", runs=[{"n": 1}])
    finally:
        conn.close()
    assert old is not None
    inherited = tick.handoff_path(old, old.last_run or {"n": 1})
    inherited.parent.mkdir(parents=True, exist_ok=True)
    inherited.write_text("state: left\n\nContinue.\n")
    add(fixed, tmp_path, "--id", "new-fix", "--harness", HARNESS_B,
        "--handoff-of", "old-fix")

    launcher = Launcher(argv=("moxi", "comms", "codex", "--headless"))
    start = datetime.now(timezone.utc)
    run_tick(usage, launcher, at=start)
    for ended, again in ((0, 1), (1, 3)):
        job = find("new-fix")
        # What a rate-limited run wrote itself is never carried on.
        tick.handoff_path(job, job.last_run).write_text("state: left\n\nstale\n")
        write_brief_result(job.request_id, "error", "429 Too Many Requests")
        end_row(job.request_id, 0)
        run_tick(usage, launcher, at=start + timedelta(minutes=ended))
        if again == 3:
            inherited.unlink()
        run_tick(usage, launcher, at=start + timedelta(minutes=again))

    job = find("new-fix")
    own = tick.handoff_path(job, job.last_run)
    own.write_text("state: left\n\nMore to do.\n")
    write_brief_result(job.request_id, "answer")
    end_row(job.request_id, 0)
    run_tick(usage, launcher, at=start + timedelta(minutes=4))
    assert [request.typed.get("handoff") for request in launcher.requests] == [
        str(inherited), str(inherited), None, str(own)]
    conn = store.connect()
    try:
        launches = [event.detail for event in queue_store.events(conn, job.seq)
                    if event.kind == "launch"]
    finally:
        conn.close()
    assert [(detail.get("handoff"), detail.get("handoff_missing"))
            for detail in launches] == [
        (str(inherited), None), (str(inherited), None), (str(inherited), True),
        (None, None)]


def _end_job(job_id: str, status: int = 0) -> queue_store.Job:
    job = find(job_id)
    end_row(job.request_id, status)
    return job


def test_a_job_given_an_ended_jobs_id_settles_from_its_own_run_only(usage, brief, tmp_path):
    old = launched(usage, brief, tmp_path)
    stale = tick.handoff_path(old, old.last_run)
    stale.write_text("state: blocked: old\n")
    (stale.parent / "2.md").write_text("state: left\n")
    _end_job("j")
    run_tick(usage)
    assert (find("j").state, find("j").reason) == ("failed", "blocked")
    add(brief, tmp_path, "--id", "j", "--notify", "lead")
    run_tick(usage)
    new = find("j")
    assert new.seq != old.seq and new.state == "running"
    assert stale.parent.is_dir() and list(stale.parent.iterdir()) == []
    _end_job("j")
    run_tick(usage)
    new = find("j")
    assert (new.state, new.reason, len(new.runs)) == ("done", None, 1)


def test_a_swept_jobs_hand_offs_go_and_its_minted_id_starts_clean(usage, brief, tmp_path):
    write_rotation(("a1", HARNESS_A, 1))
    work = tmp_path / "work"
    work.mkdir()
    queue.add(queue.Asked(brief_file=str(brief), cwd=str(work), notify="lead",
                          caller_cwd=str(tmp_path)))
    run_tick(usage)
    old = find("job-1")
    path = tick.handoff_path(old, old.last_run)
    _end_job("job-1")
    run_tick(usage, comms=Teller())
    assert find("job-1").state == "done"
    path.write_text("state: blocked: old\n")
    # A job still in the store keeps its folder, its id compared without case.
    add(brief, tmp_path, "--id", "Keep")
    queue.hold("Keep")
    kept = tick.state_dir() / "queue" / "keep"
    kept.mkdir(parents=True)
    run_tick(usage, at=datetime.now(timezone.utc) + timedelta(days=100))
    assert find("job-1") is None and not path.parent.exists()
    assert kept.is_dir()
    queue.add(queue.Asked(brief_file=str(brief), cwd=str(work), caller_cwd=str(tmp_path)))
    run_tick(usage)
    assert find("job-1").state == "running"
    _end_job("job-1")
    run_tick(usage)
    assert find("job-1").state == "done"


def test_a_hand_off_with_a_byte_order_mark_is_read(usage, brief, tmp_path):
    job = launched(usage, brief, tmp_path)
    tick.handoff_path(job, job.last_run).write_text(
        "\ufeffstate: blocked: no token\n", encoding="utf-8")
    _end_job("j")
    run_tick(usage)
    assert (find("j").state, find("j").reason) == ("failed", "blocked")


def test_a_wall_clock_cut_off_with_a_hand_off_says_it_goes_on_from_it(usage, brief,
                                                                       tmp_path):
    write_bounded(600)
    add(brief, tmp_path, "--id", "j", "--notify", "lead")
    run_tick(usage)
    job = find("j")
    tick.handoff_path(job, job.last_run).write_text("state: left\n\nNext: the docs.\n")
    end_at_wall_clock(job.request_id)
    end_row_dead(job.request_id)
    comms = Comms()
    launcher = Launcher()
    run_tick(usage, launcher, comms=comms)
    assert ("queue: j: j was cut off at its wall-clock limit (600 s, from its entry) on a1; "
            "it continues at the next tick with room, from its hand-off.") in notice_texts(
        job.seq)
    assert launcher.requests[0].typed["handoff"] == str(tick.handoff_path(job, job.runs[0]))


def test_a_continuation_launched_again_keeps_the_hand_off_it_was_launched_from(
        usage, brief, tmp_path):
    write_rotation(("a1", HARNESS_A, 1))
    job = add(brief, tmp_path, "--id", "j")
    runs = [{"n": 1, "request_id": "rid-1", "entry": "a1", "harness": HARNESS_A,
             "end": {"outcome": "left"}},
            {"n": 2, "request_id": "rid-2", "entry": "a1", "harness": HARNESS_A}]
    conn = store.connect()
    try:
        job = queue_store.update(conn, job.seq, state="launching", request_id="rid-2",
                                 entry="a1", runs=runs)
    finally:
        conn.close()
    first = tick.handoff_path(job, runs[0])
    first.parent.mkdir(parents=True, exist_ok=True)
    first.write_text("state: left\n")
    stale = tick.handoff_path(job, runs[1])
    stale.write_text("state: done\n")
    launcher = Launcher()
    run_tick(usage, launcher)
    [request] = launcher.requests
    assert request.request_id == "rid-2" and request.declaration is None
    assert request.typed["handoff"] == str(first)
    assert request.typed["handoff_to"] == str(stale)
    assert first.is_file() and not stale.exists()


def test_a_hand_off_place_that_cant_be_made_fails_that_job_not_the_tick(
        usage, brief, tmp_path, monkeypatch):
    write_rotation(("a1", HARNESS_A, 2))
    job = add(brief, tmp_path, "--id", "j")
    conn = store.connect()
    try:
        queue_store.update(conn, job.seq, state="launching", request_id="rid-1",
                           entry="a1", runs=[{"n": 1, "request_id": "rid-1",
                                              "entry": "a1", "harness": HARNESS_A}])
    finally:
        conn.close()
    add(brief, tmp_path, "--id", "k")
    real = tick.clear_handoff

    def refuse(job, run):
        if job.job_id == "j":
            raise PermissionError("access denied")
        return real(job, run)

    monkeypatch.setattr(tick, "clear_handoff", refuse)
    launcher = Launcher()
    run_tick(usage, launcher)
    assert (find("j").state, find("j").reason) == ("failed", "handoff-folder")
    assert find("k").state == "running"
    assert [r.request_id for r in launcher.requests] == [find("k").request_id]
    run_tick(usage, launcher)
    assert find("j").state == "failed"


# -- pre-merge's git -----------------------------------------------------------------------


def _two_branch_repo(tmp_path, *, conflict: bool = False):
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    git(repo_dir, "init", "-q", "-b", "main")
    git(repo_dir, "config", "user.name", "t")
    git(repo_dir, "config", "user.email", "t@t")
    (repo_dir / "same.txt").write_text("base\n")
    git(repo_dir, "add", "same.txt")
    git(repo_dir, "commit", "-q", "-m", "base")
    git(repo_dir, "checkout", "-q", "-b", "topic")
    (repo_dir / "same.txt").write_text("topic\n")
    git(repo_dir, "commit", "-q", "-am", "topic")
    git(repo_dir, "checkout", "-q", "-b", "other", "main")
    (repo_dir / "other.txt").write_text("other\n")
    git(repo_dir, "add", "other.txt")
    git(repo_dir, "commit", "-q", "-m", "other")
    git(repo_dir, "checkout", "-q", "main")
    if conflict:
        (repo_dir / "same.txt").write_text("main\n")
        git(repo_dir, "commit", "-q", "-am", "main")
    return repo_dir


def test_a_pre_merge_an_earlier_try_left_is_aborted_and_made_again(tmp_path):
    repo_dir = _two_branch_repo(tmp_path)
    assert tick.pre_merge(str(repo_dir), ["topic"]) is None
    merging = tick._merge_head(str(repo_dir))
    assert merging == [tick._git(str(repo_dir), "rev-parse", "topic")]
    assert tick.pre_merge(str(repo_dir), ["topic"]) is None
    assert tick._merge_head(str(repo_dir)) == merging
    # Another merge in progress is not this job's: left alone, and the job fails.
    words = tick.pre_merge(str(repo_dir), ["other"])
    assert words and tick._merge_head(str(repo_dir)) == merging


def test_a_pre_merge_ref_that_starts_with_a_dash_never_reaches_git(tmp_path):
    repo_dir = _two_branch_repo(tmp_path)
    assert "starts with '-'" in tick.pre_merge(str(repo_dir), ["-s", "ours"])
    assert tick._merge_head(str(repo_dir)) == []


def test_a_pre_merge_past_its_bound_is_stopped_and_aborted(tmp_path):
    repo_dir = _two_branch_repo(tmp_path, conflict=True)
    slow = f'"{Path(sys.executable).as_posix()}" -c "import time; time.sleep(8)"'
    git(repo_dir, "config", "merge.slow.driver", slow)
    (repo_dir / ".git" / "info" / "attributes").write_text("* merge=slow\n")
    head = tick._git(str(repo_dir), "rev-parse", "HEAD")
    words = tick.pre_merge(str(repo_dir), ["topic"], wait_s=1)
    assert words and "still running after 1 s" in words
    assert not (repo_dir / ".git" / "index.lock").exists()
    assert tick._merge_head(str(repo_dir)) == []
    assert tick._git(str(repo_dir), "rev-parse", "HEAD") == head
    assert (repo_dir / "same.txt").read_text() == "main\n"


def test_the_queue_s_git_starts_are_given_this_process_s_env(tmp_path, monkeypatch):
    """The status read, the merge and its abort each start git through the core's call
    with this process's environment, git's own variables apart, so the repo's own
    drivers and hooks see what git alone gives them."""
    repo_dir = _two_branch_repo(tmp_path, conflict=True)
    monkeypatch.setenv("QUEUE_MERGE_NOTE", "from-the-job")
    seen: list[tuple[list[str], object]] = []
    real = proc.run

    def run(argv, *args, **kwargs):
        if Path(str(argv[0])).stem.lower() == "git":
            seen.append((list(argv), kwargs.get("env")))
        return real(argv, *args, **kwargs)

    monkeypatch.setattr(proc, "run", run)
    assert tick.pre_merge(str(repo_dir), ["topic"]) is None
    assert tick.pre_merge(str(repo_dir), ["topic"]) is None
    assert tick.uncommitted(str(repo_dir)) is not None
    started = [argv for argv, _ in seen]
    assert any("status" in argv for argv in started)
    assert any(argv[3:5] == ["merge", "--no-ff"] for argv in started)
    assert any(argv[3:5] == ["merge", "--abort"] for argv in started)
    assert all(env["QUEUE_MERGE_NOTE"] == "from-the-job" for _, env in seen), seen


def test_a_merge_driver_of_the_repo_runs_in_the_queue_s_merge(tmp_path, monkeypatch):
    repo_dir = _two_branch_repo(tmp_path, conflict=True)
    seen = tmp_path / "driver-saw.txt"
    monkeypatch.setenv("QUEUE_MERGE_NOTE", "from-the-job")
    record = (f'"{Path(sys.executable).as_posix()}" -c "import os, pathlib; '
              f"pathlib.Path(r'{seen.as_posix()}').write_text(os.environ['QUEUE_MERGE_NOTE'])\"")
    git(repo_dir, "config", "merge.record.driver", record)
    (repo_dir / ".git" / "info" / "attributes").write_text("* merge=record\n")
    assert tick.pre_merge(str(repo_dir), ["topic"]) is None
    assert seen.read_text() == "from-the-job"
    assert tick._merge_head(str(repo_dir)) == [tick._git(str(repo_dir), "rev-parse", "topic")]


@pytest.mark.skipif(sys.platform != "win32", reason="the lookup differs on Windows only")
def test_a_merge_driver_that_runs_a_script_of_the_repo_by_name_runs_in_the_queue_s_merge(
        tmp_path):
    """From a process of Moxi's own, the queue's merge runs a driver of the repo's that
    starts a script lying in the repo by its bare name, as git alone runs it."""
    repo_dir = _two_branch_repo(tmp_path, conflict=True)
    (repo_dir / "madeupdriver.cmd").write_text("@echo ran>driver-ran.txt\r\n@exit /b 0\r\n")
    driver = (f'"{Path(sys.executable).as_posix()}" -P -c "import subprocess, sys; '
              "sys.exit(subprocess.run('madeupdriver', shell=True).returncode)\"")
    git(repo_dir, "config", "merge.record.driver", driver)
    (repo_dir / ".git" / "info" / "attributes").write_text("* merge=record\n")
    code = ("import sys\nimport moxi\nfrom moxi_launcher import tick\n"
            "sys.exit(0 if tick.pre_merge(sys.argv[1], ['topic']) is None else 4)\n")
    env = {name: value for name, value in os.environ.items()
           if name.upper() != "NODEFAULTCURRENTDIRECTORYINEXEPATH"}
    done = subprocess.run([sys.executable, "-P", "-c", code, str(repo_dir)],
                          capture_output=True, text=True, timeout=120, env=env)
    assert done.returncode == 0, done.stderr
    assert (repo_dir / "driver-ran.txt").exists()

# -- two launches from one name sequence in one tick -----------------------------------------


class NamingLauncher(Launcher):
    """`Launcher`, with the row holding the comms name its preset resolves to, as
    `api.launch` writes it: the run has not bound it in comms yet."""

    def __call__(self, request, *, env=None):
        self.requests.append(request)
        resolved = presets.resolve(request, env=env)
        conn = store.connect()
        try:
            store.insert(conn, request_id=request.request_id, by="queue",
                         harness=request.typed["harness"], target=request.typed["target"],
                         cwd=request.cwd, values={}, argv=["x"], env={}, posture="go",
                         session_id=str(uuid.uuid4()), identity=resolved.identity,
                         scope=resolved.scope)
            targets._on_started(conn, request.request_id, os.getpid())
        finally:
            conn.close()
        return SimpleNamespace(state="started", target=request.typed["target"],
                               reason=None)


def test_two_launches_in_one_tick_on_one_name_sequence_take_two_names(usage, brief, tmp_path,
                                                                      monkeypatch):
    from moxi_launcher import slots

    def identity_state(name, scope=None, *, timeout_s=2.0):
        # Every name is free: neither run has bound its name in comms yet.
        return SimpleNamespace(qualified=name, state="free", holder=None, module=None,
                               reason=None, registered=False)

    comms_api = SimpleNamespace(identity_state=identity_state,
                                HEADLESS=frozenset({HARNESS_A}))
    monkeypatch.setattr(slots, "links", lambda name: name == "comms")
    monkeypatch.setattr(presets, "comms_api", lambda: comms_api)
    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(f'[project.crew]\nharness = "{HARNESS_A}"\n\n'
                    f'[rotation.x]\nharness = "{HARNESS_A}"\nmax_running = 2\n'
                    'preset = "project.crew"\n' + RULE.format(name="x"))
    add(brief, tmp_path, "--id", "one")
    add(brief, tmp_path, "--id", "two")
    launcher = NamingLauncher()
    run_tick(usage, launcher)
    assert (find("one").state, find("two").state) == ("running", "running")
    conn = store.connect()
    try:
        names = [store.get(conn, r.request_id).identity for r in launcher.requests]
    finally:
        conn.close()
    assert names == ["crew-lead", "crew-helper"]


def test_a_slot_runs_waiter_calls_its_watch_with_the_row_while_the_run_lives(
        usage, brief, tmp_path, monkeypatch):
    monkeypatch.setattr(tick, "start_slot_waiter", lambda request_id, **kw: None)
    monkeypatch.setattr(tick, "slot_server_answers", lambda row: True)
    job = launched(usage, brief, tmp_path, "--target", "slot")
    harness = sleeper()
    try:
        as_harness(job.request_id, harness, bound=600)
        made, seen = [], []

        def watch(conn, request_id):
            made.append(request_id)

            def call(row):
                seen.append((row.request_id, row.pid))
                harness.kill()
                harness.wait(timeout=30)
            return call

        assert tick.follow_slot(job.request_id, db=str(store.path()), poll_s=0.05,
                                watch=watch) == codes.OK
    finally:
        if harness.poll() is None:
            harness.kill()
            harness.wait(timeout=30)
    assert made == [job.request_id]
    assert seen == [(job.request_id, harness.pid)]
    assert len(_ended(job.request_id)) == 1


def test_a_ticks_event_and_job_reads_do_not_grow_with_the_ended_jobs_it_keeps(
        usage, brief, tmp_path, monkeypatch):
    """A tick parses the same queue rows however many ended jobs the store keeps."""
    write_rotation(("a", HARNESS_A, 1))
    usage.full.add(HARNESS_A)
    parsed = {"events": 0, "jobs": 0}
    real_event, real_job = queue_store._event, queue_store._job

    def event(row):
        parsed["events"] += 1
        return real_event(row)

    def job(row):
        parsed["jobs"] += 1
        return real_job(row)

    def one_tick() -> tuple[int, int]:
        run_tick(usage)
        with monkeypatch.context() as counting:
            counting.setattr(queue_store, "_event", event)
            counting.setattr(queue_store, "_job", job)
            parsed.update(events=0, jobs=0)
            run_tick(usage)
        return parsed["events"], parsed["jobs"]

    for n in range(3):
        add(brief, tmp_path, "--id", f"w{n}", "--harness", HARNESS_A)
    few = one_tick()
    for n in range(40):
        add(brief, tmp_path, "--id", f"old{n}", "--harness", HARNESS_A)
        queue.remove(f"old{n}")
    many = one_tick()
    # Events: none more. Jobs: one read of the table at most (the round pull's, which
    # keeps ended jobs' steps), never one per walked job or entry.
    assert many[0] == few[0] and many[1] - few[1] <= 40


# -- a Muse lane whose runs bill the person's own key -------------------------------------


def muse_lane(monkeypatch, *, is_on: bool, key: str | None, plan: str | None = None) -> None:
    write_rotation(("m1", "muse", 1))
    if plan is not None:
        text = presets.path().read_text()
        presets.path().write_text(text.replace("[rotation.m1.limit]\n",
                                               f'[rotation.m1.limit]\nplan = "{plan}"\n'))
    config.set_value("launcher", "muse.use_api_key", value=is_on, by="test")
    if key is None:
        monkeypatch.delenv("META_API_KEY", raising=False)
    else:
        monkeypatch.setenv("META_API_KEY", key)


def record_own_key(request_id: str) -> None:
    """Record the launch as one that billed the person's key."""
    conn = store.connect()
    try:
        conn.execute("UPDATE launches SET values_json = ? WHERE request_id = ?",
                     (json.dumps({"own_key": {"name": "META_API_KEY", "line": "x"}}),
                      request_id))
        conn.commit()
    finally:
        conn.close()


@pytest.mark.parametrize("is_on, key, plan, starts", [
    (True, "k", None, True),
    (True, None, None, False),
    (False, "k", None, False),
    (True, "k", "codex", False),
], ids=["on", "no-key", "off", "another-plan"])
def test_the_plans_limits_hold_a_muse_lane_unless_its_runs_bill_the_key(
        usage, brief, tmp_path, monkeypatch, is_on, key, plan, starts):
    muse_lane(monkeypatch, is_on=is_on, key=key, plan=plan)
    usage.full = {"muse", "codex"}
    add(brief, tmp_path, "--id", "j", "--harness", "muse")
    run_tick(usage)
    job = find("j")
    assert (job.state == "running") is starts, (job.state, job.reason)
    if not starts:
        assert job.reason.startswith("no-room m1")


@pytest.mark.parametrize("is_billed", [True, False])
def test_only_a_run_on_the_account_is_cut_off_by_muses_limit(
        usage, brief, tmp_path, monkeypatch, is_billed):
    muse_lane(monkeypatch, is_on=False, key=None)
    add(brief, tmp_path, "--id", "j", "--harness", "muse")
    run_tick(usage)
    job = find("j")
    assert job.state == "running", (job.state, job.reason)
    if is_billed:
        record_own_key(job.request_id)
    usage.at_limit = {"muse"}
    usage.full = {"muse"}
    end_row(job.request_id, 1)
    run_tick(usage)
    outcome = find("j").runs[0]["end"]["outcome"]
    assert (outcome == "cut-off") is not is_billed, outcome


@pytest.mark.parametrize("is_billed", [True, False])
def test_only_a_run_on_the_account_is_asked_about_muses_wrap_mark(
        usage, brief, tmp_path, monkeypatch, is_billed):
    muse_lane(monkeypatch, is_on=False, key=None)
    with presets.path().open("a") as fh:
        fh.write('wrap_marks = [{ window = "5h", percent = 95 }]\n')
    add(brief, tmp_path, "--id", "j", "--harness", "muse")
    run_tick(usage)
    job = find("j")
    assert job.state == "running", (job.state, job.reason)
    if is_billed:
        record_own_key(job.request_id)
    usage.asked.clear()
    run_tick(usage)
    assert find("j").state == "running"
    assert ("muse" in usage.asked) is not is_billed


# -- a sign-out and an entry with no limit marks ----------------------------------------


def test_signed_out_holds_a_queue_entry_with_no_limit_marks_through_tick(
        brief, tmp_path):
    """A queue entry with no limit marks asks usage and holds only on signed-out."""
    main = tmp_path / "accounts" / "main"
    config.set_value("moxi", "accounts", [
        {"id": "main", "harness": "claude", "name": "Main", "home": str(main),
         "default": True},
    ], by="test")
    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text('[rotation.a1]\nharness = "claude"\n')
    add(brief, tmp_path, "--id", "j", "--harness", "claude")

    class SigninUsage(Usage):
        def __init__(self, reason: str, *, has_room: bool) -> None:
            super().__init__()
            self._reason = reason
            self._has_room = has_room

        def room(self, harness, rule, *, usage_account=None):
            self.asked_accounts.append(usage_account)
            self.asked.append(harness)
            return {"has_room": self._has_room, "wrap": False, "reason": self._reason,
                    "why": "Main (main) is signed out, so there is no room."}

    launcher = Launcher()
    signed_out = SigninUsage("signed-out", has_room=False)
    run_tick(signed_out, launcher)
    job = find("j")
    assert job.state == "waiting" and launcher.requests == []
    assert signed_out.asked_accounts == ["main"]
    assert "signed-out" in (job.reason or "") or "signed out" in (job.reason or "")

    # A usage-percentage answer never holds a no-marks entry.
    pct_only = SigninUsage("at-mark", has_room=False)
    run_tick(pct_only, launcher)
    assert find("j").state == "running" and len(launcher.requests) == 1


def test_signed_out_in_real_usage_store_holds_no_marks_queue_entry_until_aged_out(
        brief, tmp_path, monkeypatch):
    """End-to-end: a recent signed-out in usage's store holds a no-marks queue entry."""
    import subprocess
    import sys
    import time

    from moxi_dev.testing import console_script

    pytest.importorskip("moxi_usage.api", reason="usage is not installed")
    usage_api = modules.load("usage", interface=15).api

    main = tmp_path / "accounts" / "main"
    config.set_value("moxi", "accounts", [
        {"id": "main", "harness": "claude", "name": "Main", "home": str(main),
         "default": True},
    ], by="test")
    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text('[rotation.a1]\nharness = "claude"\n')
    add(brief, tmp_path, "--id", "j", "--harness", "claude")

    # The person's own command reads the sign-in, from a claude that is signed out.
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    console_script(bin_dir, "claude",
                   "import sys\nprint('{\"loggedIn\": false}')\nsys.exit(1)\n")
    monkeypatch.setenv("PATH", os.pathsep.join((str(bin_dir), os.environ["PATH"])))
    subprocess.run([sys.executable, "-m", "moxi", "usage", "accounts"], check=True,
                   capture_output=True, timeout=60)
    assert usage_api.signin_states()["main"].state == "signed-out"

    launcher = Launcher()
    run_tick(usage_api, launcher)
    assert find("j").state == "waiting" and launcher.requests == []

    # Once the stored signed-out read is over two hours old, the entry launches.
    class LaterUsage:
        def __getattr__(self, name):
            return getattr(usage_api, name)

        def room(self, *args, **kwargs):
            return usage_api.room(*args, now=time.time() + 2 * 3600 + 60, **kwargs)

    run_tick(LaterUsage(), launcher)
    assert find("j").state == "running" and len(launcher.requests) == 1
