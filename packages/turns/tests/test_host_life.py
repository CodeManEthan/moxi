"""A process host keeps every way it can be asked to stop."""

from __future__ import annotations

import contextlib
import signal
import sys
import time
import weakref
from types import SimpleNamespace

import pytest

from moxi import proc as moxi_proc
from moxi_turns import claude_host, codex, codex_host
from moxi_turns import endpoint as endpoint_module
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
        phase, monkeypatch, tmp_path):
    ignored = []
    monkeypatch.setattr(sys, "unraisablehook", lambda args: ignored.append(args.exc_type))
    monkeypatch.setattr(moxi_proc, "lifeline_kind", lambda: None)
    monkeypatch.setattr(codex_host, "launch_args", lambda _argv: {
        "cwd": str(tmp_path), "window": False
    })
    monkeypatch.setattr(codex_host, "_log_to", lambda **_kwargs: None)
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
