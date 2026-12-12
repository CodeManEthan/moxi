from __future__ import annotations

import logging
import threading
from types import SimpleNamespace

import pytest

from moxi_comms.adapters import window as window_mod


class Event:
    def __init__(self, steps):
        self.steps = steps
        self.set_now = False
        self.on_wait = None

    def is_set(self):
        return self.set_now

    def set(self):
        self.set_now = True

    def wait(self, timeout_s=None):
        self.steps.append(("wait", timeout_s))
        if self.on_wait is not None:
            self.on_wait()
        return self.set_now


def session_seam(monkeypatch, *, windows, answers=False):
    steps = []
    hangup = Event(steps)
    generation = SimpleNamespace(ended=threading.Event())
    agent = SimpleNamespace(qualified="coder@proj-a")

    def generation_answers(seen, timeout_s):
        assert seen is generation
        steps.append(("answers", timeout_s))
        return answers

    adapter = SimpleNamespace(
        agent=agent,
        drop_generation=lambda seen: steps.append(("drop", seen)),
        generation_answers=generation_answers,
    )
    terminal = SimpleNamespace(
        hung_up=False,
        take_back=lambda: steps.append(("restore", None)),
    )
    session = window_mod.WindowSession(
        adapter,
        binary="opencode",
        terminal=terminal,
        log_path="wrapper.log",
        stopping=threading.Event(),
        hangup=hangup,
        say=lambda text: steps.append(("say", text)),
    )
    proc = SimpleNamespace(pid=4242)
    window = window_mod.Window(proc, generation)
    session.windows.append(window)

    def poll(seen):
        assert seen is window
        steps.append(("poll", None))
        return session._exited(seen, 1)

    monkeypatch.setattr(window_mod, "WINDOWS", windows)
    monkeypatch.setattr(window_mod, "release",
                        lambda seen: steps.append(("release", seen)))
    session.poll = poll
    session.reap_group = lambda seen: steps.append(("reap", seen))
    session.end = lambda seen: steps.append(("end", seen.cause))
    return session, window, generation, hangup, terminal, steps


def test_the_console_handler_first_records_the_close(monkeypatch, caplog):
    session, window, generation, hangup, terminal, steps = session_seam(
        monkeypatch, windows=True)
    with caplog.at_level(logging.INFO, logger="comms.window"):
        session.console_closed()
    hangup.set()

    assert session._supervise(window, generation) == "stop"
    assert window.cause == window_mod.CAUSE_CONSOLE_CLOSED
    assert terminal.hung_up
    assert ("release", window.proc) in steps
    assert not any(step[0] == "answers" for step in steps)
    assert "ending window pid 4242: console closed" in caplog.text


def test_the_console_handler_leaves_a_running_window_with_a_cause_alone(
        monkeypatch, caplog):
    session, window, _generation, _hangup, terminal, steps = session_seam(
        monkeypatch, windows=True)
    window.cause = window_mod.CAUSE_SHUTDOWN

    with caplog.at_level(logging.INFO, logger="comms.window"):
        session.console_closed()

    assert window.cause == window_mod.CAUSE_SHUTDOWN
    assert terminal.hung_up
    assert not steps
    assert "ending window pid 4242" not in caplog.text


def test_the_console_handler_after_the_exit_wins_the_lost_race(
        monkeypatch, caplog):
    session, window, generation, hangup, terminal, steps = session_seam(
        monkeypatch, windows=True)
    moments = iter((10.0, 10.0, 10.0))
    monkeypatch.setattr(window_mod, "time",
                        SimpleNamespace(monotonic=lambda: next(moments)))

    def close_after_check():
        steps.append(("handler", None))
        session.console_closed()
        hangup.set()

    hangup.on_wait = close_after_check
    with caplog.at_level(logging.INFO, logger="comms.window"):
        outcome = session._supervise(window, generation)

    assert outcome == "stop"
    assert window.cause == window_mod.CAUSE_CONSOLE_CLOSED
    assert terminal.hung_up
    assert [step[0] for step in steps[:5]] == ["poll", "reap", "answers", "wait",
                                                   "handler"]
    assert ("wait", window_mod.GENERATION_CHECK_WAIT) in steps
    assert not any(step[0] in ("drop", "restore", "say", "release") for step in steps)
    assert "ending window pid 4242: console closed" in caplog.text


def test_the_console_handler_after_the_operator_outcome_records_a_timely_close(
        monkeypatch, caplog):
    session, window, generation, _hangup, terminal, steps = session_seam(
        monkeypatch, windows=True, answers=True)
    moments = iter((10.0, 10.5))
    monkeypatch.setattr(window_mod, "time",
                        SimpleNamespace(monotonic=lambda: next(moments)))

    assert session._supervise(window, generation) == "operator"
    with caplog.at_level(logging.INFO, logger="comms.window"):
        session.console_closed()

    assert window.cause == window_mod.CAUSE_CONSOLE_CLOSED
    assert window.exited_at == 10.0
    assert terminal.hung_up
    assert [step[0] for step in steps[:4]] == ["poll", "reap", "answers", "restore"]
    assert not any(step[0] == "release" for step in steps)
    assert "ending window pid 4242: console closed" in caplog.text


def test_the_console_handler_leaves_an_ended_window_with_a_cause_alone(
        monkeypatch, caplog):
    session, window, _generation, _hangup, terminal, steps = session_seam(
        monkeypatch, windows=True)
    window.exited_at = 10.0
    window.exit_code = 1
    window.cause = window_mod.CAUSE_LOST

    with caplog.at_level(logging.INFO, logger="comms.window"):
        session.console_closed()

    assert window.cause == window_mod.CAUSE_LOST
    assert terminal.hung_up
    assert not steps
    assert "ending window pid 4242" not in caplog.text


def test_the_console_handler_leaves_an_older_causeless_exit_alone(
        monkeypatch, caplog):
    session, window, _generation, _hangup, terminal, steps = session_seam(
        monkeypatch, windows=True)
    window.exited_at = 10.0
    window.exit_code = 1
    monkeypatch.setattr(
        window_mod,
        "time",
        SimpleNamespace(monotonic=lambda: 10.0 + window_mod.GENERATION_CHECK_WAIT + 0.1),
    )

    with caplog.at_level(logging.INFO, logger="comms.window"):
        session.console_closed()

    assert window.cause is None
    assert terminal.hung_up
    assert not steps
    assert "ending window pid 4242" not in caplog.text


@pytest.mark.parametrize("windows", [True, False], ids=["windows", "posix"])
def test_an_exit_without_a_console_close_is_lost_at_its_systems_time(
        monkeypatch, windows):
    session, window, generation, _hangup, _terminal, steps = session_seam(
        monkeypatch, windows=windows)
    moments = iter((10.0, 12.0))
    monkeypatch.setattr(window_mod, "time",
                        SimpleNamespace(monotonic=lambda: next(moments)))

    assert session._supervise(window, generation) == "lost"
    assert window.cause == window_mod.CAUSE_LOST
    assert ("drop", generation) in steps
    assert any(step[0] == "restore" for step in steps)
    if windows:
        assert ("wait", window_mod.GENERATION_CHECK_WAIT - 2.0) in steps
    else:
        assert not any(step[0] == "wait" for step in steps)
