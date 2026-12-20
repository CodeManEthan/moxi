"""The check that follows a stage's build: a build job that ends `done` is read by the
tick, which queues one `moxi rounds check ... --if-due` command job when rounds reads the
check due and no job of the queue arranges it already; the reading that waits for the
build's pre-check; each reason none is queued; the failed run at the tip told to the lead
once; the build's own end told as before; the queued check's ends told by `notify_on`;
and the jobs after it going on whatever its end."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from moxi_launcher import module, queue, queue_store, queued_check, round_step, store, tick
from test_round_step import Refused, Rounds
from test_tick import Launcher, Teller, Usage, end_row, write_rotation

TIP = "0123456789abcdef0123456789abcdef01234567"
LEAD = "the-lead"


class CheckDue:
    """rounds' read API at interface 4: `check_due` answers `answer`, or raises."""

    def __init__(self, cwd) -> None:
        self.answer = {"due": True, "reason": None, "detail": None, "cwd": str(cwd),
                       "lead": LEAD, "tip": TIP, "run": None}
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


def run_tick(rounds, check, teller=None, at=None):
    return tick.tick(room_api=Usage(), teller=teller, launch=Launcher(), rounds_api=rounds,
                     check_api=check, at=at)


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
                                    "check-in-line", "check-step-owned"])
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
    """A job `--after` the build, or one carrying the stage's check step, added while the
    build runs, after its run ended, or after its waiter settled it, before the tick's
    reading."""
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
    run_tick(rounds, check)
    assert checks_added() == []
    [not_queued] = events("b", queued_check.NOT_QUEUED)
    reason = queued_check.JOB_AFTER if kind == "after" else queued_check.JOB_CHECKS
    assert not_queued.detail["reason"] == reason
    assert "next" in not_queued.detail["detail"]
    assert queue_store.CHECK_OWED not in find("b").settings


def test_a_job_after_another_job_does_not_stand_the_check_aside(brief, tmp_path, rounds,
                                                                check):
    job = running(brief, tmp_path, rounds, check)
    add_plain(brief, tmp_path, "other")
    add_plain(brief, tmp_path, "next", after=("other",))
    end_row(job.request_id, 0)
    run_tick(rounds, check)
    assert len(checks_added()) == 1


def precheck_owed(check: CheckDue, tip: str = TIP) -> None:
    check.not_due(queued_check.PRECHECK_OWED)
    check.answer["tip"] = tip


def check_due(check: CheckDue) -> None:
    check.answer.update(due=True, reason=None, detail=None)


def test_no_check_is_queued_until_the_builds_pre_check_passes(brief, tmp_path, rounds,
                                                              check):
    job = running(brief, tmp_path, rounds, check)
    precheck_owed(check)
    end_row(job.request_id, 0)
    teller = Teller()
    start = datetime.now(timezone.utc)
    done = run_tick(rounds, check, teller=teller, at=start)

    assert checks_added() == []
    build = find("b")
    assert build.settings[queue_store.CHECK_OWED] is True
    assert build.settings[queued_check.READ_AT] == store.stamp(start)
    [waits] = events("b", queued_check.WAITS)
    assert waits.detail == {"round": "p/r", "stage": "B2", "tip": TIP,
                            "detail": "precheck-owed in a line"}
    told = (f"p/r B2: its build ended; the queue's check waits for a pre-check pass at its "
            f"tip {TIP[:12]}: run moxi rounds precheck p/r B2 until it says nothing is "
            "owed. A chain of your own stands it aside when its first job is --after b.")
    assert sorted((to[0], text) for _, to, text in teller.sent) == [
        (LEAD, told), (LEAD, "queue: b: b ended done.")]
    assert events("b", queued_check.NOT_QUEUED) == []
    assert "b: the check of p/r B2 waits for its pre-check" in done.lines

    # Within WAIT_READ_S rounds is not asked again.
    soon = start + timedelta(seconds=queued_check.WAIT_READ_S - 1)
    run_tick(rounds, check, teller=teller, at=soon)
    assert len(check.asked) == 1

    # After it, it is: still owed at the same tip tells nothing new, a new tip does.
    later = start + timedelta(seconds=queued_check.WAIT_READ_S)
    run_tick(rounds, check, teller=teller, at=later)
    assert len(check.asked) == 2 and len(events("b", queued_check.WAITS)) == 1
    precheck_owed(check, tip="f" * 40)
    later += timedelta(seconds=queued_check.WAIT_READ_S)
    run_tick(rounds, check, teller=teller, at=later)
    assert [e.detail["tip"] for e in events("b", queued_check.WAITS)] == [TIP, "f" * 40]
    assert len(teller.sent) == 3 and "f" * 12 in teller.sent[-1][2]

    check_due(check)
    later += timedelta(seconds=queued_check.WAIT_READ_S)
    run_tick(rounds, check, teller=teller, at=later)
    [added] = checks_added()
    assert len(events("b", queued_check.QUEUED)) == 1
    assert queue_store.CHECK_OWED not in find("b").settings
    run_tick(rounds, check, at=later + timedelta(seconds=queued_check.WAIT_READ_S))
    assert len(check.asked) == 4 and checks_added() == [find(added.job_id)]


def test_a_stale_reading_of_a_decided_build_does_not_make_it_wait(brief, tmp_path, rounds,
                                                                  check):
    job = running(brief, tmp_path, rounds, check)
    end_row(job.request_id, 0)
    owed = settle_by_waiter("b")
    run_tick(rounds, check)
    precheck_owed(check)
    conn = store.connect()
    try:
        assert queued_check.follow(conn, owed, check,
                                   at=datetime.now(timezone.utc)) is None
    finally:
        conn.close()
    assert queue_store.CHECK_OWED not in find("b").settings
    assert events("b", queued_check.WAITS) == []


def test_a_reason_read_after_the_wait_is_decided_and_ends_it(brief, tmp_path, rounds, check):
    job = running(brief, tmp_path, rounds, check)
    precheck_owed(check)
    end_row(job.request_id, 0)
    start = datetime.now(timezone.utc)
    run_tick(rounds, check, at=start)
    check.not_due("check-step-owned")
    run_tick(rounds, check, at=start + timedelta(seconds=queued_check.WAIT_READ_S))
    assert checks_added() == []
    [not_queued] = events("b", queued_check.NOT_QUEUED)
    assert not_queued.detail["reason"] == "check-step-owned"
    assert queue_store.CHECK_OWED not in find("b").settings


def test_an_again_copy_of_a_build_that_waited_is_read_at_its_own_end(brief, tmp_path, rounds,
                                                                     check):
    job = running(brief, tmp_path, rounds, check)
    precheck_owed(check)
    end_row(job.request_id, 0)
    start = datetime.now(timezone.utc)
    run_tick(rounds, check, at=start)
    queue.add(queue.Asked(caller_cwd=str(tmp_path), job_id="b-2", again="b"))
    run_tick(rounds, check, at=start)
    end_row(find("b-2").request_id, 0)
    check_due(check)
    run_tick(rounds, check, at=start + timedelta(seconds=1))
    assert queued_check.READ_AT not in find("b-2").settings
    assert len(events("b-2", queued_check.QUEUED)) == 1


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


@pytest.mark.parametrize("order", [("kpre", "chk"), ("chk", "kpre")],
                         ids=["bound-at-add", "named-before-it-was-added"])
def test_a_chain_bound_after_the_build_while_its_reading_waits_stands_the_check_aside(
        brief, tmp_path, rounds, check, order):
    job = running(brief, tmp_path, rounds, check)
    precheck_owed(check)
    end_row(job.request_id, 0)
    start = datetime.now(timezone.utc)
    run_tick(rounds, check, at=start)
    after = {"kpre": "b", "chk": "kpre"}
    for one in order:
        command(tmp_path, one, after[one])
    end_job("kpre", "done")
    check_due(check)
    run_tick(rounds, check, at=start + timedelta(seconds=queued_check.WAIT_READ_S))
    assert checks_added() == []
    [not_queued] = events("b", queued_check.NOT_QUEUED)
    assert not_queued.detail["reason"] == queued_check.JOB_AFTER
    assert not_queued.detail["detail"] == "chk waits, through kpre, --after b"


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


def test_a_build_jobs_other_steps_queue_none(brief, tmp_path, rounds, check):
    queue.add(queue.Asked(brief_file=str(brief), caller_cwd=str(tmp_path), job_id="v",
                          round="p/r", stage="B2", step="verify-build", harness="claude"))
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
    assert notice.detail == {"to": [LEAD], "text": "queue: b: b ended done."}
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
    [not_queued] = events("b", queued_check.NOT_QUEUED)
    assert not_queued.detail["reason"] == reason
    if api == "refuses":
        assert "B9 of p/r is not commissioned" in not_queued.detail["detail"]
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
    """End the queued check's run with `status` and tell its notices."""
    conn = store.connect()
    try:
        running_job = queue_store.update(
            conn, job.seq, expect=("waiting",), state="running", request_id="rq-check",
            entry="command", runs=[{"n": 1, "request_id": "rq-check", "entry": "command",
                                    "harness": "command", "cwd": job.cwd}])
        ended = tick.settle(conn, running_job, None, {"status": status, "signal": None},
                            room_api=None)
        tick.tell_notices(conn, teller, retry=False)
    finally:
        conn.close()
    return ended


@pytest.mark.parametrize(("status", "owner", "told"), [
    (0, "owner", [["owner"]]),
    (1, "owner", [["owner"], [LEAD]]),
    (0, "", [[LEAD]]),
    (1, "", [[LEAD]]),
])
def test_the_queued_checks_end_is_told_by_notify_on(brief, tmp_path, rounds, check, status,
                                                    owner, told):
    added = queued_check_job(brief, tmp_path, rounds, check)
    teller = Teller()
    teller.owner = owner
    ended = settle_check(added, status, teller)
    assert ended.state == ("done" if status == 0 else "failed")
    assert [to for _, to, text in teller.sent if added.job_id in text] == told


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
    assert released("next") == ([] if end == "done" else [
        f"queue: next: next waited on {added.job_id}, the check the tick queued for p/r B2, "
        f"which ended {end}; a check the tick queued holds no job, so next goes on."])
    if end == "failed":
        [failed] = {text for _, _, text in teller.sent if added.job_id in text}
        assert ("Waiting on it: 1 job(s), first next; a check the tick queued holds none of "
                "them.") in failed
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
