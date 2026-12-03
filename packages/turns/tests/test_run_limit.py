"""The run-limit stamp, per-turn counter, report exception and shipped guard."""

from __future__ import annotations

import pytest

import moxi_turns
from moxi_turns import run_limit as rl
from moxi_turns import tool_list
from moxi_turns.guards import GUARDS, Deny, Found, Loaded, On, ToolCall
from moxi_turns.guards.run import GuardRunner, decide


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
    if answer is None:
        answer = rl.admit(the_call)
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


def test_a_call_refused_by_the_tool_list_does_not_use_the_call_limit(monkeypatch,
                                                                    tmp_path):
    monkeypatch.setattr(rl, "_clock", lambda: 100.75)
    by_name = {item.name: item for item in GUARDS}
    loaded = Loaded(on=(
        On(Found(tool_list.GUARD_ID, by_name["tool-list"], "module", module="turns"),
           ("sessions",)),
        On(Found(rl.GUARD_ID, by_name["run-limit"], "module", module="turns"),
           ("sessions",)),
    ))
    env = {
        rl.RUN_LIMIT_ENV: rl.run_limit_stamp(60, 2),
        tool_list.TOOLS_ENV: tool_list.stamp(["read"], "/work"),
    }
    runner = _runner("claude", env, loaded, tmp_path)

    def ask(the_call):
        decision = decide(runner.entries, the_call.tool, the_call.agent_id, the_call.input)
        assert decision.deny is None
        return runner.ask(the_call, decision.ask).deny

    try:
        runner.reload()
        refused = call("Bash", {"command": "echo no"}, calls=2, env=env)
        assert ask(refused).startswith(tool_list.REFUSAL.format(tool="Bash"))
        assert ask(call(calls=2, env=env)) is None
        assert ask(call(calls=2, env=env)) is None
        assert ask(call(calls=2, env=env)) == \
            "run limit reached (2 calls, 0 s): finish now"
    finally:
        runner.close()


def test_a_forks_tool_list_refusal_does_not_use_the_call_limit(monkeypatch, tmp_path):
    monkeypatch.setattr(rl, "_clock", lambda: 100.75)
    by_name = {item.name: item for item in GUARDS}
    loaded = Loaded(on=(
        On(Found(tool_list.GUARD_ID, by_name["tool-list"], "module", module="turns"),
           ("sessions",)),
        On(Found(rl.GUARD_ID, by_name["run-limit"], "module", module="turns"),
           ("sessions",)),
    ))
    env = {rl.RUN_LIMIT_ENV: rl.run_limit_stamp(60, 2)}
    runner = _runner("claude", env, loaded, tmp_path)
    runner.set_fork_list("fork-1", tool_list.stamp(["read"], "/work"))

    def ask(the_call):
        decision = decide(runner.entries, the_call.tool, the_call.agent_id, the_call.input)
        assert decision.deny is None
        return runner.ask(the_call, decision.ask).deny

    try:
        runner.reload()
        refused = call("Bash", {"command": "echo no"}, calls=2, env=env)
        refused = ToolCall(**{**refused.__dict__, "agent_id": "fork-1"})
        assert ask(refused).startswith(tool_list.REFUSAL.format(tool="Bash"))
        admitted = call(calls=2, env=env)
        admitted = ToolCall(**{**admitted.__dict__, "agent_id": "fork-1"})
        assert ask(admitted) is None
        assert ask(admitted) is None
        assert ask(admitted) == "run limit reached (2 calls, 0 s): finish now"
    finally:
        runner.close()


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


def _runner(harness: str, env: dict[str, str], loaded: Loaded, tmp_path) -> GuardRunner:
    return GuardRunner(harness, env=env, settings=lambda: ([], 1000),
                       load=lambda _on: loaded, record=lambda *a: None,
                       clear=lambda *a: None, seen_path=tmp_path / "seen.json")


def test_a_stamped_session_whose_table_lacks_the_guard_gets_its_stand_in(tmp_path):
    env = {rl.RUN_LIMIT_ENV: rl.run_limit_stamp(1, 1)}
    read_call = ToolCall(harness="claude", session_id="s1", agent_id=None, tool="Read",
                         env=env, turn_started_at=100.0)
    for harness in ("claude", "codex"):
        runner = _runner(harness, env, Loaded(), tmp_path)
        try:
            # Before any table loads, a stamped session still fails closed.
            before = runner.ask(ToolCall(**{**read_call.__dict__, "harness": harness}),
                                [rl.GUARD_ID])
            assert before.deny == rl.NO_GUARD
            table = runner.reload()
            if harness == "claude":
                assert rl.STAND_IN in runner.stand_in and table == []
            else:
                assert [e["id"] for e in table] == ["stand-in:run_limit"]
                assert table[0]["deny"] == rl.NO_GUARD and table[0]["calls"] == ["*"]
                assert decide(runner.entries, "Read", None, {}).deny == rl.NO_GUARD
            after = runner.ask(ToolCall(**{**read_call.__dict__, "harness": harness}),
                               [rl.GUARD_ID])
            assert after.deny == rl.NO_GUARD
        finally:
            runner.close()


def test_a_stamped_session_with_the_guard_and_an_unstamped_one_get_no_stand_in(tmp_path):
    guard = {item.name: item for item in GUARDS}["run-limit"]
    found = Found(rl.GUARD_ID, guard, "module", module="turns")
    on = Loaded(on=(On(found, ("sessions",)),))
    stamped = _runner("claude", {rl.RUN_LIMIT_ENV: rl.run_limit_stamp(10, 2)}, on, tmp_path)
    plain = _runner("codex", {}, Loaded(), tmp_path)
    for runner in (stamped, plain):
        try:
            table = runner.reload()
            assert rl.STAND_IN not in runner.stand_in
            assert not any(e["id"].startswith("stand-in:run_limit") for e in table)
        finally:
            runner.close()


def test_the_run_limit_stand_in_preserves_only_a_listed_safe_report_command(tmp_path):
    tl_guard = {item.name: item for item in GUARDS}["tool-list"]
    tl_loaded = Loaded(on=(On(Found(tool_list.GUARD_ID, tl_guard, "module", module="turns"),
                              ("sessions",)),))
    env = {
        rl.RUN_LIMIT_ENV: rl.run_limit_stamp(1, 1),
        tool_list.TOOLS_ENV: tool_list.stamp(["read", rl.REPORT_COMMAND], "/work"),
    }
    runner = _runner("claude", env, tl_loaded, tmp_path)
    try:
        runner.reload()
        assert rl.STAND_IN in runner.stand_in
        assert tool_list.STAND_IN not in runner.stand_in
        read = ToolCall(harness="claude", session_id="s1", agent_id=None, tool="Read",
                        env=env, turn_started_at=100.0)
        assert runner.ask(read, [tool_list.GUARD_ID]).deny == rl.NO_GUARD
        ls = ToolCall(harness="claude", session_id="s1", agent_id=None, tool="Bash",
                      input={"command": "ls"}, env=env, turn_started_at=100.0)
        assert runner.ask(ls, [tool_list.GUARD_ID]).deny == rl.NO_GUARD
        report = ToolCall(harness="claude", session_id="s1", agent_id=None, tool="Bash",
                          input={"command": "moxi turns report 'done\nline 2'"},
                          env=env, turn_started_at=100.0)
        assert runner.ask(report, [tool_list.GUARD_ID]).deny is None
        for bad_input in (
            {"command": "moxi turns report 'ok'; rm -rf x"},
            {"command": 'moxi turns report "$(touch x)"'},
            {"command": "moxi turns report 'ok' extra"},
            {"command": "moxi turns report 'ok'", "run_in_background": True},
            {"command": "moxi turns report 'ok'", "timeout": 5000},
        ):
            bad = ToolCall(harness="claude", session_id="s1", agent_id=None, tool="Bash",
                           input=bad_input, env=env, turn_started_at=100.0)
            assert runner.ask(bad, [tool_list.GUARD_ID]).deny is not None, bad_input
    finally:
        runner.close()

    unlisted_env = {rl.RUN_LIMIT_ENV: rl.run_limit_stamp(1, 1)}
    unlisted = _runner("claude", unlisted_env, Loaded(), tmp_path)
    try:
        unlisted.reload()
        report = ToolCall(harness="claude", session_id="s1", agent_id=None, tool="Bash",
                          input={"command": "moxi turns report 'done'"},
                          env=unlisted_env, turn_started_at=100.0)
        assert unlisted.ask(report, [rl.GUARD_ID]).deny == rl.NO_GUARD
    finally:
        unlisted.close()

    codex = _runner("codex", env, Loaded(), tmp_path)
    try:
        table = codex.reload()
        assert any(e["id"] == "stand-in:run_limit" for e in table)
        ok_call = ToolCall(harness="codex", session_id="s1", agent_id=None, tool="Bash",
                           input={"command": "moxi turns report 'done'"}, env=env)
        bad_call = ToolCall(harness="codex", session_id="s1", agent_id=None, tool="Bash",
                            input={"command": "moxi turns report 'ok'; ls"}, env=env)
        assert codex.ask(ok_call, ["stand-in:run_limit"]).deny is None
        assert codex.ask(bad_call, ["stand-in:run_limit"]).deny == rl.NO_GUARD
    finally:
        codex.close()


def test_the_runners_copy_of_the_run_limit_stand_in_is_the_guards():
    import re
    from pathlib import Path

    source = (Path(moxi_turns.__file__).parent / "claude" / "moxi-turns" / "hooks"
              / "register.ts").read_text()
    found = re.search(r'export const NO_RUN_LIMIT_DENY = "([^"]*)"', source)
    assert found is not None and found.group(1) == rl.NO_GUARD
    assert f"'{rl.GUARD_ID}'" in source and f"'{rl.STAND_IN}'" in source
    assert f"'{rl.REPORT_COMMAND}'" in source
