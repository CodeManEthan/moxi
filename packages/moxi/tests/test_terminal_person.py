"""The person test over the terminal's streams, agent test and process walk."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from moxi import terminal
from moxi.terminal import Undecided, _person, _record, _view, _walk


@pytest.mark.parametrize(
    ("input_ok", "output_ok", "harness", "found", "expected"),
    [
        (False, True, None, None, False),
        (True, False, None, None, False),
        (True, True, "codex", None, False),
        (True, True, None, object(), False),
        (True, True, None, None, True),
    ],
)
def test_person_needs_both_terminals_and_a_clear_run(
        monkeypatch, input_ok, output_ok, harness, found, expected):
    stdin, stdout, view, run = object(), object(), object(), object()
    streams = {(stdin, False): input_ok, (stdout, True): output_ok}
    agent_calls = []
    walk_calls = []

    monkeypatch.setattr(
        _person, "_stream_terminal",
        lambda stream, *, is_output: streams[(stream, is_output)])
    monkeypatch.setattr(
        _walk, "agent",
        lambda actual_view, actual_run: agent_calls.append((actual_view, actual_run)) or harness,
    )
    monkeypatch.setattr(
        _walk, "walk",
        lambda actual_view, actual_run: walk_calls.append((actual_view, actual_run)) or found,
    )

    assert terminal.person(stdin=stdin, stdout=stdout, view=view, run=run) is expected
    assert agent_calls == ([(view, run)] if input_ok and output_ok else [])
    assert walk_calls == ([(view, run)] if input_ok and output_ok and harness is None else [])


def test_person_accepts_mintty_input_and_output_pipes(monkeypatch):
    class Stream:
        def __init__(self, fd):
            self.fd = fd

        def fileno(self):
            return self.fd

    stdin, stdout = Stream(10), Stream(11)
    names = {
        10: r"\msys-0123456789abcdef-pty0-from-master",
        11: r"\msys-0123456789abcdef-pty0-to-master",
    }
    view, run = object(), object()
    monkeypatch.setattr(_record, "_WINDOWS", True)
    monkeypatch.setattr(_record, "console", lambda fd: False)
    monkeypatch.setattr(_record, "_pipe_name", names.__getitem__)
    monkeypatch.setattr(_walk, "agent", lambda actual_view, actual_run: None)
    monkeypatch.setattr(_walk, "walk", lambda actual_view, actual_run: None)

    assert terminal.person(stdin=stdin, stdout=stdout, view=view, run=run)


def test_person_builds_one_default_view(monkeypatch):
    view, run = object(), object()
    made = []
    agent_calls = []
    walk_calls = []
    monkeypatch.setattr(_person, "_stream_terminal", lambda stream, *, is_output: True)
    monkeypatch.setattr(_view, "default_view", lambda: made.append(view) or view)
    monkeypatch.setattr(
        _walk, "agent",
        lambda actual_view, actual_run: agent_calls.append((actual_view, actual_run)))
    monkeypatch.setattr(
        _walk, "walk",
        lambda actual_view, actual_run: walk_calls.append((actual_view, actual_run)))

    assert terminal.person(stdin=object(), stdout=object(), run=run)
    assert made == [view]
    assert agent_calls == [(view, run)]
    assert walk_calls == [(view, run)]


def test_person_defaults_stdout_and_rejects_an_undecided_walk(monkeypatch):
    class UnreadableView:
        windows = False

        @staticmethod
        def read(pid):
            raise _view.Unread(pid, "ended")

    stdin, stdout = object(), object()
    streams = []
    view = UnreadableView()
    run = _walk.Run(12, "python", "moxi", None)
    monkeypatch.setattr(_person, "sys", SimpleNamespace(stdin=object(), stdout=stdout))
    monkeypatch.setattr(
        _person, "_stream_terminal",
        lambda stream, *, is_output: streams.append((stream, is_output)) or True)
    monkeypatch.setattr(_walk, "_known", lambda: {})

    assert isinstance(_walk.walk(view, run), Undecided)
    assert not terminal.person(stdin=stdin, view=view, run=run)
    assert streams == [(stdin, False), (stdout, True)]
