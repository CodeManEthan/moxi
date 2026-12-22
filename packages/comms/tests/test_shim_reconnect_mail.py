"""Mail waiting for a Claude session when its comms shim reconnects to the daemon is
injected once the new connection is installed, and only once.

At a re-register the daemon answers `bind` and hands the waiting mail right after the
answer. The shim's reader thread queues it, and that can happen before the registering
thread installs the new client. A flush in that gap (a turn end, the idle tick, or the
tick steering interrupt mail into a running turn) holds while the shim is offline, so
the digest is opened on the new client. Opened on the old, closed one it would be
dropped, and the daemon, which counts the id as handed to the live binding, would not
hand it again until the next registration.

The test forces that order with no load: it holds the supervisor for a second between
the bind's answer and the install. While it is held, once the re-handed message is
queued, the flush runs on another thread. After the install the test ticks as the Claude
adapter's idle loop would.

A register declined after its connect closes the connection it opened, and that
connection's close handler runs on its own reader thread, which can be after the next
register has installed. That close leaves the installed binding online; its test holds
the handler until the install and then sends mail.
"""

from __future__ import annotations

import itertools
import threading
import time

import pytest
from conftest import wait_until

from moxi_comms import daemon as daemon_mod
from moxi_comms.adapters import binding
from moxi_comms.client import DaemonOffline
from moxi_dev.testing import PROC_WAIT_S

FAST = 0.05
HOLD_S = 1.0
AFTER_S = 3.0                     # ticks after the install, looking for the message
TICK_S = 0.1                      # the Claude adapter's idle poll
MARK = "WAITING-AT-RECONNECT"


def _turn_end(shim):
    return shim.on_turn_boundary()


def _idle(shim):
    return shim.on_turn_boundary(idle=True)


def _interrupt(shim):
    return shim.flush_interrupt()


#: The flush that runs in the held window, and the one the adapter's tick runs after the
#: install: the idle boundary, or for interrupt mail in a running turn, the steer.
FLUSHES = {
    "turn_end": (_turn_end, _idle),
    "idle": (_idle, _idle),
    "interrupt": (_interrupt, _interrupt),
}


class InstallHold:
    """Holds a register for `HOLD_S` between the daemon's answer and the install, once
    armed. While held, once `MARK` is queued, it runs `flush` on another thread.
    `released_at` is when the held register went on to install.

    With `go` set to an Event, the hold instead sets `holding` and waits for `go` (at
    most `PROC_WAIT_S`), and runs nothing."""

    def __init__(self, monkeypatch, shim, flush=None):
        self.armed = threading.Event()
        self.holding = threading.Event()
        self.go: threading.Event | None = None
        self.released_at: float | None = None
        self.queued_in_window = False
        self.offline_in_window = False
        original = binding.register_and_install

        def register_and_install(owner, *, accept=None, **kw):
            inner = accept

            def held_accept(resp):
                if inner is not None:
                    inner(resp)
                if not self.armed.is_set():          # read at the answer, not at the call
                    return
                self.armed.clear()
                if self.go is not None:
                    self.holding.set()
                    self.go.wait(PROC_WAIT_S)
                    self.released_at = time.monotonic()
                    return
                started = time.monotonic()
                self.queued_in_window = wait_until(
                    lambda: any(MARK in str(p) for p in list(shim.queue)), HOLD_S)
                self.offline_in_window = shim.offline
                runner = threading.Thread(target=flush, args=(shim,),
                                          name="turns-watch-stand-in")
                runner.start()
                runner.join(HOLD_S)
                left = HOLD_S - (time.monotonic() - started)
                if left > 0:
                    time.sleep(left)
                self.released_at = time.monotonic()

            return original(owner, accept=held_accept, **kw)

        monkeypatch.setattr(binding, "register_and_install", register_and_install)


@pytest.mark.parametrize("way", list(FLUSHES))
def test_mail_waiting_at_a_reconnect_is_injected_once_after_the_install(
        rig, monkeypatch, way):
    """A bound shim holds one handed, unhandled message when the daemon restarts. The
    new daemon hands it again at the bind, and the install is held a second past the
    answer while a flush runs. The message is injected once, after the install."""
    in_window, after = FLUSHES[way]
    shim = rig.shim(name="reviewer", scope="proj-a", autoreconnect=True,
                    backoff=itertools.repeat(FAST))
    assert wait_until(lambda: not shim.offline, PROC_WAIT_S), "the shim bound"
    injected_at: list = []

    def injector(text):
        shim.digests.append(text)
        if MARK in text:
            injected_at.append(time.monotonic())

    shim.injector = injector
    hold = InstallHold(monkeypatch, shim, in_window)

    flags = ("--interrupt",) if way == "interrupt" else ()
    code, out = rig.send("reviewer@proj-a", MARK, *flags,
                         sender=dict(name="main", scope="proj-a"))
    assert code == 0, out
    # Handed and queued; no boundary runs, so its row stays unhandled.
    assert wait_until(lambda: shim.queue, PROC_WAIT_S), "the daemon handed the message"

    rig.daemon.stop()
    assert wait_until(lambda: shim.offline, PROC_WAIT_S), "the shim saw the daemon go"
    hold.armed.set()
    rig.daemon = daemon_mod.Daemon(rig.record, clock=rig.clock,
                                   start_trim_thread=False).start()

    assert wait_until(lambda: hold.released_at is not None and not shim.offline,
                      PROC_WAIT_S), \
        "the shim reconnected after the held install"
    assert hold.queued_in_window and hold.offline_in_window, \
        "the message was queued while the shim was offline, before the install"

    deadline = time.monotonic() + AFTER_S
    while time.monotonic() < deadline and not injected_at:
        after(shim)
        time.sleep(TICK_S)

    assert injected_at, "the message waiting at the reconnect was injected"
    assert injected_at[0] >= hold.released_at, \
        "injected on the installed connection, not before it"
    assert sum(MARK in d for d in shim.digests) == 1, "injected once"


class DeclineOnce:
    """Declines the next register after its connect, once armed: the connection is
    opened and the bind is never sent. `client` is the connection it declined."""

    def __init__(self, monkeypatch):
        self.armed = threading.Event()
        self.client = None
        original = binding.register_and_install

        def register_and_install(owner, *, register, **kw):
            def declining_register(client):
                if self.armed.is_set():
                    self.armed.clear()
                    self.client = client
                    raise DaemonOffline("comms offline: the test declined this register")
                return register(client)

            return original(owner, register=declining_register, **kw)

        monkeypatch.setattr(binding, "register_and_install", register_and_install)


def test_mail_is_injected_when_a_declined_register_s_close_lands_after_a_bind(
        rig, monkeypatch):
    """A reconnecting shim's first register is declined after its connect, and the close
    handler of the connection it opened is held until the next register has installed.
    That close leaves the installed binding online, so mail sent afterwards is
    injected."""
    shim = rig.shim(name="reviewer", scope="proj-a", autoreconnect=True,
                    backoff=itertools.repeat(FAST))
    assert wait_until(lambda: not shim.offline, PROC_WAIT_S), "the shim bound"
    injected: list = []

    def injector(text):
        shim.digests.append(text)
        if MARK in text:
            injected.append(text)

    shim.injector = injector
    decline = DeclineOnce(monkeypatch)
    late = threading.Event()                   # set: hold the next close until the install
    ran_late: list = []                        # whether the held close found it installed
    handle_close = shim._on_close

    def installed() -> bool:
        client = shim._client
        return (client is not None and decline.client is not None
                and client is not decline.client and not shim.offline)

    def on_close():
        if late.is_set():
            late.clear()
            ran_late.append(wait_until(installed, PROC_WAIT_S))
        handle_close()

    shim._on_close = on_close                  # read by every connect from here on

    rig.daemon.stop()
    assert wait_until(lambda: shim.offline, PROC_WAIT_S), "the shim saw the daemon go"
    late.set()
    decline.armed.set()
    rig.daemon = daemon_mod.Daemon(rig.record, clock=rig.clock,
                                   start_trim_thread=False).start()
    assert wait_until(lambda: ran_late, PROC_WAIT_S), "the declined connection's close ran"
    assert ran_late == [True], "it ran after the next register installed"

    code, out = rig.send("reviewer@proj-a", MARK, sender=dict(name="main", scope="proj-a"))
    assert code == 0, out
    deadline = time.monotonic() + PROC_WAIT_S
    while time.monotonic() < deadline and not injected:
        _idle(shim)
        time.sleep(TICK_S)
    assert injected, "mail sent after the late close was injected"


# ------------------------------------------------------------------ in hand over a restart
#
# What the shim put in its session belongs to the launch. A restart or a dropped
# connection hands the row again; the shim keeps that as a copy, and `reopen` (the Claude
# adapter's tick, or a boundary of a shim without it) takes it into a digest of the new
# binding. A shim here has no adapter, so the test calls `reopen` where the tick would.

from test_reconnect_mail import CallGate  # noqa: E402 -- shares the daemon-call gate

from conftest import cursor_of  # noqa: E402

from moxi_comms.adapters import binding as binding_mod  # noqa: E402

Q = "reviewer@proj-a"
SENDER = dict(name="main", scope="proj-a")


def _restart(rig):
    rig.daemon.stop()
    rig.daemon = daemon_mod.Daemon(rig.record, clock=rig.clock,
                                   start_trim_thread=False).start()
    return rig.daemon


def _rows(rig) -> set:
    with rig.daemon._lock:
        return set(rig.daemon.queue.get(Q, {}))


def _handed_again(rig, mid) -> bool:
    b = rig.daemon.bindings.get(Q)
    return b is not None and mid in b.delivered


def _bound(rig, shim) -> bool:
    return Q in rig.daemon.bindings and not shim.offline


def carried(shim, text=MARK) -> int:
    return sum(text in d for d in shim.digests)


def _shim(rig):
    shim = rig.shim(name="reviewer", scope="proj-a", autoreconnect=True,
                    backoff=itertools.repeat(FAST))
    assert wait_until(lambda: not shim.offline and not shim.replaying, PROC_WAIT_S)
    return shim


def _send(rig, shim, text=MARK, *flags) -> str:
    before = set(shim.held_ids)
    code, out = rig.send(Q, text, *flags, sender=SENDER)
    assert code == 0, out
    return wait_until(lambda: next(iter(set(shim.held_ids) - before), None), PROC_WAIT_S)


def _in_turn(rig, text=MARK):
    """A shim with `text` injected and its turn running: (shim, message id)."""
    shim = _shim(rig)
    mid = _send(rig, shim, text)
    assert shim.on_turn_boundary() and carried(shim, text) == 1
    return shim, mid


def _reopened(shim, mid) -> bool:
    return mid in shim.in_hand.digest and mid not in shim.in_hand.copies


def _tick_until(shim, predicate, timeout=PROC_WAIT_S) -> bool:
    """Run the step the adapter's tick runs until `predicate` holds."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        shim.reopen()
        time.sleep(0.02)
    return bool(predicate())


def _acked(rig, mid) -> bool:
    return mid not in _rows(rig) and int(cursor_of(Q) or 0) >= int(mid)


def _once(rig, shim, mid, text=MARK) -> None:
    """Acked, and in the session exactly once, with idle boundaries given their chance
    to put a repeat in."""
    assert _tick_until(shim, lambda: _acked(rig, mid))
    for _ in range(5):
        shim.on_turn_boundary(idle=True)
        time.sleep(0.02)
    assert carried(shim, text) == 1, f"put in {carried(shim, text)} times"


def _in_again(rig, shim, text=MARK) -> None:
    """Past the daemon's back-off for an unanswered hand, boundaries release the row and
    flush it: it goes in a second time."""
    rig.clock.advance(daemon_mod.UNHANDLED_BACKOFF_START_S + 1)
    deadline = time.monotonic() + PROC_WAIT_S
    while time.monotonic() < deadline and carried(shim, text) < 2:
        shim.on_turn_boundary()
        time.sleep(0.05)
    assert carried(shim, text) == 2, "it went in again"


@pytest.fixture
def gate(monkeypatch):
    return CallGate(monkeypatch)


def _copy_of(shim, mid):
    return lambda client, params: (params.get("ids") == [mid]
                                   and mid in shim.in_hand.copies)


def _naming(rig, mid):
    def when(client, params):
        for digest in [*(params.get("handled") or ()), *(params.get("unhandled") or ())]:
            try:
                found = rig.daemon.books.digest(digest)
            except Exception:                                      # noqa: BLE001
                found = None
            if found is not None and mid in found["ids"]:
                return True
        return False
    return when


def _undelivered(rig) -> bool:
    return rig.daemon._owed_query({"identity": Q, "authors": {}, "referents": []})[
        "undelivered"]


def _thread(target, *args, **kw):
    errors: list = []

    def run():
        try:
            target(*args, **kw)
        except BaseException as exc:                              # noqa: BLE001
            errors.append(exc)

    t = threading.Thread(target=run, daemon=True)
    t.errors = errors
    t.start()
    return t


def test_a_restart_inside_a_turn_puts_it_in_once_and_acks_it(rig):
    shim, mid = _in_turn(rig)
    _restart(rig)
    assert wait_until(lambda: _bound(rig, shim) and mid in shim.in_hand.copies,
                      PROC_WAIT_S), "handed again, kept as a copy"
    assert _tick_until(shim, lambda: _reopened(shim, mid))
    assert shim.on_turn_boundary() is None             # the turn's answer: acked
    _once(rig, shim, mid)


@pytest.mark.parametrize("outcome", ["answer", "failed"])
def test_a_turn_that_ends_while_the_daemon_is_down(rig, outcome):
    """Answered while the daemon is down, it is acked after the bind and not put in
    again; failed, it goes in again."""
    shim, mid = _in_turn(rig)
    rig.daemon.stop()
    assert wait_until(lambda: shim.offline, PROC_WAIT_S)
    if outcome == "answer":
        shim.on_turn_boundary()
        assert shim.in_hand.answered == {mid}
    else:
        shim.on_turn_failed()
    rig.daemon = daemon_mod.Daemon(rig.record, clock=rig.clock,
                                   start_trim_thread=False).start()
    assert wait_until(lambda: _bound(rig, shim) and _handed_again(rig, mid), PROC_WAIT_S)
    if outcome == "answer":
        _once(rig, shim, mid)
    else:
        _in_again(rig, shim)


def test_two_restarts_inside_one_turn_put_it_in_once(rig):
    shim, mid = _in_turn(rig)
    for _ in range(2):
        _restart(rig)
        assert wait_until(lambda: _bound(rig, shim) and _handed_again(rig, mid),
                          PROC_WAIT_S)
        assert _tick_until(shim, lambda: _reopened(shim, mid))
    shim.on_turn_boundary()
    _once(rig, shim, mid)


def test_a_digest_of_several_one_of_them_held_is_acked_whole(rig):
    shim = _shim(rig)
    plain = _send(rig, shim, "PLAIN-ONE")
    _held_waiting(rig, "HELD-ONE")
    shim._send_turn()                      # the person's turn ends: held mail is released
    assert wait_until(lambda: len(shim.held_ids) == 2, PROC_WAIT_S)
    held = next(m for m in shim.held_ids if m != plain)
    text = shim.on_turn_boundary(idle=True)
    assert "PLAIN-ONE" in text and "HELD-ONE" in text, "one digest"
    _restart(rig)
    assert wait_until(lambda: _bound(rig, shim), PROC_WAIT_S)
    assert _tick_until(shim, lambda: _reopened(shim, plain))
    assert not _handed_again(rig, held)
    shim.on_turn_boundary()                # answered: a release point hands the held one
    assert wait_until(lambda: _handed_again(rig, held), PROC_WAIT_S)
    _once(rig, shim, held, "HELD-ONE")
    _once(rig, shim, plain, "PLAIN-ONE")


def test_a_launch_that_ends_with_it_in_hand_leaves_it_to_the_next_session(rig):
    shim, mid = _in_turn(rig)
    _restart(rig)
    assert wait_until(lambda: _bound(rig, shim), PROC_WAIT_S)
    assert _tick_until(shim, lambda: _reopened(shim, mid))
    shim.stop(remove_claim_file=True)
    assert wait_until(lambda: Q not in rig.daemon.bindings and mid in _rows(rig),
                      PROC_WAIT_S)
    again = _shim(rig)
    assert wait_until(lambda: mid in [str(p["message_id"]) for p in again.queue],
                      PROC_WAIT_S), "the next session got it"


@pytest.mark.parametrize("outcome", ["answer", "failed"])
def test_a_turn_that_ends_while_its_copy_is_reopened(rig, gate, outcome):
    """The turn ends while `open_digest` for its copy is under way: answered, the new
    digest is acked at once; failed, the copy goes in as new mail."""
    shim, mid = _in_turn(rig)
    held = gate.hold("open_digest", _copy_of(shim, mid))
    _restart(rig)
    assert wait_until(lambda: _bound(rig, shim) and mid in shim.in_hand.copies,
                      PROC_WAIT_S)
    step = _thread(shim.reopen)
    assert held.at.wait(PROC_WAIT_S)
    shim._complete_turn(failed=outcome == "failed")
    held.go.set()
    step.join(PROC_WAIT_S)
    assert not step.errors
    if outcome == "answer":
        _once(rig, shim, mid)
    else:
        assert [str(p["message_id"]) for p in shim.queue] == [mid], "new mail"
        assert shim.on_turn_boundary(idle=True) and carried(shim) == 2


@pytest.mark.parametrize("outcome", ["answer", "failed"])
def test_a_turn_that_ends_after_the_reopening(rig, outcome):
    shim, mid = _in_turn(rig)
    _restart(rig)
    assert wait_until(lambda: _bound(rig, shim), PROC_WAIT_S)
    assert _tick_until(shim, lambda: _reopened(shim, mid))
    if outcome == "answer":
        shim.on_turn_boundary()
        _once(rig, shim, mid)
    else:
        shim.on_turn_failed()
        _in_again(rig, shim)


def test_a_hand_in_that_raises_then_a_bind_puts_it_in(rig):
    shim = _shim(rig)
    injector = shim.injector

    def raising(text):
        raise RuntimeError("the hand-in broke")

    shim.injector = raising
    mid = _send(rig, shim)
    with pytest.raises(RuntimeError):
        shim.on_turn_boundary()
    assert shim.in_hand.held == {} and mid not in shim.held_ids
    shim.injector = injector
    _restart(rig)
    assert wait_until(lambda: _bound(rig, shim) and shim.queue, PROC_WAIT_S)
    assert shim.on_turn_boundary(idle=True) and carried(shim) == 1, "it went in"


@pytest.mark.parametrize("raises", [False, True], ids=["hand-over", "hand-over-raises"])
def test_a_bind_between_the_digest_and_the_hand_over(rig, raises):
    """The digest is opened and the hand-over waits while the daemon restarts; the new
    binding's hand-over comes in that gap as a copy. Handed over, once and acked; the
    hand-over raising, the copy goes in as new mail."""
    shim = _shim(rig)
    injector = shim.injector
    go, waiting = threading.Event(), threading.Event()

    def held(text):
        if MARK in text and not waiting.is_set():
            waiting.set()
            go.wait(PROC_WAIT_S)
            if raises:
                raise RuntimeError("the hand-over broke")
        injector(text)

    shim.injector = held
    mid = _send(rig, shim)
    flush = _thread(shim.on_turn_boundary)
    assert waiting.wait(PROC_WAIT_S) and mid in shim.in_hand.held
    _restart(rig)
    assert wait_until(lambda: _bound(rig, shim) and mid in shim.in_hand.copies,
                      PROC_WAIT_S)
    go.set()
    flush.join(PROC_WAIT_S)
    if raises:
        assert flush.errors and shim.in_hand.held == {}
        assert _tick_until(shim, lambda: shim.queue), "the copy is new mail"
        assert shim.on_turn_boundary(idle=True) and carried(shim) == 1
        shim.on_turn_boundary()
    else:
        assert _tick_until(shim, lambda: _reopened(shim, mid))
        shim.on_turn_boundary()
    _once(rig, shim, mid)


def test_a_batch_taken_before_a_bind_is_dropped_and_the_new_hand_over_goes_once(
        rig, gate):
    shim = _shim(rig)
    mid = _send(rig, shim)
    held = gate.hold("open_digest", lambda client, params: params.get("ids") == [mid],
                     before=True)
    flush = _thread(shim.on_turn_boundary)
    assert held.at.wait(PROC_WAIT_S)
    _restart(rig)
    assert wait_until(lambda: _bound(rig, shim) and shim.queue, PROC_WAIT_S), \
        "the new binding handed it as new mail"
    held.go.set()
    flush.join(PROC_WAIT_S)
    assert carried(shim) == 0, "the old batch was dropped unsent"
    assert shim.on_turn_boundary(idle=True) and carried(shim) == 1
    shim.on_turn_boundary()
    _once(rig, shim, mid)


def test_steered_and_plain_mail_in_hand_settle_each_by_its_own_turn(rig):
    """A plain digest and an interrupt digest steered beside it are in hand when the
    daemon restarts. The steered one is kept by the id it was handed as and settles by
    message id: its turn failing puts it in again, while the plain one's answer acks
    it once."""
    shim, plain = _in_turn(rig)
    steered = _send(rig, shim, "STEERED-ONE", "--interrupt")
    assert shim.flush_interrupt()
    (name,) = shim.steered
    _restart(rig)
    assert wait_until(lambda: _bound(rig, shim), PROC_WAIT_S)
    assert _tick_until(shim, lambda: _reopened(shim, plain) and _reopened(shim, steered))
    assert name in shim.steered, "kept across the bind"
    assert shim.settle_steered(name, handled=False)
    shim._send_turn(hand_in_failed=True)
    shim.on_turn_boundary()
    _once(rig, shim, plain)
    _in_again(rig, shim, "STEERED-ONE")


# ------------------------------------------------------------------ the gap

def _gap(rig, monkeypatch, shim, mid):
    hold = InstallHold(monkeypatch, shim)
    hold.go = threading.Event()
    hold.armed.set()
    _restart(rig)
    assert hold.holding.wait(PROC_WAIT_S)
    assert wait_until(lambda: mid in shim.in_hand.copies, PROC_WAIT_S)
    assert shim.offline
    return hold


@pytest.mark.parametrize("when", ["after-the-install", "in-the-gap"])
@pytest.mark.parametrize("outcome", ["answer", "failed"])
def test_a_copy_in_the_gap_settles_by_its_turn(rig, monkeypatch, when, outcome):
    shim, mid = _in_turn(rig)
    hold = _gap(rig, monkeypatch, shim, mid)
    end = shim.on_turn_boundary if outcome == "answer" else shim.on_turn_failed
    if when == "in-the-gap":
        assert end() is None, "nothing goes while offline"
    hold.go.set()
    assert wait_until(lambda: _bound(rig, shim), PROC_WAIT_S)
    if when == "after-the-install":
        assert _tick_until(shim, lambda: _reopened(shim, mid))
        end()
    if outcome == "answer":
        _once(rig, shim, mid)
    else:
        _in_again(rig, shim)


class GapClose:
    """Keeps the connection of the next register once armed: `client`."""

    def __init__(self, monkeypatch):
        self.armed = threading.Event()
        self.client = None
        original = binding.register_and_install

        def register_and_install(owner, *, register, **kw):
            def keeping(client):
                if self.armed.is_set():
                    self.armed.clear()
                    self.client = client
                return register(client)

            return original(owner, register=keeping, **kw)

        monkeypatch.setattr(binding, "register_and_install", register_and_install)


@pytest.mark.parametrize("second", ["restart", "connection-closes"])
@pytest.mark.parametrize("outcome", ["answer", "failed"])
def test_a_second_bind_in_the_gap_clears_the_copy_not_what_is_in_hand(
        rig, monkeypatch, second, outcome):
    shim, mid = _in_turn(rig)
    closer = GapClose(monkeypatch)
    closer.armed.set()
    hold = _gap(rig, monkeypatch, shim, mid)
    if second == "restart":
        _restart(rig)
    else:
        closer.client.close()
    hold.go.set()
    assert wait_until(lambda: _bound(rig, shim) and _handed_again(rig, mid), PROC_WAIT_S)
    assert _tick_until(shim, lambda: _reopened(shim, mid))
    if outcome == "answer":
        shim.on_turn_boundary()
        _once(rig, shim, mid)
    else:
        shim.on_turn_failed()
        _in_again(rig, shim)


@pytest.mark.parametrize("method", ["open_digest", "turn_ended"])
@pytest.mark.parametrize("outcome", ["answer", "failed"])
def test_a_restart_while_a_step_is_under_way_does_not_count_its_answer(
        rig, gate, method, outcome):
    shim, mid = _in_turn(rig)
    end = shim.on_turn_boundary if outcome == "answer" else shim.on_turn_failed
    if method == "open_digest":
        held = gate.hold("open_digest", _copy_of(shim, mid))
        _restart(rig)
        assert wait_until(lambda: _bound(rig, shim) and mid in shim.in_hand.copies,
                          PROC_WAIT_S)
        step = _thread(shim.reopen)
        assert held.at.wait(PROC_WAIT_S)
        _restart(rig)
        held.go.set()
        step.join(PROC_WAIT_S)
        assert wait_until(lambda: _bound(rig, shim) and _handed_again(rig, mid),
                          PROC_WAIT_S)
        assert _tick_until(shim, lambda: _reopened(shim, mid))
        end()
    else:
        _restart(rig)
        assert wait_until(lambda: _bound(rig, shim), PROC_WAIT_S)
        assert _tick_until(shim, lambda: _reopened(shim, mid))
        held = gate.hold("turn_ended", _naming(rig, mid), before=True)
        step = _thread(end)
        assert held.at.wait(PROC_WAIT_S)
        _restart(rig)
        held.go.set()
        step.join(PROC_WAIT_S)
        assert wait_until(lambda: _bound(rig, shim) and _handed_again(rig, mid),
                          PROC_WAIT_S)
    if outcome == "answer":
        _once(rig, shim, mid)
    else:
        _in_again(rig, shim)


def test_a_copy_in_the_gap_and_a_launch_that_ends_leave_it_to_the_next_session(
        rig, monkeypatch):
    shim, mid = _in_turn(rig)
    hold = _gap(rig, monkeypatch, shim, mid)
    shim.stop(remove_claim_file=True)
    hold.go.set()
    assert wait_until(lambda: Q not in rig.daemon.bindings and mid in _rows(rig),
                      PROC_WAIT_S)
    again = _shim(rig)
    assert wait_until(lambda: mid in [str(p["message_id"]) for p in again.queue],
                      PROC_WAIT_S), "the next session got it"


@pytest.mark.parametrize("released_by", ["turn-end", "compaction"])
def test_a_held_row_handed_after_the_install_is_reopened_or_acked(rig, released_by):
    shim = _shim(rig)
    _held_waiting(rig, MARK)
    shim._send_turn(answered=True)         # a release point hands the held row
    assert wait_until(lambda: shim.queue, PROC_WAIT_S)
    (mid,) = [str(p["message_id"]) for p in shim.queue]
    assert shim.on_turn_boundary(idle=True) and carried(shim) == 1
    _restart(rig)
    assert wait_until(lambda: _bound(rig, shim), PROC_WAIT_S)
    time.sleep(0.3)
    assert not _handed_again(rig, mid), "the held row waits for a release point"
    if released_by == "compaction":
        shim.notify_ready("compact")
        assert wait_until(lambda: mid in shim.in_hand.copies, PROC_WAIT_S)
        assert _tick_until(shim, lambda: _reopened(shim, mid))
    shim.on_turn_boundary()
    _once(rig, shim, mid)


# ------------------------------------------------------------------ refused and repeated

def test_a_refused_reopening_is_tried_again_after_the_wait(rig, gate):
    shim, mid = _in_turn(rig)
    refused = gate.refuse("open_digest", _copy_of(shim, mid))
    tried = gate.hold("open_digest", _copy_of(shim, mid))
    tried.go.set()
    _restart(rig)
    assert wait_until(lambda: _bound(rig, shim) and mid in shim.in_hand.copies,
                      PROC_WAIT_S)
    assert _tick_until(shim, lambda: _reopened(shim, mid))
    assert tried.calls[0] - refused.calls[0] >= binding_mod.REOPEN_RETRY_S * 0.9
    shim.on_turn_boundary()
    _once(rig, shim, mid)


def _held_waiting(rig, text="HELD-WAITING") -> str:
    """A `--held` message, once the daemon has its row. The send returns before that, and
    a turn end the daemon reads first releases nothing of it."""
    code, out = rig.send(Q, text, "--held", sender=SENDER)
    assert code == 0, out
    assert wait_until(lambda: _rows(rig), PROC_WAIT_S)
    return max(_rows(rig), key=int)


@pytest.mark.parametrize("report", ["answered-turn-end", "failed-hand-in"])
def test_a_turn_end_sent_again_keeps_its_marks(rig, gate, report):
    """A refused `turn_ended` is sent again by the step after the wait with the marks it
    was owed: an answered turn end unmarked and `answered`, a release point; a failed
    hand-in marked `hand_in_failed`, which releases nothing."""
    shim, mid = _in_turn(rig)
    waiting = _held_waiting(rig)
    refused = gate.refuse("turn_ended", _naming(rig, mid))
    seen: list = []
    again = gate.hold("turn_ended", lambda client, params: seen.append(dict(params))
                      or _naming(rig, mid)(client, params))
    again.go.set()
    if report == "answered-turn-end":
        shim.on_turn_boundary(answered=True)
    else:
        shim._complete_turn(failed=True, hand_in_failed=True)
    assert refused.at.wait(PROC_WAIT_S) and shim.unreported_handled + \
        shim.unreported_unhandled
    assert _tick_until(shim, lambda: again.calls)
    assert again.calls[0] - refused.calls[0] >= binding_mod.REOPEN_RETRY_S * 0.9
    frame = seen[-1]
    if report == "answered-turn-end":
        assert frame.get("answered") is True and "hand_in_failed" not in frame
        assert wait_until(lambda: _handed_again(rig, waiting), PROC_WAIT_S), \
            "the repeat is a release point"
    else:
        assert frame.get("hand_in_failed") is True and "answered" not in frame
        assert not wait_until(lambda: _handed_again(rig, waiting), timeout=1.0), \
            "the repeat releases nothing"
    assert not shim.boundary_owed and not shim.unreported_handled


def test_a_turn_that_ends_while_a_refused_one_is_sent_again_names_only_its_own(
        rig, gate, monkeypatch):
    """The step sends a refused `turn_ended` again, and the next turn ends while that is
    under way: its own `turn_ended` waits, and names only its own digest."""
    shim, first = _in_turn(rig)
    second = _send(rig, shim, "SECOND-ONE")
    refused = gate.refuse("turn_ended", _naming(rig, first))
    again = gate.hold("turn_ended", _naming(rig, first), before=True)
    named: list = []
    books_end = rig.daemon.books.turn_ended

    def turn_ended(name, handled, unhandled):
        named.append((list(handled), list(unhandled)))
        return books_end(name, handled, unhandled)

    monkeypatch.setattr(rig.daemon.books, "turn_ended", turn_ended)
    one = shim.in_hand.digest[first]
    assert "SECOND-ONE" in shim.on_turn_boundary(answered=True)
    assert refused.calls
    two = shim.in_hand.digest[second]
    step = _thread(_tick_until, shim, again.at.is_set)
    assert again.at.wait(PROC_WAIT_S)
    end = _thread(shim._complete_turn, answered=True)
    assert wait_until(lambda: second in shim.in_hand.answered, PROC_WAIT_S)
    end.join(0.5)                          # sent beside the other, it is through by now
    again.go.set()
    for t in (step, end):
        t.join(PROC_WAIT_S)
        assert not t.is_alive() and not t.errors
    assert named == [([one], []), ([two], [])]
    assert _acked(rig, first) and _acked(rig, second) and not shim.boundary_owed


def test_a_late_ack_releases_no_waiting_mail_and_reads_delivered(rig):
    shim, mid = _in_turn(rig)
    rig.daemon.stop()
    assert wait_until(lambda: shim.offline, PROC_WAIT_S)
    shim.on_turn_boundary()                # answered while the daemon is down
    rig.daemon = daemon_mod.Daemon(rig.record, clock=rig.clock,
                                   start_trim_thread=False).start()
    assert wait_until(lambda: _bound(rig, shim), PROC_WAIT_S)
    assert _tick_until(shim, lambda: _acked(rig, mid))
    assert not _undelivered(rig)
    waiting = _held_waiting(rig)
    shim.reopen()
    assert not wait_until(lambda: _handed_again(rig, waiting), timeout=0.5)
    shim._send_turn()
    assert wait_until(lambda: _handed_again(rig, waiting), PROC_WAIT_S)


def test_a_lower_copy_reopened_after_a_higher_one_reads_delivered(rig, gate):
    shim = _shim(rig)
    low = _send(rig, shim, "LOW-ONE")
    high = _send(rig, shim, "HIGH-ONE")
    assert shim.on_turn_boundary(idle=True)
    refused = gate.refuse("open_digest", _copy_of(shim, low))
    _restart(rig)
    assert wait_until(lambda: _bound(rig, shim) and len(shim.in_hand.copies) == 2,
                      PROC_WAIT_S)
    assert _tick_until(shim, lambda: _reopened(shim, high)) and refused.calls
    assert not _undelivered(rig)
    assert _tick_until(shim, lambda: _reopened(shim, low))
    assert not _undelivered(rig)
    shim.on_turn_boundary()
    _once(rig, shim, low, "LOW-ONE")


def test_a_lower_message_in_after_a_higher_copy_reads_delivered_and_keeps_its_text(rig):
    shim = _shim(rig)
    low = _held_waiting(rig, "LOW-HELD")
    high = _send(rig, shim)
    assert shim.on_turn_boundary(idle=True) and int(low) < int(high)
    _restart(rig)
    assert wait_until(lambda: _bound(rig, shim), PROC_WAIT_S)
    assert _tick_until(shim, lambda: _reopened(shim, high))
    shim.on_turn_boundary(answered=True)   # acks the copy, releases the held one
    assert wait_until(lambda: shim.queue or carried(shim, "LOW-HELD"), PROC_WAIT_S)
    shim.on_turn_boundary(idle=True)
    assert carried(shim, "LOW-HELD") == 1

    def shown():
        return rig.daemon._last_digest_query({"identity": Q})

    assert wait_until(lambda: "LOW-HELD" in (shown()["digest"] or ""), PROC_WAIT_S), \
        "explain shows the text that went in"
    assert wait_until(lambda: shown()["through"] == high, PROC_WAIT_S), \
        "the copy's injected went once more behind it"
    assert not _undelivered(rig)
