"""The Pi kind, wrapper and adapter: a named Pi session's comms."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from moxi_comms import kinds
from moxi_comms.adapters import pi_wrapper
from moxi_comms.adapters.pi_adapter import PiAdapter, PiAgent
from moxi_comms.adapters.session import Session


def agent(**overrides):
    base = {"qualified": "worker", "name": "worker", "scope": "global",
            "cwd": "/work", "session_id": "sess-1", "env": {}}
    return PiAgent(**{**base, **overrides})


def test_the_pi_kind_is_a_harness_kind_for_pi():
    got = kinds.built_in().get("pi")
    assert got is not None and got.cache == "harness" and got.harness == "pi"
    assert "pi" in kinds.HARNESSES


def test_pi_argv_names_the_session_and_puts_additions_before_the_passthrough():
    session = Session("sess-1", name="worker", harness="pi")
    session.stated_id = "sess-1"
    additions = SimpleNamespace(argv=["-e", "/turns/moxi-turns.ts"])
    assert pi_wrapper.pi_argv(session, additions, ["--model", "anthropic/haiku"]) == [
        "pi", "--session-id", "sess-1", "-e", "/turns/moxi-turns.ts",
        "--model", "anthropic/haiku"]


def test_pi_argv_keeps_a_resume_s_own_session_word():
    session = Session("sess-1", name="worker", harness="pi")
    session.stated_id = "sess-1"
    argv = pi_wrapper.pi_argv(session, None, ["--session", "old-1"])
    assert "--session-id" not in argv and argv[-2:] == ["--session", "old-1"]


def test_a_session_for_pi_logs_under_pi():
    assert Session("sess-1", harness="pi").log_path().name == "pi-sess-1.log"
    assert Session("sess-1").log_path().name == "claude-sess-1.log"


def test_the_wrapper_refuses_a_launch_with_no_name(capsys):
    assert pi_wrapper.main([]) == 2
    assert "--name" in capsys.readouterr().err


def test_the_wrapper_refuses_no_mcp_with_a_name(capsys):
    assert pi_wrapper.main(["--name", "worker", "--", "--no-mcp"]) == 2
    assert "--no-mcp" in capsys.readouterr().err


def test_the_wrapper_refuses_a_bad_name(capsys):
    assert pi_wrapper.main(["--name", "bad name!"]) == 2
    assert "is not a name" in capsys.readouterr().err


def test_the_adapter_reports_its_pi_session_and_sessions_root():
    adapter = PiAdapter(agent(env={"PI_CODING_AGENT_SESSION_DIR": "/pi-sessions"}),
                        harness_pid=123, claim_socket="/tmp/claim.sock")
    assert adapter.KIND == "pi" and adapter.HARNESS == "pi"
    assert adapter.cache_source() == "/pi-sessions"
    report = adapter.session_report(register=True)
    assert report["session_id"] == "sess-1"
    assert report["cache_source"] == "/pi-sessions"


def test_the_adapter_hands_a_digest_to_turns_by_deliver():
    adapter = PiAdapter(agent(), harness_pid=123, claim_socket="/tmp/claim.sock")
    calls = []

    class FakeDelivery:
        id = "d1"

        def wait_started(self, timeout):
            return SimpleNamespace()

    class FakeSession:
        capabilities = frozenset({"steer"})

        def deliver(self, text, **kwargs):
            calls.append(("deliver", text, kwargs))
            return FakeDelivery()

        def steer(self, text, **kwargs):  # pragma: no cover - not taken here
            raise AssertionError("steer taken for a boundary digest")

    adapter.session = FakeSession()
    adapter.digest_of["7"] = 3
    receipt = adapter.deliver("hello", 7, "worker", 1)
    assert receipt == "3"
    assert calls and calls[0][0] == "deliver" and calls[0][2]["ref"] == "3"


@pytest.mark.parametrize("flag", ["--session", "--fork"])
def test_pi_argv_does_not_add_a_session_id_beside_a_resume_or_fork(flag):
    session = Session("sess-1", name="worker", harness="pi")
    session.stated_id = "sess-1"
    argv = pi_wrapper.pi_argv(session, None, [flag, "old-1"])
    assert "--session-id" not in argv
