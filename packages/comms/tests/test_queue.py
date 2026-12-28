"""The one queue: rows, release points, settle, the readers' rules, the
trim, and the send's cold-at at the daemon.

Every rig test here runs on both backends. The daemon's cache read is set per name by the
`reads` fixture (it stands in for `cache.clock_state`, so the daemon's own read, its
exception handling and the verb's `session` answer all see it). Bindings are bare
`DaemonClient`s (`Peer`) that record what the daemon pushes and send the adapters'
`activity` frames raw, so these tests do not depend on which adapter code sends them; the
Claude shim's own frames are tested in `test_shim_events.py`, and against this daemon in
section (h), which needs the current shim.

Sections: (a) a held id survives, and settle, (b) no piggyback, (c) the release table, (d) re-hand,
(e) the readers, (f) failed hand-off, (g) the trim, (h) the Claude shim end to
end, (j) the send's cold-at at the daemon, (k) adapters started before the deploy, (l) a
row whose message the record lost.
"""

from __future__ import annotations

import logging
import time
import uuid
from types import SimpleNamespace

import pytest
from conftest import (cursor_of, as_frames, digest_ids, projects_root, put_cursor, queued,
                      record_rows, store_rows, synced, wait_until, write_config)

from moxi_comms import cache, constants, machine_line
from moxi_comms.adapters.claude_shim import ACTIVITY_METHODS
from moxi_comms.client import DaemonClient
from moxi_comms.daemon import Daemon, _UnhandledHand
from moxi_comms.paths import daemon_socket


def pytest_generate_tests(metafunc):
    """Both backends, as the suites in conftest's BOTH_BACKENDS run."""
    if "backend" in metafunc.fixturenames:
        metafunc.parametrize("backend", ["mock", "local"], indirect=True)


PLANNER = dict(name="planner", scope="proj-a")
REVIEWER = dict(name="reviewer", scope="proj-a")
REVIEWER_Q = "reviewer@proj-a"
CODER = dict(name="coder", scope="proj-a", adapter="codex")
CODER_Q = "coder@proj-a"
SENTINEL_Q = "main@proj-b"          # a standing name nothing binds: its rows mark a pass
HOUR = 3600



# --------------------------------------------------------------------------- fixtures

@pytest.fixture
def reads(monkeypatch):
    """The daemon's cache read, per qualified name: `table[q] = kind` (warm, cold,
    unknown, fresh, no-cache) or an exception to raise. A name not in the table reads
    as the real clock reads it."""
    table: dict = {}
    real = cache.clock_state

    def clock_state(adapter, session_id, **kw):
        kind = table.get(kw.get("name"))
        if kind is None:
            return real(adapter, session_id, **kw)
        if isinstance(kind, BaseException):
            raise kind
        if kind == cache.WARM:
            return cache.Clock(cache.WARM, age_s=60.0, ttl_s=HOUR)
        if kind == cache.COLD:
            return cache.Clock(cache.COLD, age_s=2 * HOUR, ttl_s=HOUR)
        if kind == cache.UNKNOWN:
            return cache.Clock(cache.UNKNOWN, reason="the rig says unknown")
        return cache.Clock(kind)

    monkeypatch.setattr(cache, "clock_state", clock_state)
    return table


class Peer:
    """One binding on a bare daemon connection: it records what the daemon pushes and
    sends an adapter's `activity` frames raw. Every frame is followed by a `ping` on the
    same connection, which the daemon answers only after it has handled the frame (one
    connection, one serving thread), so a test reads the outcome without sleeping."""

    def __init__(self, rig, *, name, scope=None, global_=False,
                 adapter="claude-shim", session_id=None):
        self.rig = rig
        self.frames: list = []
        self.client = DaemonClient(daemon_socket(), on_push=as_frames(self.frames)).connect()
        kw = dict(name=name, adapter=adapter)
        if global_:
            kw["global_"] = True
        else:
            kw["scope"] = scope
        if adapter == "claude-shim":
            kw.update(session_id=session_id or str(uuid.uuid4()),
                      projects_root=str(projects_root()),
                      turned=True)
        elif adapter in ("codex", "opencode"):
            kw["report"] = {"session_id": f"thread-{uuid.uuid4()}", "turned": True}
        answer = self.client.bind(**kw)
        self.q = answer["identity"]["qualified"]
        self.sync()

    def sync(self) -> None:
        synced(self.client)

    def payloads(self) -> list:
        return [f["payload"] for f in self.frames if f.get("op") == "deliver"]

    def handed(self) -> list:
        return [p["message_id"] for p in self.payloads()]

    def held(self) -> list:
        return [p["message_id"] for p in self.payloads() if p.get("held") is True]

    def activity(self, **fields) -> None:
        kind = fields.pop("kind", None)
        self.client.notify(ACTIVITY_METHODS.get(kind, "activity"),
                           {"identity": self.q, **fields})
        self.sync()

    def turn(self, handled=(), unhandled=(), *, answered=False,
             hand_in_failed=False, turned=True) -> dict:
        """A turn end, as an adapter sends it: one digest opened for the `handled`
        message ids and one for the `unhandled` ones, then `turn_ended` naming them,
        marked `answered` when the turn ended with the model's answer. Returns the
        daemon's answer."""
        def opened(ids) -> list:
            ids = [str(i) for i in ids]
            if not ids:
                return []
            return [self.client.call("open_digest", {"ids": ids}, timeout=5.0)["digest"]]

        handled_d, unhandled_d = opened(handled), opened(unhandled)
        fields = {"identity": self.q, "turned": turned, "handled": handled_d,
                  "unhandled": unhandled_d}
        if answered:
            fields["answered"] = True
        if hand_in_failed:
            fields["hand_in_failed"] = True
        answer = self.client.call("turn_ended", fields, timeout=5.0)
        self.sync()
        return answer

    def ready(self, source) -> None:
        self.activity(kind="ready", **({"source": source} if source is not None else {}))

    def close(self) -> None:
        self.client.close()
        wait_until(lambda: self.q not in self.rig.daemon.bindings)


class ShimPeer(Peer):
    """A real ClaudeShim of the rig, read and driven as a Peer: the payloads are the
    shim's own queue, and the frames go on the shim's own connection."""

    def __init__(self, rig, **kw):
        self.rig = rig
        self.shim = rig.shim(**kw)
        wait_until(lambda: not self.shim.replaying)
        self.client = self.shim._client
        self.q = self.shim.identity
        self.sync()

    def payloads(self) -> list:
        return list(self.shim.queue)

    def close(self) -> None:
        self.shim.stop()
        wait_until(lambda: self.q not in self.rig.daemon.bindings)


@pytest.fixture
def peers(rig):
    made: list = []

    def make(kind="claude-shim", **kw):
        if kind == "shim":
            p = ShimPeer(rig, **(kw or REVIEWER))
        elif kind == "codex":
            p = Peer(rig, **{**CODER, **kw})
        else:
            p = Peer(rig, **{**REVIEWER, **kw})
        made.append(p)
        return p

    yield make
    for p in made:
        if p.client is not None:
            p.client.close()


@pytest.fixture
def reboot(rig):
    started: list = []

    def _reboot():
        rig.daemon.stop()
        rig.daemon = Daemon(rig.record, clock=rig.clock, start_trim_thread=False).start()
        started.append(rig.daemon)
        return rig.daemon

    yield _reboot
    for d in started:
        d.stop()


@pytest.fixture
def blocked(rig):
    """Routing off while the block holds: what is posted then reaches the record with no
    row and no delivery, so replay and a rescan are the first readers to find it. The
    block lifts only once the daemon has skipped every message posted under it. Its
    having seen one is not enough: the router counts an id as seen before it reads the
    block, so a block lifted then lets that message route live."""
    class Block:
        def __enter__(self):
            write_config(None, "block = true\n")
            self.start = rig.record.max_message_id() or "0"
            with rig.daemon._lock:
                self.skips = rig.daemon._skips

        def __exit__(self, *exc):
            posted = [m for m in rig.record.history(rig.names_channel, after=self.start)
                      if machine_line.parse(m.content) is not None]

            def skipped():
                with rig.daemon._lock:
                    return rig.daemon._skips - self.skips >= len(posted)

            try:
                assert wait_until(skipped)
            finally:
                write_config(None, "block = false\n")

    return Block()


def post(rig, recipients, text="hello", *, held=False, cold_at=None, raw=None):
    """One stamped setup row; `held` and `cold_at` compose line zero as before."""
    body = raw if raw is not None else machine_line.compose(
        list(recipients), text, next_turn=held, cold_at=cold_at)
    return rig.post_as("planner@proj-a", body, raw=True).id


def drain(rig) -> None:
    """Wait until the daemon has routed everything posted so far: routing is one ordered
    pass, so once a message posted now has its row, every earlier one is decided."""
    mid = post(rig, [SENTINEL_Q], "sentinel")
    assert wait_until(lambda: mid in queued(rig.daemon, SENTINEL_Q))


def row_for(rig, q, mid) -> None:
    assert wait_until(lambda: mid in queued(rig.daemon, q)), f"no row for {mid} ({q})"


def rows(rig, q) -> set:
    rig.daemon._queue_flush()
    return queued(rig.daemon, q)


def send(rig, to, text, *flags, sender=PLANNER):
    return rig.send(to, text, *flags, sender=sender)


def sent_id(out) -> str:
    import re
    return re.search(r"^sent (\d+) ", out, re.M).group(1)


def whole_seconds(rig) -> int:
    """Put the shared clock on a whole second, so a cold-at can equal it exactly."""
    rig.clock.t = float(int(rig.clock.t))
    return int(rig.clock.t)


# ============================================ (a) a held id survives, and settle

def test_a_held_id_below_an_acked_one_survives_a_restart_and_goes_at_the_next_turn(
        rig, reads, peers, reboot):
    """`--held` to warm reviewer, then a live message; the turn that
    handles the live one leaves the cursor below the held id, which still has a row; the
    daemon restarts; the held id is still a row and goes at reviewer's next turn."""
    reads[REVIEWER_Q] = cache.WARM
    peer = peers()
    code, out = send(rig, REVIEWER_Q, "when you are next about", "--held")
    assert code == 0, out
    held = sent_id(out)
    row_for(rig, REVIEWER_Q, held)
    code, out = send(rig, REVIEWER_Q, "now")
    assert code == 0, out
    live = sent_id(out)
    assert wait_until(lambda: live in peer.handed())
    peer.turn(handled=[live])
    assert cursor_of(REVIEWER_Q) is None or int(cursor_of(REVIEWER_Q)) < int(held)
    assert rows(rig, REVIEWER_Q) == {held}
    peer.client.close()
    daemon = reboot()
    assert queued(daemon, REVIEWER_Q) == {held}, "the boot load kept the row"
    again = peers()
    assert again.handed() == [], "a register holds flagged rows"
    again.turn()
    assert again.held() == [held]
    again.turn(handled=[held])
    assert rows(rig, REVIEWER_Q) == set()
    assert record_rows(rig.record, REVIEWER_Q) == set()


@pytest.mark.parametrize("how", ["rebind", "restart"])
def test_a_message_acked_above_a_held_one_is_never_delivered_again(
        rig, reads, peers, reboot, how):
    """A live id acked while a lower held id still has a row: the cursor waits below the
    held one and the live one has no row. After a rebind, or a daemon restart and a
    rebind, the held id goes and the live one never does; once the held id is acked the
    cursor reaches the live one, the highest acked."""
    reads[REVIEWER_Q] = cache.WARM
    peer = peers()
    held = post(rig, [REVIEWER_Q], "later", held=True)
    row_for(rig, REVIEWER_Q, held)
    live = post(rig, [REVIEWER_Q], "now")
    assert wait_until(lambda: live in peer.handed())
    peer.turn(handled=[live])
    assert int(cursor_of(REVIEWER_Q)) == int(held) - 1
    peer.close()
    if how == "restart":
        reboot()
    again = peers()
    again.turn()
    assert again.handed() == [held], "the held id goes, the acked one never"
    again.turn(handled=[held])
    assert cursor_of(REVIEWER_Q) == live
    rig.daemon.rescan()
    again.sync()
    assert again.handed() == [held] and rows(rig, REVIEWER_Q) == set()


def test_only_a_turn_naming_the_id_handled_deletes_its_row(rig, reads, peers, reboot):
    """The held id is handed by the release at a turn end. A turn end
    with `handled` empty, the binding's exit and a daemon restart each leave the row; only
    a turn end that names it handled deletes it."""
    reads[REVIEWER_Q] = cache.WARM
    peer = peers()
    held = post(rig, [REVIEWER_Q], "later", held=True)
    row_for(rig, REVIEWER_Q, held)
    live = post(rig, [REVIEWER_Q], "now")
    assert wait_until(lambda: live in peer.handed())
    peer.turn(handled=[live])                       # acks live, releases the row
    assert peer.held() == [held]
    peer.turn()                                     # nothing handled
    assert rows(rig, REVIEWER_Q) == {held}
    peer.close()                                    # the binding ends
    assert rows(rig, REVIEWER_Q) == {held}
    assert record_rows(rig.record, REVIEWER_Q) == {held}
    reboot()
    assert queued(rig.daemon, REVIEWER_Q) == {held}
    again = peers()
    again.ready("startup")
    assert again.held() == [held]
    again.turn(handled=[held])
    assert rows(rig, REVIEWER_Q) == set()
    assert record_rows(rig.record, REVIEWER_Q) == set()


def test_a_handled_report_for_an_id_this_binding_was_not_handed_is_ignored(
        rig, reads, peers, caplog):
    """A digest holds only ids the binding was handed, so a turn end acks no other;
    the id left out is logged."""
    reads[REVIEWER_Q] = cache.COLD                # the frame's release hands nothing
    peer = peers()
    held = post(rig, [REVIEWER_Q], "later", held=True)
    row_for(rig, REVIEWER_Q, held)
    with caplog.at_level(logging.INFO, logger="comms.daemon"):
        peer.turn(handled=[held])
    assert rows(rig, REVIEWER_Q) == {held}
    assert any(held in r.getMessage() and "which it was not handed" in r.getMessage()
               for r in caplog.records)


# ============================================================ (b) no piggyback

def test_a_live_message_with_rows_waiting_hands_only_itself(rig, reads, peers):
    """A flagged row and a row queued while cold both wait while a
    live message to the name goes alone."""
    reads[REVIEWER_Q] = cache.COLD
    peer = peers()
    cold = post(rig, [REVIEWER_Q], "while cold")
    row_for(rig, REVIEWER_Q, cold)
    reads[REVIEWER_Q] = cache.WARM
    flagged = post(rig, [REVIEWER_Q], "later", held=True)
    row_for(rig, REVIEWER_Q, flagged)
    live = post(rig, [REVIEWER_Q], "now")
    assert wait_until(lambda: live in peer.handed())
    peer.sync()
    assert peer.handed() == [live]
    assert peer.payloads()[0].get("held") is None
    assert rows(rig, REVIEWER_Q) == {cold, flagged}


def test_a_live_message_behind_a_row_left_unhandled_is_pushed_at_once(
        rig, reads, peers):
    """A turn leaves a digest unhandled and its row waits for the next release point. A
    warm send to the name meanwhile is pushed at once, as any live send is: it may
    reach the session before the older row. The row goes at the next release point."""
    reads[REVIEWER_Q] = cache.WARM
    peer = peers()
    first = post(rig, [REVIEWER_Q], "first")
    assert wait_until(lambda: first in peer.handed())
    peer.turn(unhandled=[first])
    assert rows(rig, REVIEWER_Q) == {first}
    live = post(rig, [REVIEWER_Q], "live, after it")
    assert wait_until(lambda: live in peer.handed())
    peer.sync()
    assert peer.handed() == [first, live], "pushed, not queued behind the row"
    assert peer.payloads()[1].get("held") is None
    assert first not in rig.daemon.bindings[REVIEWER_Q].delivered
    rig.clock.advance(5)
    peer.turn()
    assert peer.handed() == [first, live, first], "the row goes at the next release point"
    assert peer.payloads()[2].get("held") is True


# ============================================================ (c) the release table

#: The release table, one row each: (event, the read at it, what it releases).
RELEASE_TABLE = [
    ("ready startup", cache.COLD, "all"),
    ("ready clear", cache.COLD, "all"),
    ("ready compact", cache.COLD, "all"),
    ("ready resume", cache.WARM, "all"),
    ("ready resume", cache.COLD, "none"),
    ("ready fork", cache.WARM, "all"),
    ("ready fork", cache.COLD, "none"),
    ("ready other", cache.WARM, "all"),
    ("ready none", cache.WARM, "none"),
    ("turn", cache.WARM, "all"),
    ("turn", cache.COLD, "none"),
    ("turn hand-in-failed", cache.WARM, "none"),
    ("turn hand-in-failed", cache.COLD, "none"),
    ("turn none", cache.WARM, "none"),
    ("register", cache.WARM, "unflagged"),
    ("register", cache.COLD, "none"),
    ("relook", cache.WARM, "unflagged"),
    ("relook", cache.COLD, "none"),
    ("no kind", cache.WARM, "none"),
]


@pytest.mark.parametrize("kind", ["shim", "codex"], ids=["claude-shim", "harness"])
@pytest.mark.parametrize("event,read,releases", RELEASE_TABLE,
                         ids=[f"{e}-{r}" for e, r, _ in RELEASE_TABLE])
def test_the_release_table(rig, reads, peers, kind, event, read, releases):
    """One test per row of the release table, on the Claude shim and a harness double.
    Each name has a flagged row and an unflagged one (queued while cold, or while
    unbound for the register rows). `fork` and any other source read as resume; a
    `ready` with no source, a `turn` with no `handled` and an `activity` with no kind
    release nothing. A `relook` releases what a register does."""
    q = REVIEWER_Q if kind == "shim" else CODER_Q
    if event == "register":
        plain = post(rig, [q], "while away")
        flagged = post(rig, [q], "later", held=True)
        row_for(rig, q, plain)
        row_for(rig, q, flagged)
        reads[q] = read
        peer = peers(kind)
    else:
        reads[q] = cache.COLD
        peer = peers(kind)
        plain = post(rig, [q], "while cold")
        row_for(rig, q, plain)
        flagged = post(rig, [q], "later", held=True)
        row_for(rig, q, flagged)
        reads[q] = read
        verb, _, arg = event.partition(" ")
        if verb == "ready":
            peer.ready({"none": None, "other": "a-source-this-daemon-does-not-know"}
                       .get(arg, arg))
        elif event == "turn":
            peer.turn()
        elif event == "turn hand-in-failed":
            peer.turn(hand_in_failed=True, turned=False)
        elif event == "turn none":
            peer.activity(kind="turn", turned=True)
        elif event == "relook":
            peer.activity(kind="relook")
        else:
            peer.activity()
    peer.sync()
    expected = {"all": [plain, flagged], "unflagged": [plain], "none": []}[releases]
    assert peer.handed() == expected
    assert peer.held() == expected, "every release carries held: true"
    assert rows(rig, q) == {plain, flagged}, "a release deletes no row"


def test_a_failed_hand_in_settles_inside_an_earlier_turns_window_without_closing_it(
        rig, reads, peers):
    """A failed hand-in joins an earlier turn's exclusion set before its row waits.
    The earlier window stays open and its passing read hands the other row only."""
    reads[REVIEWER_Q] = cache.WARM
    peer = peers()
    failed = post(rig, [REVIEWER_Q], "the hand-in fails")
    assert wait_until(lambda: peer.handed() == [failed])
    reads[REVIEWER_Q] = cache.COLD
    other = post(rig, [REVIEWER_Q], "waits for the earlier turn")
    row_for(rig, REVIEWER_Q, other)
    peer.turn(turned=False)
    window = rig.daemon._windows[REVIEWER_Q]
    binding = rig.daemon.bindings[REVIEWER_Q]
    with rig.daemon._lock:
        binding.turned = False
        rig.daemon.turned_ids.discard(binding.session_id)
    peer.turn(unhandled=[failed], hand_in_failed=True, turned=False)
    assert rig.daemon._windows[REVIEWER_Q] is window and not window.closed
    assert failed in window.exclude
    assert binding.turned is False, "a failed hand-in is no evidence of a turn"
    reads[REVIEWER_Q] = cache.WARM
    rig.daemon._window_read(window)
    peer.sync()
    assert peer.handed() == [failed, other]
    assert rows(rig, REVIEWER_Q) == {failed, other}


# ============================================================ (d) re-hand

def test_a_handed_row_is_not_handed_again_until_named_unhandled(rig, reads, peers):
    """A second `turn` does not hand a row again. Named `unhandled`, it is
    not handed by the frame that reported it (its release runs before settle), and is
    handed at a release point after its first back-off."""
    reads[REVIEWER_Q] = cache.WARM
    peer = peers()
    held = post(rig, [REVIEWER_Q], "later", held=True)
    row_for(rig, REVIEWER_Q, held)
    peer.turn()
    assert peer.held() == [held]
    peer.turn()
    assert peer.held() == [held], "handed once"
    peer.turn(unhandled=[held])
    assert peer.held() == [held], "not by the frame that reported it"
    assert held not in rig.daemon.bindings[REVIEWER_Q].delivered
    assert rows(rig, REVIEWER_Q) == {held}
    rig.clock.advance(5)
    peer.turn()
    assert peer.held() == [held, held]


def test_an_unhandled_live_id_becomes_a_row_and_goes_at_the_next_release(rig, reads, peers):
    reads[REVIEWER_Q] = cache.WARM
    peer = peers()
    live = post(rig, [REVIEWER_Q], "now")
    assert wait_until(lambda: live in peer.handed())
    assert rows(rig, REVIEWER_Q) == set()
    peer.turn(unhandled=[live])
    assert rows(rig, REVIEWER_Q) == {live}
    assert record_rows(rig.record, REVIEWER_Q) == {live}
    assert peer.handed() == [live]
    peer.ready("compact")
    assert peer.handed() == [live]
    rig.clock.advance(5)
    peer.ready("compact")
    assert peer.handed() == [live, live] and peer.held() == [live]
    peer.turn(handled=[live])
    assert rows(rig, REVIEWER_Q) == set()


def test_unhandled_hands_wait_five_seconds_then_ten(rig, reads, peers):
    reads[REVIEWER_Q] = cache.WARM
    peer = peers()
    mid = post(rig, [REVIEWER_Q], "back off this hand")
    assert wait_until(lambda: peer.handed() == [mid])

    peer.turn(unhandled=[mid], hand_in_failed=True, turned=False)
    peer.ready("compact")
    rig.clock.advance(4.999)
    peer.ready("compact")
    assert peer.handed() == [mid]
    rig.clock.advance(0.001)
    peer.ready("compact")
    assert peer.handed() == [mid, mid]

    peer.turn(unhandled=[mid], hand_in_failed=True, turned=False)
    rig.clock.advance(9.999)
    peer.ready("compact")
    assert peer.handed() == [mid, mid]
    rig.clock.advance(0.001)
    peer.ready("compact")
    assert peer.handed() == [mid, mid, mid]


def test_a_relook_before_backoff_ends_releases_at_the_due_time(
        rig, reads, peers):
    reads[REVIEWER_Q] = cache.WARM
    peer = peers()
    mid = post(rig, [REVIEWER_Q], "release this when its backoff ends")
    assert wait_until(lambda: peer.handed() == [mid])

    peer.turn(unhandled=[mid], hand_in_failed=True, turned=False)
    rig.clock.advance(1)
    peer.activity(kind="relook")
    assert peer.handed() == [mid]

    rig.clock.advance(4)
    with rig.daemon._backoff_cond:
        rig.daemon._backoff_cond.notify_all()
    assert wait_until(lambda: peer.handed() == [mid, mid])


def test_a_backoff_timer_waits_when_the_session_has_gone_cold(
        rig, reads, peers, caplog):
    reads[REVIEWER_Q] = cache.WARM
    peer = peers()
    backed_off = post(rig, [REVIEWER_Q], "release this after its backoff")
    assert wait_until(lambda: peer.handed() == [backed_off])

    peer.turn(unhandled=[backed_off], hand_in_failed=True, turned=False)
    rig.clock.advance(1)
    peer.activity(kind="relook")
    assert peer.handed() == [backed_off]

    reads[REVIEWER_Q] = cache.COLD
    cold_held = post(rig, [REVIEWER_Q], "hold this while the session is cold")
    row_for(rig, REVIEWER_Q, cold_held)
    rig.clock.advance(4)
    with caplog.at_level(logging.INFO, logger="comms.daemon"):
        with rig.daemon._backoff_cond:
            rig.daemon._backoff_cond.notify_all()
        assert wait_until(lambda: "its cache reads cold" in caplog.text)

    assert peer.handed() == [backed_off]
    reads[REVIEWER_Q] = cache.WARM
    peer.ready("resume")
    assert peer.handed() == [backed_off, backed_off, cold_held]


def test_one_messages_backoff_does_not_hold_another_message(rig, reads, peers):
    reads[REVIEWER_Q] = cache.WARM
    peer = peers()
    backed_off = post(rig, [REVIEWER_Q], "this hand failed")
    assert wait_until(lambda: peer.handed() == [backed_off])
    peer.turn(unhandled=[backed_off], hand_in_failed=True, turned=False)

    reads[REVIEWER_Q] = cache.COLD
    ready = post(rig, [REVIEWER_Q], "this row is ready")
    row_for(rig, REVIEWER_Q, ready)
    reads[REVIEWER_Q] = cache.WARM
    peer.ready("resume")

    assert peer.handed() == [backed_off, ready]
    assert rows(rig, REVIEWER_Q) == {backed_off, ready}


def test_unhandled_hand_backoff_stops_growing_at_ten_minutes(rig, reads, peers):
    reads[REVIEWER_Q] = cache.WARM
    peer = peers()
    mid = post(rig, [REVIEWER_Q], "cap this backoff")
    assert wait_until(lambda: peer.handed() == [mid])
    peer.turn(unhandled=[mid])

    with rig.daemon._lock:
        key = (REVIEWER_Q, mid)
        hand = rig.daemon.unhandled_hands[key]
        rig.daemon.unhandled_hands[key] = type(hand)(
            count=1_000_000, handed_at=hand.handed_at)

    before = len(peer.handed())
    rig.clock.advance(599.999)
    peer.ready("compact")
    assert len(peer.handed()) == before
    rig.clock.advance(0.001)
    peer.ready("compact")
    assert len(peer.handed()) == before + 1


def test_an_answered_turn_clears_unhandled_hand_backoff(rig, reads, peers):
    reads[REVIEWER_Q] = cache.WARM
    peer = peers()
    mid = post(rig, [REVIEWER_Q], "the answer resets this")
    assert wait_until(lambda: peer.handed() == [mid])
    peer.turn(unhandled=[mid])

    peer.turn(**{"answered": True})

    assert peer.handed() == [mid, mid]


def test_a_pull_returns_a_backed_off_row_and_clears_its_count(
        rig, reads, peers, monkeypatch):
    """The connector's session pulls its own mail: a row in its back-off, even one
    launcher marks stuck, still fills the buffer its pull reads, and the pull clears
    the count."""
    from moxi import modules

    api = SimpleNamespace(stuck=lambda _: True)
    monkeypatch.setattr(modules, "load",
                        lambda name: SimpleNamespace(ok=True, api=api))
    reads[REVIEWER_Q] = cache.WARM
    peer = peers(adapter="connector")
    mid = post(rig, [REVIEWER_Q], "pull this whatever its back-off")
    assert wait_until(lambda: peer.handed() == [mid])
    key = (REVIEWER_Q, mid)
    with rig.daemon._lock:
        rig.daemon.unhandled_hands[key] = _UnhandledHand(count=3,
                                                         handed_at=rig.daemon.clock())

    # A pull whose answer was never written settles its digest unhandled, then makes
    # the release point that refills the buffer.
    peer.turn(unhandled=[mid])
    peer.turn()

    assert peer.handed() == [mid, mid]
    with rig.daemon._lock:
        assert key not in rig.daemon.unhandled_hands


def test_a_same_session_rebind_keeps_backoff_and_a_new_session_clears_it(
        rig, reads, peers):
    reads[REVIEWER_Q] = cache.WARM
    session_id = "same-session"
    peer = peers(session_id=session_id)
    mid = post(rig, [REVIEWER_Q], "session-bound backoff")
    assert wait_until(lambda: peer.handed() == [mid])
    peer.turn(unhandled=[mid])
    peer.close()

    same = peers(session_id=session_id)
    assert same.handed() == []
    same.close()

    replacement = peers(session_id="new-session")
    assert replacement.handed() == [mid]


def test_a_launcher_stuck_mark_holds_rows_logs_once_and_then_releases(
        rig, reads, peers, monkeypatch, caplog):
    from moxi import modules

    state = {"stuck": True}
    api = SimpleNamespace(stuck=lambda _: state["stuck"])
    monkeypatch.setattr(modules, "load",
                        lambda name: SimpleNamespace(ok=True, api=api))
    reads[REVIEWER_Q] = cache.COLD
    peer = peers()
    mid = post(rig, [REVIEWER_Q], "held while stuck")
    row_for(rig, REVIEWER_Q, mid)
    reads[REVIEWER_Q] = cache.WARM

    with caplog.at_level(logging.INFO, logger="comms.daemon"):
        peer.ready("resume")
        peer.ready("resume")
    holds = [record.getMessage() for record in caplog.records
             if "its session is marked stuck" in record.getMessage()]
    assert holds == [f"holding 1 message(s) for {REVIEWER_Q}: "
                     "its session is marked stuck"]
    assert peer.handed() == [] and rows(rig, REVIEWER_Q) == {mid}

    state["stuck"] = False
    peer.ready("resume")
    assert peer.handed() == [mid]


@pytest.mark.parametrize("launcher", ["absent", "read-error"])
def test_launcher_absence_or_read_error_leaves_the_backoff_as_the_only_hold(
        rig, reads, peers, monkeypatch, caplog, launcher):
    from moxi import modules

    if launcher == "absent":
        found = SimpleNamespace(ok=False, api=None)
    else:
        def stuck(session_id):
            assert session_id
            raise RuntimeError("launcher store busy")

        found = SimpleNamespace(ok=True, api=SimpleNamespace(stuck=stuck))
    monkeypatch.setattr(modules, "load", lambda name: found)
    reads[REVIEWER_Q] = cache.COLD
    peer = peers()
    mid = post(rig, [REVIEWER_Q], "launcher cannot hold this")
    row_for(rig, REVIEWER_Q, mid)
    reads[REVIEWER_Q] = cache.WARM

    with caplog.at_level(logging.WARNING, logger="comms.daemon"):
        peer.ready("resume")

    assert peer.handed() == [mid]
    if launcher == "read-error":
        assert "could not read whether launcher marks session" in caplog.text


@pytest.mark.parametrize("launcher", ["older", "busy"])
def test_an_unreadable_launcher_logs_once_while_a_row_backs_off(
        rig, reads, peers, monkeypatch, caplog, launcher):
    from moxi import modules

    if launcher == "older":
        api = SimpleNamespace()
    else:
        def stuck(session_id):
            assert session_id
            raise RuntimeError("launcher store busy")

        api = SimpleNamespace(stuck=stuck)
    monkeypatch.setattr(modules, "load",
                        lambda name: SimpleNamespace(ok=True, api=api))
    reads[REVIEWER_Q] = cache.WARM
    peer = peers()
    mid = post(rig, [REVIEWER_Q], "keep this in backoff")
    assert wait_until(lambda: peer.handed() == [mid])
    peer.turn(unhandled=[mid], hand_in_failed=True, turned=False)

    with caplog.at_level(logging.WARNING, logger="comms.daemon"):
        peer.ready("compact")
        peer.ready("compact")

    warnings = [record.getMessage() for record in caplog.records
                if "could not read whether launcher marks session" in record.getMessage()]
    assert len(warnings) == 1
    assert peer.handed() == [mid]


def test_an_unhandled_id_this_binding_was_not_handed_is_ignored(rig, reads, peers):
    reads[REVIEWER_Q] = cache.WARM
    peer = peers()
    other = post(rig, [SENTINEL_Q], "not for reviewer")
    row_for(rig, SENTINEL_Q, other)
    peer.turn(unhandled=[other])
    assert rows(rig, REVIEWER_Q) == set()


def test_unbind_queues_every_handed_id_not_handled(rig, reads, peers):
    """At unbind, every handed id the adapter did not name handled waits as a row.
    Of three handed ids, the middle one is handled (no row; the clamp keeps the
    cursor below the first, which still has its row), the other two wait."""
    reads[REVIEWER_Q] = cache.WARM
    peer = peers()
    first = post(rig, [REVIEWER_Q], "handed, never finished")
    handled = post(rig, [REVIEWER_Q], "handed and handled")
    last = post(rig, [REVIEWER_Q], "handed, never finished either")
    assert wait_until(lambda: peer.handed() == [first, handled, last])
    peer.turn(handled=[handled])
    assert cursor_of(REVIEWER_Q) is None or int(cursor_of(REVIEWER_Q)) < int(first)
    assert rows(rig, REVIEWER_Q) == set()
    peer.close()
    assert rows(rig, REVIEWER_Q) == {first, last}
    assert record_rows(rig.record, REVIEWER_Q) == {first, last}


# ============================================================ (e) the readers

def test_a_rescan_while_bound_hands_no_row_id(rig, reads, peers):
    """Rows wait for a release point: a rescan, which routes
    the record again as live, skips them, unflagged and flagged alike, on a warm read."""
    reads[REVIEWER_Q] = cache.COLD
    peer = peers()
    cold = post(rig, [REVIEWER_Q], "while cold")
    flagged = post(rig, [REVIEWER_Q], "later", held=True)
    row_for(rig, REVIEWER_Q, cold)
    row_for(rig, REVIEWER_Q, flagged)
    reads[REVIEWER_Q] = cache.WARM
    rig.daemon.rescan()
    peer.sync()
    assert peer.handed() == []
    assert rows(rig, REVIEWER_Q) == {cold, flagged}


def test_a_bind_replays_nothing_and_a_rescan_routes_what_routing_never_saw(
        rig, reads, peers, blocked):
    """Nothing is replayed from the record at a bind: mail routing never saw (posted
    under the block) waits for a rescan. The rescan makes the flagged message a row
    and delivers the unflagged one beside it, though later mail was routed first."""
    reads[REVIEWER_Q] = cache.WARM
    with blocked:
        flagged = post(rig, [REVIEWER_Q], "later", held=True)
        plain = post(rig, [REVIEWER_Q], "while routing was off")
    drain(rig)                                    # later mail raises the routed mark
    assert rows(rig, REVIEWER_Q) == set()
    peer = peers()
    assert peer.handed() == []
    rig.daemon.rescan()
    peer.sync()
    assert peer.handed() == [plain]
    assert peer.payloads()[0]["backlog"] is True and "held" not in peer.payloads()[0]
    assert rows(rig, REVIEWER_Q) == {flagged}
    # Both hold a row in the store: the flagged one waits, the rescanned one is handed.
    assert sorted(store_rows(REVIEWER_Q)) == [(flagged, REVIEWER_Q, "waiting"),
                                              (plain, REVIEWER_Q, "handed")]


def test_a_rescan_writes_no_row_at_or_below_the_cursor(rig, reads, peers, blocked):
    """Unbound: an id at or below the cursor gets no row from a rescan,
    one above it does. Bound: an id at or below the cursor is neither delivered nor
    queued."""
    with blocked:
        at = post(rig, [REVIEWER_Q], "handled before it unbound")
        above = post(rig, [REVIEWER_Q], "not yet")
    put_cursor(REVIEWER_Q, at)
    rig.daemon.rescan()
    assert rows(rig, REVIEWER_Q) == {above}
    reads[CODER_Q] = cache.WARM
    peer = peers("codex")
    with blocked:
        below = post(rig, [CODER_Q], "handled")
        flagged_below = post(rig, [CODER_Q], "handled too", held=True)
    put_cursor(CODER_Q, flagged_below)
    rig.daemon.rescan()
    peer.sync()
    assert below not in peer.handed()
    assert rows(rig, CODER_Q) == set()


# ============================================================ (f) failed hand-off

def closing(monkeypatch, conn) -> None:
    """`conn` reads as closing from now on, as when its peer went away between the
    routing decision and the hand-off; every other connection is untouched."""
    cls = type(conn)
    real = cls.closed
    monkeypatch.setattr(cls, "closed", property(
        lambda self: True if self is conn else real.fget(self)))


def test_a_failed_hand_off_is_a_row_the_next_binding_gets(rig, reads, peers, monkeypatch):
    """The connection is closing at the hand-off; the id leaves `delivered`
    and gets a row, and the name's next binding is handed it."""
    reads[REVIEWER_Q] = cache.WARM
    peer = peers()
    binding = rig.daemon.bindings[REVIEWER_Q]
    closing(monkeypatch, binding.conn)
    mid = post(rig, [REVIEWER_Q], "this one is lost on the wire")
    row_for(rig, REVIEWER_Q, mid)
    assert mid not in binding.delivered
    assert wait_until(lambda: record_rows(rig.record, REVIEWER_Q) == {mid})
    peer.close()
    again = peers()
    assert again.held() == [mid]


def test_a_failed_hand_off_to_an_agent_n_writes_no_row(rig, reads, peers, monkeypatch):
    auto = Peer(rig,  name=None)
    try:
        reads[auto.q] = cache.WARM
        binding = rig.daemon.bindings[auto.q]
        closing(monkeypatch, binding.conn)
        post(rig, [auto.q], "to an agent-N")
        drain(rig)
        assert rows(rig, auto.q) == set()
    finally:
        auto.client.close()


# ============================================================ (g) the trim

def _age(rig, mid, days) -> None:
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(rig.clock() - days * 86400))
    rig.age_message(mid, stamp)


def test_the_trim_keeps_every_queued_message_past_retention(rig, reads, peers,
                                                            monkeypatch):
    """The record keeps
    every message with a row whatever its age. Both of the trim's guards: the record's
    own (a row in the `queue` table keeps its message even when the daemon passes no
    `keep`), and the daemon's `keep` (a row whose record write has not landed yet)."""
    if rig.backend != "local":
        pytest.skip("only the local record trims; the mock keeps every message")
    rig.record.retain_days = 90
    offline = post(rig, [REVIEWER_Q], "for a name away 200 days")
    flagged = post(rig, [SENTINEL_Q], "later", held=True)
    plain = post(rig, [], raw="prose nobody waits for")
    row_for(rig, REVIEWER_Q, offline)
    row_for(rig, SENTINEL_Q, flagged)
    for mid in (offline, flagged, plain):
        _age(rig, mid, 200)
    assert rig.record.trim(keep=()) == 1
    assert rig.record.get_message(offline) is not None
    assert rig.record.get_message(flagged) is not None
    assert rig.record.get_message(plain) is None
    # A row only in memory: its write to the books failed.
    def disk_full(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(rig.daemon.books, "add", disk_full)
    unwritten = post(rig, [REVIEWER_Q], "its row is not in the record yet")
    row_for(rig, REVIEWER_Q, unwritten)
    assert unwritten not in record_rows(rig.record, REVIEWER_Q)
    _age(rig, unwritten, 200)
    rig.daemon.trim_record()
    assert rig.record.get_message(unwritten) is not None


def test_the_mock_record_has_no_trim():
    """The trim's other backend: the in-memory double keeps every message, so a row's
    message can only be lost from a local record."""
    from moxi_comms.mock_record import MockRecord
    assert not hasattr(MockRecord, "trim")


# ============================================================ (h) the Claude shim, end to end

class Frames:
    """Every `activity` frame the daemon handles, with the frame's identity's cursor as
    it stood when the frame arrived. A `turn_ended` is kept as kind `turn`, with the
    message ids its digests held (`handled_ids`, `unhandled_ids`)."""

    def __init__(self):
        self.seen: list = []

    def of(self, q, **match):
        return [f for f, _ in self.seen
                if f.get("identity") == q and all(f.get(k) == v for k, v in match.items())]


#: The adapter methods that were one `activity` frame, and the `kind` each one carried.
_KINDS = {"activity": None, "turn_ended": "turn", "ready": "ready", "look": "look"}


@pytest.fixture
def frames(rig, monkeypatch):
    seen = Frames()
    methods = rig.daemon._methods

    def watched(method, real):
        def handle(conn, params):
            frame = dict(params)
            if _KINDS[method] is not None:
                frame["kind"] = _KINDS[method]
            if method == "turn_ended":
                for key in ("handled", "unhandled"):
                    frame[f"{key}_ids"] = digest_ids(frame.get(key) or ())
            seen.seen.append((frame, cursor_of(str(frame.get("identity")))))
            return real(conn, params)
        return handle

    for method in _KINDS:
        monkeypatch.setitem(methods, method, watched(method, methods[method]))
    return seen


def test_the_idle_tick_flushes_live_mail_and_releases_no_row(rig, frames):
    """A live message to an idle warm shim with a flagged row is flushed by
    the idle tick; the tick's frame carries no kind; the row is not handed; the next real
    Stop releases it."""
    peer = ShimPeer(rig, **REVIEWER)
    shim = peer.shim
    held = post(rig, [REVIEWER_Q], "later", held=True)
    row_for(rig, REVIEWER_Q, held)
    live = post(rig, [REVIEWER_Q], "now")
    assert wait_until(lambda: [p["message_id"] for p in shim.queue] == [live])
    before = len(frames.of(REVIEWER_Q))
    shim.on_turn_boundary(idle=True)
    peer.sync()
    tick = frames.of(REVIEWER_Q)[before:]
    assert tick and all("kind" not in f for f in tick), tick
    assert shim.queue == [] and "now" in shim.injected[-1]
    assert rows(rig, REVIEWER_Q) == {held}
    assert held not in rig.daemon.bindings[REVIEWER_Q].delivered
    shim.on_turn_boundary()                      # the real Stop
    peer.sync()
    (turn,) = frames.of(REVIEWER_Q, kind="turn")
    assert turn["handled_ids"] == [live]
    assert held in rig.daemon.bindings[REVIEWER_Q].delivered, "the Stop released it"
    assert wait_until(lambda: any(f"msg {held}" in t for t in shim.injected)
                      or held in [p["message_id"] for p in shim.queue])


def test_a_ready_before_the_register_goes_after_it_once(rig, frames):
    """A SessionStart that comes before the shim is bound is sent
    right after the register answer, once; its `startup` releases the flagged row a
    register holds."""
    held = post(rig, [REVIEWER_Q], "later", held=True)
    row_for(rig, REVIEWER_Q, held)
    shim = rig.shim(**REVIEWER, start=False)
    shim.notify_ready("startup")
    shim.start()
    assert wait_until(lambda: [p["message_id"] for p in shim.queue] == [held])
    shim._client.call("max_id")
    assert len(frames.of(REVIEWER_Q, kind="ready")) == 1
    assert frames.of(REVIEWER_Q, kind="ready")[0]["source"] == "startup"
    assert all(p.get("held") is True for p in shim.queue)


def _clamp_setup(rig, blocked):
    """A live id L handed to the shim below a digest H in flight: L is posted with
    routing off (no row, not handed), H is a flagged row released by a `clear` and
    injected, then a rescan hands L while H's turn runs."""
    peer = ShimPeer(rig, **REVIEWER)
    shim = peer.shim
    with blocked:
        low = post(rig, [REVIEWER_Q], "the lower, live id")
    high = post(rig, [REVIEWER_Q], "the higher, released row", held=True)
    row_for(rig, REVIEWER_Q, high)
    assert int(low) < int(high)
    peer.ready("clear")
    assert [p["message_id"] for p in shim.queue] == [high]
    shim._flush()                                    # H in flight
    rig.daemon.rescan()                              # hands L
    assert wait_until(lambda: [p["message_id"] for p in shim.queue] == [low])
    shim.on_turn_boundary()                          # H completes; L is injected
    peer.sync()
    return peer, low, high


def test_the_clamp_keeps_the_cursor_below_a_held_live_id_and_unbind_queues_it(
        rig, frames, blocked):
    """The turn's cursor stops below L; the shim dies;
    L is a row at unbind."""
    peer, low, high = _clamp_setup(rig, blocked)
    assert cursor_of(REVIEWER_Q) is None or int(cursor_of(REVIEWER_Q)) < int(low)
    assert low not in rows(rig, REVIEWER_Q)
    peer.shim.die_mid_turn()
    wait_until(lambda: REVIEWER_Q not in rig.daemon.bindings)
    assert rows(rig, REVIEWER_Q) == {low}


def test_the_clamps_high_water_mark_reaches_the_earlier_digest(rig, frames, blocked):
    """Once L completes, the cursor reaches H, the highest id acked so far, though the
    ack that moved it handled only L. H has no row and is not routed again."""
    peer, low, high = _clamp_setup(rig, blocked)
    peer.shim.on_turn_boundary()                     # L completes
    peer.sync()
    assert cursor_of(REVIEWER_Q) == high
    assert rows(rig, REVIEWER_Q) == set() and record_rows(rig.record, REVIEWER_Q) == set()
    code, out = rig.cli(["explain", REVIEWER_Q, high], name="planner", scope="proj-a")
    assert code == 0 and "cursor-already-past-it" in out, out
    rig.daemon.rescan()
    peer.sync()
    assert rows(rig, REVIEWER_Q) == set()
    assert [p["message_id"] for p in peer.shim.queue] == []


def test_the_daemon_moves_the_cursor_at_the_shims_turn_end(rig, frames):
    """The shim writes no cursor: when the daemon reads its turn end the name has
    none, and the ack moves it to the digest's id, as the answer says."""
    peer = ShimPeer(rig, **REVIEWER)
    shim = peer.shim
    live = post(rig, [REVIEWER_Q], "now")
    assert wait_until(lambda: [p["message_id"] for p in shim.queue] == [live])
    shim._flush()
    shim.on_turn_boundary()
    peer.sync()
    reported = [(f, c) for f, c in frames.seen
                if f.get("identity") == REVIEWER_Q and f.get("kind") == "turn"
                and live in f["handled_ids"]]
    assert reported, frames.seen
    assert all(c is None for _, c in reported)
    assert cursor_of(REVIEWER_Q) == live


# ============================================================ (j) the send's cold-at

def _cold_at_cases(now):
    """(label, line zero's cold-at for a one-tag line or None, delivered?)"""
    return [("ahead", (now + 600,), True),
            ("dash", (machine_line.COLD_AT_LIVE,), True),
            ("equal", (now,), False),
            ("behind", (now - 1,), False),
            ("no token", None, False)]


@pytest.mark.parametrize("failure", ["unknown", "raises"])
def test_an_unknown_read_at_live_routing_is_decided_by_the_cold_at(rig, reads, peers,
                                                                  failure):
    """On an `unknown` read (or a read that raised) a message
    whose cold-at for the recipient is `-` or ahead of the daemon's clock goes live; one
    at or behind the clock, or with no token, gets a row. The value is the one at the
    recipient's position on line zero."""
    now = whole_seconds(rig)
    reads[REVIEWER_Q] = cache.WARM
    peer = peers()
    reads[REVIEWER_Q] = (cache.UNKNOWN if failure == "unknown"
                         else RuntimeError("the read blew up"))
    ids = {label: post(rig, [REVIEWER_Q], label, cold_at=cold_at)
           for label, cold_at, _ in _cold_at_cases(now)}
    second = post(rig, [SENTINEL_Q, REVIEWER_Q], "second tag",
                  cold_at=(machine_line.COLD_AT_LIVE, now - 1))
    drain(rig)
    peer.sync()
    live = [ids[label] for label, _, go in _cold_at_cases(now) if go]
    waiting = {ids[label] for label, _, go in _cold_at_cases(now) if not go}
    assert peer.handed() == live
    assert rows(rig, REVIEWER_Q) == waiting | {second}


@pytest.mark.parametrize("failure", ["unknown", "raises"])
def test_an_unknown_read_at_a_rescan_splits_one_batch_by_cold_at(rig, reads, peers,
                                                                 blocked, failure):
    """The same cases found by a rescan in one batch split the same way."""
    now = whole_seconds(rig)
    reads[REVIEWER_Q] = cache.WARM
    peer = peers()
    with blocked:
        ids = {label: post(rig, [REVIEWER_Q], label, cold_at=cold_at)
               for label, cold_at, _ in _cold_at_cases(now)}
    reads[REVIEWER_Q] = (cache.UNKNOWN if failure == "unknown"
                         else RuntimeError("the read blew up"))
    rig.daemon.rescan()
    peer.sync()
    live = [ids[label] for label, _, go in _cold_at_cases(now) if go]
    waiting = {ids[label] for label, _, go in _cold_at_cases(now) if not go}
    assert peer.handed() == live
    assert all(p["backlog"] is True and "held" not in p for p in peer.payloads())
    assert rows(rig, REVIEWER_Q) == waiting


def test_a_known_read_decides_alone_whatever_the_cold_at(rig, reads, peers):
    now = whole_seconds(rig)
    reads[REVIEWER_Q] = cache.COLD
    peer = peers()
    ahead = post(rig, [REVIEWER_Q], "cold, cold-at ahead", cold_at=(now + 600,))
    dash = post(rig, [REVIEWER_Q], "cold, dash", cold_at=(machine_line.COLD_AT_LIVE,))
    row_for(rig, REVIEWER_Q, ahead)
    row_for(rig, REVIEWER_Q, dash)
    reads[REVIEWER_Q] = cache.WARM
    behind = post(rig, [REVIEWER_Q], "warm, cold-at behind", cold_at=(now - 600,))
    bare = post(rig, [REVIEWER_Q], "warm, no token")
    assert wait_until(lambda: peer.handed() == [behind, bare])
    assert rows(rig, REVIEWER_Q) == {ahead, dash}


def test_a_dash_never_expires(rig, reads, peers, blocked):
    """`-` has no time. Live, a year on, an `unknown`
    read still delivers it; found by a rescan a month after the send, too."""
    reads[REVIEWER_Q] = cache.UNKNOWN
    with blocked:
        old = post(rig, [REVIEWER_Q], "sent a month ago", cold_at=(machine_line.COLD_AT_LIVE,))
    rig.clock.advance(30 * 86400)
    peer = peers()
    assert peer.handed() == []
    rig.daemon.rescan()
    peer.sync()
    assert peer.handed() == [old]
    rig.clock.advance(365 * 86400)
    live = post(rig, [REVIEWER_Q], "a year on", cold_at=(machine_line.COLD_AT_LIVE,))
    assert wait_until(lambda: live in peer.handed())
    assert rows(rig, REVIEWER_Q) == set()


def test_release_points_read_no_cold_at(rig, reads, peers):
    """A row whose message carries a cold-at ahead waits through a
    `turn` whose read is `unknown`; a `ready source=clear` releases it."""
    now = whole_seconds(rig)
    reads[REVIEWER_Q] = cache.COLD
    peer = peers()
    mid = post(rig, [REVIEWER_Q], "cold-at ahead", cold_at=(now + HOUR,))
    row_for(rig, REVIEWER_Q, mid)
    reads[REVIEWER_Q] = cache.UNKNOWN
    peer.turn()
    peer.ready("resume")
    assert peer.handed() == []
    peer.ready("clear")
    assert peer.held() == [mid]


# ============================================================ (k) adapters started before the deploy

@pytest.mark.parametrize("kind", ["claude-shim", "codex"])
def test_an_older_adapter_gets_rows_queued_while_cold_only_at_a_register(
        rig, reads, peers, kind):
    """An adapter started before the deploy sends `turn` with no
    `handled` and `ready` with no `source`. Unflagged mail queued while it was cold waits
    through both, as flagged mail does, and goes at its next register on a passing read;
    the flagged row still waits for a binding of the current code."""
    q = REVIEWER_Q if kind == "claude-shim" else CODER_Q
    reads[q] = cache.COLD
    old = peers(kind)
    cold = post(rig, [q], "while cold")
    flagged = post(rig, [q], "later", held=True)
    row_for(rig, q, cold)
    row_for(rig, q, flagged)
    reads[q] = cache.WARM
    old.activity(kind="turn", turned=True)       # its turns carry no `handled`
    old.activity(kind="ready")                   # its SessionStart carries no `source`
    assert old.handed() == []
    assert rows(rig, q) == {cold, flagged}
    old.close()
    again = peers(kind)                          # the reconnect
    assert again.held() == [cold]
    again.activity(kind="turn", turned=True)
    assert again.held() == [cold], "its turn deletes nothing and releases nothing"
    assert rows(rig, q) == {cold, flagged}


def test_a_turn_with_no_handled_deletes_no_handed_row(rig, reads, peers):
    """A `turn` with no `handled` settles nothing, whatever else it says."""
    reads[REVIEWER_Q] = cache.WARM
    peer = peers()
    held = post(rig, [REVIEWER_Q], "later", held=True)
    row_for(rig, REVIEWER_Q, held)
    peer.ready("startup")
    assert peer.held() == [held]
    peer.activity(kind="turn", turned=True, unhandled=[held])
    assert rows(rig, REVIEWER_Q) == {held}
    assert held in rig.daemon.bindings[REVIEWER_Q].delivered


# ============================================================ (l) a row whose message is gone

def _lose(rig, mid) -> None:
    """Take a message out of the record by hand."""
    if rig.backend == "local":
        with rig.record._write() as conn:
            conn.execute("DELETE FROM messages WHERE id = ?", (int(mid),))
    else:
        with rig.record._txn(write=True) as st:
            st.messages = [m for m in st.messages if m["id"] != str(mid)]


def _garble(rig, mid) -> None:
    """Make a message's line zero something no parser reads, by hand."""
    if rig.backend == "local":
        with rig.record._write() as conn:
            conn.execute("UPDATE messages SET content = ? WHERE id = ?",
                         ("not a machine line any more", int(mid)))
    else:
        with rig.record._txn(write=True) as st:
            for m in st.messages:
                if m["id"] == str(mid):
                    m["content"] = "not a machine line any more"


@pytest.mark.parametrize("damage", [_lose, _garble], ids=["gone", "unparseable"])
def test_a_row_whose_message_the_record_lost_is_kept_skipped_and_logged_once(
        rig, reads, peers, caplog, damage):
    """A row is deleted only on `handled`. A row whose message a hand-damaged record no longer has (or no longer
    parses) is skipped at every release point and kept, the rows beside it go out, and
    the daemon log says so once."""
    reads[REVIEWER_Q] = cache.COLD
    peer = peers()
    lost = post(rig, [REVIEWER_Q], "the record will lose this")
    kept = post(rig, [REVIEWER_Q], "this one stays")
    row_for(rig, REVIEWER_Q, lost)
    row_for(rig, REVIEWER_Q, kept)
    damage(rig, lost)
    with caplog.at_level(logging.WARNING, logger="comms.daemon"):
        peer.ready("clear")
        peer.ready("compact")
        reads[REVIEWER_Q] = cache.WARM
        peer.turn()
    assert peer.held() == [kept]
    assert rows(rig, REVIEWER_Q) == {lost, kept}
    assert record_rows(rig.record, REVIEWER_Q) == {lost, kept}
    said = [r for r in caplog.records if lost in r.getMessage()]
    assert len(said) == 1 and said[0].levelno == logging.WARNING, said
    assert "its row stays" in said[0].getMessage()
    peer.turn(handled=[kept])
    assert rows(rig, REVIEWER_Q) == {lost}
