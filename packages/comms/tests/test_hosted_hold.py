"""The limit hold in a hosted session: while its model fails, mail waits.

A hosted session (each of the Codex, OpenCode and ACP adapters, over
`fake_turns.FakeSession`, on the ordinary daemon rig) arms the hold by the second turn in a row that took mail and ended `error`,
with no turn that ended `answer` between them, and at once by an end marked synthetic.
While it stands nothing is handed in, mail sent to steer included; it ends when any turn
ends `answer`, or when its deadline passes, and then one digest goes in.

The hold's deadline is read on the adapter's `watch_clock`, which each test moves by
hand: no test waits on time. The daemon's own back-off for a mail handed back unhandled
is set to nothing, so each release point hands the waiting rows at once, the worst case.
"""

from __future__ import annotations

import itertools
import time

import pytest

from conftest import LIVE_S, clock_reads_warm, cursor_of, wait_until
from moxi_comms import codex_threads
from moxi_comms import daemon as daemon_mod
from moxi_comms.adapters import limit_hold
from moxi_comms.adapters.acp import AcpAdapter, AcpAgent
from moxi_comms.adapters.codex import CodexAdapter
from moxi_comms.adapters.codex_roster import CodexAgent

from fake_turns import CODEX, FakeSession, fake_find
from opencode_host_kit import hosted_adapter

IDENTITY = "planner@proj-a"
DIRECTOR = "lead@proj-a"
#: How long a test looks for a hand-in that must not come, in seconds.
QUIET_S = 0.4
#: How long a step of the hour's run looks for the hand-in a deadline lets go.
STEP_LOOK_S = 0.3


@pytest.fixture(autouse=True)
def _warm_and_no_backoff(monkeypatch):
    """Past the cold-cache gate, and with no daemon back-off on an unhandled hand."""
    clock_reads_warm(monkeypatch, "codex", "opencode", "muse")
    monkeypatch.setattr(daemon_mod, "UNHANDLED_BACKOFF_START_S", 0.0)


@pytest.fixture
def told(monkeypatch):
    """Each notice the hold tells, as `teller.tell`'s arguments."""
    seen: list = []
    monkeypatch.setattr(limit_hold.teller, "tell",
                        lambda *a, **kw: seen.append((a, kw)) or None)
    return seen


class Launch:
    """One Codex adapter over a fake session, with the hold's clock in hand."""

    def __init__(self, adapter, session, clock):
        self.adapter = adapter
        self.session = session
        self._clock = clock

    def advance(self, seconds_s: float) -> None:
        self._clock[0] += seconds_s
        self.adapter._wake.set()

    def handed(self) -> int:
        return len(self.session.delivered)

    def texts(self) -> list:
        return [h.text for h in self.session.delivered]

    def ends(self, outcome="error", **kw) -> None:
        """The running turn ends `outcome`, once a turn runs."""
        assert wait_until(lambda: self.session.open_turn is not None), "no turn runs"
        ended = self.session.end_turn(outcome, **kw)
        assert wait_until(lambda: self.adapter.active_turn_id != ended)

    def quiet(self, count: int) -> bool:
        """No hand-in beyond `count` within `QUIET_S`."""
        time.sleep(QUIET_S)
        return self.handed() == count


def _codex(rig, tmp_path, directors, **kw):
    agent = CodexAgent(qualified=IDENTITY, name="planner", scope="proj-a",
                       cwd=str(tmp_path), thread_file=codex_threads.path(IDENTITY),
                       directors=list(directors))
    session = FakeSession()
    return CodexAdapter(agent, find=fake_find(session), harness_pid=4242,
                        clock=rig.clock, **kw), session


def _opencode(rig, tmp_path, directors, **kw):
    adapter, session = hosted_adapter(rig, tmp_path, qualified=IDENTITY, **kw)
    adapter.agent.directors = list(directors)
    return adapter, session


def _acp(rig, tmp_path, directors, **kw):
    agent = AcpAgent(qualified=IDENTITY, name="planner", scope="proj-a",
                     cwd=str(tmp_path), harness="muse", directors=list(directors))
    session = FakeSession("acp-ses-1", capabilities=CODEX)
    session.harness = "muse"
    return AcpAdapter(agent, find=fake_find(session), harness_pid=4242,
                      clock=rig.clock, **kw), session


#: Each hosted adapter: its body is the one `HostedAdapter`, so each holds the same way.
PORTS = {"acp": _acp, "codex": _codex, "opencode": _opencode}


@pytest.fixture(params=list(PORTS))
def launch(rig, tmp_path, request):
    made: list = []

    def build(*, directors=(DIRECTOR,), autoreconnect=False, backoff=None):
        clock = [1000.0]
        adapter, session = PORTS[request.param](
            rig, tmp_path, directors, autoreconnect=autoreconnect, backoff=backoff,
            watch_clock=lambda: clock[0], exit_hook=lambda: None)
        made.append((adapter, session))
        adapter.start()
        return Launch(adapter, session, clock)

    yield build
    for adapter, session in made:
        adapter.stop()
        session.gone("the test ended")


def send(rig, text, *flags):
    code, out = rig.send(IDENTITY, text, *flags, sender=dict(name="main", scope="proj-a"))
    assert code == 0, out


def queued(launch_obj, count: int) -> bool:
    return wait_until(lambda: len(launch_obj.adapter.queue) >= count)


def two_mails_fail(rig, launch_obj) -> None:
    """Two mails, each handed and its turn ended `error`: the second arms the hold."""
    send(rig, "first mail")
    assert wait_until(lambda: launch_obj.handed() == 1)
    send(rig, "second mail")
    assert queued(launch_obj, 1)
    launch_obj.ends("error", error="the model refused the request")
    assert wait_until(lambda: launch_obj.handed() == 2)
    launch_obj.ends("error", error="the model refused the request")


def test_two_mails_and_a_model_that_fails_for_an_hour_hand_in_at_most_eight_times(
        rig, launch, told):
    """Without the hold the two mails take turns at every turn's end; with it, the
    steps of 60 s doubling let at most eight hand-ins through in the hour, and the
    directors are told once."""
    run = launch()
    two_mails_fail(rig, run)
    for _ in range(60):
        if run.session.open_turn is not None:
            run.ends("error", error="the model refused the request")
        run.advance(60)
        wait_until(lambda: run.session.open_turn is not None, STEP_LOOK_S)
    assert run.handed() <= 8, run.handed()
    assert run.adapter.limit_hold or run.session.open_turn is not None
    assert all(h.steer is False for h in run.session.delivered)
    assert wait_until(lambda: len(told) == 1), told
    assert len(told) == 1, told
    (args, _kw) = told[0]
    assert args[3] == (DIRECTOR,), args
    assert "first mail" not in args[4] and "second mail" not in args[4], \
        "the notice carries no message's text"


def test_one_failure_holds_nothing_and_the_mail_comes_again(rig, launch):
    """One turn that took mail and ended `error` arms nothing: the mail is handed back
    and goes in again at the next release point, as before (this test passes without
    the hold too)."""
    run = launch()
    send(rig, "fails once")
    assert wait_until(lambda: run.handed() == 1)
    run.ends("error", error="boom")
    run.session.start_turn()                 # the person's turn: a release point
    run.ends("answer")
    assert wait_until(lambda: run.handed() == 2), "handed again at the next turn's end"
    assert "fails once" in run.texts()[1]
    run.ends("answer")
    assert wait_until(lambda: cursor_of(IDENTITY) is not None)


def test_a_turn_the_person_typed_ends_the_hold(rig, launch, told):
    run = launch()
    two_mails_fail(rig, run)
    assert run.quiet(2), "the second failure holds the mail"
    assert run.adapter.limit_hold
    run.session.start_turn()
    assert wait_until(lambda: run.adapter.turn_open)
    run.ends("answer")
    assert wait_until(lambda: not run.adapter.limit_hold)
    assert wait_until(lambda: run.handed() == 3), "the answered turn releases the mail"
    run.ends("answer")
    if run.handed() < 4 and not ("first mail" in run.texts()[2]
                                 and "second mail" in run.texts()[2]):
        assert wait_until(lambda: run.handed() == 4), "and the other mail after it"
    after = "".join(run.texts()[2:])
    assert "first mail" in after and "second mail" in after


def test_a_stated_reset_in_the_future_is_the_deadline(rig, launch, told):
    run = launch()
    send(rig, "until the reset")
    assert wait_until(lambda: run.handed() == 1)
    run.ends("error", error="usage limit", synthetic=True, error_kind="rate_limit",
             resets_at=time.time() + 3600)
    assert run.adapter.limit_hold
    run.advance(1800)
    assert run.quiet(1), "nothing goes in before the reset"
    run.advance(1801)
    assert wait_until(lambda: run.handed() == 2), "one digest after the reset"
    assert run.quiet(2)


def test_a_stated_reset_in_the_past_takes_the_first_step(rig, launch, told):
    run = launch()
    send(rig, "past reset")
    assert wait_until(lambda: run.handed() == 1)
    run.ends("error", error="usage limit", synthetic=True, error_kind="rate_limit",
             resets_at=time.time() - 30)
    assert run.adapter.limit_hold
    run.advance(limit_hold.FIRST_S - 1)
    assert run.quiet(1), "the step has not passed"
    run.advance(2)
    assert wait_until(lambda: run.handed() == 2), "one digest after the step"


def test_esc_twice_holds_nothing(rig, launch):
    """Two mails, each turn ended by Esc (`aborted`): each end hands the other mail in,
    as before."""
    run = launch()
    send(rig, "first mail")
    assert wait_until(lambda: run.handed() == 1)
    send(rig, "second mail")
    assert queued(run, 1)
    run.ends("aborted")
    assert wait_until(lambda: run.handed() == 2)
    run.ends("aborted")
    assert wait_until(lambda: run.handed() == 3), "an aborted turn arms nothing"
    assert not run.adapter.limit_hold


def test_an_end_marked_synthetic_holds_at_once(rig, launch, told):
    run = launch()
    send(rig, "synthetic once")
    assert wait_until(lambda: run.handed() == 1)
    run.ends("error", error="overloaded", synthetic=True, error_kind="overloaded")
    assert run.adapter.limit_hold
    assert run.quiet(1), "the one synthetic end holds the mail"
    assert wait_until(lambda: len(told) == 1)
    run.advance(limit_hold.FIRST_S)
    assert wait_until(lambda: run.handed() == 2), "one digest after the step"
    run.ends("error", error="overloaded", synthetic=True, error_kind="overloaded")
    run.advance(limit_hold.FIRST_S)
    assert run.quiet(2), "a further error takes the next step"
    run.advance(limit_hold.FIRST_S)
    assert wait_until(lambda: run.handed() == 3)
    assert len(told) == 1, "one notice an episode"


def test_mail_sent_to_steer_waits_while_the_hold_stands(rig, launch, told):
    run = launch()
    two_mails_fail(rig, run)
    assert run.adapter.limit_hold
    run.session.start_turn()
    assert wait_until(lambda: run.adapter.turn_open)
    send(rig, "steer me", "--interrupt")
    assert wait_until(lambda: any(p.get("interrupt") for p in run.adapter.queue))
    assert run.quiet(2), "nothing is steered into the person's turn under the hold"
    run.ends("answer")
    assert wait_until(lambda: run.handed() == 3), "the answered turn releases it"
    assert "steer me" in run.texts()[2]


def test_only_mail_turns_count_and_an_answer_breaks_the_row(rig, launch, told):
    """A turn that ended `answer`, whoever began it, clears the count; a turn that took
    no mail and ended `error` neither counts nor clears it. Each turn's end is the
    release point that hands the mail in again."""
    run = launch()
    send(rig, "counted")
    assert wait_until(lambda: run.handed() == 1)
    run.ends("error", error="boom")          # one
    run.session.start_turn()
    run.ends("answer")                       # the person's answer breaks the row
    assert wait_until(lambda: run.handed() == 2)
    run.ends("error", error="boom")          # one again
    assert not run.adapter.limit_hold
    run.session.start_turn()
    run.ends("error", error="boom")          # no mail: still one
    assert wait_until(lambda: run.handed() == 3)
    assert not run.adapter.limit_hold
    run.ends("error", error="boom")          # two in a row: held
    assert run.adapter.limit_hold
    assert run.quiet(3)


def test_a_mail_held_across_a_daemon_restart_still_waits(rig, launch, told):
    """The daemon stops and starts while the hold stands: the new binding hands the
    rows again, they wait under the hold, and the deadline lets them in once."""
    run = launch(autoreconnect=True, backoff=itertools.repeat(0.05))
    two_mails_fail(rig, run)
    assert run.adapter.limit_hold
    rig.daemon.stop()
    rig.daemon = daemon_mod.Daemon(rig.record, clock=rig.clock,
                                   start_trim_thread=False).start()
    assert wait_until(lambda: IDENTITY in rig.daemon.bindings
                      and not run.adapter.offline and not run.adapter.replaying, LIVE_S)
    assert queued(run, 2), run.adapter.queue
    assert run.quiet(2), "nothing goes in under the hold after the restart"
    with rig.daemon._lock:
        rows = set(rig.daemon.queue.get(IDENTITY, {}))
    assert len(rows) == 2, rows
    run.advance(limit_hold.FIRST_S)
    assert wait_until(lambda: run.handed() == 3), "the deadline lets one digest in"
    assert "first mail" in run.texts()[2] and "second mail" in run.texts()[2]


def synthetic_end_with_no_mail(launch_obj, rig) -> None:
    """The person's own turn ends synthetic while a mail waits: the hold stands with
    no turn that took mail counted."""
    launch_obj.session.start_turn()
    assert wait_until(lambda: launch_obj.adapter.turn_open)
    send(rig, "waits behind the person")
    assert queued(launch_obj, 1)
    launch_obj.ends("error", error="overloaded", synthetic=True, error_kind="overloaded")
    assert launch_obj.adapter.limit_hold
    assert launch_obj.quiet(0), "the synthetic end holds the mail"


def test_an_error_after_a_synthetic_hold_takes_the_next_step(rig, launch, told):
    """A hold armed by a synthetic end on a turn that took no mail opens the episode:
    the deadline's one digest ends `error`, and that one ordinary error holds again, at
    the next step, with no second notice."""
    run = launch()
    synthetic_end_with_no_mail(run, rig)
    run.advance(limit_hold.FIRST_S)
    assert wait_until(lambda: run.handed() == 1), "one digest after the step"
    run.ends("error", error="the model refused the request")
    assert run.adapter.limit_hold, "the open episode holds again"
    run.advance(limit_hold.FIRST_S)
    assert run.quiet(1), "the next step is twice the first"
    run.advance(limit_hold.FIRST_S)
    assert wait_until(lambda: run.handed() == 2), "one digest after the next step"
    assert len(told) == 1, "one notice an episode"


def test_an_answer_after_a_synthetic_hold_closes_the_episode(rig, launch, told):
    """The deadline's digest ends `answer`: the episode ends, and one single error after
    it holds nothing."""
    run = launch()
    synthetic_end_with_no_mail(run, rig)
    run.advance(limit_hold.FIRST_S)
    assert wait_until(lambda: run.handed() == 1)
    run.ends("answer")
    assert not run.adapter.limit_hold
    assert run.adapter._hold.started is None, "the episode is closed"
    send(rig, "fails once")
    assert wait_until(lambda: run.handed() == 2)
    run.ends("error", error="boom")
    assert not run.adapter.limit_hold, "one error after the answer holds nothing"
    run.session.start_turn()                 # the person's turn: a release point
    run.ends("answer")
    assert wait_until(lambda: run.handed() == 3), "handed again at the next turn's end"
    assert "fails once" in run.texts()[2]
    run.ends("answer")
