"""The run-limit stamp, per-turn counter, report exception and shipped guard."""

from __future__ import annotations

import os

import pytest

import moxi_turns
from moxi_turns import run_limit as rl
from moxi_turns import tool_list
from moxi_turns.guards import GUARDS, Deny, Found, Loaded, On, ToolCall
from moxi_turns.guards.run import GuardRunner, decide

#: Where Claude Code's bash is, as a person on Windows tells it: Claude Code has a shell
#: part there only where it finds a bash, so the tests that call `Bash` say where it is.
GIT_BASH = {"CLAUDE_CODE_GIT_BASH_PATH": os.path.join("Git", "bin", "bash.exe")}


@pytest.fixture(autouse=True)
def fresh_counts(monkeypatch, tmp_path):
    rl._reset()
    marks = tmp_path / "run-limit-marks"
    monkeypatch.setattr(rl, "store_dir", lambda harness, env=None: marks / harness)
    monkeypatch.setattr(rl, "_warn_settings", lambda env: (80, ""))
    yield
    rl._reset()


def call(tool="Read", tool_input=None, *, started_at=100.0, session_id="s1",
         seconds=0, calls=0, env=None, **kw):
    stamped = {rl.RUN_LIMIT_ENV: rl.run_limit_stamp(seconds, calls), **dict(env or {})}
    return ToolCall(harness="claude", session_id=session_id, agent_id=None, tool=tool,
                    input=tool_input or {}, env=stamped, turn_started_at=started_at, **kw)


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
        **GIT_BASH,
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
    env = {**GIT_BASH, rl.RUN_LIMIT_ENV: rl.run_limit_stamp(60, 2)}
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
    env = {**GIT_BASH, tool_list.TOOLS_ENV: tools}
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


def test_the_shipped_guard_covers_claude_and_pi_calls_and_runs_by_the_stamp():
    guard = {item.name: item for item in GUARDS}["run-limit"]
    assert guard.problems() == []
    assert guard.calls == {"claude": ("*",), "grok": ("*",), "pi": ("*",)}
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
        **GIT_BASH,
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


# -- the warning and the reached read --------------------------------------------------


def admitted(the_call):
    """`judge` then `admit`, as the runner calls them."""
    return rl.judge(the_call) or rl.admit(the_call)


def test_the_warning_lands_once_a_turn_at_its_percent_then_the_limit_refuses(monkeypatch):
    from moxi_turns.guards import Allow

    monkeypatch.setattr(rl, "_clock", lambda: 100.75)
    answers = [admitted(call(calls=6)) for _ in range(7)]
    assert answers[:4] == [None] * 4
    assert isinstance(answers[4], Allow)
    assert answers[4].line == rl.WARNING_REPORT.replace("{limit}", "6 calls")
    assert "write your hand-off into your report" in answers[4].line
    assert answers[5] is None
    assert isinstance(answers[6], Deny)
    assert answers[6].reason == "run limit reached (6 calls, 0 s): finish now"
    # The next turn warns again at its own fifth call.
    again = [admitted(call(calls=6, started_at=200.0)) for _ in range(5)]
    assert again[:4] == [None] * 4 and isinstance(again[4], Allow)


def test_the_seconds_bound_warns_at_its_percent(monkeypatch):
    from moxi_turns.guards import Allow

    clock = [100.0]
    monkeypatch.setattr(rl, "_clock", lambda: clock[0])
    assert admitted(call(seconds=100)) is None
    clock[0] = 180.0
    warned = admitted(call(seconds=100))
    assert isinstance(warned, Allow) and "100 seconds" in warned.line
    assert admitted(call(seconds=100)) is None


def test_a_restart_gives_the_seconds_again_and_keeps_the_call_count(monkeypatch):
    now = [110.0]
    monkeypatch.setattr(rl, "_clock", lambda: now[0])
    monkeypatch.setattr(rl, "_warn_settings", lambda env: None)
    assert denied(call(seconds=60, calls=3)) is None
    now[0] = 170.0
    assert denied(call(seconds=60, calls=3, limit_started_at=150.0)) is None
    now[0] = 210.0
    assert denied(call(seconds=60, calls=3, limit_started_at=150.0)) == \
        "run limit reached (2 calls, 60 s): finish now"
    now[0] = 205.0
    assert denied(call(seconds=60, calls=3, limit_started_at=150.0)) is None
    assert denied(call(seconds=60, calls=3, limit_started_at=204.0)) == \
        "run limit reached (3 calls, 1 s): finish now"


def test_the_warning_comes_again_for_each_restart_by_the_seconds_only(monkeypatch):
    now = [148.0]
    monkeypatch.setattr(rl, "_clock", lambda: now[0])

    def line(**kw):
        return getattr(admitted(call(seconds=60, calls=10, **kw)), "line", None)

    assert "60 seconds" in line()                   # 48 s of 60
    assert line() is None
    assert line(limit_started_at=147.0) is None
    now[0] = 195.0
    assert "60 seconds" in line(limit_started_at=147.0)
    assert line(limit_started_at=147.0) is None
    for _ in range(4):                              # past 80% of the calls too
        assert line(limit_started_at=194.0) is None


def test_warn_percent_zero_gives_no_warning(monkeypatch):
    monkeypatch.setattr(rl, "_clock", lambda: 100.75)
    monkeypatch.setattr(rl, "_warn_settings", lambda env: None)
    answers = [admitted(call(calls=6)) for _ in range(7)]
    assert answers[:6] == [None] * 6 and isinstance(answers[6], Deny)


def test_the_warning_names_the_launchs_handoff_file(monkeypatch):
    monkeypatch.setattr(rl, "_clock", lambda: 100.75)
    stamped = rl.run_limit_stamp(5400, 6, handoff_to="/q/job/3.md")
    assert rl.read_stamp(stamped) == rl.Stamp(5400, 6, "/q/job/3.md")
    assert rl.read_stamp(rl.run_limit_stamp(0, 6)).handoff_to is None
    env = {rl.RUN_LIMIT_ENV: stamped}
    line = [admitted(call(env=env)) for _ in range(5)][4].line
    assert line == ("the run limit stops your tools at 6 calls or 5400 seconds; finish "
                    "the smallest safe unit, commit it, write your hand-off to /q/job/3.md "
                    "with its first line `state: left`, `state: blocked: <why>` or "
                    "`state: done`, and stop")


def test_the_warning_text_setting_fills_its_placeholders():
    limit = rl.Stamp(60, 6, "/h.md")
    assert rl.warning(limit, "{calls}/{seconds}/{limit}/{handoff}") == \
        "6/60/6 calls or 60 seconds//h.md"
    assert rl.warning(rl.Stamp(60, 0), "to {handoff}") == "to your report"


def test_the_warning_settings_read_from_turns_config(monkeypatch):
    from moxi_turns import config

    monkeypatch.undo()
    monkeypatch.setattr(config, "load", lambda env=None: {
        rl.WARN_PERCENT_KEY: 50, rl.WARNING_TEXT_KEY: "at {calls}"})
    assert rl._warn_settings({}) == (50, "at {calls}")
    monkeypatch.setattr(config, "load", lambda env=None: {
        rl.WARN_PERCENT_KEY: 0, rl.WARNING_TEXT_KEY: ""})
    assert rl._warn_settings({}) is None

    def broken(env=None):
        raise ValueError("bad config")

    monkeypatch.setattr(config, "load", broken)
    assert rl._warn_settings({}) == (rl.WARN_PERCENT_DEFAULT, "")


def test_the_runner_adds_the_warning_line_to_the_admitted_call(monkeypatch, tmp_path):
    monkeypatch.setattr(rl, "_clock", lambda: 100.75)
    by_name = {item.name: item for item in GUARDS}
    loaded = Loaded(on=(
        On(Found(rl.GUARD_ID, by_name["run-limit"], "module", module="turns"),
           ("sessions",)),))
    env = {rl.RUN_LIMIT_ENV: rl.run_limit_stamp(0, 2)}
    runner = _runner("claude", env, loaded, tmp_path)
    try:
        runner.reload()
        decision = decide(runner.entries, "Read", None, {})
        first = runner.ask(call(env=env), decision.ask)
        second = runner.ask(call(env=env), decision.ask)
        third = runner.ask(call(env=env), decision.ask)
        assert first.deny is None and first.lines == ()
        assert second.deny is None
        assert second.lines == (rl.WARNING_REPORT.replace("{limit}", "2 calls"),)
        assert third.deny == "run limit reached (2 calls, 0 s): finish now"
    finally:
        runner.close()


def test_run_limit_reached_reads_the_sessions_mark(monkeypatch, tmp_path):
    monkeypatch.setattr(rl, "_clock", lambda: 100.75)
    assert rl.run_limit_reached("claude", "s1") is False
    assert [denied(call(calls=1)) for _ in range(2)][1] is not None
    assert rl.run_limit_reached("claude", "s1") is True
    assert rl.run_limit_reached("claude", "s2") is False
    assert rl.run_limit_reached("codex", "s1") is False
    assert rl.run_limit_reached("grok", "s1") is None
    assert rl.run_limit_reached("claude", "") is None
    blocked = tmp_path / "blocked"
    blocked.write_text("not a folder")
    monkeypatch.setattr(rl, "store_dir", lambda harness, env=None: blocked)
    assert rl.run_limit_reached("claude", "s1") is None


def test_the_api_names_the_reached_read_and_the_guards_harnesses():
    assert moxi_turns.run_limit_reached is rl.run_limit_reached
    assert moxi_turns.run_limit_covers("claude") is True
    assert moxi_turns.run_limit_covers("codex") is False
    assert moxi_turns.run_limit_covers("opencode") is False
    assert moxi_turns.run_limit_covers("pi") is True


def test_a_pi_sessions_refusal_is_marked_and_read_back(monkeypatch):
    monkeypatch.setattr(rl, "_clock", lambda: 100.75)
    assert rl.run_limit_reached("pi", "pi-s1") is False
    pi_call = call(calls=1, session_id="pi-s1")
    pi_call = ToolCall(**{**pi_call.__dict__, "harness": "pi", "tool": "read"})
    assert [denied(pi_call) for _ in range(2)][1] is not None
    assert rl.run_limit_reached("pi", "pi-s1") is True
    assert rl.run_limit_reached("claude", "pi-s1") is False
    rl.mark_refused("pi", "pi-s2")
    assert rl.run_limit_reached("pi", "pi-s2") is True


def test_a_codemode_call_and_each_call_its_script_makes_count_on_pi():
    def pi(tool, tool_use_id):
        base = call(calls=2, session_id="pi-s3")
        return ToolCall(**{**base.__dict__, "harness": "pi", "tool": tool,
                           "tool_use_id": tool_use_id})

    assert denied(pi("codemode", "c1")) is None
    assert denied(pi("read", "c1/1")) is None
    assert denied(pi("bash", "c1/2")).startswith("run limit reached (2 calls,")


# -- every run-limit refusal marks the session -----------------------------------------


def _bad_stamp(the_call):
    return ToolCall(**{**the_call.__dict__, "env": {rl.RUN_LIMIT_ENV: "bad"}})


@pytest.mark.parametrize("step", ["judge", "admit"])
@pytest.mark.parametrize("kind", ["bad stamp", "no turn"])
def test_a_fail_closed_refusal_marks_the_session(step, kind):
    the_call = _bad_stamp(call(calls=5)) if kind == "bad stamp" \
        else call(started_at=None, calls=5)
    answer = getattr(rl, step)(the_call)
    assert answer.reason == (rl.BAD_STAMP if kind == "bad stamp" else rl.NO_TURN)
    assert rl.run_limit_reached("claude", "s1") is True
    assert rl.run_limit_reached("claude", "s2") is False


def test_the_stand_in_judge_marks_what_it_refuses_and_not_the_report_command():
    env = {rl.RUN_LIMIT_ENV: rl.run_limit_stamp(1, 1),
           tool_list.TOOLS_ENV: tool_list.stamp(["read", rl.REPORT_COMMAND], "/work")}
    report = ToolCall(harness="codex", session_id="s1", agent_id=None, tool="Bash",
                      input={"command": "moxi turns report 'done'"}, env=env)
    assert rl.stand_in_judge(report) is None
    assert rl.run_limit_reached("codex", "s1") is False
    ls = ToolCall(**{**report.__dict__, "input": {"command": "ls"}})
    assert rl.stand_in_judge(ls).reason == rl.NO_GUARD
    assert rl.run_limit_reached("codex", "s1") is True


def test_the_runners_missing_guard_refusal_marks_once_the_table_loaded(tmp_path):
    env = {rl.RUN_LIMIT_ENV: rl.run_limit_stamp(1, 1)}
    read_call = ToolCall(harness="claude", session_id="s1", agent_id=None, tool="Read",
                         env=env, turn_started_at=100.0)
    runner = _runner("claude", env, Loaded(), tmp_path)
    try:
        # Before the table loads the refusal is the endpoint starting: no mark.
        assert runner.ask(read_call, [rl.GUARD_ID]).deny == rl.NO_GUARD
        assert rl.run_limit_reached("claude", "s1") is False
        runner.reload()
        assert runner.ask(read_call, [rl.GUARD_ID]).deny == rl.NO_GUARD
        assert rl.run_limit_reached("claude", "s1") is True
    finally:
        runner.close()


def test_codexs_stand_in_entry_marks_the_session(tmp_path):
    from types import SimpleNamespace

    from moxi_turns.codex import CodexHarness

    env = {rl.RUN_LIMIT_ENV: rl.run_limit_stamp(1, 1)}
    runner = _runner("codex", env, Loaded(), tmp_path)
    try:
        runner.reload()
        host = SimpleNamespace(guards=runner, name="codex", session_id="thread-1",
                               endpoint=SimpleNamespace(env=env))
        frame = {"tool_name": "Read", "tool_input": {}, "tool_use_id": "exec-1"}
        assert CodexHarness.pre_tool(host, frame) == {"deny": rl.NO_GUARD}
        assert rl.run_limit_reached("codex", "thread-1") is True
    finally:
        runner.close()


def test_the_guards_only_pings_stand_in_entry_marks_the_session(tmp_path):
    from moxi_turns import guards_ping

    env = {rl.RUN_LIMIT_ENV: rl.run_limit_stamp(1, 1)}
    ping = guards_ping.Ping("codex", env=env)
    ping.guards = _runner("codex", env, Loaded(), tmp_path)
    try:
        line = ping.judge({"session_id": "s-9", "tool_name": "Read", "tool_input": {}})
        assert rl.NO_GUARD in line
        assert rl.run_limit_reached("codex", "s-9") is True
    finally:
        ping.close()


def test_the_claude_endpoints_refusal_path_marks_its_session():
    from types import SimpleNamespace

    from moxi_turns import claude_leg as leg
    from moxi_turns.claude_endpoint import ClaudeHarness

    known = SimpleNamespace(_carry=None, endpoint=SimpleNamespace(
        ledger=SimpleNamespace(session_id="s-known"), env={}, refresh_code=dict))
    assert ClaudeHarness.handle(known, leg.PATH_RUN_LIMIT_REFUSED,
                                {"session_id": "s-body"}) == {}
    assert rl.run_limit_reached("claude", "s-known") is True
    assert rl.run_limit_reached("claude", "s-body") is False
    unknown = SimpleNamespace(_carry=None, endpoint=SimpleNamespace(
        ledger=SimpleNamespace(session_id=None), env={}, refresh_code=dict))
    assert ClaudeHarness.handle(unknown, leg.PATH_RUN_LIMIT_REFUSED,
                                {"session_id": "s-body"}) == {}
    assert rl.run_limit_reached("claude", "s-body") is True
    with pytest.raises(leg.BadRequest):
        ClaudeHarness.handle(unknown, leg.PATH_RUN_LIMIT_REFUSED, {})
