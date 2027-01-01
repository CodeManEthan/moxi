"""The tick's drive of rounds: a round job's end write marks it owed and holds its notices
in that one write, the tick hands rounds the end through `drive_due` each tick (the sweep
when there is none), and releases the notices after the pull, classed by `next_line`;
put-backs and their tries; rounds absent or without `drive_due`; and every step's kill
leaving nothing told twice and nothing lost."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

import launcher_fake_turns as fake_turns
from moxi_launcher import (api, notice_needs, queue, queue_store, requeue, round_drive,
                           round_pull, round_step, step_result, store, tick)
from test_queued_check import CheckDue, checks_added
from test_round_step import Rounds, cloud_row, land_row
from test_step_result import Results
from test_tick import Launcher, Teller, Usage, end_row, write_rotation, write_run_log

LEAD = "the-lead"
T0 = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)


def at(seconds: float) -> str:
    return store.stamp(T0 + timedelta(seconds=seconds))


class Driver:
    """rounds' read API at `round_drive.DRIVE_INTERFACE`: `drive_due` keeps each call's
    rows and answers each job from `answers` (default `driven`), or raises `raises`;
    `during` runs inside the call; `next_line` answers `said` and keeps what it was
    asked."""

    def __init__(self) -> None:
        self.calls: list[list[dict]] = []
        self.answers: dict[str, dict] = {}
        self.raises: Exception | None = None
        self.during = None
        self.said = {"needs": "lead", "line": "next: moxi rounds next p/r", "step": None}
        self.lines_asked: list[tuple] = []

    def drive_due(self, ended=()):
        rows = [dict(row) for row in ended]
        self.calls.append(rows)
        if self.during is not None:
            during, self.during = self.during, None
            during()
        if self.raises is not None:
            raise self.raises
        return [{"job": row["job"], "run": row["run"],
                 **self.answers.get(row["job"], {"answer": "driven"})} for row in rows]

    def next_line(self, name, stage=None):
        self.lines_asked.append((name, stage))
        return dict(self.said)

    def jobs_given(self) -> list[str]:
        return [row["job"] for row in self.calls[-1]] if self.calls else []


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    fake_turns.hide(monkeypatch)
    monkeypatch.setattr(queue, "_comms_installed", lambda comms: False)
    monkeypatch.setattr(tick, "_settings", lambda: {"queue.enabled": True})
    monkeypatch.setattr(tick, "claude_stable_prefix_supported", lambda: True)


@pytest.fixture
def driver(monkeypatch) -> Driver:
    found = Driver()
    monkeypatch.setattr(notice_needs, "rounds_api", lambda: (found, None))
    monkeypatch.setattr(round_drive, "rounds_api", lambda: (found, None))
    return found


@pytest.fixture
def worktree(tmp_path):
    path = tmp_path / "worktree"
    path.mkdir()
    return path


@pytest.fixture
def rounds(monkeypatch, worktree):
    found = Rounds(worktree)
    monkeypatch.setattr(round_step, "rounds_api", lambda: found)
    write_rotation(("c1", "claude", 1))
    return found


@pytest.fixture
def check(worktree):
    due = CheckDue(worktree)
    due.not_due("build-ended")
    return due


@pytest.fixture
def brief(tmp_path):
    path = tmp_path / "b.md"
    path.write_text("Build it.\n")
    return path


def connected(fn, *args, **kwargs):
    conn = store.connect()
    try:
        return fn(conn, *args, **kwargs)
    finally:
        conn.close()


def find(job_id: str) -> queue_store.Job:
    found = connected(queue_store.find, job_id)
    assert found is not None
    return found


def notices(job_id: str) -> list[queue_store.QueueEvent]:
    return [e for e in connected(queue_store.events, find(job_id).seq) if e.kind == "notice"]


def held(job_id: str) -> list[queue_store.QueueEvent]:
    return connected(queue_store.held_notices, find(job_id).seq)


def add_build(brief, tmp_path, job_id: str = "b", **flags) -> queue_store.Job:
    queue.add(queue.Asked(brief_file=str(brief), caller_cwd=str(tmp_path), job_id=job_id,
                          round="p/r", stage="B2", step="build", harness="claude", **flags))
    return find(job_id)


def add_plain(brief, tmp_path, job_id: str) -> queue_store.Job:
    work_dir = tmp_path / "work" / job_id
    work_dir.mkdir(parents=True, exist_ok=True)
    queue.add(queue.Asked(brief_file=str(brief), caller_cwd=str(tmp_path), cwd=str(work_dir),
                          job_id=job_id, harness="claude", notify=LEAD))
    return find(job_id)


def run_tick(rounds, check, driver, teller=None):
    return tick.tick(room_api=Usage(), teller=teller, launch=Launcher(), rounds_api=rounds,
                     check_api=check, result_api=None, drive_api=driver)


def running(brief, tmp_path, rounds, check, driver, job_id: str = "b") -> queue_store.Job:
    add_build(brief, tmp_path, job_id)
    run_tick(rounds, check, driver)
    job = find(job_id)
    assert job.state == "running", job.reason
    return job


def settle_by_waiter(job_id: str) -> queue_store.Job:
    """Settle the ended run as its waiter does, outside the tick."""
    conn = store.connect()
    try:
        job = queue_store.find(conn, job_id)
        row = store.get(conn, job.request_id)
        settled = tick.settle(conn, job, row, tick.end_of(conn, row), room_api=None)
    finally:
        conn.close()
    assert settled is not None
    return settled


def told(teller: Teller, job_id: str) -> list[str]:
    return [text for _, _, text in teller.sent if f" {job_id} ended" in text]


def drive_and_release(driver) -> None:
    conn = store.connect()
    try:
        round_drive.release(conn, round_drive.drive(conn, driver), driver)
    finally:
        conn.close()


# -- the end write: mark and hold together ----------------------------------------------


@pytest.mark.parametrize("status", [0, 3])
def test_a_settles_end_write_marks_the_job_and_holds_its_notice_in_one_write(
        brief, tmp_path, rounds, check, driver, status):
    job = running(brief, tmp_path, rounds, check, driver)
    end_row(job.request_id, status)
    ended = settle_by_waiter("b")
    # A kill right after the write: the mark and the held notice are both there.
    assert ended.state == ("done" if status == 0 else "failed")
    mark = ended.settings[queue_store.DRIVE_OWED]
    assert (mark["state"], mark["run"], mark["launch"]) == (ended.state, 1, job.request_id)
    assert mark["started"] is not None
    [notice] = held("b")
    assert notice.detail[queue_store.DRIVE_END] == ended.state
    assert connected(queue_store.untold, ended.seq) == []
    assert not queue_store.notice_resolved(notice)


def test_a_removal_by_hand_after_a_run_marks_the_next_run_with_no_launch(brief, tmp_path,
                                                                         rounds, driver):
    job = add_build(brief, tmp_path)
    conn = store.connect()
    try:
        queue_store.update(conn, job.seq, state="running",
                           runs=[{"n": 1, "request_id": "r1"}], request_id="r1")
        queue_store.update(conn, job.seq, state="waiting")
    finally:
        conn.close()
    assert queue_store.DRIVE_OWED not in find("b").settings
    queue.remove("b")
    mark = find("b").settings[queue_store.DRIVE_OWED]
    assert (mark["state"], mark["run"], mark["launch"], mark["started"]) == (
        "removed", 2, None, None)
    [notice] = held("b")
    assert notice.detail[queue_store.DRIVE_END] == "removed"


def test_a_requeue_and_a_queue_release_set_no_mark(brief, tmp_path, rounds, driver):
    job = add_build(brief, tmp_path)
    conn = store.connect()
    try:
        queue_store.update(conn, job.seq, state="running",
                           runs=[{"n": 1, "request_id": "r1"}], request_id="r1")
        # The re-queue: a run's end that goes back to waiting is no end.
        queue_store.update(conn, job.seq, state="waiting",
                           events=[queue_store.NewEvent("notice", {"to": [LEAD],
                                                                   "text": "again"})])
        queue_store.update(conn, job.seq, state="held",
                           settings=lambda now: {**now, "held_from": "continuing"})
    finally:
        conn.close()
    queue.release("b")
    released = find("b")
    assert released.state == "continuing"
    assert queue_store.DRIVE_OWED not in released.settings
    assert held("b") == []


class AllPutBack(dict):
    """`Driver.answers` putting back every job for `per-tick`, counting no try."""

    def get(self, key, default=None):
        return {"answer": "put back", "reason": round_drive.PER_TICK}


def assert_marked_and_held(job_id: str, state: str, run: int,
                           launch: str | None) -> queue_store.Job:
    job = find(job_id)
    mark = job.settings[queue_store.DRIVE_OWED]
    assert (job.state, mark["state"], mark["run"], mark["launch"]) == (state, state, run,
                                                                     launch)
    assert held(job_id), "the end write held no notice"
    assert all(n.detail[queue_store.DRIVE_END] == state for n in held(job_id)
               if not n.detail.get(queue_store.KEEPS_CLASS))
    assert connected(queue_store.untold, job.seq) == []
    return job


def test_a_failed_launch_ends_the_job_through_fail_marked_and_held(
        brief, tmp_path, rounds, check, driver):
    job = running(brief, tmp_path, rounds, check, driver)
    conn = store.connect()
    try:
        store.set_state(conn, job.request_id, "failed", reason="spawn-failed",
                        leaving=("started",))
    finally:
        conn.close()
    driver.answers = AllPutBack()
    run_tick(rounds, check, driver)
    ended = assert_marked_and_held("b", "failed", 1, job.request_id)
    assert ended.reason == "spawn-failed"


def test_a_command_that_cant_be_found_ends_through_fail_command_marked_and_held(
        rounds, check, driver):
    rounds.rows = [land_row(command=("moxi-no-such-command-for-a-test", "finish"))]
    driver.answers = AllPutBack()
    for _ in range(3):
        run_tick(rounds, check, driver)
        pulled = [j for j in connected(queue_store.jobs) if j.is_command]
        if pulled and pulled[0].state == "failed":
            break
    [job] = pulled
    ended = assert_marked_and_held(job.job_id, "failed", 1, job.request_id)
    assert ended.reason == "not-found"


def test_a_hand_off_ends_its_source_removed_marked_and_held(tmp_path, rounds, driver):
    fixed = tmp_path / "fix.md"
    name = "p/r"
    fixed.write_text(f"Brief for round {name}, stage B2, role fix; lead the-lead; round "
                     f"folder {tmp_path / 'round'}.\n\nFix it.\n")

    def asked(job_id: str, **flags) -> queue.Asked:
        return queue.Asked(brief_file=str(fixed), caller_cwd=str(tmp_path), job_id=job_id,
                           round="p/r", stage="B2", step="fix", harness="claude", **flags)

    queue.add(asked("old-fix"))
    conn = store.connect()
    try:
        old = queue_store.update(conn, find("old-fix").seq, state="continuing",
                                 runs=[{"n": 1, "request_id": "r1"}])
    finally:
        conn.close()
    assert queue_store.DRIVE_OWED not in old.settings
    handoff = tick.handoff_path(old, old.last_run)
    handoff.parent.mkdir(parents=True, exist_ok=True)
    handoff.write_text("state: left\n\nContinue the fix.\n")
    queue.add(asked("new-fix", handoff_of="old-fix"))
    ended = assert_marked_and_held("old-fix", "removed", 2, None)
    assert ended.reason == "handed-off"


def test_a_result_recorded_between_runs_ends_through_end_waiting_marked_and_held(
        brief, tmp_path, rounds, driver):
    job = add_build(brief, tmp_path)
    conn = store.connect()
    try:
        queue_store.update(conn, job.seq, state="running",
                           runs=[{"n": 1, "request_id": "r1", "started_at": at(0)}],
                           request_id="r1")
        queue_store.update(conn, job.seq, state="waiting")
    finally:
        conn.close()
    assert queue_store.DRIVE_OWED not in find("b").settings
    results = Results()
    results.claim("r1", verdict="publishable", step="build", stage="B2")
    lines = connected(step_result.follow, results, at=T0)
    assert lines == [f"b: done ({step_result.RECORDED}, waiting before)"]
    ended = assert_marked_and_held("b", "done", 2, None)
    assert ended.reason == step_result.RECORDED


def test_continuing_from_a_run_is_an_end_and_a_second_end_replaces_the_mark(
        brief, tmp_path, rounds, driver):
    job = add_build(brief, tmp_path)
    conn = store.connect()
    try:
        queue_store.update(conn, job.seq, state="running",
                           runs=[{"n": 1, "request_id": "r1", "end": "left"}],
                           request_id="r1")
        left = queue_store.update(conn, job.seq, state="continuing")
        assert left.settings[queue_store.DRIVE_OWED]["state"] == "continuing"
        gone = queue_store.update(conn, job.seq, state="removed")
    finally:
        conn.close()
    assert gone.settings[queue_store.DRIVE_OWED]["state"] == "removed"
    assert gone.settings[queue_store.DRIVE_OWED]["run"] == 2


def test_a_stale_copy_neither_drops_the_mark_nor_brings_it_back(brief, tmp_path, rounds,
                                                                check, driver):
    job = running(brief, tmp_path, rounds, check, driver)
    end_row(job.request_id, 0)
    marked = settle_by_waiter("b")
    conn = store.connect()
    try:
        # Settings written from the copy read before the end.
        kept = queue_store.update(conn, job.seq, settings=job.settings)
        assert kept.settings[queue_store.DRIVE_OWED] == marked.settings[queue_store.DRIVE_OWED]
        api = driver
        round_drive.release(conn, round_drive.drive(conn, api), api)
        # Settings written from the marked copy after the release.
        after = queue_store.update(conn, job.seq, settings=marked.settings)
    finally:
        conn.close()
    assert queue_store.DRIVE_OWED not in after.settings


# -- the tick: drive, release, tell -----------------------------------------------------


def test_a_builds_end_is_driven_released_by_next_line_and_told_in_one_tick(
        brief, tmp_path, rounds, check, driver):
    job = running(brief, tmp_path, rounds, check, driver)
    end_row(job.request_id, 0)
    teller = Teller()
    run_tick(rounds, check, driver, teller=teller)
    done = find("b")
    assert done.state == "done"
    assert queue_store.DRIVE_OWED not in done.settings
    [row] = driver.calls[-1]
    assert {k: row[k] for k in ("round", "stage", "step", "job", "state", "run", "launch",
                                "handoff")} == {
        "round": "p/r", "stage": "B2", "step": "build", "job": "b", "state": "done",
        "run": 1, "launch": job.request_id, "handoff": None}
    assert row["started"] is not None
    [notice] = notices("b")
    assert queue_store.HELD not in notice.detail
    assert notice.detail[queue_store.NEEDS] == "lead"
    assert told(teller, "b") == ["queue: b: b ended done.\nnext: moxi rounds next p/r"]
    assert driver.lines_asked == [("p/r", "B2")]


def test_a_done_end_rounds_needs_nobody_for_is_released_needing_nothing(
        brief, tmp_path, rounds, check, driver):
    driver.said = {"needs": "none", "line": None, "step": "build"}
    job = running(brief, tmp_path, rounds, check, driver)
    end_row(job.request_id, 0)
    run_tick(rounds, check, driver, teller=Teller())
    [notice] = notices("b")
    assert notice.detail[queue_store.NEEDS] is queue_store.NEEDS_NOTHING
    assert queue_store.notice_resolved(notice)


def test_the_hand_off_file_is_given_with_the_end(brief, tmp_path, rounds, check, driver):
    job = running(brief, tmp_path, rounds, check, driver)
    path = tick.handoff_path(job, job.runs[-1])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("state: done\n")
    end_row(job.request_id, 0)
    run_tick(rounds, check, driver)
    [row] = driver.calls[-1]
    assert row["handoff"] == str(path)


def test_a_job_with_no_round_step_is_told_at_once_and_the_drive_still_runs(
        brief, tmp_path, rounds, check, driver):
    add_plain(brief, tmp_path, "p")
    run_tick(rounds, check, driver)
    end_row(find("p").request_id, 0)
    teller = Teller()
    run_tick(rounds, check, driver, teller=teller)
    assert queue_store.DRIVE_OWED not in find("p").settings
    assert told(teller, "p") == ["queue: p: p ended done."]
    # drive_due is called each tick with no ends too: that is the sweep.
    assert driver.calls[-1] == []


def test_a_kill_after_the_end_write_drives_and_tells_at_the_next_tick(
        brief, tmp_path, rounds, check, driver):
    job = running(brief, tmp_path, rounds, check, driver)
    end_row(job.request_id, 0)
    settle_by_waiter("b")
    teller = Teller()
    run_tick(rounds, check, driver, teller=teller)
    assert driver.jobs_given() == ["b"]
    run_tick(rounds, check, driver, teller=teller)
    assert driver.jobs_given() == []
    assert len(told(teller, "b")) == 1


def test_a_kill_after_the_drive_drives_again_and_tells_once(brief, tmp_path, rounds,
                                                            check, driver):
    job = running(brief, tmp_path, rounds, check, driver)
    end_row(job.request_id, 0)
    settle_by_waiter("b")
    driven = connected(round_drive.drive, driver)
    assert [one.job.job_id for one in driven] == ["b"]
    # The process dies here: no release.
    assert queue_store.DRIVE_OWED in find("b").settings
    teller = Teller()
    run_tick(rounds, check, driver, teller=teller)
    assert [[row["run"] for row in call] for call in driver.calls[-2:]] == [[1], [1]]
    assert queue_store.DRIVE_OWED not in find("b").settings
    run_tick(rounds, check, driver, teller=teller)
    assert len(told(teller, "b")) == 1


def test_a_kill_after_the_release_tells_once_and_drives_no_more(brief, tmp_path, rounds,
                                                                check, driver):
    job = running(brief, tmp_path, rounds, check, driver)
    end_row(job.request_id, 0)
    settle_by_waiter("b")
    drive_and_release(driver)
    # The process dies here: released, not told.
    [notice] = notices("b")
    assert notice.told is None and queue_store.HELD not in notice.detail
    teller = Teller()
    run_tick(rounds, check, driver, teller=teller)
    run_tick(rounds, check, driver, teller=teller)
    assert driver.jobs_given() == []
    assert len(told(teller, "b")) == 1


def test_a_waiter_settling_while_the_tick_drives_is_released_at_the_next_tick(
        brief, tmp_path, rounds, check, driver):
    write_rotation(("c1", "claude", 2))
    first = running(brief, tmp_path, rounds, check, driver, "b")
    rounds.step_dir = str(tmp_path / "other")
    (tmp_path / "other").mkdir()
    second = running(brief, tmp_path, rounds, check, driver, "c")
    end_row(first.request_id, 0)
    settle_by_waiter("b")

    def waiter():
        end_row(second.request_id, 0)
        settle_by_waiter("c")

    driver.during = waiter
    teller = Teller()
    run_tick(rounds, check, driver, teller=teller)
    assert driver.jobs_given() == ["b"]
    assert len(told(teller, "b")) == 1 and told(teller, "c") == []
    assert len(held("c")) == 1
    run_tick(rounds, check, driver, teller=teller)
    assert driver.jobs_given() == ["c"]
    assert len(told(teller, "b")) == len(told(teller, "c")) == 1


def test_a_removal_between_the_drive_and_the_release_waits_for_its_own_drive(
        brief, tmp_path, rounds, check, driver):
    job = add_build(brief, tmp_path)
    conn = store.connect()
    try:
        queue_store.update(conn, job.seq, state="running",
                           runs=[{"n": 1, "request_id": "r1", "end": "left"}],
                           request_id="r1",
                           events=[queue_store.NewEvent("notice", {"to": [LEAD],
                                                                   "text": "left"})])
        queue_store.update(conn, job.seq, state="continuing",
                           events=[queue_store.NewEvent("notice", {"to": [LEAD],
                                                                   "text": "continuing"})])
        driven = round_drive.drive(conn, driver)
        assert [one.mark["state"] for one in driven] == ["continuing"]
    finally:
        conn.close()
    queue.remove("b")
    conn = store.connect()
    try:
        round_drive.release(conn, driven, driver)
    finally:
        conn.close()
    # The release found the removal's mark, not the one handed over: nothing changed.
    assert find("b").settings[queue_store.DRIVE_OWED]["state"] == "removed"
    assert len(held("b")) == 2
    run_tick(rounds, check, driver, teller=Teller())
    assert [(row["state"], row["run"]) for row in driver.calls[-1]] == [
        ("continuing", 1), ("removed", 2)]
    assert held("b") == []
    assert queue_store.DRIVE_OWED not in find("b").settings


def test_a_claimed_run_requeued_then_done_hands_over_the_earlier_run_as_continuing(
        brief, tmp_path, rounds, driver):
    job = add_build(brief, tmp_path)
    conn = store.connect()
    try:
        queue_store.update(conn, job.seq, state="running",
                           runs=[{"n": 1, "request_id": "r1"}], request_id="r1")
        queue_store.update(conn, job.seq, state="waiting")
        queue_store.update(conn, job.seq, state="running",
                           runs=[{"n": 1, "request_id": "r1"},
                                 {"n": 2, "request_id": "r2", "started_at": at(0)}],
                           request_id="r2")
        queue_store.update(conn, job.seq, state="done")
        driven = round_drive.drive(conn, driver)
    finally:
        conn.close()
    assert [{k: row[k] for k in ("state", "run", "launch", "handoff", "started")}
            for row in driver.calls[-1]] == [
        {"state": "continuing", "run": 1, "launch": "r1", "handoff": None, "started": None},
        {"state": "done", "run": 2, "launch": "r2", "handoff": None, "started": at(0)}]
    assert [one.job.job_id for one in driven] == ["b"]


def test_a_rounds_own_step_of_a_project_not_moxi_is_driven_with_no_stage(
        brief, tmp_path, rounds, driver, monkeypatch):
    rounds.round_dir = str(tmp_path / "round")
    (tmp_path / "round").mkdir()
    queue.add(queue.Asked(brief_file=str(brief), caller_cwd=str(tmp_path), job_id="v",
                          round="acme/r", step="verify-design", harness="claude"))
    job = find("v")
    conn = store.connect()
    try:
        queue_store.update(conn, job.seq, state="running",
                           runs=[{"n": 1, "request_id": "r1", "started_at": at(0)}],
                           request_id="r1")
        queue_store.update(conn, job.seq, state="done",
                           events=[queue_store.NewEvent("notice", {"to": [LEAD],
                                                                   "text": "v ended done."})])
        round_drive.release(conn, round_drive.drive(conn, driver), driver)
    finally:
        conn.close()
    [row] = driver.calls[-1]
    assert (row["round"], row["stage"], row["step"]) == ("acme/r", None, "verify-design")
    assert driver.lines_asked == [("acme/r", None)]
    assert held("v") == []


# -- put-backs and tries ----------------------------------------------------------------


def marked(brief, tmp_path, job_id: str = "b") -> queue_store.Job:
    """A round job ended done with a held notice, not yet driven."""
    job = add_build(brief, tmp_path, job_id)
    conn = store.connect()
    try:
        queue_store.update(conn, job.seq, state="running",
                           runs=[{"n": 1, "request_id": "r1", "started_at": at(0)}],
                           request_id="r1")
        return queue_store.update(
            conn, job.seq, state="done",
            events=[queue_store.NewEvent("notice", {"to": [LEAD], "text": "b ended done.",
                                                    "needs": "lead"})])
    finally:
        conn.close()


def tries(job_id: str = "b") -> int:
    return int(find(job_id).settings.get(queue_store.DRIVE_OWED_TRIES) or 0)


def test_a_lock_put_back_counts_a_try_at_most_once_a_minute(brief, tmp_path, rounds,
                                                            driver):
    marked(brief, tmp_path)
    driver.answers["b"] = {"answer": "put back", "reason": "lock"}
    for seconds, want in ((0, 1), (30, 1), (61, 2)):
        assert connected(round_drive.drive, driver, at=at(seconds)) == []
        assert tries() == want
    assert len(held("b")) == 1


def test_a_per_tick_put_back_counts_no_try(brief, tmp_path, rounds, driver):
    marked(brief, tmp_path)
    driver.answers["b"] = {"answer": "put back", "reason": round_drive.PER_TICK}
    for n in range(12):
        assert connected(round_drive.drive, driver, at=at(61 * n)) == []
    assert tries() == 0


def test_an_error_puts_back_every_job_counting_a_try(brief, tmp_path, rounds, driver):
    marked(brief, tmp_path, "b")
    marked(brief, tmp_path, "c")
    driver.raises = RuntimeError("store locked")
    assert connected(round_drive.drive, driver, at=at(0)) == []
    assert tries("b") == tries("c") == 1


def test_the_tenth_try_releases_every_held_notice_to_the_lead_with_why(brief, tmp_path,
                                                                       rounds, driver):
    marked(brief, tmp_path)
    driver.answers["b"] = {"answer": "put back", "reason": "lock"}
    for n in range(9):
        assert connected(round_drive.drive, driver, at=at(61 * n)) == []
    conn = store.connect()
    try:
        [late] = round_drive.drive(conn, driver, at=at(61 * 9))
        lines = round_drive.release(conn, [late], driver)
    finally:
        conn.close()
    assert "put back 10 times" in late.why and "lock" in late.why
    assert lines == [f"b: its end's notices go to its lead: {late.why}"]
    [notice] = notices("b")
    assert notice.detail[queue_store.NEEDS] == "lead"
    assert notice.detail[notice_needs.NEEDS_WHY] == late.why
    assert queue_store.DRIVE_OWED not in find("b").settings


def test_a_release_raising_each_time_at_the_tenth_try_ends_the_tick_keeping_the_mark(
        brief, tmp_path, rounds, driver, monkeypatch):
    marked(brief, tmp_path)
    driver.answers["b"] = {"answer": "put back", "reason": "lock"}
    for n in range(9):
        assert connected(round_drive.drive, driver, at=at(61 * n)) == []
    driver.answers.clear()
    calls = []

    def raising(*args, **kwargs):
        calls.append(1)
        raise RuntimeError("store locked")

    monkeypatch.setattr(queue_store, "release_drive", raising)
    conn = store.connect()
    try:
        owed = round_drive.drive(conn, driver, at=at(61 * 9))
        lines = round_drive.release(conn, owed, driver, at=at(61 * 9))
    finally:
        conn.close()
    assert len(calls) == 2
    assert lines == ["b: its end's drive is not recorded yet: store locked"] * 2
    assert tries() == round_drive.TRIES
    assert queue_store.DRIVE_OWED in find("b").settings
    assert len(held("b")) == 1


# -- the notices a reader sees ----------------------------------------------------------


def test_a_held_failed_end_is_not_among_the_queue_notices_until_its_release(
        brief, tmp_path, rounds, driver):
    job = add_build(brief, tmp_path)
    conn = store.connect()
    try:
        queue_store.update(conn, job.seq, state="running",
                           runs=[{"n": 1, "request_id": "r1", "started_at": at(0)}],
                           request_id="r1")
        queue_store.update(
            conn, job.seq, state="failed",
            events=[queue_store.NewEvent("notice", {"to": [LEAD], "text": "b ended failed.",
                                                    "needs": "tender"})])
    finally:
        conn.close()
    since = "2000-01-01T00:00:00Z"
    [notice] = held("b")
    assert notice.detail[queue_store.NEEDS] == "tender"
    assert api.queue_notices(since) == ()
    assert api.queue_notices(since, needs="tender") == ()
    driver.said = {"needs": "lead", "line": "next: moxi rounds next p/r", "step": None}
    drive_and_release(driver)
    [shown] = api.queue_notices(since)
    assert (shown["job_id"], shown["needs"], shown["told"]) == ("b", "lead", None)


# -- rounds absent, at 13, at 14 --------------------------------------------------------


class Loaded(SimpleNamespace):
    pass


@pytest.mark.parametrize("case", ["absent", "at-13", "at-14"])
def test_rounds_absent_or_without_drive_due_releases_at_once_to_the_lead(
        brief, tmp_path, rounds, monkeypatch, case):
    from moxi import modules

    api = SimpleNamespace(drive_due=lambda ended=(): [
        {"job": row["job"], "run": row["run"], "answer": "driven"} for row in ended],
        next_line=lambda name, stage=None: {"needs": "none", "line": None})
    with monkeypatch.context() as patched:
        patched.setattr(modules, "available", lambda name: case != "absent")
        patched.setattr(modules, "load", lambda name, interface: Loaded(
            ok=case == "at-14", api=api if case == "at-14" else None,
            reason="interface 14 not offered (offers 1-13)"))
        found, why = round_drive.rounds_api()
    marked(brief, tmp_path)
    conn = store.connect()
    try:
        round_drive.release(conn, round_drive.drive(conn, found, why), found)
    finally:
        conn.close()
    [notice] = notices("b")
    assert queue_store.HELD not in notice.detail
    assert queue_store.DRIVE_OWED not in find("b").settings
    if case == "at-14":
        assert found is api and why is None
        assert notice.detail[queue_store.NEEDS] is queue_store.NEEDS_NOTHING
        return
    assert found is None
    assert why == ("rounds is not installed" if case == "absent" else
                   "rounds does not offer drive_due (interface 14): "
                   "interface 14 not offered (offers 1-13)")
    assert notice.detail[queue_store.NEEDS] == "lead"
    assert notice.detail[notice_needs.NEEDS_WHY] == why


def test_an_api_without_drive_due_releases_to_the_lead(brief, tmp_path, rounds):
    marked(brief, tmp_path)
    api = SimpleNamespace(next_line=lambda name, stage=None: {"needs": "none"})
    conn = store.connect()
    try:
        round_drive.release(conn, round_drive.drive(conn, api), api)
    finally:
        conn.close()
    [notice] = notices("b")
    assert notice.detail[queue_store.NEEDS] == "lead"
    assert "drive_due" in notice.detail[notice_needs.NEEDS_WHY]


# -- the store around the mark ----------------------------------------------------------


def test_the_sweep_keeps_a_job_that_owes_its_drive(brief, tmp_path, rounds, driver):
    marked(brief, tmp_path)
    later = store.stamp(datetime.now(timezone.utc) + timedelta(days=400))
    assert connected(queue_store.sweep, 1, at=later).get("queue_jobs", 0) == 0
    assert find("b").state == "done"
    # Released needing nobody, so the sweep may take it.
    driver.said = {"needs": "none", "line": None, "step": None}
    drive_and_release(driver)
    assert connected(queue_store.sweep, 1, at=later)["queue_jobs"] == 1


def test_displace_and_end_unaccepted_leave_a_round_job_to_update(brief, tmp_path, rounds):
    job = add_build(brief, tmp_path)
    conn = store.connect()
    try:
        assert queue_store.end_unaccepted(conn, None, job, why="no entry") is None
        running_job = queue_store.update(conn, job.seq, state="running",
                                         runs=[{"n": 1, "request_id": "r1"}],
                                         request_id="r1")
        base = SimpleNamespace(seq=0)
        assert queue_store.displace(conn, base, running_job, why="moved") is None
    finally:
        conn.close()
    assert find("b").state == "running"


# -- the release's class ----------------------------------------------------------------


def end_notice(end: str | None, needs, **extra) -> SimpleNamespace:
    detail = {"to": [LEAD], "text": "x ended.", queue_store.NEEDS: needs, **extra}
    if end is not None:
        detail[queue_store.DRIVE_END] = end
    return SimpleNamespace(detail=detail)


@pytest.mark.parametrize(("end", "site", "said", "needs"), [
    ("done", "lead", notice_needs.Said("none"), queue_store.NEEDS_NOTHING),
    ("done", "lead", notice_needs.Said("tender"), "lead"),
    ("failed", "tender", notice_needs.Said("none"), "tender"),
    ("failed", "tender", notice_needs.Said("operator"), "lead"),
    ("failed", "lead", notice_needs.Said("none"), "lead"),
    ("continuing", queue_store.NEEDS_NOTHING, notice_needs.Said("lead"),
     queue_store.NEEDS_NOTHING),
])
def test_the_run_s_end_notice_is_classed_again_at_its_release(end, site, said, needs):
    laid = notice_needs.released(end_notice(end, site), said)
    assert laid[queue_store.NEEDS] == needs


def test_a_failed_end_next_line_cant_read_goes_to_the_lead_with_the_chains_behind():
    laid = notice_needs.released(end_notice("failed", "tender"),
                                 notice_needs.Said(why="rounds' next_line failed: x"),
                                 ["behind-a", LEAD, "behind-a"])
    assert laid[queue_store.NEEDS] == "lead"
    assert laid[notice_needs.NEEDS_WHY] == "rounds' next_line failed: x"
    assert laid["to"] == [LEAD, "behind-a"]


def test_a_notice_that_keeps_its_site_s_class_is_not_classed_again():
    assert notice_needs.released(end_notice(None, "tender"),
                                 notice_needs.Said("none", "next: x")) == {}


# -- a cloud build's command: its ends through the driver ----------------------------------


#: The line the send's command prints when a connector shut its project's cloud.
SHUT = ("the cloud session of p/r B2 was given connectors: a-connector; the project's "
        "cloud takes no build until a person opens it: moxi rounds place p --cloud-open "
        "--record PTR")


@pytest.fixture
def no_start(monkeypatch):
    """A command job the pick would start is left waiting: no command runs. A test makes
    the run's launch row and ends it itself."""
    monkeypatch.setattr(tick._Tick, "_start_command",
                        lambda self, job, *, request_id=None: None)


def cloud_running(rounds, check, driver, brief, printed: str = "") -> queue_store.Job:
    """The command job the pull made for a build placed in the cloud, running: its launch
    row made, and its run log holding `printed`."""
    rounds.rows = [cloud_row(brief)]
    run_tick(rounds, check, driver)
    [job] = [j for j in connected(queue_store.jobs) if j.is_command]
    request_id = str(uuid.uuid4())
    conn = store.connect()
    try:
        store.insert(conn, request_id=request_id, by="test", harness="command",
                     target="headless", cwd=job.cwd, values={}, argv=list(job.command),
                     env={}, posture="")
        queue_store.update(conn, job.seq, state="running", request_id=request_id,
                           entry="command", runs=[{"n": 1, "request_id": request_id,
                                                   "entry": "command",
                                                   "harness": "command", "cwd": job.cwd}])
    finally:
        conn.close()
    write_run_log(request_id, printed)
    return find(job.job_id)


def told_to(teller: Teller, name: str) -> list[str]:
    return [text for _, to, text in teller.sent if to == [name]]


def test_a_cloud_builds_end_0_is_handed_in_through_the_driver_and_queues_the_check(
        brief, tmp_path, rounds, driver, worktree, no_start):
    due = CheckDue(worktree)
    job = cloud_running(rounds, due, driver, brief, "taken in\n")
    end_row(job.request_id, 0)
    run_tick(rounds, due, driver, teller=Teller())
    done = find(job.job_id)
    assert done.state == "done"
    [row] = driver.calls[-1]
    assert {k: row[k] for k in ("round", "stage", "step", "job", "state", "launch")} == {
        "round": "p/r", "stage": "B2", "step": "build", "job": job.job_id,
        "state": "done", "launch": job.request_id}
    run_tick(rounds, due, driver)
    [check_job] = checks_added()
    assert check_job.command[1:3] == ["rounds", "check"]
    assert due.asked == [("p/r", "B2")]


def test_a_cloud_builds_end_75_is_queued_again_telling_nobody(brief, tmp_path, rounds,
                                                             check, driver, no_start):
    job = cloud_running(rounds, check, driver, brief)
    end_row(job.request_id, 75)
    teller = Teller()
    run_tick(rounds, check, driver, teller=teller)
    run_tick(rounds, check, driver, teller=teller)
    again = find(job.job_id)
    assert again.state == "waiting" and again.settings[requeue.REQUEUES] == 1
    assert again.last_run["end"][requeue.RUN_MARK] == requeue.TEMPFAIL
    assert queue_store.DRIVE_OWED not in again.settings
    assert all(job.job_id not in [r["job"] for r in call] for call in driver.calls)
    assert teller.sent == []
    assert [j.job_id for j in connected(queue_store.jobs) if j.is_command] == [job.job_id]


def test_a_cloud_builds_end_1_is_a_failed_build_driven_and_told_once(brief, tmp_path,
                                                                   rounds, check, driver,
                                                                   no_start):
    job = cloud_running(rounds, check, driver, brief, "no report in wait_s\n")
    end_row(job.request_id, 1)
    teller = Teller()
    for _ in range(3):
        run_tick(rounds, check, driver, teller=teller)
    failed = find(job.job_id)
    assert (failed.state, failed.reason) == ("failed", "exit 1")
    [row] = [r for call in driver.calls for r in call if r["job"] == job.job_id]
    assert (row["step"], row["state"], row["launch"]) == ("build", "failed",
                                                         job.request_id)
    [text] = told_to(teller, LEAD)
    assert text.startswith(f"queue: {job.chain}: {job.job_id} command moxi rounds build "
                           "failed (exit 1)")
    assert "--cloud-open" not in text
    assert checks_added() == []


@pytest.mark.parametrize("status", [0, 1])
def test_a_cloud_shut_by_the_build_is_told_to_the_notify_name_as_printed(
        brief, tmp_path, rounds, check, driver, no_start, status):
    """A `done` end rounds needs nobody for is told to nobody; the shut cloud still is."""
    driver.said = {"needs": "none", "line": None, "step": "build"}
    job = cloud_running(rounds, check, driver, brief,
                        f"{SHUT}\np/r B2: 3 commits taken in from claude/cloud-build-x\n")
    end_row(job.request_id, status)
    teller = Teller()
    for _ in range(3):
        run_tick(rounds, check, driver, teller=teller)
    shut = [text for text in told_to(teller, LEAD) if "--cloud-open" in text]
    assert shut == [f"queue: {job.chain}: {job.job_id}: {SHUT}"]
    if status == 0:
        assert told_to(teller, LEAD) == shut


def test_only_a_command_carrying_a_build_step_is_read_for_a_shut_cloud():
    def job(step, *, command=True):
        return SimpleNamespace(is_command=command, settings={
            round_step.ROUND_STEP: {"round": "p/r", "stage": "B2", "step": step}})

    lines = ["taken in", SHUT, "said: --cloud-opening is no flag"]
    assert round_pull.cloud_shut(job("build"), lines) == [SHUT]
    assert round_pull.cloud_shut(job("finish"), lines) == []
    assert round_pull.cloud_shut(job("build", command=False), lines) == []
    assert round_pull.cloud_shut(SimpleNamespace(is_command=True, settings={}), lines) == []
