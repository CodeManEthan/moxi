"""ACP interactions, policy guards at the interaction point, and unreported work."""

from __future__ import annotations

import sys
import time
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from moxi_turns.acp.hookcmd import form_command
from moxi_turns.acp.host import launch
from moxi_turns.acp.profiles import test_profile as make_test_profile
from moxi_turns.guards import Allow, Found, Guard, Loaded, On
from moxi_turns.guards.run import GuardRunner

FAKE = Path(__file__).with_name("fake_acp_agent.py")


def launch_test_host(profile=None, *, cwd, env=None, **kw):
    profile = profile or make_test_profile((sys.executable, str(FAKE)))
    return launch(profile, cwd=cwd, env=env, **kw)


def wait_open(endpoint, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        rows = endpoint.interactions()
        if rows:
            return rows[0]
        time.sleep(0.01)
    raise AssertionError("no interaction opened")


def test_permission_parks_and_the_first_socket_answer_wins(turns_env, tmp_path):
    host, endpoint = launch_test_host(cwd=tmp_path)
    try:
        assert "interactions" in endpoint.capabilities
        assert "interaction-guards" in endpoint.capabilities
        delivery = endpoint.deliver("ask-permission", by="test")
        record = wait_open(endpoint)
        assert record["kind"] == "permission"
        assert record["options"][1]["kind"] == "allow_always"
        assert endpoint.facts().interactions == 1
        answer = {"option": "always"}
        assert endpoint.answer_interaction(record["interaction"], answer) is True
        assert endpoint.answer_interaction(record["interaction"], answer) is False
        ended = endpoint.wait(delivery.id, "ended", 5)
        assert ended.outcome == "answer"
        assert "allow_always" not in (ended.answer or "")
        assert '"optionId": "always"' in (ended.answer or "")
        assert endpoint.facts().interactions == 0
        closed = endpoint._interactions[record["interaction"]]  # noqa: SLF001
        assert closed["how"] == "answered" and closed["by"] == "socket"
    finally:
        endpoint.stop("the test ended")
        assert endpoint.wait_closed(10)


def test_question_accept_through_the_socket(turns_env, tmp_path):
    host, endpoint = launch_test_host(cwd=tmp_path)
    try:
        delivery = endpoint.deliver("ask-question", by="test")
        record = wait_open(endpoint)
        assert record["kind"] == "question"
        assert record["schema"]["properties"]["colour"]["type"] == "string"
        assert endpoint.answer_interaction(
            record["interaction"],
            {"action": "accept", "content": {"colour": "blue"}}) is True
        ended = endpoint.wait(delivery.id, "ended", 5)
        assert ended.outcome == "answer"
        assert '"colour": "blue"' in (ended.answer or "")
    finally:
        endpoint.stop("the test ended")
        assert endpoint.wait_closed(10)


def test_cancel_answers_every_open_interaction_as_policy(turns_env, tmp_path):
    host, endpoint = launch_test_host(cwd=tmp_path)
    try:
        delivery = endpoint.deliver("ask-permission", by="test")
        record = wait_open(endpoint)
        host.cancel()
        closed = endpoint._interactions[record["interaction"]]  # noqa: SLF001
        assert closed["how"] == "cancelled" and closed["by"] == "policy"
        ended = endpoint.wait(delivery.id, "ended", 5)
        assert '"outcome": "cancelled"' in (ended.answer or "")
    finally:
        endpoint.stop("the test ended")
        assert endpoint.wait_closed(10)


def test_needs_guards_ends_a_launch_that_would_read_interaction_guards(
        turns_env, tmp_path):
    with pytest.raises(ValueError, match="interaction-guards"):
        launch_test_host(cwd=tmp_path, needs_guards=True)


def test_a_deny_guard_picks_reject_once_and_an_allow_picks_allow_once(
        turns_env, tmp_path):
    host, endpoint = launch_test_host(cwd=tmp_path)
    try:
        deny = Found("t.deny", Guard(name="deny", calls={"acp": ("execute",)},
                                     deny="no", step="ask"), "py", path="/g/t.py")
        host.guards = GuardRunner(
            host.name, settings=lambda: ([], 3000), acp_match=True,
            load=lambda on: Loaded(on=(On(deny, ("list",)),)))
        host.guards.reload()
        delivery = endpoint.deliver("ask-permission", by="test")
        ended = endpoint.wait(delivery.id, "ended", 5)
        assert '"optionId": "no"' in (ended.answer or "")

        allow = Found("t.allow", Guard(
            name="allow", calls={"acp": ("execute",)}, judge=":j", step="ask"),
            "py", path="/g/t.py", space=SimpleNamespace(j=lambda call: Allow()))
        host.guards = GuardRunner(
            host.name, settings=lambda: ([], 3000), acp_match=True,
            load=lambda on: Loaded(on=(On(allow, ("list",)),)))
        host.guards.reload()
        delivery = endpoint.deliver("ask-permission", by="test")
        ended = endpoint.wait(delivery.id, "ended", 5)
        assert '"optionId": "once"' in (ended.answer or "")
        assert '"optionId": "always"' not in (ended.answer or "")
    finally:
        endpoint.stop("the test ended")
        assert endpoint.wait_closed(10)


def test_unreported_work_never_keeps_the_session_busy(turns_env, tmp_path):
    profile = replace(make_test_profile((sys.executable, str(FAKE))),
                      agents=("subagent",))
    host, endpoint = launch_test_host(profile, cwd=tmp_path)
    try:
        host._update({  # noqa: SLF001 -- seam test
            "sessionUpdate": "subagent_update", "sessionId": "child-9",
            "status": "running", "title": "background"})
        assert host.agents().busy() == 1
        assert host.live().busy() is False
    finally:
        endpoint.stop("the test ended")
        assert endpoint.wait_closed(10)


def test_patterns_for_prefers_the_harness_entry_only_when_a_name_is_read():
    guard = Guard(name="g", calls={"claude": ("Bash",), "acp": ("execute",)},
                  deny="no")
    assert guard.patterns_for("claude", reads_name=True) == ("Bash",)
    assert guard.patterns_for("claude", reads_name=False) == ("execute",)
    assert guard.patterns_for("copilot", reads_name=True) == ("execute",)


def test_an_allow_at_the_interaction_point_is_a_verdict():
    from moxi_turns.guards import ToolCall

    found = Found("t.allow", Guard(
        name="allow", calls={"acp": ("execute",)}, judge=":j", step="ask"),
        "py", path="/g/t.py", space=SimpleNamespace(j=lambda call: Allow()))
    runner = GuardRunner("copilot", settings=lambda: ([], 3000), acp_match=True,
                         load=lambda on: Loaded(on=(On(found, ("list",)),)))
    runner.reload()
    call = ToolCall(harness="copilot", session_id="s", agent_id=None,
                    tool="execute", input={})
    answer = runner.ask(call, ("t.allow",), step="ask", interaction=True)
    assert answer.allowed is True and answer.deny is None
    plain = runner.ask(call, ("t.allow",), step="ask")
    assert plain.allowed is False


def test_hook_commands_are_formed_for_each_shell():
    words = ["/opt/turns hook", "a b"]
    assert form_command(words, shell="argv") == words
    assert form_command(words, shell="posix") == "'/opt/turns hook' 'a b'"
    assert form_command(["a'b"], shell="powershell") == "'a''b'"
    assert "\\\"" in form_command(['a"b'], shell="cmd") or '"' in form_command(
        ['a"b'], shell="cmd")
