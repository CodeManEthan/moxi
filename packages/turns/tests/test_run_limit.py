"""The run-limit stamp, per-turn counter, report exception and shipped guard."""

from __future__ import annotations

import pytest

import moxi_turns
from moxi_turns import run_limit as rl
from moxi_turns import tool_list
from moxi_turns.guards import GUARDS, Deny, ToolCall


@pytest.fixture(autouse=True)
def fresh_counts():
    rl._reset()
    yield
    rl._reset()


def call(tool="Read", tool_input=None, *, started_at=100.0, session_id="s1",
         seconds=0, calls=0, env=None):
    stamped = {rl.RUN_LIMIT_ENV: rl.run_limit_stamp(seconds, calls), **dict(env or {})}
    return ToolCall(harness="claude", session_id=session_id, agent_id=None, tool=tool,
                    input=tool_input or {}, env=stamped, turn_started_at=started_at)


def denied(the_call) -> str | None:
    answer = rl.judge(the_call)
    return answer.reason if isinstance(answer, Deny) else None


def test_the_stamp_holds_both_nonnegative_numbers_and_turns_the_guard_on():
    assert moxi_turns.RUN_LIMIT_ENV == rl.RUN_LIMIT_ENV
    stamped = rl.run_limit_stamp(60, 8)
    assert rl.read_stamp(stamped) == rl.Stamp(60, 8)
    assert rl.stamped({rl.RUN_LIMIT_ENV: stamped}) is True
    assert rl.stamped({rl.RUN_LIMIT_ENV: " "}) is False
    for bad in ("not json", "[]", '{}', '{"s":0,"calls":0}',
                '{"s":-1,"calls":2}', '{"s":1.5,"calls":2}',
                '{"s":true,"calls":2}', '{"s":1,"calls":"2"}'):
        assert rl.read_stamp(bad) is None, bad


def test_the_call_limit_allows_n_calls_then_refuses_every_later_one(monkeypatch):
    monkeypatch.setattr(rl, "_clock", lambda: 100.75)
    limited = call(calls=2)
    assert denied(limited) is None
    assert denied(limited) is None
    assert denied(limited) == "run limit reached (2 calls, 0 s): finish now"
    assert denied(limited) == "run limit reached (2 calls, 0 s): finish now"


def test_the_seconds_limit_counts_from_the_turn_start(monkeypatch):
    now = [159.9]
    monkeypatch.setattr(rl, "_clock", lambda: now[0])
    limited = call(seconds=60)
    assert denied(limited) is None
    now[0] = 160.0
    assert denied(limited) == "run limit reached (1 calls, 60 s): finish now"


def test_a_new_turn_starts_with_no_calls(monkeypatch):
    monkeypatch.setattr(rl, "_clock", lambda: 200.0)
    assert denied(call(started_at=100.0, calls=1)) is None
    assert denied(call(started_at=100.0, calls=1)) is not None
    assert denied(call(started_at=200.0, calls=1)) is None


def test_a_missing_turn_start_or_bad_stamp_refuses():
    assert denied(call(started_at=None, calls=1)) == rl.NO_TURN
    bad = call(calls=1)
    bad = ToolCall(**{**bad.__dict__, "env": {rl.RUN_LIMIT_ENV: "bad"}})
    assert denied(bad) == rl.BAD_STAMP


def test_the_reporting_childs_report_command_remains_available(monkeypatch):
    monkeypatch.setattr(rl, "_clock", lambda: 200.0)
    tools = tool_list.stamp([rl.REPORT_COMMAND], "/work")
    env = {tool_list.TOOLS_ENV: tools}
    report = call("Bash", {"command": "moxi turns report 'done'"}, started_at=100.0,
                  seconds=1, env=env)
    assert denied(report) is None
    attempt = call("Bash", {"command": 'moxi turns report "wrong form"'},
                   started_at=100.0, seconds=1, env=env)
    assert denied(attempt) is None
    ordinary = call("Bash", {"command": "ls"}, started_at=100.0, seconds=1, env=env)
    assert denied(ordinary) == "run limit reached (0 calls, 100 s): finish now"


def test_the_report_exception_needs_the_listed_command(monkeypatch):
    monkeypatch.setattr(rl, "_clock", lambda: 200.0)
    report = call("Bash", {"command": "moxi turns report 'done'"}, started_at=100.0,
                  seconds=1)
    assert denied(report) == "run limit reached (0 calls, 100 s): finish now"


def test_the_shipped_guard_covers_claude_calls_and_runs_by_the_stamp():
    guard = {item.name: item for item in GUARDS}["run-limit"]
    assert guard.problems() == []
    assert guard.calls == {"claude": ("*",)}
    assert (guard.judge, guard.on_error, guard.sessions, guard.switch) == (
        "moxi_turns.run_limit:judge", "deny", "moxi_turns.run_limit:stamped", None)
