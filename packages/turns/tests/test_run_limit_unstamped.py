"""The run-limit guard in a session with no stamp, and in one whose stamp is there."""

from __future__ import annotations

import os

import pytest

from moxi_turns import run_limit as rl
from moxi_turns.guards import GUARDS, Allow, Deny, Found, Loaded, On, ToolCall
from moxi_turns.guards.run import GuardRunner, decide

#: Where Claude Code's bash is, as a person on Windows tells it: Claude Code has a shell
#: part there only where it finds a bash, so the tests that call `Bash` say where it is.
GIT_BASH = {"CLAUDE_CODE_GIT_BASH_PATH": os.path.join("Git", "bin", "bash.exe")}

#: Each harness the shipped guard covers, with a read and a shell call of its own.
HARNESS_CALLS = {
    "claude": (("Read", {"file_path": "notes.txt"}), ("Bash", {"command": "ls"})),
    "grok": (("read_file", {"path": "notes.txt"}),
             ("run_terminal_command", {"command": "ls"})),
    "pi": (("read", {"path": "notes.txt"}), ("bash", {"command": "ls"})),
}

#: The harnesses whose refusals turns marks (`run_limit_reached`).
MARKED = ("claude", "codex", "opencode", "pi")


@pytest.fixture(autouse=True)
def fresh_counts(monkeypatch, tmp_path):
    rl._reset()
    marks = tmp_path / "run-limit-marks"
    monkeypatch.setattr(rl, "store_dir", lambda harness, env=None: marks / harness)
    monkeypatch.setattr(rl, "_warn_settings", lambda env: (80, ""))
    monkeypatch.setattr(rl, "_clock", lambda: 100.75)
    yield
    rl._reset()


def a_call(env, *, harness="claude", tool="Read", tool_input=None, session_id="s1"):
    return ToolCall(harness=harness, session_id=session_id, agent_id=None, tool=tool,
                    input=tool_input or {}, env=env, turn_started_at=100.0)


def verdicts(the_call, times: int = 3) -> list[object]:
    """`judge`, then `admit` when it let the call through, `times` times."""
    out = []
    for _ in range(times):
        answer = rl.judge(the_call)
        out.append(answer if answer is not None else rl.admit(the_call))
    return out


def test_a_session_with_no_stamp_passes_every_call_and_leaves_no_trace():
    unstamped = a_call({**GIT_BASH, "OTHER": "1"})
    assert verdicts(unstamped, times=5) == [None] * 5
    assert not rl._counts and not rl._warned
    assert rl.run_limit_reached("claude", "s1") is False


def test_a_call_with_no_turn_start_passes_in_a_session_with_no_stamp():
    no_turn = ToolCall(harness="claude", session_id="s1", agent_id=None, tool="Read",
                       env={})
    assert rl.judge(no_turn) is None and rl.admit(no_turn) is None
    assert rl.run_limit_reached("claude", "s1") is False


@pytest.mark.parametrize("value", ["", "   ", "\t\n", "not json", "{}",
                                   '{"s":0,"calls":0}', '{"s":-1,"calls":2}'],
                         ids=["empty", "blank", "whitespace", "not json", "no bounds",
                              "zero bounds", "negative"])
@pytest.mark.parametrize("step", ["judge", "admit"])
def test_a_stamp_that_is_there_and_does_not_read_refuses_and_marks(step, value):
    answer = getattr(rl, step)(a_call({rl.RUN_LIMIT_ENV: value}))
    assert isinstance(answer, Deny) and answer.reason == rl.BAD_STAMP
    assert rl.run_limit_reached("claude", "s1") is True


@pytest.mark.parametrize("step", ["judge", "admit"])
def test_a_valid_stamp_counts_warns_and_refuses_at_its_bound(step):
    stamped = a_call({rl.RUN_LIMIT_ENV: rl.run_limit_stamp(0, 2)})
    if step == "judge":
        assert rl.judge(stamped) is None
        assert not rl._counts, "judge counts nothing"
        return
    first, second = rl.admit(stamped), rl.admit(stamped)
    assert first is None and isinstance(second, Allow)
    refused = rl.judge(stamped)
    assert isinstance(refused, Deny)
    assert refused.reason == "run limit reached (2 calls, 0 s): finish now"


def _runner(harness: str, env: dict[str, str], tmp_path) -> GuardRunner:
    """A runner whose table holds the shipped run-limit guard, put on by `guards.run`."""
    guard = {item.name: item for item in GUARDS}["run-limit"]
    loaded = Loaded(on=(On(Found(rl.GUARD_ID, guard, "module", module="turns"),
                           ("list",)),))
    return GuardRunner(harness, env=env, settings=lambda: ([], 1000),
                       load=lambda _on: loaded, record=lambda *a: None,
                       clear=lambda *a: None, seen_path=tmp_path / "seen.json")


@pytest.mark.parametrize("harness", sorted(HARNESS_CALLS))
def test_the_guard_on_the_list_lets_a_read_and_a_shell_command_through_unstamped(
        harness, tmp_path):
    env = dict(GIT_BASH)
    runner = _runner(harness, env, tmp_path)
    try:
        runner.reload()
        assert rl.STAND_IN not in runner.stand_in
        for tool, given in HARNESS_CALLS[harness]:
            decision = decide(runner.entries, tool, None, given)
            assert rl.GUARD_ID in decision.ask, (harness, tool)
            for _ in range(3):
                answer = runner.ask(a_call(env, harness=harness, tool=tool,
                                           tool_input=given), decision.ask)
                assert answer.deny is None and answer.lines == (), (harness, tool)
    finally:
        runner.close()
    assert not rl._counts
    assert rl.run_limit_reached(harness, "s1") is (False if harness in MARKED else None)


@pytest.mark.parametrize("harness", sorted(HARNESS_CALLS))
def test_a_stamped_session_keeps_its_limit_on_each_harness_with_the_guard(harness,
                                                                         tmp_path):
    env = {**GIT_BASH, rl.RUN_LIMIT_ENV: rl.run_limit_stamp(0, 2)}
    runner = _runner(harness, env, tmp_path)
    try:
        runner.reload()
        (read_tool, read_input), (shell_tool, shell_input) = HARNESS_CALLS[harness]
        read = decide(runner.entries, read_tool, None, read_input)
        shell = decide(runner.entries, shell_tool, None, shell_input)
        first = runner.ask(a_call(env, harness=harness, tool=read_tool,
                                  tool_input=read_input), read.ask)
        second = runner.ask(a_call(env, harness=harness, tool=shell_tool,
                                   tool_input=shell_input), shell.ask)
        third = runner.ask(a_call(env, harness=harness, tool=read_tool,
                                  tool_input=read_input), read.ask)
        assert first.deny is None and second.deny is None
        assert third.deny == "run limit reached (2 calls, 0 s): finish now"
    finally:
        runner.close()
    assert rl.run_limit_reached(harness, "s1") is (True if harness in MARKED else None)


@pytest.mark.parametrize("harness", sorted(HARNESS_CALLS))
def test_an_empty_stamp_with_the_guard_on_the_list_refuses_on_each_harness(harness,
                                                                          tmp_path):
    env = {**GIT_BASH, rl.RUN_LIMIT_ENV: ""}
    runner = _runner(harness, env, tmp_path)
    try:
        runner.reload()
        tool, given = HARNESS_CALLS[harness][0]
        decision = decide(runner.entries, tool, None, given)
        answer = runner.ask(a_call(env, harness=harness, tool=tool, tool_input=given),
                            decision.ask)
        assert answer.deny == rl.BAD_STAMP
    finally:
        runner.close()
