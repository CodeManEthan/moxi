"""A queued run stopped by its run limit: each outcome of the settle table in its place,
with turns' answer faked. Nothing starts a harness."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from test_tick import (Comms, Usage, end_row, find, launched, queue_store_events,
                       run_tick)

from moxi_launcher import queue_store, run_limit, store, tick


@pytest.fixture
def usage():
    return Usage()


@pytest.fixture
def brief(tmp_path):
    path = tmp_path / "job.md"
    path.write_text("Do the work.\n")
    return path


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    from moxi_launcher import queue

    monkeypatch.setattr(queue, "_comms_installed", lambda comms: False)
    monkeypatch.setattr(tick, "_settings", lambda: {"queue.enabled": True})
    monkeypatch.setattr(tick, "claude_stable_prefix_supported", lambda: True)


class Turns:
    """turns' `run_limit_reached`, answering `answer` and noting each ask."""

    def __init__(self, *, answer: bool | None) -> None:
        self.answer = answer
        self.asked: list[tuple[str, str]] = []

    def run_limit_reached(self, harness, session_id):
        self.asked.append((harness, session_id))
        return self.answer


@pytest.fixture
def turns(monkeypatch):
    found = Turns(answer=True)
    monkeypatch.setattr(run_limit, "_turns", lambda: found)
    return found


def limited(usage, brief, tmp_path, *, calls: int = 40) -> queue_store.Job:
    """Job `j` running, its launch recorded as setting a run limit of `calls` calls."""
    job = launched(usage, brief, tmp_path)
    conn = store.connect()
    try:
        store.add_values(conn, job.request_id, run_limit_s=0, run_limit_calls=calls)
    finally:
        conn.close()
    return job


def hand_off(job: queue_store.Job, line: str) -> None:
    path = tick.handoff_path(job, job.last_run)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"{line}\n\nWhat remains.\n")


def mark(job: queue_store.Job, **marks) -> queue_store.Job:
    conn = store.connect()
    try:
        return queue_store.mark_last_run(conn, job.seq, expect=("running",), **marks)
    finally:
        conn.close()


def seed_unasked(job: queue_store.Job, count: int) -> queue_store.Job:
    """`count` earlier runs that each handed off unasked with no known commit."""
    earlier = [{"n": n, "request_id": f"old-{n}", "end": {"outcome": "left"}}
               for n in range(1, count + 1)]
    conn = store.connect()
    try:
        queue_store.update(conn, job.seq, runs=[*earlier, {**job.last_run, "n": count + 1}])
    finally:
        conn.close()
    return find("j")


def ended(job: queue_store.Job) -> dict:
    """The detail of the job's last `ended` event: the state and cause it settled with,
    which a continuing job keeps after the tick launches its next run."""
    return [event.detail for event in queue_store_events(job.seq)
            if event.kind == "ended"][-1]


def settled(usage, status: int | None = 0) -> tuple[queue_store.Job, list[str]]:
    job = find("j")
    end_row(job.request_id, status)
    comms = Comms()
    run_tick(usage, comms=comms)
    return find("j"), [text for _, _, text in comms.sent]


# -- the rows before the run limit's, unchanged ------------------------------------------


def test_off_branch_comes_first(usage, brief, tmp_path, turns, monkeypatch):
    limited(usage, brief, tmp_path)
    monkeypatch.setattr(tick, "off_branch",
                        lambda run, began=None, **kwargs: "its folder moved from a to b")
    job, told = settled(usage)
    assert (job.state, job.reason) == ("failed", "off-branch")


def test_removed_by_hand_stays_removed(usage, brief, tmp_path, turns):
    mark(limited(usage, brief, tmp_path), ended_by_hand=True)
    job, told = settled(usage)
    assert job.state == "removed"


def test_a_run_with_no_end_written_is_lost(usage, brief, tmp_path, turns):
    job = limited(usage, brief, tmp_path)
    end_row(job.request_id, lost=True)
    run_tick(usage, comms=Comms())
    job = find("j")
    assert (ended(job)["state"], job.runs[0]["end"]["outcome"]) == ("continuing", "lost")


def test_a_blocked_hand_off_fails_blocked(usage, brief, tmp_path, turns):
    job = limited(usage, brief, tmp_path)
    hand_off(job, "state: blocked: no token")
    job, told = settled(usage)
    assert (job.state, job.reason) == ("failed", "blocked")


def test_a_wrap_up_the_queue_asked_for_is_not_a_self_hand_off(usage, brief, tmp_path,
                                                                 turns):
    job = seed_unasked(limited(usage, brief, tmp_path), 2)
    mark(job, wrap_asked=True)
    hand_off(find("j"), "state: left")
    job, told = settled(usage)
    assert (ended(job)["state"], job.runs[2]["end"]["outcome"]) == ("continuing", "left")
    assert len(job.runs) == 4


def test_a_run_limit_stop_that_hands_off_counts_toward_the_loop(usage, brief, tmp_path,
                                                                 turns):
    job = seed_unasked(limited(usage, brief, tmp_path), 2)
    hand_off(job, "state: left")
    job, told = settled(usage)
    assert (job.state, job.reason) == ("failed", "hand-off-loop")


def test_a_run_limit_stop_that_hands_off_once_continues(usage, brief, tmp_path, turns):
    hand_off(limited(usage, brief, tmp_path), "state: left")
    job, told = settled(usage)
    assert (ended(job)["state"], job.runs[0]["end"]["outcome"]) == ("continuing", "left")


def test_a_cut_off_with_no_hand_off_stays_a_cut_off(usage, brief, tmp_path, turns):
    limited(usage, brief, tmp_path)
    usage.at_limit = {"claude"}
    job, told = settled(usage, 1)
    assert (ended(job)["state"], job.runs[0]["end"]["outcome"]) == ("continuing", "cut-off")
    assert job.runs[0]["end"][tick.RUN_LIMIT] == "refused", "the refusal is recorded"


def test_a_completed_turn_at_its_usage_limit_is_no_cut_off(usage, brief, tmp_path, turns):
    # A turn that completed was not cut off, whatever the usage reads: with a refusal and
    # no hand-off it fails run-limit.
    limited(usage, brief, tmp_path)
    usage.at_limit = {"claude"}
    job, told = settled(usage, 0)
    assert (job.state, job.reason) == ("failed", tick.RUN_LIMIT)
    assert job.runs[0]["end"]["outcome"] == tick.RUN_LIMIT


# -- the run limit's rows -----------------------------------------------------------------


def test_done_after_a_refusal_is_done_and_told(usage, brief, tmp_path, turns):
    hand_off(limited(usage, brief, tmp_path), "state: done")
    job, told = settled(usage, 1)
    assert (job.state, job.runs[0]["end"]["outcome"]) == ("done", "done")
    assert job.runs[0]["end"][tick.RUN_LIMIT] == "refused"
    assert told == ["queue: j: j ended done: the run limit stopped it after it said it "
                    "was done."]


@pytest.mark.parametrize("status", [0, 1])
def test_a_refusal_with_no_hand_off_fails_run_limit_and_is_told(usage, brief, tmp_path,
                                                                 turns, status):
    limited(usage, brief, tmp_path)
    job, told = settled(usage, status)
    assert (job.state, job.reason) == ("failed", tick.RUN_LIMIT)
    assert job.runs[0]["end"]["outcome"] == tick.RUN_LIMIT
    [text] = told
    assert "failed (run-limit: turns refused a call at its run limit, and it wrote no " \
           "hand-off)." in text and "Run log:" in text
    [(harness, session)] = turns.asked
    assert harness == "claude" and session


def test_a_none_answer_counts_as_a_refusal(usage, brief, tmp_path, turns):
    turns.answer = None
    limited(usage, brief, tmp_path)
    job, told = settled(usage)
    assert (job.state, job.reason) == ("failed", tick.RUN_LIMIT)
    assert job.runs[0]["end"][tick.RUN_LIMIT] == "unknown"
    assert any("turns can't tell whether its run limit refused a call" in text
               for text in told)


def test_turns_missing_counts_as_a_refusal(usage, brief, tmp_path, monkeypatch):
    monkeypatch.setattr(run_limit, "_turns", lambda: None)
    limited(usage, brief, tmp_path)
    job, told = settled(usage)
    assert (job.state, job.reason) == ("failed", tick.RUN_LIMIT)


def test_a_none_answer_with_state_done_is_done(usage, brief, tmp_path, turns):
    turns.answer = None
    hand_off(limited(usage, brief, tmp_path), "state: done")
    job, told = settled(usage)
    assert job.state == "done"
    assert told == ["queue: j: j ended done: it said it was done, and turns can't tell "
                    "whether its run limit stopped it after."]


# -- the exit-status rows, unchanged -------------------------------------------------------


def test_status_0_with_no_refusal_is_done(usage, brief, tmp_path, turns):
    turns.answer = False
    limited(usage, brief, tmp_path)
    job, told = settled(usage)
    assert (job.state, job.runs[0]["end"]["outcome"]) == ("done", "done")
    assert tick.RUN_LIMIT not in job.runs[0]["end"]
    assert told == ["queue: j: j ended done."]


def test_non_zero_with_no_refusal_fails_with_its_exit(usage, brief, tmp_path, turns):
    turns.answer = False
    limited(usage, brief, tmp_path)
    job, told = settled(usage, 3)
    assert (job.state, job.reason) == ("failed", "exit 3")


def test_a_launch_with_no_run_limit_never_asks_turns(usage, brief, tmp_path, turns):
    launched(usage, brief, tmp_path)
    job, told = settled(usage)
    assert job.state == "done" and turns.asked == []


# -- turns' answer ------------------------------------------------------------------------


@pytest.mark.parametrize(("answers", "expected"), [
    ({"a": False, "b": False}, False),
    ({"a": False, "b": True}, True),
    ({"a": None, "b": False}, None),
    ({"a": None, "b": True}, True),
])
def test_reached_reads_every_session_id(monkeypatch, answers, expected):
    monkeypatch.setattr(run_limit, "_turns", lambda: SimpleNamespace(
        run_limit_reached=lambda harness, session_id: answers[session_id]))
    assert run_limit.reached("codex", ["a", "b", "a", None]) is expected


def test_reached_is_none_with_no_session_id_or_a_turns_that_raises(monkeypatch):
    def broken(harness, session_id):
        raise OSError("unreadable")

    monkeypatch.setattr(run_limit, "_turns",
                        lambda: SimpleNamespace(run_limit_reached=broken))
    assert run_limit.reached("codex", [None, ""]) is None
    assert run_limit.reached("codex", ["a"]) is None


def test_a_session_id_learned_after_the_launch_is_asked_too(usage, brief, tmp_path, turns):
    job = limited(usage, brief, tmp_path)
    conn = store.connect()
    try:
        store.learn_session(conn, job.request_id, "later-id", source="compact")
    finally:
        conn.close()
    reached = {"later-id"}
    turns.run_limit_reached = lambda harness, session_id: session_id in reached
    job, told = settled(usage)
    assert (job.state, job.reason) == ("failed", tick.RUN_LIMIT)
