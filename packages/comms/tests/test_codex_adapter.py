"""comms' Codex adapter over turns: real daemon, real sockets, a stand-in turns session.

The daemon and its socket are the ordinary rig; the session is `fake_turns.FakeSession`,
shaped as turns' public `Session`, whose turns the test starts and ends as turns' Codex
host would report them. `test_codex_turns_host.py` runs the wrapper over turns' real
host, and `test_codex_wrapper.py` the wrapper's own steps. Nothing here spawns codex and nothing here touches the network.
"""

from __future__ import annotations

import itertools
import json
import time

import pytest
from claim_kit import wait_for_claim
from moxi import modules

from conftest import LAUNCHES, clock_reads_warm, cursor_of, frame_kinds, wait_until
import moxi_turns
from moxi_comms import claimfile, codex_threads, owed, paths
from moxi_comms.adapters import codex
from moxi_comms.adapters.codex import CodexAdapter, HostGone, layer_one_hash
from moxi_comms.adapters.codex_roster import CodexAgent
from moxi_dev.testing import PROC_WAIT_S

from fake_turns import CODEX, FakeSession, fake_find


@pytest.fixture(autouse=True)
def _gate_reads_warm(monkeypatch):
    """Past the daemon's cold-cache gate, on a clock that reads warm: this suite tests
    the adapter's own mechanics."""
    clock_reads_warm(monkeypatch, "codex")


IDENTITY = "planner@proj-a"


@pytest.fixture
def launch(rig, tmp_path):
    """One wrapper for `planner@proj-a` over a fresh `FakeSession`."""
    made: list = []

    def build(*, name="planner", scope="proj-a", directors=(), start=True,
              session=None, autoreconnect=False, backoff=None, **kwargs):
        qualified = f"{name}@{scope}" if scope != "global" else name
        agent = CodexAgent(qualified=qualified, name=name, scope=scope,
                           cwd=str(tmp_path), thread_file=codex_threads.path(qualified),
                           directors=list(directors))
        session = session or FakeSession()
        exits: list = []
        adapter = CodexAdapter(agent, find=fake_find(session), harness_pid=4242,
                               autoreconnect=autoreconnect, backoff=backoff,
                               clock=rig.clock,
                               status_sink=lambda text: adapter.statuses.append(text),
                               exit_hook=lambda: exits.append(True), **kwargs)
        adapter.statuses = []
        adapter.exits = exits
        adapter.fake = session
        made.append(adapter)
        if start:
            adapter.start()
        return adapter

    yield build
    for adapter in made:
        adapter.stop()
        # The session ends with its adapter, as Codex's does: a hand-in still waited on
        # reads lost, and its wait thread ends inside the test.
        adapter.fake.gone("the test ended")


def send(rig, text, *, to=IDENTITY,  name="main", scope="proj-a"):
    code, _ = rig.send(to, text, sender=dict(name=name, scope=scope))
    assert code == 0


def delivered(session, count=1):
    return wait_until(lambda: len(session.delivered) >= count and session.delivered)


def turn_frames(frames, key):
    """The message ids every `turn_ended` so far named under `key` (`handled_ids` or
    `unhandled_ids`), in order."""
    return [m for f in frame_kinds(frames, "turn") for m in f.get(key, ())]


# --------------------------------------------------------------------------- the launch

def test_it_registers_with_the_codex_kind(rig, launch):
    adapter = launch()
    binding = rig.daemon.bindings[IDENTITY]
    assert (binding.adapter, binding.tier) == ("codex", "chosen")
    assert adapter.identity == IDENTITY


def test_the_wrappers_death_is_its_deregistration(rig, launch):
    adapter = launch()
    adapter.stop()
    assert wait_until(lambda: IDENTITY not in rig.daemon.bindings)


def test_the_session_is_found_by_the_hosts_pid_once_bound(rig, launch):
    """The adapter binds, says so, then finds the host's session by the host's pid."""
    order = []
    adapter = launch(start=False, on_bound=lambda: order.append(
        ("bound", IDENTITY in rig.daemon.bindings)))
    adapter._find = lambda pid, timeout: order.append(("find", pid)) or adapter.fake
    adapter.start()
    assert order == [("bound", True), ("find", 4242)]
    assert adapter.session is adapter.fake


def test_the_look_for_the_session_waits_while_the_host_runs(rig, launch):
    looks = []

    def find(pid, timeout):
        looks.append(timeout)
        if len(looks) < 3:
            raise TimeoutError("not yet")
        return adapter.fake

    adapter = launch(start=False, find_step=0.01)
    adapter._find = find
    adapter.start()
    assert looks == [0.01, 0.01, 0.01] and adapter.thread_id == "thread-1"


def test_the_look_ignores_an_ancestor_session_until_the_hosts_own_appears(
        rig, launch, monkeypatch):
    ancestor = FakeSession("ancestor")
    own = FakeSession("own")
    looks = []

    def wait_ready(**kwargs):
        looks.append(kwargs)
        if "pid" in kwargs:
            return ancestor
        if len(looks) < 3:
            raise TimeoutError("the host endpoint is not ready")
        return own

    monkeypatch.setattr(moxi_turns, "wait_ready", wait_ready)
    adapter = launch(start=False, find_step=0.01, session=own)
    adapter._find = codex._turns_find
    adapter.start()
    assert looks == [{"harness_pid": 4242, "timeout_s": 0.01}] * 3
    assert adapter.session is own and adapter.thread_id == "own"


def test_a_session_of_another_harness_at_the_hosts_pid_is_never_taken(
        rig, launch, caplog):
    """A harness name comms has no note for is not this adapter's: the session is closed
    and the look goes on until the host's own answers. The log says so once."""
    other = FakeSession("other")
    other.harness = "copilot"
    looks = []

    def find(pid, timeout):
        looks.append(pid)
        return other if len(looks) < 3 else adapter.fake

    adapter = launch(start=False, find_step=0.01)
    adapter._find = find
    with caplog.at_level("WARNING", logger="comms.codex"):
        adapter.start()
    assert adapter.session is adapter.fake and other.closed
    assert looks == [4242] * 3
    said = [r for r in caplog.records if "'copilot' session" in r.getMessage()]
    assert len(said) == 1


def test_a_host_that_ends_before_its_session_is_ready_ends_the_look(rig, launch):
    adapter = launch(start=False, alive=lambda: False)
    adapter._find = lambda pid, timeout: pytest.fail("no look once the host has ended")
    with pytest.raises(HostGone):
        adapter.start()


def test_the_thread_record_names_the_launch_and_its_layer_one(rig, launch):
    adapter = launch()
    record = codex_threads.read_meta(IDENTITY)
    assert record["thread_id"] == "thread-1" == adapter.thread_id
    assert record["launch"] == adapter.launch
    assert record["layer_one"] == layer_one_hash(adapter.comms_path)


def test_a_thread_named_after_the_launch_is_adopted_from_the_first_event(rig, launch):
    """A no-window launch whose first load failed returns with no thread id. The first
    event that names the thread gives comms the thread record and the daemon its id."""
    session = FakeSession(session_id=None)
    adapter = launch(session=session)
    assert adapter.thread_id is None and codex_threads.read(IDENTITY) is None
    assert "session_id" not in adapter.session_report(register=False)
    assert rig.daemon.bindings[IDENTITY].session_id is None
    session.session_id = "thread-9"
    session.ready("startup")
    session.start_turn()
    session.end_turn("answer")
    assert wait_until(lambda: adapter.session_report(register=False).get("turned"))
    assert adapter.thread_id == "thread-9"
    assert codex_threads.read(IDENTITY) == "thread-9"
    record = codex_threads.read_meta(IDENTITY)
    assert record["launch"] == adapter.launch
    assert record["layer_one"] == layer_one_hash(adapter.comms_path)
    assert adapter.session_report(register=False)["session_id"] == "thread-9"
    assert wait_until(lambda: rig.daemon.bindings[IDENTITY].session_id == "thread-9")


def test_a_later_event_naming_another_thread_does_not_replace_the_launchs(rig, launch):
    adapter = launch()
    adapter.fake.session_id = "thread-other"
    adapter.fake.ready("compact")
    adapter.fake.start_turn()
    adapter.fake.end_turn("answer")
    assert wait_until(lambda: adapter.session_report(register=False)["turned"])
    assert adapter.thread_id == "thread-1" == codex_threads.read(IDENTITY)


def test_the_launch_no_longer_warns_that_roster_options_are_not_applied(rig, launch):
    adapter = launch()
    assert not any("NOT applied" in s for s in adapter.statuses), adapter.statuses


def test_the_stop_handler_is_taken_at_the_launch(rig, launch):
    adapter = launch()
    assert adapter.fake.holder is not None
    adapter.stop()
    assert adapter.fake.holder.closed


def test_a_session_without_a_stop_handler_is_bound_with_none_asked_for(rig, launch):
    """The stop handler is a capability: a session that doesn't offer it is still bound,
    and its mail goes in at its turn boundaries."""
    session = FakeSession(capabilities=CODEX - {"stop-handler"})
    adapter = launch(session=session)
    assert adapter.session is session and session.holder is None
    send(rig, "no stop handler")
    assert delivered(session)
    adapter.stop()


# --------------------------------------------------------------------------- delivery

def test_a_message_to_an_idle_thread_is_delivered_named_by_its_digest(rig, launch):
    adapter = launch()
    send(rig, "hello planner")
    first = delivered(adapter.fake)[0]
    assert first.steer is False and "hello planner" in first.text
    assert "[interrupt]" not in first.text
    assert first.ref is not None and first.ref.isdigit(), "the ref is the digest's id"
    assert wait_until(lambda: adapter.held_ids)
    adapter.fake.end_turn("answer")
    assert wait_until(lambda: not adapter.held_ids)
    assert wait_until(lambda: cursor_of(IDENTITY) is not None)
    assert not adapter.hands
    assert not paths.cursors_dir().exists(), "the adapter writes no cursor file"


def test_plain_mail_waits_for_the_running_turns_end(rig, launch):
    """A running turn no longer takes plain mail: it goes as the next turn's digest."""
    session = FakeSession(turn_open=True)
    adapter = launch(session=session)
    send(rig, "while you work")
    send(rig, "and this too")
    assert wait_until(lambda: len(adapter.queue) == 2)
    time.sleep(0.3)
    assert session.delivered == [], "nothing goes into the running turn"
    session.end_turn("answer")
    (row,) = delivered(session)
    assert row.steer is False
    assert "while you work" in row.text and "and this too" in row.text, "one digest"
    assert wait_until(lambda: session.open_turn == "turn-2")
    session.end_turn("answer")
    assert wait_until(lambda: not adapter.held_ids)


def test_one_plain_digest_at_a_time(rig, launch):
    """A plain digest handed and not yet in its turn holds the next one back."""
    session = FakeSession()
    session.answer = "hang"
    adapter = launch(session=session)
    send(rig, "first")
    delivered(session)
    send(rig, "second")
    assert wait_until(lambda: len(adapter.queue) == 1)
    time.sleep(0.3)
    assert len(session.delivered) == 1


def test_an_aborted_turn_leaves_its_digest_unhandled_and_the_cursor_unmoved(rig, launch):
    adapter = launch()
    send(rig, "will be interrupted")
    delivered(adapter.fake)
    assert wait_until(lambda: adapter.held_ids)
    adapter.fake.end_turn("aborted")
    assert wait_until(lambda: not adapter.held_ids)
    assert cursor_of(IDENTITY) is None


def test_a_refused_delivery_is_unhandled_at_once_and_not_put_back(rig, launch, frames):
    """A refusal says the text never went in: the digest is unhandled at once, and the
    daemon hands it again at the next release point. The adapter does not requeue it."""
    adapter = launch()
    adapter.fake.answer = "refuse"
    send(rig, "try again")
    delivered(adapter.fake)
    assert wait_until(lambda: turn_frames(frames, "unhandled_ids"))
    assert not adapter.queue and not adapter.hands
    time.sleep(0.2)
    assert len(adapter.fake.delivered) == 1, "not handed again at once"
    adapter.fake.answer = "start"
    adapter.fake.start_turn()
    rig.clock.advance(5)
    adapter.fake.end_turn("answer")              # the next release point
    rows = delivered(adapter.fake, 2)
    assert "try again" in rows[1].text and rows[1].steer is False
    adapter.fake.end_turn("answer")
    assert wait_until(lambda: not adapter.held_ids)


def test_a_lost_delivery_is_unhandled_at_once(rig, launch, frames):
    adapter = launch()
    adapter.fake.answer = "lose"
    send(rig, "into the void")
    delivered(adapter.fake)
    assert wait_until(lambda: turn_frames(frames, "unhandled_ids"))
    assert not adapter.hands and not adapter.held_ids
    assert not turn_frames(frames, "handled_ids")


def test_a_delivery_with_no_answer_is_waited_on_not_handed_again(rig, launch, frames):
    """An unanswered hand-in may be in a turn already: it stays open, is never
    requeued, and settles only when its outcome comes or the session ends."""
    adapter = launch()
    adapter.fake.answer = "hang"
    send(rig, "no answer")
    delivered(adapter.fake)
    time.sleep(0.5)
    assert adapter.hands and adapter.held_ids, "the digest stays open"
    assert not turn_frames(frames, "unhandled_ids")
    assert len(adapter.fake.delivered) == 1 and not adapter.queue
    adapter.fake.gone("the host failed")
    assert wait_until(lambda: turn_frames(frames, "unhandled_ids"))
    assert len(adapter.fake.delivered) == 1


class _FastSession(FakeSession):
    """A session whose turn starts and ends before the hand-in call returns."""

    def deliver(self, text, **kw):
        d = super().deliver(text, **kw)
        self.end_turn("answer")
        time.sleep(0.2)
        return d


def test_a_turn_that_ends_before_the_hand_in_returns_still_settles(rig, launch):
    session = _FastSession()
    adapter = launch(session=session)
    send(rig, "fast turn")
    delivered(session)
    assert wait_until(lambda: cursor_of(IDENTITY) is not None)
    assert wait_until(lambda: not adapter.held_ids and not adapter.hands)


def test_held_mail_waits_for_the_running_turns_end(rig, launch):
    session = FakeSession(turn_open=True)
    adapter = launch(session=session)
    with adapter._lock:
        adapter.queue.append({"message_id": "999", "held": True})
    assert not adapter.may_take_held()
    session.end_turn("answer")
    assert wait_until(lambda: adapter.may_take_held())


# --------------------------------------------------------------------------- the session's events

def test_a_resume_and_a_compaction_are_reported_ready(rig, launch, monkeypatch):
    adapter = launch()
    seen: list = []
    monkeypatch.setattr(adapter, "report_ready", seen.append)
    adapter.fake.ready("resume")
    adapter.fake.ready("compact")
    adapter.fake.ready("startup")
    assert wait_until(lambda: seen == ["resume", "compact"])


def test_the_first_turn_end_sets_turned(rig, launch):
    adapter = launch()
    assert adapter.session_report(register=False)["turned"] is False
    adapter.fake.start_turn()
    adapter.fake.end_turn("answer")
    assert wait_until(lambda: adapter.session_report(register=False)["turned"])


def test_a_turn_that_ended_before_the_watch_sets_turned(rig, launch):
    """A quick first turn can end before the adapter subscribes. turns' watch
    replays nothing, so only the facts' turn count says the thread has turned, and the
    ready report the launch sends carries it."""
    session = FakeSession()
    session.start_turn()
    session.end_turn("answer")
    while not session._events.empty():        # a real watch replays nothing
        session._events.get_nowait()
    adapter = launch(session=session)
    assert adapter.session_report(register=False)["turned"] is True
    assert wait_until(lambda: rig.daemon.bindings["planner@proj-a"].turned)


def test_a_register_before_the_launch_reports_a_new_session(rig, launch):
    adapter = launch(start=False)
    assert adapter.session_report(register=True)["new_session"] is True


def test_the_default_exit_hook_sets_the_stop_event_and_signals_nothing(tmp_path):
    """The default ends nothing by signal: on Windows a signal to its own process is
    TerminateProcess, which skips every `finally`. It sets the event the wrapper waits on."""
    agent = CodexAgent(qualified=IDENTITY, name="planner", scope="proj-a",
                       cwd=str(tmp_path), thread_file=codex_threads.path(IDENTITY))
    adapter = CodexAdapter(agent, find=fake_find(FakeSession()), harness_pid=4242,
                           autoreconnect=False)
    assert not adapter.exit_requested.is_set()
    adapter.exit_hook()
    assert adapter.exit_requested.is_set()


def test_the_session_going_away_ends_the_launch(rig, launch):
    adapter = launch()
    send(rig, "open when it went")
    delivered(adapter.fake)
    adapter.fake.gone()
    assert wait_until(lambda: adapter.exits)
    assert adapter.gone_reason.startswith("the Codex window closed")
    assert wait_until(lambda: not adapter.held_ids)
    assert not adapter.can_inject()


# --------------------------------------------------------------------------- the holder

def test_a_stop_with_nothing_owed_lets_the_turn_end(rig, launch):
    adapter = launch()
    adapter.fake.start_turn()
    assert adapter.fake.stop(stop_hook_active=False, task_types=(), crons=0) is None


def test_a_stop_that_owes_a_reply_holds_the_turn_with_the_reminder(rig, launch,
                                                                    monkeypatch):
    adapter = launch()
    asked: list = []

    def check(fields):
        asked.append(fields)
        return owed.Decision(block="reply to main", names=("main",))

    monkeypatch.setattr(adapter, "reply_check", check)
    turn = adapter.fake.start_turn()
    assert adapter.fake.stop(stop_hook_active=False, task_types=("background-terminal",),
                             crons=0) == "reply to main"
    assert asked == [{"stop_hook_active": False, "task_types": ["background-terminal"],
                      "crons": 0}]
    assert adapter.blocked and adapter._blocked_turn == turn
    adapter.fake.end_turn("answer")
    assert wait_until(lambda: not adapter.blocked)


def test_a_new_turn_resolves_the_reminder(rig, launch, monkeypatch):
    adapter = launch()
    monkeypatch.setattr(adapter, "reply_check",
                        lambda fields: owed.Decision(block="reply", names=("main",)))
    adapter.fake.start_turn()
    adapter.fake.stop(stop_hook_active=False, task_types=(), crons=0)
    assert adapter.blocked
    adapter.fake.start_turn()
    assert wait_until(lambda: not adapter.blocked)


def test_the_held_turns_own_start_read_late_keeps_the_reminder(rig, launch, monkeypatch):
    """The watch can read a turn's start after its Stop has begun to block, when that
    thread falls behind. Read at the moment the block is marked, the start of the very
    turn the reminder holds resolves nothing."""
    adapter = launch()
    monkeypatch.setattr(adapter, "reply_check",
                        lambda fields: owed.Decision(block="reply", names=("main",)))
    mark = adapter.mark_blocked

    def mark_then_read_the_start(names):
        mark(names)
        adapter._turn_started("turn-1")      # the watch, behind, reads it here

    monkeypatch.setattr(adapter, "mark_blocked", mark_then_read_the_start)
    adapter.fake.open_turn = "turn-1"        # running, its start not yet read
    adapter.fake.stop(stop_hook_active=False, task_types=(), crons=0)
    assert adapter.blocked


def test_a_launch_into_a_held_name_waits_for_it(rig, launch):
    first = launch()
    second = launch(autoreconnect=True, backoff=itertools.repeat(0.05))
    assert second.identity is None and second.claims.state == "waiting"
    assert first.identity == IDENTITY




def test_a_wrappers_launch_into_a_held_name_is_refused_before_the_look(rig, launch):
    """The wrapper's adapter does not wait for a held name: the bind's refusal ends the
    launch before the host starts."""
    from moxi_comms.client import DaemonError

    launch()
    second = launch(start=False, autoreconnect=True, backoff=itertools.repeat(0.05),
                    wait_when_held=False)
    second._find = lambda pid, timeout: pytest.fail("no look after a refused bind")
    with pytest.raises(DaemonError) as refused:
        second.start()
    assert refused.value.refused
    # The claim holder keeps the daemon's words, as the claim socket's `mail` answers.
    assert second.claims.dispatch("mail", None)["last_refusal"]["words"] == str(
        refused.value)


# --------------------------------------------------------------------------- a resume

OLD = "thread-old"


def ready_sources(frames) -> list:
    return [f.get("source") for f in frame_kinds(frames, "ready")]


class _ReadySession(FakeSession):
    """A session whose first load had already raised its ready when the watch
    subscribed, as turns' `wait_ready` hands one over: the watch never gives that
    ready. `source` is that ready's: `startup` for a thread with no turn yet."""

    def __init__(self, *args, source="resume", **kwargs):
        super().__init__(*args, **kwargs)
        self.first_source = source

    def facts(self):
        from fake_turns import Facts, Ready

        with self._lock:
            return Facts(self.session_id, self._turn_number, self.open_turn is not None,
                         ready=Ready(self.first_source, self.session_id, 1.0))


def test_a_register_told_to_resume_reports_the_thread_as_resumed(rig, launch):
    adapter = launch(start=False, resume=OLD)
    report = adapter.session_report(register=True)
    assert (report["session_id"], report["new_session"]) == (OLD, False)
    assert "turned" not in report, "a resumed thread may have had no turn yet"
    fresh = launch(start=False, name="other").session_report(register=True)
    assert fresh["new_session"] is True and "session_id" not in fresh


def test_the_daemon_holds_the_resumed_thread_before_the_session_is_found(rig, launch):
    seen = []
    adapter = launch(start=False, resume=OLD, session=FakeSession(OLD))

    def find(pid, timeout):
        binding = rig.daemon.bindings[IDENTITY]
        seen.append((binding.session_id, binding.new_session))
        return adapter.fake

    adapter._find = find
    adapter.start()
    assert seen == [(OLD, False)]


def test_a_resumed_launch_reports_one_resume_ready_and_records_the_thread(
        rig, launch, frames, monkeypatch):
    owed_changes = []
    adapter = launch(start=False, resume=OLD, session=FakeSession(OLD))
    real = adapter.owed_session_changed
    monkeypatch.setattr(adapter, "owed_session_changed",
                        lambda source, sid: owed_changes.append((source, sid))
                        or real(source, sid))
    adapter.start()
    assert wait_until(lambda: ready_sources(frames) == ["resume"])
    assert owed_changes == [("resume", OLD)]
    record = codex_threads.read_meta(IDENTITY)
    assert record["thread_id"] == OLD == adapter.thread_id
    assert record["launch"] == adapter.launch
    assert record["layer_one"] == layer_one_hash(adapter.comms_path)
    # turns' own ready for the same first load, given after the launch reported it.
    adapter.fake.ready("resume")
    adapter.fake.ready("compact")
    assert wait_until(lambda: ready_sources(frames) == ["resume", "compact"])
    assert owed_changes == [("resume", OLD)]
    # A later resume (a reconnect's load) is reported as any resume is.
    adapter.fake.ready("resume")
    assert wait_until(lambda: ready_sources(frames) == ["resume", "compact", "resume"])
    assert owed_changes == [("resume", OLD), ("resume", OLD)]


def test_turns_first_resume_ready_given_before_the_launch_reports_is_not_reported(
        rig, launch, frames, monkeypatch):
    """turns' ready for the first load is the watch's first event, taken before the
    launch reports its own: still one resume ready."""
    session = FakeSession(OLD)
    session.ready("resume")                      # waiting for the watch's first read
    adapter = launch(start=False, resume=OLD, session=session)
    real = adapter.owed_session_changed

    def owed_after_the_watch(source, sid):
        assert wait_until(lambda: not adapter._first_resume_unseen), \
            "the watch has not taken turns' ready"
        real(source, sid)

    monkeypatch.setattr(adapter, "owed_session_changed", owed_after_the_watch)
    adapter.start()
    session.ready("compact")
    assert wait_until(lambda: ready_sources(frames) == ["resume", "compact"])
    session.ready("resume")
    assert wait_until(lambda: ready_sources(frames) == ["resume", "compact", "resume"])


def test_a_resume_ready_after_a_subscription_that_saw_the_first_is_reported(
        rig, launch, frames):
    """When the first load's ready came before the watch, the watch's resume ready is a
    later load's, and is reported."""
    adapter = launch(resume=OLD, session=_ReadySession(OLD))
    assert wait_until(lambda: ready_sources(frames) == ["resume"])
    adapter.fake.ready("resume")
    assert wait_until(lambda: ready_sources(frames) == ["resume", "resume"])


def test_a_first_load_startup_ready_is_dropped_and_a_later_resume_reported(
        rig, launch, frames, monkeypatch):
    """A thread resumed before its first turn: turns' ready for the first load is
    `startup`. It is that load's ready, dropped as its `resume` would be, so the next
    load's `resume` (a reconnect's) is reported."""
    owed_changes = []
    session = FakeSession(OLD)
    adapter = launch(start=False, resume=OLD, session=session)
    real = adapter.owed_session_changed
    monkeypatch.setattr(adapter, "owed_session_changed",
                        lambda source, sid: owed_changes.append((source, sid))
                        or real(source, sid))
    adapter.start()
    assert wait_until(lambda: ready_sources(frames) == ["resume"])
    session.ready("startup")                     # turns' ready for the first load
    assert wait_until(lambda: not adapter._first_resume_unseen)
    # A later reload before any turn: still no turn, nothing to report.
    session.ready("startup")
    # A turn runs, then a reconnect's load.
    session.start_turn()
    session.end_turn("answer")
    session.ready("resume")
    assert wait_until(lambda: ready_sources(frames) == ["resume", "resume"])
    assert owed_changes == [("resume", OLD), ("resume", OLD)]


def test_a_resumed_thread_with_no_turn_reads_unturned_until_its_first_turn_ends(
        rig, launch, frames):
    """turns' `startup` ready for the first load says the resumed thread has had no
    turn: `turned` stays false, so the cache can read the thread as fresh, until the
    launch's first turn ends."""
    session = FakeSession(OLD)
    adapter = launch(start=False, resume=OLD, session=session)
    adapter.start()
    assert wait_until(lambda: ready_sources(frames) == ["resume"])
    session.ready("startup")
    assert wait_until(lambda: adapter._own_turned is False)
    assert adapter.session_report(register=False)["turned"] is False
    assert rig.daemon.bindings[IDENTITY].turned is False
    session.start_turn()
    session.end_turn("answer")
    assert wait_until(lambda: adapter.session_report(register=False)["turned"])
    assert wait_until(lambda: rig.daemon.bindings[IDENTITY].turned is True)


def test_a_resumed_thread_with_turns_reads_turned_from_its_first_ready(rig, launch):
    session = FakeSession(OLD)
    adapter = launch(start=False, resume=OLD, session=session)
    adapter.start()
    assert "turned" not in adapter.session_report(register=False)
    assert rig.daemon.bindings[IDENTITY].turned is False
    session.ready("resume")
    assert wait_until(lambda: adapter.session_report(register=False).get("turned"))
    assert wait_until(lambda: rig.daemon.bindings[IDENTITY].turned is True)


@pytest.mark.parametrize("source, turned", [("startup", False), ("resume", True)])
def test_a_first_ready_raised_before_the_subscription_says_turned(rig, launch, frames,
                                                                 source, turned):
    """The first load's ready came before the watch: the subscription's facts carry it,
    and say whether the thread has had a turn."""
    adapter = launch(resume=OLD, session=_ReadySession(OLD, source=source))
    assert wait_until(lambda: ready_sources(frames) == ["resume"])
    assert adapter.session_report(register=False)["turned"] is turned
    assert wait_until(lambda: rig.daemon.bindings[IDENTITY].turned is turned)
    assert adapter._first_resume_unseen is False
    adapter.fake.ready("resume")
    assert wait_until(lambda: ready_sources(frames) == ["resume", "resume"])


def test_a_launch_not_told_to_resume_reports_a_startup(rig, launch, frames,
                                                       monkeypatch):
    owed_changes = []
    adapter = launch(start=False)
    monkeypatch.setattr(adapter, "owed_session_changed",
                        lambda source, sid: owed_changes.append((source, sid)))
    adapter.start()
    assert wait_until(lambda: ready_sources(frames) == ["startup"])
    assert owed_changes == [] and adapter.resume is None
    assert adapter.session_report(register=False)["turned"] is False


def test_a_host_that_ends_before_it_resumed_the_thread_ends_the_binding(
        rig, launch, caplog):
    """A first load that never resumed the thread: the host ends, the launch fails and
    the name is not left bound to the thread."""
    alive = [True]

    def find(pid, timeout):
        assert rig.daemon.bindings[IDENTITY].session_id == OLD
        alive[0] = False                         # the host failed its first load
        raise TimeoutError("not ready")

    adapter = launch(start=False, resume=OLD, alive=lambda: alive[0], find_step=0.01)
    adapter._find = find
    with caplog.at_level("WARNING", logger="comms.codex"):
        with pytest.raises(HostGone):
            adapter.start()
    assert f"ended before it resumed thread {OLD}" in caplog.text
    assert codex_threads.read(IDENTITY) is None, "no record of a thread never loaded"
    adapter.stop()
    assert wait_until(lambda: IDENTITY not in rig.daemon.bindings)


# --------------------------------------------------------------------------- headless

class WatchClock:
    """The exit watch's monotonic clock, moved by hand."""

    def __init__(self):
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


BRIEF = "summarise the open branches"


@pytest.fixture
def headless(launch, monkeypatch):
    """A headless launch of `planner@proj-a`: its exit rule, its brief, a hand-moved
    watch clock and no watch thread, so each test steps the watch with
    `headless_step()` and nothing steps it between (`loop=True` keeps the thread). What
    would end the host is recorded in `.ended`."""

    def build(*rule, start=True, loop=False, **kwargs):
        from moxi_comms.adapters import headless as headless_mod

        if not loop:
            monkeypatch.setattr(CodexAdapter, "_headless_loop", lambda self: None)
        clock = WatchClock()
        adapter = launch(start=False, brief=BRIEF, watch_clock=clock,
                         exit_rule=headless_mod.parse_exit(rule, harness="codex"),
                         headless_tick_s=3600.0, **kwargs)
        adapter.watch_time = clock
        adapter.ended = []
        adapter.on_headless_end = lambda cause, waiting, why: adapter.ended.append(
            (cause, waiting, why))
        if start:
            adapter.start()
        return adapter

    return build


def brief_turn_ends(adapter, outcome="answer", *, error=None):
    """The brief's turn ends `outcome`, and the adapter has seen it."""
    assert wait_until(lambda: adapter.exit_watch.turn_running)
    adapter.fake.end_turn(outcome, error=error)
    assert wait_until(lambda: adapter.exit_watch.brief_outcome == outcome)


def past_the_settle_window(adapter):
    from moxi_comms.adapters.headless import DONE_READ_AFTER_S

    adapter.watch_time.t += DONE_READ_AFTER_S


def test_a_headless_launch_hands_in_the_brief_first_and_mail_after_its_turn(
        rig, headless):
    assert rig.send(IDENTITY, "waited for the bind", "--new-name",
                    sender=dict(name="main", scope="proj-a"))[0] == 0
    adapter = headless()
    first = delivered(adapter.fake)[0]
    assert (first.text, first.ref, first.steer) == (BRIEF, "brief", False)
    assert (first.by, first.senders) == (None, ()), "the brief is not mail"
    send(rig, "while the brief runs")
    assert rig.send(IDENTITY, "an interrupt while the brief runs", "--interrupt",
                    sender=dict(name="main", scope="proj-a"))[0] == 0
    time.sleep(0.3)
    assert len(adapter.fake.delivered) == 1, "no mail goes in, steered or not, before " \
                                             "the brief's turn ends"
    brief_turn_ends(adapter)
    rows = delivered(adapter.fake, 2)
    assert rows[1].steer is False and "waited for the bind" in rows[1].text
    assert "while the brief runs" in rows[1].text
    assert (rows[1].by, rows[1].senders) == ("comms", ("main@proj-a",))


def test_the_claim_records_headless_and_the_rule(rig, headless):
    adapter = headless("idle=5m", "cold")
    record = wait_for_claim(adapter.claims.key)
    assert (record["claim"]["headless"], record["claim"]["exit"]) == (True,
                                                                     ["idle=5m", "cold"])
    assert headless_default_claim(headless)["exit"] == ["done"]


def headless_default_claim(headless):
    other = headless(name="writer", session=FakeSession("thread-2"))
    return wait_for_claim(other.claims.key)["claim"]


@pytest.mark.parametrize("answer", ["refuse", ("lose", "the endpoint went away")])
def test_a_brief_turns_refuses_or_loses_ends_the_session_at_once(rig, headless,
                                                                 answer):
    adapter = headless(start=False)
    adapter.fake.script = [answer]
    adapter.start()
    assert wait_until(lambda: adapter.exit_watch.brief_refused is not None)
    assert adapter.headless_step() == "brief-failed"
    (cause, _waiting, why), = adapter.ended
    assert cause == "brief-failed" and "the brief was not taken" in why
    assert adapter.fake.agents_calls == 0, "no turn ran, so nothing of its runs"


def test_the_watch_thread_steps_on_the_adapters_events(rig, headless):
    """With its own thread, a refused brief ends the session with no step by hand, and
    the thread ends with the adapter."""
    adapter = headless(start=False, loop=True)
    adapter.fake.script = ["refuse"]
    adapter.start()
    assert wait_until(lambda: adapter.ended)
    assert adapter.ended[0][0] == "brief-failed"


@pytest.mark.parametrize("outcome", ["error", "aborted", "refusal"])
def test_a_brief_turn_that_ends_otherwise_than_answer_fails_the_brief(rig, headless,
                                                                      outcome):
    adapter = headless()
    brief_turn_ends(adapter, outcome)
    assert adapter.headless_step() is None, "it waits for the session's busy work first"
    assert adapter.headless_step() == "brief-failed"
    assert adapter.fake.agents_calls == 1
    assert adapter.ended[0][0] == "brief-failed"
    assert adapter.ended[0][2] == f"the brief's turn ended {outcome}"


def test_a_brief_turn_error_keeps_the_harness_error(rig, headless):
    adapter = headless()
    recorded = []
    adapter._record_turn_result = lambda outcome, error=None, **facts: recorded.append(
        (outcome, error, facts))
    brief_turn_ends(adapter, "error", error="429 Too Many Requests")
    assert adapter.headless_step() is None
    assert adapter.headless_step() == "brief-failed"
    assert recorded[-1] == ("error", "429 Too Many Requests",
                            {"phase": "brief", "brief_completed": False})
    assert adapter.ended[0][2] == "429 Too Many Requests"


def test_a_later_turn_error_is_reported_after_the_completed_brief(rig, headless):
    adapter = headless()
    recorded = []
    adapter._record_turn_result = lambda outcome, error=None, **facts: recorded.append(
        (outcome, error, facts))
    brief_turn_ends(adapter)
    adapter.fake.start_turn()
    adapter.fake.end_turn("error", error="server_overloaded")
    assert wait_until(lambda: len(recorded) == 2)
    assert recorded == [
        ("answer", None, {"phase": "brief", "brief_completed": True}),
        ("error", "server_overloaded", {"phase": "later", "brief_completed": True}),
    ]


def test_the_first_turn_error_survives_a_later_answer(
        rig, headless, monkeypatch):
    found = modules.load("launcher", interface=4)
    assert found.ok, found.reason
    launcher = found.api

    request_id = "answer-error-answer"
    monkeypatch.setenv(launcher.REQUEST_ENV, request_id)
    result_path = launcher.turn_result_path(request_id)
    assert result_path is not None
    result_path.parent.mkdir(parents=True, exist_ok=True)
    adapter = headless()
    recorded = []
    record = adapter._record_turn_result

    def record_and_count(outcome, error=None, **facts):
        recorded.append((outcome, error, facts))
        record(outcome, error, **facts)

    monkeypatch.setattr(adapter, "_record_turn_result", record_and_count)
    brief_turn_ends(adapter)
    adapter.fake.start_turn()
    adapter.fake.end_turn("error", error="server_overloaded")
    assert wait_until(lambda: len(recorded) == 2)
    adapter.fake.start_turn()
    adapter.fake.end_turn("answer")
    assert wait_until(lambda: len(recorded) == 3)
    assert json.loads(result_path.read_text()) == {
        "brief_completed": True,
        "error": "server_overloaded",
        "outcome": "error",
        "turn": "later",
    }


def test_a_session_not_found_within_the_ready_bound_fails_the_brief(rig, headless):
    from moxi_comms.adapters.headless import HEADLESS_READY_WAIT_S

    adapter = headless(start=False, find_step=0.01,
                       alive=lambda: not adapter.ended)

    def find(pid, timeout):
        raise TimeoutError("not ready")

    adapter._find = find
    started = {}
    import threading
    runner = threading.Thread(target=lambda: started.setdefault(
        "raised", _raises(adapter.start)), daemon=True)
    runner.start()
    assert wait_until(lambda: adapter.exit_watch is not None)
    assert adapter.headless_step() is None
    adapter.watch_time.t += HEADLESS_READY_WAIT_S
    assert adapter.headless_step() == "brief-failed"
    assert adapter.ended[0][2] == f"not ready within {HEADLESS_READY_WAIT_S}s"
    runner.join(10)
    assert started["raised"] is HostGone, "the host's end ends the look"
    assert adapter.fake.delivered == [], "the brief was never handed in"


def test_a_brief_turns_takes_and_never_starts_fails_within_the_bound(rig, headless):
    from moxi_comms.adapters.headless import HEADLESS_READY_WAIT_S

    adapter = headless(start=False)
    adapter.fake.script = ["hang"]
    adapter.start()
    assert adapter.exit_watch.found and not adapter.exit_watch.turned
    assert adapter.headless_step() is None
    adapter.watch_time.t += HEADLESS_READY_WAIT_S
    assert adapter.headless_step() == "brief-failed"
    assert adapter.ended == [("brief-failed", 0, "the brief's turn did not start within "
                              f"{HEADLESS_READY_WAIT_S}s")]
    assert adapter.fake.agents_calls == 0, "no turn ran, so nothing waits on its work"


def _raises(fn):
    try:
        fn()
    except Exception as exc:                                  # noqa: BLE001
        return type(exc)
    return None


def test_done_reads_after_the_settle_window_with_a_look_then_the_agents_answer(
        rig, headless, monkeypatch):
    looks = []
    real = rig.daemon._on_look
    monkeypatch.setattr(rig.daemon, "_on_look", lambda b: looks.append(b.qualified)
                        or real(b))
    adapter = headless()
    brief_turn_ends(adapter)
    adapter.watch_time.t += 5
    assert adapter.headless_step() is None and looks == [], "no read inside the window"
    past_the_settle_window(adapter)
    assert adapter.headless_step() is None, "the busy work is read first"
    assert looks == [IDENTITY], "the look went on the binding's own connection"
    assert adapter.exit_watch.mail[1:] == (0, 0)
    assert adapter.headless_step() == "done"
    assert adapter.ended == [("done", 0, "")]


def test_done_waits_for_the_turn_mail_starts(rig, headless):
    adapter = headless()
    assert wait_until(lambda: adapter.exit_watch.turn_running)
    send(rig, "one more thing")
    adapter.fake.end_turn("answer")
    assert wait_until(lambda: len(adapter.fake.delivered) == 2)
    assert wait_until(lambda: adapter.exit_watch.turn_running), "the mail's turn runs"
    past_the_settle_window(adapter)
    assert adapter.headless_step() is None and adapter.headless_step() is None
    adapter.fake.end_turn("answer")
    assert wait_until(lambda: not adapter.exit_watch.turn_running)
    past_the_settle_window(adapter)
    adapter.headless_step()
    assert adapter.headless_step() == "done"


def test_with_no_agents_list_nothing_is_asked_and_nothing_waits(rig, headless):
    from fake_turns import CODEX

    adapter = headless(session=FakeSession(capabilities=CODEX - {"agents"}))
    brief_turn_ends(adapter)
    past_the_settle_window(adapter)
    assert adapter.headless_step() == "done"
    assert adapter.fake.agents_calls == 0


def test_an_automatic_cause_waits_while_the_session_lists_busy_work(rig, headless):
    adapter = headless()
    adapter.fake.busy = 2
    brief_turn_ends(adapter)
    past_the_settle_window(adapter)
    assert adapter.headless_step() is None
    adapter.watch_time.t += 5
    assert adapter.headless_step() is None
    adapter.fake.busy = None
    adapter.watch_time.t += 5
    assert adapter.headless_step() is None, "a list turns can't vouch for is busy"
    adapter.fake.busy = 0
    adapter.watch_time.t += 5
    assert adapter.headless_step() == "done"
    assert adapter.fake.agents_calls == 3


@pytest.mark.parametrize("kind, cause", [("cold", "cold"), ("unknown", "cache-unreadable")])
def test_cold_fires_on_the_daemons_read_of_the_name(rig, headless, kind, cause):
    from moxi_comms.adapters.headless import HEADLESS_READY_WAIT_S

    adapter = headless("cold")
    adapter._read_cache_kind = lambda: kind
    brief_turn_ends(adapter)
    first = adapter.headless_step()
    if kind == "unknown":
        assert first is None
        adapter.watch_time.t += HEADLESS_READY_WAIT_S
        adapter.headless_step()
    assert adapter.headless_step() == cause


def test_cold_reads_the_daemons_session_answer(rig, headless):
    """A warm read (the rig's clock) fires nothing; the read is the daemon's own."""
    adapter = headless("cold")
    brief_turn_ends(adapter)
    assert adapter._read_cache_kind() == "warm"
    assert adapter.headless_step() is None
    assert adapter.exit_watch.cache_kind == "warm"


def test_after_ends_the_session_mid_turn(rig, headless):
    adapter = headless("after=10m")
    assert wait_until(lambda: adapter.exit_watch.turn_running)
    adapter.watch_time.t += 600
    assert adapter.headless_step() == "after"
    assert adapter.fake.agents_calls == 0


def test_exit_session_through_the_claim_socket_ends_it_once(rig, headless):
    adapter = headless("after=10m")
    assert adapter.claims.end_answer() == {"ok": True, "ending": True}
    assert wait_until(lambda: adapter.ended)
    adapter.watch_time.t += 600
    assert adapter.headless_step() is None, "the first cause wins"
    assert [cause for cause, _, _ in adapter.ended] == ["exit-session"]


def test_a_launch_with_a_person_has_no_watch_and_refuses_end(rig, launch):
    adapter = launch()
    assert adapter.exit_watch is None and adapter.headless_step() is None
    assert adapter.claims.end_answer()["not_headless"] is True
    assert "headless" not in (wait_for_claim(adapter.claims.key)["claim"] or {})


def test_an_end_asked_before_the_bind_ends_the_session_once_the_watch_starts(
        rig, headless):
    """The claim socket answers `end` from before the bind: the cause is kept, and the
    session ends on it as the watch starts, since the name is held by then."""
    adapter = headless("after=10m", start=False)
    assert adapter.exit_watch is None
    assert adapter.end_headless("exit-session") is True
    assert adapter.ended == []
    adapter.start()
    assert [cause for cause, _, _ in adapter.ended] == ["exit-session"]
    assert adapter.ended_cause == "exit-session"
    assert adapter.end_headless("exit-session") is False, "it ends once"


# ----------------------------------------------------------- serve's end of a headless host

@pytest.fixture
def served(headless, caplog):
    """A headless adapter run by the wrapper's `serve` on a thread, over a stand-in host
    (a child process, `serve`'s handle a `moxi.proc.Handle` on it). `.ends()` reads the end lines
    logged so far."""
    import logging
    import os
    import subprocess
    import sys
    import threading

    from moxi_comms.adapters import codex_wrapper
    from moxi import proc as moxi_proc

    caplog.set_level(logging.INFO)
    hosts: list = []
    handles: list = []

    def build(*rule, find=None, **kwargs):
        host = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
        hosts.append(host)
        handle = moxi_proc.Handle.open(host.pid, moxi_proc.identity(host.pid))
        handles.append(handle)
        adapter = headless(*rule, start=False, **kwargs)
        if find is not None:
            adapter._find = find
        got: dict = {}
        runner = threading.Thread(target=lambda: got.setdefault(
            "code", codex_wrapper.serve(adapter, handle)), daemon=True)
        runner.start()
        adapter.host, adapter.runner, adapter.served = host, runner, got
        adapter.ends = lambda: [r.getMessage() for r in caplog.records
                                if r.getMessage().startswith("headless session ended")]
        return adapter

    yield build
    for host in hosts:
        if host.poll() is None:
            host.kill()
        host.wait()
    for handle in handles:
        handle.close()


@LAUNCHES
def test_a_host_that_ends_before_its_session_is_found_logs_host_ended(rig, served):
    def find(pid, timeout):
        raise TimeoutError("not ready")

    adapter = served(find=find, find_step=0.01)
    assert wait_until(lambda: adapter.exit_watch is not None)
    adapter.host.kill()
    adapter.runner.join(15)
    assert adapter.served == {"code": 0}
    assert adapter.ends() == ["headless session ended: host-ended; 0 row(s) left "
                              "waiting for the name"]


@LAUNCHES
def test_a_host_that_ends_on_its_own_logs_host_ended(rig, served):
    adapter = served()
    assert wait_until(lambda: adapter.exit_watch is not None and adapter.exit_watch.found)
    adapter.host.kill()
    adapter.runner.join(15)
    assert adapter.served == {"code": 0}
    assert adapter.ends() == ["headless session ended: host-ended; 0 row(s) left "
                              "waiting for the name"]


@LAUNCHES
def test_a_session_a_cause_ended_writes_no_second_end_line(rig, served):
    adapter = served("after=2h")
    assert wait_until(lambda: adapter.exit_watch is not None and adapter.exit_watch.found)
    adapter.claims.on_end()
    adapter.runner.join(15)
    assert adapter.served == {"code": 0}
    assert adapter.host.wait(PROC_WAIT_S) != 0, "the cause's SIGTERM ended the host"
    assert adapter.ends() == ["headless session ended: exit-session; 0 row(s) left "
                              "waiting for the name"]
