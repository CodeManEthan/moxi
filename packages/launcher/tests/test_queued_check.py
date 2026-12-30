"""The check that follows a stage's build: the ends of a stage's build, verification and
check jobs are read by the tick, which queues the early job before a verdict and one
`moxi rounds check ... --if-due` command job per tip once the verdict counts, when no job
of the queue carries the stage's check step already; every order of those ends; each
reason none is queued; a reading that failed to read kept and tried again; the notices to
the lead; the build's own end told as before; the queued check's ends told by
`notify_on`; and the jobs after the check job going on whatever its end."""

from __future__ import annotations

import itertools
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from moxi_launcher import (module, notice_needs, queue, queue_store, queued_check,
                           round_drive, round_step, step_result, store, tick)
from test_round_step import Refused, Rounds
from test_tick import Launcher, Teller, Usage, end_row, write_rotation

TIP = "0123456789abcdef0123456789abcdef01234567"
LEAD = "the-lead"


class CheckDue:
    """rounds' read API at interface 12: `check_due` answers `answer`, or raises."""

    def __init__(self, cwd) -> None:
        self.answer = {"due": True, "reason": None, "detail": None, "cwd": str(cwd),
                       "lead": LEAD, "tip": TIP, "run": None, "early": False}
        self.refuse: Exception | None = None
        self.asked: list[tuple[str, str]] = []

    def not_due(self, reason: str, run: dict | None = None) -> None:
        self.answer.update(due=False, reason=reason, detail=f"{reason} in a line", run=run)

    def check_due(self, name, stage):
        self.asked.append((name, stage))
        if self.refuse is not None:
            raise self.refuse
        return {"round": name, "stage": stage, **self.answer}


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    monkeypatch.setattr(queue, "_comms_installed", lambda comms: False)
    monkeypatch.setattr(tick, "_settings", lambda: {"queue.enabled": True})
    monkeypatch.setattr(tick, "claude_stable_prefix_supported", lambda: True)


@pytest.fixture(autouse=True)
def started(monkeypatch) -> list[str]:
    """A command job the pick would start is left waiting: no `moxi rounds check` runs."""
    seen: list[str] = []

    def start_command(self, job, *, request_id=None):
        seen.append(job.job_id)

    monkeypatch.setattr(tick._Tick, "_start_command", start_command)
    return seen


class Line:
    """rounds' `next_line`: what `said` holds, for every stage asked; and `drive_due`,
    which drives every end it is given."""

    def __init__(self) -> None:
        self.said = {"needs": "lead", "line": None, "step": None}
        self.ended: list[dict] = []

    def next_line(self, name, stage=None):
        return dict(self.said)

    def drive_due(self, ended=()):
        self.ended += [dict(row) for row in ended]
        return [{"job": row["job"], "run": row["run"], "answer": "driven"} for row in ended]


@pytest.fixture(autouse=True)
def line(monkeypatch) -> Line:
    """The next line a round job's end reads at its release: a lead's, with no line,
    unless set; every end driven."""
    found = Line()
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
    return CheckDue(worktree)


@pytest.fixture
def brief(tmp_path):
    path = tmp_path / "b.md"
    path.write_text("Build it.\n")
    return path


def find(job_id: str) -> queue_store.Job:
    conn = store.connect()
    try:
        found = queue_store.find(conn, job_id)
        assert found is not None
        return found
    finally:
        conn.close()


def all_jobs() -> list[queue_store.Job]:
    conn = store.connect()
    try:
        return queue_store.jobs(conn)
    finally:
        conn.close()


def events(job_id: str, kind: str | None = None) -> list[queue_store.QueueEvent]:
    conn = store.connect()
    try:
        found = queue_store.events(conn, find(job_id).seq)
    finally:
        conn.close()
    return [e for e in found if kind is None or e.kind == kind]


def all_events(kind: str) -> list[queue_store.QueueEvent]:
    conn = store.connect()
    try:
        return [e for job in queue_store.jobs(conn) for e in queue_store.events(conn, job.seq)
                if e.kind == kind]
    finally:
        conn.close()


def add_build(brief, tmp_path, job_id: str = "b", **flags) -> queue_store.Job:
    queue.add(queue.Asked(brief_file=str(brief), caller_cwd=str(tmp_path), job_id=job_id,
                          round="p/r", stage="B2", step="build", harness="claude",
                          **flags))
    return find(job_id)


def add_plain(brief, tmp_path, job_id: str, **flags) -> queue_store.Job:
    work_dir = tmp_path / "work" / job_id
    work_dir.mkdir(parents=True, exist_ok=True)
    queue.add(queue.Asked(brief_file=str(brief), caller_cwd=str(tmp_path), cwd=str(work_dir),
                          job_id=job_id, harness="claude", **flags))
    return find(job_id)


def run_tick(rounds, check, teller=None):
    return tick.tick(room_api=Usage(), teller=teller, launch=Launcher(), rounds_api=rounds,
                     check_api=check)


def running(brief, tmp_path, rounds, check, job_id: str = "b") -> queue_store.Job:
    add_build(brief, tmp_path, job_id)
    run_tick(rounds, check)
    job = find(job_id)
    assert job.state == "running", job.reason
    return job


def checks_added() -> list[queue_store.Job]:
    return [j for j in all_jobs() if (j.settings.get(round_step.ROUND_STEP) or {}).get(
        "step") == "check" and j.is_command]


def settle_by_waiter(job_id: str) -> queue_store.Job:
    """Settle the ended run as its waiter does, outside the tick."""
    conn = store.connect()
    try:
        job = queue_store.find(conn, job_id)
        row = store.get(conn, job.request_id)
        settled = tick.settle(conn, job, row, tick.end_of(conn, row), room_api=None)
    finally:
        conn.close()
    assert settled is not None and settled.state == "done"
    return settled


# -- queued -----------------------------------------------------------------------------


def test_a_lone_build_ending_done_queues_one_check_with_its_step_the_lead_and_own_chain(
        brief, tmp_path, rounds, check, worktree):
    job = running(brief, tmp_path, rounds, check)
    assert check.asked == []
    end_row(job.request_id, 0)
    done = run_tick(rounds, check)
    assert check.asked == [("p/r", "B2")]
    build = find("b")
    assert build.state == "done"
    assert queue_store.CHECK_OWED not in build.settings
    [added] = checks_added()
    assert added.command[1:] == ["rounds", "check", "p/r", "B2", "--if-due"]
    assert (added.state, added.cwd, added.notify, added.work) == (
        "waiting", str(worktree), LEAD, "command")
    assert added.chain == added.job_id != build.chain
    assert added.settings[queue.NOTIFY_ON] == "failed"
    assert added.settings["one_per"] == "folder"
    assert added.settings[round_step.ROUND_STEP] == {"round": "p/r", "stage": "B2",
                                                     "step": "check", "role": None}
    [queued] = events("b", queued_check.QUEUED)
    assert queued.detail == {"round": "p/r", "stage": "B2", "tip": TIP,
                             "job": added.job_id}
    assert queued.once_key == queue_store.CHECK_AFTER.format(seq=build.seq)
    assert events("b", queued_check.NOT_QUEUED) == []
    assert f"b: queued {added.job_id}, the check of p/r B2" in done.lines


@pytest.mark.parametrize("reason", ["check-passed-at-tip", "build-ended", "check-not-ready",
                                    "check-step-owned"])
def test_none_is_queued_when_rounds_reads_the_check_not_due(brief, tmp_path, rounds, check,
                                                            reason):
    job = running(brief, tmp_path, rounds, check)
    check.not_due(reason, run={"n": 4, "exit": 0, "log": "/logs/4.log"}
                  if reason == "check-passed-at-tip" else None)
    end_row(job.request_id, 0)
    teller = Teller()
    done = run_tick(rounds, check, teller=teller)
    assert checks_added() == []
    [not_queued] = events("b", queued_check.NOT_QUEUED)
    assert not_queued.detail["reason"] == reason
    assert not_queued.detail["detail"] == f"{reason} in a line"
    assert events("b", queued_check.QUEUED) == []
    assert all_events(queued_check.FAILED_AT_TIP) == []
    assert [text for _, _, text in teller.sent] == ["queue: b: b ended done."]
    assert f"b: no check of p/r B2 queued ({reason})" in done.lines


def test_a_failed_run_at_the_tip_is_told_to_the_lead_once_per_tip(brief, tmp_path, rounds,
                                                                   check):
    check.not_due("check-failed-at-tip", run={"n": 7, "exit": 1, "log": "/logs/7.log"})
    job = running(brief, tmp_path, rounds, check)
    end_row(job.request_id, 0)
    teller = Teller()
    run_tick(rounds, check, teller=teller)
    assert checks_added() == []
    [not_queued] = events("b", queued_check.NOT_QUEUED)
    assert not_queued.detail["reason"] == "check-failed-at-tip"
    [failed] = events("b", queued_check.FAILED_AT_TIP)
    assert failed.detail == {"round": "p/r", "stage": "B2", "tip": TIP,
                             "run": {"n": 7, "exit": 1, "log": "/logs/7.log"}}
    told = (f"p/r B2: its build ended, but the check at its tip {TIP[:12]} failed "
            "(exit 1): /logs/7.log")
    assert sorted((to[0], text) for _, to, text in teller.sent) == [
        (LEAD, told), (LEAD, "queue: b: b ended done.")]
    # A second build of the stage ending at the same tip tells nothing new.
    again = running(brief, tmp_path, rounds, check, job_id="b-again")
    end_row(again.request_id, 0)
    teller.sent.clear()
    run_tick(rounds, check, teller=teller)
    assert [e.detail["reason"] for e in events("b-again", queued_check.NOT_QUEUED)] == [
        "check-failed-at-tip"]
    assert events("b-again", queued_check.FAILED_AT_TIP) == []
    assert len(all_events(queued_check.FAILED_AT_TIP)) == 1
    assert [text for _, _, text in teller.sent] == ["queue: b-again: b-again ended done."]
    assert checks_added() == []


def test_a_run_ended_at_its_time_limit_at_the_tip_is_told_as_such(brief, tmp_path, rounds,
                                                                  check):
    check.not_due("check-failed-at-tip", run={"n": 8, "exit": None, "log": "/logs/8.log"})
    job = running(brief, tmp_path, rounds, check)
    end_row(job.request_id, 0)
    teller = Teller()
    run_tick(rounds, check, teller=teller)
    told = (f"p/r B2: its build ended, but the check at its tip {TIP[:12]} was ended at "
            "its time limit: /logs/8.log")
    assert sorted((to[0], text) for _, to, text in teller.sent) == [
        (LEAD, told), (LEAD, "queue: b: b ended done.")]


@pytest.mark.parametrize("when", ["before-end", "after-end", "after-settle"])
@pytest.mark.parametrize("kind", ["after", "check-step"])
def test_a_job_that_arranges_the_check_already_stands_the_tick_aside(
        brief, tmp_path, rounds, check, when, kind):
    """A job carrying the stage's check step, added while the build runs, after its run
    ended, or after its waiter settled it, before the tick's reading, stands the tick
    aside; a job `--after` the build (a verification is queued that way) does not."""
    job = running(brief, tmp_path, rounds, check)

    def arrange():
        if kind == "after":
            add_plain(brief, tmp_path, "next", after=("b",))
        else:
            queue.add(queue.Asked(brief_file=str(brief), caller_cwd=str(tmp_path),
                                  job_id="next", round="p/r", stage="B2", step="check",
                                  harness="claude"))

    if when == "before-end":
        arrange()
    end_row(job.request_id, 0)
    if when == "after-settle":
        settled = settle_by_waiter("b")
        assert settled.settings[queue_store.CHECK_OWED] is True
    if when != "before-end":
        arrange()
    done = run_tick(rounds, check)
    if kind == "after":
        assert queue_store.CHECK_OWED not in find("b").settings
        assert len(checks_added()) == 1
        assert events("b", queued_check.NOT_QUEUED) == []
        return
    # The reading waits for that job, its mark kept with no try counted.
    assert checks_added() == []
    assert events("b", queued_check.NOT_QUEUED) == []
    assert find("b").settings[queue_store.CHECK_OWED] is True
    assert queue_store.CHECK_OWED_TRIES not in find("b").settings
    [held] = events("b", queued_check.HELD)
    assert held.detail["reason"] == queued_check.JOB_CHECKS
    assert "next" in held.detail["detail"]
    assert any(line.startswith("b: the check of p/r B2 waits: job-checks-stage: ")
               for line in done.lines)


def test_a_job_after_another_job_does_not_stand_the_check_aside(brief, tmp_path, rounds,
                                                                check):
    job = running(brief, tmp_path, rounds, check)
    add_plain(brief, tmp_path, "other")
    add_plain(brief, tmp_path, "next", after=("other",))
    end_row(job.request_id, 0)
    run_tick(rounds, check)
    assert len(checks_added()) == 1


def test_a_failed_build_queues_none(brief, tmp_path, rounds, check):
    job = running(brief, tmp_path, rounds, check)
    end_row(job.request_id, 3)
    run_tick(rounds, check)
    build = find("b")
    assert build.state == "failed"
    assert queue_store.CHECK_OWED not in build.settings
    assert check.asked == [] and checks_added() == []
    assert events("b", queued_check.QUEUED) == events("b", queued_check.NOT_QUEUED) == []


def test_a_job_with_no_round_step_queues_none(brief, tmp_path, rounds, check):
    write_rotation(("c1", "claude", 1))
    add_plain(brief, tmp_path, "plain", work="build")
    run_tick(rounds, check)
    end_row(find("plain").request_id, 0)
    run_tick(rounds, check)
    plain = find("plain")
    assert plain.state == "done" and queue_store.CHECK_OWED not in plain.settings
    assert check.asked == [] and checks_added() == []
    assert events("plain", queued_check.QUEUED) == events(
        "plain", queued_check.NOT_QUEUED) == []


def test_a_build_jobs_other_steps_queue_none(brief, tmp_path, rounds, check, monkeypatch):
    # A rounds without `launch_results`: a run that never claimed its step ends done.
    monkeypatch.setattr(step_result, "rounds_api", lambda: None)
    queue.add(queue.Asked(brief_file=str(brief), caller_cwd=str(tmp_path), job_id="v",
                          round="p/r", stage="B2", step="land", harness="claude"))
    run_tick(rounds, check)
    end_row(find("v").request_id, 0)
    run_tick(rounds, check)
    assert find("v").state == "done" and check.asked == [] and checks_added() == []


def test_two_ticks_and_two_readings_of_one_build_queue_one_check(brief, tmp_path, rounds,
                                                                 check):
    job = running(brief, tmp_path, rounds, check)
    end_row(job.request_id, 0)
    owed = settle_by_waiter("b")
    run_tick(rounds, check)
    run_tick(rounds, check)
    conn = store.connect()
    try:
        # A reading from a stale copy of the job, as a second tick racing the first.
        assert queued_check.follow(conn, owed, check,
                                   at=datetime.now(timezone.utc)) is None
        assert queue_store.owed_checks(conn) == []
    finally:
        conn.close()
    assert check.asked == [("p/r", "B2"), ("p/r", "B2")]
    assert len(checks_added()) == 1
    assert len(events("b", queued_check.QUEUED)) == 1


def test_the_builds_chain_end_is_told_as_without_a_queued_check(brief, tmp_path, rounds,
                                                                check):
    teller = Teller()
    teller.owner = "owner"
    job = running(brief, tmp_path, rounds, check)
    end_row(job.request_id, 0)
    run_tick(rounds, check, teller=teller)
    [added] = checks_added()
    [notice] = events("b", "notice")
    # The run's end notice, marked as such, classed again at its release.
    assert notice.detail == {"to": [LEAD], "text": "queue: b: b ended done.",
                             "needs": "lead", queue_store.DRIVE_END: "done"}
    assert notice.once_key.startswith(f"done:{job.seq}:")
    assert [(to, text) for _, to, text in teller.sent] == [
        (["owner"], "queue: b: b ended done."), ([LEAD], "queue: b: b ended done.")]
    assert find("b").chain == "b" and added.chain != "b"
    assert events(added.job_id, "notice") == []


@pytest.mark.parametrize(("api", "reason"), [
    (None, queued_check.NO_ROUNDS),
    (..., queued_check.NO_ROUNDS),
    ("refuses", queued_check.ROUNDS_REFUSED),
    ("gone", queued_check.NO_WORKTREE),
])
def test_without_rounds_a_refusal_or_the_worktree_none_is_queued(
        brief, tmp_path, rounds, check, monkeypatch, api, reason):
    monkeypatch.setattr(queued_check, "rounds_api", lambda: None)
    job = running(brief, tmp_path, rounds, check)
    end_row(job.request_id, 0)
    given = check
    if api == "refuses":
        check.refuse = Refused()
    elif api == "gone":
        check.answer["cwd"] = str(tmp_path / "no-such-worktree")
    else:
        given = api
    run_tick(rounds, given)
    assert checks_added() == []
    if reason in queued_check.UNREAD:
        # A reading that failed to read keeps the mark and counts a try.
        assert events("b", queued_check.NOT_QUEUED) == []
        assert find("b").settings[queue_store.CHECK_OWED] is True
        assert find("b").settings[queue_store.CHECK_OWED_TRIES] == 1
        return
    [not_queued] = events("b", queued_check.NOT_QUEUED)
    assert not_queued.detail["reason"] == reason
    assert queue_store.CHECK_OWED not in find("b").settings


def test_an_again_copy_of_a_build_owing_its_reading_does_not_owe_it(brief, tmp_path, rounds,
                                                                     check):
    job = running(brief, tmp_path, rounds, check)
    end_row(job.request_id, 0)
    assert settle_by_waiter("b").settings[queue_store.CHECK_OWED] is True
    assert queue_store.CHECK_OWED in queue.NOT_COPIED
    queue.add(queue.Asked(caller_cwd=str(tmp_path), job_id="b-2", again="b"))
    assert queue_store.CHECK_OWED not in find("b-2").settings


# -- the queued check's ends ------------------------------------------------------------


def queued_check_job(brief, tmp_path, rounds, check) -> queue_store.Job:
    job = running(brief, tmp_path, rounds, check)
    end_row(job.request_id, 0)
    run_tick(rounds, check)
    [added] = checks_added()
    return added


def settle_check(job: queue_store.Job, status: int, teller: Teller) -> queue_store.Job:
    """End the queued check's run with `status`, drive and release it, and tell its
    notices."""
    conn = store.connect()
    try:
        running_job = queue_store.update(
            conn, job.seq, expect=("waiting",), state="running", request_id="rq-check",
            entry="command", runs=[{"n": 1, "request_id": "rq-check", "entry": "command",
                                    "harness": "command", "cwd": job.cwd}])
        ended = tick.settle(conn, running_job, None, {"status": status, "signal": None},
                            room_api=None)
        # As the next tick: the end handed to rounds, its notices released, then told.
        api, why = round_drive.rounds_api()
        round_drive.release(conn, round_drive.drive(conn, api, why), api)
        tick.tell_notices(conn, teller, retry=False)
    finally:
        conn.close()
    return ended


@pytest.mark.parametrize(("status", "owner", "needs", "told"), [
    (0, "owner", "lead", [["owner"], [LEAD]]),
    (0, "owner", "none", []),
    (1, "owner", "none", [["owner"], [LEAD]]),
    (0, "", "lead", [[LEAD]]),
    (1, "", "lead", [[LEAD]]),
])
def test_the_queued_checks_end_is_told_by_its_class(brief, tmp_path, rounds, check, line,
                                                    status, owner, needs, told):
    line.said = {"needs": needs, "line": None, "step": "finish"}
    added = queued_check_job(brief, tmp_path, rounds, check)
    teller = Teller()
    teller.owner = owner
    ended = settle_check(added, status, teller)
    assert ended.state == ("done" if status == 0 else "failed")
    assert [to for _, to, text in teller.sent if added.job_id in text] == told


def command(tmp_path, job_id: str, *after: str) -> None:
    """Queue a command job in a folder of its own; the `started` fixture runs none."""
    work_dir = tmp_path / "work" / job_id
    work_dir.mkdir(parents=True)
    queue.add(queue.Asked(command=True, argv=("true",), caller_cwd=str(tmp_path),
                          cwd=str(work_dir), job_id=job_id, after=after))


def end_job(job_id: str, state: str) -> None:
    conn = store.connect()
    try:
        assert queue_store.update(conn, find(job_id).seq, state=state) is not None
    finally:
        conn.close()


def released(job_id: str) -> list[str]:
    return [e.detail["text"] for e in events(job_id, "notice")
            if e.once_key.startswith("after-released:")]


@pytest.mark.parametrize("end", ["done", "failed", "removed"])
def test_a_job_after_the_queued_check_waits_for_its_end_and_goes_on_whatever_it_is(
        brief, tmp_path, rounds, check, end):
    added = queued_check_job(brief, tmp_path, rounds, check)
    add_plain(brief, tmp_path, "next", after=(added.job_id,))
    run_tick(rounds, check)
    assert (find("next").state, find("next").reason) == ("waiting", f"after {added.job_id}")
    teller = Teller()
    if end == "removed":
        queue.remove(added.job_id)
    else:
        settle_check(added, 0 if end == "done" else 1, teller)
    run_tick(rounds, check)
    assert (find("next").state, find("next").reason) == ("running", None)
    finish_gate = ("A landing released this way is refused at the finish gate, because no "
                   "check has passed at the tip.")
    assert released("next") == ([] if end == "done" else [
        f"queue: next: next waited on {added.job_id}, the check the tick queued for p/r B2, "
        f"which ended {end}; a check the tick queued holds no job, so next goes on. "
        f"{finish_gate}"])
    if end == "failed":
        [failed] = {text for _, _, text in teller.sent if added.job_id in text}
        assert ("Waiting on it: 1 job(s), first next; a check the tick queued holds none of "
                f"them. {finish_gate}") in failed
        assert "Held behind it" not in failed


def test_a_released_job_stays_released_once_the_check_is_swept(brief, tmp_path, rounds,
                                                               check):
    added = queued_check_job(brief, tmp_path, rounds, check)
    add_plain(brief, tmp_path, "other")
    add_plain(brief, tmp_path, "next", after=(added.job_id, "other"))
    settle_check(added, 1, Teller())
    run_tick(rounds, check)
    assert find("next").reason == "after other"
    [check_binding, other_binding] = find("next").settings["after"]
    assert check_binding["released"] == "failed" and "released" not in other_binding
    conn = store.connect()
    try:
        with conn:
            conn.execute("DELETE FROM queue_events WHERE job_seq = ?", (added.seq,))
            conn.execute("UPDATE queue_jobs SET ended_at = ? WHERE seq = ?",
                         (store.stamp(datetime.now(timezone.utc) - timedelta(days=400)),
                          added.seq))
        queue_store.sweep(conn, 90)
        assert queue_store.get(conn, added.seq) is None
    finally:
        conn.close()
    end_job("other", "done")
    run_tick(rounds, check)
    assert find("next").state == "running"
    assert len(released("next")) == 1


@pytest.mark.parametrize("kind", ["again-copy", "other-job"])
def test_a_job_after_any_other_failed_job_is_held(brief, tmp_path, rounds, check, kind):
    added = queued_check_job(brief, tmp_path, rounds, check)
    if kind == "again-copy":
        settle_check(added, 1, Teller())
        queue.add(queue.Asked(caller_cwd=str(tmp_path), job_id="dep", command=True,
                              again=added.job_id), rounds=rounds)
        assert find("dep").settings[round_step.ROUND_STEP]["step"] == "check"
    else:
        command(tmp_path, "dep")
    add_plain(brief, tmp_path, "next", after=("dep",))
    end_job("dep", "failed")
    run_tick(rounds, check)
    assert (find("next").state, find("next").reason) == ("waiting", "after-failed dep")
    assert released("next") == []


def test_the_launchers_words_for_rounds_say_a_check_follows_a_build():
    words = module.OPTIONAL["rounds"]
    assert "a stage's check due after its build job ends is queued" in words
    assert "no check follows a build" in words


# -- one read of rounds per tick --------------------------------------------------------


class Reading(Rounds):
    """rounds' read API with `reading()`: `queue_work`, `step_launch` and `check_due`
    each note how many `reading()` blocks were open when called."""

    def __init__(self, cwd) -> None:
        super().__init__(cwd)
        self.due = CheckDue(cwd)
        self.open = 0
        self.entered = 0
        self.calls: list[tuple[str, int]] = []

    @contextmanager
    def reading(self):
        self.entered += 1
        self.open += 1
        try:
            yield
        finally:
            self.open -= 1

    def queue_work(self):
        self.calls.append(("queue_work", self.open))
        return super().queue_work()

    def step_launch(self, name, step, stage=None):
        self.calls.append(("step_launch", self.open))
        return super().step_launch(name, step, stage)

    def check_due(self, name, stage):
        self.calls.append(("check_due", self.open))
        return self.due.check_due(name, stage)


def test_a_tick_makes_every_call_of_rounds_inside_one_reading_block(
        monkeypatch, brief, tmp_path, worktree):
    api = Reading(worktree)
    monkeypatch.setattr(round_step, "rounds_api", lambda: api)
    write_rotation(("c1", "claude", 1))
    job = running(brief, tmp_path, api, api)
    end_row(job.request_id, 0)
    api.entered, api.calls = 0, []
    run_tick(api, api)
    assert api.entered == 1
    assert {"queue_work", "check_due"} <= {call for call, _ in api.calls}
    assert all(open_ == 1 for _, open_ in api.calls), api.calls
    assert api.open == 0
    [added] = checks_added()
    assert added.command[1:] == ["rounds", "check", "p/r", "B2", "--if-due"]


def test_a_rounds_api_without_reading_ticks_in_no_block(tmp_path):
    for rounds_api, check_api in ((None, None), (None, ...), (Rounds(tmp_path), None),
                                  (None, CheckDue(tmp_path))):
        with tick._rounds_reading(rounds_api, check_api) as found:
            assert found is None


# -- the check after a verdict: a small stage and its ends -------------------------------


class Stage:
    """rounds' read API at interface 12 for one stage, following a small state: its
    branch's tip, the tips whose verification counts, whether a finding is open, the
    check's runs at each tip, and the launches that recorded a verdict. `check_due` reads
    them in rounds' order, `launch_results` answers for the launches; `ran` is what the
    early job's or the check job's run does to them."""

    def __init__(self, cwd, *, wait: bool = True, early: bool = True,
                 verify: bool = True) -> None:
        self.cwd = str(cwd)
        self.wait, self.early, self.verify = wait, early, verify
        self.commits = 0
        self.tip = ""
        self.commit()
        self.verdicts: set[str] = set()
        self.finding = False
        self.recorded: dict[str, dict] = {}
        self.runs: dict[str, list[int]] = {}
        self.no_tip = False
        #: rounds' reason that a whole check of the stage runs or waits elsewhere, or None.
        self.elsewhere: str | None = None
        self.lead: str | None = LEAD
        self.refuse: Exception | None = None
        self.asked: list[tuple[str, str]] = []

    def commit(self) -> str:
        self.commits += 1
        self.tip = f"{self.commits:040x}"
        return self.tip

    def counts(self) -> bool:
        """Whether a verdict counts at the tip, or none is waited for."""
        return not (self.wait and self.verify) or self.tip in self.verdicts

    def verified(self, *, publishable: bool, launch: str) -> None:
        """A verdict recorded at the tip from inside `launch`."""
        if publishable:
            self.verdicts.add(self.tip)
        self.finding = not publishable
        self.recorded[launch] = {
            "round": "p/r", "stage": "B2", "step": queued_check.VERIFY,
            "claimed": {"n": 1, "at": store.now()},
            "result": {"kind": "build", "pass": "full",
                       "verdict": "publishable" if publishable else "fold-first",
                       "report": "r.md", "n": 2, "at": store.now()}}

    def launch_results(self, launches, since=None, steps=None) -> dict:
        found = {launch: {"round": mark["round"], "stage": mark["stage"],
                          "step": mark["step"], "claimed": None, "result": None}
                 for launch, mark in (steps or {}).items()
                 if mark["step"] == queued_check.VERIFY}
        return found | {launch: self.recorded[launch] for launch in launches
                        if launch in self.recorded}

    def answer(self, name: str = "p/r", stage: str = "B2") -> dict:
        tip = None if self.no_tip else self.tip
        said = {"round": name, "stage": stage, "due": False, "reason": None,
                "detail": None, "cwd": self.cwd, "lead": self.lead, "tip": tip,
                "run": None, "early": False}

        def not_due(reason: str, **more) -> dict:
            return {**said, "reason": reason, "detail": f"{reason} at {self.tip[:12]}",
                    **more}

        at_tip = self.runs.get(tip, []) if tip else []
        if at_tip:
            passed = 0 in at_tip
            code = 0 if passed else at_tip[-1]
            run = {"n": len(at_tip), "exit": code, "log": f"/logs/{tip[:6]}.log"}
            return not_due("check-passed-at-tip" if passed else "check-failed-at-tip",
                           run=run)
        if self.finding:
            return not_due("check-not-ready")
        if self.elsewhere is not None:
            return not_due(self.elsewhere)
        if not self.counts():
            return not_due("check-waits-verdict", early=self.early)
        return {**said, "due": True}

    def check_due(self, name, stage):
        self.asked.append((name, stage))
        if self.refuse is not None:
            raise self.refuse
        return self.answer(name, stage)

    def ran(self, job: queue_store.Job, how: str) -> int:
        """The exit of the early job's or check job's run that ends `how` (`pass`,
        `fail`, `dies`), as `moxi rounds check --if-due` would end it here: a check job
        runs the check only where it is due at the tip it finds."""
        if how == "dies" or queued_check.EARLY in job.command:
            return 1 if how in ("dies", "fail") else 0
        if self.answer()["due"]:
            code = 0 if how == "pass" else 1
            self.runs.setdefault(self.tip, []).append(code)
            return code
        return 0 if how == "pass" else 1


class World:
    """One stage's jobs, ended in a chosen order, read by ticks a minute and a second
    apart."""

    def __init__(self, stage: Stage, rounds, brief, tmp_path) -> None:
        self.stage, self.rounds = stage, rounds
        self.brief, self.tmp_path = brief, tmp_path
        self.at = datetime.now(timezone.utc)
        self.teller = Teller()
        self.added = 0
        self.ticks = 0
        #: The `check_api` each tick is given: `...` looks it up as installed.
        self.check_api: object = stage

    def tick(self, times: int = 1, *, step_s: float = queued_check.READ_EVERY_S + 1):
        done = None
        for _ in range(times):
            self.at += timedelta(seconds=step_s)
            done = tick.tick(room_api=Usage(), teller=self.teller, launch=Launcher(),
                             rounds_api=self.rounds, check_api=self.check_api, at=self.at,
                             result_api=self.stage)
            self.ticks += 1
        return done

    def add(self, step: str, *, urgent: bool = False, job_id: str | None = None,
            **flags) -> str:
        """Add an agent job of the stage's `step`."""
        self.added += 1
        job_id = job_id or f"{step}-{self.added}"
        queue.add(queue.Asked(brief_file=str(self.brief), caller_cwd=str(self.tmp_path),
                              job_id=job_id, round="p/r", stage="B2", step=step,
                              harness="claude", urgent=urgent, **flags))
        return job_id

    def launch(self, job_id: str) -> None:
        self.tick()
        assert find(job_id).state == "running", find(job_id).reason

    def run_ends(self, job_id: str, status: int) -> queue_store.Job:
        """End the agent job's run with `status`, settled by its waiter."""
        conn = store.connect()
        try:
            job = queue_store.find(conn, job_id)
            store.add_event(conn, "ended", {"status": status, "signal": None,
                                            "at": store.now()},
                            request_id=job.request_id)
            row = store.get(conn, job.request_id)
            settled = tick.settle(conn, job, row, tick.end_of(conn, row), room_api=None,
                                  result_api=self.stage)
        finally:
            conn.close()
        assert settled is not None
        return settled

    def build(self, *, commit: bool = True, urgent: bool = False) -> str:
        """A `build`-step job that commits (with `commit`) and ends `done`."""
        job_id = self.add("build", urgent=urgent)
        self.launch(job_id)
        if commit:
            self.stage.commit()
        assert self.run_ends(job_id, 0).state == "done"
        return job_id

    def started_verification(self, *, urgent: bool = False) -> str:
        job_id = self.add("verify-build", urgent=urgent)
        self.launch(job_id)
        return job_id

    def verification_ends(self, job_id: str, *, publishable: bool = True,
                          dies: bool = False) -> queue_store.Job:
        """The one way a verification ends here: it records its verdict at the tip and
        ends `done`, or dies with none."""
        if dies:
            ended = self.run_ends(job_id, 1)
            assert ended.state == "failed"
            return ended
        self.stage.verified(publishable=publishable, launch=find(job_id).request_id)
        ended = self.run_ends(job_id, 0)
        assert ended.state == "done", ended.reason
        return ended

    def verify(self, *, publishable: bool = True, urgent: bool = False) -> str:
        job_id = self.started_verification(urgent=urgent)
        self.verification_ends(job_id, publishable=publishable)
        return job_id

    def ends(self, job: queue_store.Job, how: str) -> queue_store.Job:
        """End an early job or check job the tick queued: `pass`, `fail`, `dies` or
        `removed`."""
        if how == "removed":
            queue.remove(job.job_id)
            return find(job.job_id)
        status = self.stage.ran(job, how)
        conn = store.connect()
        try:
            running_job = queue_store.update(
                conn, job.seq, expect=("waiting",), state="running",
                request_id=f"rq-{job.job_id}", entry="command",
                runs=[{"n": 1, "request_id": f"rq-{job.job_id}", "entry": "command",
                       "harness": "command", "cwd": job.cwd}])
            ended = tick.settle(conn, running_job, None, {"status": status, "signal": None},
                                room_api=None)
        finally:
            conn.close()
        assert ended is not None
        return ended

    def jobs_added(self) -> int:
        return len(all_jobs())


def early_jobs(*, open_only: bool = False) -> list[queue_store.Job]:
    return [j for j in all_jobs() if queued_check.is_early(j)
            and not (open_only and j.ended)]


def check_jobs(*, open_only: bool = False) -> list[queue_store.Job]:
    return [j for j in all_jobs() if queued_check.is_tick_check(j)
            and not (open_only and j.ended)]


def queued_at() -> dict[str, list[str]]:
    """The tick's check jobs by the tip each was queued at, from their `check-queued`
    events."""
    ids = {j.job_id for j in check_jobs()}
    out: dict[str, list[str]] = {}
    for event in all_events(queued_check.QUEUED):
        if event.detail.get("job") in ids:
            out.setdefault(event.detail["tip"], []).append(event.detail["job"])
    return out


def assert_one_check_at(stage: Stage, tip: str | None) -> None:
    """Exactly one check job queued, at `tip`, or none at all for `tip` None; and none at
    a tip whose verdict never counted."""
    found = queued_at()
    assert found == ({} if tip is None else {tip: found.get(tip, ["none"])}), found
    if tip is not None:
        assert len(found[tip]) == 1, found
    if stage.wait and stage.verify:
        assert set(found) <= stage.verdicts, (found, stage.verdicts)


def assert_quiet(world: World) -> None:
    """Five more ticks add no job."""
    before = world.jobs_added()
    world.tick(5)
    assert world.jobs_added() == before


@pytest.fixture
def stage(worktree):
    return Stage(worktree)


@pytest.fixture
def world(stage, rounds, brief, tmp_path):
    return World(stage, rounds, brief, tmp_path)


# -- every order of a build, its early job, its verification and its check ----------------


def test_order_early_job_ends_first_then_the_verification_queues_one_check(world, stage):
    world.build()
    verifying = world.started_verification()
    [early] = early_jobs()
    assert early.command[-2:] == ["--if-due", queued_check.EARLY]
    world.ends(early, "pass")
    world.tick()
    [read] = events(early.job_id, queued_check.NOT_QUEUED)
    assert read.detail["reason"] == "check-waits-verdict"
    assert check_jobs() == []
    world.verification_ends(verifying)
    world.tick()
    [checking] = check_jobs()
    assert events(verifying, queued_check.QUEUED)[0].detail["job"] == checking.job_id
    world.ends(checking, "pass")
    world.tick()
    [read] = events(checking.job_id, queued_check.NOT_QUEUED)
    assert read.detail["reason"] == "check-passed-at-tip"
    assert_one_check_at(stage, stage.tip)
    assert_quiet(world)


def test_order_verification_ends_while_the_early_job_waits_then_its_end_queues_the_check(
        world, stage):
    world.build()
    verifying = world.started_verification()
    [early] = early_jobs()
    world.verification_ends(verifying)
    world.tick()
    [read] = events(verifying, queued_check.HELD)
    assert read.detail["reason"] == queued_check.JOB_CHECKS
    assert early.job_id in read.detail["detail"]
    assert check_jobs() == []
    world.ends(early, "pass")
    world.tick()
    [checking] = check_jobs()
    # The held reading of the verification is read again first, and queues it.
    assert events(verifying, queued_check.QUEUED)[0].detail["job"] == checking.job_id
    assert events(early.job_id, queued_check.HELD)[0].detail["reason"] == (
        queued_check.JOB_CHECKS)
    assert_one_check_at(stage, stage.tip)
    world.ends(checking, "pass")
    assert_quiet(world)
    assert_one_check_at(stage, stage.tip)


def test_order_both_ends_read_in_one_tick_queue_one_check(world, stage):
    world.build()
    verifying = world.started_verification()
    [early] = early_jobs()
    world.ends(early, "pass")
    world.verification_ends(verifying)
    world.tick()
    [checking] = check_jobs()
    reasons = {e.job_id: e.detail.get("reason") for e in all_events(queued_check.HELD)
               if e.job_id in (early.job_id, verifying)}
    queued_by = [e.job_id for e in all_events(queued_check.QUEUED)
                 if e.detail.get("job") == checking.job_id]
    assert len(queued_by) == 1
    other = verifying if queued_by == [early.job_id] else early.job_id
    assert reasons[other] == queued_check.JOB_CHECKS
    assert_one_check_at(stage, stage.tip)
    world.ends(checking, "pass")
    assert_quiet(world)


def test_order_early_job_fails_then_a_verification_after_the_build_queues_the_check(
        world, stage, rounds, check):
    world.build()
    world.tick()
    [early] = early_jobs()
    # A verification queued `--after` the early job never launches: it waits for `done`.
    held = add_plain(world.brief, world.tmp_path, "held-verify", after=(early.job_id,))
    verifying = world.started_verification()
    world.ends(early, "fail")
    world.tick()
    assert events(early.job_id, queued_check.NOT_QUEUED)[0].detail["reason"] == (
        "check-waits-verdict")
    assert find(held.job_id).reason == f"after-failed {early.job_id}"
    assert check_jobs() == []
    world.verification_ends(verifying)
    world.tick()
    assert_one_check_at(stage, stage.tip)
    world.ends(check_jobs()[0], "pass")
    assert_quiet(world)
    assert find(held.job_id).state == "waiting"


def test_order_something_to_fix_a_fix_and_a_second_verification_queue_one_check_at_the_new_tip(
        world, stage):
    world.build()
    old_tip = stage.tip
    world.tick()
    [early] = early_jobs()
    world.ends(early, "pass")
    first = world.verify(publishable=False)
    world.tick()
    assert events(first, queued_check.NOT_QUEUED)[0].detail["reason"] == "check-not-ready"
    fix = world.build()
    world.tick()
    assert events(fix, queued_check.NOT_QUEUED)[0].detail["reason"] == "check-not-ready"
    assert check_jobs() == [] and len(early_jobs()) == 1
    second = world.verify()
    world.tick()
    [checking] = check_jobs()
    assert events(second, queued_check.QUEUED)[0].detail == {
        "round": "p/r", "stage": "B2", "tip": stage.tip, "job": checking.job_id}
    assert stage.tip != old_tip
    assert_one_check_at(stage, stage.tip)
    world.ends(checking, "pass")
    assert_quiet(world)


@pytest.mark.parametrize("case", ["early-gone-before-verdict", "early-gone-after-reading",
                                  "check-gone", "verification-dies"])
@pytest.mark.parametrize("how", ["removed", "dies"])
def test_order_a_job_removed_or_dead(world, stage, case, how):
    world.build()
    world.tick()
    [early] = early_jobs()
    verifying = world.started_verification()
    if case == "early-gone-before-verdict":
        world.ends(early, how)
        world.tick()
        world.verification_ends(verifying)
        world.tick()
        expected = stage.tip
    elif case == "early-gone-after-reading":
        world.verification_ends(verifying)
        world.tick()
        assert events(verifying, queued_check.HELD)[0].detail["reason"] == (
            queued_check.JOB_CHECKS)
        world.ends(early, how)
        world.tick()
        expected = stage.tip
    elif case == "check-gone":
        world.ends(early, "pass")
        world.verification_ends(verifying)
        world.tick()
        [checking] = check_jobs()
        world.ends(checking, how)
        world.tick()
        assert events(checking.job_id, queued_check.NOT_QUEUED)[0].detail["reason"] == (
            queued_check.QUEUED_AT_TIP)
        # A later end at that tip reads the same: no second check job.
        world.verify()
        world.tick()
        expected = stage.tip
    else:
        world.ends(early, "pass")
        world.verification_ends(verifying, dies=True)
        world.tick()
        # No verdict ever counts: no check job at all.
        expected = None
    assert_one_check_at(stage, expected)
    for job in check_jobs(open_only=True):
        world.ends(job, "pass")
    assert_quiet(world)


@pytest.mark.parametrize("where", ["between-ends", "inside-reading"])
def test_order_the_ticks_process_stops_and_the_next_tick_goes_on(world, stage, monkeypatch,
                                                                 where):
    world.build()
    verifying = world.started_verification()
    [early] = early_jobs()
    world.ends(early, "pass")
    world.tick()
    world.verification_ends(verifying)
    if where == "inside-reading":
        def stop(*args, **kwargs):
            raise KeyboardInterrupt

        monkeypatch.setattr(queue_store, "_add_event", stop)
        with pytest.raises(KeyboardInterrupt):
            world.tick()
        monkeypatch.undo()
        assert check_jobs() == []
        assert find(verifying).settings[queue_store.CHECK_OWED] is True
    world.tick()
    assert_one_check_at(stage, stage.tip)
    world.ends(check_jobs()[0], "pass")
    assert_quiet(world)


class Interfaces:
    """`moxi.modules` offering rounds at `offered` interfaces, its API `api`; every other
    module as installed."""

    def __init__(self, modules, api, offered) -> None:
        self.api, self.offered = api, set(offered)
        self.real_available, self.real_load = modules.available, modules.load

    def available(self, name):
        return name == "rounds" or self.real_available(name)

    def load(self, name, *, interface=None):
        if name != "rounds":
            return self.real_load(name, interface=interface)
        ok = interface is None or interface in self.offered
        return SimpleNamespace(ok=ok, state="present", api=self.api if ok else None)


@pytest.fixture
def interfaces(monkeypatch, stage):
    from moxi import modules

    found = Interfaces(modules, stage, range(1, 12))
    monkeypatch.setattr(modules, "available", found.available)
    monkeypatch.setattr(modules, "load", found.load)
    return found


def test_order_rounds_without_interface_12_queues_nothing_and_keeps_the_mark(
        world, stage, interfaces):
    world.check_api = ...
    build = world.build()
    world.tick()
    verifying = world.started_verification()
    world.verification_ends(verifying)
    world.tick()
    for job_id in (build, verifying):
        job = find(job_id)
        assert job.settings[queue_store.CHECK_OWED] is True
        assert events(job_id, queued_check.NOT_QUEUED) == []
    assert early_jobs() == check_jobs() == [] and all_events(queued_check.CHECK_KEY) == []
    assert find(build).settings[queue_store.CHECK_OWED_TRIES] == 3
    assert find(verifying).settings[queue_store.CHECK_OWED_TRIES] == 1
    world.tick(queued_check.READ_TRIES - 3)
    gave_up = find(build)
    assert not set(queue_store.CHECK_OWED_KEYS) & set(gave_up.settings)
    [read] = events(build, queued_check.NOT_QUEUED)
    assert read.detail["reason"] == queued_check.NO_ROUNDS
    [notice] = [e for e in events(build, "notice")
                if e.once_key == f"notice:check-unread:{gave_up.seq}"]
    assert notice.detail["to"] == [gave_up.notify]
    assert notice.detail["text"] == (
        f"p/r B2: {build} ended, but its check could not be read after 10 tries "
        f"(no-rounds: rounds with its read API interface {queued_check.ROUNDS_INTERFACE} "
        "is not installed); moxi rounds next names the step")
    assert find(verifying).settings[queue_store.CHECK_OWED_TRIES] == 8
    interfaces.offered.add(12)
    world.tick()
    assert_one_check_at(stage, stage.tip)
    assert events(verifying, queued_check.QUEUED)
    world.ends(check_jobs()[0], "pass")
    assert_quiet(world)


def test_order_a_check_job_finds_the_tip_moved_past_the_verdict_and_the_lead_is_told_once(
        world, stage):
    world.build()
    world.tick()
    [early] = early_jobs()
    world.ends(early, "pass")
    world.verify()
    world.tick()
    [checking] = check_jobs()
    old_tip = stage.tip
    stage.commit()
    world.ends(checking, "pass")
    world.tick()
    [read] = events(checking.job_id, queued_check.NOT_QUEUED)
    assert read.detail["reason"] == "check-waits-verdict"
    [moved] = all_events_keyed("notice:check-moved:")
    assert moved.detail == {"to": [LEAD], "text": (
        f"p/r B2: its check job {checking.job_id} found no counting verdict at "
        f"{stage.tip[:12]} (check-waits-verdict); the verification at this tip comes "
        "first: moxi rounds next"), "needs": "lead"}
    assert len(early_jobs()) == 1 and len(check_jobs()) == 1
    world.verify()
    world.tick()
    found = queued_at()
    assert set(found) == {old_tip, stage.tip} and all(len(v) == 1 for v in found.values())
    assert stage.runs == {}
    world.ends(check_jobs(open_only=True)[0], "pass")
    assert stage.runs == {stage.tip: [0]}
    assert_quiet(world)
    assert len(all_events_keyed("notice:check-moved:")) == 1


@pytest.mark.parametrize("fault", ["raises", "no-tip"])
def test_order_rounds_raises_or_reads_no_tip_at_the_verifications_end(world, stage, fault):
    world.build()
    world.tick()
    [early] = early_jobs()
    world.ends(early, "pass")
    world.tick()
    verifying = world.verify()
    if fault == "raises":
        stage.refuse = Refused()
    else:
        stage.no_tip = True
    world.tick(2)
    job = find(verifying)
    assert job.settings[queue_store.CHECK_OWED] is True
    assert job.settings[queue_store.CHECK_OWED_TRIES] == 2
    assert check_jobs() == [] and events(verifying, queued_check.NOT_QUEUED) == []
    stage.refuse, stage.no_tip = None, False
    world.tick()
    assert not set(queue_store.CHECK_OWED_KEYS) & set(find(verifying).settings)
    assert_one_check_at(stage, stage.tip)
    world.ends(check_jobs()[0], "pass")
    assert_quiet(world)


def all_events_keyed(prefix: str) -> list[queue_store.QueueEvent]:
    conn = store.connect()
    try:
        return [e for job in queue_store.jobs(conn) for e in queue_store.events(conn, job.seq)
                if (e.once_key or "").startswith(prefix)]
    finally:
        conn.close()


# -- orders of our own -----------------------------------------------------------------


def test_two_build_jobs_ending_at_one_tip_queue_one_early_job_and_one_check(world, stage):
    world.build()
    world.build(commit=False)
    world.tick()
    [early] = early_jobs()
    [second] = [j for j in all_jobs() if j.job_id == "build-2"]
    assert events(second.job_id, queued_check.NOT_QUEUED)[0].detail["reason"] == (
        "check-waits-verdict")
    world.ends(early, "pass")
    world.build(commit=False)
    world.tick()
    assert len(early_jobs()) == 1
    world.verify()
    world.tick()
    assert_one_check_at(stage, stage.tip)
    world.ends(check_jobs()[0], "pass")
    assert_quiet(world)


@pytest.mark.parametrize("open_job", ["early", "check"])
def test_a_tip_that_moves_while_a_queued_job_is_open(world, stage, open_job):
    world.build()
    world.tick()
    [early] = early_jobs()
    first_tip = stage.tip
    if open_job == "early":
        stage.commit()
        world.ends(early, "pass")
        world.tick()
        assert events(early.job_id, queued_check.NOT_QUEUED)[0].detail["reason"] == (
            "check-waits-verdict")
        assert check_jobs() == []
        world.verify()
        world.tick()
        assert_one_check_at(stage, stage.tip)
        assert stage.tip != first_tip
        world.ends(check_jobs()[0], "pass")
    else:
        world.ends(early, "pass")
        world.verify()
        world.tick()
        [checking] = check_jobs()
        stage.commit()
        world.verify()
        world.tick()
        # The check job still open stands the reading aside; it runs at the tip it finds.
        assert len(check_jobs()) == 1
        world.ends(checking, "pass")
        world.tick()
        assert stage.runs == {stage.tip: [0]}
        assert queued_at() == {first_tip: [checking.job_id]}
    assert_quiet(world)
    assert len(check_jobs()) == 1


def test_the_verdict_waited_for_with_no_early_parts_queues_no_early_job(worktree, rounds,
                                                                         brief, tmp_path):
    stage = Stage(worktree, early=False)
    world = World(stage, rounds, brief, tmp_path)
    build = world.build()
    world.tick()
    assert early_jobs() == []
    assert events(build, queued_check.NOT_QUEUED)[0].detail["reason"] == (
        "check-waits-verdict")
    verifying = world.verify()
    world.tick()
    [checking] = check_jobs()
    assert events(verifying, queued_check.QUEUED)[0].detail["job"] == checking.job_id
    assert_one_check_at(stage, stage.tip)
    world.ends(checking, "pass")
    assert_quiet(world)


def test_a_flow_with_no_verification_queues_the_check_at_the_builds_end(worktree, rounds,
                                                                        brief, tmp_path):
    stage = Stage(worktree, verify=False)
    world = World(stage, rounds, brief, tmp_path)
    build = world.build()
    world.tick()
    assert early_jobs() == []
    [checking] = check_jobs()
    assert events(build, queued_check.QUEUED)[0].detail["job"] == checking.job_id
    world.ends(checking, "pass")
    assert_quiet(world)
    assert_one_check_at(stage, stage.tip)


def test_a_project_that_does_not_wait_for_a_verdict_queues_the_check_at_the_builds_end(
        worktree, rounds, brief, tmp_path):
    stage = Stage(worktree, wait=False)
    world = World(stage, rounds, brief, tmp_path)
    build = world.build()
    world.tick()
    [checking] = check_jobs()
    assert early_jobs() == []
    assert events(build, queued_check.QUEUED)[0].detail["job"] == checking.job_id
    verifying = world.verify()
    world.tick()
    assert events(verifying, queued_check.HELD)[0].detail["reason"] == (
        queued_check.JOB_CHECKS)
    world.ends(checking, "pass")
    late = world.verify()
    world.tick()
    assert events(late, queued_check.NOT_QUEUED)[0].detail["reason"] == (
        "check-passed-at-tip")
    assert_one_check_at(stage, stage.tip)
    assert_quiet(world)


def test_no_tip_read_queues_nothing_and_keeps_no_key(worktree, rounds, brief, tmp_path):
    stage = Stage(worktree, wait=False)
    stage.no_tip = True
    world = World(stage, rounds, brief, tmp_path)
    build = world.build()
    world.tick()
    assert check_jobs() == [] and all_events(queued_check.CHECK_KEY) == []
    assert events(build, queued_check.NOT_QUEUED) == []
    assert find(build).settings[queue_store.CHECK_OWED_TRIES] == 1
    world.tick(queued_check.READ_TRIES - 1)
    [read] = events(build, queued_check.NOT_QUEUED)
    assert read.detail["reason"] == queued_check.NO_TIP
    assert check_jobs() == [] and all_events(queued_check.CHECK_KEY) == []
    assert_quiet(world)


def test_a_second_verification_at_the_tip_of_a_dead_check_queues_none(world, stage):
    world.build()
    world.tick()
    world.ends(early_jobs()[0], "pass")
    world.verify()
    world.tick()
    [checking] = check_jobs()
    world.ends(checking, "dies")
    world.tick()
    second = world.verify()
    world.tick()
    assert events(second, queued_check.NOT_QUEUED)[0].detail["reason"] == (
        queued_check.QUEUED_AT_TIP)
    assert_one_check_at(stage, stage.tip)
    assert_quiet(world)


def add_check_step(world: World, job_id: str, **flags) -> None:
    queue.add(queue.Asked(brief_file=str(world.brief), caller_cwd=str(world.tmp_path),
                          job_id=job_id, round="p/r", stage="B2", step="check",
                          harness="claude", **flags))


@pytest.mark.parametrize("by", ["hand", "chain"])
def test_a_check_step_job_queued_by_hand_or_a_chain_stands_aside_open_and_is_read_ended(
        world, stage, by):
    world.build()
    world.tick()
    world.ends(early_jobs()[0], "pass")
    verifying = world.started_verification()
    if by == "hand":
        add_check_step(world, "mine")
    else:
        command(world.tmp_path, "first")
        add_check_step(world, "mine", after=("first",), chain="first")
        end_job("first", "done")
    world.verification_ends(verifying)
    world.launch("mine")
    assert events(verifying, queued_check.HELD)[0].detail["reason"] == (
        queued_check.JOB_CHECKS)
    # It ended without running the check: the held reading of the verification, read
    # again, queues the check job.
    assert world.run_ends("mine", 0).settings[queue_store.CHECK_OWED] is True
    world.tick()
    [checking] = check_jobs()
    assert events(verifying, queued_check.QUEUED)[0].detail["job"] == checking.job_id
    world.ends(checking, "pass")
    assert_quiet(world)
    assert_one_check_at(stage, stage.tip)


def test_a_check_step_job_that_ran_the_check_ends_with_none_queued(world, stage):
    world.build()
    world.tick()
    world.ends(early_jobs()[0], "pass")
    world.verify()
    add_check_step(world, "mine")
    world.launch("mine")
    assert events("verify-build-2", queued_check.HELD)[0].detail["reason"] == (
        queued_check.JOB_CHECKS)
    stage.runs[stage.tip] = [0]
    world.run_ends("mine", 0)
    world.tick()
    assert events("mine", queued_check.NOT_QUEUED)[0].detail["reason"] == (
        "check-passed-at-tip")
    assert check_jobs() == []
    assert_quiet(world)


# -- a whole check that already runs or waits elsewhere ------------------------------------


@pytest.mark.parametrize("reason", queued_check.ELSEWHERE)
@pytest.mark.parametrize("end", ["no-result", "result"])
def test_a_check_that_runs_or_waits_elsewhere_holds_the_reading_until_it_ends(
        worktree, rounds, brief, tmp_path, reason, end):
    stage = Stage(worktree, wait=False)
    stage.elsewhere = reason
    world = World(stage, rounds, brief, tmp_path)
    build = world.build()
    world.tick(3)
    assert check_jobs() == []
    assert events(build, queued_check.NOT_QUEUED) == []
    [held] = events(build, queued_check.HELD)
    assert (held.detail["reason"], held.detail["detail"]) == (reason,
                                                              f"{reason} at {stage.tip[:12]}")
    assert find(build).settings[queue_store.CHECK_OWED] is True
    assert queue_store.CHECK_OWED_TRIES not in find(build).settings

    # A reading is made again no sooner than a minute later.
    asked = len(stage.asked)
    world.tick(step_s=1)
    assert len(stage.asked) == asked

    # The other check ends: with no result the check is due and queued; with one, rounds
    # says so and nothing is.
    stage.elsewhere = None
    if end == "result":
        stage.runs[stage.tip] = [0]
    world.tick()
    assert queue_store.CHECK_OWED not in find(build).settings
    if end == "result":
        assert check_jobs() == []
        assert events(build, queued_check.NOT_QUEUED)[0].detail["reason"] == (
            "check-passed-at-tip")
    else:
        [checking] = check_jobs()
        assert events(build, queued_check.QUEUED)[0].detail["job"] == checking.job_id
        world.ends(checking, "pass")
    assert_quiet(world)
    assert_one_check_at(stage, None if end == "result" else stage.tip)


def add_check_command(world: World, job_id: str, *words: str) -> None:
    """A command job, with no round step, that runs `moxi rounds check p/r B2 *words`."""
    work_dir = world.tmp_path / "work" / job_id
    work_dir.mkdir(parents=True)
    queue.add(queue.Asked(command=True, argv=("moxi", "rounds", "check", "p/r", "B2",
                                              *words),
                          caller_cwd=str(world.tmp_path), cwd=str(work_dir),
                          job_id=job_id))


@pytest.mark.parametrize("end", ["removed", "failed", "done-with-a-pass"])
def test_a_job_that_runs_the_check_by_its_command_holds_the_reading_until_it_ends(
        worktree, rounds, brief, tmp_path, end):
    stage = Stage(worktree, wait=False)
    world = World(stage, rounds, brief, tmp_path)
    add_check_command(world, "by-hand", "--wait")
    build = world.build()
    world.tick(2)
    assert check_jobs() == []
    [held] = events(build, queued_check.HELD)
    assert held.detail["reason"] == queued_check.JOB_RUNS
    assert held.detail["detail"] == "by-hand runs the check of p/r B2"

    if end == "removed":
        queue.remove("by-hand")
    elif end == "failed":
        end_job("by-hand", "failed")
    else:
        stage.runs[stage.tip] = [0]
        end_job("by-hand", "done")
    world.tick()
    if end == "done-with-a-pass":
        assert check_jobs() == []
        assert events(build, queued_check.NOT_QUEUED)[0].detail["reason"] == (
            "check-passed-at-tip")
    else:
        [checking] = check_jobs()
        assert events(build, queued_check.QUEUED)[0].detail["job"] == checking.job_id
        world.ends(checking, "pass")
    assert_quiet(world)


def test_a_job_that_runs_only_the_early_parts_by_its_command_holds_nothing(
        worktree, rounds, brief, tmp_path):
    stage = Stage(worktree, wait=False)
    world = World(stage, rounds, brief, tmp_path)
    add_check_command(world, "early-by-hand", "--early")
    build = world.build()
    world.tick()
    [checking] = check_jobs()
    assert events(build, queued_check.QUEUED)[0].detail["job"] == checking.job_id
    assert events(build, queued_check.HELD) == []


@pytest.mark.parametrize(("argv", "runs"), [
    (("moxi", "rounds", "check", "p/r", "B2"), True),
    (("/env/bin/moxi", "rounds", "check", "p/r", "B2", "--wait", "--first"), True),
    (("moxi.exe", "rounds", "check", "p/r", "B2", "--if-due"), True),
    (("moxi", "rounds", "check", "p/r", "B2", "--if-due", "--early"), False),
    (("moxi", "rounds", "check", "p/r", "B1"), False),
    (("moxi", "rounds", "check", "p/other", "B2"), False),
    (("moxi", "rounds", "finish", "p/r", "B2"), False),
    (("moxi", "rounds", "check"), False),
    (("python", "rounds", "check", "p/r", "B2"), False),
    ((), False),
])
def test_runs_check_reads_a_whole_check_of_the_stage_by_its_argv(argv, runs):
    assert queued_check.runs_check(list(argv), "p/r", "B2") is runs


# -- every interleaving of a short list of ends ------------------------------------------


#: How each end goes, taken in turn across the interleavings.
EARLY_ENDS = ("pass", "fail", "removed", "dies")
VERDICTS = (True, False)
CHECK_ENDS = ("pass", "fail", "dies", "removed")


def _clear_store() -> None:
    conn = store.connect()
    try:
        with conn:
            conn.execute("DELETE FROM queue_events")
            conn.execute("DELETE FROM queue_jobs")
    finally:
        conn.close()


def _assert_rule(stage: Stage) -> None:
    """At most one check job per tip, and none at a tip whose verdict did not count."""
    found = queued_at()
    assert all(len(jobs) == 1 for jobs in found.values()), found
    assert set(found) <= stage.verdicts, (found, stage.verdicts)


#: The events whose every order the interleaving test drives.
INTERLEAVED = ("early", "verify", "move", "check", "tick")


@pytest.mark.parametrize("first", INTERLEAVED)
def test_every_interleaving_of_the_ends_keeps_the_rule(world, stage, first):
    """The build ends and its end is read with a verification running; then every order
    of: the early job ends, the verification ends, the tip moves, the check job ends (if
    one is open), and a tick, those starting with `first` here. Then the jobs still open
    end the same ways, and a verification counts at the last tip: one check job queued
    there, or a run of the check there; and no ended job still owes a reading."""
    for n, order in enumerate(itertools.permutations(INTERLEAVED)):
        if order[0] != first:
            continue
        _clear_store()
        stage.__init__(stage.cwd)
        world.added = 0
        early_how = EARLY_ENDS[n % len(EARLY_ENDS)]
        publishable = VERDICTS[(n // len(EARLY_ENDS)) % len(VERDICTS)]
        check_how = CHECK_ENDS[(n // 3) % len(CHECK_ENDS)]
        world.build()
        verifying = world.started_verification()
        for step in order:
            if step == "early":
                for job in early_jobs(open_only=True):
                    world.ends(job, early_how)
            elif step == "verify":
                world.verification_ends(verifying, publishable=publishable)
            elif step == "move":
                stage.commit()
            elif step == "check":
                for job in check_jobs(open_only=True):
                    world.ends(job, check_how)
            else:
                world.tick()
            _assert_rule(stage)
        world.tick()
        for job in early_jobs(open_only=True):
            world.ends(job, early_how)
        world.tick()
        for job in check_jobs(open_only=True):
            world.ends(job, check_how)
        world.tick()
        _assert_rule(stage)
        if stage.tip not in stage.verdicts:
            world.verify()
            world.tick()
            for job in check_jobs(open_only=True):
                world.ends(job, "pass")
            world.tick()
        _assert_rule(stage)
        assert stage.tip in queued_at() or stage.runs.get(stage.tip), (order, early_how,
                                                                       publishable,
                                                                       check_how)
        before = world.jobs_added()
        world.tick(2)
        assert world.jobs_added() == before, order
        conn = store.connect()
        try:
            assert queue_store.owed_checks(conn) == [], order
        finally:
            conn.close()


# -- an interruption inside a reading ----------------------------------------------------


@pytest.mark.parametrize("before", [queued_check.CHECK_KEY, queued_check.QUEUED])
def test_a_fault_inside_a_reading_leaves_no_job_no_event_and_the_mark(
        world, stage, monkeypatch, before):
    world.build()
    world.tick()
    world.ends(early_jobs()[0], "pass")
    world.tick()
    verifying = world.verify()
    jobs_before = len(all_jobs())
    events_before = len(events(verifying))
    real = queue_store._add_event

    def fault(conn, job, event, at):
        if event.kind == before:
            raise OSError("the disk went away")
        return real(conn, job, event, at)

    monkeypatch.setattr(queue_store, "_add_event", fault)
    # The tick's guard keeps the fault on the job it read, and the pass goes on.
    done = world.tick()
    assert f"{verifying}: fault at check: the disk went away" in done.lines
    monkeypatch.setattr(queue_store, "_add_event", real)
    assert len(all_jobs()) == jobs_before
    assert len(events(verifying)) == events_before
    job = find(verifying)
    assert job.settings[queue_store.CHECK_OWED] is True
    assert queue_store.CHECK_OWED_TRIES not in job.settings
    world.tick()
    assert_one_check_at(stage, stage.tip)
    assert len(all_events_keyed("check-queued:")) == 1


# -- a reading that failed to read -------------------------------------------------------


def test_a_failed_read_is_passed_over_for_a_minute_then_counts_one_try(world, stage):
    stage.refuse = Refused()
    build = world.build()
    world.tick()
    assert find(build).settings[queue_store.CHECK_OWED_TRIES] == 1
    tried_at = find(build).settings[queue_store.CHECK_OWED_TRIED_AT]
    asked = len(stage.asked)
    world.tick(step_s=queued_check.READ_EVERY_S - 1)
    assert len(stage.asked) == asked
    job = find(build)
    assert job.settings[queue_store.CHECK_OWED] is True
    assert (job.settings[queue_store.CHECK_OWED_TRIES],
            job.settings[queue_store.CHECK_OWED_TRIED_AT]) == (1, tried_at)
    assert events(build, queued_check.NOT_QUEUED) == []
    world.tick(step_s=1)
    assert len(stage.asked) == asked + 1
    assert find(build).settings[queue_store.CHECK_OWED_TRIES] == 2


def test_a_reading_from_a_stale_copy_inside_check_decision_counts_no_second_try(
        world, stage):
    stage.refuse = Refused()
    build = world.build()
    stale = find(build)
    world.tick()
    conn = store.connect()
    try:
        assert queued_check.follow(conn, stale, stage,
                                   at=world.at + timedelta(seconds=1)) is None
    finally:
        conn.close()
    assert find(build).settings[queue_store.CHECK_OWED_TRIES] == 1


def test_a_clock_set_back_reads_the_job_and_counts_a_try(world, stage):
    stage.refuse = Refused()
    build = world.build()
    world.tick()
    asked = len(stage.asked)
    world.tick(step_s=-3600)
    assert len(stage.asked) == asked + 1
    assert find(build).settings[queue_store.CHECK_OWED_TRIES] == 2


@pytest.mark.parametrize("fault", ["rounds-refused", "no-tip"])
def test_a_failed_reading_is_kept_read_again_and_given_up_at_the_tenth(world, stage,
                                                                       fault):
    """The notice goes to the lead a reading named (one that read no tip names one), and
    to the ended job's notify name where none did (rounds raised)."""
    if fault == "no-tip":
        stage.wait, stage.no_tip = False, True
    else:
        stage.refuse = Refused()
    build = world.add("build", notify="the-builder")
    world.launch(build)
    world.run_ends(build, 0)
    world.tick(queued_check.READ_TRIES - 1)
    assert find(build).settings[queue_store.CHECK_OWED_TRIES] == queued_check.READ_TRIES - 1
    assert events(build, queued_check.NOT_QUEUED) == []
    world.tick()
    job = find(build)
    assert job.notify == "the-builder"
    assert not set(queue_store.CHECK_OWED_KEYS) & set(job.settings)
    [read] = events(build, queued_check.NOT_QUEUED)
    assert read.detail["reason"] == fault
    if fault == "rounds-refused":
        assert "B9 of p/r is not commissioned" in read.detail["detail"]
    [notice] = [e for e in events(build, "notice") if e.once_key.startswith(
        "notice:check-unread:")]
    assert notice.once_key == f"notice:check-unread:{job.seq}"
    assert notice.detail["to"] == [LEAD if fault == "no-tip" else "the-builder"]
    assert notice.detail["text"].startswith(
        f"p/r B2: {build} ended, but its check could not be read after 10 tries "
        f"({fault}: ")
    assert notice.detail["text"].endswith("); moxi rounds next names the step")
    asked = len(stage.asked)
    assert_quiet(world)
    assert len(stage.asked) == asked
    assert check_jobs() == early_jobs() == []


def test_a_refused_reading_is_cleared_by_a_later_one_that_reads(world, stage):
    stage.wait = False
    stage.refuse = Refused()
    build = world.build()
    world.tick(3)
    assert find(build).settings[queue_store.CHECK_OWED_TRIES] == 3
    stage.refuse = None
    world.tick()
    assert not set(queue_store.CHECK_OWED_KEYS) & set(find(build).settings)
    assert_one_check_at(stage, stage.tip)
    assert [e for e in events(build, "notice")
            if e.once_key.startswith("notice:check-unread:")] == []


def test_settle_marks_a_job_from_no_tries(world, stage):
    """An `--again` copy that carried a count starts its mark from no tries."""
    job_id = world.add("build")
    world.launch(job_id)
    conn = store.connect()
    try:
        job = find(job_id)
        queue_store.update(conn, job.seq, settings={
            **job.settings, queue_store.CHECK_OWED_TRIES: 9,
            queue_store.CHECK_OWED_TRIED_AT: store.stamp(world.at)})
    finally:
        conn.close()
    settled = world.run_ends(job_id, 0)
    assert settled.settings[queue_store.CHECK_OWED] is True
    assert queue_store.CHECK_OWED_TRIES not in settled.settings
    assert queue_store.CHECK_OWED_TRIED_AT not in settled.settings


# -- the check job's own ends ------------------------------------------------------------


def queued_check_at_verdict(world: World) -> queue_store.Job:
    world.build()
    world.tick()
    world.ends(early_jobs()[0], "pass")
    world.verify()
    world.tick()
    [checking] = check_jobs()
    return checking


@pytest.mark.parametrize("how", ["dies", "removed"])
def test_a_check_job_that_fails_or_is_removed_is_read_twice_with_one_key(world, stage,
                                                                          how):
    checking = queued_check_at_verdict(world)
    world.ends(checking, how)
    world.tick()
    conn = store.connect()
    try:
        # The same end read again, as a second reading would.
        again = queue_store.update(conn, checking.seq, settings={
            **find(checking.job_id).settings, queue_store.CHECK_OWED: True})
        assert queued_check.follow(conn, again, stage, at=world.at) is not None
    finally:
        conn.close()
    # The decision is kept once per ended job; the second reading wrote no other.
    reasons = [e.detail["reason"] for e in events(checking.job_id, queued_check.NOT_QUEUED)]
    assert reasons == [queued_check.QUEUED_AT_TIP]
    assert queue_store.CHECK_OWED not in find(checking.job_id).settings
    assert len(all_events_keyed("check-queued:")) == 1
    assert len(check_jobs()) == 1
    assert_quiet(world)


@pytest.mark.parametrize("found", ["check-waits-verdict", "check-not-ready"])
def test_a_check_job_that_finds_no_counting_verdict_tells_the_lead_once_per_tip(
        world, stage, found):
    checking = queued_check_at_verdict(world)
    stage.commit()
    if found == "check-not-ready":
        stage.finding = True
    world.ends(checking, "pass")
    world.tick()
    [read] = events(checking.job_id, queued_check.NOT_QUEUED)
    assert read.detail["reason"] == found
    [told] = all_events_keyed("notice:check-moved:")
    assert told.once_key == f"notice:check-moved:p/r:B2:{stage.tip}"
    assert told.detail["to"] == [LEAD]
    assert f"({found})" in told.detail["text"]
    # A second check-step job ending so at that tip tells nothing new.
    add_check_step(world, "mine")
    world.launch("mine")
    world.run_ends("mine", 0)
    world.tick()
    assert events("mine", queued_check.NOT_QUEUED)[0].detail["reason"] == found
    assert len(all_events_keyed("notice:check-moved:")) == 1


def test_the_early_jobs_end_and_a_removed_check_job_tell_no_moved_verdict(world, stage):
    world.build()
    world.tick()
    world.ends(early_jobs()[0], "pass")
    world.tick()
    world.verify()
    world.tick()
    [checking] = check_jobs()
    stage.commit()
    world.ends(checking, "removed")
    world.tick()
    assert events(checking.job_id, queued_check.NOT_QUEUED)[0].detail["reason"] == (
        "check-waits-verdict")
    assert all_events_keyed("notice:check-moved:") == []


@pytest.mark.parametrize("how", ["fail", "removed"])
def test_a_job_after_the_early_job_is_held_when_it_fails_or_is_removed(world, stage, how):
    world.build()
    world.tick()
    [early] = early_jobs()
    add_plain(world.brief, world.tmp_path, "next", after=(early.job_id,))
    world.ends(early, how)
    world.tick()
    ended = "failed" if how == "fail" else "removed"
    assert find(early.job_id).state == ended
    assert (find("next").state, find("next").reason) == (
        "waiting", f"after-failed {early.job_id}")
    assert released("next") == []


def test_the_early_jobs_failure_notice_says_what_is_held_behind_it(world, stage):
    world.build()
    world.tick()
    [early] = early_jobs()
    add_plain(world.brief, world.tmp_path, "next", after=(early.job_id,))
    world.ends(early, "fail")
    [failed] = [e.detail["text"] for e in events(early.job_id, "notice")]
    assert "Held behind it: 1 job(s), first next." in failed


# -- urgency --------------------------------------------------------------------------------


def is_urgent(job: queue_store.Job) -> bool:
    return job.settings.get(queue_store.URGENT) is True and "--first" in job.command


def test_an_urgent_builds_early_job_and_check_job_are_urgent(world, stage):
    world.build(urgent=True)
    world.tick()
    [early] = early_jobs()
    assert is_urgent(early)
    assert early.command[-3:] == ["--if-due", queued_check.EARLY, "--first"]
    world.ends(early, "pass")
    world.verify()
    world.tick()
    # The check job follows the plain verification's end: not urgent.
    [checking] = check_jobs()
    assert not checking.urgent and "--first" not in checking.command


def test_an_urgent_early_jobs_check_job_is_urgent(world, stage):
    world.build(urgent=True)
    world.tick()
    [early] = early_jobs()
    verifying = world.started_verification()
    world.verification_ends(verifying)
    world.tick()
    world.ends(early, "pass")
    world.tick()
    [checking] = check_jobs()
    assert events(early.job_id, queued_check.QUEUED)
    assert is_urgent(checking)
    assert checking.command[-2:] == ["--if-due", "--first"]


def test_an_urgent_verifications_and_an_urgent_builds_check_job_are_urgent(
        worktree, rounds, brief, tmp_path):
    stage = Stage(worktree)
    world = World(stage, rounds, brief, tmp_path)
    world.build()
    world.tick()
    [early] = early_jobs()
    assert not early.urgent and "--first" not in early.command
    world.ends(early, "pass")
    world.verify(urgent=True)
    world.tick()
    [checking] = check_jobs()
    assert is_urgent(checking)
    _clear_store()
    plain = Stage(worktree, wait=False)
    world = World(plain, rounds, brief, tmp_path)
    world.build(urgent=True)
    world.tick()
    [checking] = check_jobs()
    assert is_urgent(checking)


# -- the jobs and events a reading writes --------------------------------------------------


def test_the_early_job_and_the_check_job_and_their_events(world, stage, worktree):
    build = world.build()
    world.tick()
    [early] = early_jobs()
    tip = stage.tip
    argv_tail = ["rounds", "check", "p/r", "B2", "--if-due"]
    assert early.command[1:] == [*argv_tail, queued_check.EARLY]
    assert early.job_id == "r-B2-early-1"
    assert (early.state, early.cwd, early.notify, early.work, early.actor) == (
        "waiting", str(worktree), LEAD, "command", queued_check.BY)
    assert early.chain == early.job_id
    assert early.settings[queue.NOTIFY_ON] == "failed"
    assert early.settings["one_per"] == queue.ONE_PER[1]
    assert early.settings[round_step.ROUND_STEP] == {"round": "p/r", "stage": "B2",
                                                     "step": "check", "role": None}
    assert early.settings[queue_store.CHECK_OWED] is True
    assert queue_store.URGENT not in early.settings
    [queued] = events(build, queued_check.QUEUED)
    assert queued.detail == {"round": "p/r", "stage": "B2", "tip": tip,
                             "job": early.job_id, "early": True}
    assert queued.once_key == queue_store.CHECK_AFTER.format(seq=find(build).seq)
    [key] = events(build, queued_check.CHECK_KEY)
    assert key.once_key == f"early-queued:p/r:B2:{tip}"
    assert key.detail == {"round": "p/r", "stage": "B2", "tip": tip, "job": early.job_id}
    assert not queued_check.is_tick_check(early) and queued_check.is_early(early)
    world.ends(early, "pass")
    verifying = world.verify()
    world.tick()
    [checking] = check_jobs()
    assert checking.command[1:] == argv_tail
    assert checking.job_id == "r-B2-check-1"
    assert (checking.cwd, checking.notify, checking.chain) == (
        str(worktree), LEAD, checking.job_id)
    assert checking.settings[queue_store.CHECK_OWED] is True
    assert checking.settings[round_step.ROUND_STEP]["step"] == "check"
    [queued] = events(verifying, queued_check.QUEUED)
    assert queued.detail == {"round": "p/r", "stage": "B2", "tip": tip,
                             "job": checking.job_id}
    [key] = events(verifying, queued_check.CHECK_KEY)
    assert key.once_key == f"check-queued:p/r:B2:{tip}"
    assert key.detail == {"round": "p/r", "stage": "B2", "tip": tip,
                          "job": checking.job_id}


def test_a_failed_run_at_the_tip_read_at_the_check_jobs_own_end_names_the_job(world,
                                                                               stage):
    checking = queued_check_at_verdict(world)
    world.ends(checking, "fail")
    world.tick()
    assert find(checking.job_id).state == "failed"
    [read] = events(checking.job_id, queued_check.NOT_QUEUED)
    assert read.detail["reason"] == "check-failed-at-tip"
    [told] = [e for e in events(checking.job_id, "notice")
              if e.once_key.startswith("notice:check-failed-at-tip:")]
    assert told.detail == {"to": [LEAD], "text": (
        f"p/r B2: {checking.job_id} ended, but the check at its tip {stage.tip[:12]} "
        f"failed (exit 1): /logs/{stage.tip[:6]}.log"), "needs": "lead"}
    assert len(check_jobs()) == 1
    assert_quiet(world)


def test_a_job_read_lately_or_read_by_another_reading_writes_nothing(world, stage):
    stage.refuse = Refused()
    build = world.build()
    stale = find(build)
    world.tick()
    written = []

    conn = store.connect()
    try:
        # Tried less than READ_EVERY_S ago: it writes no decision, so the tick's guard
        # takes it as a job that did not finish `check`.
        assert queued_check.follow(conn, find(build), stage, at=world.at,
                                   on_written=lambda: written.append(1)) is None
        # A stale copy whose reading another has written inside check_decision.
        assert queued_check.follow(conn, stale, stage, at=world.at + timedelta(seconds=1),
                                   on_written=lambda: written.append(1)) is None
        assert written == []
    finally:
        conn.close()
