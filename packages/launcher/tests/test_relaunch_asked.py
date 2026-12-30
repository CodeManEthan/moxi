"""A self relaunch run while turns gives its session the person's standing ask: the
two signs of a person (a client's activity at the pane, a turn no delivery opened within
the window) hold it no more, and every other hold stays, at the wait and at the exit
dialog; an ask that ended in between counts no more; and `--status` says a run is asked
for by the person. Each case runs with the ask and without it, against the fakes of
`test_relaunch_job`."""

from __future__ import annotations

import time
from types import SimpleNamespace

import pytest

from moxi_launcher import job, oldcode, relaunch, store
from test_relaunch_job import (SID, DrawingSlots, FakeSession, FakeSlots, Result, TalkedTo,
                               after_turn, arm, asked_in, facts, go, open_turn, waits)
from test_relaunch_job import checks, conn  # noqa: F401  (the fixtures, used by name)

pytestmark = pytest.mark.touches("packages/launcher/src/moxi_launcher/job.py",
                                 "packages/launcher/src/moxi_launcher/quiet.py")

#: When the person typed `/relaunch`, in epoch seconds.
ASKED_AT = 1_798_544_198.168


@pytest.fixture(autouse=True)
def turns_offers_the_ask(monkeypatch):
    """The turns read is one that offers the ask, unless a test says otherwise."""
    monkeypatch.setattr(job, "_ask_offered", lambda: True)


class Asked(TalkedTo):
    """A session that gives `ask(facts)` as its standing ask (None: no ask), whose
    `session` answer carries `code`, and whose agent read fails when `agents_fail`. With
    `then`, its facts become `then` once they were read `reads` times."""

    def __init__(self, now, *, ask=lambda now: ASKED_AT, code=None, agents_fail=False,
                 then=None, reads=0, **kw):
        super().__init__(now, **kw)
        self.ask, self.code, self.agents_fail = ask, code, agents_fail
        self.then, self.reads = then, reads
        self.asks = []

    def facts(self):
        if self.then is not None:
            if self.reads <= 0:
                self.now, self.then = self.then, None
            self.reads -= 1
        return super().facts()

    def relaunch_ask(self, session_id):
        self.asks.append(session_id)
        return self.ask(self.now)

    def refresh(self):
        return {} if self.code is None else {"code": self.code}

    def agents(self):
        if self.agents_fail:
            raise RuntimeError("the agent list could not be read")
        return super().agents()


def no_ask(now):
    return None


def pane(*, copy_mode=False, client_at=None):
    return SimpleNamespace(pane_id="%9", pane_in_mode=copy_mode, client_activity=client_at,
                           pane_activity=None)


def kinds(conn, run, *wanted):
    return [(e.kind, e.detail) for e in store.run_events(conn, run.run_id)
            if e.kind in wanted]


# -- the two signs of a person --------------------------------------------------------------


@pytest.mark.parametrize("asked", [True, False], ids=["asked", "not-asked"])
def test_a_client_at_the_pane_holds_only_a_run_not_asked_for(conn, asked):
    session = Asked(after_turn(4, ended_at=time.time() - 600),
                    ask=(lambda now: ASKED_AT) if asked else no_ask)
    slots_api = FakeSlots(ended=True, pane=pane(client_at=time.time() + 3600))
    run = arm(conn)
    got = go(conn, run, session=session, slots_api=slots_api,
             settings={"relaunch.wait_s": 1})
    if asked:
        assert got.outcome == "relaunched" and session.commands == [("exit", 4)]
        assert kinds(conn, run, relaunch.ASKED) == [(relaunch.ASKED, {"asked_at": ASKED_AT})]
        assert session.asks and set(session.asks) == {SID}
    else:
        assert got.outcome == "expired" and got.run.word == "person"
        assert "a client was active" in got.run.detail
        assert session.commands == [] and kinds(conn, run, relaunch.ASKED) == []


@pytest.mark.parametrize("asked", [True, False], ids=["asked", "not-asked"])
def test_a_persons_recent_turn_holds_only_a_run_not_asked_for(conn, asked):
    # The person's own turn ended a moment ago; the agent armed in it.
    session = Asked(after_turn(4), ask=(lambda now: ASKED_AT) if asked else no_ask)
    run = arm(conn)
    asked_in(conn, run, no_delivery=True)
    got = go(conn, run, session=session, settings={"relaunch.wait_s": 1})
    if asked:
        assert got.outcome == "relaunched" and session.commands == [("exit", 4)]
    else:
        assert got.outcome == "expired" and got.run.word == "person"
        assert "a turn no delivery opened ended" in got.run.detail


def test_an_old_sessions_longer_window_holds_no_run_asked_for(conn):
    # Old code holds a person three minutes; the client was active two minutes ago, which
    # holds a run not asked for (`test_relaunch_old_code`).
    code = {"state": oldcode.OLD, "packages": ["moxi-turns"], "since": "2026-12-29"}
    session = Asked(after_turn(4, ended_at=time.time() - 150), code=code)
    slots_api = FakeSlots(ended=True, pane=pane(client_at=time.time() - 130))
    run = arm(conn)
    asked_in(conn, run, no_delivery=True)
    got = go(conn, run, session=session, slots_api=slots_api,
             settings={"relaunch.wait_s": 1, "relaunch.person_s": 120})
    assert oldcode.OLD_CODE in got.events
    assert got.outcome == "relaunched" and session.commands == [("exit", 4)]


# -- every other hold stays -------------------------------------------------------------


def _turn():
    return {"now": open_turn(4, by=object())}


def _subagents():
    entry = SimpleNamespace(id="a1", kind="subagent", state="running", final=False,
                            description="build", last_write_at=None, is_fork=False)
    return {"entries": [entry]}


def _draft():
    return {"now": facts(draft=True, session_id=SID)}


def _unreadable():
    return {"agents_fail": True}


def _unsettled():
    return {"code": {"state": oldcode.UNKNOWN, "why": oldcode.UNSETTLED_WHYS[0]}}


HOLDS = {
    "turn": _turn,
    "subagents": _subagents,
    "draft": _draft,
    "unreadable": _unreadable,
    oldcode.CODE_UNSETTLED: _unsettled,
}


@pytest.mark.parametrize("asked", [True, False], ids=["asked", "not-asked"])
@pytest.mark.parametrize("word", list(HOLDS))
def test_every_other_hold_still_holds_a_run_asked_for(conn, word, asked):
    made = HOLDS[word]()
    now = made.pop("now", after_turn(4, ended_at=time.time() - 600))
    session = Asked(now, ask=(lambda now: ASKED_AT) if asked else no_ask, **made)
    run = arm(conn)
    got = go(conn, run, session=session, settings={"relaunch.wait_s": 1})
    assert got.outcome == "expired" and got.run.word == word
    assert session.commands == []
    assert bool(kinds(conn, run, relaunch.ASKED)) is asked


@pytest.mark.parametrize("asked", [True, False], ids=["asked", "not-asked"])
def test_copy_mode_still_holds_a_run_asked_for(conn, asked):
    session = Asked(after_turn(4, ended_at=time.time() - 600),
                    ask=(lambda now: ASKED_AT) if asked else no_ask)
    slots_api = FakeSlots(ended=True, pane=pane(copy_mode=True))
    got = go(conn, arm(conn), session=session, slots_api=slots_api,
             settings={"relaunch.wait_s": 1})
    assert got.outcome == "expired" and got.run.word == "person"
    assert got.run.detail == "the pane is in copy mode" and session.commands == []


@pytest.mark.parametrize("asked", [True, False], ids=["asked", "not-asked"])
def test_turns_pace_still_holds_a_run_asked_for(conn, monkeypatch, asked):
    monkeypatch.setattr(job, "POLL_S", 0.01)
    session = Asked(after_turn(4, ended_at=time.time() - 600),
                    ask=(lambda now: ASKED_AT) if asked else no_ask,
                    exits=[Result("refused", "rate"), Result("ran")])
    got = go(conn, arm(conn), session=session, settings={"relaunch.wait_s": 1})
    assert got.outcome == "expired" and got.run.word == "rate"
    assert session.commands == [("exit", 4)]


# -- the ask read at each read -----------------------------------------------------------


def test_an_ask_that_ended_while_the_run_waited_counts_no_more(conn, monkeypatch):
    monkeypatch.setattr(job, "POLL_S", 0.01)
    # A draft holds while the ask stands; the person sends it, which ends the ask, and is
    # still at the pane.
    session = Asked(facts(draft=True, session_id=SID),
                    then=after_turn(4, ended_at=time.time() - 600), reads=3,
                    ask=lambda now: ASKED_AT if now.draft else None)
    slots_api = FakeSlots(ended=True, pane=pane(client_at=time.time() + 3600))
    run = arm(conn)
    got = go(conn, run, session=session, slots_api=slots_api,
             settings={"relaunch.wait_s": 1})
    assert got.outcome == "expired" and got.run.word == "person"
    assert waits(conn, run) == ["draft", "person"]
    assert kinds(conn, run, relaunch.ASKED, relaunch.ASK_ENDED) == [
        (relaunch.ASKED, {"asked_at": ASKED_AT}), (relaunch.ASK_ENDED, {"asked_at": ASKED_AT})]


def test_an_ask_made_while_the_run_held_for_a_person_lets_it_go(conn, monkeypatch):
    monkeypatch.setattr(job, "POLL_S", 0.01)
    asks = iter([None, None])
    session = Asked(after_turn(4, ended_at=time.time() - 600),
                    ask=lambda now: next(asks, ASKED_AT))
    slots_api = FakeSlots(ended=True, pane=pane(client_at=time.time() + 3600))
    run = arm(conn)
    got = go(conn, run, session=session, slots_api=slots_api,
             settings={"relaunch.wait_s": 30})
    assert got.outcome == "relaunched" and waits(conn, run) == ["person"]
    assert kinds(conn, run, relaunch.ASKED) == [(relaunch.ASKED, {"asked_at": ASKED_AT})]


@pytest.mark.parametrize("why", ["older-turns", "no-read", "read-fails", "not-a-time"])
def test_an_ask_turns_cannot_give_is_no_ask(conn, monkeypatch, why):
    def failing(now):
        raise RuntimeError("the endpoint is gone")

    ask = {"read-fails": failing, "not-a-time": lambda now: "soon"}.get(
        why, lambda now: ASKED_AT)
    session = Asked(after_turn(4, ended_at=time.time() - 600), ask=ask)
    if why == "older-turns":
        monkeypatch.setattr(job, "_ask_offered", lambda: False)
    if why == "no-read":
        session = FakeSession(facts_seq=[after_turn(4, ended_at=time.time() - 600)])
    slots_api = FakeSlots(ended=True, pane=pane(client_at=time.time() + 3600))
    run = arm(conn)
    got = go(conn, run, session=session, slots_api=slots_api,
             settings={"relaunch.wait_s": 1})
    assert got.outcome == "expired" and got.run.word == "person"
    assert kinds(conn, run, relaunch.ASKED) == []


def test_a_directors_run_reads_no_ask(conn):
    session = Asked(after_turn(4, ended_at=time.time() - 600))
    got = go(conn, arm(conn, mode="director", director_handoff="/work/h.md"),
             session=session)
    assert got.outcome == "relaunched" and session.asks == []


def test_the_ask_is_offered_by_turns_at_its_interface(monkeypatch):
    monkeypatch.undo()
    seen = []

    def load(name, *, interface=None):
        seen.append((name, interface))
        return SimpleNamespace(ok=False)

    monkeypatch.delenv("MOXI_LAUNCHER_TURNS", raising=False)
    monkeypatch.setattr("moxi.modules.load", load)
    assert job.person_ask(Asked(after_turn(4)), SID) is None
    assert seen == [("turns", job.ASK_INTERFACE)]


# -- the exit dialog ----------------------------------------------------------------------


def client_pane():
    return pane(client_at=time.time() + 3600)


@pytest.mark.parametrize("asked", [True, False], ids=["asked", "not-asked"])
def test_a_client_at_the_dialog_holds_only_a_run_not_asked_for(conn, asked):
    session = Asked(after_turn(4, ended_at=time.time() - 600),
                    ask=(lambda now: ASKED_AT) if asked else no_ask)
    slots_api = DrawingSlots(then=client_pane())
    got = go(conn, arm(conn), session=session, slots_api=slots_api)
    if asked:
        assert got.outcome == "relaunched" and ("answer", "3", 0) in slots_api.calls
    else:
        assert got.outcome == "exit-pending" and got.run.word == "person"
        assert "answer" not in slots_api.names()


@pytest.mark.parametrize("asked", [True, False], ids=["asked", "not-asked"])
def test_copy_mode_at_the_dialog_still_holds_a_run_asked_for(conn, asked):
    session = Asked(after_turn(4, ended_at=time.time() - 600),
                    ask=(lambda now: ASKED_AT) if asked else no_ask)
    slots_api = DrawingSlots(then=pane(copy_mode=True))
    got = go(conn, arm(conn), session=session, slots_api=slots_api)
    assert got.outcome == "exit-pending" and got.run.word == "person"
    assert "copy mode" in got.run.detail and "answer" not in slots_api.names()


@pytest.mark.parametrize("asked", [True, False], ids=["asked", "not-asked"])
def test_a_new_turn_at_the_dialog_still_holds_a_run_asked_for(conn, asked):
    session = Asked(after_turn(4, ended_at=time.time() - 600),
                    ask=(lambda now: ASKED_AT) if asked else no_ask)
    slots_api = DrawingSlots()
    # A turn came while the dialog drew itself.
    slots_api.draw = lambda: setattr(session, "now", after_turn(5))
    got = go(conn, arm(conn), session=session, slots_api=slots_api)
    assert got.outcome == "exit-pending" and got.run.word == "turn"
    assert "answer" not in slots_api.names()


def test_an_ask_that_ended_before_the_dialog_counts_no_more(conn):
    # The wait read the ask; the person then sent a line of their own, which ended it,
    # and is at the pane when the dialog is up.
    asks = iter([ASKED_AT])
    session = Asked(after_turn(4, ended_at=time.time() - 600),
                    ask=lambda now: next(asks, None))
    slots_api = DrawingSlots(then=client_pane())
    run = arm(conn)
    got = go(conn, run, session=session, slots_api=slots_api)
    assert got.outcome == "exit-pending" and got.run.word == "person"
    assert "a client was active" in got.run.detail
    assert "answer" not in slots_api.names()
    assert [kind for kind, _ in kinds(conn, run, relaunch.ASKED, relaunch.ASK_ENDED)] == [
        relaunch.ASKED, relaunch.ASK_ENDED]


# -- --status -----------------------------------------------------------------------------


def status_of(conn, run, *events):
    store.add_run_event(conn, run.run_id, "wait",
                        {"word": "draft", "detail": "a draft is in the prompt box"})
    for kind, detail in events:
        store.add_run_event(conn, run.run_id, kind, detail)
    return relaunch.status(run.run_id, conn=conn, slots_api=FakeSlots())


def test_status_says_a_run_is_asked_for_by_the_person(conn):
    run = arm(conn)
    result = status_of(conn, run, (relaunch.ASKED, {"asked_at": ASKED_AT}))
    [waiting] = [line for line in result.lines if line.startswith("waiting on:")]
    assert waiting.startswith("waiting on: draft: a draft is in the prompt box (since ")
    assert "; asked for by the person at " in waiting
    assert result.data["asked_at"] == ASKED_AT


def test_status_says_nothing_of_an_ask_that_ended(conn):
    run = arm(conn)
    result = status_of(conn, run, (relaunch.ASKED, {"asked_at": ASKED_AT}),
                       (relaunch.ASK_ENDED, {"asked_at": ASKED_AT}))
    assert not any("asked for by the person" in line for line in result.lines)
    assert result.data["asked_at"] is None


def test_status_says_nothing_of_an_ask_once_the_run_ended(conn):
    run = arm(conn)
    store.add_run_event(conn, run.run_id, relaunch.ASKED, {"asked_at": ASKED_AT})
    store.end_run(conn, run.run_id, "relaunched", word="relaunched")
    result = relaunch.status(run.run_id, conn=conn, slots_api=FakeSlots())
    assert not any("asked for by the person" in line for line in result.lines)
    assert result.data["asked_at"] is None


def test_status_of_a_run_asked_for_past_its_wait_says_so_on_a_line(conn):
    run = arm(conn)
    store.add_run_event(conn, run.run_id, relaunch.ASKED, {"asked_at": ASKED_AT})
    result = relaunch.status(run.run_id, conn=conn, slots_api=FakeSlots())
    assert any(line.startswith("asked for by the person at ") for line in result.lines)
