"""ACP interactions, policy guards at the interaction point, and unreported work."""

from __future__ import annotations

import json
import os
import queue
import sys
import threading
import time
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from conftest import write_config
from moxi_turns.acp.hookcmd import form_command
from moxi_turns.acp.host import launch
from moxi_turns.acp.profiles import test_profile as make_test_profile
from moxi_turns.guards import Allow, Found, Guard, Loaded, On
from moxi_turns.guards.run import GuardRunner, entry_for
from moxi_turns.harness import Live
from moxi_turns.results import Agent, Passed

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
    log = tmp_path / "agent.jsonl"
    host, endpoint = launch_test_host(cwd=tmp_path,
                                      env={**os.environ, "FAKE_ACP_LOG": str(log)})
    try:
        delivery = endpoint.deliver("ask-permission", by="test")
        record = wait_open(endpoint)
        assert host.cancel() == "sent"
        closed = endpoint._interactions[record["interaction"]]  # noqa: SLF001
        assert closed["how"] == "cancelled" and closed["by"] == "policy"
        assert endpoint.wait(delivery.id, "ended", 5).outcome == "aborted"
        deadline = time.monotonic() + 5
        frames: list[dict] = []
        while time.monotonic() < deadline:
            frames = [json.loads(line) for line in log.read_text().splitlines()]
            if any(frame.get("id") == "perm-1" for frame in frames):
                break
            time.sleep(0.01)
        order = [frame.get("method") or frame.get("id") for frame in frames]
        assert order.index("session/cancel") < order.index("perm-1")
        reply = next(frame for frame in frames if frame.get("id") == "perm-1")
        assert reply["result"] == {"outcome": {"outcome": "cancelled"}}
    finally:
        endpoint.stop("the test ended")
        assert endpoint.wait_closed(10)


def test_the_first_answer_wins_when_answers_race(turns_env, tmp_path):
    host, endpoint = launch_test_host(cwd=tmp_path)
    try:
        delivery = endpoint.deliver("ask-permission", by="test")
        record = wait_open(endpoint)
        real = host._replies[record["interaction"]]  # noqa: SLF001
        entered: queue.Queue = queue.Queue()
        release: queue.Queue = queue.Queue()
        calls = []

        class Stub:
            request_id = "perm-1"

            def send(self, payload):
                calls.append(payload)
                if len(calls) == 1:
                    entered.put(None)
                    release.get(timeout=5)
                return real.send(payload)

        host._replies[record["interaction"]] = Stub()  # noqa: SLF001
        results: dict[str, bool] = {}

        def answer(key: str, option: str) -> None:
            results[key] = host.answer_interaction(record["interaction"],
                                                  {"option": option})

        first = threading.Thread(target=answer, args=("first", "once"))
        second = threading.Thread(target=answer, args=("second", "no"))
        first.start()
        entered.get(timeout=5)
        second.start()
        time.sleep(0.2)
        release.put(None)
        first.join(5)
        second.join(5)
        assert results == {"first": True, "second": False}
        assert len(calls) == 1
        closed = endpoint._interactions[record["interaction"]]  # noqa: SLF001
        assert closed["how"] == "answered" and closed["by"] == "socket"
        assert "_request" not in closed
        assert endpoint.wait(delivery.id, "ended", 5).outcome == "answer"
    finally:
        endpoint.stop("the test ended")
        assert endpoint.wait_closed(10)


def test_a_withdrawn_permission_closes_withdrawn(turns_env, tmp_path):
    host, endpoint = launch_test_host(cwd=tmp_path)
    try:
        delivery = endpoint.deliver("ask-permission-cancel", by="test")
        assert endpoint.wait(delivery.id, "ended", 5).outcome == "answer"
        assert endpoint.interactions() == []
        closed, = endpoint._interactions.values()  # noqa: SLF001
        assert closed["how"] == "withdrawn"
        assert "_request" not in closed
        assert endpoint.facts().interactions == 0
    finally:
        endpoint.stop("the test ended")
        assert endpoint.wait_closed(10)


def test_a_subagents_permission_carries_its_agent_id(turns_env, tmp_path):
    host, endpoint = launch_test_host(cwd=tmp_path)
    try:
        host._update({  # noqa: SLF001 -- seam test
            "sessionUpdate": "subagent_update", "sessionId": "child-9",
            "status": "running", "title": "background"})
        delivery = endpoint.deliver("ask-permission-child", by="test")
        record = wait_open(endpoint)
        assert record["session_id"] == "child-9"
        assert record["agent_id"] == "child-9"
        assert endpoint.answer_interaction(record["interaction"],
                                           {"option": "once"}) is True
        assert endpoint.wait(delivery.id, "ended", 5).outcome == "answer"
    finally:
        endpoint.stop("the test ended")
        assert endpoint.wait_closed(10)


def test_a_deny_with_a_reject_fallback_selects_the_fallback_option(
        turns_env, tmp_path):
    profile = replace(make_test_profile((sys.executable, str(FAKE))),
                      reject_fallback="cancel")
    host, endpoint = launch_test_host(profile, cwd=tmp_path)
    try:
        deny = Found("t.deny", Guard(name="deny", calls={"acp": ("execute",)},
                                     deny="no", step="ask"), "py", path="/g/t.py")
        host.guards = GuardRunner(
            host.name, settings=lambda: ([], 3000), acp_match=True,
            load=lambda on: Loaded(on=(On(deny, ("list",)),)))
        host.guards.reload()
        delivery = endpoint.deliver("ask-permission-fallback", by="test")
        ended = endpoint.wait(delivery.id, "ended", 5)
        assert '"optionId": "cancel"' in (ended.answer or "")
        assert '"action": "cancel"' not in (ended.answer or "")
    finally:
        endpoint.stop("the test ended")
        assert endpoint.wait_closed(10)


def test_calls_acp_matches_per_call_when_the_reader_reads_no_name(
        turns_env, tmp_path):
    profile = replace(make_test_profile((sys.executable, str(FAKE))),
                      tool_name=lambda call: None)
    host, endpoint = launch_test_host(profile, cwd=tmp_path)
    try:
        deny = Found("t.deny", Guard(
            name="deny", calls={"test-acp": ("named-tool",), "acp": ("execute",)},
            deny="no", step="ask"), "py", path="/g/t.py")
        host.guards = GuardRunner(
            host.name, settings=lambda: ([], 3000), acp_match=True,
            reads_name=True, load=lambda on: Loaded(on=(On(deny, ("list",)),)))
        host.guards.reload()
        delivery = endpoint.deliver("ask-permission", by="test")
        ended = endpoint.wait(delivery.id, "ended", 5)
        assert '"optionId": "no"' in (ended.answer or "")
    finally:
        endpoint.stop("the test ended")
        assert endpoint.wait_closed(10)


def test_an_unreported_shell_does_not_hide_a_running_subagent(
        turns_env, tmp_path):
    assert Live(2, shells=1, unreported=1,
                unreported_shells=1).busy(include_shells=False) is True
    only_shell = Live(1, shells=1, unreported=1, unreported_shells=1)
    assert only_shell.busy() is False
    assert only_shell.busy(include_shells=False) is False
    profile = replace(make_test_profile((sys.executable, str(FAKE))),
                      agents=("shell",))
    host, endpoint = launch_test_host(profile, cwd=tmp_path)
    try:
        host._children = {  # noqa: SLF001 -- seam test
            "s1": Agent("s1", "subagent", "running", final=False),
            "sh1": Agent("sh1", "shell", "running", final=False)}
        live = host.live()
        assert live.unreported == 1 and live.unreported_shells == 1
        assert live.busy(include_shells=False) is True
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


def test_exit_on_a_profile_with_unreported_work_warns_in_its_answer(
        turns_env, tmp_path):
    profile = replace(make_test_profile((sys.executable, str(FAKE))),
                      agents=("subagent",))
    host, endpoint = launch_test_host(profile, cwd=tmp_path)
    write_config(turns_env, '[commands]\nallow = ["exit"]\n')
    result = endpoint.command("exit")
    assert isinstance(result, Passed)
    assert result.warning is not None and "background work may stop" in result.warning
    assert endpoint.is_gone
    assert endpoint.wait_closed(10)


def test_patterns_for_prefers_the_harness_entry_only_when_a_name_is_read():
    guard = Guard(name="g", calls={"claude": ("Bash",), "acp": ("execute",)},
                  deny="no")
    assert guard.patterns_for("claude", reads_name=True) == ("Bash",)
    assert guard.patterns_for("claude", reads_name=False) == ("execute",)
    assert guard.patterns_for("copilot", reads_name=True) == ("execute",)


def found(calls, **more):
    given = {"name": "g", "calls": calls, "deny": "no", **more}
    return On(Found("t.g", Guard(**given), "py", path="/g/t.py"), ("list",))


def entry(calls, **more):
    return entry_for(found(calls, **more), "opencode", 3000, reads_name=True,
                     acp_match=True)


def test_a_guard_with_only_acp_kinds_is_matched_by_kind():
    by_kind = entry({"acp": ("execute",)})
    assert by_kind.covers("bash", None, {}, kind="execute")
    assert not by_kind.covers("execute", None, {}, kind="edit")
    own = entry({"acp": ("execute",), "opencode": ("write",)})
    assert not own.covers("bash", None, {}, kind="execute")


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
    assert form_command(words, shell="powershell") == \
        "& '/opt/turns hook' 'a b'; exit $LASTEXITCODE"
    assert form_command(["a'b"], shell="powershell") == "& 'a''b'; exit $LASTEXITCODE"
    assert "\\\"" in form_command(['a"b'], shell="cmd") or '"' in form_command(
        ['a"b'], shell="cmd")


def test_a_closed_permission_records_the_chosen_options_kind(turns_env, tmp_path):
    host, endpoint = launch_test_host(cwd=tmp_path)
    try:
        delivery = endpoint.deliver("ask-permission", by="test")
        record = wait_open(endpoint)
        assert endpoint.answer_interaction(record["interaction"], {"option": "always"}) is True
        closed = endpoint._interactions[record["interaction"]]  # noqa: SLF001
        assert closed["chosen_kind"] == "allow_always"
        assert endpoint.wait(delivery.id, "ended", 5).outcome == "answer"
    finally:
        endpoint.stop("the test ended")
        assert endpoint.wait_closed(10)


def test_a_guard_with_only_acp_kinds_is_matched_by_kind():
    def entry(calls):
        on = On(Found("t.g", Guard(name="g", calls=calls, deny="no"), "module"), ("list",))
        return entry_for(on, "opencode", 1000, reads_name=True, acp_match=True)

    by_kind = entry({"acp": ("execute",)})
    assert by_kind.covers("bash", None, {}, kind="execute")
    assert not by_kind.covers("execute", None, {}, kind="edit")
    own = entry({"acp": ("execute",), "opencode": ("write",)})
    assert not own.covers("bash", None, {}, kind="execute")


def test_a_permission_option_is_read_by_its_acp_option_id(turns_env, tmp_path):
    _host, endpoint = launch_test_host(cwd=tmp_path)
    try:
        endpoint.deliver("ask-permission", by="test")
        options = wait_open(endpoint)["options"]
        assert [(o["option"], o["kind"]) for o in options] == [
            ("once", "allow_once"), ("always", "allow_always"), ("no", "reject_once")]
        assert not any("optionId" in o for o in options)
    finally:
        endpoint.stop("the test ended")
        assert endpoint.wait_closed(10)
