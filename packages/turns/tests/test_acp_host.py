"""The ACP host's endpoint adapter and session lifecycle."""

from __future__ import annotations

import json
import os
import sys
import time
from dataclasses import replace
from pathlib import Path

from moxi_turns.acp.host import launch
from moxi_turns.acp.profiles import test_profile as make_test_profile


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


def test_cancel_has_its_own_path_and_refuses_an_idle_session(turns_env, tmp_path, monkeypatch):
    host, endpoint = launch_test_host(cwd=tmp_path)
    sent = []
    try:
        assert host.cancel() == "refused"
        host._turn_id = "turn"  # noqa: SLF001 -- simulate an open agent-owned request
        monkeypatch.setattr(host, "_notify", lambda method, params: sent.append((method, params)))
        assert host.cancel() == "sent"
        assert sent == [("session/cancel", {"sessionId": host.session_id})]
    finally:
        host._turn_id = None  # noqa: SLF001 -- let cleanup close an idle host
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
        assert opened["params"]["systemPrompt"]["content"] == "keep this short"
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
