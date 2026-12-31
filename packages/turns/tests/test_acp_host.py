"""The ACP host's endpoint adapter and session lifecycle."""

from __future__ import annotations

import base64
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
from moxi_turns.client import Session, TurnsError
from moxi_turns.endpoint import Endpoint
from moxi_turns.harness import CommandRequest

from conftest import write_config


FAKE = Path(__file__).with_name("fake_acp_agent.py")


def launch_test_host(profile=None, *, cwd, env=None, resume=None, instructions=None):
    profile = profile or make_test_profile((sys.executable, str(FAKE)))
    return launch(profile, cwd=cwd, env=env, resume=resume, instructions=instructions)


def test_the_session_answer_says_neither_window_nor_guards(turns_env, tmp_path):
    host, endpoint = launch_test_host(cwd=tmp_path)
    try:
        answer = endpoint.session()
        assert "window" not in answer and "guards" not in answer
    finally:
        endpoint.stop("the test ended")
        assert endpoint.wait_closed(10)


def test_the_session_answer_names_the_version_the_agent_reported(turns_env, tmp_path):
    host, endpoint = launch_test_host(cwd=tmp_path)
    try:
        assert host.agent_info["version"] == "1.0"
        assert endpoint.session()["agent_version"] == "1.0"
        host.agent_info = {**host.agent_info, "version": ""}
        assert "agent_version" not in endpoint.session()
        host.agent_info = {"name": "moxi-test-acp"}
        assert "agent_version" not in endpoint.session()
    finally:
        endpoint.stop("the test ended")
        assert endpoint.wait_closed(10)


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


def test_resume_keeps_first_prompt_context_and_instructions(
        turns_env, tmp_path, monkeypatch):
    ready = Endpoint.ready

    def with_context(endpoint, source, session_id, **kwargs):
        context = ready(endpoint, source, session_id, **kwargs)
        return "start rules" if source == "resume" else context

    monkeypatch.setattr(Endpoint, "ready", with_context)
    log = tmp_path / "agent.jsonl"
    env = {**os.environ, "FAKE_ACP_LOG": str(log)}
    profile = replace(make_test_profile((sys.executable, str(FAKE))),
                      start_context="first-prompt")
    host, endpoint = launch_test_host(profile, cwd=tmp_path, env=env,
                                      resume="saved-session", instructions="keep this short")
    try:
        assert host.session_id == "saved-session"
        delivery = endpoint.deliver("hello")
        assert endpoint.wait(delivery.id, "ended", 5).outcome == "answer"
        frames = [json.loads(line) for line in log.read_text().splitlines()]
        resumed = next(frame for frame in frames if frame.get("method") == "session/resume")
        assert resumed["params"]["sessionId"] == "saved-session"
        assert "systemPrompt" not in resumed["params"]
        prompted = next(frame for frame in frames if frame.get("method") == "session/prompt")
        assert [part["text"] for part in prompted["params"]["prompt"]] == [
            "hello", "\n\nstart rules\n\nkeep this short"]
    finally:
        endpoint.stop("the test ended")
        assert endpoint.wait_closed(10)


def test_clear_after_resume_sends_start_context_once(turns_env, tmp_path, monkeypatch):
    ready = Endpoint.ready

    def with_context(endpoint, source, session_id, **kwargs):
        context = ready(endpoint, source, session_id, **kwargs)
        return "start rules" if source == "resume" else context

    monkeypatch.setattr(Endpoint, "ready", with_context)
    log = tmp_path / "agent.jsonl"
    env = {**os.environ, "FAKE_ACP_LOG": str(log)}
    host, endpoint = launch_test_host(cwd=tmp_path, env=env, resume="saved-session",
                                      instructions="keep this short")
    try:
        host.command(CommandRequest("c-clear", "clear"))
        delivery = endpoint.deliver("hello")
        assert endpoint.wait(delivery.id, "ended", 5).outcome == "answer"
        frames = [json.loads(line) for line in log.read_text().splitlines()]
        opened = [frame for frame in frames if frame.get("method") == "session/new"][-1]
        assert opened["params"]["systemPrompt"]["content"] == \
            "start rules\n\nkeep this short"
        prompted = [frame for frame in frames if frame.get("method") == "session/prompt"][-1]
        assert [part["text"] for part in prompted["params"]["prompt"]] == ["hello"]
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
    log = tmp_path / "agent.jsonl"
    profile = replace(make_test_profile((sys.executable, str(FAKE))), sessions=Sessions())
    env = {**os.environ, "FAKE_ACP_LOG": str(log)}
    host, endpoint = launch_test_host(profile, cwd=tmp_path, env=env, resume="saved-3")
    try:
        assert host.session_id == "saved-3"
        methods = [json.loads(line).get("method") for line in log.read_text().splitlines()]
        assert "session/resume" in methods
        assert "session/load" not in methods
    finally:
        endpoint.stop("the test ended")
        assert endpoint.wait_closed(10)


def test_system_prompt_falls_back_with_first_prompt_context(
        turns_env, tmp_path, monkeypatch):
    ready = Endpoint.ready

    def with_context(endpoint, source, session_id, **kwargs):
        context = ready(endpoint, source, session_id, **kwargs)
        return "start rules" if source == "startup" else context

    monkeypatch.setattr(Endpoint, "ready", with_context)
    log = tmp_path / "agent.jsonl"
    env = {**os.environ, "FAKE_ACP_LOG": str(log), "FAKE_ACP_NO_PROMPT_CAP": "1"}
    profile = replace(make_test_profile((sys.executable, str(FAKE))),
                      start_context="first-prompt")
    host, endpoint = launch_test_host(profile, cwd=tmp_path, env=env,
                                      instructions="keep this short")
    try:
        frames = [json.loads(line) for line in log.read_text().splitlines()]
        opened = next(f for f in frames if f.get("method") == "session/new")
        assert "systemPrompt" not in opened["params"]
        delivery = endpoint.deliver("hello")
        assert endpoint.wait(delivery.id, "ended", 5).outcome == "answer"
        frames = [json.loads(line) for line in log.read_text().splitlines()]
        prompted = next(frame for frame in frames if frame.get("method") == "session/prompt")
        assert [part["text"] for part in prompted["params"]["prompt"]] == [
            "hello", "\n\nstart rules\n\nkeep this short"]
    finally:
        endpoint.stop("the test ended")
        assert endpoint.wait_closed(10)


def test_clear_closes_opens_and_keeps_ready_context_without_phantom_children(
        turns_env, tmp_path, monkeypatch):
    seen = []
    ready = Endpoint.ready

    def with_context(endpoint, source, session_id, **kwargs):
        seen.append((source, session_id))
        context = ready(endpoint, source, session_id, **kwargs)
        return "start rules" if source == "startup" else context

    monkeypatch.setattr(Endpoint, "ready", with_context)
    log = tmp_path / "agent.jsonl"
    env = {**os.environ, "FAKE_ACP_LOG": str(log), "FAKE_ACP_UPDATE_ON_NEW": "1"}
    host, endpoint = launch_test_host(cwd=tmp_path, env=env)
    call = host._call  # noqa: SLF001 -- hold the command thread behind the reader

    def delayed_new(method, params=None, *, timeout_s=30):
        response = call(method, params, timeout_s=timeout_s)
        if method == "session/new":
            time.sleep(0.05)
        return response

    monkeypatch.setattr(host, "_call", delayed_new)
    old = host.session_id
    try:
        host.command(CommandRequest("c1", "clear"))
        assert host.session_id != old
        assert endpoint.session()["session_id"] == host.session_id
        assert ("clear", host.session_id) in seen
        frames = [json.loads(line) for line in log.read_text().splitlines()]
        closes = [frame for frame in frames if frame.get("method") == "session/close"]
        opened = [frame for frame in frames if frame.get("method") == "session/new"]
        assert closes[0]["params"]["sessionId"] == old
        assert opened[-1]["params"]["systemPrompt"]["content"] == "start rules"
        assert host.agents().busy() == 0
        host._update({"sessionUpdate": "usage_update"},  # noqa: SLF001 -- seam test
                     session_id=old)
        assert host.agents().busy() == 0
    finally:
        endpoint.stop("the test ended")
        assert endpoint.wait_closed(10)


def test_a_completed_child_stays_final_after_late_updates(turns_env, tmp_path):
    host, endpoint = launch_test_host(cwd=tmp_path)
    try:
        host._update({"sessionUpdate": "subagent_update", "sessionId": "child-1",  # noqa: SLF001
                      "status": "running"})
        host._update({"sessionUpdate": "subagent_update", "sessionId": "child-1",  # noqa: SLF001
                      "status": "completed"})
        host._update({"sessionUpdate": "usage_update"},  # noqa: SLF001 -- seam test
                     session_id="child-1")
        child, = host.agents().entries
        assert child.id == "child-1" and child.final and child.state == "done"
        assert host.agents().busy() == 0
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


def test_agent_exit_reports_gone(turns_env, tmp_path):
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


def test_host_end_stops_a_running_agent(turns_env, tmp_path):
    from moxi import proc

    env = {**os.environ, "FAKE_ACP_OUTLIVE_EOF": "1"}
    host, endpoint = launch_test_host(cwd=tmp_path, env=env)
    agent = proc.ProcId(host.agent_pid, host.agent_started)
    assert proc.alive(agent)
    endpoint.stop("the test ended")
    assert endpoint.wait_closed(10)
    deadline = time.monotonic() + 5
    while proc.alive(agent) and time.monotonic() < deadline:
        time.sleep(0.01)
    assert not proc.alive(agent)


def test_clean_stop_removes_the_acp_endpoint_dir(turns_env, tmp_path):
    _host, endpoint = launch_test_host(cwd=tmp_path)
    endpoint_dir = endpoint.dir
    endpoint.stop("the test ended")
    assert endpoint.wait_closed(10)
    assert not endpoint_dir.exists()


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


def test_the_api_gives_the_profile_and_the_command_as_the_host_reads_them(turns_env):
    import moxi_turns
    from moxi_turns.acp import profiles

    profile = make_test_profile(("fake-acp", "--stdio"))
    assert moxi_turns.acp_profile(profile.name) is None
    profiles._PROFILES[profile.name] = profile
    try:
        assert moxi_turns.acp_profile(profile.name) is profile
    finally:
        del profiles._PROFILES[profile.name]
    env = dict(os.environ)
    assert moxi_turns.acp_command(profile, env) == ("fake-acp", "--stdio")
    write_config(turns_env, '[acp.commands]\ntest-acp = ["/opt/acp", "--x"]\n')
    assert moxi_turns.acp_command(profile, env) == ("/opt/acp", "--x")
    write_config(turns_env, '[acp]\nv2_harnesses = ["test-acp"]\n')
    with pytest.raises(ValueError, match="ACP v2"):
        moxi_turns.acp_command(profile, env)
    write_config(turns_env, "")
    with pytest.raises(ValueError, match="empty"):
        moxi_turns.acp_command(replace(profile, command=lambda _s, _e: ()), env)


def test_a_bare_acp_override_resolves_the_platform_command(monkeypatch):
    profile = make_test_profile(("fake-acp", "--stdio"))
    monkeypatch.setattr("moxi_turns.acp.profiles.shutil.which",
                        lambda command, *, path: f"/resolved/{command}")
    settings = {"acp.commands": {profile.name: ["fake-acp", "--x"]}}
    assert profile.argv(settings, {"PATH": "/bin"}) == ("/resolved/fake-acp", "--x")


def test_the_host_gives_its_initialize_detail_for_a_launch_log(turns_env, tmp_path):
    host, endpoint = launch_test_host(cwd=tmp_path)
    try:
        detail = host.acp_initialize
        assert detail["protocolVersion"] == 1
        assert detail["agentInfo"] == {"name": "moxi-test-acp", "version": "1.0"}
        assert detail["capabilities"] == ["loadSession", "sessionCapabilities"]
        assert detail["authMethods"] == [] and detail["signIn"] is None
    finally:
        endpoint.stop("the test ended")
        assert endpoint.wait_closed(10)


# -- a sound file beside the text ---------------------------------------------------------

def _wav(path: Path) -> Path:
    """A short silent WAV file the test makes itself."""
    import wave

    with wave.open(str(path), "wb") as fh:
        fh.setnchannels(1)
        fh.setsampwidth(2)
        fh.setframerate(16000)
        fh.writeframes(b"\0\0" * 160)
    return path


def _hearing_host(tmp_path, log, **more):
    """A host on an agent of a made-up name that says its prompts may hold sound, with no
    check of the name in its profile."""
    profile = replace(make_test_profile((sys.executable, str(FAKE))), server_name=None)
    env = {**os.environ, "FAKE_ACP_LOG": str(log), "FAKE_ACP_AUDIO": "1",
           "FAKE_ACP_NAME": "an-agent-turns-never-heard-of", **more}
    return launch_test_host(profile, cwd=tmp_path, env=env)


def _prompts(log):
    return [frame["params"]["prompt"] for frame in map(json.loads,
                                                        log.read_text().splitlines())
            if frame.get("method") == "session/prompt"]


def test_an_agent_that_says_it_takes_sound_gets_the_files_content_as_audio(turns_env,
                                                                          tmp_path):
    sound = _wav(tmp_path / "said.wav")
    before = sound.read_bytes()
    log = tmp_path / "agent.jsonl"
    host, endpoint = _hearing_host(tmp_path, log)
    try:
        assert host.agent_info["name"] == "an-agent-turns-never-heard-of"
        assert "sound" in endpoint.session()["capabilities"]
        session = Session(endpoint.address, endpoint.session(), endpoint_dir=endpoint.dir)
        assert session.takes_sound()
        delivery = session.deliver("what do you hear?", sound=sound)
        ended = delivery.wait_ended(10)
        assert ended.outcome == "answer"
        assert ended.answer == f"answer:heard:audio/wav:{len(before)} what do you hear?"
        [prompt] = _prompts(log)
        assert prompt[0] == {"type": "text", "text": "what do you hear?"}
        assert prompt[-1] == {"type": "audio", "mimeType": "audio/wav",
                              "data": base64.b64encode(before).decode("ascii")}
        assert sound.read_bytes() == before         # left where it was, as it was
        # The content went to the agent alone: no file of the endpoint holds it.
        data = base64.b64encode(before).decode("ascii")
        for path in endpoint.dir.rglob("*"):
            if path.is_file():
                assert data not in path.read_text(errors="replace"), path
    finally:
        endpoint.stop("the test ended")
        assert endpoint.wait_closed(10)


def test_an_agent_that_says_nothing_of_sound_refuses_it_and_prompts_nothing(turns_env,
                                                                          tmp_path):
    sound = _wav(tmp_path / "said.wav")
    log = tmp_path / "agent.jsonl"
    host, endpoint = launch_test_host(cwd=tmp_path,
                                      env={**os.environ, "FAKE_ACP_LOG": str(log)})
    try:
        assert "sound" not in host.can
        assert "sound" not in endpoint.session()["capabilities"]
        session = Session(endpoint.address, endpoint.session(), endpoint_dir=endpoint.dir)
        assert not session.takes_sound()
        with pytest.raises(TurnsError) as caught:
            session.deliver("what do you hear?", sound=sound)
        assert caught.value.data == {"capability": "sound"}
        delivery = endpoint.deliver("what do you hear?", sound=str(sound))
        assert endpoint.wait(delivery.id, "ended", 5).reason == "no-sound"
        assert _prompts(log) == []
    finally:
        endpoint.stop("the test ended")
        assert endpoint.wait_closed(10)


def test_a_sound_file_gone_when_the_agent_is_prompted_refuses_sound_gone(turns_env,
                                                                         tmp_path):
    sound = _wav(tmp_path / "said.wav")
    log = tmp_path / "agent.jsonl"
    host, endpoint = _hearing_host(tmp_path, log)
    try:
        sound.unlink()
        delivery = endpoint.deliver("what do you hear?", sound=str(sound))
        assert endpoint.wait(delivery.id, "ended", 5).reason == "sound-gone"
        assert _prompts(log) == []
        after = endpoint.deliver("hello")
        assert endpoint.wait(after.id, "ended", 5).answer == "answer:hello"
    finally:
        endpoint.stop("the test ended")
        assert endpoint.wait_closed(10)


@pytest.mark.parametrize("capabilities, takes", [
    ({"promptCapabilities": {"audio": True}}, True),
    ({"promptCapabilities": {"audio": False, "image": True}}, False),
    ({"promptCapabilities": {"audio": "yes"}}, False),
    ({"promptCapabilities": None}, False),
    ({}, False),
    (None, False),
])
def test_only_an_audio_true_in_prompt_capabilities_offers_sound(capabilities, takes):
    from moxi_turns.acp.host import _takes_audio

    assert _takes_audio(capabilities) is takes
