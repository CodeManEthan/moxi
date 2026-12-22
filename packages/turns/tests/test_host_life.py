"""A process host keeps every way it can be asked to stop."""

from __future__ import annotations

import contextlib
import signal
import sys
import threading
import time
import weakref
from types import SimpleNamespace

import pytest

from moxi import proc as moxi_proc
from moxi_turns import claude_host, codex, codex_host, opencode, opencode_host
from moxi_turns import endpoint as endpoint_module
from moxi_turns.acp import host as acp_host
from moxi_turns.host_life import _Life, _Stopped


class _Finalized:
    pass


@contextlib.contextmanager
def _installed(life_type=_Life):
    handlers = {
        number: signal.getsignal(number)
        for name in ("SIGTERM", "SIGINT", "SIGHUP", "SIGBREAK")
        if (number := getattr(signal, name, None)) is not None
    }
    life = life_type()
    try:
        life.install()
        yield life
    finally:
        life.disarm()
        for number, handler in handlers.items():
            signal.signal(number, handler)


def _lose_in_finalizer(call, monkeypatch) -> list[type[BaseException]]:
    # The types alone: to keep a dropped exception is to keep it from being gone.
    ignored = []
    monkeypatch.setattr(sys, "unraisablehook", lambda args: ignored.append(args.exc_type))
    thing = _Finalized()
    ref = weakref.ref(thing, lambda _ref: call())
    del thing
    assert ref() is None
    return ignored


def _wait_for_retry() -> None:
    deadline = time.monotonic() + 1.0
    while time.monotonic() < deadline:
        time.sleep(0.01)
    raise AssertionError("the stop ask was not delivered again")


@pytest.mark.parametrize("host_module", [codex_host, claude_host])
def test_a_signal_lost_in_a_finalizer_is_repeated_in_a_hosts_wait_loop(
        host_module, monkeypatch):
    with _installed(host_module._Life) as life:  # noqa: SLF001 -- process-host seam
        with pytest.raises(host_module._Stopped):  # noqa: SLF001 -- process-host seam
            ignored = _lose_in_finalizer(
                lambda: signal.raise_signal(signal.SIGTERM), monkeypatch
            )
            _wait_for_retry()
    assert ignored == [host_module._Stopped]  # noqa: SLF001 -- process-host seam
    assert life.reason == "SIGTERM"


@pytest.mark.parametrize(
    ("ask", "reason"),
    [
        (lambda life: life.ask("the run failed"), "the run failed"),
        (lambda life: life.on_lifeline(), "its lifeline closed"),
    ],
)
def test_a_thread_ask_lost_in_a_finalizer_is_repeated(ask, reason, monkeypatch):
    with _installed() as life:
        with pytest.raises(_Stopped):
            ignored = _lose_in_finalizer(lambda: ask(life), monkeypatch)
            _wait_for_retry()
    assert ignored == [_Stopped]
    assert life.reason == reason


@pytest.mark.parametrize(
    "ask",
    [
        lambda life: signal.raise_signal(signal.SIGTERM),
        lambda life: life.ask("the run failed"),
        lambda life: life.on_lifeline(),
    ],
)
def test_repeated_asks_do_not_interrupt_cleanup_and_keep_the_first_reason(ask):
    with _installed() as life:
        with pytest.raises(_Stopped):
            life.ask("first")
        life.disarm()
        for _ in range(3):
            ask(life)
        time.sleep(0.1)
        assert life.reason == "first"


@pytest.mark.parametrize(
    "ask",
    [
        lambda life: signal.raise_signal(signal.SIGTERM),
        lambda life: life.ask("the run failed"),
        lambda life: life.on_lifeline(),
    ],
)
def test_a_launchs_own_cleanup_is_not_interrupted_while_the_stop_passes_through(ask):
    broken = []

    def launch(life):
        try:
            life.ask("first")
            _wait_for_retry()
        except BaseException:
            # Longer than several retries, with more asks meanwhile.
            deadline = time.monotonic() + 0.3
            while time.monotonic() < deadline:
                try:
                    ask(life)
                    time.sleep(0.01)
                except _Stopped:
                    broken.append(time.monotonic())
            raise

    with _installed() as life:
        with pytest.raises(_Stopped):
            launch(life)
        assert life.reason == "first"
    assert broken == []


def test_a_stop_that_is_caught_and_forgotten_is_raised_again():
    with _installed() as life:
        with contextlib.suppress(_Stopped):
            life.ask("first")
            _wait_for_retry()
        with pytest.raises(_Stopped):
            _wait_for_retry()
    assert life.reason == "first"


@pytest.mark.skipif(sys.platform == "win32", reason="Windows can't interrupt a lock wait")
@pytest.mark.parametrize("dropped", [False, True])
def test_an_ask_ends_one_long_wait_of_the_main_thread(dropped, monkeypatch):
    with _installed() as life:
        started = time.monotonic()
        with pytest.raises(_Stopped):
            if dropped:
                _lose_in_finalizer(lambda: signal.raise_signal(signal.SIGTERM), monkeypatch)
            else:
                threading.Timer(0.1, life.on_lifeline).start()
            threading.Event().wait(20)
        assert time.monotonic() - started < 10


def test_a_life_whose_thread_never_started_can_be_ended():
    life = _Life()
    # As a stop leaves it that lands in `install` before the thread's start.
    life._retry_thread = threading.Thread(target=life._retry, daemon=True)  # noqa: SLF001 -- that state
    life.disarm()


class _Endpoint:
    def __init__(self, harness=None, **_kwargs):
        self.harness = harness
        self.is_gone = False
        self.gone_reason = "the session ended"
        self.stops = []
        self._lose = None

    def prepare(self):
        return self

    def open(self):
        return self

    def wait_closed(self, _timeout_s):
        if self._lose is not None:
            lose, self._lose = self._lose, None
            lose()
            _wait_for_retry()
        return False

    def stop(self, reason):
        self.stops.append(reason)


@pytest.mark.parametrize("phase", ["launch", "wait"])
def test_the_codex_host_repeats_a_signal_lost_during_launch_or_wait(
        phase, monkeypatch, tmp_path, capsys):
    ignored = []
    monkeypatch.setattr(sys, "unraisablehook", lambda args: ignored.append(args.exc_type))
    monkeypatch.setattr(moxi_proc, "lifeline_kind", lambda: None)
    monkeypatch.setattr(codex_host, "launch_args", lambda _argv: {
        "cwd": str(tmp_path), "window": False
    })
    monkeypatch.setattr(codex_host, "_log_to", lambda **_kwargs: None)
    _lift_codex_refusal(monkeypatch)
    endpoint = _Endpoint(SimpleNamespace(session_id="thread-1"))

    def lose():
        ignored.extend(_lose_in_finalizer(
            lambda: signal.raise_signal(signal.SIGTERM), monkeypatch
        ))

    def launch(**_kwargs):
        if phase == "launch":
            lose()
            _wait_for_retry()
        endpoint._lose = lose
        return object(), endpoint

    monkeypatch.setattr(codex, "_launch", launch)
    with _installed(lambda: codex_host._Life()) as _life:  # noqa: SLF001 -- host seam
        status = codex_host.main([])
    assert status == (1 if phase == "launch" else 0)
    assert ignored == [_Stopped]
    if phase == "wait":
        assert endpoint.stops == ["the Codex host was stopped (SIGTERM)"]
    else:
        assert "the launch was stopped before the session was ready (SIGTERM)" \
            in capsys.readouterr().err


@pytest.mark.parametrize("phase", ["launch", "wait"])
@pytest.mark.skipif(sys.platform == "win32", reason="the Claude host refuses Windows")
def test_the_claude_host_repeats_a_signal_lost_during_launch_or_wait(
        phase, monkeypatch, tmp_path):
    ignored = []
    monkeypatch.setattr(sys, "unraisablehook", lambda args: ignored.append(args.exc_type))
    monkeypatch.setattr(moxi_proc, "lifeline_kind", lambda: None)
    plan = SimpleNamespace(session_id="session-1")
    monkeypatch.setattr(claude_host, "parse", lambda _argv: plan)
    monkeypatch.setattr(claude_host, "check_claude", lambda *_args: None)
    monkeypatch.setattr(claude_host, "guard_check", lambda _plan: [])

    def lose():
        ignored.extend(_lose_in_finalizer(
            lambda: signal.raise_signal(signal.SIGTERM), monkeypatch
        ))

    class Harness:
        def __init__(self, *_args, **_kwargs):
            self.env = {}
            self.fatal = None
            self.ended = []

        def start(self):
            if phase == "launch":
                lose()
                _wait_for_retry()

        def end_run(self, reason, *, aborted):
            self.ended.append((reason, aborted))

    endpoint = _Endpoint()

    def make_endpoint(harness, **_kwargs):
        endpoint.harness = harness
        if phase == "wait":
            endpoint._lose = lose
        return endpoint

    monkeypatch.setattr(claude_host, "ClaudeHostHarness", Harness)
    monkeypatch.setattr(endpoint_module, "Endpoint", make_endpoint)
    with _installed(lambda: claude_host._Life()) as _life:  # noqa: SLF001 -- host seam
        status = claude_host.main(["--cwd", str(tmp_path)])
    assert status == 0
    assert ignored == [_Stopped]
    assert endpoint.stops == ["the Claude host was stopped (SIGTERM)"]
    assert endpoint.harness.ended == [("the host is ending", True)]


class _EndingEndpoint(_Endpoint):
    """Ends the way `end` says, and is asked to stop again while it stops."""

    def __init__(self, end):
        super().__init__(SimpleNamespace(session_id="session-1", fatal=None, env={},
                                         start=lambda: None,
                                         end_run=lambda *_args, **_kwargs: None))
        self.end = end
        self.stopped_whole = False

    def wait_closed(self, _timeout_s):
        if self.end == "stopped":
            signal.raise_signal(signal.SIGTERM)
        if self.end == "failed":
            raise OSError("the wait failed")
        return True

    def stop(self, reason):
        super().stop(reason)
        for _ in range(3):
            signal.raise_signal(signal.SIGTERM)
            time.sleep(0.06)
        self.stopped_whole = True


def _lift_codex_refusal(monkeypatch):
    """The launch is a stand-in, so nothing the system refuses starts: lift the Codex
    host's refusal (Windows'), and its signal handling runs on every system."""
    monkeypatch.setattr(codex_host, "codex_host_refusal", lambda env=None: None)


def _codex_main(endpoint, monkeypatch, tmp_path):
    _lift_codex_refusal(monkeypatch)
    monkeypatch.setattr(codex_host, "launch_args",
                        lambda _argv: {"cwd": str(tmp_path), "window": False})
    monkeypatch.setattr(codex, "_launch", lambda **_kwargs: (object(), endpoint))
    return codex_host.main([])


def _opencode_main(endpoint, monkeypatch, tmp_path):
    monkeypatch.setattr(opencode_host, "launch_args",
                        lambda _argv: {"cwd": str(tmp_path), "window": False})
    monkeypatch.setattr(opencode, "_launch", lambda **_kwargs: (object(), endpoint))
    return opencode_host.main([])


def _acp_main(endpoint, monkeypatch, tmp_path):
    monkeypatch.setattr(acp_host, "launch", lambda *_args, **_kwargs: (object(), endpoint))
    return acp_host.main(["--harness", "opencode", "--cwd", str(tmp_path)])


def _claude_main(endpoint, monkeypatch, tmp_path):
    if sys.platform == "win32":
        pytest.skip("the Claude host refuses Windows")
    monkeypatch.setattr(claude_host, "parse",
                        lambda _argv: SimpleNamespace(session_id="session-1"))
    monkeypatch.setattr(claude_host, "check_claude", lambda *_args: None)
    monkeypatch.setattr(claude_host, "guard_check", lambda _plan: [])
    monkeypatch.setattr(claude_host, "ClaudeHostHarness",
                        lambda *_args, **_kwargs: endpoint.harness)
    monkeypatch.setattr(endpoint_module, "Endpoint", lambda *_args, **_kwargs: endpoint)
    return claude_host.main(["--cwd", str(tmp_path)])


@pytest.mark.parametrize("end", ["stopped", "failed", "ended"])
@pytest.mark.parametrize("run", [_codex_main, _opencode_main, _acp_main, _claude_main])
def test_a_host_that_has_begun_to_end_hears_no_later_ask(run, end, monkeypatch, tmp_path):
    monkeypatch.setattr(moxi_proc, "lifeline_kind", lambda: None)
    monkeypatch.setattr(codex_host, "_log_to", lambda **_kwargs: None)
    endpoint = _EndingEndpoint(end)
    with _installed():  # puts the test run's own handlers back afterwards
        status = run(endpoint, monkeypatch, tmp_path)
        for _ in range(3):
            signal.raise_signal(signal.SIGTERM)
    assert status == (1 if end == "failed" else 0)
    assert endpoint.stopped_whole is (end != "ended")
