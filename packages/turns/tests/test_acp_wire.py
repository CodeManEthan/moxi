"""The ACP v1 newline wire."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from moxi_turns.acp import AcpError, Connection


FAKE = Path(__file__).with_name("fake_acp_agent.py")


@pytest.fixture
def agent():
    process = subprocess.Popen(
        [sys.executable, str(FAKE)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
    )
    assert process.stdin is not None and process.stdout is not None
    conn = Connection(process.stdout, process.stdin,
                      handler=lambda method, params: {"method": method, "params": params})
    try:
        yield conn
    finally:
        conn.close()
        process.wait(timeout=5)


def test_requests_notifications_and_agent_requests_share_one_connection(agent):
    initialized = agent.call("initialize", {"protocolVersion": 1}, timeout_s=2)
    assert initialized["protocolVersion"] == 1
    assert initialized["agentInfo"]["name"] == "moxi-test-acp"

    assert agent.call("test/request-client", {"value": 3}, timeout_s=2) == {
        "client_answer": {"method": "test/echo", "params": {"value": 3}}}


def test_a_response_with_a_string_id_is_left_unread(agent):
    assert agent.call("test/emit", {"id": "skills-reload", "result": {"reloaded": 1}},
                      timeout_s=2) == {}
    initialized = agent.call("initialize", {"protocolVersion": 1}, timeout_s=2)
    assert initialized["protocolVersion"] == 1


def test_an_agent_error_is_typed(agent):
    with pytest.raises(AcpError) as caught:
        agent.call("not/a-method", timeout_s=2)
    assert caught.value.code == -32601
    assert caught.value.message == "unknown not/a-method"


def test_a_prompt_may_stay_open_while_cancel_is_sent(agent):
    session = agent.call("session/new", {"cwd": "/work", "mcpServers": []}, timeout_s=2)
    prompt = agent.request("session/prompt", {
        "sessionId": session["sessionId"],
        "prompt": [{"type": "text", "text": "hold-me"}],
    })
    assert not prompt.done()
    agent.notify("session/cancel", {"sessionId": session["sessionId"]})
    assert prompt.result(timeout=2) == {"stopReason": "cancelled"}
