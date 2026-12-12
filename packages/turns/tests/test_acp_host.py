"""The ACP host's endpoint adapter and session lifecycle."""

from __future__ import annotations

import json
import os
import sys
import time
from dataclasses import replace
from pathlib import Path

import pytest

from moxi_turns.acp.host import launch
from moxi_turns.acp.profiles import Sessions
from moxi_turns.acp.profiles import test_profile as make_test_profile
from moxi_turns.harness import CommandRequest

from conftest import write_config


FAKE = Path(__file__).with_name("fake_acp_agent.py")


def launch_test_host(profile=None, *, cwd, env=None, resume=None, instructions=None):
    profile = profile or make_test_profile((sys.executable, str(FAKE)))
    return launch(profile, cwd=cwd, env=env, resume=resume, instructions=instructions)


def test_start_prompt_outcome_and_close_share_the_turns_endpoint(turns_env, tmp_path):
    host, endpoint = launch_test_host(cwd=tmp_path)
    try:
        assert host.protocol_version == 1
        assert host.agent_info["name"] == "moxi-test-acp"
        assert endpoint.session()["pid"] == host.pid
        assert endpoint.session()["session_id"] == host.session_id
        assert endpoint.session()["transport"] == "acp"
        agent = json.loads((endpoint.dir / "agent.json").read_text())
        assert agent["harness"] == "test-acp"
        assert agent["pid"] == host.agent_pid and isinstance(agent["started"], float)
        assert agent["protocol_version"] == 1 and agent["agent_version"] == "1.0"

        delivery = endpoint.deliver("hello", by="test")
        ended = endpoint.wait(delivery.id, "ended", 5)
        assert ended.outcome == "answer"
        assert ended.answer == "answer:hello"
        assert endpoint._last_closed.stop_reason == "end_turn"  # noqa: SLF001 -- seam test
    finally:
        endpoint.stop("the test ended")
        assert endpoint.wait_closed(10)


def test_a_self_started_turn_needs_release_without_an_idle_signal(turns_env, tmp_path):
    profile = make_test_profile((sys.executable, str(FAKE)))
    profile = replace(profile, late_grace_ms=0)
    host, endpoint = launch_test_host(profile, cwd=tmp_path)
    try:
        time.sleep(0.002)
        host._update({"sessionUpdate": "agent_thought_chunk",  # noqa: SLF001 -- seam test
                      "content": {"type": "text", "text": "background"}})
        turn = endpoint.ledger.open
        assert turn is not None
        assert host.release(turn.turn_id)
        assert endpoint.ledger.open is None
        assert not host.release(turn.turn_id)
    finally:
        endpoint.stop("the test ended")
        assert endpoint.wait_closed(10)


def test_cancel_has_its_own_path_and_refuses_an_idle_session(turns_env, tmp_path):
    log = tmp_path / "agent.jsonl"
    env = {**os.environ, "FAKE_ACP_LOG": str(log)}
    host, endpoint = launch_test_host(cwd=tmp_path, env=env)
    try:
        assert host.cancel() == "refused"
        delivery = endpoint.deliver("hold-me")
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if log.exists() and "session/prompt" in log.read_text():
                break
            time.sleep(0.01)
        assert host.cancel() == "sent"
        assert endpoint.wait(delivery.id, "ended", 5).outcome == "aborted"
        frames = [json.loads(line) for line in log.read_text().splitlines()]
        assert any(frame.get("method") == "session/cancel" for frame in frames)
    finally:
        endpoint.stop("the test ended")
        assert endpoint.wait_closed(10)


def test_resume_and_instructions_use_the_session_calls(turns_env, tmp_path):
    log = tmp_path / "agent.jsonl"
    env = {**os.environ, "FAKE_ACP_LOG": str(log)}
    host, endpoint = launch_test_host(cwd=tmp_path, env=env, resume="saved-session",
                                      instructions="keep this short")
    try:
        assert host.session_id == "saved-session"
        frames = [json.loads(line) for line in log.read_text().splitlines()]
        opened = next(frame for frame in frames if frame.get("method") == "session/resume")
        assert opened["params"]["sessionId"] == "saved-session"
        assert "systemPrompt" not in opened["params"]
    finally:
        endpoint.stop("the test ended")
        assert endpoint.wait_closed(10)


def test_stop_reason_outcomes_and_the_stop_hold_stay_in_one_turn(
        turns_env, tmp_path, monkeypatch):
    host, endpoint = launch_test_host(cwd=tmp_path)
    reasons = iter(["continue once", None])
    monkeypatch.setattr(endpoint, "on_stop", lambda _facts: next(reasons))
    try:
        first = endpoint.deliver("hello")
        ended = endpoint.wait(first.id, "ended", 5)
        assert ended.outcome == "answer"
        assert ended.answer == "answer:helloanswer:continue once"

        for text, outcome in (("cancel-me", "aborted"), ("refuse-me", "refusal"),
                              ("limit-me", "error")):
            delivery = endpoint.deliver(text)
            assert endpoint.wait(delivery.id, "ended", 5).outcome == outcome
    finally:
        endpoint.stop("the test ended")
        assert endpoint.wait_closed(10)


def test_a_stop_listener_holds_once_on_a_reask(turns_env, tmp_path, monkeypatch):
    host, endpoint = launch_test_host(cwd=tmp_path)
    seen = []

    def on_stop(facts):
        seen.append(facts.stop_hook_active)
        return None if facts.stop_hook_active else "again"

    monkeypatch.setattr(endpoint, "on_stop", on_stop)
    try:
        delivery = endpoint.deliver("hello")
        ended = endpoint.wait(delivery.id, "ended", 5)
        assert ended.outcome == "answer"
        assert seen == [False, True]
        assert ended.answer == "answer:helloanswer:again"
    finally:
        endpoint.stop("the test ended")
        assert endpoint.wait_closed(10)


def test_child_and_replayed_updates_never_open_or_feed_a_turn(turns_env, tmp_path):
    profile = replace(make_test_profile((sys.executable, str(FAKE))), late_grace_ms=0)
    host, endpoint = launch_test_host(profile, cwd=tmp_path)
    try:
        time.sleep(0.002)
        host._update({"sessionUpdate": "agent_message_chunk",  # noqa: SLF001
                      "content": {"type": "text", "text": "child"}},
                     session_id="child-1")
        assert endpoint.ledger.open is None
        assert [a.id for a in host.agents().entries] == ["child-1"]
        host._update({"sessionUpdate": "subagent_update", "sessionId": "child-2"},  # noqa: SLF001
                     session_id=host.session_id)
        assert {a.id for a in host.agents().entries} == {"child-1", "child-2"}
        host._replaying = True  # noqa: SLF001 -- a load replay in flight
        host._update({"sessionUpdate": "agent_message_chunk",  # noqa: SLF001
                      "content": {"type": "text", "text": "replayed"}},
                     session_id=host.session_id)
        host._replaying = False  # noqa: SLF001
        assert endpoint.ledger.open is None
        host._update({"sessionUpdate": "tool_call", "toolCallId": "call-1"})  # noqa: SLF001
        turn = endpoint.ledger.open
        assert turn is not None and host.release(turn.turn_id)
        host._update({"sessionUpdate": "tool_call", "toolCallId": "call-1"})  # noqa: SLF001
        assert endpoint.ledger.open is None
    finally:
        endpoint.stop("the test ended")
        assert endpoint.wait_closed(10)


def test_load_keeps_the_requested_id_and_drops_its_replay(turns_env, tmp_path):
    profile = replace(make_test_profile((sys.executable, str(FAKE))),
                      sessions=Sessions(resume=False, load=True, close=True),
                      late_grace_ms=0)
    env = {**os.environ, "FAKE_ACP_REPLAY": "1"}
    host, endpoint = launch_test_host(profile, cwd=tmp_path, env=env, resume="saved-2")
    try:
        assert host.session_id == "saved-2"
        assert endpoint.ledger.open is None
        assert host.late_pieces == 0
    finally:
        endpoint.stop("the test ended")
        assert endpoint.wait_closed(10)


def test_sessions_default_from_agent_capabilities(turns_env, tmp_path):
    profile = replace(make_test_profile((sys.executable, str(FAKE))), sessions=Sessions())
    host, endpoint = launch_test_host(profile, cwd=tmp_path, resume="saved-3")
    try:
        assert host.session_id == "saved-3"
    finally:
        endpoint.stop("the test ended")
        assert endpoint.wait_closed(10)


def test_system_prompt_needs_the_agent_capability(turns_env, tmp_path):
    log = tmp_path / "agent.jsonl"
    env = {**os.environ, "FAKE_ACP_LOG": str(log), "FAKE_ACP_NO_PROMPT_CAP": "1"}
    host, endpoint = launch_test_host(cwd=tmp_path, env=env, instructions="keep this short")
    try:
        frames = [json.loads(line) for line in log.read_text().splitlines()]
        opened = next(f for f in frames if f.get("method") == "session/new")
        assert "systemPrompt" not in opened["params"]
        delivery = endpoint.deliver("hello")
        assert endpoint.wait(delivery.id, "ended", 5).outcome == "answer"
    finally:
        endpoint.stop("the test ended")
        assert endpoint.wait_closed(10)


def test_clear_closes_then_opens_a_new_session(turns_env, tmp_path):
    host, endpoint = launch_test_host(cwd=tmp_path)
    old = host.session_id
    try:
        host.command(CommandRequest("c1", "clear"))
        assert host.session_id != old
        assert endpoint.session()["session_id"] == host.session_id
    finally:
        endpoint.stop("the test ended")
        assert endpoint.wait_closed(10)


def test_exit_closes_and_reports_gone(turns_env, tmp_path):
    host, endpoint = launch_test_host(cwd=tmp_path)
    try:
        host.command(CommandRequest("c2", "exit"))
        assert endpoint.is_gone
    finally:
        endpoint.stop("the test ended")
        assert endpoint.wait_closed(10)


def test_v2_and_identity_and_version_refusals(turns_env, tmp_path):
    write_config(turns_env, '[acp]\nv2_harnesses = ["test-acp"]\n')
    with pytest.raises(ValueError, match="ACP v2"):
        launch_test_host(cwd=tmp_path)
    write_config(turns_env, "")
    for bad, match in (("name", "expected moxi-test-acp"), ("version", "selected ACP")):
        env = {**os.environ, "FAKE_ACP_BAD": bad}
        with pytest.raises(Exception, match=match):
            launch_test_host(cwd=tmp_path, env=env)


def test_agent_exit_reports_gone_and_host_end_kills_the_agent(turns_env, tmp_path):
    from moxi import proc

    host, endpoint = launch_test_host(cwd=tmp_path)
    agent = proc.ProcId(host.agent_pid, host.agent_started)
    try:
        delivery = endpoint.deliver("exit-agent")
        endpoint.wait(delivery.id, "ended", 5)
        deadline = time.monotonic() + 5
        while not endpoint.is_gone and time.monotonic() < deadline:
            time.sleep(0.01)
        assert endpoint.is_gone
    finally:
        endpoint.stop("the test ended")
        assert endpoint.wait_closed(10)
    deadline = time.monotonic() + 5
    while proc.alive(agent) and time.monotonic() < deadline:
        time.sleep(0.01)
    assert not proc.alive(agent)


def test_a_profile_that_cannot_self_start_counts_late_agent_work(turns_env, tmp_path):
    profile = replace(make_test_profile((sys.executable, str(FAKE))), self_start=False,
                      late_grace_ms=0)
    host, endpoint = launch_test_host(profile, cwd=tmp_path)
    try:
        host._last_closed_at = time.monotonic() - 1  # noqa: SLF001 -- seam test
        host._update({"sessionUpdate": "tool_call", "toolCallId": "late"})  # noqa: SLF001
        assert host.late_pieces == 1
        assert endpoint.ledger.open is None
    finally:
        endpoint.stop("the test ended")
        assert endpoint.wait_closed(10)
