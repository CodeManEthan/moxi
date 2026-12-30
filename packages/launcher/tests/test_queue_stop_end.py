"""A build job's run past its stop: its waiter ends it once it makes no hand-in progress
for `queue.stop_grace_minutes`, never while a hand-in step runs within its limit, never a
run whose hand-in usage can't see, and never a run of any other job; the hand-off it
writes for a run that wrote none; how such an end settles; the wall clock's
`in_hand_in`; a build job's unmarked run, read from outside; the no-notice text; and the
two settings."""

from __future__ import annotations

import dataclasses
import io
import json
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import modules, proc
from moxi.paths import Layout
from moxi_dev.testing import PROC_WAIT_S, wait_for

from moxi_launcher import (api, catalog, queue, queue_store, round_step, settings, store,
                           targets, tick, waiter, wrapup)
from test_queue_marks import fix_brief
from test_tick import Usage, add, end_at_wall_clock, end_row_dead, find, write_rotation

#: A grace of two minutes, in seconds.
GRACE_MINUTES = 2
GRACE_S = 60.0 * GRACE_MINUTES
#: The listed test command, capped at 170 s, as usage's allowlist test spells it.
CAPPED = ["uv", "run", "--locked", "moxi-dev", "cap", "--", "timeout", "-s", "INT", "-k",
          "30", "170", "uv", "run", "--locked", "pytest", "<work-paths>"]
CAPPED_TEXT = ("uv run --locked moxi-dev cap -- timeout -s INT -k 30 170 uv run --locked "
               "pytest")
CHECK = [["moxi", "rounds", "check"]]


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    monkeypatch.setattr(queue, "_comms_installed", lambda comms: False)
    monkeypatch.setattr(tick, "_settings", lambda: {"queue.enabled": True})
    monkeypatch.setattr(tick, "claude_stable_prefix_supported", lambda: True)


def stop_api():
    return pytest.importorskip("moxi_usage.stop")


def sessions_testing():
    return pytest.importorskip("moxi_sessions.testing")


def fence_env() -> dict[str, str]:
    """This test's own environment, its homes the fence's, as a launch row records it."""
    return dict(os.environ)


class Launcher:
    """The launcher's `launch`: writes the row with this test's homes and, for a marked
    run, the queue stop's stamps; starts nothing. The row's pid is this process."""

    def __init__(self, *, session_id: bool = True) -> None:
        self.requests: list = []
        self.session_id = session_id

    def __call__(self, request, *, env=None):
        self.requests.append(request)
        stamps = fence_env()
        if request.queue_stop:
            stamps.update({"MOXI_USAGE_STOP_AT": str(request.typed.get("stop_at")),
                           "MOXI_USAGE_STOP_HANDOFF": request.queue_stop,
                           "MOXI_USAGE_STOP_WAY_OUT": "queue"})
            if request.typed.get(catalog.HAND_IN_ROOT):
                stamps["MOXI_USAGE_STOP_ROOT"] = str(request.typed[catalog.HAND_IN_ROOT])
        conn = store.connect()
        try:
            if store.get(conn, request.request_id) is None:
                store.insert(conn, request_id=request.request_id, by="queue",
                             harness=request.typed["harness"],
                             target=request.typed["target"], cwd=request.cwd,
                             values={"handoff_to": request.typed["handoff_to"],
                                     **({waiter.BOUND: request.wall_clock_s}
                                        if request.wall_clock_s else {})},
                             argv=["x"], env=stamps, posture="go",
                             session_id=str(uuid.uuid4()) if self.session_id else None)
                targets._on_started(conn, request.request_id, os.getpid())
        finally:
            conn.close()
        return SimpleNamespace(state="started", target=request.typed["target"],
                               reason=None)


def unmarked(monkeypatch) -> None:
    """Every run launches unmarked, a part of the mark path missing."""
    monkeypatch.setattr(tick, "marks_missing", lambda *a, **k: "usage is not installed")


def build(tmp_path, *, harness: str = "claude", role: str = "build",
          hand_in: bool = True, launcher: Launcher | None = None,
          **asked) -> queue_store.Job:
    """One running job `j` on entry `a1` whose rounds brief names `role`, with its own
    `hand_in_root` when `hand_in`."""
    write_rotation(("a1", harness, 1))
    work = tmp_path / "work" / "j"
    work.mkdir(parents=True, exist_ok=True)
    if hand_in:
        (tmp_path / "hand-in").mkdir(exist_ok=True)
        asked["hand_in_root"] = "hand-in"
    queue.add(queue.Asked(brief_file=str(fix_brief(tmp_path, role)), job_id="j",
                          cwd=str(work), caller_cwd=str(tmp_path), **asked))
    tick.tick(room_api=Usage(), teller=None, launch=launcher or Launcher())
    job = find("j")
    assert job.state == "running"
    return job


def row_of(job: queue_store.Job) -> store.LaunchRow:
    conn = store.connect()
    try:
        return store.get(conn, job.request_id)
    finally:
        conn.close()


class Clock:
    """A monotonic clock and a wall clock a test moves together."""

    def __init__(self, wall: float) -> None:
        self.mono = 0.0
        self.wall = wall

    def at(self, wall: float) -> None:
        self.mono += wrapup.CONTEXT_POLL_S
        self.wall = wall


class FakeUsage:
    """usage at interface 11 as the stop clock asks it: `hand_in` gives `steps`
    (`HandInStep`s) or can't see; `stop_state` reads past the hard mark or the 1x mark
    as the test sets it. Each call is kept."""

    def __init__(self, *, steps=(), seen: bool = True, reason: str | None = None) -> None:
        real = stop_api()
        self.real = real
        self.steps = list(steps)
        self.seen, self.reason = seen, reason
        self.hard = self.one = False
        self.threshold: int | None = 100_000
        self.calls: list = []
        usage = modules.load("usage").api
        for name in ("WARN_AT_ENV", "STOP_WAY_OUT_ENV", "QUEUE_STOP_WAY_OUT",
                     "STOP_HANDOFF_ENV", "STOP_ROOT_ENV"):
            setattr(self, name, getattr(usage, name))

    def hand_in(self, session_id, **kwargs):
        self.calls.append(("hand_in", session_id, kwargs))
        if not self.seen:
            return self.real.HandIn(session_id, kwargs["harness"], seen=False,
                                    reason=self.reason or "the record holds no tool calls")
        return self.real.HandIn(session_id, kwargs["harness"], seen=True,
                                steps=tuple(self.steps))

    def stop_state(self, session_id, **kwargs):
        self.calls.append(("stop_state", session_id, kwargs))
        mark = next(iter(kwargs["stamps"].values()))
        past = self.hard if mark != "1x" else self.one
        return self.real.StopState(session_id, kwargs["harness"], latched=False,
                                   past_mark=past, mark=mark,
                                   threshold=self.threshold if mark == "1x" else None)

    def step(self, call_id, kind, start, end=None, limit_s=None, tool="Bash"):
        self.steps.append(self.real.HandInStep(call_id, tool, kind, start, end, limit_s))


class Raising:
    """usage whose `hand_in` raises."""

    def __init__(self) -> None:
        self.calls = 0

    def hand_in(self, session_id, **kwargs):
        self.calls += 1
        raise RuntimeError("the record went away")


def a_watch(job, clock: Clock, *, usage=None, records=None, slot=False, keep_open=False,
            grace_minutes: int = GRACE_MINUTES, out=None) -> wrapup.Watch:
    conn = store.connect()
    return wrapup.Watch(conn, job.request_id, lock=tick.lock_path(), slot=slot,
                        keep_open=keep_open,
                        settings=lambda: {"queue.enabled": True,
                                          "queue.stop_grace_minutes": grace_minutes},
                        exit_session=lambda rid: SimpleNamespace(exit_code=1, data={}),
                        clock=lambda: clock.mono, wall_clock=lambda: clock.wall,
                        out=out or io.StringIO(), usage=usage, records=records)


def poll(watch: wrapup.Watch, clock: Clock, wall: float):
    """One poll at `wall`; what the watch says is due."""
    clock.at(wall)
    watch(row_of(find("j")))
    return watch.stop_due()


def latched_at(monkeypatch, at: float) -> None:
    """Every run reads as one whose queue stop fired at `at`."""
    monkeypatch.setattr(tick, "marks_fired", lambda row, end: tick.MarksFired(None, at))


# -- what a build job is --------------------------------------------------------------------


def test_a_build_job_is_a_build_or_fix_brief_with_its_own_hand_in_root(tmp_path):
    write_rotation(("a1", "claude", 1))
    (tmp_path / "hand-in").mkdir()
    for role in ("build", "fix"):
        job = queue_store.Job(**{**_job_fields(), "brief": fix_brief(tmp_path, role)
                                 .read_text(), "settings": {"hand_in_root": "/x"}})
        assert round_step.is_build_job(job) is True
    check = queue_store.Job(**{**_job_fields(), "brief": fix_brief(tmp_path, "check")
                               .read_text(), "settings": {"hand_in_root": "/x"}})
    plain = queue_store.Job(**{**_job_fields(), "brief": fix_brief(tmp_path, "build")
                               .read_text(), "settings": {}})
    assert round_step.is_build_job(check) is False
    assert round_step.is_build_job(plain) is False


def _job_fields() -> dict:
    fields = {f.name: None for f in dataclasses.fields(queue_store.Job)}
    fields.update(seq=1, job_id="j", settings={}, runs=(), brief="", work="build")
    return fields


@pytest.mark.parametrize("case", ["no-hand-in-root", "round-stamp-no-row", "check",
                                  "command", "fork-base-build"])
def test_a_run_of_a_job_that_is_no_build_job_gets_no_stop_clock(
        tmp_path, monkeypatch, case):
    usage = FakeUsage()
    clock = Clock(time.time())
    if case == "no-hand-in-root":
        job = build(tmp_path, hand_in=False)
    elif case == "round-stamp-no-row":
        # The tick stamps a marked round job's confirmed round folder by itself; the job
        # carries no hand_in_root of its own.
        (tmp_path / "round").mkdir()
        monkeypatch.setattr(round_step, "rounds_api", lambda: SimpleNamespace(
            round_data=lambda name: {tick._ROUND_DIR_FIELD: str(tmp_path / "round")}))
        job = build(tmp_path, hand_in=False)
        assert "hand_in_root" not in job.settings and tick._round_stop_stamp(job)
    elif case == "check":
        write_rotation(("a1", "claude", 1))
        path = fix_brief(tmp_path, "check")
        add(path, tmp_path, "--id", "j")
        tick.tick(room_api=Usage(), teller=None, launch=Launcher())
        job = find("j")
    elif case == "command":
        write_rotation(("a1", "claude", 1))
        said = queue.add(queue.Asked(command=True, argv=[sys.executable, "-c", "pass"],
                                     job_id="j", caller_cwd=str(tmp_path)))
        job = find(said.data["job"]["job_id"])
        assert job.is_command and round_step.is_build_job(job) is False
    else:
        job = build(tmp_path)
        conn = store.connect()
        try:
            # A fork base's build carries no hand_in_root of its own.
            settings_ = {k: v for k, v in job.settings.items() if k != "hand_in_root"}
            queue_store.update(conn, job.seq, settings={**settings_,
                                                        "base": {"entry": "a1", "id": 1}})
        finally:
            conn.close()
        job = find("j")
    latched_at(monkeypatch, clock.wall)
    if job.request_id is None:
        assert round_step.is_build_job(job) is False
        return
    watch = a_watch(job, clock, usage=usage)
    assert watch.stop_clock is None
    for minutes in range(1, 30):
        assert poll(watch, clock, clock.wall + 60 * minutes) is None
    assert usage.calls == []


# -- the clock ----------------------------------------------------------------------------


def test_a_latched_run_that_only_reads_is_ended_one_grace_after_its_latch(
        tmp_path, monkeypatch):
    job = build(tmp_path)
    at = time.time()
    latched_at(monkeypatch, at)
    usage = FakeUsage()  # seen, no steps: only Read calls
    clock = Clock(at)
    watch = a_watch(job, clock, usage=usage)
    assert poll(watch, clock, at + 60) is None
    assert poll(watch, clock, at + GRACE_S - 1) is None
    due = poll(watch, clock, at + GRACE_S)
    assert due["cause"] == waiter.STOP_IDLE == "stop-idle"
    stop_end = due["stop_end"]
    assert stop_end["idle_s"] == GRACE_S and stop_end["grace_minutes"] == GRACE_MINUTES
    assert stop_end["latched_at"] == wrapup._stamp(at) and stop_end["stub"] is False


def test_a_step_longer_than_the_grace_holds_the_clock_to_its_end(tmp_path, monkeypatch):
    job = build(tmp_path)
    at = time.time()
    latched_at(monkeypatch, at)
    usage = FakeUsage()
    usage.step("c1", "check", at + 10, limit_s=3600.0)
    clock = Clock(at)
    watch = a_watch(job, clock, usage=usage)
    for wall in (at + 300, at + 900, at + 1800):
        assert poll(watch, clock, wall) is None
    usage.steps[0] = usage.real.HandInStep("c1", "Bash", "check", at + 10, at + 2000, 3600.0)
    assert poll(watch, clock, at + 2000 + GRACE_S - 1) is None
    assert poll(watch, clock, at + 2000 + GRACE_S)["stop_end"]["idle_s"] == GRACE_S


@pytest.mark.parametrize(("kind", "limit_s", "ends_after"), [
    ("command", 170.0, 170.0 + GRACE_S),
    ("write", None, 2 * GRACE_S),
])
def test_a_step_whose_result_never_lands_ends_the_run_one_limit_and_a_grace_after_it(
        tmp_path, monkeypatch, kind, limit_s, ends_after):
    job = build(tmp_path)
    at = time.time()
    latched_at(monkeypatch, at)
    usage = FakeUsage()
    start = at + 30
    usage.step("c1", kind, start, None, limit_s, tool="Bash" if kind == "command" else "Write")
    clock = Clock(at)
    watch = a_watch(job, clock, usage=usage)
    assert poll(watch, clock, start + ends_after - 1) is None
    assert poll(watch, clock, start + ends_after)["cause"] == waiter.STOP_IDLE


def test_a_step_with_no_start_time_counts_from_the_first_poll_that_saw_it(
        tmp_path, monkeypatch):
    job = build(tmp_path)
    at = time.time()
    latched_at(monkeypatch, at)
    usage = FakeUsage()
    clock = Clock(at)
    watch = a_watch(job, clock, usage=usage)
    assert poll(watch, clock, at + 60) is None
    usage.step("c1", "write", None, tool="Write")
    seen = at + 100
    assert poll(watch, clock, seen) is None
    assert poll(watch, clock, seen + 2 * GRACE_S - 1) is None
    assert poll(watch, clock, seen + 2 * GRACE_S)["cause"] == waiter.STOP_IDLE


@pytest.mark.parametrize("seen_reason", ["the record holds no tool calls",
                                         "usage can't tell muse's tool calls apart",
                                         "usage can't tell grok's tool calls apart"])
def test_a_run_whose_hand_in_cant_be_seen_is_never_ended_here(
        tmp_path, monkeypatch, seen_reason):
    job = build(tmp_path)
    at = time.time()
    latched_at(monkeypatch, at)
    usage = FakeUsage(seen=False, reason=seen_reason)
    clock = Clock(at)
    out = io.StringIO()
    watch = a_watch(job, clock, usage=usage, out=out)
    for minutes in range(1, 120, 7):
        assert poll(watch, clock, at + 60 * minutes) is None
    said = [line for line in watch.lines if seen_reason in line]
    assert len(said) == 1 and "runs to its wall clock" in said[0]


def test_an_unlatched_run_is_never_ended_and_its_record_never_read(tmp_path, monkeypatch):
    job = build(tmp_path)
    latched_at(monkeypatch, None)
    usage = FakeUsage()
    clock = Clock(time.time())
    watch = a_watch(job, clock, usage=usage)
    for minutes in range(1, 60, 5):
        assert poll(watch, clock, clock.wall + 60 * minutes) is None
    assert usage.calls == []


def test_the_clock_reads_only_once_each_poll_interval(tmp_path, monkeypatch):
    job = build(tmp_path)
    at = time.time()
    latched_at(monkeypatch, at)
    usage = FakeUsage()
    clock = Clock(at)
    watch = a_watch(job, clock, usage=usage)
    watch(row_of(job))
    watch(row_of(job))
    assert len(usage.calls) == 1
    clock.at(at + 30)
    watch(row_of(job))
    assert len(usage.calls) == 2


def test_a_reading_that_raises_is_one_line_and_the_waiter_goes_on(tmp_path, monkeypatch):
    job = build(tmp_path)
    at = time.time()
    latched_at(monkeypatch, at)
    usage = Raising()
    clock = Clock(at)
    watch = a_watch(job, clock, usage=usage)
    for minutes in range(1, 40, 3):
        assert poll(watch, clock, at + 60 * minutes) is None
    assert usage.calls > 3
    said = [line for line in watch.lines if "the record went away" in line]
    assert said == ["stop clock unread: RuntimeError: the record went away"]


def test_usage_without_the_hand_in_reading_starts_no_clock(tmp_path, monkeypatch):
    job = build(tmp_path)
    at = time.time()
    latched_at(monkeypatch, at)
    clock = Clock(at)
    watch = a_watch(job, clock, usage=SimpleNamespace(WARN_AT_ENV="MOXI_USAGE_WARN_AT"))
    for minutes in range(1, 40, 3):
        assert poll(watch, clock, at + 60 * minutes) is None
    assert sum("usage offers no hand-in reading" in line for line in watch.lines) == 1


def test_the_switch_off_and_a_wrap_up_change_nothing_about_the_clock(tmp_path, monkeypatch):
    job = build(tmp_path)
    at = time.time()
    latched_at(monkeypatch, at)
    clock = Clock(at)
    conn = store.connect()
    watch = wrapup.Watch(conn, job.request_id, lock=tick.lock_path(), slot=False,
                         keep_open=False,
                         settings=lambda: {"queue.enabled": False,
                                           "queue.on_switch_off": "finish",
                                           "queue.stop_grace_minutes": GRACE_MINUTES},
                         clock=lambda: clock.mono, wall_clock=lambda: clock.wall,
                         out=io.StringIO(), usage=FakeUsage())
    assert poll(watch, clock, at + GRACE_S - 1) is None
    assert poll(watch, clock, at + GRACE_S)["cause"] == waiter.STOP_IDLE


def test_the_grace_is_read_at_each_poll(tmp_path, monkeypatch):
    job = build(tmp_path)
    at = time.time()
    latched_at(monkeypatch, at)
    clock = Clock(at)
    grace = {"minutes": 60}
    conn = store.connect()
    watch = wrapup.Watch(conn, job.request_id, lock=tick.lock_path(), slot=False,
                         keep_open=False,
                         settings=lambda: {"queue.enabled": True,
                                           "queue.stop_grace_minutes": grace["minutes"]},
                         clock=lambda: clock.mono, wall_clock=lambda: clock.wall,
                         out=io.StringIO(), usage=FakeUsage())
    assert poll(watch, clock, at + 600) is None
    grace["minutes"] = 5
    assert poll(watch, clock, at + 660)["stop_end"]["grace_minutes"] == 5


# -- a real record and a real latch ---------------------------------------------------------


def usage_config(text: str) -> None:
    path = Layout("usage").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def claude_record(row: store.LaunchRow, work: Path):
    """The run's own transcript under the root the launcher reads for its row."""
    root = api.session_roots(row)["claude"]
    t = sessions_testing().ClaudeTranscript(root, session_id=row.session_id, cwd=str(work))
    return t


@pytest.mark.parametrize("mark", ["1.5x", "commit", "1x"])
def test_a_latch_from_the_hard_mark_a_commit_or_a_compaction_starts_the_clock(
        tmp_path, mark):
    stop = stop_api()
    job = build(tmp_path)
    row = row_of(job)
    at = time.time()
    # usage writes the same latch for each cause, naming the mark that caused it.
    assert stop.latch("claude", row.session_id, mark=mark, tokens=300_000,
                      threshold=250_000, model="claude-opus-5-5", at=at,
                      purpose=stop.QUEUE, env=api.launch_env(row))
    usage = FakeUsage()
    clock = Clock(at)
    watch = a_watch(job, clock, usage=usage)
    assert poll(watch, clock, at + GRACE_S - 1) is None
    assert usage.calls, watch.lines
    due = poll(watch, clock, at + GRACE_S)
    assert due["stop_end"]["latched_at"] == wrapup._stamp(at)


def test_a_hand_in_of_tests_a_check_and_a_report_holds_the_clock_until_idle(tmp_path):
    """Three listed test runs of 170 s back to back, then `moxi rounds check`, then a
    report write, read from the run's own record by usage."""
    stop = stop_api()
    usage_config("[stop]\nallow_commands = " + json.dumps([CAPPED, *CHECK]) + "\n")
    job = build(tmp_path)
    row = row_of(job)
    work = Path(job.runs[-1]["cwd"])
    report = tmp_path / "hand-in" / "build-report.md"
    at = time.time()
    assert stop.latch("claude", row.session_id, mark="1.5x", tokens=300_000,
                      threshold=250_000, model="claude-opus-5-5", at=at,
                      purpose=stop.QUEUE, env=api.launch_env(row))
    t = claude_record(row, work)
    t.clock = at - 5
    t.user("go")
    plan = []
    begin = at + 10
    for n in range(3):
        plan.append((begin, f"t{n}", "Bash", {"command": f"{CAPPED_TEXT} tests"}, 170))
        begin += 170 + 20
    plan.append((begin + 40, "check", "Bash", {"command": "moxi rounds check"}, 100))
    write_at = begin + 40 + 100 + 60
    plan.append((write_at, "report", "Write", {"file_path": str(report), "content": "x"}, 1))
    last_end = write_at + 1
    events = []
    for start, call_id, tool, tool_input, took in plan:
        events.append((start, "use", call_id, tool, tool_input))
        events.append((start + took, "result", call_id, None, None))
    events.sort(key=lambda e: e[0])
    written = []

    def upto(wall: float) -> None:
        for event in events:
            if event[0] > wall or event in written:
                continue
            t.clock = event[0]
            if event[1] == "use":
                t.request().tool_use(event[3], event[4], call_id=event[2])
            else:
                t.tool_result(event[2], "ok")
            written.append(event)
        t.write()

    clock = Clock(at)
    watch = a_watch(job, clock)
    wall = at + 60
    while wall < last_end + GRACE_S - 1:
        upto(wall)
        assert poll(watch, clock, wall) is None, (wall - at, watch.lines)
        wall += 60
    upto(last_end + GRACE_S - 1)
    assert poll(watch, clock, last_end + GRACE_S - 1) is None, watch.lines
    due = poll(watch, clock, last_end + GRACE_S)
    assert due is not None, watch.lines
    assert due["stop_end"]["idle_s"] == pytest.approx(GRACE_S, abs=1)


# -- a build job's unmarked run --------------------------------------------------------------


def test_an_unmarked_build_run_records_its_marks_apart_from_marks(tmp_path, monkeypatch):
    unmarked(monkeypatch)
    job = build(tmp_path)
    run = job.runs[-1]
    assert "marks" not in run and run["marks_missing"] == "usage is not installed"
    assert run[tick.OUTSIDE_MARKS] == {"warn_at": "1x", "stop_at": "1.5x"}
    assert tick._run_mark_choice(run).marked is False


def test_codexs_outside_hard_mark_is_its_queue_stop(tmp_path, monkeypatch):
    unmarked(monkeypatch)
    job = build(tmp_path, harness="codex", launcher=Launcher(session_id=False))
    assert job.runs[-1][tick.OUTSIDE_MARKS] == {"warn_at": "1x",
                                                "stop_at": tick.queue_stop_at("codex")}
    assert tick.queue_stop_at("codex") == "2.5x"


def test_a_marked_run_and_a_run_of_another_job_record_no_outside_marks(
        tmp_path, monkeypatch):
    job = build(tmp_path)
    assert "marks" in job.runs[-1] and tick.OUTSIDE_MARKS not in job.runs[-1]


def test_an_unmarked_run_is_latched_from_outside_at_its_hard_mark(tmp_path, monkeypatch):
    unmarked(monkeypatch)
    job = build(tmp_path)
    usage = FakeUsage()
    at = time.time()
    clock = Clock(at)
    watch = a_watch(job, clock, usage=usage)
    assert poll(watch, clock, at + 60) is None
    assert not [c for c in usage.calls if c[0] == "hand_in"]
    hard = [c for c in usage.calls if c[0] == "stop_state"][0][2]
    assert hard["stamps"] == {usage.WARN_AT_ENV: "1.5x"}
    usage.hard = True
    latch = at + 120
    assert poll(watch, clock, latch) is None
    [(_, _, asked)] = [c for c in usage.calls if c[0] == "hand_in"]
    stamps = asked["stamps"]
    assert stamps[usage.STOP_WAY_OUT_ENV] == usage.QUEUE_STOP_WAY_OUT
    assert stamps[usage.STOP_HANDOFF_ENV] == row_of(job).values["handoff_to"]
    assert stamps[usage.STOP_ROOT_ENV] == job.settings["hand_in_root"]
    assert poll(watch, clock, latch + GRACE_S - 1) is None
    assert poll(watch, clock, latch + GRACE_S)["stop_end"]["latched_at"] == \
        wrapup._stamp(latch)


@pytest.mark.parametrize("pre_tokens", [150_000, None])
def test_an_unmarked_run_is_latched_by_a_compaction_past_1x(
        tmp_path, monkeypatch, pre_tokens):
    unmarked(monkeypatch)
    job = build(tmp_path)
    row = row_of(job)
    usage = FakeUsage()
    usage.threshold = 120_000
    at = time.time()
    t = claude_record(row, Path(job.runs[-1]["cwd"]))
    t.clock = at
    t.user("go")
    t.write()
    clock = Clock(at)
    watch = a_watch(job, clock, usage=usage)
    usage.one = True  # this poll reads the run past 1x
    assert poll(watch, clock, at + 60) is None
    usage.one = False
    if pre_tokens is None:
        t.system("compact_boundary", content="Conversation compacted", level="info",
                 isMeta=False, compactMetadata={"trigger": "auto"})
    else:
        t.compaction(pre_tokens=pre_tokens)
    t.write()
    latch = at + 120
    assert poll(watch, clock, latch) is None
    assert [c for c in usage.calls if c[0] == "hand_in"], watch.lines
    assert poll(watch, clock, latch + GRACE_S)["cause"] == waiter.STOP_IDLE


def test_a_compaction_with_no_count_and_no_earlier_1x_reading_latches_nothing(
        tmp_path, monkeypatch):
    unmarked(monkeypatch)
    job = build(tmp_path)
    row = row_of(job)
    usage = FakeUsage()
    at = time.time()
    t = claude_record(row, Path(job.runs[-1]["cwd"]))
    t.clock = at
    t.user("go")
    t.system("compact_boundary", content="Conversation compacted", level="info",
             isMeta=False, compactMetadata={"trigger": "auto"})
    t.compaction(pre_tokens=50_000)
    t.write()
    clock = Clock(at)
    watch = a_watch(job, clock, usage=usage)
    for minutes in range(1, 30, 4):
        assert poll(watch, clock, at + 60 * minutes) is None
    assert not [c for c in usage.calls if c[0] == "hand_in"]


def test_a_compaction_with_no_count_before_the_1x_reading_latches_nothing(
        tmp_path, monkeypatch):
    """Only one that comes after the reading does."""
    unmarked(monkeypatch)
    job = build(tmp_path)
    row = row_of(job)
    usage = FakeUsage()
    at = time.time()

    def compact() -> None:
        t.system("compact_boundary", content="Conversation compacted", level="info",
                 isMeta=False, compactMetadata={"trigger": "auto"})
        t.write()

    t = claude_record(row, Path(job.runs[-1]["cwd"]))
    t.clock = at
    t.user("go")
    compact()
    clock = Clock(at)
    watch = a_watch(job, clock, usage=usage)
    assert poll(watch, clock, at + 60) is None
    usage.one = True  # the run climbs past 1x after it
    for minutes in range(2, 30, 4):
        assert poll(watch, clock, at + 60 * minutes) is None
    assert not [c for c in usage.calls if c[0] == "hand_in"]
    usage.one = False
    compact()
    latch = at + 60 * 40
    assert poll(watch, clock, latch) is None
    assert [c for c in usage.calls if c[0] == "hand_in"], watch.lines
    assert poll(watch, clock, latch + GRACE_S)["cause"] == waiter.STOP_IDLE


class Records:
    """sessions as the stop clock asks it for a row with no session id: `sources`
    lists `entries`."""

    def __init__(self, entries) -> None:
        self.entries = entries
        self.asked: list = []

    def sources(self, harness, *, root=None, modified_since=None):
        self.asked.append((harness, root, modified_since))
        return list(self.entries)


def listed(session_id: str, *, cwd: str, started: float, kind: str = "rollout",
           parent=None):
    source = SimpleNamespace(harness="codex", path=f"/r/{session_id}.jsonl",
                             session_id=session_id, agent_id=None)
    return SimpleNamespace(source=source, kind=kind,
                           header=SimpleNamespace(cwd=cwd, started=started, parent=parent))


@pytest.mark.parametrize("case", ["one", "two", "none"])
def test_a_run_whose_row_names_no_session_is_found_by_where_it_ran_and_its_start(
        tmp_path, monkeypatch, case):
    unmarked(monkeypatch)
    job = build(tmp_path, harness="codex", launcher=Launcher(session_id=False))
    row = row_of(job)
    assert row.session_id is None and row.pid_started is not None
    run_dir = job.runs[-1]["cwd"]
    after = float(row.pid_started) + 5
    entries = [listed("other-folder", cwd=str(tmp_path), started=after),
               listed("before", cwd=run_dir, started=float(row.pid_started) - 100),
               listed("child", cwd=run_dir, started=after, parent="x")]
    if case in ("one", "two"):
        entries.append(listed("mine", cwd=run_dir, started=after))
    if case == "two":
        entries.append(listed("twin", cwd=run_dir, started=after + 1))
    records = Records(entries)
    usage = FakeUsage()
    usage.hard = True
    at = time.time()
    clock = Clock(at)
    watch = a_watch(job, clock, usage=usage, records=records)
    poll(watch, clock, at + 60)
    due = poll(watch, clock, at + 60 + GRACE_S)
    assert records.asked and records.asked[0][2] == float(row.pid_started)
    if case == "one":
        assert due is not None
        assert {c[1] for c in usage.calls} == {"mine"}
        assert all(c[2]["record_path"] == "/r/mine.jsonl" for c in usage.calls)
    else:
        assert due is None and usage.calls == []
        assert sum("fit the run's folder and start" in line for line in watch.lines) == 1


# -- the end in the waiter ------------------------------------------------------------------


class Due:
    """A watch that says its run is due to end past its stop once the child's pid is
    written."""

    def __init__(self, kid_file: Path) -> None:
        self.kid_file = kid_file
        self.asked = 0

    def __call__(self, row) -> None:
        if row is None or row.pid_started is None:
            return
        harness = proc.ProcId(int(row.pid), float(row.pid_started))
        wait_for(lambda: self.kid_file.exists() or not proc.alive(harness),
                 timeout=PROC_WAIT_S, what=f"the child's pid in {self.kid_file}")

    def stop_due(self):
        self.asked += 1
        return {"cause": waiter.STOP_IDLE, "stop_end": {
            "at": store.now(), "latched_at": store.now(), "idle_s": 60.0,
            "grace_minutes": 1, "stub": False}}


FAMILY = ("import os, subprocess, sys, time\n"
          "kid = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'])\n"
          "open(sys.argv[1] + '.part', 'w').write(str(kid.pid))\n"
          "os.replace(sys.argv[1] + '.part', sys.argv[1])\n"
          "time.sleep(120)\n")


def test_a_waiter_ends_an_idle_stopped_runs_whole_tree_and_writes_one_end(tmp_path):
    """On every system: the tree ended, one `ended` event with the cause, and the
    hand-off written for it."""
    db = tmp_path / "launcher.db"
    conn = store.connect(db)
    handoff = tmp_path / "queue" / "1.md"
    store.insert(conn, request_id="r1", by="queue", harness="codex", target="headless",
                 cwd=str(tmp_path), values={"handoff_to": str(handoff)}, argv=["claude"],
                 env={}, posture="")
    kid_file = tmp_path / "kid.pid"
    due = Due(kid_file)
    harness = None
    try:
        code = waiter.run("r1", db=str(db), log=str(tmp_path / "r1.log"), cwd=str(tmp_path),
                          command=[sys.executable, "-c", FAMILY, str(kid_file)],
                          watch=lambda conn_, rid: due)
        assert code == 0
        ended = [e for e in store.events(conn, "r1") if e.kind == waiter.ENDED]
        assert len(ended) == 1
        detail = ended[0].detail
        assert (detail["cause"], detail["by"]) == (waiter.STOP_IDLE, waiter.WAITER)
        assert detail["stop_end"]["stub"] is True
        assert "cause" in detail and detail["cause"] != "memory"
        assert handoff.read_text().startswith("state: left\n")
        row = store.get(conn, "r1")
        harness = proc.ProcId(int(row.pid), float(row.pid_started))
        assert not proc.alive(harness)
        assert kid_file.exists()
        kid = proc.identity(int(kid_file.read_text()))
        wait_for(lambda: kid is None or not proc.alive(kid), timeout=30)
    finally:
        if harness is not None and proc.alive(harness):
            proc.end_tree(harness)
        conn.close()


def test_a_wall_clock_due_at_the_same_poll_wins(tmp_path, monkeypatch):
    ended = []
    monkeypatch.setattr(waiter, "end_at_bound", lambda row, reap=True: ended.append(row))
    monkeypatch.setattr(waiter, "write_stub", lambda *a, **k: None)
    conn = store.connect(tmp_path / "launcher.db")
    store.insert(conn, request_id="r1", by="queue", harness="codex", target="headless",
                 cwd=str(tmp_path), values={waiter.BOUND: 1}, argv=["x"], env={},
                 posture="")
    targets._on_started(conn, "r1", 4242)
    conn.execute("UPDATE launches SET pid_started = 1 WHERE request_id = 'r1'")
    conn.commit()
    codes = iter([None, 0])

    class Both:
        def __call__(self, row):
            pass

        def stop_due(self):
            return {"cause": waiter.STOP_IDLE, "stop_end": {}}

        def in_hand_in(self):
            return True

    detail = waiter.follow(conn, "r1", 4242, status=lambda pid: next(codes),
                           clock=lambda: 10.0, watch=Both())
    assert detail["cause"] == waiter.WALL_CLOCK and detail["in_hand_in"] is True
    assert len(ended) == 1
    conn.close()


def test_a_stop_end_ended_by_sigkill_is_not_read_as_a_memory_kill(tmp_path, monkeypatch):
    monkeypatch.setattr(waiter, "end_at_bound", lambda row, reap=True: None)
    monkeypatch.setattr(waiter, "write_stub", lambda *a, **k: None)
    conn = store.connect(tmp_path / "launcher.db")
    store.insert(conn, request_id="r1", by="queue", harness="codex", target="headless",
                 cwd=str(tmp_path), values={}, argv=["x"], env={}, posture="")
    targets._on_started(conn, "r1", 4242)
    codes = iter([None, -9])

    class Kills:
        def read(self):
            return 1

        def wait(self, seconds):
            pass

    class Stop:
        def __call__(self, row):
            pass

        def stop_due(self):
            return {"cause": waiter.STOP_IDLE, "stop_end": {}}

    detail = waiter.follow(conn, "r1", 4242, status=lambda pid: next(codes),
                           watch=Stop(), kills=Kills())
    assert detail["cause"] == waiter.STOP_IDLE and detail["oom_kills"] == 1
    conn.close()


# -- the wall clock's in_hand_in --------------------------------------------------------------


@pytest.mark.parametrize(("open_step", "last_end_ago", "expected"), [
    (True, 0, True),
    (False, 30, True),
    (False, 3600, False),
])
def test_a_wall_clock_end_reads_whether_the_run_was_in_its_hand_in(
        tmp_path, monkeypatch, open_step, last_end_ago, expected):
    job = build(tmp_path)
    at = time.time() - 7200
    latched_at(monkeypatch, at)
    usage = FakeUsage()
    now = at + 7200
    if open_step:
        usage.step("c1", "check", now - 10, None, 3600.0)
    else:
        usage.step("c1", "commit", now - last_end_ago - 5, now - last_end_ago)
    clock = Clock(at)
    watch = a_watch(job, clock, grace_minutes=10, usage=usage)
    poll(watch, clock, at + 1)
    clock.wall = now
    assert watch.in_hand_in() is expected


def test_a_run_never_latched_has_no_in_hand_in(tmp_path, monkeypatch):
    job = build(tmp_path)
    latched_at(monkeypatch, None)
    usage = FakeUsage()
    clock = Clock(time.time())
    watch = a_watch(job, clock, usage=usage)
    poll(watch, clock, clock.wall + 60)
    assert watch.in_hand_in() is None and usage.calls == []


@pytest.mark.parametrize("in_hand_in", [True, False])
def test_wall_clock_ends_with_in_hand_in_count_as_cut_offs(tmp_path, monkeypatch,
                                                            in_hand_in):
    job = build(tmp_path)
    conn = store.connect()
    try:
        store.add_event(conn, "ended", {"status": None, "signal": 15, "cause": "wall-clock",
                                        "bound_s": 600, "by": "waiter",
                                        "in_hand_in": in_hand_in, "at": store.now()},
                        request_id=job.request_id)
    finally:
        conn.close()
    end_row_dead(job.request_id)
    tick.tick(room_api=Usage(), teller=None, launch=Launcher())
    first = find("j").runs[0]
    assert first["end"]["outcome"] == "cut-off" and first["in_hand_in"] is in_hand_in
    assert tick._wall_clock_row(find("j").runs[:1]) == 1


def test_a_wall_clock_end_of_a_run_never_latched_records_no_in_hand_in(tmp_path):
    job = build(tmp_path)
    end_at_wall_clock(job.request_id)
    end_row_dead(job.request_id)
    tick.tick(room_api=Usage(), teller=None, launch=Launcher())
    assert "in_hand_in" not in find("j").runs[0]


# -- the stub -------------------------------------------------------------------------------


def git(work: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(work), "-c", "user.name=t", "-c",
                           "user.email=t@example.invalid", *args], check=True,
                          capture_output=True, text=True).stdout.strip()


def stub_row(tmp_path, work: Path) -> tuple[store.LaunchRow, Path]:
    handoff = tmp_path / "queue" / "j" / "1.md"
    conn = store.connect()
    try:
        store.insert(conn, request_id="r-stub", by="queue", harness="codex",
                     target="headless", cwd=str(work), values={"handoff_to": str(handoff)},
                     argv=["x"], env={}, posture="")
        return store.get(conn, "r-stub"), handoff
    finally:
        conn.close()


def write_stub(row) -> dict:
    cut = {"cause": waiter.STOP_IDLE, "stop_end": {"idle_s": 600.0, "grace_minutes": 10,
                                                   "stub": False}}
    conn = store.connect()
    try:
        lines: list[str] = []
        waiter.write_stub(conn, row, cut, say=lines.append)
        cut["said"] = lines
    finally:
        conn.close()
    return cut


@pytest.mark.parametrize("tree", ["clean", "dirty", "outside"])
def test_the_stub_says_left_the_head_and_the_tree(tmp_path, tree):
    work = tmp_path / "work"
    work.mkdir()
    if tree != "outside":
        git(work, "init", "-q", "-b", "main")
        git(work, "commit", "-q", "--allow-empty", "-m", "start")
    if tree == "dirty":
        (work / "a.txt").write_text("a")
        (work / "b.txt").write_text("b")
    row, handoff = stub_row(tmp_path, work)
    cut = write_stub(row)
    assert cut["stop_end"]["stub"] is True and cut["said"] == []
    text = handoff.read_text()
    lines = text.splitlines()
    assert lines[0] == "state: left"
    assert "made no hand-in progress for 10 minutes" in lines[1]
    assert "wrote no hand-off of its own" in lines[1]
    if tree == "outside":
        assert any(line.startswith("HEAD: unread") for line in lines)
    else:
        head = git(work, "rev-parse", "HEAD")
        assert f"HEAD: {head} on main" in lines
        assert ("Tree: clean" if tree == "clean" else
                "Tree: not clean, 2 uncommitted paths") in lines


def test_the_stub_keeps_a_files_text_that_names_no_state(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    row, handoff = stub_row(tmp_path, work)
    handoff.parent.mkdir(parents=True)
    handoff.write_text("did the first half\nleft: the rest\n")
    cut = write_stub(row)
    assert cut["stop_end"]["stub"] is True
    text = handoff.read_text()
    assert text.startswith("state: left\n")
    assert text.endswith("The run wrote this in its hand-off file, with no state line:\n\n"
                         "did the first half\nleft: the rest\n")


@pytest.mark.parametrize("first_line", ["state: done", "state: left", "state: blocked: x"])
def test_a_hand_off_that_reads_right_is_never_touched(tmp_path, first_line):
    work = tmp_path / "work"
    work.mkdir()
    row, handoff = stub_row(tmp_path, work)
    handoff.parent.mkdir(parents=True)
    handoff.write_text(f"{first_line}\nmine\n")
    cut = write_stub(row)
    assert cut["stop_end"]["stub"] is False and "stub_unwritten" not in cut["stop_end"]
    assert handoff.read_text() == f"{first_line}\nmine\n"


def test_a_stub_that_cant_be_written_is_said_and_noted(tmp_path, monkeypatch):
    from moxi import files

    work = tmp_path / "work"
    work.mkdir()
    row, handoff = stub_row(tmp_path, work)

    def refuse(path, data, **kwargs):
        raise PermissionError("read-only")

    monkeypatch.setattr(files, "atomic_write", refuse)
    cut = write_stub(row)
    assert cut["stop_end"]["stub"] is False
    assert "read-only" in cut["stop_end"]["stub_unwritten"]
    assert len(cut["said"]) == 1 and "no hand-off written for it" in cut["said"][0]
    assert not handoff.exists()


# -- the settle -----------------------------------------------------------------------------


def stop_end_event(job, *, stub=True, slot=False) -> None:
    conn = store.connect()
    try:
        store.add_event(conn, "ended", {
            "status": None, "signal": 15, "cause": waiter.STOP_IDLE, "by": "waiter",
            **({"slot": True} if slot else {}),
            "stop_end": {"at": store.now(), "latched_at": store.now(), "idle_s": 600.0,
                         "grace_minutes": 10, "stub": stub}, "at": store.now()},
            request_id=job.request_id)
    finally:
        conn.close()


def write_handoff(job, text: str) -> None:
    path = tick.handoff_path(job, job.last_run)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


@pytest.mark.parametrize("shape", ["wrapped-headless", "plain", "slot"])
def test_a_stop_end_with_its_stub_goes_on_left(tmp_path, monkeypatch, shape):
    from moxi_launcher import brief

    job = build(tmp_path)
    if shape == "wrapped-headless":
        monkeypatch.setattr(brief, "wrapped_headless", lambda argv: True)
        monkeypatch.setattr(brief, "read", lambda rid, env=None: None)
    write_handoff(job, "state: left\nThe queue ended this run...\n")
    stop_end_event(job, slot=shape == "slot")
    end_row_dead(job.request_id)
    conn = store.connect()
    try:
        settled = tick.settle(conn, find("j"), row_of(job),
                              waiter.ended_event(conn, job.request_id).detail,
                              room_api=Usage())
    finally:
        conn.close()
    assert (settled.state, settled.reason) == ("continuing", "left")
    run = settled.runs[0]
    assert run["end"]["outcome"] == "left"
    assert run["stop_end"]["stub"] is True and run["stop_end"]["idle_s"] == 600.0


def test_a_stop_end_after_a_signal_is_not_read_as_a_failed_turn(tmp_path, monkeypatch):
    from moxi_launcher import brief

    job = build(tmp_path)
    monkeypatch.setattr(brief, "read", lambda rid, env=None: None)
    monkeypatch.setattr(brief, "from_end", lambda *a, **k: SimpleNamespace(
        completed=False, reported=True, phase="brief", rate_limited=False,
        brief_completed=False, error="host stopped before its first turn completed"))
    write_handoff(job, "state: left\nx\n")
    stop_end_event(job)
    end_row_dead(job.request_id)
    tick.tick(room_api=Usage(), teller=None, launch=Launcher())
    first = find("j").runs[0]
    assert first["end"]["outcome"] == "left"


def test_a_stop_end_whose_stub_wasnt_written_still_goes_on_left(tmp_path):
    job = build(tmp_path)
    stop_end_event(job, stub=False)
    end_row_dead(job.request_id)
    tick.tick(room_api=Usage(), teller=None, launch=Launcher())
    job = find("j")
    assert job.runs[0]["end"]["outcome"] == "left"
    assert (job.state, len(job.runs)) == ("running", 2)


@pytest.mark.parametrize(("first_line", "expected"), [
    ("state: done", ("done", "done")),
    ("state: blocked: no disk", ("failed", "blocked")),
])
def test_a_stop_end_settles_by_the_runs_own_hand_off(tmp_path, first_line, expected):
    job = build(tmp_path)
    write_handoff(job, f"{first_line}\n")
    stop_end_event(job, stub=False)
    end_row_dead(job.request_id)
    tick.tick(room_api=Usage(), teller=None, launch=Launcher())
    job = find("j")
    assert (job.state, job.runs[0]["end"]["outcome"]) == expected


def test_a_tick_that_settles_in_the_waiters_place_tells_the_end(tmp_path, monkeypatch):
    job = build(tmp_path, notify="lead")
    write_handoff(job, "state: left\nx\n")
    stop_end_event(job)
    end_row_dead(job.request_id)
    told: list[str] = []
    real = tick.notices

    def notices(conn, job_, text, key, **kwargs):
        told.append(text)
        return real(conn, job_, text, key, **kwargs)

    monkeypatch.setattr(tick, "notices", notices)
    tick.tick(room_api=Usage(), teller=None, launch=Launcher())
    first = find("j").runs[0]
    assert first["stop_end"]["grace_minutes"] == 10 and first["end"]["outcome"] == "left"
    assert any("was ended by the queue 10 minutes after its last hand-in step, past its "
               "queue stop; it continues, from the hand-off the queue wrote for it" in text
               for text in told), told


def test_a_stop_end_spends_context_hand_offs_as_today(tmp_path, monkeypatch):
    job = build(tmp_path)
    latched_at(monkeypatch, 1.0)
    write_handoff(job, "state: left\nx\n")
    stop_end_event(job)
    end_row_dead(job.request_id)
    tick.tick(room_api=Usage(), teller=None, launch=Launcher())
    runs = find("j").runs
    assert runs[0]["end"]["outcome"] == "left" and runs[0]["wrap_asked"] is True
    assert tick._context_handoffs(runs) == 1


def test_an_unfired_stop_end_spends_context_hand_offs(tmp_path, monkeypatch):
    unmarked(monkeypatch)
    job = build(tmp_path)
    for n in range(3):
        job = find("j")
        write_handoff(job, "state: left\nx\n")
        stop_end_event(job)
        end_row_dead(job.request_id)
        tick.tick(room_api=Usage(), teller=None, launch=Launcher())
        assert find("j").runs[n]["wrap_asked"] is True
        assert find("j").runs[n]["context_handoff"] == {"stop_idle": True}
    job = find("j")
    assert (job.state, job.reason) == ("failed", "context-handoff-loop")


# -- the slot waiter ------------------------------------------------------------------------


def test_a_kept_open_slot_run_gets_no_stop_clock(tmp_path, monkeypatch):
    job = build(tmp_path, keep_open=True)
    at = time.time()
    latched_at(monkeypatch, at)
    clock = Clock(at)
    usage = FakeUsage()
    watch = a_watch(job, clock, usage=usage, slot=True, keep_open=True)
    assert watch.stop_clock is None
    for minutes in range(1, 30, 3):
        assert poll(watch, clock, at + 60 * minutes) is None
    assert usage.calls == []


def test_a_slot_run_of_a_build_job_has_the_same_clock(tmp_path, monkeypatch):
    job = build(tmp_path)
    at = time.time()
    latched_at(monkeypatch, at)
    clock = Clock(at)
    watch = a_watch(job, clock, usage=FakeUsage(), slot=True)
    assert watch.stop_clock is not None
    assert poll(watch, clock, at + GRACE_S)["cause"] == waiter.STOP_IDLE


def test_the_slot_waiter_ends_a_due_run_with_its_stub_and_one_end(tmp_path, monkeypatch):
    job = build(tmp_path)
    ended: list = []
    monkeypatch.setattr(waiter, "end_at_bound", lambda row, reap=True: ended.append(row))
    monkeypatch.setattr(tick.live, "alive", lambda row: True)
    monkeypatch.setattr(tick, "pane_now", lambda conn, row: ("running", row))

    class Stop:
        def __call__(self, row):
            pass

        def stop_due(self):
            return {"cause": waiter.STOP_IDLE, "stop_end": {"idle_s": 600.0,
                                                            "grace_minutes": 10}}

    settled: list = []
    code = tick.follow_slot(job.request_id, db=str(store.path()),
                            after=lambda conn, rid, end: settled.append(end),
                            poll_s=0.0, watch=lambda conn, rid: Stop())
    assert code == 0 and len(ended) == 1
    [end] = settled
    assert end["cause"] == waiter.STOP_IDLE and end["stop_end"]["stub"] is True
    conn = store.connect()
    try:
        assert len([e for e in store.events(conn, job.request_id)
                    if e.kind == waiter.ENDED]) == 1
    finally:
        conn.close()
    assert tick.handoff_path(job, job.last_run).read_text().startswith("state: left\n")


# -- the no-notice text ---------------------------------------------------------------------


def text_on(monkeypatch, *, on: bool) -> None:
    monkeypatch.setattr(tick, "_settings", lambda: {"queue.enabled": True,
                                                   "queue.no_notice_text": on})


@pytest.mark.parametrize("on", [True, False])
def test_the_no_notice_text_goes_to_a_build_jobs_unmarked_run_while_on(
        tmp_path, monkeypatch, on):
    text_on(monkeypatch, on=on)
    unmarked(monkeypatch)
    launcher = Launcher()
    build(tmp_path, launcher=launcher)
    [request] = launcher.requests
    assert request.context_handoff == (tick.NO_NOTICE_HANDOFF if on else None)
    assert tick.NO_NOTICE_HANDOFF == (
        "This run gets no context notice. Rewrite your hand-off file (done, left, where) "
        "after each step of your slice, so the run can end at any point without losing "
        "work.")


def test_a_marked_run_never_gets_the_no_notice_text(tmp_path, monkeypatch):
    text_on(monkeypatch, on=True)
    launcher = Launcher()
    build(tmp_path, launcher=launcher)
    [request] = launcher.requests
    assert request.context_handoff == tick.CONTEXT_HANDOFF
    assert tick.NO_NOTICE_HANDOFF not in request.context_handoff


def test_another_jobs_unmarked_run_never_gets_the_no_notice_text(tmp_path, monkeypatch):
    text_on(monkeypatch, on=True)
    unmarked(monkeypatch)
    launcher = Launcher()
    build(tmp_path, launcher=launcher, hand_in=False)
    [request] = launcher.requests
    assert request.context_handoff is None


# -- the settings ---------------------------------------------------------------------------


def test_the_two_settings_their_defaults_bounds_and_group():
    keys = settings.schema().keys
    grace, text = keys["queue.stop_grace_minutes"], keys["queue.no_notice_text"]
    assert (grace.type, grace.default, grace.group) == ("int", 10, "Queue")
    assert (text.type, text.default, text.group) == ("bool", False, "Queue")
    assert tick.stop_grace_minutes({}) == 10
    for value, read in ((0, 1), (1, 1), (60, 60), (120, 120), (500, 120), (-4, 1),
                        ("x", 10)):
        assert tick.stop_grace_minutes({"queue.stop_grace_minutes": value}) == read
    assert tick.no_notice_text({}) is False
    assert tick.no_notice_text({"queue.no_notice_text": True}) is True


def test_a_stop_idle_end_is_said_in_the_launchs_words(tmp_path):
    from moxi_launcher import live

    conn = store.connect(tmp_path / "launcher.db")
    store.insert(conn, request_id="r1", by="queue", harness="codex", target="headless",
                 cwd=str(tmp_path), values={}, argv=["x"], env={}, posture="")
    store.add_event(conn, waiter.ENDED, {"status": None, "signal": 15,
                                         "cause": waiter.STOP_IDLE, "at": store.now()},
                    request_id="r1")
    assert live.end_words(conn, store.get(conn, "r1")) == (
        "ended, signal 15 past its stop, with no hand-in progress")
    conn.close()
