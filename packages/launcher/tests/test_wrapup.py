"""The wrap-up steer and a queued run's watch: one steer per run at a wrap mark or the
switch-off, recorded on the run; a hand-off the queue asked for continues with no count;
`queue.on_switch_off`; a slot run exited once its first turn has ended unless
`--keep-open`."""

from __future__ import annotations

import os
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import files

from moxi_launcher import (
    accounts,
    presets,
    queue,
    queue_store,
    settings,
    store,
    targets,
    tick,
    usage_client,
    waiter,
    wrapup,
)

HARNESS = "claude"
#: The tick's own settings read, which maps a failed read to the shipped defaults.
TICK_SETTINGS = tick._settings
WRAP_RULE = ('\n[rotation.a1.limit]\nmarks = [{ window = "5h", percent = 90 }]\n'
             'wrap_marks = [{ window = "5h", percent = 80 }]\n')
QUOTA_CAPTURE = Path(__file__).parent / "fixtures" / "agy-1.5.32-quota-card.txt"
QUOTA_CAPTURE_160 = Path(__file__).parent / "fixtures" / "agy-1.6.0-quota-card.txt"


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    monkeypatch.setattr(queue, "_comms_installed", lambda comms: False)
    monkeypatch.setattr(tick, "_settings", lambda: {"queue.enabled": True})
    monkeypatch.setattr(tick, "claude_stable_prefix_supported", lambda: True)
    # A quota card asks usage, which can run a harness's own command: no test reaches it.
    monkeypatch.setattr(usage_client, "api", lambda: None)


class Usage:
    """usage's room interface: room always, and `wrap` as the test sets it."""

    def __init__(self) -> None:
        self.wrap = False

    def room(self, harness, rule, *, usage_account=None):
        return {"has_room": True, "wrap": self.wrap, "reason": "room",
                "why": "5h at 85%" if self.wrap else "room"}

    def check_rule(self, harness, rule):
        return []

    def windows(self, harness):
        return ("5h",)


class Session:
    def __init__(self, turns) -> None:
        self.turns = turns
        self.session_id = "s1"

    def steer(self, text, *, by=None, ref=None, senders=()):
        self.turns.steers.append((text, by, ref))

        def wait_started(timeout):
            if isinstance(self.turns.answer, BaseException):
                raise self.turns.answer
            return self.turns.answer

        return SimpleNamespace(wait_started=wait_started)

    def facts(self):
        return SimpleNamespace(turn_number=self.turns.turn_number,
                               turn_open=self.turns.turn_open, agents=self.turns.agents)

    def close(self):
        pass


class Turns:
    """turns' API as the watch and the steer call it."""

    def __init__(self, *, found: bool = True) -> None:
        self.found = found
        self.steers: list = []
        self.answer = SimpleNamespace(KIND="started", turn_id="t1")
        self.follow_answers: list = []
        self.waited_refs: list = []
        self.turn_number, self.turn_open = 1, False
        self.agents: int | None = 0

    def find(self, *, session_id=None, harness_pid=None):
        return Session(self) if self.found else None

    def wait_ref(self, ref, *, session_id, until="ended", timeout_s=None):
        self.waited_refs.append((ref, session_id, until, timeout_s))
        answer = self.follow_answers.pop(0) if self.follow_answers else TimeoutError()
        if isinstance(answer, BaseException):
            raise answer
        return answer


class Launcher:
    """The launcher's `launch`: writes the row and starts nothing."""

    def __call__(self, request, *, env=None):
        conn = store.connect()
        try:
            store.insert(conn, request_id=request.request_id, by="queue",
                         harness=request.typed["harness"], target=request.typed["target"],
                         cwd=request.cwd,
                         values={waiter.BOUND: request.wall_clock_s,
                                 "handoff_to": request.typed["handoff_to"]},
                         argv=["x"], env={}, posture="go",
                         session_id=str(uuid.uuid4()))
            targets._on_started(conn, request.request_id, os.getpid())
        finally:
            conn.close()
        return SimpleNamespace(state="started", target=request.typed["target"],
                               reason=None)


def write_entry(rule: str = WRAP_RULE) -> None:
    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(f'\n[rotation.a1]\nharness = "{HARNESS}"\n' + rule)


def find(job_id: str) -> queue_store.Job:
    conn = store.connect()
    try:
        return queue_store.find(conn, job_id)
    finally:
        conn.close()


def running(tmp_path, *, rule: str = WRAP_RULE, usage: Usage | None = None,
            **asked) -> queue_store.Job:
    write_entry(rule)
    brief = tmp_path / "job.md"
    brief.write_text("Do the work.\n")
    work_dir = tmp_path / "work"
    work_dir.mkdir(exist_ok=True)
    queue.add(queue.Asked(brief_file=str(brief), cwd=str(work_dir), job_id="j",
                          caller_cwd=str(tmp_path), **asked))
    tick.tick(room_api=usage or Usage(), teller=None, launch=Launcher())
    job = find("j")
    assert job.state == "running"
    return job


def events(job: queue_store.Job, kind: str) -> list:
    conn = store.connect()
    try:
        return [e for e in queue_store.events(conn, job.seq) if e.kind == kind]
    finally:
        conn.close()


def mark_as_base(job: queue_store.Job) -> queue_store.Job:
    """Give `job` the setting a fork-base build carries."""
    conn = store.connect()
    try:
        queue_store.update(conn, job.seq, settings={
            **job.settings, "base": {"entry": "a1", "id": 1}})
    finally:
        conn.close()
    return find(job.job_id)


# -- at a wrap mark ------------------------------------------------------------------------


def test_a_running_job_is_asked_to_wrap_up_once_when_its_entrys_wrap_mark_is_over(
        tmp_path, monkeypatch):
    turns = Turns()
    monkeypatch.setattr(wrapup, "_turns", lambda: turns)
    usage = Usage()
    job = running(tmp_path, usage=usage)
    assert turns.steers == []
    usage.wrap = True
    done = tick.tick(room_api=usage, teller=None, launch=Launcher())
    [(text, by, _ref)] = turns.steers
    assert by == "launcher" and "wrap up now (a1's wrap mark is over: 5h at 85%)" in text
    assert tick.handoff_path(job, job.runs[0]).name in text
    run = find("j").runs[-1]
    assert run["wrap_asked"] is True and run["wrap"]["outcome"] == "started"
    assert [e.detail["outcome"] for e in events(job, "wrap")] == ["started"]
    assert done.data["wrapped"] == [{"job": "j", "outcome": "started"}]
    tick.tick(room_api=usage, teller=None, launch=Launcher())
    assert len(turns.steers) == 1


def test_a_run_turns_cant_reach_gets_no_steer_and_is_not_asked_again(tmp_path,
                                                                     monkeypatch):
    turns = Turns(found=False)
    monkeypatch.setattr(wrapup, "_turns", lambda: turns)
    usage = Usage()
    running(tmp_path, usage=usage)
    usage.wrap = True
    tick.tick(room_api=usage, teller=None, launch=Launcher())
    tick.tick(room_api=usage, teller=None, launch=Launcher())
    run = find("j").runs[-1]
    assert run["wrap"]["outcome"] == "unreachable" and not run.get("wrap_asked")
    assert turns.steers == []


def running_line(job_id: str = "j") -> str:
    return next(line for line in tick.listing().lines if line.startswith(f"  {job_id}  "))


def test_a_wrap_mark_timeout_warns_in_the_listing_and_notices_once(tmp_path,
                                                                   monkeypatch):
    from moxi import times

    turns = Turns()
    turns.answer = TimeoutError()
    monkeypatch.setattr(wrapup, "_turns", lambda: turns)
    usage = Usage()
    job = running(tmp_path, usage=usage, notify="lead")
    usage.wrap = True

    done = tick.tick(room_api=usage, teller=None, launch=Launcher())
    run = find("j").last_run
    assert run is not None
    assert run["wrap"]["outcome"] == "unconfirmed"
    assert run["wrap"]["ref"] == f"queue-wrap:{job.request_id}"
    assert run["wrap"]["session_id"] == "s1"
    asked = times.moment(run["wrap"]["at"], show_seconds=True)
    wall = times.moment(run["ends_by"], show_seconds=True)
    words = (f"wrap-up asked {asked}, not confirmed: it may run to its end "
             f"(wall clock {wall}); end it now with moxi launcher queue remove --end j")
    assert running_line().endswith(", " + words)
    assert f"j: {words}" in done.lines
    [notice] = events(job, "notice")
    assert notice.detail["to"] == ["lead"]
    assert notice.detail["text"] == (
        "j was asked to wrap up (a1's wrap mark is over: 5h at 85%) and turns could not "
        f"confirm the ask went in; it may run to its end, wall clock {wall}. End it now "
        "with moxi launcher queue remove --end j.")

    tick.tick(room_api=usage, teller=None, launch=Launcher())
    assert len(events(job, "notice")) == 1
    assert len(turns.steers) == 1


def test_a_wrap_mark_that_cannot_reach_the_run_warns_and_notices(tmp_path,
                                                                 monkeypatch):
    turns = Turns(found=False)
    monkeypatch.setattr(wrapup, "_turns", lambda: turns)
    usage = Usage()
    job = running(tmp_path, usage=usage, notify="lead")
    usage.wrap = True

    tick.tick(room_api=usage, teller=None, launch=Launcher())
    assert ", wrap-up can't reach it: it runs to its end (wall clock " in running_line()
    assert running_line().endswith("; end it now with moxi launcher queue remove --end j")
    [notice] = events(job, "notice")
    assert notice.detail["text"].startswith(
        "j was asked to wrap up (a1's wrap mark is over: 5h at 85%), but the ask could "
        "not reach the run; it runs to its end, wall clock ")
    assert notice.detail["text"].endswith(" End it now with moxi launcher queue remove "
                                          "--end j.")
    tick.tick(room_api=usage, teller=None, launch=Launcher())
    assert len(events(job, "notice")) == 1


def test_a_started_wrap_adds_no_words_and_no_notice(tmp_path, monkeypatch):
    turns = Turns()
    monkeypatch.setattr(wrapup, "_turns", lambda: turns)
    usage = Usage()
    job = running(tmp_path, usage=usage, notify="lead")
    usage.wrap = True
    done = tick.tick(room_api=usage, teller=None, launch=Launcher())
    assert "j: asked to wrap up (started)" in done.lines
    assert "wrap-up" not in running_line()
    assert events(job, "notice") == []
    assert wrapup.warning(find("j")) is None


def test_an_entry_with_no_wrap_marks_asks_nothing(tmp_path, monkeypatch):
    turns = Turns()
    monkeypatch.setattr(wrapup, "_turns", lambda: turns)
    usage = Usage()
    usage.wrap = True
    running(tmp_path, rule='\n[rotation.a1.limit]\nmarks = [{ window = "5h", '
            'percent = 90 }]\n', usage=usage)
    tick.tick(room_api=usage, teller=None, launch=Launcher())
    assert turns.steers == [] and "wrap" not in find("j").runs[-1]


def test_a_fork_base_job_is_not_asked_at_its_entrys_wrap_mark(tmp_path, monkeypatch):
    turns = Turns()
    monkeypatch.setattr(wrapup, "_turns", lambda: turns)
    usage = Usage()
    job = mark_as_base(running(tmp_path, usage=usage))
    usage.wrap = True
    done = tick.tick(room_api=usage, teller=None, launch=Launcher())
    assert turns.steers == []
    assert "wrap" not in find(job.job_id).runs[-1]
    assert "wrapped" not in done.data


def test_a_hand_off_the_queue_asked_for_continues_and_is_never_a_loop(tmp_path,
                                                                      monkeypatch):
    turns = Turns()
    monkeypatch.setattr(wrapup, "_turns", lambda: turns)
    job = running(tmp_path)
    conn = store.connect()
    try:
        for n in range(4):
            job = queue_store.find(conn, "j")
            assert wrapup.ask(conn, job.request_id, "a test", lock=None) == "started"
            job = queue_store.find(conn, "j")
            path = tick.handoff_path(job, job.runs[-1])
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("state: left\n\nwhere I got to\n")
            new = tick.settle(conn, job, store.get(conn, job.request_id),
                              {"status": 0, "signal": None, "at": store.now()})
            assert (new.state, new.reason) == ("continuing", "left"), n
            queue_store.update(conn, new.seq, expect=("continuing",), state="running",
                               runs=[*new.runs, {"n": len(new.runs) + 1,
                                                 "request_id": new.request_id}])
    finally:
        conn.close()


# -- the waiter's watch --------------------------------------------------------------------


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def a_watch(job, *, slot=False, keep_open=False, found=None, turns=None, exits=None,
            clock=None):
    conn = store.connect()
    exits = exits if exits is not None else []
    watch = wrapup.Watch(conn, job.request_id, lock=tick.lock_path(), slot=slot,
                         keep_open=keep_open, turns=turns,
                         settings=lambda: found if found is not None else
                         {"queue.enabled": True},
                         exit_session=lambda rid: exits.append(rid) or SimpleNamespace(
                             exit_code=0, data={"outcome": "exited"}),
                         clock=clock or Clock())
    return conn, watch, exits


@pytest.mark.parametrize("on_off, steered", [("wrap", 1), (None, 1), ("finish", 0)])
def test_the_switch_off_asks_once_or_lets_the_run_finish(tmp_path, monkeypatch, on_off,
                                                         steered):
    turns = Turns()
    monkeypatch.setattr(wrapup, "_turns", lambda: turns)
    job = running(tmp_path, rule="")
    found = {"queue.enabled": True}
    clock = Clock()
    conn, watch, _ = a_watch(job, found=found, turns=turns, clock=clock)
    try:
        watch(store.get(conn, job.request_id))
        assert turns.steers == []
        found["queue.enabled"] = False
        if on_off:
            found["queue.on_switch_off"] = on_off
        watch(store.get(conn, job.request_id))
        assert turns.steers == []  # read again only after the poll
        for _ in range(3):
            clock.now += wrapup.SWITCH_POLL_S
            watch(store.get(conn, job.request_id))
        assert len(turns.steers) == steered
        if steered:
            assert wrapup.SWITCH_OFF in turns.steers[0][0]
            assert find("j").runs[-1]["wrap"]["why"] == wrapup.SWITCH_OFF
    finally:
        conn.close()


def test_the_switch_off_does_not_ask_a_fork_base_job_to_wrap_up(tmp_path, monkeypatch):
    turns = Turns()
    monkeypatch.setattr(wrapup, "_turns", lambda: turns)
    job = mark_as_base(running(tmp_path, rule=""))
    found = {"queue.enabled": False, "queue.on_switch_off": "wrap"}
    conn, watch, _ = a_watch(job, found=found, turns=turns)
    try:
        watch(store.get(conn, job.request_id))
        assert turns.steers == []
        assert "wrap" not in find(job.job_id).runs[-1]
        assert watch.switch_due is None
    finally:
        conn.close()


def unconfirmed_watch(tmp_path, turns, *, found=None):
    """A running job whose switch-off ask timed out at the watch's first poll."""
    turns.answer = TimeoutError()
    job = running(tmp_path, rule="", notify="lead")
    found = found if found is not None else {"queue.enabled": False}
    clock = Clock()
    conn, watch, _ = a_watch(job, found=found, turns=turns, clock=clock)
    watch(store.get(conn, job.request_id))
    return job, conn, watch, clock


def wait_until(call, *, tries=200):
    """Wait briefly for a test thread to publish a state change."""
    for _ in range(tries):
        if call():
            return
        threading.Event().wait(0.005)
    pytest.fail("the held wrap thread did not publish its result")


def test_the_switch_watch_records_a_late_started_wrap_and_clears_its_warning(tmp_path):
    turns = Turns()
    turns.follow_answers.append(SimpleNamespace(KIND="started", turn_id="t2"))
    job, conn, watch, clock = unconfirmed_watch(tmp_path, turns)
    try:
        assert watch.lines[-1].startswith("switch off: wrap-up asked ")
        assert ", not confirmed: it may run to its end (wall clock " in watch.lines[-1]
        assert watch.lines[-1].endswith(
            f"; end it now with moxi launcher queue remove --end {job.job_id}")
        assert len(events(job, "notice")) == 1
        assert "not confirmed" in running_line()

        watch(store.get(conn, job.request_id))
        assert turns.waited_refs == []
        clock.now += wrapup.SWITCH_POLL_S
        watch(store.get(conn, job.request_id))
        wait_until(lambda: watch.follow_answer is not None)
        clock.now += wrapup.SWITCH_POLL_S
        watch(store.get(conn, job.request_id))
    finally:
        conn.close()

    assert turns.waited_refs == [
        (f"queue-wrap:{job.request_id}", "s1", "started", None)]
    assert watch.lines[-1] == "wrap-up started late"
    wraps = events(job, "wrap")
    assert [event.detail["outcome"] for event in wraps] == ["unconfirmed", "started"]
    assert wraps[-1].detail["detail"] == "late"
    assert wraps[-1].detail["why"] == wrapup.SWITCH_OFF
    run = find(job.job_id).last_run
    assert run["wrap"]["outcome"] == "started" and run["wrap_asked"] is True
    assert "wrap-up" not in running_line()
    listed = tick.listing()
    assert listed.data["running"][0]["wrap"]["outcome"] == "started"
    assert len(events(job, "notice")) == 1


def test_an_unconfirmed_wrap_is_read_again_until_turns_answers(tmp_path, monkeypatch):
    turns = Turns()
    turns.follow_answers += [TimeoutError(), TimeoutError()]
    monkeypatch.setattr(wrapup, "FOLLOW_RETRY_S", 0.005)
    monkeypatch.setattr(wrapup, "FOLLOW_END_WAIT_S", 0.01)
    job, conn, watch, clock = unconfirmed_watch(tmp_path, turns)
    try:
        clock.now += wrapup.SWITCH_POLL_S
        watch(store.get(conn, job.request_id))
        wait_until(lambda: len(turns.waited_refs) >= 3)
        watch.at_end()
    finally:
        conn.close()
    assert len(turns.waited_refs) >= 3
    assert [e.detail["outcome"] for e in events(job, "wrap")] == ["unconfirmed"]
    assert "not confirmed" in running_line()


def test_an_unanswered_held_wait_stops_at_end_before_the_ended_event(
        tmp_path, monkeypatch):
    turns = Turns()
    entered = threading.Semaphore(0)
    release = threading.Semaphore(0)

    def wait_ref(ref, *, session_id, until="ended", timeout_s=None):
        turns.waited_refs.append((ref, session_id, until, timeout_s))
        entered.release()
        release.acquire(timeout=1)
        raise TimeoutError

    turns.wait_ref = wait_ref
    job, conn, watch, clock = unconfirmed_watch(tmp_path, turns)
    end_clock = Clock()

    def wait_for_end(timeout_s):
        end_clock.now += timeout_s
        return False

    monkeypatch.setattr(wrapup.time, "monotonic", end_clock)
    monkeypatch.setattr(watch.follow_ready, "wait", wait_for_end)
    try:
        clock.now += wrapup.SWITCH_POLL_S
        watch(store.get(conn, job.request_id))
        assert entered.acquire(timeout=1)
        waiter.follow(conn, job.request_id, 4242, status=lambda _pid: 0, watch=watch)
        ended = [event for event in store.events(conn, job.request_id)
                 if event.kind == waiter.ENDED]
    finally:
        release.release()
        conn.close()
    assert end_clock.now == wrapup.FOLLOW_END_WAIT_S
    assert watch.follow_stop.is_set()
    assert [event.kind for event in ended] == [waiter.ENDED]


@pytest.mark.parametrize("kind", ["refused", "lost"])
def test_a_refused_or_lost_wrap_is_read_no_more(tmp_path, kind):
    turns = Turns()
    turns.follow_answers.append(SimpleNamespace(KIND=kind, reason="gone"))
    job, conn, watch, clock = unconfirmed_watch(tmp_path, turns)
    try:
        clock.now += wrapup.SWITCH_POLL_S
        watch(store.get(conn, job.request_id))
        wait_until(lambda: watch.follow_answer is not None)
        watch(store.get(conn, job.request_id))
    finally:
        conn.close()
    assert len(turns.waited_refs) == 1
    assert f"wrap-up not started: {kind}: gone" in watch.lines
    assert [e.detail["outcome"] for e in events(job, "wrap")] == ["unconfirmed"]
    assert "not confirmed" in running_line()


def test_a_wrap_that_starts_as_the_switch_returns_on_is_recorded_then_read_no_more(
        tmp_path):
    turns = Turns()
    turns.follow_answers.append(SimpleNamespace(KIND="started", turn_id="t2"))
    found = {"queue.enabled": False}
    job, conn, watch, clock = unconfirmed_watch(tmp_path, turns, found=found)
    found["queue.enabled"] = True
    try:
        clock.now += wrapup.SWITCH_POLL_S
        watch(store.get(conn, job.request_id))
        wait_until(lambda: watch.follow_answer is not None)
        watch(store.get(conn, job.request_id))
    finally:
        conn.close()
    assert turns.waited_refs == [
        (f"queue-wrap:{job.request_id}", "s1", "started", None)]
    assert [e.detail["outcome"] for e in events(job, "wrap")] == [
        "unconfirmed", "started"]
    assert watch.lines[-1] == "wrap-up started late"


def test_a_turns_error_is_retried_while_at_end_stays_bounded(tmp_path, monkeypatch):
    turns = Turns()
    turns.follow_answers += [RuntimeError("endpoint gone"), RuntimeError("endpoint gone")]
    monkeypatch.setattr(wrapup, "FOLLOW_RETRY_S", 0.005)
    monkeypatch.setattr(wrapup, "FOLLOW_END_WAIT_S", 0.01)
    job, conn, watch, clock = unconfirmed_watch(tmp_path, turns)
    try:
        clock.now += wrapup.SWITCH_POLL_S
        watch(store.get(conn, job.request_id))
        wait_until(lambda: len(turns.waited_refs) >= 2)
        watch(store.get(conn, job.request_id))
        watch.at_end()
    finally:
        conn.close()
    assert len(turns.waited_refs) >= 2
    assert sum(line.startswith("wrap-up unread: ") for line in watch.lines) == 1
    assert watch.follow_stop.is_set()


def test_a_late_start_keeps_its_answer_after_one_lock_timeout(tmp_path, monkeypatch):
    turns = Turns()
    turns.follow_answers.append(SimpleNamespace(KIND="started", turn_id="t2"))
    job, conn, watch, clock = unconfirmed_watch(tmp_path, turns)
    try:
        clock.now += wrapup.SWITCH_POLL_S
        watch(store.get(conn, job.request_id))
        wait_until(lambda: watch.follow_answer is not None)
        busy = busy_lock(monkeypatch)
        watch(store.get(conn, job.request_id))
        assert [event.detail["outcome"] for event in events(job, "wrap")] == [
            "unconfirmed"]
        assert watch.follow_answer is not None and not watch.follow_done
        busy.clear()
        watch(store.get(conn, job.request_id))
    finally:
        conn.close()
    assert [event.detail["outcome"] for event in events(job, "wrap")] == [
        "unconfirmed", "started"]
    assert watch.lines[-1] == "wrap-up started late"


def test_a_late_start_record_error_is_said_once_and_retried(tmp_path, monkeypatch):
    turns = Turns()
    turns.follow_answers.append(SimpleNamespace(KIND="started", turn_id="t2"))
    job, conn, watch, clock = unconfirmed_watch(tmp_path, turns)
    try:
        clock.now += wrapup.SWITCH_POLL_S
        watch(store.get(conn, job.request_id))
        wait_until(lambda: watch.follow_answer is not None)

        real_record = wrapup._record

        def failing_record(*_args, **_kwargs):
            raise sqlite3.OperationalError("database is locked")

        monkeypatch.setattr(wrapup, "_record", failing_record)
        for _ in range(3):
            watch(store.get(conn, job.request_id))
        assert not watch.follow_done and watch.follow_answer is not None
        monkeypatch.setattr(wrapup, "_record", real_record)
        watch(store.get(conn, job.request_id))
    finally:
        conn.close()
    assert [line for line in watch.lines if line.startswith("watch: ")] == []
    assert [line for line in watch.lines
            if line.startswith("wrap-up unread: ")] == [
                "wrap-up unread: OperationalError: database is locked"]
    assert [event.detail["outcome"] for event in events(job, "wrap")] == [
        "unconfirmed", "started"]
    assert watch.lines[-1] == "wrap-up started late"


def test_a_late_start_busy_through_at_end_is_said_unrecorded_before_ended(
        tmp_path, monkeypatch):
    from moxi import files

    turns = Turns()
    turns.follow_answers.append(SimpleNamespace(KIND="started", turn_id="t2"))
    job, conn, watch, clock = unconfirmed_watch(tmp_path, turns)
    lock_waits_s = []

    def locked(_lock, wait_s, _call):
        lock_waits_s.append(wait_s)
        raise files.LockTimeout(Path("queue.lock"), 4242)

    try:
        clock.now += wrapup.SWITCH_POLL_S
        watch(store.get(conn, job.request_id))
        wait_until(lambda: watch.follow_answer is not None)
        monkeypatch.setattr(wrapup, "_locked", locked)
        waiter.follow(conn, job.request_id, 4242, status=lambda _pid: 0, watch=watch)
        ended = [event for event in store.events(conn, job.request_id)
                 if event.kind == waiter.ENDED]
    finally:
        conn.close()
    assert len(lock_waits_s) == 2
    assert lock_waits_s[0] == wrapup.FOLLOW_LOCK_WAIT_S
    assert 0 <= lock_waits_s[1] <= wrapup.FOLLOW_END_WAIT_S
    assert watch.lines[-1] == (
        "wrap-up started late, unrecorded: the queue's lock was busy")
    assert [event.detail["outcome"] for event in events(job, "wrap")] == ["unconfirmed"]
    assert [event.kind for event in ended] == [waiter.ENDED]


def test_the_held_wait_is_a_daemon_and_only_the_waiter_thread_records(
        tmp_path, monkeypatch):
    turns = Turns()
    release = threading.Semaphore(0)

    def wait_ref(ref, *, session_id, until="ended", timeout_s=None):
        turns.waited_refs.append((ref, session_id, until, timeout_s))
        assert release.acquire(timeout=1)
        return SimpleNamespace(KIND="started", turn_id="t2")

    turns.wait_ref = wait_ref
    job, conn, watch, clock = unconfirmed_watch(tmp_path, turns)
    writes = []
    real_record = wrapup._record

    def write_record(*args, **kwargs):
        writes.append(threading.current_thread())
        return real_record(*args, **kwargs)

    try:
        clock.now += wrapup.SWITCH_POLL_S
        watch(store.get(conn, job.request_id))
        assert watch.follow_thread is not None and watch.follow_thread.daemon
        monkeypatch.setattr(wrapup, "_record", write_record)
        release.release()
        wait_until(lambda: watch.follow_answer is not None)
        assert writes == []
        watch(store.get(conn, job.request_id))
    finally:
        conn.close()
    assert writes == [threading.current_thread()]
    assert [event.detail["outcome"] for event in events(job, "wrap")] == [
        "unconfirmed", "started"]


def test_a_wrap_mark_ask_is_read_again_by_the_waiter(tmp_path, monkeypatch):
    turns = Turns()
    turns.answer = TimeoutError()
    turns.follow_answers.append(SimpleNamespace(KIND="started", turn_id="t2"))
    monkeypatch.setattr(wrapup, "_turns", lambda: turns)
    usage = Usage()
    job = running(tmp_path, usage=usage)
    usage.wrap = True
    tick.tick(room_api=usage, teller=None, launch=Launcher())
    clock = Clock()
    conn, watch, _ = a_watch(job, turns=turns, clock=clock)
    try:
        clock.now += wrapup.SWITCH_POLL_S
        watch(store.get(conn, job.request_id))
        wait_until(lambda: watch.follow_answer is not None)
        watch(store.get(conn, job.request_id))
    finally:
        conn.close()
    wraps = events(job, "wrap")
    assert [(e.detail["outcome"], e.detail.get("detail")) for e in wraps] == [
        ("unconfirmed", "not started within 30 s"), ("started", "late")]
    assert "wrap-up" not in running_line()


def test_a_wrap_that_starts_just_before_its_run_ends_is_recorded_started(
        tmp_path, monkeypatch):
    """A held delivery catches a start between the old 30-second reads."""
    turns = Turns()
    turns.answer = TimeoutError()
    started = threading.Semaphore(0)

    def wait_ref(ref, *, session_id, until="ended", timeout_s=None):
        turns.waited_refs.append((ref, session_id, until, timeout_s))
        if timeout_s == 0 or not started.acquire(timeout=1):
            raise TimeoutError
        return SimpleNamespace(KIND="started", turn_id="t2")

    turns.wait_ref = wait_ref
    job = running(tmp_path, rule="", notify="lead")
    clock = Clock()
    conn, watch, _ = a_watch(job, found={"queue.enabled": False}, turns=turns,
                             clock=clock)

    def status(_pid):
        clock.now += 10
        if clock.now == 100:
            started.release()
        return 0 if clock.now >= 110 else None

    monkeypatch.setattr(waiter.time, "sleep",
                        lambda _seconds: threading.Event().wait(0.01))
    try:
        waiter.follow(conn, job.request_id, 4242, status=status, clock=clock,
                      watch=watch)
        ended = [event for event in store.events(conn, job.request_id)
                 if event.kind == "ended"]
    finally:
        conn.close()

    wraps = events(job, "wrap")
    assert [(event.detail["outcome"], event.detail.get("detail"))
            for event in wraps] == [("unconfirmed", "not started within 30 s"),
                                    ("started", "late")]
    assert [event.kind for event in ended] == ["ended"]
    assert watch.lines[-1] == "wrap-up started late"


def launcher_config(text: str) -> None:
    from moxi.paths import Layout

    path = Layout(settings.MODULE).config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


@pytest.mark.parametrize("unreadable, names", [
    ("[queue]\nenabled = true\nfrom_a_newer_release = 1\n", "from_a_newer_release"),
    ("[queue\nenabled = false\n", "ConfigError"),
], ids=["key-the-code-doesnt-know", "bad-toml"])
def test_a_settings_read_that_fails_never_switches_the_queue_off(tmp_path, monkeypatch,
                                                                 unreadable, names):
    import io

    from moxi.config import ConfigError

    turns = Turns()
    monkeypatch.setattr(wrapup, "_turns", lambda: turns)
    job = running(tmp_path, rule="")
    monkeypatch.setattr(tick, "_settings", TICK_SETTINGS)
    launcher_config(unreadable)
    with pytest.raises(ConfigError):
        settings.current()
    clock, out = Clock(), io.StringIO()
    conn = store.connect()
    watch = wrapup.Watch(conn, job.request_id, lock=tick.lock_path(), slot=False,
                         keep_open=False, turns=turns, clock=clock, out=out)

    def polls(n: int) -> None:
        for _ in range(n):
            watch(store.get(conn, job.request_id))
            clock.now += wrapup.SWITCH_POLL_S

    try:
        polls(4)
        assert turns.steers == [] and "wrap" not in find("j").runs[-1]
        assert len(watch.lines) == 1 and names in watch.lines[0]
        assert out.getvalue().count("switch unread") == 1
        launcher_config("[queue]\nenabled = true\n")
        polls(2)
        assert turns.steers == [] and watch.switch_due is not None
        launcher_config("[queue]\nenabled = false\n")
        polls(2)
    finally:
        conn.close()
    assert len(turns.steers) == 1 and wrapup.SWITCH_OFF in turns.steers[0][0]
    assert find("j").runs[-1]["wrap"]["why"] == wrapup.SWITCH_OFF


def first_sent(job) -> None:
    conn = store.connect()
    try:
        for step in ("ready", "sending", "first-sent"):
            store.set_state(conn, job.request_id, step)
    finally:
        conn.close()


def test_a_slot_run_is_exited_once_its_first_turn_has_ended(tmp_path):
    turns = Turns()
    job = running(tmp_path, rule="")
    clock = Clock()
    conn, watch, exits = a_watch(job, slot=True, turns=turns, clock=clock)
    try:
        watch(store.get(conn, job.request_id))
        assert exits == []  # the first turn was not sent yet
        first_sent(job)
        turns.turn_open = True
        clock.now += wrapup.EXIT_POLL_S
        watch(store.get(conn, job.request_id))
        assert exits == []  # its turn still runs
        turns.turn_open = False
        clock.now += wrapup.EXIT_POLL_S
        watch(store.get(conn, job.request_id))
        assert exits == [job.request_id]
        clock.now += wrapup.EXIT_POLL_S
        watch(store.get(conn, job.request_id))
        assert exits == [job.request_id]
    finally:
        conn.close()


@pytest.mark.parametrize("agents", [1, None])
def test_a_slot_run_is_not_exited_while_an_agent_it_started_runs(tmp_path, agents):
    turns = Turns()
    job = running(tmp_path, rule="")
    clock = Clock()
    conn, watch, exits = a_watch(job, slot=True, turns=turns, clock=clock)
    try:
        first_sent(job)
        turns.agents = agents
        clock.now += wrapup.EXIT_POLL_S
        watch(store.get(conn, job.request_id))
        assert exits == []  # its turn has ended, but a subagent is still to come back
        turns.agents = 0
        clock.now += wrapup.EXIT_POLL_S
        watch(store.get(conn, job.request_id))
        assert exits == [job.request_id]
    finally:
        conn.close()


def test_a_held_first_turn_exit_is_tried_again(tmp_path):
    turns = Turns()
    job = running(tmp_path, rule="")
    first_sent(job)
    clock = Clock()
    tries = []
    conn = store.connect()
    try:
        watch = wrapup.Watch(conn, job.request_id, lock=tick.lock_path(), slot=True,
                             keep_open=False, turns=turns,
                             settings=lambda: {"queue.enabled": True},
                             exit_session=lambda rid: tries.append(rid) or SimpleNamespace(
                                 exit_code=75 if len(tries) == 1 else 0,
                                 data={"outcome": "held"}),
                             clock=clock)
        watch(store.get(conn, job.request_id))
        clock.now += wrapup.EXIT_POLL_S
        watch(store.get(conn, job.request_id))
        clock.now += wrapup.EXIT_POLL_S
        watch(store.get(conn, job.request_id))
        assert len(tries) == 2
    finally:
        conn.close()


@pytest.mark.parametrize("slot, keep_open", [(True, True), (False, False)])
def test_a_kept_open_or_headless_run_is_never_exited_by_its_watch(tmp_path, slot,
                                                                  keep_open):
    turns = Turns()
    job = running(tmp_path, rule="")
    first_sent(job)
    clock = Clock()
    conn, watch, exits = a_watch(job, slot=slot, keep_open=keep_open, turns=turns,
                                 clock=clock)
    try:
        for _ in range(3):
            watch(store.get(conn, job.request_id))
            clock.now += wrapup.EXIT_POLL_S
        assert exits == []
    finally:
        conn.close()


def test_keep_open_is_taken_at_add_and_read_by_the_watch(tmp_path):
    job = running(tmp_path, rule="", keep_open=True)
    assert job.settings["keep_open"] is True
    conn = store.connect()
    try:
        made = wrapup.watch(conn, job.request_id, lock=tick.lock_path(), slot=True)
        assert made is not None and made.exit_due is None
        assert wrapup.watch(conn, "no-such-request", lock=tick.lock_path()) is None
    finally:
        conn.close()


def test_a_settings_read_that_raises_is_said_as_unread_and_never_raises_into_its_waiter(
        tmp_path):
    job = running(tmp_path, rule="")
    conn = store.connect()
    try:
        def broken():
            raise RuntimeError("settings unreadable")

        watch = wrapup.Watch(conn, job.request_id, lock=tick.lock_path(), slot=False,
                             keep_open=False, settings=broken)
        watch(store.get(conn, job.request_id))
        assert watch.lines == ["switch unread, left as it was: RuntimeError: settings unreadable"]
    finally:
        conn.close()


def test_a_watch_that_fails_never_raises_into_its_waiter(tmp_path):
    job = running(tmp_path, rule="")
    first_sent(job)
    conn = store.connect()
    try:
        def broken(rid):
            raise RuntimeError("exit went wrong")

        watch = wrapup.Watch(conn, job.request_id, lock=tick.lock_path(), slot=True,
                             keep_open=False, turns=Turns(),
                             settings=lambda: {"queue.enabled": True},
                             exit_session=broken, clock=Clock())
        watch(store.get(conn, job.request_id))
        assert watch.lines == ["watch: RuntimeError: exit went wrong"]
    finally:
        conn.close()


def test_what_a_watch_does_is_a_line_in_its_waiter_s_output(tmp_path):
    import io

    from moxi_launcher import catalog

    job = running(tmp_path, rule="")
    first_sent(job)
    out = io.StringIO()
    conn = store.connect()
    try:
        def refuse(rid):
            raise catalog.Refused(None, "a person is typing", "try later")

        watch = wrapup.Watch(conn, job.request_id, lock=tick.lock_path(), slot=True,
                             keep_open=False, turns=Turns(),
                             settings=lambda: {"queue.enabled": True},
                             exit_session=refuse, clock=Clock(), out=out)
        watch(store.get(conn, job.request_id))
    finally:
        conn.close()
    [line] = out.getvalue().splitlines()
    assert line.startswith(f"launch {job.request_id}: first-turn exit refused")
    assert "a person is typing" in line


# -- held screens --------------------------------------------------------------------------


class HeldApi:
    class SlotsError(Exception):
        pass

    def __init__(self, *, name="AGY_FILE_ACCESS", error=False, rows=()):
        self.quota_screen_obj = SimpleNamespace(name="AGY_QUOTA")
        self.file_screen_obj = SimpleNamespace(name="AGY_FILE_ACCESS")
        self.card_screen_obj = SimpleNamespace(
            name="AGY_CARD", phrases=("↑/↓ Navigate", "esc to cancel"), marker=">")
        self.AGY_FILE_ACCESS = self.file_screen_obj
        self.AGY_QUOTA = self.quota_screen_obj
        self.AGY_CARD = self.card_screen_obj
        self.screen_obj = ({"AGY_CARD": self.card_screen_obj,
                            "AGY_QUOTA": self.quota_screen_obj}.get(
                                name, self.file_screen_obj))
        self.showing = True
        self.error = error
        self.rows = tuple(rows)
        self.reads = []
        self.keys = []

    def read_screen(self, slot, screens):
        self.reads.append((slot, list(screens)))
        if self.error:
            raise self.SlotsError("slots is down")
        showing = self.showing and self.screen_obj in screens
        return SimpleNamespace(
            screen=self.screen_obj if showing else None,
            full=showing, why="", rows=self.rows, dead=False)

    def answer_screen(self, slot, screen, wait_s=5):
        self.keys.append(screen)
        raise AssertionError("no key may be sent")


def held_row(conn, job):
    import dataclasses

    return dataclasses.replace(store.get(conn, job.request_id),
                               harness="antigravity", target="slot", slot="3")


class WallClock:
    def __init__(self, start: float) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now


def held_watch(conn, job, api, clock, *, slot=True, exit_session=None,
               settings=None, wall_clock=None):
    return wrapup.Watch(
        conn, job.request_id, lock=tick.lock_path(), slot=slot,
        keep_open=False, turns=Turns(),
        settings=settings or (lambda: {"queue.enabled": True}),
        exit_session=exit_session, slots_api=api, clock=clock,
        wall_clock=wall_clock or WallClock(
            datetime.now(timezone.utc).timestamp()))


def test_startup_held_skips_a_name_an_older_slots_lacks():
    from moxi_launcher import startup

    api = HeldApi()
    assert startup.held("antigravity", api) == [api.quota_screen_obj, api.file_screen_obj,
                                                 api.card_screen_obj]
    older = SimpleNamespace(AGY_FILE_ACCESS=api.file_screen_obj)
    assert startup.held("antigravity", older) == [api.file_screen_obj]
    assert startup.held("antigravity", SimpleNamespace()) == []
    assert startup.held("claude", api) == []


def test_an_agy_quota_card_records_tells_and_exits_once(tmp_path, monkeypatch):
    job = running(tmp_path, rule="")
    seen_at = "2026-12-13T20:25:00Z"
    monkeypatch.setattr(store, "now", lambda: seen_at)
    api = HeldApi(
        name="AGY_QUOTA",
        rows=QUOTA_CAPTURE.read_text(encoding="utf-8").splitlines(),
    )
    clock = Clock()
    exits = []
    conn = store.connect()
    try:
        fresh = queue_store.find(conn, job.job_id)
        assert fresh is not None
        run = {**fresh.last_run, "usage_account": "neon"}
        queue_store.update(conn, fresh.seq, runs=[run])
        watch = held_watch(
            conn,
            job,
            api,
            clock,
            exit_session=lambda request_id: exits.append(request_id) or SimpleNamespace(
                exit_code=0, data={"outcome": "exited"}),
        )
        row = held_row(conn, job)
        watch(row)
        clock.now += wrapup.SWITCH_POLL_S
        watch(row)
    finally:
        conn.close()

    [event] = events(job, "quota-card")
    assert event.detail == {
        "card": "Individual quota reached.",
        "entry": "a1",
        "harness": "antigravity",
        "request_id": job.request_id,
        "reset_from": "card",
        "room_at": datetime(2026, 12, 15, 13, 51, 2, tzinfo=timezone.utc).timestamp(),
        "seen_at": seen_at,
        "slot": "3",
        "usage_account": "neon",
    }
    quota_notices = [event for event in events(job, "notice")
                     if "stopped at agy's quota card" in event.detail.get("text", "")]
    assert len(quota_notices) == 1
    assert exits == [job.request_id]
    assert api.keys == []


def test_an_agy_1_6_0_quota_card_with_picker_open_records_tells_and_exits_once(
        tmp_path, monkeypatch):
    from datetime import timedelta

    job = running(tmp_path, rule="")
    seen_at = "2026-12-17T03:45:00Z"
    monkeypatch.setattr(store, "now", lambda: seen_at)
    api = HeldApi(
        name="AGY_QUOTA",
        rows=QUOTA_CAPTURE_160.read_text(encoding="utf-8").splitlines(),
    )
    clock = Clock()
    exits = []
    conn = store.connect()
    try:
        fresh = queue_store.find(conn, job.job_id)
        assert fresh is not None
        run = {**fresh.last_run, "usage_account": "neon"}
        queue_store.update(conn, fresh.seq, runs=[run])
        watch = held_watch(
            conn,
            job,
            api,
            clock,
            exit_session=lambda request_id: exits.append(request_id) or SimpleNamespace(
                exit_code=0, data={"outcome": "exited"}),
        )
        row = held_row(conn, job)
        watch(row)
        clock.now += wrapup.SWITCH_POLL_S
        watch(row)
    finally:
        conn.close()

    moment = datetime(2026, 12, 17, 3, 45, tzinfo=timezone.utc)
    local = datetime.fromtimestamp(moment.timestamp()).astimezone()  # noqa: MX7 -- the machine zone the parse must use
    naive = datetime(local.date().year, local.date().month, local.date().day, 22, 47)
    want = naive.astimezone(timezone.utc)  # noqa: MX7 -- the machine zone the parse must use
    if want.timestamp() <= moment.timestamp():
        day = local.date() + timedelta(days=1)
        naive = datetime(day.year, day.month, day.day, 22, 47)
        want = naive.astimezone(timezone.utc)  # noqa: MX7 -- the machine zone the parse must use
    [event] = events(job, "quota-card")
    assert event.detail["card"] == "You've reached your Google AI Pro quota limit."
    assert event.detail["room_at"] == want.timestamp()
    assert event.detail["harness"] == "antigravity"
    assert event.detail["usage_account"] == "neon"
    quota_notices = [event for event in events(job, "notice")
                     if "stopped at agy's quota card" in event.detail.get("text", "")]
    assert len(quota_notices) == 1
    assert "\"You've reached your Google AI Pro quota limit.\"" \
        in quota_notices[0].detail["text"]
    assert exits == [job.request_id]
    assert api.keys == []


def test_an_unread_agy_quota_reset_names_the_card_and_24_hour_fallback(
        tmp_path, monkeypatch):
    job = running(tmp_path, rule="")
    seen_at = "2026-12-13T20:25:00Z"
    monkeypatch.setattr(store, "now", lambda: seen_at)
    api = HeldApi(
        name="AGY_QUOTA",
        rows=("Individual quota reached for this account", "Resets in tomorrow"),
    )
    conn = store.connect()
    try:
        held_watch(
            conn,
            job,
            api,
            Clock(),
            exit_session=lambda request_id: SimpleNamespace(
                exit_code=0, data={"outcome": "exited"}),
        )(held_row(conn, job))
    finally:
        conn.close()

    [event] = events(job, "quota-card")
    assert event.detail["room_at"] == datetime(
        2026, 12, 14, 20, 25, tzinfo=timezone.utc).timestamp()
    [notice] = [event for event in events(job, "notice")
                if "stopped at agy's quota card" in event.detail.get("text", "")]
    assert '"Individual quota reached for this account"' in notice.detail["text"]
    assert "Its reset did not parse, so the lane holds 24 h." in notice.detail["text"]


# -- a quota card's one read of usage ------------------------------------------------------

CARD_SEEN = datetime(2026, 12, 13, 20, 25, tzinfo=timezone.utc)
#: The 1.5.32 capture's own reset, read at `CARD_SEEN`.
CARD_RESET = datetime(2026, 12, 15, 13, 51, 2, tzinfo=timezone.utc).timestamp()


class LimitsApi:
    """usage's `limits`: counts its calls, and answers `rows` or raises `error`."""

    def __init__(self, rows=(), *, error: Exception | None = None, during=None) -> None:
        self.rows, self.error, self.during = tuple(rows), error, during
        self.calls: list[dict] = []

    def limits(self, **asked):
        self.calls.append(asked)
        if self.during is not None:
            self.during()
        if self.error is not None:
            raise self.error
        return SimpleNamespace(rows=self.rows)


def spent(resets_at: float, *, limit_id="gemini", minutes=10080):
    return SimpleNamespace(limit_id=limit_id, window_minutes=minutes, state="fresh",
                           used_percent=100.0, resets_at=resets_at)


class CardRun:
    """One queued run at agy's quota card, its watches and what they did."""

    def __init__(self, tmp_path, monkeypatch, usage, *, account="antigravity",
                 rows=None) -> None:
        self.job = running(tmp_path, rule="")
        monkeypatch.setattr(store, "now", lambda: store.stamp(CARD_SEEN))
        monkeypatch.setattr(usage_client, "api", lambda: usage)
        self.api = HeldApi(name="AGY_QUOTA", rows=rows if rows is not None else
                           QUOTA_CAPTURE.read_text(encoding="utf-8").splitlines())
        self.clock, self.exits = Clock(), []
        self.conn = store.connect()
        fresh = queue_store.find(self.conn, self.job.job_id)
        assert fresh is not None
        queue_store.update(self.conn, fresh.seq,
                           runs=[{**fresh.last_run, "usage_account": account}])
        self.row = held_row(self.conn, self.job)
        self.watch = self.fresh_watch()

    def fresh_watch(self):
        return held_watch(
            self.conn, self.job, self.api, self.clock,
            exit_session=lambda request_id: self.exits.append(request_id)
            or SimpleNamespace(exit_code=0, data={"outcome": "exited"}))

    def read(self, watch=None) -> None:
        (watch or self.watch)(self.row)
        self.clock.now += wrapup.SWITCH_POLL_S

    def mark(self) -> None:
        job = queue_store.find(self.conn, self.job.job_id)
        queue_store.add_event(
            self.conn, job, "quota-usage-asked",
            {"request_id": job.request_id, "slot": "3", "at": store.now()},
            once_key=f"quota-usage-asked:{job.request_id}")

    def kinds(self, kind: str) -> list:
        return events(self.job, kind)

    @property
    def card(self) -> dict:
        [event] = self.kinds("quota-card")
        return event.detail

    @property
    def notice(self) -> str:
        [text] = [e.detail["text"] for e in self.kinds("notice")
                  if "stopped at agy's quota card" in e.detail.get("text", "")]
        return text

    @property
    def unread(self) -> list[str]:
        return [line for line in self.watch.lines if "usage unread" in line]


@pytest.fixture
def card_run(tmp_path, monkeypatch):
    made: list[CardRun] = []

    def make(usage, **given) -> CardRun:
        made.append(CardRun(tmp_path, monkeypatch, usage, **given))
        return made[-1]

    yield make
    for run in made:
        run.conn.close()


def busy_locks(monkeypatch, *busy: int) -> list[int]:
    """Make the queue lock's takings of these numbers, from 1, meet a busy lock."""
    real, taken = wrapup._locked, [0]

    def locked(lock, wait_s, call):
        taken[0] += 1
        if taken[0] in busy:
            raise files.LockTimeout(Path("queue.lock"), 4242)
        return real(lock, wait_s, call)

    monkeypatch.setattr(wrapup, "_locked", locked)
    return taken


def test_quota_card_takes_usage_reset(card_run):
    reset = CARD_RESET - 45
    usage = LimitsApi([spent(reset), spent(CARD_RESET + 9000, limit_id="3p")])
    run = card_run(usage)
    run.read()
    assert usage.calls == [{"harness": "antigravity", "usage_account": "antigravity",
                            "pull": True, "env": None}]
    assert run.card["room_at"] == reset
    assert (run.card["reset_from"], run.card["limit_id"],
            run.card["window_minutes"]) == ("agy-usage", "gemini", 10080)
    assert "(agy usage's reset for its 7-day gemini window)" in run.notice
    assert run.exits == [run.job.request_id] and run.unread == []


def test_quota_card_asks_usage_once(card_run, monkeypatch):
    usage = LimitsApi([spent(CARD_RESET - 45)])
    run = card_run(usage)
    busy_locks(monkeypatch, 2)            # the marker's write goes in, the card's doesn't
    run.read()
    assert len(usage.calls) == 1 and run.kinds("quota-card") == []
    run.read()
    run.read()
    assert len(usage.calls) == 1
    [marker] = run.kinds("quota-usage-asked")
    assert marker.detail == {"request_id": run.job.request_id, "slot": "3",
                             "at": store.stamp(CARD_SEEN)}
    assert run.card["room_at"] == CARD_RESET - 45     # the answer it kept
    assert run.exits == [run.job.request_id]


def test_quota_card_asks_usage_after_its_marker_and_outside_the_lock(card_run):
    seen = []

    def during():
        with files.lock(tick.lock_path(), timeout_s=0):
            seen.append(len(run.kinds("quota-usage-asked")))

    usage = LimitsApi([spent(CARD_RESET)], during=during)
    run = card_run(usage)
    run.read()
    assert seen == [1] and run.unread == []


@pytest.mark.parametrize("error", [None, RuntimeError("usage broke")])
def test_quota_card_restart_asks_nothing_again(card_run, monkeypatch, error):
    usage = LimitsApi([spent(CARD_RESET - 45)], error=error)
    run = card_run(usage)
    busy_locks(monkeypatch, 2)
    run.read()
    assert len(usage.calls) == 1 and run.kinds("quota-card") == []
    run.read(run.fresh_watch())
    assert len(usage.calls) == 1
    assert (run.card["room_at"], run.card["reset_from"]) == (CARD_RESET, "card")


def test_quota_card_busy_marker_asks_nothing(card_run, monkeypatch):
    usage = LimitsApi([spent(CARD_RESET - 45)])
    run = card_run(usage)
    busy_locks(monkeypatch, 1)
    run.read()
    assert usage.calls == [] and run.exits == []
    assert run.kinds("quota-usage-asked") == [] and run.kinds("quota-card") == []
    run.read()
    assert len(usage.calls) == 1 and run.card["reset_from"] == "agy-usage"


def test_quota_card_marker_written_meanwhile_asks_nothing(card_run, monkeypatch):
    usage = LimitsApi([spent(CARD_RESET - 45)])
    run = card_run(usage)
    real, marked = wrapup._locked, []

    def locked(lock, wait_s, call):
        if not marked:
            marked.append(True)
            run.mark()
        return real(lock, wait_s, call)

    monkeypatch.setattr(wrapup, "_locked", locked)
    run.read()
    assert marked and usage.calls == []
    assert len(run.kinds("quota-usage-asked")) == 1
    assert run.card["reset_from"] == "card"


def test_quota_card_already_recorded_asks_nothing(card_run):
    usage = LimitsApi([spent(CARD_RESET - 45)])
    run = card_run(usage)
    job = queue_store.find(run.conn, run.job.job_id)
    queue_store.add_event(run.conn, job, "quota-card", {"request_id": job.request_id},
                          once_key=f"quota-card:event:{job.request_id}")
    run.read()
    assert usage.calls == [] and run.kinds("quota-usage-asked") == []
    assert len(run.kinds("quota-card")) == 1 and run.exits == []


def test_quota_card_usage_missing_keeps_card_reset(card_run):
    run = card_run(None)
    run.read()
    run.read()
    assert (run.card["room_at"], run.card["reset_from"]) == (CARD_RESET, "card")
    assert "limit_id" not in run.card
    assert "(the card's reset)" in run.notice
    assert run.unread == ["quota card: agy's usage unread: UsageMissing: usage is not "
                          "installed or offers no limits interface"]


def test_quota_card_usage_raises_said_once(card_run, monkeypatch):
    usage = LimitsApi(error=ValueError("'antigravity' is not a harness with limits"))
    run = card_run(usage)
    busy_locks(monkeypatch, 2)
    run.read()
    run.read()
    assert len(usage.calls) == 1
    assert run.unread == ["quota card: agy's usage unread: ValueError: 'antigravity' is "
                          "not a harness with limits"]
    assert run.card["reset_from"] == "card" and run.exits == [run.job.request_id]


UNPARSED = ("Individual quota reached for this account", "Resets in tomorrow")


def test_quota_card_unparsed_and_no_usage_holds_24h(card_run):
    run = card_run(None, rows=UNPARSED)
    run.read()
    assert run.card["room_at"] == CARD_SEEN.timestamp() + 86400
    assert run.card["reset_from"] == "fallback"
    assert "(the 24 h fallback)" in run.notice and f'"{UNPARSED[0]}"' in run.notice
    assert "Its reset did not parse, so the lane holds 24 h." in run.notice


def test_quota_card_unparsed_takes_usage_reset(card_run):
    reset = CARD_SEEN.timestamp() + 7200
    run = card_run(LimitsApi([spent(reset, minutes=300)]), rows=UNPARSED)
    run.read()
    assert (run.card["room_at"], run.card["reset_from"]) == (reset, "agy-usage")
    assert "its 5-hour gemini window" in run.notice
    assert "did not parse" not in run.notice


def test_quota_card_unlisted_run_asks_with_no_account(card_run):
    usage = LimitsApi([spent(CARD_RESET - 45)])
    run = card_run(usage, account="unlisted")
    run.read()
    assert [asked["usage_account"] for asked in usage.calls] == [None]
    assert (run.card["room_at"], run.card["usage_account"]) == (
        CARD_RESET - 45, "unlisted")


def test_quota_card_unlisted_run_with_listed_accounts_asks_nothing(card_run, monkeypatch):
    usage = LimitsApi([spent(CARD_RESET - 45)])
    run = card_run(usage, account="unlisted")
    monkeypatch.setattr(accounts, "configured", lambda harness, env=None: ["one"])
    run.read()
    assert usage.calls == [] and run.card["reset_from"] == "card"
    [line] = run.unread
    assert "the run's account is unlisted" in line


def test_an_antigravity_run_that_names_no_account_has_one_usage_knows():
    """The core's implicit account is what such a run records, and usage takes its id."""
    from moxi import accounts as core_accounts

    usage_accounts = pytest.importorskip("moxi_usage.accounts")
    chosen = accounts.choose(SimpleNamespace(values={}, sources={},
                                             harness="antigravity"))
    assert chosen.id == "antigravity" != accounts.UNLISTED
    assert core_accounts.default("antigravity").id == chosen.id
    assert accounts.configured("antigravity") == []
    assert usage_accounts.by_id(chosen.id).harness == "antigravity"


def test_a_held_screen_is_told_once_per_showing_and_cleared(tmp_path):
    job = running(tmp_path, rule="")
    api, clock = HeldApi(), Clock()
    conn = store.connect()
    try:
        watch = held_watch(conn, job, api, clock)
        row = held_row(conn, job)
        watch(row)
        watch(row)
        clock.now += wrapup.SWITCH_POLL_S
        watch(row)
        assert [e.kind for e in events(job, "held-screen")] == ["held-screen"]
        notices = events(job, "notice")
        held_notices = [e for e in notices if "is held at" in e.detail.get("text", "")]
        assert len(held_notices) == 1
        assert "AGY_FILE_ACCESS" in held_notices[0].detail["text"]
        assert "question" not in events(job, "held-screen")[0].detail
        assert "queue remove --end j" in held_notices[0].detail["text"]
        assert api.keys == []
        assert "held at AGY_FILE_ACCESS" in "\n".join(tick.listing().lines)
        api.showing = False
        clock.now += wrapup.SWITCH_POLL_S
        watch(row)
        assert len(events(job, "held-screen-cleared")) == 1
        assert "held at AGY_FILE_ACCESS" not in "\n".join(tick.listing().lines)
        api.showing = True
        clock.now += wrapup.SWITCH_POLL_S
        watch(row)
        assert len(events(job, "held-screen")) == 2
        assert len([e for e in events(job, "notice")
                    if "is held at" in e.detail.get("text", "")]) == 2
    finally:
        conn.close()


def _held_bound_watch(conn, job, api, clock, wall, exits, *, bound=60, row=None):
    settings = lambda: {"queue.enabled": True,  # noqa: E731
                        "queue.held_screen_end_s": bound}
    watch = held_watch(
        conn, job, api, clock, settings=settings, wall_clock=wall,
        exit_session=lambda rid: exits.append(rid) or SimpleNamespace(
            exit_code=0, data={"outcome": "exited"}))
    return watch, (row if row is not None else held_row(conn, job))


def _held_at(job) -> float:
    return store.parse_time(events(job, "held-screen")[-1].detail["at"]).timestamp()


def test_held_screen_unanswered_past_bound_ends_run(tmp_path):
    job = running(tmp_path, rule="")
    api, clock = HeldApi(), Clock()
    wall = WallClock(datetime.now(timezone.utc).timestamp())
    exits: list = []
    conn = store.connect()
    try:
        watch, row = _held_bound_watch(conn, job, api, clock, wall, exits)
        watch(row)
        wall.now = _held_at(job) + 59
        clock.now += wrapup.SWITCH_POLL_S
        watch(row)
        assert events(job, "held-screen-ended") == [] and exits == []
        wall.now = _held_at(job) + 60
        clock.now += wrapup.SWITCH_POLL_S
        watch(row)
        [event] = events(job, "held-screen-ended")
        assert event.detail["screen"] == "AGY_FILE_ACCESS"
        assert event.detail["bound_s"] == 60
        assert event.detail["held_since"] == events(job, "held-screen")[0].detail["at"]
        assert event.detail["request_id"] == job.request_id
        notices = [e for e in events(job, "notice")
                   if "sat at AGY_FILE_ACCESS" in e.detail.get("text", "")]
        assert len(notices) == 1
        assert "failed, held-screen (queue.held_screen_end_s = 60)" \
            in notices[0].detail["text"]
        assert "Its worktree is left as it is." in notices[0].detail["text"]
        assert exits == [job.request_id]
        assert any("held screen: ended after 1 min at AGY_FILE_ACCESS" in line
                   for line in watch.lines)
    finally:
        conn.close()


def test_held_screen_bound_zero_only_tells(tmp_path):
    job = running(tmp_path, rule="")
    api, clock = HeldApi(), Clock()
    wall = WallClock(datetime.now(timezone.utc).timestamp())
    exits: list = []
    conn = store.connect()
    try:
        watch, row = _held_bound_watch(conn, job, api, clock, wall, exits, bound=0)
        watch(row)
        wall.now = _held_at(job) + 7200
        clock.now += wrapup.SWITCH_POLL_S
        watch(row)
        assert events(job, "held-screen-ended") == [] and exits == []
        assert len(events(job, "held-screen")) == 1
    finally:
        conn.close()


def test_held_screen_cleared_and_back_has_its_own_bound(tmp_path):
    job = running(tmp_path, rule="")
    api, clock = HeldApi(), Clock()
    wall = WallClock(datetime.now(timezone.utc).timestamp())
    exits: list = []
    conn = store.connect()
    try:
        watch, row = _held_bound_watch(conn, job, api, clock, wall, exits)
        watch(row)
        api.showing = False
        clock.now += wrapup.SWITCH_POLL_S
        watch(row)
        assert len(events(job, "held-screen-cleared")) == 1
        api.showing = True
        clock.now += wrapup.SWITCH_POLL_S
        watch(row)
        assert len(events(job, "held-screen")) == 2
        wall.now = _held_at(job) + 59
        clock.now += wrapup.SWITCH_POLL_S
        watch(row)
        assert events(job, "held-screen-ended") == []
        wall.now = _held_at(job) + 60
        clock.now += wrapup.SWITCH_POLL_S
        watch(row)
        assert len(events(job, "held-screen-ended")) == 1
        assert exits == [job.request_id]
    finally:
        conn.close()


def test_held_screen_card_change_is_one_showing(tmp_path):
    job = running(tmp_path, rule="")
    rows = (
        "Run this command?",
        "> 1. Yes, run command",
        "  2. No, cancel",
        "  ↑/↓ Navigate",
        "esc to cancel                         auto · Gemini 4 Neon · high",
    )
    api, clock = HeldApi(), Clock()
    wall = WallClock(datetime.now(timezone.utc).timestamp())
    exits: list = []
    conn = store.connect()
    try:
        watch, row = _held_bound_watch(conn, job, api, clock, wall, exits)
        watch(row)
        api.screen_obj = api.card_screen_obj
        api.rows = rows
        wall.now = _held_at(job) + 60
        clock.now += wrapup.SWITCH_POLL_S
        watch(row)
        assert len(events(job, "held-screen")) == 1
        [event] = events(job, "held-screen-ended")
        assert event.detail["screen"] == "AGY_CARD"
        assert event.detail["question"] == "Run this command?"
        assert event.detail["held_since"] == events(job, "held-screen")[0].detail["at"]
    finally:
        conn.close()


def test_held_screen_wall_clock_comes_first(tmp_path):
    import dataclasses
    import json

    job = running(tmp_path, rule="")
    api, clock = HeldApi(), Clock()
    wall = WallClock(datetime.now(timezone.utc).timestamp())
    exits: list = []
    conn = store.connect()
    try:
        base = held_row(conn, job)
        row = dataclasses.replace(
            base, values_json=json.dumps({waiter.BOUND: 30}),
            pid_started=wall.now)
        watch, row = _held_bound_watch(conn, job, api, clock, wall, exits, row=row)
        watch(row)
        notices = [e for e in events(job, "notice")
                   if "is held at" in e.detail.get("text", "")]
        assert "If nobody answers it by" not in notices[0].detail["text"]
        wall.now = _held_at(job) + 60
        clock.now += wrapup.SWITCH_POLL_S
        watch(row)
        assert events(job, "held-screen-ended") == [] and exits == []
    finally:
        conn.close()


def test_held_screen_bound_unread_ends_nothing(tmp_path):
    job = running(tmp_path, rule="")

    def bad_settings():
        raise RuntimeError("settings gone")

    api, clock = HeldApi(), Clock()
    wall = WallClock(datetime.now(timezone.utc).timestamp())
    exits: list = []
    conn = store.connect()
    try:
        watch = held_watch(
            conn, job, api, clock, settings=bad_settings, wall_clock=wall,
            exit_session=lambda rid: exits.append(rid) or SimpleNamespace(
                exit_code=0, data={"outcome": "exited"}))
        row = held_row(conn, job)
        watch(row)
        wall.now = _held_at(job) + 3600
        clock.now += wrapup.SWITCH_POLL_S
        watch(row)
        clock.now += wrapup.SWITCH_POLL_S
        watch(row)
        assert events(job, "held-screen-ended") == [] and exits == []
        assert sum("held screen bound unread" in line for line in watch.lines) == 1
    finally:
        conn.close()


def test_held_screen_end_exit_refused_tries_again(tmp_path):
    from moxi_launcher import catalog

    job = running(tmp_path, rule="")
    api, clock = HeldApi(), Clock()
    wall = WallClock(datetime.now(timezone.utc).timestamp())
    tries: list = []

    def exit_session(rid):
        tries.append(rid)
        if len(tries) == 1:
            raise catalog.Refused(None, "a person is typing", "try later")
        return SimpleNamespace(exit_code=0, data={"outcome": "exited"})

    conn = store.connect()
    try:
        settings = lambda: {"queue.enabled": True,  # noqa: E731
                            "queue.held_screen_end_s": 60}
        watch = held_watch(conn, job, api, clock, settings=settings,
                           wall_clock=wall, exit_session=exit_session)
        row = held_row(conn, job)
        watch(row)
        wall.now = _held_at(job) + 60
        clock.now += wrapup.SWITCH_POLL_S
        watch(row)
        assert len(events(job, "held-screen-ended")) == 1 and len(tries) == 1
        api.showing = False
        clock.now += wrapup.SWITCH_POLL_S
        watch(row)
        assert len(tries) == 2
        assert len(events(job, "held-screen-ended")) == 1
        assert events(job, "held-screen-cleared") == []
    finally:
        conn.close()


def test_held_screen_end_lock_busy_tries_next_read(tmp_path, monkeypatch):
    job = running(tmp_path, rule="")
    api, clock = HeldApi(), Clock()
    wall = WallClock(datetime.now(timezone.utc).timestamp())
    exits: list = []
    conn = store.connect()
    try:
        watch, row = _held_bound_watch(conn, job, api, clock, wall, exits)
        watch(row)
        busy = busy_lock(monkeypatch)
        wall.now = _held_at(job) + 60
        clock.now += wrapup.SWITCH_POLL_S
        watch(row)
        assert events(job, "held-screen-ended") == [] and exits == []
        busy.clear()
        clock.now += wrapup.SWITCH_POLL_S
        watch(row)
        assert len(events(job, "held-screen-ended")) == 1
        assert exits == [job.request_id]
    finally:
        conn.close()


def test_held_screen_notice_names_end_time(tmp_path):
    job = running(tmp_path, rule="")
    api, clock = HeldApi(), Clock()
    wall = WallClock(datetime.now(timezone.utc).timestamp())
    exits: list = []
    conn = store.connect()
    try:
        watch, row = _held_bound_watch(conn, job, api, clock, wall, exits)
        watch(row)
        [notice] = [e for e in events(job, "notice")
                    if "is held at" in e.detail.get("text", "")]
        assert "If nobody answers it by" in notice.detail["text"]
        assert "the queue ends the job failed (held-screen)." \
            in notice.detail["text"]
    finally:
        conn.close()


def test_held_screen_notice_with_zero_names_no_end_time(tmp_path):
    job = running(tmp_path, rule="")
    api, clock = HeldApi(), Clock()
    wall = WallClock(datetime.now(timezone.utc).timestamp())
    exits: list = []
    conn = store.connect()
    try:
        watch, row = _held_bound_watch(conn, job, api, clock, wall, exits, bound=0)
        watch(row)
        [notice] = [e for e in events(job, "notice")
                    if "is held at" in e.detail.get("text", "")]
        assert "If nobody answers it by" not in notice.detail["text"]
        assert "the queue ends the job failed (held-screen)." \
            not in notice.detail["text"]
    finally:
        conn.close()


def test_quota_card_opens_no_bound(tmp_path):
    job = running(tmp_path, rule="")
    api = HeldApi(name="AGY_QUOTA",
                  rows=QUOTA_CAPTURE.read_text().splitlines())
    clock = Clock()
    wall = WallClock(datetime.now(timezone.utc).timestamp())
    exits: list = []
    conn = store.connect()
    try:
        settings = lambda: {"queue.enabled": True,  # noqa: E731
                            "queue.held_screen_end_s": 60}
        watch = held_watch(
            conn, job, api, clock, settings=settings, wall_clock=wall,
            exit_session=lambda rid: exits.append(rid) or SimpleNamespace(
                exit_code=0, data={"outcome": "exited"}))
        row = held_row(conn, job)
        watch(row)
        wall.now += 7200
        clock.now += wrapup.SWITCH_POLL_S
        watch(row)
        assert events(job, "held-screen-ended") == []
        assert events(job, "held-screen") == []
        assert len(events(job, "quota-card")) == 1
    finally:
        conn.close()


def test_an_agy_card_is_told_with_its_anchored_question(tmp_path):
    job = running(tmp_path, rule="")
    rows = (
        "",
        "Reason: Sending an HTTP POST request to the external server https://example.com/ "
        "transmits data to a remote system and may trigger state changes that the user "
        "cannot undo.",
        "Requesting permission for:",
        "   curl -sS -X POST https://example.com/ -d probe=1",
        "",
        "Run this command?",
        "> 1. Yes, run command",
        "  2. Yes, and always allow in this conversation for commands that start with "
        "'curl -sS -X POST https://example.com/ -d probe=1'",
        "  3. Yes, and always allow for commands that start with 'curl -sS -X POST "
        "https://example.com/ -d probe=1' (Persist to settings.json)",
        "  4. No, cancel",
        "",
        "  ↑/↓ Navigate · tab Amend · ctrl+g edit/expand command",
        "esc to cancel" + " " * 160 + "auto · Gemini 4 Neon · high",
    )
    api, clock = HeldApi(name="AGY_CARD", rows=rows), Clock()
    conn = store.connect()
    try:
        held_watch(conn, job, api, clock)(held_row(conn, job))
        [event] = events(job, "held-screen")
        assert event.detail["screen"] == "AGY_CARD"
        assert event.detail["question"] == "Run this command?"
        notices = [e for e in events(job, "notice")
                   if "is held at" in e.detail.get("text", "")]
        assert len(notices) == 1
        assert 'is held at agy\'s card "Run this command?" in slot 3' \
            in notices[0].detail["text"]
        assert api.reads == [("3", [api.quota_screen_obj, api.file_screen_obj,
                                     api.card_screen_obj])]
    finally:
        conn.close()


def test_an_agy_card_without_a_readable_question_is_told_by_screen_name(tmp_path):
    job = running(tmp_path, rule="")
    rows = (
        "Run this command",
        "> 1. Yes, run command",
        "  2. No, cancel",
        "  ↑/↓ Navigate",
        "esc to cancel                         auto · Gemini 4 Neon · high",
    )
    api, clock = HeldApi(name="AGY_CARD", rows=rows), Clock()
    conn = store.connect()
    try:
        watch = held_watch(conn, job, api, clock)
        watch(held_row(conn, job))
        [event] = events(job, "held-screen")
        assert event.detail["screen"] == "AGY_CARD"
        assert "question" not in event.detail
        notices = [e for e in events(job, "notice")
                   if "is held at" in e.detail.get("text", "")]
        assert len(notices) == 1
        assert "is held at antigravity's AGY_CARD in slot 3" in notices[0].detail["text"]
        assert not any("held screen unread" in line for line in watch.lines)
    finally:
        conn.close()


def test_listing_ignores_a_held_screen_from_an_earlier_run(tmp_path):
    job = running(tmp_path, rule="")
    conn = store.connect()
    try:
        queue_store.add_event(
            conn, job, "held-screen",
            {"screen": "AGY_FILE_ACCESS", "slot": "3",
             "request_id": "earlier-run", "at": "2026-01-01T00:00:00Z"})
    finally:
        conn.close()
    assert "held at AGY_FILE_ACCESS" not in "\n".join(tick.listing().lines)


def test_a_fresh_watch_on_a_showing_screen_writes_nothing_again(tmp_path):
    job = running(tmp_path, rule="")
    api, clock = HeldApi(), Clock()
    conn = store.connect()
    try:
        held_watch(conn, job, api, clock)(held_row(conn, job))
        clock2 = Clock()
        held_watch(conn, job, api, clock2)(held_row(conn, job))
        assert len(events(job, "held-screen")) == 1
        assert len([e for e in events(job, "notice")
                    if "is held at" in e.detail.get("text", "")]) == 1
    finally:
        conn.close()


def test_the_held_read_runs_when_the_switch_is_handled_and_on_no_match(tmp_path):
    job = running(tmp_path, rule="")
    api, clock = HeldApi(), Clock()
    api.showing = False
    conn = store.connect()
    try:
        watch = held_watch(conn, job, api, clock)
        watch.switch_due = None
        watch(held_row(conn, job))
        assert len(api.reads) == 1
        assert events(job, "held-screen") == []
    finally:
        conn.close()


def test_a_slots_error_is_a_line_and_a_headless_run_reads_nothing(tmp_path):
    job = running(tmp_path, rule="")
    api, clock = HeldApi(error=True), Clock()
    conn = store.connect()
    try:
        watch = held_watch(conn, job, api, clock)
        watch(held_row(conn, job))
        assert any("held screen unread" in line for line in watch.lines)
        assert events(job, "held-screen") == []
        api2 = HeldApi()
        watch2 = held_watch(conn, job, api2, Clock(), slot=False)
        watch2(held_row(conn, job))
        assert api2.reads == []
    finally:
        conn.close()


# -- finding the run's session ---------------------------------------------------------------


@pytest.mark.parametrize("windows, where", [
    (True, {"descendant_of_pid": 777}), (False, {"harness_pid": 777})])
def test_a_codex_run_is_found_as_its_first_turn_s_sender_finds_it(monkeypatch, windows,
                                                                    where):
    """On Windows a headless Codex row's pid is the host's console-script `.exe`, not the
    process the host names itself by, so the host is found below it."""
    from moxi_launcher import first

    monkeypatch.setattr(first, "WINDOWS", windows)
    asked = []

    class Finder:
        def find(self, **kw):
            asked.append(kw)
            return "the session"

    row = SimpleNamespace(harness="codex", pid=777, target="headless")
    assert wrapup.session_of(row, Finder()) == "the session"
    assert asked == [where]


# -- an ask and the queue's lock -------------------------------------------------------------


def busy_lock(monkeypatch, *, after: int = 0) -> list:
    """The queue's lock held by another process from its `after`+1th take on, until the
    list returned is cleared."""
    from moxi import files

    real, busy = files.lock, [True]
    takes = []

    def lock(path, **kw):
        takes.append(path)
        if busy and len(takes) > after:
            raise files.LockTimeout(Path(path), 4242)
        return real(path, **kw)
    monkeypatch.setattr(files, "lock", lock)
    return busy


def test_an_ask_that_cant_take_the_lock_steers_nothing_and_can_be_made_again(
        tmp_path, monkeypatch):
    turns = Turns()
    job = running(tmp_path, rule="")
    conn = store.connect()
    try:
        busy = busy_lock(monkeypatch)
        said = wrapup.ask(conn, job.request_id, "a test", lock=tick.lock_path(),
                          turns=turns, wait_s=0)
        assert said == wrapup.LOCK_BUSY
        assert turns.steers == [] and "wrap" not in find("j").runs[-1]
        busy.clear()
        assert wrapup.ask(conn, job.request_id, "a test", lock=tick.lock_path(),
                          turns=turns, wait_s=0) == "started"
    finally:
        conn.close()
    assert len(turns.steers) == 1
    run = find("j").runs[-1]
    assert run["wrap"]["outcome"] == "started" and run["wrap_asked"] is True
    assert [e.detail["outcome"] for e in events(job, "wrap")] == ["started"]


def test_an_ask_whose_outcome_misses_the_lock_stands_as_asked(tmp_path, monkeypatch):
    """The steer went in but its outcome could not be written: the run is not steered
    again, and a hand-off it writes is one the queue asked for."""
    turns = Turns()
    job = running(tmp_path, rule="")
    conn = store.connect()
    try:
        busy_lock(monkeypatch, after=1)
        assert wrapup.ask(conn, job.request_id, "a test", lock=tick.lock_path(),
                          turns=turns, wait_s=0) == "started"
        assert wrapup.ask(conn, job.request_id, "again", lock=tick.lock_path(),
                          turns=turns, wait_s=0) == "asked-before"
    finally:
        conn.close()
    assert len(turns.steers) == 1
    run = find("j").runs[-1]
    assert run["wrap"]["outcome"] == wrapup.ASKING and run["wrap_asked"] is True


def test_a_switch_off_ask_the_lock_kept_back_is_made_at_the_next_read(tmp_path,
                                                                      monkeypatch):
    turns = Turns()
    job = running(tmp_path, rule="")
    clock = Clock()
    busy = busy_lock(monkeypatch)
    conn, watch, _ = a_watch(job, found={"queue.enabled": False}, turns=turns,
                             clock=clock)
    try:
        watch(store.get(conn, job.request_id))
        assert turns.steers == [] and watch.lines == [f"switch off: wrap-up "
                                                      f"{wrapup.LOCK_BUSY}"]
        busy.clear()
        clock.now += wrapup.SWITCH_POLL_S
        watch(store.get(conn, job.request_id))
        clock.now += wrapup.SWITCH_POLL_S
        watch(store.get(conn, job.request_id))
    finally:
        conn.close()
    assert len(turns.steers) == 1


def test_an_ask_turns_cant_reach_is_not_held_as_asked(tmp_path):
    job = running(tmp_path, rule="")
    conn = store.connect()
    try:
        assert wrapup.ask(conn, job.request_id, "a test", lock=tick.lock_path(),
                          turns=Turns(found=False)).startswith("unreachable")
    finally:
        conn.close()
    run = find("j").runs[-1]
    assert run["wrap"]["outcome"] == "unreachable" and "wrap_asked" not in run


# -- a plain harness's first turn, read from its own record ----------------------------------

PLAIN_OPENING = "Brief from launcher, launched by a test\n\nDo the work."


class PlainSessions:
    """sessions' interface 9 as the watch reads it: reads queued up, then repeated."""

    def __init__(self, *reads) -> None:
        self.reads = list(reads)
        self.calls: list = []

    def turn_end(self, harness, *, opening, since, root=None):
        self.calls.append((harness, opening, since))
        if len(self.reads) > 1:
            return self.reads.pop(0)
        return self.reads[0] if self.reads else None


def plain_row(*, state="started", pid_started=1_700_000_000.0, harness="antigravity"):
    return SimpleNamespace(harness=harness, state=state,
                           argv=["agy", "--prompt-interactive", PLAIN_OPENING],
                           pid_started=pid_started)


def ended_read(last=(5, 1_700_000_060.0), *, links=()):
    return SimpleNamespace(session="s1", ended=True, last=last, why="turn ended",
                           links=frozenset(links))


def plain_watch(job, sessions, *, exits=None, clock=None, keep_open=False):
    conn = store.connect()
    exits = exits if exits is not None else []
    watch = wrapup.Watch(conn, job.request_id, lock=tick.lock_path(), slot=True,
                         keep_open=keep_open, sessions=sessions,
                         settings=lambda: {"queue.enabled": True},
                         exit_session=lambda rid: exits.append(rid) or SimpleNamespace(
                             exit_code=0, data={"outcome": "exited"}),
                         clock=clock or Clock())
    return conn, watch, exits


def poll(watch, row, clock, times=1):
    for _ in range(times):
        watch(row)
        clock.now += wrapup.EXIT_POLL_S


def test_a_plain_run_is_exited_only_after_two_ended_reads_with_the_same_last(tmp_path):
    job = running(tmp_path, rule="")
    sessions = PlainSessions(ended_read())
    clock = Clock()
    conn, watch, exits = plain_watch(job, sessions, clock=clock)
    try:
        poll(watch, plain_row(), clock)
        assert exits == []
        poll(watch, plain_row(), clock)
        assert exits == [job.request_id]
        assert watch.plain_session == "s1"
        assert any("s1" in line and "shows its turn ended" in line
                   for line in watch.lines)
        poll(watch, plain_row(), clock)
        assert exits == [job.request_id]
    finally:
        conn.close()
    assert sessions.calls[0][1] == PLAIN_OPENING[:wrapup.OPENING_CHARS]
    assert sessions.calls[0][2] == 1_700_000_000.0


def test_a_plain_opening_longer_than_opening_chars_is_cut_to_opening_chars():
    sessions = PlainSessions(ended_read())
    long_word = PLAIN_OPENING + " and then more work" * 200
    assert len(long_word) > wrapup.OPENING_CHARS
    row = plain_row()
    row.argv = ["agy", "--prompt-interactive", long_word]
    found = wrapup.plain_turn_ended(row, sessions=sessions)
    assert found.ended is True
    assert sessions.calls[0][1] == long_word[:wrapup.OPENING_CHARS]
    assert len(sessions.calls[0][1]) == wrapup.OPENING_CHARS


def test_a_plain_run_with_a_changed_last_record_waits_for_agreement(tmp_path):
    job = running(tmp_path, rule="")
    sessions = PlainSessions(ended_read(last=(5, 1_700_000_060.0)),
                             ended_read(last=(6, 1_700_000_090.0)),
                             ended_read(last=(6, 1_700_000_090.0)))
    clock = Clock()
    conn, watch, exits = plain_watch(job, sessions, clock=clock)
    try:
        poll(watch, plain_row(), clock, times=2)
        assert exits == []
        poll(watch, plain_row(), clock)
        assert exits == [job.request_id]
    finally:
        conn.close()


def test_a_plain_run_with_changed_tracking_links_waits_for_agreement(tmp_path):
    job = running(tmp_path, rule="")
    child = (("s1", "child-1"),)
    sessions = PlainSessions(ended_read(), ended_read(links=child),
                             ended_read(links=child))
    clock = Clock()
    conn, watch, exits = plain_watch(job, sessions, clock=clock)
    try:
        poll(watch, plain_row(), clock, times=2)
        assert exits == []
        poll(watch, plain_row(), clock)
        assert exits == [job.request_id]
    finally:
        conn.close()


def test_a_plain_run_sessions_cant_read_is_never_exited(tmp_path, monkeypatch):
    job = running(tmp_path, rule="")
    clock = Clock()
    conn, watch, exits = plain_watch(job, PlainSessions(), clock=clock)
    try:
        poll(watch, plain_row(), clock, times=3)
        assert exits == []
    finally:
        conn.close()
    # Not installed or too old: one line, no exit.
    conn, watch, exits = plain_watch(job, SimpleNamespace(), clock=clock)
    try:
        poll(watch, plain_row(), clock, times=3)
        assert exits == []
        assert len([line for line in watch.lines if "sessions can't be read" in line]) == 1
    finally:
        conn.close()


def test_a_plain_run_with_no_start_time_reads_nothing(tmp_path):
    job = running(tmp_path, rule="")
    sessions = PlainSessions(ended_read())
    clock = Clock()
    conn, watch, exits = plain_watch(job, sessions, clock=clock)
    try:
        poll(watch, plain_row(pid_started=None), clock, times=3)
        assert exits == [] and sessions.calls == []
        assert any("no start time" in line for line in watch.lines)
    finally:
        conn.close()


def test_a_kept_open_plain_run_is_never_read(tmp_path):
    job = running(tmp_path, rule="")
    sessions = PlainSessions(ended_read())
    clock = Clock()
    conn, watch, exits = plain_watch(job, sessions, clock=clock, keep_open=True)
    try:
        poll(watch, plain_row(), clock, times=3)
        assert exits == [] and sessions.calls == []
    finally:
        conn.close()


def test_a_plain_exit_refused_is_not_tried_again(tmp_path):
    from moxi_launcher import catalog

    job = running(tmp_path, rule="")
    sessions = PlainSessions(ended_read())
    clock = Clock()
    conn = store.connect()
    try:
        def refuse(rid):
            raise catalog.Refused(None, "a person is typing", "try later")

        watch = wrapup.Watch(conn, job.request_id, lock=tick.lock_path(), slot=True,
                             keep_open=False, sessions=sessions,
                             settings=lambda: {"queue.enabled": True},
                             exit_session=refuse, clock=clock)
        poll(watch, plain_row(), clock, times=4)
        assert watch.exit_due is None
        assert len([line for line in watch.lines if "refused" in line]) == 1
    finally:
        conn.close()


# -- finding the run's session ---------------------------------------------------------------


@pytest.mark.parametrize("windows, where", [
    (True, {"descendant_of_pid": 777}), (False, {"harness_pid": 777})])
def test_a_codex_run_is_found_as_its_first_turn_s_sender_finds_it(monkeypatch, windows,
                                                                    where):
    """On Windows a headless Codex row's pid is the host's console-script `.exe`, not the
    process the host names itself by, so the host is found below it."""
    from moxi_launcher import first

    monkeypatch.setattr(first, "WINDOWS", windows)
    asked = []

    class Finder:
        def find(self, **kw):
            asked.append(kw)
            return "the session"

    row = SimpleNamespace(harness="codex", pid=777, target="headless")
    assert wrapup.session_of(row, Finder()) == "the session"
    assert asked == [where]


# -- an ask and the queue's lock -------------------------------------------------------------


def busy_lock(monkeypatch, *, after: int = 0) -> list:
    """The queue's lock held by another process from its `after`+1th take on, until the
    list returned is cleared."""
    from moxi import files

    real, busy = files.lock, [True]
    takes = []

    def lock(path, **kw):
        takes.append(path)
        if busy and len(takes) > after:
            raise files.LockTimeout(Path(path), 4242)
        return real(path, **kw)
    monkeypatch.setattr(files, "lock", lock)
    return busy


def test_an_ask_that_cant_take_the_lock_steers_nothing_and_can_be_made_again(
        tmp_path, monkeypatch):
    turns = Turns()
    job = running(tmp_path, rule="")
    conn = store.connect()
    try:
        busy = busy_lock(monkeypatch)
        said = wrapup.ask(conn, job.request_id, "a test", lock=tick.lock_path(),
                          turns=turns, wait_s=0)
        assert said == wrapup.LOCK_BUSY
        assert turns.steers == [] and "wrap" not in find("j").runs[-1]
        busy.clear()
        assert wrapup.ask(conn, job.request_id, "a test", lock=tick.lock_path(),
                          turns=turns, wait_s=0) == "started"
    finally:
        conn.close()
    assert len(turns.steers) == 1
    run = find("j").runs[-1]
    assert run["wrap"]["outcome"] == "started" and run["wrap_asked"] is True
    assert [e.detail["outcome"] for e in events(job, "wrap")] == ["started"]


def test_an_ask_whose_outcome_misses_the_lock_stands_as_asked(tmp_path, monkeypatch):
    """The steer went in but its outcome could not be written: the run is not steered
    again, and a hand-off it writes is one the queue asked for."""
    turns = Turns()
    job = running(tmp_path, rule="")
    conn = store.connect()
    try:
        busy_lock(monkeypatch, after=1)
        assert wrapup.ask(conn, job.request_id, "a test", lock=tick.lock_path(),
                          turns=turns, wait_s=0) == "started"
        assert wrapup.ask(conn, job.request_id, "again", lock=tick.lock_path(),
                          turns=turns, wait_s=0) == "asked-before"
    finally:
        conn.close()
    assert len(turns.steers) == 1
    run = find("j").runs[-1]
    assert run["wrap"]["outcome"] == wrapup.ASKING and run["wrap_asked"] is True


def test_a_switch_off_ask_the_lock_kept_back_is_made_at_the_next_read(tmp_path,
                                                                      monkeypatch):
    turns = Turns()
    job = running(tmp_path, rule="")
    clock = Clock()
    busy = busy_lock(monkeypatch)
    conn, watch, _ = a_watch(job, found={"queue.enabled": False}, turns=turns,
                             clock=clock)
    try:
        watch(store.get(conn, job.request_id))
        assert turns.steers == [] and watch.lines == [f"switch off: wrap-up "
                                                      f"{wrapup.LOCK_BUSY}"]
        busy.clear()
        clock.now += wrapup.SWITCH_POLL_S
        watch(store.get(conn, job.request_id))
        clock.now += wrapup.SWITCH_POLL_S
        watch(store.get(conn, job.request_id))
    finally:
        conn.close()
    assert len(turns.steers) == 1


def test_an_ask_turns_cant_reach_is_not_held_as_asked(tmp_path):
    job = running(tmp_path, rule="")
    conn = store.connect()
    try:
        assert wrapup.ask(conn, job.request_id, "a test", lock=tick.lock_path(),
                          turns=Turns(found=False)).startswith("unreachable")
    finally:
        conn.close()
    run = find("j").runs[-1]
    assert run["wrap"]["outcome"] == "unreachable" and "wrap_asked" not in run
