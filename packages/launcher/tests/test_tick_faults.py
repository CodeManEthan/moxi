"""Whose fault it is, and putting a job aside: a job's `faults` key counts the passes in a
row it faulted at one step; at the third, when another job went through that step in the
streak, a waiting job is held (put aside) with one notice that needs a lead, and a job
whose run may be alive keeps its state and is told once. With no other job through the
step, nothing is held or told. A pass through the step, `queue release` and an `--again`
copy each leave the key behind."""

from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone

import pytest

from moxi_launcher import queue, queue_store, store, tick

from test_tick import Launcher, Usage, add, find, write_rotation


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


def ticked(usage, *, at=None):
    return tick.tick(room_api=usage, teller=None, launch=Launcher(), at=at)


REAL_HOLDS = tick._Tick._holds


def raise_holds(monkeypatch, bad: set[str], words="a brief that can't be read"):
    real = REAL_HOLDS

    def holds(self, job, held_places):
        if job.job_id in bad:
            raise RuntimeError(words)
        return real(self, job, held_places)

    monkeypatch.setattr(tick._Tick, "_holds", holds)


def notices_of(job_id: str) -> list[queue_store.QueueEvent]:
    conn = store.connect()
    try:
        job = queue_store.find(conn, job_id)
        return [e for e in queue_store.events(conn, job.seq) if e.kind == "notice"]
    finally:
        conn.close()


def test_a_job_that_faults_three_passes_where_another_went_through_is_put_aside(
        usage, brief, tmp_path, monkeypatch):
    write_rotation(("a1", "claude", 2))
    add(brief, tmp_path, "--id", "bad", "--notify", "lead-b")
    add(brief, tmp_path, "--id", "good", "--notify", "lead-g")
    raise_holds(monkeypatch, {"bad"})
    ticked(usage)
    assert find("good").state == "running"
    first = find("bad").settings["faults"]
    assert (first["step"], first["passes"], first["others_through"]) == ("holds", 1, True)
    assert first["words"] == "a brief that can't be read"
    ticked(usage)
    assert find("bad").state == "waiting"
    assert find("bad").settings["faults"]["passes"] == 2
    assert find("bad").settings["faults"]["since"] == first["since"]
    ticked(usage)
    bad = find("bad")
    assert bad.state == "held"
    assert bad.reason == "put aside: a brief that can't be read"
    assert bad.settings["held_from"] == "waiting"
    told = notices_of("bad")
    assert len(told) == 1
    assert told[0].detail["to"] == ["lead-b"]
    assert queue_store.needs_of(told[0]) == queue_store.NEEDS_LEAD
    assert "a brief that can't be read" in told[0].detail["text"]
    assert "moxi launcher queue release bad" in told[0].detail["text"]
    shown = "\n".join(queue.show("bad").lines)
    assert "held  (put aside: a brief that can't be read)" in shown
    assert "faults: 3 passes in a row at holds" in shown
    # Held, it is walked no more and told no more.
    ticked(usage)
    assert find("bad").state == "held"
    assert len(notices_of("bad")) == 1


def test_a_fault_no_other_job_went_through_holds_and_tells_nothing(usage, brief,
                                                                 tmp_path, monkeypatch):
    write_rotation(("a1", "claude", 2))
    add(brief, tmp_path, "--id", "bad", "--notify", "lead-b")
    raise_holds(monkeypatch, {"bad"})
    for _ in range(4):
        ticked(usage)
    bad = find("bad")
    assert bad.state == "waiting"
    faults = bad.settings["faults"]
    assert (faults["step"], faults["passes"], faults["others_through"]) == \
        ("holds", 4, False)
    assert notices_of("bad") == []


def test_a_pass_through_the_step_removes_the_key(usage, brief, tmp_path, monkeypatch):
    write_rotation(("a1", "claude", 2))
    add(brief, tmp_path, "--id", "bad")
    add(brief, tmp_path, "--id", "good")
    raise_holds(monkeypatch, {"bad"})
    ticked(usage)
    ticked(usage)
    assert find("bad").settings["faults"]["passes"] == 2
    raise_holds(monkeypatch, set())
    ticked(usage)
    bad = find("bad")
    assert bad.state == "running"
    assert "faults" not in bad.settings


def test_a_fault_at_another_step_starts_a_new_count(usage, brief, tmp_path, monkeypatch):
    write_rotation(("a1", "claude", 2))
    add(brief, tmp_path, "--id", "bad")
    add(brief, tmp_path, "--id", "good")
    raise_holds(monkeypatch, {"bad"})
    ticked(usage)
    ticked(usage)

    def walk_one(self, job, stalled):
        raise RuntimeError("the walk broke")

    raise_holds(monkeypatch, set())
    monkeypatch.setattr(tick._Tick, "_walk_one", walk_one)
    ticked(usage)
    faults = find("bad").settings["faults"]
    assert (faults["step"], faults["passes"], faults["words"]) == \
        ("walk", 1, "the walk broke")


def test_release_clears_the_key_and_the_job_waits_again(usage, brief, tmp_path,
                                                         monkeypatch):
    write_rotation(("a1", "claude", 2))
    add(brief, tmp_path, "--id", "bad")
    add(brief, tmp_path, "--id", "good")
    raise_holds(monkeypatch, {"bad"})
    for _ in range(3):
        ticked(usage)
    assert find("bad").state == "held"
    said = queue.release("bad")
    assert said.lines == ("released bad: waiting",)
    bad = find("bad")
    assert bad.state == "waiting" and bad.reason is None
    assert "faults" not in bad.settings and "held_from" not in bad.settings


def test_an_again_copy_starts_without_the_key(usage, brief, tmp_path, monkeypatch):
    write_rotation(("a1", "claude", 2))
    add(brief, tmp_path, "--id", "bad")
    add(brief, tmp_path, "--id", "good")
    raise_holds(monkeypatch, {"bad"})
    ticked(usage)
    queue.remove("bad")
    assert "faults" in find("bad").settings
    copy = add(brief, tmp_path, "--id", "bad-2", "--again", "bad")
    assert "faults" not in copy.settings
    assert "faults" in queue.NOT_COPIED


def test_a_running_job_that_faults_keeps_its_state_and_is_told_once(usage, brief,
                                                                   tmp_path, monkeypatch):
    write_rotation(("a1", "claude", 2))
    add(brief, tmp_path, "--id", "bad", "--notify", "lead-b")
    add(brief, tmp_path, "--id", "good", "--notify", "lead-g")
    ticked(usage)
    assert (find("bad").state, find("good").state) == ("running", "running")
    real = tick._Tick._reap

    def reap(self, job, *, enabled=True):
        if job.job_id == "bad":
            raise RuntimeError("an end that can't be read")
        return real(self, job, enabled=enabled)

    monkeypatch.setattr(tick._Tick, "_reap", reap)
    for _ in range(5):
        ticked(usage)
    bad = find("bad")
    assert bad.state == "running"
    assert bad.settings["faults"]["passes"] == 5
    told = notices_of("bad")
    assert len(told) == 1
    assert queue_store.needs_of(told[0]) == queue_store.NEEDS_LEAD
    assert "an end that can't be read" in told[0].detail["text"]
    assert "at reap" in told[0].detail["text"]


def test_a_job_held_when_it_is_read_again_is_left_as_it_is(usage, brief, tmp_path,
                                                         monkeypatch):
    write_rotation(("a1", "claude", 2))
    add(brief, tmp_path, "--id", "bad")
    add(brief, tmp_path, "--id", "good")

    def holds(self, job, held_places):
        if job.job_id == "bad":
            queue_store.update(self.conn, job.seq, state="held", reason="too long",
                               settings=lambda now: {**now, "held_from": job.state})
            raise RuntimeError("it moved under the walk")
        return []

    monkeypatch.setattr(tick._Tick, "_holds", holds)
    ticked(usage)
    bad = find("bad")
    assert (bad.state, bad.reason) == ("held", "too long")
    assert "faults" not in bad.settings


def test_the_reminder_of_a_job_put_aside_says_put_aside(usage, brief, tmp_path,
                                                       monkeypatch):
    write_rotation(("a1", "claude", 2))
    add(brief, tmp_path, "--id", "bad", "--notify", "lead-b")
    add(brief, tmp_path, "--id", "good")
    raise_holds(monkeypatch, {"bad"})
    for _ in range(3):
        ticked(usage)
    assert find("bad").state == "held"
    ticked(usage, at=datetime.now(timezone.utc) + timedelta(hours=2))
    texts = [e.detail["text"] for e in notices_of("bad")]
    reminder = [t for t in texts if "remains" in t]
    assert len(reminder) == 1
    assert "remains put aside after 60 minutes" in reminder[0]
    assert "by hand" not in reminder[0]
    assert "moxi launcher queue release bad" in reminder[0]


class BrokenAdapter(Launcher):
    """The launcher's `launch`, raising for each launch of the jobs in `bad`, as an
    adapter that won't load does for every job of its harness."""

    def __init__(self, bad: set[str]) -> None:
        super().__init__()
        self.bad = bad

    def __call__(self, request, *, env=None):
        if request.queue_job in self.bad:
            raise RuntimeError("the claude adapter won't load")
        return super().__call__(request, env=env)


def test_a_broken_adapter_beside_a_running_job_of_another_harness_fails_the_pass(
        usage, brief, tmp_path):
    write_rotation(("a1", "claude", 2), ("b1", "codex", 2))
    add(brief, tmp_path, "--id", "x1", "--notify", "lead-x", "--harness", "codex")
    add(brief, tmp_path, "--id", "c1", "--notify", "lead-c1", "--harness", "claude")
    add(brief, tmp_path, "--id", "c2", "--notify", "lead-c2", "--harness", "claude")
    broken = BrokenAdapter({"c1", "c2"})
    for _ in range(3):
        done = tick.tick(room_api=usage, teller=None, launch=broken)
        # From the second pass on, c1 and c2 are launched again from the reap: still
        # the claude start, which no job got through.
        assert done.data["outcome"] == "raised"
        assert done.data["fault"]["step"] == "start claude"
    assert tick.read_stamp()["failed_passes"] == 3
    assert find("x1").state == "running"
    for job_id in ("c1", "c2"):
        job = find(job_id)
        assert job.state == "launching"
        assert job.settings["faults"]["step"] == "start claude"
        assert job.settings["faults"]["others_through"] is False
        assert notices_of(job_id) == []


def gate_holds(monkeypatch, held: set[str]) -> None:
    """The memory gate holds each launch of the jobs in `held`, and admits the rest."""
    real = tick._Tick._admit

    def admit(self, job):
        if job.job_id in held:
            reasons = [f"{tick.MEMORY_GATE} memory: no room"]
            self.gate_held = (self._waits(job, reasons), reasons)
            return None
        return real(self, job)

    monkeypatch.setattr(tick._Tick, "_admit", admit)


def raise_for(monkeypatch, name: str, bad: set[str], words: str) -> None:
    """`_Tick.<name>` raises for the jobs in `bad` (its first argument the job)."""
    real = getattr(tick._Tick, name)

    def call(self, job, *args, **kwargs):
        if job.job_id in bad:
            raise RuntimeError(words)
        return real(self, job, *args, **kwargs)

    monkeypatch.setattr(tick._Tick, name, call)


def assert_the_passes(job_ids: tuple[str, ...], step: str, passes: int = 3) -> None:
    """Each of `job_ids` keeps its fault at `step` as the pass's: counted, no other job
    through, nothing held or told; and the stamp counts the failed passes."""
    assert tick.read_stamp()["failed_passes"] == passes
    assert tick.read_stamp()["step"] == step
    for job_id in job_ids:
        kept = find(job_id).settings["faults"]
        assert (kept["step"], kept["passes"], kept["others_through"]) == (step, passes,
                                                                          False)
        assert find(job_id).state != "held"
        assert notices_of(job_id) == []


def test_a_broken_adapter_beside_a_job_the_memory_gate_holds_fails_the_pass(
        usage, brief, tmp_path, monkeypatch):
    write_rotation(("a1", "claude", 3), ("b1", "codex", 2))
    add(brief, tmp_path, "--id", "x1", "--notify", "lead-x", "--harness", "codex")
    add(brief, tmp_path, "--id", "c1", "--notify", "lead-c1", "--harness", "claude")
    add(brief, tmp_path, "--id", "c2", "--notify", "lead-c2", "--harness", "claude")
    add(brief, tmp_path, "--id", "c3", "--notify", "lead-c3", "--harness", "claude")
    gate_holds(monkeypatch, {"c3"})
    broken = BrokenAdapter({"c1", "c2"})
    for _ in range(3):
        tick.tick(room_api=usage, teller=None, launch=broken)
    # c3 only waited at the claude start: it is no job that got through it.
    assert_the_passes(("c1", "c2"), "start claude")
    assert (find("x1").state, find("c3").state) == ("running", "waiting")
    assert "faults" not in find("c3").settings


@pytest.mark.parametrize("held_behind", [True, False])
def test_a_room_read_that_breaks_for_all_holds_no_job(usage, brief, tmp_path,
                                                      monkeypatch, held_behind):
    write_rotation(("a1", "claude", 5))
    for job_id in ("j1", "j2", "j3"):
        add(brief, tmp_path, "--id", job_id, "--notify", f"lead-{job_id}")
    if held_behind:
        # Held by its after: it waits at the walk and never asks for room.
        add(brief, tmp_path, "--id", "j4", "--notify", "lead-j4", "--after", "j1")
    real = tick._Tick._room

    def broken(self, item, job):
        raise RuntimeError("the usage store can't be read")

    monkeypatch.setattr(tick._Tick, "_room", broken)
    for _ in range(3):
        ticked(usage)
    assert_the_passes(("j1", "j2", "j3"), "room a1")
    monkeypatch.setattr(tick._Tick, "_room", real)
    ticked(usage)
    for job_id in ("j1", "j2", "j3"):
        assert find(job_id).state == "running"
        assert "faults" not in find(job_id).settings


def test_one_job_whose_launch_raises_beside_one_launched_is_told_at_the_third_pass(
        usage, brief, tmp_path):
    write_rotation(("a1", "claude", 2))
    add(brief, tmp_path, "--id", "bad", "--notify", "lead-b")
    add(brief, tmp_path, "--id", "good", "--notify", "lead-g")
    broken = BrokenAdapter({"bad"})
    for _ in range(3):
        tick.tick(room_api=usage, teller=None, launch=broken)
    assert find("good").state == "running"
    bad = find("bad")
    assert bad.state == "launching"
    assert (bad.settings["faults"]["step"], bad.settings["faults"]["passes"]) == (
        "start claude", 3)
    told = notices_of("bad")
    assert len(told) == 1
    assert queue_store.needs_of(told[0]) == queue_store.NEEDS_LEAD
    assert tick.read_stamp()["failed_passes"] == 0


def test_a_reap_fault_beside_a_job_that_waits_for_the_queue_is_the_passes(
        usage, brief, tmp_path, monkeypatch):
    write_rotation(("a1", "claude", 2))
    add(brief, tmp_path, "--id", "bad", "--notify", "lead-b")
    add(brief, tmp_path, "--id", "later", "--notify", "lead-l")
    tick.tick(room_api=usage, teller=None, launch=BrokenAdapter({"later"}))
    assert (find("bad").state, find("later").state) == ("running", "launching")
    # With the queue off, `later` only waits at the reap to be launched again.
    monkeypatch.setattr(tick, "_settings", lambda: {"queue.enabled": False})
    raise_for(monkeypatch, "_reap", {"bad"}, "an end that can't be read")
    for _ in range(3):
        ticked(usage)
    assert_the_passes(("bad",), "reap")
    assert find("later").state == "launching"


def test_a_wrap_up_fault_beside_a_run_with_no_wrap_mark_is_the_passes(
        usage, brief, tmp_path, monkeypatch):
    write_rotation(("a1", "claude", 2))
    add(brief, tmp_path, "--id", "bad", "--notify", "lead-b")
    add(brief, tmp_path, "--id", "plain", "--notify", "lead-p")
    ticked(usage)
    assert (find("bad").state, find("plain").state) == ("running", "running")
    # a1 has no wrap mark, so `plain` is never asked to wrap up.
    raise_for(monkeypatch, "_wrap_up", {"bad"}, "the wrap mark can't be read")
    for _ in range(3):
        ticked(usage)
    assert_the_passes(("bad",), "wrap-up")


def test_a_stall_fault_beside_a_stall_not_yet_due_is_the_passes(usage, brief, tmp_path,
                                                                monkeypatch):
    write_rotation(("a1", "claude", 1))
    add(brief, tmp_path, "--id", "first")
    add(brief, tmp_path, "--id", "bad", "--notify", "lead-b")
    add(brief, tmp_path, "--id", "waits", "--notify", "lead-w")
    ticked(usage)
    assert (find("bad").state, find("waits").state) == ("waiting", "waiting")
    # `waits` has waited less than the stall notice's minutes: nothing is told of it.
    raise_for(monkeypatch, "_stall", {"bad"}, "the stall can't be written")
    for _ in range(3):
        ticked(usage)
    assert_the_passes(("bad",), "stall")
    assert find("waits").state == "waiting"


def test_a_command_start_fault_beside_a_command_the_gate_holds_is_the_passes(
        usage, brief, tmp_path, monkeypatch):
    monkeypatch.setattr(tick, "_settings", lambda: {"queue.enabled": True,
                                                    "queue.commands_max": 4})
    write_rotation(("a1", "claude", 1))
    for job_id in ("bad", "held"):
        (tmp_path / job_id).mkdir()
        queue.add(queue.Asked(command=True, argv=(sys.executable, "-c", "pass"),
                              job_id=job_id, cwd=str(tmp_path / job_id),
                              caller_cwd=str(tmp_path), notify=f"lead-{job_id}"))
    gate_holds(monkeypatch, {"held"})
    raise_for(monkeypatch, "_start_command", {"bad"}, "the waiter can't be started")
    for _ in range(3):
        ticked(usage)
    assert_the_passes(("bad",), "command")
    assert find("held").state == "waiting"
