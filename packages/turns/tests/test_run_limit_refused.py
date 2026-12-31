"""The run limit's count of refused calls: in a turn with a calls limit, calls another
guard refused count on their own, and at their bound every later call is told to
finish."""

from __future__ import annotations

import os

import pytest

from moxi_turns import run_limit as rl
from moxi_turns import tool_list
from moxi_turns.guards import GUARDS, Deny, Found, Guard, Loaded, On, ToolCall
from moxi_turns.guards.run import GuardRunner, decide

#: Claude Code has a shell part on Windows only where it finds a bash.
GIT_BASH = {"CLAUDE_CODE_GIT_BASH_PATH": os.path.join("Git", "bin", "bash.exe")}
FINISH = "run limit reached ({n} calls refused in this turn): finish now"


@pytest.fixture(autouse=True)
def fresh_counts(monkeypatch, tmp_path):
    rl._reset()
    marks = tmp_path / "run-limit-marks"
    monkeypatch.setattr(rl, "store_dir", lambda harness, env=None: marks / harness)
    monkeypatch.setattr(rl, "_warn_settings", lambda env: None)
    monkeypatch.setattr(rl, "_clock", lambda: 100.75)
    yield
    rl._reset()


def call(tool="Read", tool_input=None, *, started_at=100.0, seconds=0, calls=0, env=None,
         use_id=None, agent_id=None, **kw):
    stamped = {**GIT_BASH, rl.RUN_LIMIT_ENV: rl.run_limit_stamp(seconds, calls),
               **dict(env or {})}
    return ToolCall(harness="claude", session_id="s1", agent_id=agent_id, tool=tool,
                    tool_use_id=use_id, input=tool_input or {}, env=stamped,
                    turn_started_at=started_at, **kw)


def refused(the_call) -> str | None:
    """`judge`, then the count of a call another guard refused, as the runner does: the
    run limit's own refusal, or None when it let the call through to be refused."""
    answer = rl.judge(the_call)
    if isinstance(answer, Deny):
        return answer.reason
    rl.refuse(the_call)
    return None


def admitted(the_call) -> str | None:
    answer = rl.judge(the_call) or rl.admit(the_call)
    return answer.reason if isinstance(answer, Deny) else None


def test_the_bound_is_the_calls_limit_and_never_under_five():
    assert rl.refused_bound(rl.Stamp(0, 3)) == 5
    assert rl.refused_bound(rl.Stamp(0, 20)) == 20
    assert rl.refused_bound(rl.Stamp(60, 0)) == 0
    for calls, bound in ((3, 5), (20, 20)):
        rl._reset()
        for n in range(bound):
            assert refused(call(calls=calls, use_id=f"c{n}")) is None, n
        assert admitted(call(calls=calls)) == FINISH.format(n=bound)


def test_under_the_bound_nothing_changes():
    for n in range(4):
        assert refused(call(calls=3, use_id=f"c{n}")) is None
    assert admitted(call(calls=3)) is None
    assert rl.calls_spent("s1", 100.0, call(calls=3).env) is False


def test_at_the_bound_every_call_is_refused_and_marked_but_the_report_command_runs():
    tools = {tool_list.TOOLS_ENV: tool_list.stamp(["read", rl.REPORT_COMMAND], "/work")}
    for n in range(5):
        refused(call(calls=3, env=tools, use_id=f"c{n}"))
    assert rl.run_limit_reached("claude", "s1") is False
    assert refused(call(calls=3, env=tools)) == FINISH.format(n=5)
    assert admitted(call("Bash", {"command": "ls"}, calls=3, env=tools)) == \
        FINISH.format(n=5)
    assert rl.run_limit_reached("claude", "s1") is True
    assert rl.calls_spent("s1", 100.0, call(calls=3).env) is True
    report = call("Bash", {"command": "moxi turns report 'done'"}, calls=3, env=tools)
    assert admitted(report) is None


def test_a_new_turn_starts_at_zero_and_a_steer_does_not():
    for n in range(5):
        refused(call(calls=3, use_id=f"c{n}"))
    steered = call(calls=3, limit_started_at=100.5)
    assert admitted(steered) == FINISH.format(n=5)
    assert admitted(call(calls=3, started_at=200.0)) is None


def test_with_no_calls_limit_nothing_counts(monkeypatch):
    for n in range(50):
        assert refused(call(seconds=60, use_id=f"c{n}")) is None
    assert admitted(call(seconds=60)) is None
    assert rl.calls_spent("s1", 100.0, call(seconds=60).env) is False
    monkeypatch.setattr(rl, "_clock", lambda: 160.0)
    assert admitted(call(seconds=60)) == "run limit reached (1 calls, 60 s): finish now"


def test_a_call_judged_twice_counts_once():
    for _ in range(10):
        assert refused(call(calls=3, use_id="same")) is None
    assert admitted(call(calls=3)) is None
    for n in range(4):
        refused(call(calls=3, use_id=f"c{n}"))
    assert admitted(call(calls=3)) == FINISH.format(n=5)


def test_refused_calls_do_not_use_up_the_calls_limit():
    for n in range(4):
        refused(call(calls=3, use_id=f"c{n}"))
    assert [admitted(call(calls=3)) for _ in range(3)] == [None] * 3
    assert admitted(call(calls=3)) == "run limit reached (3 calls, 0 s): finish now"


def test_the_listed_report_command_counts_no_refusal():
    tools = {tool_list.TOOLS_ENV: tool_list.stamp(["read", rl.REPORT_COMMAND], "/work")}
    for n in range(10):
        refused(call("Bash", {"command": "moxi turns report 'done'"}, calls=3, env=tools,
                     use_id=f"c{n}"))
    assert admitted(call(calls=3, env=tools)) is None


# -- through the guard runner ------------------------------------------------------------


def _loaded(*extra: Guard) -> Loaded:
    by_name = {item.name: item for item in GUARDS}
    on = [On(Found(tool_list.GUARD_ID, by_name["tool-list"], "module", module="turns"),
             ("sessions",)),
          On(Found(rl.GUARD_ID, by_name["run-limit"], "module", module="turns"),
             ("sessions",))]
    on.extend(On(Found(f"t.{g.name}", g, "module", module="t"), ("switch",)) for g in extra)
    return Loaded(on=tuple(on))


def _env(seconds=0, calls=3) -> dict[str, str]:
    return {**GIT_BASH, rl.RUN_LIMIT_ENV: rl.run_limit_stamp(seconds, calls),
            tool_list.TOOLS_ENV: tool_list.stamp(["read", rl.REPORT_COMMAND], "/work")}


@pytest.fixture
def runner(tmp_path):
    made: list[GuardRunner] = []

    def make(env, loaded=None) -> GuardRunner:
        r = GuardRunner("claude", env=env, settings=lambda: ([], 1000),
                        load=lambda _on: loaded or _loaded(), record=lambda *a: None,
                        clear=lambda *a: None, seen_path=tmp_path / "seen.json")
        r.reload()
        made.append(r)
        return r

    yield make
    for r in made:
        r.close()


def ask(r: GuardRunner, the_call: ToolCall) -> str | None:
    """`the_call` as Claude's runner asks it: a data-only entry refuses it there, which
    tells the endpoint with `refused` when the run limit covers the call too."""
    decision = decide(r.entries, the_call.tool, the_call.agent_id, the_call.input)
    if decision.deny is not None:
        if rl.GUARD_ID not in decision.covering:
            return decision.deny
        return r.ask(the_call, [rl.GUARD_ID], refused=decision.deny).deny
    return r.ask(the_call, decision.ask).deny


def test_the_call_that_reaches_the_bound_keeps_its_guards_reason(runner):
    env = _env()
    r = runner(env)
    bash = call("Bash", {"command": "echo no"}, calls=3, env=env)
    reasons = [ask(r, ToolCall(**{**bash.__dict__, "tool_use_id": f"b{n}"}))
               for n in range(5)]
    assert all(reason.startswith(tool_list.REFUSAL.format(tool="Bash"))
               for reason in reasons)
    # The next call, whichever it is, and one the tool list refuses too, is told to finish.
    assert ask(r, call(calls=3, env=env)) == FINISH.format(n=5)
    assert ask(r, ToolCall(**{**bash.__dict__, "tool_use_id": "b9"})) == FINISH.format(n=5)
    report = call("Bash", {"command": "moxi turns report 'done'"}, calls=3, env=env)
    assert ask(r, report) is None


def test_every_guard_that_refuses_counts(runner):
    data_only = Guard(name="no-write", calls={"claude": ("Write",)}, deny="no writes")
    unloaded = Guard(name="broken", calls={"claude": ("Read",)}, match={"file_path": "^/b$"},
                     judge="moxi_turns.nope:judge", on_error="deny")
    env = _env()
    r = runner(env, _loaded(data_only, unloaded))
    write = ask(r, call("Write", {"file_path": "/a"}, calls=3, env=env, use_id="w"))
    assert write == "no writes"
    broke = ask(r, call("Read", {"file_path": "/b"}, calls=3, env=env, use_id="e"))
    assert broke is not None and "t.broken" in broke
    bash = ask(r, call("Bash", {"command": "echo no"}, calls=3, env=env, use_id="b"))
    assert bash.startswith(tool_list.REFUSAL.format(tool="Bash"))
    # A call the runner of the harness refused itself, by its copy of the table.
    by_runner = r.ask(call(calls=3, env=env, use_id="r1"), [rl.GUARD_ID],
                      refused="refused by the runner")
    assert by_runner.deny == "refused by the runner"
    r.set_fork_list("fork-1", tool_list.stamp(["read"], "/work"))
    fork = call("Bash", {"command": "echo no"}, calls=3, env=env, use_id="f",
                agent_id="fork-1")
    assert ask(r, fork).startswith(tool_list.REFUSAL.format(tool="Bash"))
    assert ask(r, call(calls=3, env=env)) == FINISH.format(n=5)


def test_the_run_limits_own_refusals_and_the_ask_step_do_not_count(runner, monkeypatch):
    at_ask = Guard(name="ask-no", calls={"claude": ("*",)}, deny="not asked", step="ask")
    env = _env(seconds=60, calls=3)
    r = runner(env, _loaded(at_ask))
    for n in range(10):
        at = r.ask(call(calls=3, seconds=60, env=env, use_id=f"a{n}"), ["t.ask-no"], "ask")
        assert at.deny == "not asked"
    monkeypatch.setattr(rl, "_clock", lambda: 170.0)
    bash = call("Bash", {"command": "echo no"}, calls=3, seconds=60, env=env)
    for n in range(10):
        assert ask(r, ToolCall(**{**bash.__dict__, "tool_use_id": f"b{n}"})) == \
            "run limit reached (0 calls, 70 s): finish now"
    # A steer starts the seconds again: none of those refusals counted.
    steered = call(calls=3, seconds=60, env=env, limit_started_at=160.0)
    assert ask(r, steered) is None


def test_with_no_calls_limit_the_runner_counts_nothing(runner):
    env = _env(seconds=60, calls=0)
    r = runner(env)
    bash = call("Bash", {"command": "echo no"}, seconds=60, env=env)
    for n in range(20):
        assert ask(r, ToolCall(**{**bash.__dict__, "tool_use_id": f"b{n}"})) \
            .startswith(tool_list.REFUSAL.format(tool="Bash"))
    assert ask(r, call(seconds=60, env=env)) is None


def test_the_leg_carries_the_runners_refusal_only_at_the_call_step():
    from moxi_turns.claude_endpoint import refused_of

    assert refused_of({"refused": "no"}, "call") == "no"
    assert refused_of({"refused": "no"}, "ask") is None
    assert refused_of({"refused": ""}, "call") is None
    assert refused_of({"refused": 3}, "call") is None
    assert refused_of({}, "call") is None
