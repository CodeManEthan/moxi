"""comms' Claude adapter process as a turns caller.

The adapter runs a `ClaudeShim` on the rig's daemon and reaches a stand-in endpoint that
speaks turns' socket protocol (`turns_endpoint.FakeEndpoint`) through the real
`moxi_turns` library. The endpoint plays the session: its turns, its SessionStarts, its
Stops, and its going away.

What is held here:
- before the endpoint is found the adapter holds mail and the daemon reports the bound
  name as having no endpoint, which a send reports as `waiting`;
- the first look takes the stop handler and the watch, learns the session's id and
  `turned` from the watch's facts, and is a release point;
- plain mail goes one digest at a time, at turn boundaries only, named by its digest id
  as its `ref`, and settles from the turn that names that ref: `answer` handled;
  `aborted`, `error`, `refusal` unhandled;
- every hand-in carries `by="comms"` and the digest's senders, each once, the
  fallback `deliver` of a refused steer included;
- mail sent to steer goes into a running turn by `steer`, marked `[steered]`; a steer
  refused `idle` falls back to one `deliver` with the same ref; a session without
  `steer` takes it at the boundary;
- each outcome of a hand-in, row by row: refused, gone, never written, unknown (resolved
  on the same connection or a new one, or never), lost;
- `Lost` that is untied keeps the endpoint; any other `Lost`, or the endpoint's end,
  drops it, tells the daemon, and the adapter looks again;
- the stop handler's answer at a Stop is the shim's reply check;
- a turn's end, heard from its digests' waits and from the watch in any order, is one
  release point, and each digest of the turn settles once.
"""

from __future__ import annotations

import itertools
import os
import subprocess
import sys
import threading
import time

import pytest
from conftest import clock_reads_warm, cursor_of, frame_kinds, store_rows, wait_until
from turns_endpoint import (CLAUDE, FakeEndpoint, drop, gone, hold, late, lose, refuse,
                            refuse_later)

import moxi_turns
from moxi_comms import api, owed, paths
from moxi_comms import daemon as daemon_mod
from moxi_comms.adapters import claude_adapter
from moxi_comms.adapters.claude_adapter import ClaudeAdapter
from moxi_comms.client import DaemonOffline
from moxi_dev.testing import PROC_WAIT_S
from fake_turns import FakeSession


PLANNER = dict(name="planner", scope="proj-a")
REVIEWER = "reviewer@proj-a"
BUILDER = dict(name="builder", scope="proj-a")
SESSION = "5e55a1d0-0000-4000-8000-000000000001"


@pytest.fixture
def backend():
    """The local record: the library opens the box's record by the config, as a session's
    send does."""
    return "local"


@pytest.fixture
def warm(monkeypatch):
    clock_reads_warm(monkeypatch, "claude-shim")


@pytest.fixture
def endpoints():
    made: list[FakeEndpoint] = []

    def make(*, open_turn: str | None = None, **kw) -> FakeEndpoint:
        """`open_turn`: a turn already running when the endpoint opens, with that id and
        no delivery of its own, as an endpoint that carried it across a reload reads."""
        kw.setdefault("session_id", SESSION)
        ep = FakeEndpoint(**kw)
        if open_turn is not None:
            ep.turn = {"id": open_turn, "opening": None, "deliveries": [],
                       "started_at": time.time()}
            ep.turn_number = 1
        ep.open()
        made.append(ep)
        return ep

    yield make
    for ep in made:
        ep.go_away("the test ended")


@pytest.fixture
def bare_adapter(rig):
    """An adapter whose shim states `stated` from its bind, as `moxi comms claude` hands
    it the id the launch named (None for an unnamed resume). The cache read is
    the real one: no transcript is written for it."""
    made: list[ClaudeAdapter] = []

    def make(*, stated=SESSION, **kw) -> ClaudeAdapter:
        shim = rig.shim(name="reviewer", scope="proj-a", session_id=None, start=False)
        shim.session_id = stated
        a = ClaudeAdapter(shim, os.getpid(), look_interval=0.05, idle_poll=0.02,
                          idle_settle=0.05, **kw)
        a.start(tolerate_offline=False)
        made.append(a)
        return a

    yield make
    for a in made:
        a.stop()


@pytest.fixture
def adapter(bare_adapter, warm):
    """An adapter whose cache reads warm, for the tests of its delivery mechanics."""
    return bare_adapter


def send(rig, text, *flags):
    return rig.send(REVIEWER, text, *flags, sender=PLANNER)


def found(a, ep) -> bool:
    """The adapter has found `ep`, handles its stops and watches it."""
    return wait_until(lambda: a.session is not None and ep.stop_handler is not None
                      and bool(ep.watchers))


def awaiting(a) -> tuple:
    """The ids of the digest the adapter handed over, once its hand-over has returned."""
    assert wait_until(lambda: bool(a.shim.awaiting_ids))
    return a.shim.awaiting_ids


def binding(rig, qualified=REVIEWER):
    with rig.daemon._lock:
        return rig.daemon.bindings.get(qualified)


# --------------------------------------------------------------------------- waiting

def test_before_its_endpoint_the_adapter_holds_mail_and_a_send_reports_waiting(
        rig, bare_adapter, endpoints, frames):
    """On the real cache read: a fresh launch states its named id from its bind,
    with no transcript and no turn, so cache reads `fresh` and the send reads `waiting`."""
    a = bare_adapter()
    assert wait_until(lambda: binding(rig) is not None)
    assert binding(rig).endpoint is False, "registered as having no endpoint"
    assert binding(rig).session_id == SESSION and binding(rig).turned is False, \
        "the named id, stated from the bind"
    assert rig.daemon._read(binding(rig)).kind == "fresh"
    code, out = send(rig, "before the endpoint")
    assert code == 0, out
    assert "is bound, but its session has had no turns endpoint" in out, out
    assert wait_until(lambda: len(a.shim.queue) == 1), "the adapter holds it"
    reply = rig.daemon._session_query({"identity": REVIEWER})
    assert reply["endpoint"] is False and reply["endpoint_for"] is not None

    ep = endpoints()
    assert found(a, ep), "found within its look interval"
    assert wait_until(lambda: len(ep.texts) == 1), "the held mail goes in at the look"
    assert "before the endpoint" in ep.texts[0]
    assert binding(rig).endpoint is True
    assert binding(rig).session_id == SESSION, "the look learned the session id"
    assert ep.stop_handler is not None, "the adapter handles the session's stops"


def test_waiting_is_data_on_the_library_result(rig, bare_adapter):
    from conftest import _stamp_of
    rig.shim(name="planner", scope="proj-a")
    bare_adapter()
    assert wait_until(lambda: binding(rig) is not None)
    planner = _stamp_of({"MOXI_COMMS_PROJECT": "proj-a", "MOXI_COMMS_NAME": "planner",
                         "MOXI_COMMS_SCOPE": "proj-a"})
    with rig.session_holding(planner) as sock:
        result = api.send(api.Sender.socket(sock), [REVIEWER], "data", posture="none")
    assert result.outcome == "sent", result.lines()
    (r,) = result.recipients
    assert r.delivery == "waiting", r
    assert "no turns endpoint" in r.reason


def test_a_launch_resuming_an_expired_session_reads_its_clock_before_the_endpoint(
        rig, bare_adapter):
    """A resume names its id, so cache reads that transcript's clock at the
    bind, and a send to the expired session is held cold, not refused `cache-unread`."""
    from conftest import write_transcript
    write_transcript(SESSION, age=3 * 3600)
    bare_adapter()
    assert wait_until(lambda: binding(rig) is not None)
    assert rig.daemon._read(binding(rig)).kind == "cold"
    code, out = send(rig, "into a cold cache")
    assert code == 0 and "cache went cold" in out, out
    assert "no turns endpoint" not in out, "a cold hold reads before `waiting`"


def test_an_unnamed_resume_states_no_id_and_its_send_fails_closed(rig, bare_adapter):
    """An unnamed resume is the exception: until the look the binding has no id, so the
    hold refuses `cache-unread` (exit 6)."""
    bare_adapter(stated=None)
    assert wait_until(lambda: binding(rig) is not None)
    assert binding(rig).session_id is None
    assert rig.daemon._read(binding(rig)).kind == "unknown"
    code, out = send(rig, "to an unnamed resume")
    assert code == 75 and "no session id reported yet" in out, out


def test_a_bound_name_with_its_endpoint_reads_live(rig, adapter, endpoints):
    ep = endpoints()
    a = adapter()
    assert found(a, ep)
    assert wait_until(lambda: binding(rig).endpoint is True)
    code, out = send(rig, "live")
    assert code == 0 and "no turns endpoint" not in out, out


def test_the_look_ignores_an_ancestor_session_until_the_claude_endpoint_appears(
        bare_adapter):
    ancestor = FakeSession("ancestor")
    own = FakeSession(SESSION)
    own.harness = "claude"
    own.dir = "own-endpoint"
    calls = []

    class Turns:
        TurnsError = moxi_turns.TurnsError

        @staticmethod
        def find(**kwargs):
            calls.append(kwargs)
            if "pid" in kwargs:
                return ancestor
            return None if len(calls) < 3 else own

    a = bare_adapter(turns=Turns())
    assert wait_until(lambda: a.session is own)
    assert calls[:3] == [{"harness_pid": os.getpid()}] * 3


# --------------------------------------------------------------------------- delivery

def test_an_answered_turn_settles_the_digest_handled_and_moves_the_cursor(
        rig, adapter, endpoints, frames):
    ep = endpoints()
    a = adapter()
    assert found(a, ep)
    code, out = send(rig, "one")
    assert code == 0, out
    assert wait_until(lambda: len(ep.texts) == 1)
    mid = awaiting(a)
    assert mid and ep.turn is not None and ep.turn["opening"] == "d1"
    (method, _, ref, _) = ep.calls[0]
    assert method == "deliver" and ref == str(a.shim.awaiting_digest), \
        "the digest's id is its ref"
    ep.end_turn("answer")
    assert wait_until(lambda: a.boundary is None and not a.shim.awaiting_ids)
    # The frame is recorded as it goes out; the daemon has acked once it answers.
    assert wait_until(lambda: any(mid[0] in f.get("handled_ids", ()) and "answer" in f
                                  for f in frame_kinds(frames, "turn")))
    assert cursor_of(REVIEWER) == mid[0]


@pytest.mark.parametrize("outcome", ["aborted", "error", "refusal"])
def test_a_turn_that_did_not_answer_settles_the_digest_unhandled(
        rig, adapter, endpoints, frames, outcome):
    ep = endpoints()
    a = adapter()
    assert found(a, ep)
    send(rig, "interrupted")
    assert wait_until(lambda: len(ep.texts) == 1)
    (mid,) = awaiting(a)
    ep.end_turn(outcome)
    assert wait_until(lambda: any(mid in f.get("unhandled_ids", ()) and "answer" in f
                                  for f in frame_kinds(frames, "turn")))
    assert cursor_of(REVIEWER) is None, "the cursor does not pass an unhandled digest"
    assert a.session is not None, "the endpoint is kept"


def test_mail_that_arrives_mid_turn_waits_for_the_turn_end(rig, adapter, endpoints):
    ep = endpoints()
    a = adapter()
    assert found(a, ep)
    ep.start_turn()                       # the person's turn
    assert wait_until(lambda: a.turn_open)
    send(rig, "mid turn")
    assert wait_until(lambda: len(a.shim.queue) == 1)
    time.sleep(0.3)
    assert ep.texts == [], "nothing is handed while a turn runs"
    ep.end_turn("answer")
    assert wait_until(lambda: len(ep.texts) == 1), "the turn end is the release point"


def test_one_digest_at_a_time(rig, adapter, endpoints):
    ep = endpoints()
    a = adapter()
    assert found(a, ep)
    send(rig, "first")
    assert wait_until(lambda: len(ep.texts) == 1)
    send(rig, "second")
    send(rig, "third")
    assert wait_until(lambda: len(a.shim.queue) == 2)
    time.sleep(0.3)
    assert len(ep.texts) == 1, "the next digest waits for the first one's turn"
    ep.end_turn("answer")
    assert wait_until(lambda: len(ep.texts) == 2)
    assert "second" in ep.texts[1] and "third" in ep.texts[1], "one digest, coalesced"


def test_a_digest_goes_in_by_comms_with_every_messages_sender(rig, adapter, endpoints):
    """turns gets `by="comms"` and the digest's senders, each once, in id order, which a
    session's `prompt` listeners read as `delivery_by` and `delivery_senders`."""
    ep = endpoints()
    a = adapter()
    assert found(a, ep)
    ep.start_turn()                       # the person's turn: the mail waits as one digest
    assert wait_until(lambda: a.turn_open)
    send(rig, "from the planner")
    assert rig.send(REVIEWER, "from the builder", sender=BUILDER)[0] == 0
    send(rig, "the planner again")
    assert wait_until(lambda: len(a.shim.queue) == 3)
    ep.end_turn("answer")
    assert wait_until(lambda: len(ep.calls) == 1)
    (method, did, _, text) = ep.calls[0]
    assert method == "deliver" and "from the builder" in text
    d = ep.deliveries[did]
    assert (d["by"], d["senders"]) == ("comms", ["planner@proj-a", "builder@proj-a"])


@pytest.mark.parametrize("step", [refuse("unsupported"), refuse_later("dropped"),
                                  refuse_later("unsupported")],
                         ids=["in-the-answer", "dropped-later", "unsupported-later"])
def test_a_refused_delivery_is_unhandled_at_once_and_the_endpoint_stays(
        rig, adapter, endpoints, frames, step):
    """The message sent while the first is being refused goes in at the next idle
    boundary after the refusal, alone: the refused text is handed in once."""
    ep = endpoints()
    a = adapter()
    assert found(a, ep)
    ep.script.append(late(0.2, step))
    send(rig, "refused")
    assert wait_until(lambda: len(ep.texts) == 1)
    send(rig, "comes after it")
    assert wait_until(lambda: any(f.get("unhandled") for f in frame_kinds(frames, "turn")))
    assert frame_kinds(frames, "turn")[-1]["hand_in_failed"] is True
    assert a.session is not None, "a refusal the endpoint made keeps the endpoint"
    assert a.looks == 1, "the endpoint is not looked for again"
    before = len(frame_kinds(frames, "turn"))
    assert wait_until(lambda: len(ep.texts) == 2)
    assert "comes after it" in ep.texts[1]
    assert [t for t in ep.texts if "refused" in t] == [ep.texts[0]], \
        "nothing replays it at once"
    assert wait_until(lambda: ep.turn is not None)
    ep.end_turn("answer")
    assert wait_until(lambda: len(frame_kinds(frames, "turn")) > before)
    assert "hand_in_failed" not in frame_kinds(frames, "turn")[before]


def test_an_untied_loss_settles_one_digest_and_keeps_the_endpoint(
        rig, adapter, endpoints, frames):
    ep = endpoints()
    a = adapter()
    assert found(a, ep)
    ep.script.append(lose("untied: the submit resolved with no turn started in its window"))
    send(rig, "untied")
    assert wait_until(lambda: len(ep.texts) == 1)
    assert wait_until(lambda: any(f.get("unhandled") for f in frame_kinds(frames, "turn")))
    assert frame_kinds(frames, "turn")[-1]["hand_in_failed"] is True
    assert a.session is not None and binding(rig).endpoint is True
    assert a.looks == 1


def test_a_loss_that_is_not_untied_means_the_endpoint_is_gone(
        rig, adapter, endpoints, frames):
    ep = endpoints()
    a = adapter()
    assert found(a, ep)
    ep.script.append(lose("the endpoint ended"))
    send(rig, "gone")
    assert wait_until(lambda: a.looks >= 2 or a.session is None)
    assert wait_until(lambda: any(f.get("unhandled") for f in frame_kinds(frames, "turn")))
    assert wait_until(lambda: any(f.get("endpoint") is False for f in frames)), \
        "the daemon was told"


def test_the_endpoint_going_away_settles_a_digest_not_started_and_the_adapter_looks_again(
        rig, adapter, endpoints, frames):
    ep = endpoints(auto=False)            # the harness has not started the digest's turn
    a = adapter()
    assert found(a, ep)
    send(rig, "in flight")
    assert wait_until(lambda: len(ep.texts) == 1)
    (mid,) = awaiting(a)
    ep.go_away("a plugin reload")
    assert wait_until(lambda: a.session is None)
    assert wait_until(lambda: binding(rig).endpoint is False)
    assert wait_until(lambda: mid in turn_frames(frames, "unhandled_ids"))
    assert frame_kinds(frames, "turn")[-1]["hand_in_failed"] is True
    again = endpoints()
    assert wait_until(lambda: a.session is not None and a.looks == 2)
    assert wait_until(lambda: again.stop_handler is not None), \
        "the adapter handles the new endpoint's stops"
    assert wait_until(lambda: binding(rig).endpoint is True)


def _lose_first(ep, did):
    """The delivery's own wait reads `Lost` before the watch hears `session.gone`, as
    the old endpoint's `stop()` settles it at SIGTERM. The endpoint is ending, so the
    adapter's next look does not find it again."""
    ep.withdraw()
    ep.settle(did, {"kind": "lost", "reason": "the endpoint is stopping"})


def _gone_first(ep, did):
    """The watch hears `session.gone` before the delivery's wait reads its value. The
    endpoint is ending, as one that sent `session.gone` always is, so the adapter's
    next look does not find it again."""
    with ep._lock:
        ep.withdraw()
        ep._emit("session.gone", {"reason": "a plugin reload"})


@pytest.mark.parametrize("loss", [_lose_first, _gone_first], ids=["lost-first", "gone-first"])
def test_a_started_digest_is_carried_across_the_loss_and_its_turns_end_settles_it(
        rig, adapter, endpoints, frames, loss):
    """A digest whose turn started is not settled by the endpoint's loss, whichever way
    the loss arrives. The re-look reads that turn still open, and the new endpoint's end
    of it, named by its turn id alone, settles the digest handled: it is not handed
    again."""
    ep = endpoints()
    a = adapter()
    assert found(a, ep)
    send(rig, "carried")
    assert wait_until(lambda: len(ep.texts) == 1)
    (mid,) = awaiting(a)
    turn_id = ep.turn["id"]
    assert wait_until(lambda: a.boundary is not None and a.boundary.turn_id == turn_id)
    loss(ep, ep.calls[0][1])
    assert wait_until(lambda: a.session is None)
    ep.go_away("a plugin reload")
    time.sleep(0.3)
    assert mid not in turn_frames(frames, "unhandled_ids"), "the loss settled nothing"
    assert a.boundary is not None and a.boundary.carried
    again = endpoints(open_turn=turn_id)
    assert wait_until(lambda: a.session is not None and a.looks == 2)
    time.sleep(0.3)
    assert a.boundary is not None, "the look read its turn open: it stays open"
    assert mid not in turn_frames(frames, "unhandled_ids")
    again.end_turn("answer")
    assert wait_until(lambda: mid in turn_frames(frames, "handled_ids"))
    assert wait_until(lambda: a.boundary is None and not a.shim.awaiting_ids)
    assert wait_until(lambda: cursor_of(REVIEWER) == mid)
    time.sleep(0.3)
    assert again.texts == [], "a handled digest is not handed again"


def test_a_second_loss_before_the_carried_turn_ends_carries_it_again(
        rig, adapter, endpoints, frames):
    ep = endpoints()
    a = adapter()
    assert found(a, ep)
    send(rig, "twice carried")
    assert wait_until(lambda: len(ep.texts) == 1)
    (mid,) = awaiting(a)
    turn_id = ep.turn["id"]
    assert wait_until(lambda: a.boundary is not None and a.boundary.started)
    ep.go_away("a plugin reload")
    assert wait_until(lambda: a.session is None)
    second = endpoints(open_turn=turn_id)
    assert wait_until(lambda: a.session is not None and a.looks == 2)
    second.go_away("another reload")
    assert wait_until(lambda: a.session is None)
    third = endpoints(open_turn=turn_id)
    assert wait_until(lambda: a.session is not None and a.looks == 3)
    time.sleep(0.3)
    assert mid not in turn_frames(frames, "unhandled_ids")
    third.end_turn("answer")
    assert wait_until(lambda: mid in turn_frames(frames, "handled_ids"))
    assert third.texts == []


def test_a_steered_digest_is_started_and_carried_too(rig, adapter, endpoints, frames):
    """`TurnSteered` names the turn that took a steered digest: it is started, and the
    loss carries it like a boundary digest."""
    ep = endpoints()
    a = adapter()
    assert found(a, ep)
    ep.start_turn()                       # the person's turn
    assert wait_until(lambda: a.turn_open)
    turn_id = ep.turn["id"]
    interrupt(rig, "steered")
    assert wait_until(lambda: any(m == "steer" for (m, *_) in ep.calls))
    assert wait_until(lambda: any(h.steer and h.turn_id == turn_id
                                  for h in list(a.hands.values())))
    ep.go_away("a plugin reload")
    assert wait_until(lambda: a.session is None)
    time.sleep(0.3)
    assert not turn_frames(frames, "unhandled_ids"), "the loss settled nothing"
    again = endpoints(open_turn=turn_id)
    assert wait_until(lambda: a.session is not None and a.looks == 2)
    again.end_turn("answer")
    assert wait_until(lambda: turn_frames(frames, "handled_ids"))
    assert not turn_frames(frames, "unhandled_ids")
    assert again.texts == []


def _index(frames, match) -> int:
    """The position of the first frame `match` accepts, or -1."""
    return next((i for i, f in enumerate(list(frames)) if match(f)), -1)


@pytest.mark.parametrize("next_turn", [None, "t-other"], ids=["no-turn", "another-turn"])
def test_a_carried_digest_settles_unhandled_at_a_look_that_reads_its_turn_gone(
        rig, adapter, endpoints, frames, next_turn):
    """The look settles a carried digest whose turn it does not read open, and its
    `turn_ended` reaches the daemon before the look's `relook`, so the digest's rows are
    rows when the `relook` releases them: they go again within the idle settle, before
    any turn ends. A look that reads another turn open sends no `relook`: the rows wait
    for that turn's end."""
    ep = endpoints()
    a = adapter()
    assert found(a, ep)
    send(rig, "carried, then not")
    assert wait_until(lambda: len(ep.texts) == 1)
    (mid,) = awaiting(a)
    assert wait_until(lambda: a.boundary is not None and a.boundary.started)
    ep.go_away("a plugin reload")
    assert wait_until(lambda: a.session is None)
    time.sleep(0.3)
    assert mid not in turn_frames(frames, "unhandled_ids")
    rig.clock.advance(5)
    again = endpoints(open_turn=next_turn)
    assert wait_until(lambda: a.session is not None and a.looks == 2)
    assert wait_until(lambda: mid in turn_frames(frames, "unhandled_ids"))
    assert frame_kinds(frames, "turn")[-1]["hand_in_failed"] is True
    assert not a.hands
    if next_turn is None:
        assert wait_until(lambda: frame_kinds(frames, "relook"))
        settled = _index(frames, lambda f: mid in f.get("unhandled_ids", ()))
        relook = _index(frames, lambda f: f.get("kind") == "relook")
        assert 0 <= settled < relook, "the turn_ended went before the relook"
        assert wait_until(lambda: len(again.texts) == 1), "handed again at the relook"
        assert "carried, then not" in again.texts[0]
    else:
        time.sleep(0.5)
        assert not frame_kinds(frames, "relook"), "a look that reads a turn open"
        assert again.texts == [], "the rows wait for the running turn's end"
        again.end_turn("answer")
        assert wait_until(lambda: len(again.texts) == 1)


def test_a_relook_follows_a_loss_with_nothing_started_and_only_an_idle_look(
        rig, adapter, endpoints, frames):
    """The first look sends `look`; a later one that reads the session idle sends
    `relook`; a later one that reads a turn open sends neither."""
    ep = endpoints()
    a = adapter()
    assert found(a, ep)
    assert wait_until(lambda: len(frame_kinds(frames, "look")) == 1)
    ep.go_away("a plugin reload")
    assert wait_until(lambda: a.session is None)
    second = endpoints()
    assert wait_until(lambda: a.session is not None and a.looks == 2)
    assert wait_until(lambda: len(frame_kinds(frames, "relook")) == 1)
    assert len(frame_kinds(frames, "look")) == 1
    second.go_away("another reload")
    assert wait_until(lambda: a.session is None)
    endpoints(open_turn="t-running")
    assert wait_until(lambda: a.session is not None and a.looks == 3)
    time.sleep(0.3)
    assert len(frame_kinds(frames, "relook")) == 1, "no relook while a turn runs"
    assert len(frame_kinds(frames, "look")) == 1


def test_two_failed_hand_ins_wait_for_a_real_boundary_instead_of_releasing_each_other(
        rig, adapter, endpoints, frames):
    reason = "untied: the submit resolved with no turn started in its window"
    ep = endpoints()
    a = adapter()
    assert found(a, ep)
    ep.script.extend([late(0.5, lose(reason)), lose(reason), *([lose(reason)] * 20)])
    send(rig, "first")
    assert wait_until(lambda: len(ep.texts) == 1)
    send(rig, "second")
    assert wait_until(lambda: len(frame_kinds(frames, "turn")) == 1
                      and bool(a.shim.queue))
    with a._lock:
        a.shim.on_turn_boundary(idle=True)
    assert wait_until(lambda: len(ep.texts) == 2)
    assert wait_until(lambda: len(frame_kinds(frames, "turn")) >= 2)
    time.sleep(1.5)
    assert len(ep.texts) == 2, "the failed hand-ins release no waiting row"
    assert all(f.get("hand_in_failed") is True
               for f in frame_kinds(frames, "turn")[-2:])
    assert wait_until(lambda: len(rig.daemon.queue.get(REVIEWER, {})) == 2)
    before = len(frame_kinds(frames, "turn"))
    ep.start_turn()
    ep.end_turn("answer")
    assert wait_until(lambda: len(frame_kinds(frames, "turn")) > before)
    assert "hand_in_failed" not in frame_kinds(frames, "turn")[before]
    assert wait_until(lambda: "first" in "\n".join(ep.texts[2:])
                      and "second" in "\n".join(ep.texts[2:]))


def test_an_owed_real_boundary_keeps_the_next_failed_hand_in_unmarked_and_releases(
        rig, adapter, endpoints, frames, monkeypatch):
    ep = endpoints()
    a = adapter()
    assert found(a, ep)
    client = a._headless_daemon()
    assert client is not None
    real_call = client.call
    failed = [False]

    def call(method, params=None, **kw):
        if method == "turn_ended" and not failed[0]:
            failed[0] = True
            raise DaemonOffline("the test dropped the real boundary")
        return real_call(method, params, **kw)

    monkeypatch.setattr(client, "call", call)
    ep.start_turn()
    ep.end_turn("answer")
    assert wait_until(lambda: a.shim.boundary_owed)
    reason = "untied: the submit resolved with no turn started in its window"
    ep.script.append(late(0.2, lose(reason)))
    send(rig, "fails after the boundary")
    send(rig, "released by the owed boundary", "--held")
    assert wait_until(lambda: len(frame_kinds(frames, "turn")) == 1)
    assert "hand_in_failed" not in frame_kinds(frames, "turn")[0]
    assert wait_until(lambda: len(ep.texts) == 2)
    assert "released by the owed boundary" in ep.texts[-1]
    assert a.shim.boundary_owed is False


def test_a_turn_end_still_under_way_is_not_sent_again_by_the_tick(
        rig, adapter, endpoints, frames, monkeypatch):
    """The daemon takes its time over a `turn_ended`, and the idle loop's check comes
    meanwhile: the report is under way, not refused, so it goes out once."""
    ep = endpoints()
    a = adapter()
    assert found(a, ep)
    send(rig, "acked once")
    (mid,) = awaiting(a)
    client = a._headless_daemon()
    real_call, real_reopen = client.call, a.shim.reopen
    under_way, checked = threading.Event(), threading.Event()
    checks: list = []

    def call(method, params=None, **kw):
        if method == "turn_ended" and not under_way.is_set():
            under_way.set()
            assert checked.wait(PROC_WAIT_S)
        return real_call(method, params, **kw)

    def reopen():
        during = under_way.is_set()
        real_reopen()
        if during:                         # the check waits next, for the adapter's lock
            checks.append(1)
            checked.set()

    monkeypatch.setattr(client, "call", call)
    monkeypatch.setattr(a.shim, "reopen", reopen)
    ep.end_turn("answer")
    assert wait_until(lambda: len(checks) >= 3), "checks during the report and after it"
    assert wait_until(lambda: not store_rows())
    assert turn_frames(frames, "handled_ids") == [mid]
    assert len(frame_kinds(frames, "turn")) == 1, "one turn end, one release point"


def test_a_waits_ended_frame_never_reports_a_failed_hand_in(
        rig, adapter, endpoints, frames, monkeypatch):
    ep = endpoints()
    a = adapter()
    assert found(a, ep)
    send(rig, "settled by the wait")
    (mid,) = awaiting(a)
    real_emit = ep._emit

    def emit(method, params):
        if method != "turn.ended":
            real_emit(method, params)

    monkeypatch.setattr(ep, "_emit", emit)
    ep.end_turn("answer")
    assert wait_until(lambda: mid in turn_frames(frames, "handled_ids"))
    assert "hand_in_failed" not in frame_kinds(frames, "turn")[-1]


# --------------------------------------------------------------------------- one turn's end, two reports

class Reports:
    """Holds each report of a turn's end until the ones named before it in `sequence`
    have returned: `opening` (the boundary digest's wait, `_on_result`), `steered` (a
    steered digest's wait) and `watch` (the watch's `TurnEnded`, `_turn_ended`). A
    report whose name has returned once, or that is not named, goes at once, so later
    turns run as they come. A new `Reports` over the same adapter orders a later turn."""

    def __init__(self, a, monkeypatch, *sequence):
        self.sequence = sequence
        self.returned: list[str] = []
        self.cond = threading.Condition()
        real_result, real_ended = a._on_result, a._turn_ended

        def on_result(hand, value, generation):
            name = "steered" if hand.steer else "opening"
            self._report(name, lambda: real_result(hand, value, generation))

        def turn_ended(event):
            self._report("watch", lambda: real_ended(event))

        monkeypatch.setattr(a, "_on_result", on_result)
        monkeypatch.setattr(a, "_turn_ended", turn_ended)

    def _report(self, name, report) -> None:
        with self.cond:
            gated = name in self.sequence and name not in self.returned
            if gated:
                before = self.sequence[:self.sequence.index(name)]
                assert self.cond.wait_for(
                    lambda: all(b in self.returned for b in before), PROC_WAIT_S), before
        try:
            report()
        finally:
            if gated:
                with self.cond:
                    self.returned.append(name)
                    self.cond.notify_all()

    def done(self) -> bool:
        """Every report named has returned."""
        with self.cond:
            return self.cond.wait_for(
                lambda: len(self.returned) == len(self.sequence), PROC_WAIT_S)


def release_points(frames) -> list:
    """The `turn_ended` frames that are release points: every one not marked
    `hand_in_failed`."""
    return [f for f in frame_kinds(frames, "turn") if f.get("hand_in_failed") is not True]


def wake_backoff(rig) -> None:
    """Have the daemon's back-off releases read the rig's clock now. They read it at
    each wake, and moving the clock wakes nothing."""
    with rig.daemon._backoff_cond:
        rig.daemon._backoff_cond.notify_all()


@pytest.mark.parametrize("first", ["wait", "watch"])
def test_a_turn_end_heard_from_the_wait_and_the_watch_is_one_release_point(
        rig, adapter, endpoints, frames, monkeypatch, first):
    ep = endpoints()
    a = adapter()
    reports = Reports(a, monkeypatch, *(("opening", "watch") if first == "wait"
                                       else ("watch", "opening")))
    assert found(a, ep)
    send(rig, "one turn, one end")
    (mid,) = awaiting(a)
    ep.end_turn("answer")
    assert reports.done()
    assert wait_until(lambda: not store_rows())
    assert turn_frames(frames, "handled_ids") == [mid]
    assert len(frame_kinds(frames, "turn")) == 1, "one turn end, one release point"


@pytest.mark.parametrize("ran_s", [1, 30])
@pytest.mark.parametrize("first", ["wait", "watch"])
def test_the_message_of_a_turn_the_person_stopped_waits_for_the_next_turn_end(
        rig, adapter, endpoints, frames, monkeypatch, first, ran_s):
    """The stopped turn's end leaves its message for the next release point: the
    session's next turn end, neither the same end heard again nor its back-off's end."""
    ep = endpoints()
    a = adapter()
    reports = Reports(a, monkeypatch, *(("opening", "watch") if first == "wait"
                                       else ("watch", "opening")))
    assert found(a, ep)
    send(rig, "stopped by the person")
    (mid,) = awaiting(a)
    rig.clock.advance(ran_s)
    ep.end_turn("aborted")
    assert reports.done()
    assert turn_frames(frames, "unhandled_ids") == [mid]
    assert len(release_points(frames)) == 1, "one turn end, one release point"
    assert not wait_until(lambda: len(ep.texts) > 1, timeout=1.0), "not again at once"
    rig.clock.advance(daemon_mod.UNHANDLED_BACKOFF_START_S + 5)
    wake_backoff(rig)
    assert not wait_until(lambda: len(ep.texts) > 1, timeout=1.0), \
        "not again when its back-off ends"
    assert [st for m, _, st in store_rows(REVIEWER) if m == mid] == ["waiting"]
    ep.start_turn()                       # the person's next turn
    ep.end_turn("answer")
    assert wait_until(lambda: len(ep.texts) == 2), "the next turn end hands it again"
    assert "stopped by the person" in ep.texts[1]


@pytest.mark.parametrize("sequence", list(itertools.permutations(
    ("opening", "steered", "watch"))), ids="-".join)
def test_a_turn_with_two_digests_settles_each_once_at_one_release_point(
        rig, adapter, endpoints, frames, monkeypatch, sequence):
    ep = endpoints()
    a = adapter()
    reports = Reports(a, monkeypatch, *sequence)
    assert found(a, ep)
    send(rig, "opens the turn")
    (opening,) = awaiting(a)
    assert wait_until(lambda: a.turn_open)
    interrupt(rig, "steered into it")
    assert wait_until(lambda: [c[0] for c in ep.calls] == ["deliver", "steer"])
    assert wait_until(lambda: len(ep.turn["deliveries"]) == 2), "the turn took both"
    ep.end_turn("answer")
    assert reports.done()
    assert wait_until(lambda: not store_rows())
    handled = turn_frames(frames, "handled_ids")
    assert len(handled) == 2 and opening in handled and len(set(handled)) == 2, handled
    assert not turn_frames(frames, "unhandled_ids")
    assert len(release_points(frames)) == 1, "one turn end, one release point"
    assert len(ep.texts) == 2, "nothing is handed in again"


def test_the_end_of_the_turn_after_one_the_wait_reported_is_reported(
        rig, adapter, endpoints, frames, monkeypatch):
    ep = endpoints()
    a = adapter()
    first = Reports(a, monkeypatch, "opening", "watch")
    assert found(a, ep)
    send(rig, "the first turn")
    (one,) = awaiting(a)
    ep.end_turn("answer")
    assert first.done()
    assert wait_until(lambda: not store_rows())
    second = Reports(a, monkeypatch, "opening", "watch")
    send(rig, "the second turn")
    assert wait_until(lambda: len(ep.texts) == 2)
    (two,) = awaiting(a)
    ep.end_turn("answer")
    assert second.done()
    assert turn_frames(frames, "handled_ids") == [one, two]
    assert len(release_points(frames)) == 2, "each turn's end is reported"
    ep.start_turn()                       # the person's own turn: its watch alone
    ep.end_turn("answer")
    assert wait_until(lambda: len(release_points(frames)) == 3), "and the next one's"


def test_stop_boundaries_never_report_a_failed_hand_in(
        rig, adapter, endpoints, frames):
    ep = endpoints()
    a = adapter()
    assert found(a, ep)
    a.shim.on_turn_boundary()
    a.shim.on_turn_failed()
    assert wait_until(lambda: len(frame_kinds(frames, "turn")) == 2)
    assert all("hand_in_failed" not in frame for frame in frame_kinds(frames, "turn"))


def test_a_look_after_a_reload_releases_no_held_mail(rig, adapter, endpoints, frames):
    """Only the first look stands in for a `ready`. A plugin reload raises no
    SessionStart, so the re-look after it releases unflagged mail only: `--held` mail
    waits for the session's own next turn, a clear, a compaction or a restart."""
    ep = endpoints()
    a = adapter()
    assert found(a, ep)
    assert wait_until(lambda: len(frame_kinds(frames, "look")) == 1)
    time.sleep(0.3)
    code, out = send(rig, "held one", "--held")
    assert code == 0, out
    time.sleep(0.5)
    assert ep.texts == [], "held while idle"
    ep.go_away("a plugin reload")
    assert wait_until(lambda: a.session is None)
    again = endpoints()
    assert wait_until(lambda: a.session is not None and a.looks == 2)
    time.sleep(1.0)
    assert again.texts == [], "the re-look released the held message"
    assert len(frame_kinds(frames, "look")) == 1, "one look frame, at the first look"
    code, out = send(rig, "not held")
    assert code == 0, out
    assert wait_until(lambda: len(again.texts) == 1), "unheld mail still goes in"
    assert "not held" in again.texts[0] and "held one" not in again.texts[0]


def test_a_stop_while_the_endpoint_is_gone_is_not_held(rig, adapter, endpoints):
    ep = endpoints()
    a = adapter()
    assert found(a, ep)
    ep.go_away("crash")
    assert wait_until(lambda: a.session is None)
    assert a._stops is None


# --------------------------------------------------------------------------- stops

def test_the_stop_handler_answers_each_stop_with_the_shims_reply_check(
        rig, adapter, endpoints, monkeypatch):
    ep = endpoints()
    a = adapter()
    assert found(a, ep)
    assert ep.stop() is None, "no debt: the turn ends"
    seen = []

    def on_stop(fields):
        seen.append(fields)
        return owed.Decision(block="reply to planner first", names=("planner@proj-a",))

    monkeypatch.setattr(a.shim, "on_stop", on_stop)
    ep.start_turn()
    assert ep.stop({"stop_hook_active": False, "task_types": ["shell"], "crons": 1}) \
        == "reply to planner first"
    assert seen[-1] == {"stop_hook_active": False, "task_types": ["shell"], "crons": 1}
    assert a.shim.blocked, "a held turn flushes nothing until it ends"
    ep.end_turn("answer")
    assert wait_until(lambda: not a.shim.blocked), "the turn end clears the block"


def test_a_missing_stop_fact_lets_the_turn_end(rig, adapter, endpoints):
    ep = endpoints()
    a = adapter()
    assert found(a, ep)
    assert ep.stop({"task_types": None, "crons": None, "stop_hook_active": None}) is None


# --------------------------------------------------------------------------- evidence

def test_turned_follows_the_turn_events(rig, adapter, endpoints):
    ep = endpoints()
    a = adapter()
    assert found(a, ep)
    assert a.shim.session_id == SESSION
    assert a.shim.turned is False, "a fresh session with no turn"
    ep.start_turn()
    assert wait_until(lambda: a.shim.turned)
    ep.end_turn()
    ep.ready("clear", "5e55a1d0-0000-4000-8000-000000000002")
    assert wait_until(lambda: a.shim.session_id.endswith("02"))
    assert a.shim.turned is False, "a clear lowers turned for the new id"
    ep.ready("resume", "5e55a1d0-0000-4000-8000-000000000003")
    assert wait_until(lambda: a.shim.session_id.endswith("03"))
    assert a.shim.turned is True, "another new id may hold a context"
    assert wait_until(lambda: binding(rig).session_id.endswith("03"))


def test_the_stated_id_at_the_look_keeps_turned_and_a_different_one_sets_it(
        rig, bare_adapter, endpoints):
    """At the look `facts()`'s id replaces the stated one. The same id is not a new
    session; a different one (a `/clear` or `/resume` no endpoint saw) has no source, so
    it sets `turned` and an empty transcript reads `unknown` until a turn."""
    ep = endpoints()
    same = bare_adapter()
    assert found(same, ep)
    assert same.shim.session_id == SESSION and same.shim.turned is False
    assert wait_until(lambda: binding(rig).endpoint is True)
    assert binding(rig).turned is False
    same.stop()
    assert wait_until(lambda: binding(rig) is None)

    other = bare_adapter(stated="5e55a1d0-0000-4000-8000-0000000000aa")
    assert wait_until(lambda: binding(rig) is not None)
    assert binding(rig).session_id.endswith("aa") and binding(rig).turned is False
    assert found(other, ep)
    assert other.shim.session_id == SESSION and other.shim.turned is True
    assert wait_until(lambda: binding(rig).session_id == SESSION
                      and binding(rig).turned is True)
    assert rig.daemon._read(binding(rig)).kind == "unknown"


def test_a_turn_number_above_zero_at_the_look_sets_turned(rig, adapter, endpoints):
    ep = endpoints(turn_number=3)
    a = adapter()
    assert found(a, ep)
    assert a.shim.turned is True
    assert wait_until(lambda: binding(rig).turned is True)


def test_the_first_look_is_a_release_point_when_idle_and_no_evidence_of_a_turn(
        rig, adapter, endpoints, frames):
    ep = endpoints()
    a = adapter()
    assert found(a, ep)
    assert wait_until(lambda: frame_kinds(frames, "look")), "a look frame at the look"
    assert not frame_kinds(frames, "turn"), "a look is not a turn"
    assert binding(rig).turned is False, "a fresh session stays fresh"


def test_no_release_at_the_look_while_a_turn_runs(rig, adapter, endpoints, frames):
    ep = endpoints()
    ep.start_turn()
    a = adapter()
    assert found(a, ep)
    time.sleep(0.2)
    assert not frame_kinds(frames, "look")
    assert a.turn_open


def test_a_session_whose_stops_another_caller_handles_is_not_taken(
        rig, adapter, endpoints):
    ep = endpoints()
    s = moxi_turns.find(pid=os.getpid())
    other = s.handle_stops(lambda facts: None)
    try:
        a = adapter()
        time.sleep(0.3)
        assert a.session is None, "a refused stop handler is no endpoint; it looks again"
    finally:
        other.close()
        s.close()
    assert found(a, ep)
    assert ep.handlers >= 2


# --------------------------------------------------------------------------- stopping

def test_stop_deregisters_and_removes_the_claim_file(rig, adapter, endpoints):
    from moxi_comms import claimfile
    ep = endpoints()
    a = adapter()
    assert found(a, ep)
    key = a.shim.claims.key
    a.stop()
    assert wait_until(lambda: binding(rig) is None), "the name deregisters"
    assert claimfile.read(key) is None


# --------------------------------------------------------------------------- hand-in outcomes

def turn_frames(frames, key):
    """The message ids every `turn_ended` so far named under `key` (`handled_ids` or
    `unhandled_ids`), in order."""
    return [m for f in frame_kinds(frames, "turn") for m in f.get(key, ())]


def test_a_refusal_gone_is_unhandled_at_once_and_the_endpoint_is_looked_for_again(
        rig, adapter, endpoints, frames):
    ep = endpoints()
    a = adapter()
    assert found(a, ep)
    ep.script.append(gone())
    send(rig, "to an ending endpoint")
    assert wait_until(lambda: turn_frames(frames, "unhandled_ids"))
    assert wait_until(lambda: a.looks >= 2 and a.session is not None), \
        "the same endpoint, found again"
    ep.start_turn()
    ep.end_turn("answer")                 # the next release point
    assert wait_until(lambda: len(ep.texts) == 1), "the digest replays, there"


def test_a_hand_in_never_written_is_unhandled_at_once(rig, adapter, endpoints, frames):
    """The library reads a call it could not write as `Refused("gone")`: here the
    adapter's own connections are closed under it, while the endpoint serves."""
    ep = endpoints()
    a = adapter()
    assert found(a, ep)
    a.session.close()
    send(rig, "never written")
    assert wait_until(lambda: turn_frames(frames, "unhandled_ids"))
    assert wait_until(lambda: a.looks >= 2 and a.session is not None)
    assert found(a, ep)
    ep.start_turn()
    ep.end_turn("answer")                 # the next release point
    assert wait_until(lambda: len(ep.texts) == 1), "the digest replays, there"


def test_a_lost_delivery_is_unhandled_in_the_next_turn_ended(
        rig, adapter, endpoints, frames):
    ep = endpoints()
    a = adapter()
    assert found(a, ep)
    ep.script.append(lose("expired: the harness neither started nor refused it"))
    send(rig, "settled lost")
    assert wait_until(lambda: len(ep.texts) == 1)
    assert wait_until(lambda: turn_frames(frames, "unhandled_ids"))
    assert not turn_frames(frames, "handled_ids")
    assert a.looks == 1, "an expired delivery keeps the endpoint"


@pytest.mark.parametrize("outcome", ["answer", "aborted", "error"])
def test_only_a_turn_that_ended_with_an_answer_is_reported_answered(
        rig, adapter, endpoints, frames, outcome):
    """A turn that ended with the model's answer made a request just now: its
    `turn_ended` says `answered`, so the daemon releases held mail without waiting on
    the transcript. An interrupted or failed turn's does not, and its end reads the
    cache as before. The same holds for a delivered digest's own turn."""
    ep = endpoints()
    a = adapter()
    assert found(a, ep)
    ep.start_turn()                       # the person's turn
    assert wait_until(lambda: a.turn_open)
    ep.end_turn(outcome)
    assert wait_until(lambda: frame_kinds(frames, "turn"))
    send(rig, "a digest of its own")
    assert wait_until(lambda: len(ep.texts) == 1)
    ep.start_turn(ep.calls[0][1])
    ep.end_turn(outcome)
    assert wait_until(lambda: len(frame_kinds(frames, "turn")) >= 2)
    marks = [f.get("answered") for f in frame_kinds(frames, "turn")[:2]]
    assert marks == ([True, True] if outcome == "answer" else [None, None])


# --------------------------------------------------------------------------- interrupt

def interrupt(rig, text):
    code, out = send(rig, text, "--interrupt")
    assert code == 0, out


def started_at(digest):
    from moxi_comms.store import open_read
    conn = open_read()
    try:
        row = conn.execute("SELECT started_at FROM digests WHERE id = ?",
                           (int(digest),)).fetchone()
    finally:
        conn.close()
    return None if row is None else row[0]


def test_interrupt_mail_is_steered_into_the_running_turn_and_acked_at_its_end(
        rig, adapter, endpoints, frames):
    ep = endpoints()
    a = adapter()
    assert found(a, ep)
    ep.start_turn()                       # the person's turn
    assert wait_until(lambda: a.turn_open)
    send(rig, "plain, mid turn")
    interrupt(rig, "stop and look")
    assert wait_until(lambda: len(ep.calls) == 1)
    (method, did, ref, text) = ep.calls[0]
    assert method == "steer" and "stop and look" in text
    assert "plain, mid turn" not in text, "only the interrupt mail is steered"
    assert "[steered]" in text, "the frame line says why it came mid-turn"
    assert (ep.deliveries[did]["by"], ep.deliveries[did]["senders"]) == (
        "comms", ["planner@proj-a"]), "a steer names comms and its senders too"
    assert ep.turn["deliveries"] == [(did, "steered")], "the turn took it"
    assert wait_until(lambda: started_at(ref) is not None), "turn.steered marks it started"
    assert a.shim.queue and not turn_frames(frames, "handled_ids")
    ep.end_turn("answer")
    assert wait_until(lambda: turn_frames(frames, "handled_ids"))
    (steered,) = turn_frames(frames, "handled_ids")
    assert wait_until(lambda: len(ep.calls) == 2), "the turn end hands the plain mail"
    assert ep.calls[1][0] == "deliver" and "plain, mid turn" in ep.calls[1][3]
    assert "[steered]" not in ep.calls[1][3]
    assert steered not in a.shim.held_ids
    assert not paths.cursors_dir().exists(), "the adapter writes no cursor file"


def test_interrupt_mail_to_an_idle_session_is_delivered_unmarked(
        rig, adapter, endpoints):
    ep = endpoints()
    a = adapter()
    assert found(a, ep)
    interrupt(rig, "while idle")
    assert wait_until(lambda: len(ep.calls) == 1)
    assert ep.calls[0][0] == "deliver"
    assert "[steered]" not in ep.calls[0][3], "nothing came mid-turn"


def test_a_steer_refused_during_a_turn_waits_for_that_turns_end(
        rig, adapter, endpoints, frames):
    ep = endpoints()
    a = adapter()
    assert found(a, ep)
    ep.start_turn()
    assert wait_until(lambda: a.turn_open)
    ep.script.append(refuse("unsupported"))
    interrupt(rig, "refused while running")
    assert wait_until(lambda: turn_frames(frames, "unhandled_ids"))
    assert frame_kinds(frames, "turn")[-1]["hand_in_failed"] is True
    assert len(ep.texts) == 1, "the refused steer releases nothing"
    before = len(frame_kinds(frames, "turn"))
    ep.end_turn("answer")
    assert wait_until(lambda: len(frame_kinds(frames, "turn")) > before)
    assert "hand_in_failed" not in frame_kinds(frames, "turn")[before]
    assert wait_until(lambda: len(ep.texts) == 2)
    assert "refused while running" in ep.texts[1]


def test_a_session_without_steer_takes_interrupt_mail_at_the_boundary(
        rig, adapter, endpoints, frames):
    ep = endpoints(capabilities=CLAUDE - {"steer"})
    a = adapter()
    assert found(a, ep)
    ep.start_turn()
    assert wait_until(lambda: a.turn_open)
    interrupt(rig, "no steer here")
    time.sleep(0.4)
    assert ep.calls == [], "it waits for the turn's end"
    ep.end_turn("answer")
    assert wait_until(lambda: len(ep.calls) == 1)
    assert ep.calls[0][0] == "deliver"
    assert a.session is not None, "no capability error reached the adapter"


@pytest.mark.parametrize("step", [refuse("idle"), refuse_later("idle")],
                         ids=["from-the-answer", "from-wait-started"])
def test_a_steer_refused_idle_falls_back_to_one_deliver_with_the_same_ref(
        rig, adapter, endpoints, frames, step):
    ep = endpoints()
    a = adapter()
    assert found(a, ep)
    ep.start_turn()
    assert wait_until(lambda: a.turn_open)
    ep.script.append(step)
    interrupt(rig, "raced the turn's end")
    assert wait_until(lambda: len(ep.calls) == 2)
    (steer, deliver) = ep.calls
    assert (steer[0], deliver[0]) == ("steer", "deliver")
    assert steer[2] == deliver[2] and steer[3] == deliver[3], "same text, same ref"
    assert ep.deliveries[deliver[1]]["by"] == "comms"
    assert ep.deliveries[deliver[1]]["senders"] == ["planner@proj-a"], "same senders"
    assert not turn_frames(frames, "unhandled_ids"), "the digest stays open"
    ep.end_turn("answer")                 # the delivery opens the next turn
    assert wait_until(lambda: ep.turn is not None and ep.turn["opening"] == deliver[1])
    ep.end_turn("answer")
    assert wait_until(lambda: turn_frames(frames, "handled_ids"))
    time.sleep(0.3)
    assert len(ep.calls) == 2, "the text ran once"
    assert len(turn_frames(frames, "handled_ids")) == 1


def test_an_unknown_steer_that_resolves_to_started_gets_no_fallback(
        rig, adapter, endpoints, frames, monkeypatch):
    monkeypatch.setattr("moxi_turns.client.READ_S", 0.3)
    ep = endpoints()
    a = adapter()
    assert found(a, ep)
    ep.start_turn()
    assert wait_until(lambda: a.turn_open)
    ep.script.append(late(0.8))
    interrupt(rig, "answered late")
    assert wait_until(lambda: len(ep.calls) == 1)
    hand = wait_until(lambda: next(iter(a.hands.values()), None))
    assert hand.steer and not hand.fell_back
    assert wait_until(lambda: hand.delivery.id == ep.calls[0][1]), \
        "the library resolved it by ref on the same connection"
    ep.end_turn("answer")
    assert wait_until(lambda: turn_frames(frames, "handled_ids"))
    assert len(ep.calls) == 1 and not turn_frames(frames, "unhandled_ids")


def test_an_unknown_steer_that_resolves_to_refused_idle_falls_back_once(
        rig, adapter, endpoints, frames, monkeypatch):
    monkeypatch.setattr("moxi_turns.client.READ_S", 0.3)
    ep = endpoints()
    a = adapter()
    assert found(a, ep)
    ep.start_turn()
    assert wait_until(lambda: a.turn_open)
    ep.script.append(late(0.8, refuse_later("idle")))
    interrupt(rig, "late and refused")
    assert wait_until(lambda: len(ep.calls) == 2)
    assert [c[0] for c in ep.calls] == ["steer", "deliver"]
    ep.end_turn("answer")
    assert wait_until(lambda: ep.turn is not None)
    ep.end_turn("answer")
    assert wait_until(lambda: turn_frames(frames, "handled_ids"))
    time.sleep(0.3)
    assert len(ep.calls) == 2, "the text ran once"


def test_an_unknown_whose_connection_closed_resolves_on_a_new_one(
        rig, adapter, endpoints, frames):
    ep = endpoints()
    a = adapter()
    assert found(a, ep)
    ep.start_turn()
    assert wait_until(lambda: a.turn_open)
    ep.script.append(drop())
    interrupt(rig, "the answer was dropped")
    assert wait_until(lambda: len(ep.calls) == 1)
    hand = wait_until(lambda: next(iter(a.hands.values()), None))
    assert wait_until(lambda: hand.delivery.id == ep.calls[0][1]), "resolved by ref"
    assert a.looks == 1, "the endpoint was kept"
    ep.end_turn("answer")
    assert wait_until(lambda: turn_frames(frames, "handled_ids"))
    assert len(ep.calls) == 1, "nothing was requeued"


def test_an_unknown_whose_endpoint_no_longer_serves_is_unhandled_only_then(
        rig, adapter, endpoints, frames, monkeypatch):
    monkeypatch.setattr("moxi_turns.client.READ_S", 0.3)
    ep = endpoints()
    a = adapter()
    assert found(a, ep)
    ep.start_turn()
    assert wait_until(lambda: a.turn_open)
    ep.script.append(late(30, hold()))   # never taken: a loss settles it at once
    interrupt(rig, "never answered")
    assert wait_until(lambda: len(ep.calls) == 1)
    time.sleep(1.0)
    assert not turn_frames(frames, "unhandled_ids"), "an unknown outcome is waited on"
    assert a.hands, "the digest stays open"
    ep.go_away("the endpoint ended")
    assert wait_until(lambda: turn_frames(frames, "unhandled_ids"))
    assert len(ep.calls) == 1


def test_a_wait_whose_connect_stalls_keeps_the_digest_open_and_hands_it_in_once(
        rig, adapter, endpoints, frames, monkeypatch):
    """The endpoint records the delivery, then stalls: it still listens, and each new
    connection's `session` goes unanswered past the library's read bound. The wait reads
    that as a timeout, never as lost, so the digest stays open, the endpoint is kept, and
    the text runs once when the stall clears."""
    monkeypatch.setattr("moxi_turns.client.READ_S", 0.3)
    ep = endpoints(auto=False)                   # the delivery stays pending
    a = adapter()
    assert found(a, ep)
    stall = threading.Event()
    ep.session_gate = stall
    try:
        send(rig, "run me once")
        assert wait_until(lambda: len(ep.calls) == 1)
        time.sleep(1.5)                          # several stalled waits, each paced
        assert not turn_frames(frames, "unhandled_ids"), "a stalled connect is not lost"
        assert a.hands, "the digest stays open"
        assert a.looks == 1, "the endpoint was kept"
    finally:
        stall.set()
    ep.start_turn(ep.calls[0][1])
    ep.end_turn("answer")
    assert wait_until(lambda: turn_frames(frames, "handled_ids"))
    time.sleep(0.5)
    assert len(ep.calls) == 1, "the text was handed in once"
    assert len([t for t in ep.texts if "run me once" in t]) == 1
    assert not turn_frames(frames, "unhandled_ids")


def test_a_steer_the_harness_takes_past_the_read_bound_is_acked_once(
        rig, adapter, endpoints, frames, monkeypatch):
    """The harness confirms the steer a second past the library's read bound. Nothing
    is requeued, the digest is acked once at that turn's end, and no later turn carries
    it."""
    monkeypatch.setattr("moxi_turns.client.READ_S", 0.3)
    ep = endpoints()
    a = adapter()
    assert found(a, ep)
    ep.start_turn()
    assert wait_until(lambda: a.turn_open)
    ep.script.append(hold())
    interrupt(rig, "taken late")
    assert wait_until(lambda: len(ep.calls) == 1)
    time.sleep(1.3)
    assert not turn_frames(frames, "unhandled_ids") and len(ep.calls) == 1
    ep.take(ep.calls[0][1])
    ep.end_turn("answer")
    assert wait_until(lambda: turn_frames(frames, "handled_ids"))
    time.sleep(0.5)
    assert [c[0] for c in ep.calls] == ["steer"], "one steer, no turn of its own"
    assert len(turn_frames(frames, "handled_ids")) == 1
    assert not turn_frames(frames, "unhandled_ids")
    assert not paths.cursors_dir().exists(), "the adapter writes no cursor file"


# --------------------------------------------------------------------------- whose endpoint

class _Endpoint:
    """An endpoint as the look reads it: its harness pid, its answer, its close."""

    def __init__(self, pid, session_id, earlier=(), harness="claude"):
        self.pid, self.harness = pid, harness
        self.info = {"session_id": session_id, "earlier": list(earlier)}
        self.closed = False

    def close(self):
        self.closed = True


class _Turns:
    TurnsError = moxi_turns.TurnsError

    def __init__(self, live=(), kept=None, below=None):
        self.live, self.kept, self.below = list(live), kept, below
        self.calls = []

    def find(self, **kwargs):
        self.calls.append(kwargs)
        return self.kept if "harness_pid" in kwargs else self.below

    def sessions(self):
        self.calls.append("sessions")
        return list(self.live)


@pytest.fixture
def unstarted(rig):
    def make(turns, *, stated=SESSION, root=None, launched=None, unplaced=None):
        shim = rig.shim(name="reviewer", scope="proj-a", session_id=None, start=False)
        shim.session_id = stated
        return ClaudeAdapter(shim, root if root is not None else os.getpid(), turns=turns,
                             launched=launched, unplaced=unplaced)
    return make


@pytest.fixture
def harness():
    """A real process under this one, standing in for a harness the launch started."""
    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    yield proc.pid
    proc.kill()
    proc.wait(PROC_WAIT_S)


def test_the_launched_process_found_by_its_kept_pid_is_the_launchs(unstarted):
    own = _Endpoint(os.getpid(), SESSION)
    turns = _Turns(kept=own)
    assert unstarted(turns)._find() is own
    assert turns.calls == [{"harness_pid": os.getpid()}]


def test_the_named_id_takes_only_the_endpoint_under_the_launched_process(
        unstarted, harness):
    """Another terminal's session of the same id, and one of another id under the
    launch, are read and closed; the launch's own is taken, by its id or an earlier
    one."""
    elsewhere = _Endpoint(os.getppid(), SESSION)
    other_id = _Endpoint(harness, "another-session")
    own = _Endpoint(harness, "after-a-clear", earlier=[SESSION])
    turns = _Turns(live=[elsewhere, other_id, own])
    launched = os.getpid()
    a = unstarted(turns, root=launched + 100000, launched=lambda: launched)
    assert a._find() is own
    assert elsewhere.closed and other_id.closed and not own.closed
    assert turns.calls == ["sessions"], "the root isn't the launched process: no proof 1"


def test_no_look_runs_before_the_wrapper_names_the_launched_process(unstarted):
    turns = _Turns(kept=_Endpoint(os.getpid(), SESSION))
    assert unstarted(turns, launched=lambda: None)._find() is None
    assert turns.calls == []


def test_an_unnamed_resume_whose_claude_runs_under_the_root_is_never_taken(
        unstarted, harness):
    """No id and nothing whose harness is the root: an endpoint below the root is a
    program that runs Claude as its child, which the launch can't tell from another
    session's. It is closed, and the line goes to the note once."""
    below = _Endpoint(harness, SESSION)
    notes = []
    a = unstarted(_Turns(below=below), stated=None, unplaced=notes.append)
    assert a._find() is None
    assert a._find() is None
    assert below.closed
    assert notes == [claude_adapter.UNPLACED]
    assert "resume it by id" in claude_adapter.UNPLACED


# --------------------------------------------------------------------------- limit hold

def _stub_tell(monkeypatch):
    told = []
    monkeypatch.setattr(claude_adapter.teller, "tell",
                        lambda *a, **kw: told.append((a, kw)) or None)
    return told


def test_a_synthetic_limit_reply_holds_the_next_hand_in(rig, adapter, endpoints, monkeypatch):
    told = _stub_tell(monkeypatch)
    ep = endpoints(); a = adapter(); assert found(a, ep)
    a.shim.directors = ("planner@proj-a",)
    send(rig, "first held"); assert wait_until(lambda: len(ep.texts) == 1)
    resets_at = time.time() + 3600
    ep.end_turn("error", error="You've hit your weekly limit", synthetic=True,
                error_kind="rate_limit", resets_at=resets_at)
    assert wait_until(lambda: a.limit_hold)
    send(rig, "second held")
    code, out = send(rig, "interrupt held", "--interrupt"); assert code == 0, out

    def both_queued() -> bool:
        # The two later messages are in the shim's queue, by id: the first row, left
        # unhandled, may be handed again beside them once its back-off ends.
        rows = sorted(store_rows(REVIEWER), key=lambda r: int(r[0]))
        queued = {str(p["message_id"]) for p in a.shim.queue}
        return len(rows) == 3 and {rows[1][0], rows[2][0]} <= queued

    assert wait_until(both_queued), (a.shim.queue, store_rows(REVIEWER))
    time.sleep(0.4)
    assert len(ep.texts) == 1, "nothing more is handed in under the hold"
    assert cursor_of(REVIEWER) is None, "no row is acked under the hold"
    rows = store_rows(REVIEWER)
    assert len(rows) == 3 and all(st in ("waiting", "handed") for _, _, st in rows), rows
    assert wait_until(lambda: len(told) == 1), "one notice is told"
    (args, kw) = told[0]
    assert args[1] == "comms-notices" and args[3] == ("planner@proj-a",)
    assert "rate_limit" in args[4] and "weekly limit" in args[4], args[4]
    assert claude_adapter._moment(resets_at) in args[4], args[4]
    # A real request resumes delivery.
    ep.start_turn(); ep.end_turn("answer")
    assert wait_until(lambda: len(ep.texts) >= 2), "queued mail goes in at the answered turn"


def test_a_synthetic_hold_with_no_director_tells_the_queue_owner(rig, adapter, endpoints, monkeypatch):
    told = _stub_tell(monkeypatch)
    ep = endpoints(); a = adapter(); assert found(a, ep)
    send(rig, "only held"); assert wait_until(lambda: len(ep.texts) == 1)
    ep.end_turn("error", error="limit", synthetic=True, error_kind="rate_limit",
                resets_at=time.time() + 3600)
    assert wait_until(lambda: len(told) == 1)
    (args, kw) = told[0]
    assert kw.get("to_queue_owner") is True and args[3] is None


def test_the_stated_reset_passing_hands_one_probe(rig, adapter, endpoints, monkeypatch):
    _stub_tell(monkeypatch)
    skew = [0.0]
    ep = endpoints()
    a = adapter(clock=lambda: time.monotonic() + skew[0])
    assert found(a, ep)
    send(rig, "probe one"); assert wait_until(lambda: len(ep.texts) == 1)
    ep.end_turn("error", error="limit", synthetic=True, error_kind="rate_limit",
                resets_at=time.time() + 3600)
    assert wait_until(lambda: a.limit_hold)
    send(rig, "probe two"); assert wait_until(lambda: len(a.shim.queue) == 1)
    skew[0] = 1800
    assert not a.tick(), "nothing goes in before the reset"
    assert a.limit_hold and len(a.shim.queue) == 1 and len(ep.texts) == 1
    skew[0] = 3601
    a.tick()
    assert wait_until(lambda: len(ep.texts) == 2, timeout=5), "one probe after the reset"


def test_no_reset_stated_backs_off_and_an_answer_resets_it(rig, adapter, endpoints, monkeypatch):
    _stub_tell(monkeypatch)
    monkeypatch.setattr(claude_adapter, "LIMIT_HOLD_FIRST_S", 0.4)
    monkeypatch.setattr(claude_adapter, "LIMIT_HOLD_MAX_S", 0.6)
    clock = [time.monotonic()]
    ep = endpoints(); a = adapter(clock=lambda: clock[0]); assert found(a, ep)

    def advance(seconds_s):
        clock[0] += seconds_s
        a.tick()

    send(rig, "backoff one"); assert wait_until(lambda: len(a.shim.queue) == 1)
    a.tick()
    advance(a.idle_settle + 0.01)
    assert wait_until(lambda: len(ep.texts) == 1)
    ep.end_turn("error", error="overloaded", synthetic=True, error_kind="overloaded")
    assert wait_until(lambda: a.limit_hold and not a.turn_open)
    assert a._hold_deadline == pytest.approx(clock[0] + 0.4)
    send(rig, "backoff two"); assert wait_until(lambda: len(a.shim.queue) == 1)
    advance(0.4)
    assert wait_until(lambda: len(ep.texts) == 2, timeout=5)
    send(rig, "backoff three"); assert wait_until(lambda: len(a.shim.queue) == 1)
    ep.end_turn("error", error="overloaded", synthetic=True, error_kind="overloaded")
    assert wait_until(lambda: a.limit_hold and not a.turn_open)
    assert a._hold_deadline == pytest.approx(clock[0] + 0.6)
    advance(0.6)
    assert wait_until(lambda: len(ep.texts) == 3, timeout=5)
    send(rig, "backoff four"); assert wait_until(lambda: len(a.shim.queue) == 1)
    ep.end_turn("error", error="overloaded", synthetic=True, error_kind="overloaded")
    assert wait_until(lambda: a.limit_hold and not a.turn_open)
    assert a._hold_deadline == pytest.approx(clock[0] + 0.6)
    assert a._hold_step == 0.6, a._hold_step
    advance(0.6)
    assert wait_until(lambda: len(ep.texts) == 4, timeout=5)
    ep.end_turn("answer")
    assert wait_until(lambda: not a.limit_hold and a._hold_step == claude_adapter.LIMIT_HOLD_FIRST_S)


def test_an_ended_before_its_turn_ended_arms_the_hold_once(
        rig, adapter, endpoints, monkeypatch):
    told = _stub_tell(monkeypatch)
    monkeypatch.setattr(claude_adapter, "LIMIT_HOLD_FIRST_S", 0.8)
    monkeypatch.setattr(claude_adapter, "LIMIT_HOLD_MAX_S", 3.0)
    ep = endpoints(); a = adapter(); assert found(a, ep)
    send(rig, "ended first"); assert wait_until(lambda: len(ep.texts) == 1)
    send(rig, "probe after ended first")
    assert wait_until(lambda: len(a.shim.queue) == 1)
    real_turn_ended = a._turn_ended

    def delayed(event):
        time.sleep(0.4)
        real_turn_ended(event)

    monkeypatch.setattr(a, "_turn_ended", delayed)
    t0 = time.monotonic()
    ep.end_turn("error", error="Overloaded, try again later", synthetic=True,
                error_kind="overloaded")
    assert wait_until(lambda: a.limit_hold)
    time.sleep(0.6)
    assert a._hold_step == 1.6, a._hold_step
    assert wait_until(lambda: len(told) == 1), told
    assert "try again later" in told[0][0][4], "the delivery's Ended carries the words"
    assert wait_until(lambda: len(ep.texts) == 2, timeout=5)
    first = time.monotonic() - t0
    assert 0.65 <= first < 1.3, first


def test_a_persons_own_synthetic_turn_holds_mail(rig, adapter, endpoints, monkeypatch):
    told = _stub_tell(monkeypatch)
    ep = endpoints(); a = adapter(); assert found(a, ep)
    ep.start_turn()
    assert wait_until(lambda: a.turn_open)
    ep.end_turn("error", error="You've hit your weekly limit", synthetic=True,
                error_kind="rate_limit", resets_at=time.time() + 3600)
    assert wait_until(lambda: a.limit_hold)
    send(rig, "held after the persons turn")
    assert wait_until(lambda: len(a.shim.queue) == 1)
    time.sleep(0.4)
    assert ep.texts == [], "the person's own synthetic turn holds the next hand-in"
    assert wait_until(lambda: len(told) == 1)


def test_a_second_synthetic_turn_in_one_episode_tells_no_second_notice(
        rig, adapter, endpoints, monkeypatch):
    told = _stub_tell(monkeypatch)
    skew = [0.0]
    ep = endpoints()
    a = adapter(clock=lambda: time.monotonic() + skew[0])
    assert found(a, ep)
    send(rig, "notice one"); assert wait_until(lambda: len(ep.texts) == 1)
    ep.end_turn("error", error="limit", synthetic=True, error_kind="rate_limit",
                resets_at=time.time() + 3600)
    assert wait_until(lambda: len(told) == 1)
    send(rig, "notice probe"); assert wait_until(lambda: len(a.shim.queue) == 1)
    skew[0] = 3601
    a.tick()
    assert wait_until(lambda: len(ep.texts) == 2, timeout=5)
    ep.end_turn("error", error="limit", synthetic=True, error_kind="rate_limit",
                resets_at=time.time() + 3600)
    assert wait_until(lambda: a.limit_hold)
    time.sleep(0.4)
    assert len(told) == 1, told


def test_the_empty_queue_look_releases_the_waiting_row(
        rig, adapter, endpoints, monkeypatch):
    """The unhandled row waits at the daemon in its unhandled-hand back-off, on the
    rig's clock, which moves past it only as the deadline's look goes: every release
    point before the look skips the row, and the look hands it in as the probe."""
    _stub_tell(monkeypatch)
    skew = [0.0]
    ep = endpoints()
    a = adapter(clock=lambda: time.monotonic() + skew[0])
    assert found(a, ep)
    looks = []
    real_notify = a.shim.notify_activity

    def notify(kind, **kw):
        if kind == claude_adapter.LOOK:
            looks.append(kind)
            rig.clock.advance(daemon_mod.UNHANDLED_BACKOFF_START_S + 1)
        return real_notify(kind, **kw)

    monkeypatch.setattr(a.shim, "notify_activity", notify)
    send(rig, "waiting row"); assert wait_until(lambda: len(ep.texts) == 1)
    ep.end_turn("error", error="limit", synthetic=True, error_kind="rate_limit",
                resets_at=time.time() + 3600)
    assert wait_until(lambda: a.limit_hold)
    assert not a.shim.queue, "the unhandled row waits at the daemon, not in the shim"
    skew[0] = 3601
    a.tick()
    assert wait_until(lambda: len(ep.texts) == 2, timeout=5), \
        "the deadline's look releases the waiting row as one probe"
    assert looks, "the row went in at the look"
    assert "waiting row" in ep.texts[1]


def test_interrupt_mail_is_not_steered_into_a_running_turn_under_a_hold(
        rig, adapter, endpoints, monkeypatch):
    _stub_tell(monkeypatch)
    ep = endpoints(); a = adapter(); assert found(a, ep)
    send(rig, "hold for interrupt"); assert wait_until(lambda: len(ep.texts) == 1)
    ep.end_turn("error", error="limit", synthetic=True, error_kind="rate_limit",
                resets_at=time.time() + 3600)
    assert wait_until(lambda: a.limit_hold)
    ep.start_turn()
    assert wait_until(lambda: a.turn_open)
    interrupt(rig, "interrupt under hold")
    assert wait_until(lambda: len(a.shim.queue) == 1)
    time.sleep(0.4)
    assert len(ep.texts) == 1 and not [c for c in ep.calls if c[0] == "steer"], ep.calls
    ep.end_turn("answer")
    assert wait_until(lambda: len(ep.texts) == 2), "the answered turn releases it"


def test_the_hold_deadline_waits_when_the_endpoint_is_gone(
        rig, adapter, endpoints, monkeypatch):
    _stub_tell(monkeypatch)
    skew = [0.0]
    ep = endpoints()
    a = adapter(clock=lambda: time.monotonic() + skew[0])
    assert found(a, ep)
    send(rig, "gone one"); assert wait_until(lambda: len(ep.texts) == 1)
    ep.end_turn("error", error="limit", synthetic=True, error_kind="rate_limit",
                resets_at=time.time() + 3600)
    assert wait_until(lambda: a.limit_hold)
    send(rig, "gone probe"); assert wait_until(lambda: len(a.shim.queue) == 1)
    ep.go_away("a plugin reload")
    assert wait_until(lambda: a.session is None)
    skew[0] = 3601
    a.tick()
    time.sleep(0.6)
    assert a.limit_hold, "the probe waits for an endpoint"
    assert len(a.shim.queue) == 1, a.shim.queue
    assert len(ep.texts) == 1, "no digest is handed to a gone endpoint"
    again = endpoints()
    assert found(a, again)
    assert wait_until(lambda: len(again.texts) == 1, timeout=5), \
        "the probe goes in once an endpoint is back"


def test_the_notice_names_the_backoff_cap_from_the_bound(
        rig, adapter, endpoints, monkeypatch):
    told = _stub_tell(monkeypatch)
    monkeypatch.setattr(claude_adapter, "LIMIT_HOLD_MAX_S", 2700.0)
    ep = endpoints(); a = adapter(); assert found(a, ep)
    send(rig, "cap notice"); assert wait_until(lambda: len(ep.texts) == 1)
    ep.end_turn("error", error="overloaded", synthetic=True, error_kind="overloaded")
    assert wait_until(lambda: len(told) == 1)
    assert "every 45 min" in told[0][0][4], told[0][0][4]


def test_a_non_synthetic_error_replays_as_today(rig, adapter, endpoints):
    ep = endpoints(); a = adapter(); assert found(a, ep)
    send(rig, "replay me"); assert wait_until(lambda: len(ep.texts) == 1)
    ep.end_turn("error", error="boom")
    assert not a.limit_hold
    ep.start_turn(); ep.end_turn("answer")
    assert wait_until(lambda: len(ep.texts) == 2), "an ordinary error turn replays at the next turn end"


def test_an_endpoint_of_another_harness_is_never_the_launchs(unstarted, harness):
    """A harness name comms has no note for is no Claude endpoint, whichever proof
    would name it: at the kept pid, by the named id under the launched process, or
    below the root. Each is closed, and an endpoint below that is not Claude's says
    nothing to the note."""
    kept = _Endpoint(os.getpid(), SESSION, harness="copilot")
    by_id = _Endpoint(harness, SESSION, harness="copilot")
    turns = _Turns(live=[by_id], kept=kept)
    assert unstarted(turns)._find() is None
    assert kept.closed and by_id.closed
    assert turns.calls == [{"harness_pid": os.getpid()}, "sessions"]

    below = _Endpoint(harness, SESSION, harness="copilot")
    notes = []
    a = unstarted(_Turns(below=below), stated=None, unplaced=notes.append)
    assert a._find() is None
    assert below.closed and notes == []


def test_the_claude_endpoint_is_taken_past_another_harness_of_the_same_id(
        unstarted, harness):
    other = _Endpoint(harness, SESSION, harness="grok")
    own = _Endpoint(harness, SESSION)
    turns = _Turns(live=[other, own])
    launched = os.getpid()
    a = unstarted(turns, root=launched + 100000, launched=lambda: launched)
    assert a._find() is own
    assert other.closed and not own.closed


def test_a_session_without_a_stop_handler_is_bound_and_takes_mail_at_its_boundaries(
        rig, adapter, endpoints):
    """The stop handler is a capability: a session that doesn't offer it is bound all the
    same, with no stop handler asked for, and its mail goes when it is idle."""
    ep = endpoints(capabilities=CLAUDE - {"stop-handler"})
    a = adapter()
    assert wait_until(lambda: a.session is not None and bool(ep.watchers))
    assert ep.stop_handler is None and ep.handlers == 0
    code, out = send(rig, "no stop handler")
    assert code == 0, out
    assert wait_until(lambda: len(ep.texts) == 1)
    assert ep.calls[0][0] == "deliver"


# --------------------------------------------------------------------------- in hand
#
# A digest handed to the session belongs to the launch, not to its connection with the
# daemon: a restart inside its turn hands the row again, the shim reopens it on the new
# binding, and the turn's end acks it there.

@pytest.fixture
def restartable(rig, warm):
    """An adapter whose shim binds again after the daemon restarts."""
    import itertools

    made: list[ClaudeAdapter] = []

    def make() -> ClaudeAdapter:
        shim = rig.shim(name="reviewer", scope="proj-a", session_id=None, start=False,
                        autoreconnect=True, backoff=itertools.repeat(0.05))
        shim.session_id = SESSION
        a = ClaudeAdapter(shim, os.getpid(), look_interval=0.05, idle_poll=0.02,
                          idle_settle=0.05)
        a.start(tolerate_offline=False)
        made.append(a)
        return a

    yield make
    for a in made:
        a.stop()


def _restart(rig):
    rig.daemon.stop()
    rig.daemon = daemon_mod.Daemon(rig.record, clock=rig.clock,
                                   start_trim_thread=False).start()
    return rig.daemon


def _rows(rig, qualified=REVIEWER) -> set:
    with rig.daemon._lock:
        return set(rig.daemon.queue.get(qualified, {}))


def test_a_restart_inside_a_turn_hands_the_digest_to_the_session_once(
        rig, restartable, endpoints):
    """The digest's turn runs when the daemon stops and starts. The new binding hands
    the row again; the session gets the text once, and after the turn's answer the row
    is gone and the cursor has moved to it."""
    ep = endpoints()
    a = restartable()
    assert found(a, ep)
    code, out = send(rig, "in hand at the restart")
    assert code == 0, out
    assert wait_until(lambda: len(ep.texts) == 1 and ep.turn is not None)
    (mid,) = awaiting(a)

    _restart(rig)
    assert wait_until(lambda: binding(rig) is not None and not a.shim.offline)
    assert wait_until(lambda: mid in binding(rig).delivered), \
        "the new binding handed the row again"
    ep.end_turn("answer")
    assert wait_until(lambda: not _rows(rig) or len(ep.texts) > 1)
    assert sum("in hand at the restart" in t for t in ep.texts) == 1, ep.texts
    time.sleep(0.3)                       # a few idle ticks: nothing more goes in
    assert sum("in hand at the restart" in t for t in ep.texts) == 1, ep.texts
    assert _rows(rig) == set(), "the row is gone"
    assert wait_until(lambda: cursor_of(REVIEWER) == mid)
