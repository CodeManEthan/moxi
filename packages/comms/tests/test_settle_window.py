"""A turn end is a release point that stays open
for a bounded settle window after its frame, not an instant.

A `turn` frame's first read can come before the harness has written the turn (Claude Code
drains its transcript writes on a 100 ms timer), so the turn that warmed a cold cache read
cold at its own end and its held mail waited for the turn after. The daemon now re-reads
at `RELEASE_SETTLE_STEPS` after a frame whose first read does not pass, whatever the queue
holds, and releases every row then queued for the name at the first read that passes,
except the ids the frame reported `unhandled`. A newer `turn` of the binding, or the
binding's end, closes a window early; a `look`, `ready` or register does not.

The daemon's read is cache's seam (`cache.clock_state`), stood in for per name by the
`seam` fixture. Tests can change what it returns between reads or after a set number
of reads. Some tests use a real transcript.
"""

from __future__ import annotations

import json
import logging
import threading
import time

import pytest
from conftest import assistant_line, queued, wait_until, write_transcript
from test_queue import HOUR, REVIEWER_Q, Peer, peers, post, row_for, rows  # noqa: F401

from moxi_comms import cache, daemon as daemon_mod

#: A window that runs out in a fraction of a second, for the tests that wait it out.
SHORT_STEPS = (0.05, 0.1, 0.2)


class Seam:
    """`cache.clock_state` per qualified name: a kind, or a callable of no arguments that
    returns one (read at each call). Every call for a name in the table is recorded as
    (name, monotonic time, thread name), and a call whose kind passes also in `passed`."""

    def __init__(self):
        self.table: dict = {}
        self.notes: dict = {}
        self.calls: list = []
        #: The name of each call whose kind is in `cache.PASSING`, in call order.
        self.passed: list = []
        #: Run inside a read, after its kind is decided and before it returns.
        self.during: dict = {}

    def cold_until(self, q: str, t: float) -> None:
        """`q` reads cold until monotonic time `t`, warm from then on."""
        self.table[q] = lambda: cache.COLD if time.monotonic() < t else cache.WARM

    def cold_for(self, q: str, n: int) -> None:
        """`q` reads cold for its next `n` reads, warm from then on, however late they
        come."""
        left = [n]

        def kind():
            if left[0] > 0:
                left[0] -= 1
                return cache.COLD
            return cache.WARM

        self.table[q] = kind

    def reads(self, q: str, *, include_window: bool = True) -> int:
        return sum(
            1 for name, _, thread_name in self.calls
            if name == q and (include_window or not thread_name.endswith(" (_window_loop)"))
        )


@pytest.fixture
def seam(monkeypatch):
    s = Seam()
    real = cache.clock_state

    def clock_state(adapter, session_id, **kw):
        q = kw.get("name")
        entry = s.table.get(q)
        if entry is None:
            return real(adapter, session_id, **kw)
        kind = entry() if callable(entry) else entry
        s.calls.append((q, time.monotonic(), threading.current_thread().name))
        if kind in cache.PASSING:
            s.passed.append(q)
        hook = s.during.get(q)
        if hook is not None:
            hook()
        notes = s.notes.get(q)
        if kind == cache.WARM:
            return cache.Clock(cache.WARM, age_s=1.0, ttl_s=HOUR, notes=notes)
        if kind == cache.COLD:
            return cache.Clock(cache.COLD, age_s=2 * HOUR, ttl_s=HOUR,
                               notes=notes)
        return cache.Clock(kind, notes=notes)

    monkeypatch.setattr(cache, "clock_state", clock_state)
    return s


def released_lines(caplog, q=REVIEWER_Q) -> list:
    return [r.getMessage() for r in caplog.records
            if r.getMessage().startswith("released ") and r.getMessage().endswith(q)]


def still_lines(caplog, q=REVIEWER_Q) -> list:
    return [r.getMessage() for r in caplog.records
            if r.getMessage().startswith(f"release for {q}: its cache still reads")]


# ------------------------------------------------------------------ the window releases

def test_a_cold_turn_end_releases_at_the_windows_first_passing_read(
        rig, seam, peers, caplog):
    """The frame reads cold and leaves the row held. Once the name warms, the window's
    first passing read hands the row `held: true` and logs the release."""
    seam.table[REVIEWER_Q] = cache.COLD
    peer = peers()
    held = post(rig, [REVIEWER_Q], "for your next turn", held=True)
    row_for(rig, REVIEWER_Q, held)
    with caplog.at_level(logging.INFO, logger="comms.daemon"):
        peer.turn()
        assert peer.held() == [], "the frame's own read was cold"
        seam.table[REVIEWER_Q] = cache.WARM
        assert wait_until(lambda: peer.held() == [held])
        # The daemon hands the row, flushes, and only then logs the release.
        assert wait_until(lambda: released_lines(caplog), timeout=2.0)
    assert released_lines(caplog) == [f"released 1 queued message(s) to {REVIEWER_Q}"]
    assert rows(rig, REVIEWER_Q) == {held}, "a release deletes no row"


def test_the_real_claude_reader_releases_once_the_turn_reaches_the_transcript(
        rig, peers):
    """The same against the real Claude reader: the session's transcript holds only a
    request two hours old when the frame arrives, and the turn's assistant line is
    appended 150 ms after it."""
    peer = peers()
    sid = rig.daemon.bindings[REVIEWER_Q].session_id
    path = write_transcript(sid, 2 * HOUR)
    held = post(rig, [REVIEWER_Q], "for your next turn", held=True)
    row_for(rig, REVIEWER_Q, held)
    peer.turn()
    assert peer.held() == [], "the transcript did not hold the turn yet"
    time.sleep(0.15)
    with path.open("a") as fh:
        fh.write(json.dumps(assistant_line(0)) + "\n")
    assert wait_until(lambda: peer.held() == [held], timeout=2.0)


def test_a_send_queued_cold_inside_a_window_on_an_empty_queue_goes_at_its_pass(
        rig, seam, peers):
    """The frame finds the queue empty. A send then reads cold and queues a row. Once
    the name warms, the window's first passing read hands the row `held: true`."""
    seam.table[REVIEWER_Q] = cache.COLD
    peer = peers()
    peer.turn()
    mid = post(rig, [REVIEWER_Q], "while the record lags")
    row_for(rig, REVIEWER_Q, mid)
    seam.table[REVIEWER_Q] = cache.WARM
    assert wait_until(lambda: peer.held() == [mid])


def test_a_send_after_the_record_reads_warm_goes_live(rig, seam, peers):
    """A send after the window's first warm read is handed live and never queued."""
    seam.table[REVIEWER_Q] = cache.COLD
    peer = peers()
    seam.cold_for(REVIEWER_Q, 1)
    peer.turn()
    assert wait_until(lambda: REVIEWER_Q in seam.passed)
    mid = post(rig, [REVIEWER_Q], "after the record caught up")
    assert wait_until(lambda: peer.handed() == [mid])
    assert peer.payloads()[0].get("held") is None
    assert rows(rig, REVIEWER_Q) == set()


def test_a_held_send_after_the_window_passed_waits_for_the_next_turn_end(
        rig, seam, peers):
    """A `[held]` send takes no gate read and always queues: after a window that passed it
    waits for the next turn end, which is what `[held]` means. The send goes only once
    the seam has recorded a passing read and the window's release has run. The frame's
    read is cold and the window's reads warm by count, however late each comes."""
    seam.table[REVIEWER_Q] = cache.COLD
    peer = peers()
    releases = []
    real_release = rig.daemon._release

    def release(binding, **kw):
        try:
            return real_release(binding, **kw)
        finally:
            releases.append(binding.qualified)

    rig.daemon._release = release
    seam.cold_for(REVIEWER_Q, 1)
    peer.turn()
    assert wait_until(lambda: REVIEWER_Q in seam.passed and REVIEWER_Q in releases), (
        "the window made no passing read, or its release did not run")
    assert REVIEWER_Q not in rig.daemon._windows, "the window that passed is closed"
    assert seam.reads(REVIEWER_Q) >= 2
    held = post(rig, [REVIEWER_Q], "next turn", held=True)
    row_for(rig, REVIEWER_Q, held)
    time.sleep(0.3)
    assert peer.handed() == []
    peer.turn()
    assert peer.held() == [held]


def test_a_read_that_stays_cold_releases_nothing_and_says_so_once(
        rig, seam, peers, caplog, monkeypatch):
    """The window runs out with no passing read: nothing is released, one line names the
    binding, the last read and the window's length, and the row still waits."""
    monkeypatch.setattr(daemon_mod, "RELEASE_SETTLE_STEPS", SHORT_STEPS, raising=False)
    seam.table[REVIEWER_Q] = cache.COLD
    peer = peers()
    held = post(rig, [REVIEWER_Q], "for your next turn", held=True)
    row_for(rig, REVIEWER_Q, held)
    with caplog.at_level(logging.INFO, logger="comms.daemon"):
        peer.turn()
        assert wait_until(lambda: still_lines(caplog), timeout=2.0)
        time.sleep(0.3)
    assert peer.handed() == []
    assert still_lines(caplog) == [
        f"release for {REVIEWER_Q}: its cache still reads cold for 1h (last request 2h "
        "ago) 0.2s after the turn ended; the rows wait for the next release point"]
    assert seam.reads(REVIEWER_Q) == 1 + len(SHORT_STEPS)
    waits = [r for r in caplog.records
             if r.getMessage().startswith(f"release for {REVIEWER_Q} waits")]
    assert len(waits) == 1, "the window's own reads log only its closing line"
    assert rows(rig, REVIEWER_Q) == {held}


# ------------------------------------------------------------------ what closes a window

def test_the_window_never_hands_an_id_its_frame_reported_unhandled(rig, seam, peers):
    """A is handed live; B waits as a held row. The cold frame reports A
    `unhandled`; the window's release hands B and not A, which waits for the next release
    point as `_settle` says."""
    seam.table[REVIEWER_Q] = cache.WARM
    peer = peers()
    a = post(rig, [REVIEWER_Q], "live")
    assert wait_until(lambda: peer.handed() == [a])
    b = post(rig, [REVIEWER_Q], "later", held=True)
    row_for(rig, REVIEWER_Q, b)
    seam.table[REVIEWER_Q] = cache.COLD
    peer.turn(unhandled=[a])
    assert rows(rig, REVIEWER_Q) == {a, b}
    seam.table[REVIEWER_Q] = cache.WARM
    assert wait_until(lambda: peer.held() == [b])
    time.sleep(0.6)
    assert peer.held() == [b]
    rig.clock.advance(5)
    peer.turn()
    assert peer.held() == [b, a]


def test_a_newer_turn_closes_the_window_and_the_row_goes_once(rig, seam, peers):
    """A second cold `turn` 100 ms into the window closes it and opens its
    own; the row is handed once, and the closed window reads no more."""
    seam.table[REVIEWER_Q] = cache.COLD
    peer = peers()
    held = post(rig, [REVIEWER_Q], "for your next turn", held=True)
    row_for(rig, REVIEWER_Q, held)
    seam.cold_until(REVIEWER_Q, time.monotonic() + 0.3)
    peer.turn()
    time.sleep(0.1)
    peer.turn()
    assert wait_until(lambda: peer.held() == [held], timeout=2.0)
    time.sleep(1.2)
    assert peer.held() == [held]
    # the two frames' reads and the second window's first (at 350 ms, warm)
    assert seam.reads(REVIEWER_Q) == 3


def test_a_newer_turn_whose_read_passes_closes_the_old_window(rig, seam, peers):
    """The second `turn` 100 ms into the window reads warm: it releases at once and opens
    no window of its own, so only its own close can stop the first window. After it,
    the first window makes no more reads."""
    seam.table[REVIEWER_Q] = cache.COLD
    peer = peers()
    held = post(rig, [REVIEWER_Q], "for your next turn", held=True)
    row_for(rig, REVIEWER_Q, held)
    peer.turn()
    time.sleep(0.1)
    seam.table[REVIEWER_Q] = cache.WARM
    peer.turn()
    assert peer.held() == [held]
    reads = seam.reads(REVIEWER_Q)
    time.sleep(1.2)
    assert seam.reads(REVIEWER_Q) == reads, "the first window kept reading"
    assert peer.held() == [held]


def test_a_cold_look_inside_the_window_does_not_close_it(rig, seam, peers):
    """A cold `look` releases nothing; warming the name later lets the still-open
    window hand the row."""
    seam.table[REVIEWER_Q] = cache.COLD
    peer = peers()
    held = post(rig, [REVIEWER_Q], "for your next turn", held=True)
    row_for(rig, REVIEWER_Q, held)
    peer.turn()
    reads = seam.reads(REVIEWER_Q, include_window=False)
    peer.activity(kind="look")
    assert seam.reads(REVIEWER_Q, include_window=False) == reads + 1, (
        "the look did not read the cold name once")
    assert peer.held() == []
    seam.table[REVIEWER_Q] = cache.WARM
    assert wait_until(lambda: peer.held() == [held])


def test_a_window_hands_nothing_once_its_binding_is_gone(rig, seam, peers):
    """The old binding ends while the name still reads cold. The name binds again and
    warms. The old window hands nothing to either binding, and the held row waits for
    the new binding's own turn end."""
    seam.table[REVIEWER_Q] = cache.COLD
    old = peers()
    held = post(rig, [REVIEWER_Q], "for your next turn", held=True)
    row_for(rig, REVIEWER_Q, held)
    old.turn()
    old.close()
    new = peers()
    seam.table[REVIEWER_Q] = cache.WARM
    time.sleep(1.2)
    assert old.handed() == [] and new.handed() == []
    assert rows(rig, REVIEWER_Q) == {held}
    new.turn()
    assert new.held() == [held]


def test_a_frame_whose_first_read_passes_opens_no_window(rig, seam, peers):
    seam.table[REVIEWER_Q] = cache.COLD
    peer = peers()
    held = post(rig, [REVIEWER_Q], "for your next turn", held=True)
    row_for(rig, REVIEWER_Q, held)
    seam.table[REVIEWER_Q] = cache.WARM
    seam.calls.clear()
    peer.turn()
    assert peer.held() == [held]
    time.sleep(0.6)
    assert seam.reads(REVIEWER_Q) == 1


def test_a_reads_notes_are_logged_for_the_frame_and_not_per_window_read(
        rig, seam, peers, caplog):
    seam.table[REVIEWER_Q] = cache.COLD
    seam.notes[REVIEWER_Q] = ["cache clock: a note about this read"]
    peer = peers()
    held = post(rig, [REVIEWER_Q], "for your next turn", held=True)
    row_for(rig, REVIEWER_Q, held)
    caplog.clear()
    with caplog.at_level(logging.INFO, logger="comms.daemon"):
        seam.cold_for(REVIEWER_Q, 3)
        peer.turn()
        assert wait_until(lambda: peer.held() == [held])
    assert seam.reads(REVIEWER_Q) == 4
    notes = [r for r in caplog.records
             if r.getMessage() == "cache clock: a note about this read"]
    assert len(notes) == 1


# ------------------------------------------------------------------ the send that races the pass

def test_a_send_read_cold_before_the_pass_and_queued_after_it_is_not_left_behind(
        rig, seam, peers):
    """The send's gate read begins while
    the record still lags and reads cold, but its row would be queued only after the
    window's passing read has released. The send reads once more and goes live; nothing
    waits."""
    seam.table[REVIEWER_Q] = cache.COLD
    peer = peers()
    released = threading.Event()
    real_release = rig.daemon._release

    def release(binding, **kw):
        try:
            return real_release(binding, **kw)
        finally:
            released.set()

    rig.daemon._release = release
    routing = threading.local()
    real_route = rig.daemon._route_recipients

    def route(*a, **kw):
        routing.on = True
        try:
            return real_route(*a, **kw)
        finally:
            routing.on = False

    rig.daemon._route_recipients = route
    once = []

    def hold_the_send_read():
        # The send's first gate read decided cold; it returns only after the window
        # has released (or 1.5 s, on a daemon with no window).
        if getattr(routing, "on", False) and not once:
            once.append(1)
            seam.table[REVIEWER_Q] = lambda: cache.WARM
            released.wait(1.5)

    peer.turn()
    seam.during[REVIEWER_Q] = hold_the_send_read
    mid = post(rig, [REVIEWER_Q], "raced the pass")
    assert wait_until(lambda: peer.handed() == [mid], timeout=3.0)
    assert wait_until(lambda: mid not in queued(rig.daemon, REVIEWER_Q))
    assert peer.payloads()[0].get("held") is None, "the second read went live"


# ------------------------------------------------------------------ a one-request turn from cold

def test_mail_queued_cold_goes_out_when_the_warming_turns_line_lands_after_its_end(
        rig, peers, caplog):
    """A session's last request is 1h16m old, so a send to it is queued cold. The
    session then runs a turn of one request, whose end reaches the daemon 66 ms before
    the transcript holds the request. The frame's own read is cold; the window's next
    read finds the request and hands the row, with no closing line."""
    peer = peers()
    sid = rig.daemon.bindings[REVIEWER_Q].session_id
    path = write_transcript(sid, 76 * 60)
    mid = post(rig, [REVIEWER_Q], "while you were away")
    row_for(rig, REVIEWER_Q, mid)
    assert peer.handed() == []
    with caplog.at_level(logging.INFO, logger="comms.daemon"):
        peer.turn()
        assert peer.held() == [], "the transcript did not hold the turn yet"
        time.sleep(0.066)
        with path.open("a") as fh:
            fh.write(json.dumps(assistant_line(0)) + "\n")
        assert wait_until(lambda: peer.held() == [mid], timeout=2.0)
    assert still_lines(caplog) == []


def test_a_cold_turn_end_with_nothing_queued_reads_but_logs_nothing(
        rig, seam, peers, caplog, monkeypatch):
    """No row waits for the name. The frame and its window still read (a send can queue
    a row inside the window), but no line says a release waits, since nothing does."""
    monkeypatch.setattr(daemon_mod, "RELEASE_SETTLE_STEPS", SHORT_STEPS, raising=False)
    seam.table[REVIEWER_Q] = cache.COLD
    peer = peers()
    seam.calls.clear()
    with caplog.at_level(logging.INFO, logger="comms.daemon"):
        peer.turn()
        assert wait_until(lambda: seam.reads(REVIEWER_Q) == 1 + len(SHORT_STEPS),
                          timeout=2.0)
        time.sleep(0.1)
    assert [r.getMessage() for r in caplog.records
            if r.getMessage().startswith(f"release for {REVIEWER_Q}")] == []
    assert peer.handed() == []


# ------------------------------------------------------------------ an answered turn end

@pytest.mark.parametrize("answered", [True, False], ids=["answered", "not answered"])
def test_an_answered_turn_end_releases_at_once_however_long_the_transcript_lags(
        rig, peers, caplog, monkeypatch, answered):
    """The incident's shape against the real Claude reader, with the turn's line landing
    only after the whole settle window has run out. A turn that ended with the model's
    answer made a request just now, so its end hands the queued row at once, with no
    read. A turn end not marked answered (interrupted, failed) still reads the transcript:
    the window runs out cold and the row waits."""
    monkeypatch.setattr(daemon_mod, "RELEASE_SETTLE_STEPS", SHORT_STEPS, raising=False)
    peer = peers()
    sid = rig.daemon.bindings[REVIEWER_Q].session_id
    path = write_transcript(sid, 76 * 60)
    mid = post(rig, [REVIEWER_Q], "while you were away")
    row_for(rig, REVIEWER_Q, mid)
    assert peer.handed() == []
    with caplog.at_level(logging.INFO, logger="comms.daemon"):
        peer.turn(answered=answered)
        if answered:
            assert wait_until(lambda: peer.held() == [mid], timeout=1.0)
        else:
            assert wait_until(lambda: still_lines(caplog), timeout=2.0)
        time.sleep(SHORT_STEPS[-1] + 0.1)
        with path.open("a") as fh:
            fh.write(json.dumps(assistant_line(0)) + "\n")
        time.sleep(0.1)
    if answered:
        assert peer.held() == [mid]
        assert [r.getMessage() for r in caplog.records
                if r.getMessage().startswith(f"release for {REVIEWER_Q}")] == []
    else:
        assert peer.handed() == [], "the row waits for the next release point"
        assert rows(rig, REVIEWER_Q) == {mid}


def test_an_answered_turn_end_with_nothing_queued_reads_nothing_and_keeps_its_window(
        rig, seam, peers):
    """The answered frame finds the queue empty and reads no cache. A send then reads
    cold and queues a row. Once the name warms, the window's first passing read hands
    the row."""
    peer = peers()
    seam.table[REVIEWER_Q] = cache.COLD
    seam.calls.clear()
    peer.turn(answered=True)
    assert seam.reads(REVIEWER_Q, include_window=False) == 0, "the frame itself reads nothing"
    mid = post(rig, [REVIEWER_Q], "while the record lags")
    row_for(rig, REVIEWER_Q, mid)
    seam.table[REVIEWER_Q] = cache.WARM
    assert wait_until(lambda: peer.held() == [mid])


def test_an_answered_turn_end_leaves_the_ids_it_reported_unhandled(rig, seam, peers):
    """An answered frame's release hands the waiting rows but not the ids the same frame
    reported unhandled: those wait for the next release point."""
    seam.table[REVIEWER_Q] = cache.COLD
    peer = peers()
    first = post(rig, [REVIEWER_Q], "one", held=True)
    second = post(rig, [REVIEWER_Q], "two", held=True)
    row_for(rig, REVIEWER_Q, first)
    row_for(rig, REVIEWER_Q, second)
    peer.turn(answered=True)
    assert wait_until(lambda: peer.held() == [first, second])
    peer.turn(unhandled=[first], answered=True)
    time.sleep(0.2)
    assert peer.held() == [first, second], "the unhandled id is not handed again at once"
    peer.turn(answered=True)
    assert wait_until(lambda: peer.held() == [first, second, first])
