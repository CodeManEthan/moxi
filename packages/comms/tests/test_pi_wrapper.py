"""The Pi kind, wrapper and adapter: a named Pi session's comms."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from conftest import StartFails, WrapperHandle, startup_failure_logged

from moxi import exit as moxi_exit
from moxi_comms import kinds
from moxi_comms.adapters import pi_adapter, pi_wrapper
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
                        harness_pid=123, claim_socket="/tmp/claim.sock", resume="sess-1")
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


def test_pi_argv_does_not_add_a_session_id_beside_a_resume():
    session = Session("sess-1", name="worker", harness="pi")
    session.stated_id = "sess-1"
    argv = pi_wrapper.pi_argv(session, None, ["--session", "old-1"])
    assert "--session-id" not in argv


def test_pi_argv_adds_a_session_id_beside_a_fork():
    session = Session("sess-1", name="worker", harness="pi")
    session.stated_id = "sess-1"
    argv = pi_wrapper.pi_argv(session, None, ["--fork", "/parent.jsonl"])
    assert argv == ["pi", "--session-id", "sess-1", "--fork", "/parent.jsonl"]


def test_pi_argv_never_runs_print_mode_so_a_headless_brief_goes_once():
    session = Session("sess-1", name="worker", harness="pi")
    session.stated_id = "sess-1"
    argv = pi_wrapper.pi_argv(session, None, [], headless=True)
    assert "-p" not in argv and "--" not in argv


def test_the_fresh_adapter_reports_startup_not_a_resume():
    adapter = PiAdapter(agent(), harness_pid=123, claim_socket="/tmp/claim.sock")
    report = adapter.session_report(register=True)
    assert report["new_session"] is True and "session_id" not in report
    assert "turned" not in report


def test_the_resumed_adapter_reports_its_session_as_not_new():
    adapter = PiAdapter(agent(), harness_pid=123, claim_socket="/tmp/claim.sock",
                        resume="sess-1")
    report = adapter.session_report(register=True)
    assert report["session_id"] == "sess-1" and report["new_session"] is False
    assert "turned" not in report


def test_adapter_spec_never_puts_the_launch_env_in_argv():
    import json

    secret_agent = agent(env={"MOXI_COMMS_MCP_TOKEN": "minted-secret",
                              "ANTHROPIC_API_KEY": "key-secret"})
    session = Session("sess-1", name="worker", harness="pi")
    session.stated_id = "sess-1"
    spec = pi_wrapper.adapter_spec(secret_agent, session, 42, "123.0")
    text = json.dumps(spec)
    assert "minted-secret" not in text and "key-secret" not in text
    assert "env" not in spec["agent"]
    rebuilt = pi_wrapper.agent_of_spec(spec, {"PI_CODING_AGENT_SESSION_DIR": "/pi-sessions"})
    assert rebuilt.env == {"PI_CODING_AGENT_SESSION_DIR": "/pi-sessions"}
    assert rebuilt.resume is None


def test_resume_of_reads_only_a_resume_word():
    assert pi_wrapper.resume_of(["--session", "old-1"]) == "old-1"
    assert pi_wrapper.resume_of(["--fork", "/parent.jsonl"]) is None
    assert pi_wrapper.resume_of([]) is None


def test_a_headless_brief_is_delivered_once_by_the_adapter():
    from moxi_comms.adapters import headless as headless_mod

    adapter = PiAdapter(agent(), harness_pid=123, claim_socket="/tmp/claim.sock",
                        brief="fix it",
                        exit_rule=headless_mod.parse_exit(["done"], harness="pi"))
    calls = []

    class FakeDelivery:
        id = "d-brief"

        def wait_started(self, timeout):
            return SimpleNamespace()

    class FakeSession:
        capabilities = frozenset()

        def deliver(self, text, **kwargs):
            calls.append((text, kwargs))
            return FakeDelivery()

    adapter._start_headless()
    adapter._deliver_brief(FakeSession())
    assert calls == [("fix it", {"ref": "brief"})]


def test_a_headless_launch_on_windows_is_refused(monkeypatch, capsys):
    monkeypatch.setattr(pi_wrapper, "_is_windows", lambda: True)
    got = pi_wrapper.main(["--name", "worker", "--headless", "--brief", "fix it"])
    assert got == 2
    err = capsys.readouterr().err
    assert "unguarded" in err and "turns" in err


def test_an_adapter_startup_failure_names_pi(caplog):
    from moxi_comms.adapters import word

    cause = RuntimeError("the daemon refused the bind")
    said = []
    adapter = StartFails(cause, harness="pi")
    code = pi_adapter.serve(adapter, WrapperHandle(),
                            say=lambda kind, why="": said.append((kind, why)))
    assert code == moxi_exit.ERROR
    assert said == [(word.FAILED, str(cause))]
    assert startup_failure_logged(caplog, adapter) == [
        f"the Pi adapter for planner@proj-a failed during startup: {cause}"]
