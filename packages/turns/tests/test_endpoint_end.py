"""A stop signal that lands anywhere in the endpoint's wait for its end leaves nothing
held that the endpoint's stop, or another wait, needs.

A host's main thread waits in `Endpoint.wait_closed`, and its stop signal raises there
wherever that thread is. The tests put a real SIGTERM at every point of the wait a
tracer can stop at, one after another, and then ask the endpoint to stop and to be waited
for, each within a bound: a hang fails the test, it never holds the run."""

from __future__ import annotations

import contextlib
import signal
import sys
import threading
import time
from types import SimpleNamespace

import pytest

from fake_harness import FakeHarness
from moxi_turns import claude_host, codex, codex_host, listeners, opencode, opencode_host
from moxi_turns import endpoint as endpoint_module
from moxi_turns.acp import host as acp_host
from moxi_turns.endpoint import Endpoint
from moxi_turns.host_life import _Life, _Stopped

#: How long a stop or a wait after the forced signal may take before the test fails.
BOUND_S = 10.0
#: The most points one wait is tried at: a wait with more has changed past this test.
MOST_POINTS = 2000


@contextlib.contextmanager
def _installed():
    handlers = {
        number: signal.getsignal(number)
        for name in ("SIGTERM", "SIGINT", "SIGHUP", "SIGBREAK")
        if (number := getattr(signal, name, None)) is not None
    }
    life = _Life()
    try:
        life.install()
        yield life
    finally:
        life.disarm()
        for number, handler in handlers.items():
            signal.signal(number, handler)


class _Forcing:
    """Counts the trace events of a call and of everything it calls in this thread, and
    runs an action at the events `actions` names by their number. With `opcodes`, every
    bytecode is an event too."""

    def __init__(self, actions, *, opcodes=False):
        self.actions = actions
        self.opcodes = opcodes
        self.count = 0

    def _step(self, frame, _event, _arg):
        if self.opcodes:
            frame.f_trace_opcodes = True
        action = self.actions.get(self.count)
        self.count += 1
        if action is not None:
            action()
        return self._step

    def run(self, call):
        before = sys.gettrace()
        sys.settrace(self._step)
        try:
            return call()
        finally:
            sys.settrace(before)


def _sigterm():
    signal.raise_signal(signal.SIGTERM)


def _in_thread(call, name):
    """Run `call` on a thread of its own; True if it returned within `BOUND_S`."""
    done = []
    thread = threading.Thread(target=lambda: done.append(call()), daemon=True, name=name)
    thread.start()
    thread.join(BOUND_S)
    return bool(done)


@pytest.fixture
def endpoints(turns_env, no_installed_listeners):
    """Opened endpoints, each ended at the test's end within a bound; not the shared
    fixture, whose end waits with no bound on the one wait these tests may break."""
    made = []

    def make():
        ep = Endpoint(FakeHarness(), registry=listeners.Registry(), session_id="s-1")
        made.append(ep.open())
        return ep

    yield make
    hung = [ep for ep in made if not _in_thread(
        lambda ep=ep: (ep.stop("the test ended"), ep.wait_closed(BOUND_S))[1],
        "test-end-endpoint")]
    assert not hung, "an endpoint did not end"


def _assert_it_ends(ep):
    """The stop returns, a second one too, and a wait with no limit on another thread
    then reads the end, each within the bound."""
    assert _in_thread(lambda: ep.stop("the host was stopped") or True, "test-stop"), \
        "the endpoint's stop hung"
    assert _in_thread(lambda: ep.stop("again") or True, "test-stop-again")
    assert _in_thread(lambda: ep.wait_closed(None), "test-wait"), "a later wait hung"
    assert ep.wait_closed(0)


def _each_point(trial):
    """Run `trial(at)` for at = 0, 1, ... until a trial ends before its point `at`; the
    number of points tried."""
    for at in range(MOST_POINTS):
        if not trial(at):
            return at
    raise AssertionError(f"the wait has more than {MOST_POINTS} points")


def _wait_stopped(ep, timeout, actions, *, opcodes=False):
    """`ep.wait_closed(timeout)` in the main thread under a real `_Life`, with `actions`
    at their events; the events counted, and whether `_Stopped` ended the wait."""
    forcing = _Forcing(actions, opcodes=opcodes)
    with _installed() as life:
        try:
            forcing.run(lambda: ep.wait_closed(timeout))
        except _Stopped:
            life.disarm()
            return forcing.count, True
    return forcing.count, False


@pytest.mark.parametrize("opcodes", [False, True], ids=["lines", "opcodes"])
@pytest.mark.parametrize("timeout", [0, 0.001, 0.05])
def test_a_signal_anywhere_in_a_wait_before_the_end_leaves_the_stop_free(
        timeout, opcodes, endpoints):
    def trial(at):
        ep = endpoints()
        count, stopped = _wait_stopped(ep, timeout, {at: _sigterm}, opcodes=opcodes)
        assert stopped or count <= at
        _assert_it_ends(ep)
        return count > at

    assert _each_point(trial) > 0


@pytest.mark.parametrize("timeout", [None, 0, 0.05])
def test_a_signal_anywhere_in_a_wait_after_the_end_leaves_the_next_wait_free(
        timeout, endpoints):
    def trial(at):
        ep = endpoints()
        ep.stop("the session ended")
        count, stopped = _wait_stopped(ep, timeout, {at: _sigterm}, opcodes=True)
        assert stopped or count <= at
        _assert_it_ends(ep)
        return count > at

    assert _each_point(trial) > 0


@pytest.mark.parametrize("timeout", [None, 0.05])
def test_a_signal_anywhere_after_a_stop_lands_in_the_wait_leaves_every_waiter_free(
        timeout, endpoints):
    """The stop comes from another thread at one point of the wait, the signal at a later
    one; a second waiter with no limit waits all the while, and ends with the rest."""

    def trial(stop_at, signal_at):
        ep = endpoints()
        other = []
        waiter = threading.Thread(target=lambda: other.append(ep.wait_closed(None)),
                                  daemon=True, name="test-other-waiter")
        waiter.start()
        # A stop that comes in any case: the one that ends the first wait, which counts
        # the points, and a guard for a wait that has fewer points this time.
        late = threading.Timer(0.2 if stop_at is None else BOUND_S / 2, ep.stop,
                               args=("the session ended",))
        late.daemon = True
        late.start()

        def stop():
            # From another thread, as the session's own end does; the wait may hold
            # what the stop must wait for, so this one is not waited for here.
            threading.Thread(target=ep.stop, args=("the session ended",), daemon=True,
                             name="test-session-end").start()
            time.sleep(0.01)

        actions = {} if stop_at is None else {stop_at: stop, signal_at: _sigterm}
        count, _stopped = _wait_stopped(ep, timeout, actions)
        if stop_at is None:
            late.join(BOUND_S)
        late.cancel()
        _assert_it_ends(ep)
        waiter.join(BOUND_S)
        assert other == [True], "the other waiter hung"
        return count

    # The points of a wait that the stop ends: each is tried for the stop, and each
    # after it for the signal.
    points = trial(None, None)
    assert points > 0
    for stop_at in range(points):
        for signal_at in range(stop_at + 1, points + 2):
            trial(stop_at, signal_at)


@pytest.mark.skipif(not hasattr(signal, "pthread_kill"),
                    reason="Windows can't interrupt a lock wait")
@pytest.mark.parametrize("timeout", [None, 30])
def test_a_signal_from_another_thread_ends_a_long_wait_and_the_stop_after_it(
        timeout, endpoints):
    ep = endpoints()
    with _installed() as life:
        started = time.monotonic()
        threading.Timer(0.1, life.on_lifeline).start()
        with pytest.raises(_Stopped):
            ep.wait_closed(timeout)
        life.disarm()
    assert time.monotonic() - started < BOUND_S
    _assert_it_ends(ep)


def test_a_waiter_with_no_limit_is_not_held_by_one_that_keeps_the_gate():
    """A waiter that took the gate and was interrupted before it let it go keeps it for
    good: a waiter that was blocked with no limit still reads the end."""
    closed = endpoint_module._Closed()  # noqa: SLF001 -- the wait's own state
    other = []
    waiter = threading.Thread(target=lambda: other.append(closed.wait(None)), daemon=True,
                              name="test-blocked-waiter")
    waiter.start()
    time.sleep(0.05)
    closed.set()
    # As an interrupted waiter leaves it, whichever of the two got the gate first.
    kept = closed._gate.acquire(blocking=False)  # noqa: SLF001 -- that state
    waiter.join(BOUND_S)
    assert other == [True]
    assert closed.wait(None) and closed.wait(0) and closed.wait(5)
    closed.set()
    if kept:
        closed._gate.release()  # noqa: SLF001 -- that state


def test_the_end_is_set_once_from_many_threads():
    closed = endpoint_module._Closed()  # noqa: SLF001 -- the wait's own state
    assert closed.wait(0) is False
    assert closed.wait(0.01) is False
    assert closed.wait(-1) is False
    waiters = []
    for _ in range(4):
        waiter = threading.Thread(target=lambda: waiters.append(closed.wait(BOUND_S)),
                                  daemon=True)
        waiter.start()
    setters = [threading.Thread(target=closed.set, daemon=True) for _ in range(8)]
    for setter in setters:
        setter.start()
    for setter in setters:
        setter.join(BOUND_S)
    deadline = time.monotonic() + BOUND_S
    while len(waiters) < 4 and time.monotonic() < deadline:
        time.sleep(0.01)
    assert waiters == [True] * 4
    assert closed.is_set() and closed.wait(None) and closed.wait(0)


# -- each host -----------------------------------------------------------------------------

class _Hosted:
    """A real endpoint as a host sees it: its wait is the real one, with a real SIGTERM
    at point `at` of the host's first wait, and its stop the real one on another thread,
    which fails the test if it hangs."""

    def __init__(self, ep, at):
        self.ep = ep
        self.harness = SimpleNamespace(session_id="session-1", fatal=None, env={},
                                       start=lambda: None,
                                       end_run=lambda *_args, **_kwargs: None)
        self.at = at
        self.count = None
        self.gone_reason = "the session ended"
        self.is_gone = False
        self.stops = []
        self.stopped = None

    def prepare(self):
        return self

    def open(self):
        return self

    def wait_closed(self, _timeout_s):
        if self.count is not None:
            return self.ep.wait_closed(0.05)
        forcing = _Forcing({self.at: _sigterm}, opcodes=True)
        try:
            # A short wait of its own, so a point after the wait's time comes soon.
            return forcing.run(lambda: self.ep.wait_closed(0.05))
        finally:
            self.count = forcing.count
            if forcing.count <= self.at:
                # Past the wait's last point: end the host as a signal would.
                _sigterm()

    def stop(self, reason):
        self.stops.append(reason)
        self.stopped = _in_thread(lambda: self.ep.stop(reason) or True, "test-host-stop")


def _codex_main(hosted, monkeypatch, tmp_path):
    monkeypatch.setattr(codex_host, "codex_host_refusal", lambda env=None: None)
    monkeypatch.setattr(codex_host, "launch_args",
                        lambda _argv: {"cwd": str(tmp_path), "window": False})
    monkeypatch.setattr(codex, "_launch", lambda **_kwargs: (object(), hosted))
    return codex_host.main([]), "the Codex host was stopped (SIGTERM)"


def _opencode_main(hosted, monkeypatch, tmp_path):
    monkeypatch.setattr(opencode_host, "launch_args",
                        lambda _argv: {"cwd": str(tmp_path), "window": False})
    monkeypatch.setattr(opencode, "_launch", lambda **_kwargs: (object(), hosted))
    return opencode_host.main([]), "the OpenCode host was stopped (SIGTERM)"


def _acp_main(hosted, monkeypatch, tmp_path):
    monkeypatch.setattr(acp_host, "launch", lambda *_args, **_kwargs: (object(), hosted))
    return (acp_host.main(["--harness", "opencode", "--cwd", str(tmp_path)]),
            "the ACP host was stopped (SIGTERM)")


def _claude_main(hosted, monkeypatch, tmp_path):
    if sys.platform == "win32":
        pytest.skip("the Claude host refuses Windows")
    monkeypatch.setattr(claude_host, "parse",
                        lambda _argv: SimpleNamespace(session_id="session-1"))
    monkeypatch.setattr(claude_host, "check_claude", lambda *_args: None)
    monkeypatch.setattr(claude_host, "guard_check", lambda _plan: [])
    monkeypatch.setattr(claude_host, "ClaudeHostHarness",
                        lambda *_args, **_kwargs: hosted.harness)
    monkeypatch.setattr(endpoint_module, "Endpoint", lambda *_args, **_kwargs: hosted)
    return (claude_host.main(["--cwd", str(tmp_path)]),
            "the Claude host was stopped (SIGTERM)")


@pytest.mark.parametrize("run", [_codex_main, _opencode_main, _acp_main, _claude_main])
def test_each_host_stopped_anywhere_in_its_wait_ends_whole(run, endpoints, monkeypatch,
                                                           tmp_path):
    monkeypatch.setattr(codex_host, "_log_to", lambda **_kwargs: None)
    from moxi import proc as moxi_proc

    monkeypatch.setattr(moxi_proc, "lifeline_kind", lambda: None)
    # The signal may land in a weak reference's callback, which drops its raise. The
    # host's life then raises again once nothing carries the dropped one, and pytest's
    # own hook would carry it to the test's end, so the host would wait for good.
    monkeypatch.setattr(sys, "unraisablehook", lambda _args: None)

    def trial(at):
        hosted = _Hosted(endpoints(), at)
        with _installed():  # puts the test run's own handlers back afterwards
            status, reason = run(hosted, monkeypatch, tmp_path)
        assert (status, hosted.stops, hosted.stopped) == (0, [reason], True)
        assert _in_thread(lambda: hosted.ep.wait_closed(None), "test-host-wait")
        return hosted.count > at

    assert _each_point(trial) > 0


class _SignalledAgain(_Hosted):
    """As `_Hosted`, with the first SIGTERM at the first point of the host's wait, and
    the host's stop the real one in the main thread, as the host runs it: a second
    SIGTERM comes at line `again_at` of the endpoint's stop."""

    def __init__(self, ep, again_at):
        super().__init__(ep, 0)
        self.again_at = again_at
        self.lines = 0

    def _trace(self, frame, event, _arg):
        if event != "call" or frame.f_code is not Endpoint.stop.__code__:
            return None
        return self._line

    def _line(self, _frame, event, _arg):
        if event == "line":
            if self.lines == self.again_at:
                _sigterm()
            self.lines += 1
        return self._line

    def stop(self, reason):
        self.stops.append(reason)
        before = sys.gettrace()
        sys.settrace(self._trace)
        try:
            self.ep.stop(reason)
        finally:
            sys.settrace(before)
        self.stopped = self.ep.wait_closed(0)


# A hang in the stop holds the main thread, where no bound of the test's own can reach.
@pytest.mark.timeout(240, method="thread")
@pytest.mark.parametrize("run", [_codex_main, _opencode_main, _acp_main, _claude_main])
def test_each_host_signalled_again_anywhere_in_its_stop_ends_whole(run, endpoints,
                                                                    monkeypatch, tmp_path):
    """The second signal changes nothing: the host returns as with one, its stop runs
    once and finishes, and the end can be read."""
    monkeypatch.setattr(codex_host, "_log_to", lambda **_kwargs: None)
    from moxi import proc as moxi_proc

    monkeypatch.setattr(moxi_proc, "lifeline_kind", lambda: None)

    def trial(at):
        hosted = _SignalledAgain(endpoints(), at)
        with _installed():  # puts the test run's own handlers back afterwards
            status, reason = run(hosted, monkeypatch, tmp_path)
        assert hosted.count > 0, "the first signal did not land in the host's wait"
        assert (status, hosted.stops, hosted.stopped) == (0, [reason], True)
        assert _in_thread(lambda: hosted.ep.wait_closed(None), "test-host-wait")
        return hosted.lines > at

    assert _each_point(trial) > 0
