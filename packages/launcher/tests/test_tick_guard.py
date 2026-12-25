"""The tick's guard on each job it reads: a job whose step raises is kept as that job's
fault and the pass goes on with the other jobs; a launch under way when it raised keeps
its lane; a store that can't be used ends the walk and fails no job; a refusal of one
request ends its job as before; and a job whose holds raised reads as held at every
caller for the rest of the pass."""

from __future__ import annotations

import contextlib
import sqlite3

import pytest
from moxi import store as core_store

from moxi_launcher import queue, queue_store, store, tick

from test_tick import Launcher, Usage, add, end_row, find, write_rotation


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


class Raising(Launcher):
    """The launcher's `launch`, raising `exc` for job `bad`'s launch."""

    def __init__(self, bad: str, exc: BaseException) -> None:
        super().__init__()
        self.bad, self.exc = bad, exc

    def __call__(self, request, *, env=None):
        if request.queue_job == self.bad:
            raise self.exc
        return super().__call__(request, env=env)


def ticked(usage, launcher):
    return tick.tick(room_api=usage, teller=None, launch=launcher)


def test_a_job_whose_launch_raises_leaves_the_other_jobs_to_start(usage, brief,
                                                                  tmp_path):
    write_rotation(("a1", "claude", 2))
    add(brief, tmp_path, "--id", "bad")
    add(brief, tmp_path, "--id", "good")
    done = ticked(usage, Raising("bad", RuntimeError("the adapter broke")))
    assert find("good").state == "running"
    assert "bad: fault at start claude: the adapter broke" in done.lines
    assert done.data["faults"] == [{"job": "bad", "step": "start claude",
                                    "words": "the adapter broke"}]


def test_a_launch_under_way_when_it_raised_keeps_its_lane(usage, brief, tmp_path):
    write_rotation(("a1", "claude", 1))
    add(brief, tmp_path, "--id", "bad")
    add(brief, tmp_path, "--id", "good")
    ticked(usage, Raising("bad", RuntimeError("the adapter broke")))
    # Stored `launching` before its launch was called: it holds a1's one lane.
    assert find("bad").state == "launching"
    assert find("good").state == "waiting"


@pytest.mark.parametrize("exc", [
    store.Busy("the launch log's write lock was held"),
    sqlite3.OperationalError("database is locked"),
])
def test_a_store_that_cant_be_used_at_launch_fails_no_job(usage, brief, tmp_path, exc):
    write_rotation(("a1", "claude", 2))
    add(brief, tmp_path, "--id", "bad")
    add(brief, tmp_path, "--id", "good")
    with contextlib.suppress(type(exc)):
        ticked(usage, Raising("bad", exc))
    assert find("bad").state == "launching"
    # It ends the walk: no job after it is started in that pass.
    assert find("good").state == "waiting"


def test_a_refusal_of_one_request_still_fails_its_job(usage, brief, tmp_path):
    write_rotation(("a1", "claude", 2))
    add(brief, tmp_path, "--id", "bad")
    add(brief, tmp_path, "--id", "good")
    ticked(usage, Raising("bad", store.SessionTaken("s-1", "r-1")))
    assert (find("bad").state, find("good").state) == ("failed", "running")


@pytest.mark.parametrize(("exc", "unusable"), [
    (store.Busy("busy"), True),
    (store.NoLaunchLog("none"), True),
    (core_store.StoreTooNew("db", 9, 3), True),
    (core_store.StoreError("can't open"), True),
    (sqlite3.OperationalError("locked"), True),
    (sqlite3.DatabaseError("file is not a database"), True),
    (sqlite3.IntegrityError("constraint"), False),
    (store.TooLarge("argv", 10), False),
    (store.SessionTaken("s", "r"), False),
    (store.DeclarationUsed("d"), False),
    (queue_store.IdInUse("j"), False),
    (RuntimeError("boom"), False),
])
def test_only_a_store_that_cant_be_used_is_the_passes_at_once(exc, unusable):
    assert tick.store_unusable(exc) is unusable


def test_a_job_whose_holds_raise_is_held_for_the_whole_pass(usage, brief, tmp_path,
                                                           monkeypatch):
    write_rotation(("a1", "claude", 2))
    add(brief, tmp_path, "--id", "bad")
    add(brief, tmp_path, "--id", "good")
    real = tick._Tick._holds
    asked: list[str] = []

    def holds(self, job, held_places):
        if job.job_id == "bad":
            asked.append(job.job_id)
            raise KeyError("after")
        return real(self, job, held_places)

    monkeypatch.setattr(tick._Tick, "_holds", holds)
    done = ticked(usage, Launcher())
    assert (find("bad").state, find("good").state) == ("waiting", "running")
    assert asked == ["bad"]
    assert "bad: fault at holds: 'after'" in done.lines
    # A job held by its fault keeps no wait words of it.
    assert find("bad").reason is None


def test_a_job_whose_reap_raises_leaves_the_others_settled(usage, brief, tmp_path,
                                                         monkeypatch):
    write_rotation(("a1", "claude", 2))
    add(brief, tmp_path, "--id", "bad")
    add(brief, tmp_path, "--id", "good")
    ticked(usage, Launcher())
    bad, good = find("bad"), find("good")
    end_row(bad.request_id, 1)
    end_row(good.request_id, 1)
    real = tick.end_of

    def end_of(conn, row):
        if row.request_id == bad.request_id:
            raise ValueError("an end that can't be read")
        return real(conn, row)

    monkeypatch.setattr(tick, "end_of", end_of)
    done = ticked(usage, Launcher())
    assert (find("bad").state, find("good").state) == ("running", "failed")
    assert "bad: fault at reap: an end that can't be read" in done.lines


def test_a_notice_that_raises_leaves_the_other_notices_told(usage, brief, tmp_path,
                                                          monkeypatch):
    write_rotation(("a1", "claude", 2))
    add(brief, tmp_path, "--id", "bad", "--notify", "lead-b")
    add(brief, tmp_path, "--id", "good", "--notify", "lead-g")
    ticked(usage, Launcher())
    for one in ("bad", "good"):
        end_row(find(one).request_id, 1)
    real = tick._tell_one

    def tell_one(conn, teller, event, heads_up):
        if event.job_id == "bad":
            raise RuntimeError("a notice that can't be kept")
        return real(conn, teller, event, heads_up)

    monkeypatch.setattr(tick, "_tell_one", tell_one)
    done = ticked(usage, Launcher())
    assert "bad: fault at notice: a notice that can't be kept" in done.lines
    conn = store.connect()
    try:
        untold = {event.job_id for event in queue_store.untold(conn, None)}
    finally:
        conn.close()
    assert untold == {"bad"}
