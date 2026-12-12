"""The person test over the terminal's streams, agent test and process walk."""

from __future__ import annotations

import pytest

from moxi import terminal
from moxi.terminal import _person, _walk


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
    streams = {stdin: input_ok, stdout: output_ok}
    agent_calls = []
    walk_calls = []

    monkeypatch.setattr(_person, "keyboard", streams.__getitem__)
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
