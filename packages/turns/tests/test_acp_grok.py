"""Grok Build's ACP profile: how the host knows it, the turns it begins by itself, what
the guards reach, and the settings files that change its permission mode."""

from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
import time
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from moxi_turns import doctor, pagehandlers
from moxi_turns.acp import grok, profiles
from moxi_turns.acp.grok import PROFILE
from moxi_turns.acp.host import AcpHost, launch
from moxi_turns.endpoint import Endpoint
from moxi_turns.guards import GUARDS, Found, Guard, Loaded, On
from moxi_turns.guards import question as qm
from moxi_turns.guards.run import GuardRunner
from moxi_turns.harness import CommandRequest
from moxi_turns.results import LeftShell, Ran, Refused, Shells

FAKE = Path(__file__).with_name("fake_acp_agent.py")
MARK = "_x.ai/session_notification"


def found(calls, name="g", **more):
    given = {"name": name, "calls": calls, "deny": "no", **more}
    return On(Found(f"t.{name}", Guard(**given), "py", path="/g/t.py"), ("list",))


@pytest.fixture
def hosted(turns_env, tmp_path, monkeypatch):
    """A host on the fake agent under Grok's profile, with the guards given."""
    started = []
    monkeypatch.setattr(grok, "MANAGED", {})

    def start(*, on=(), auth="xai.api_key,grok.com", env=None, **given):
        real = GuardRunner.__init__

        def init(self, harness, **kw):
            real(self, harness, **{**kw, "settings": lambda: ([], 3000),
                                   "load": lambda _on: Loaded(on=tuple(on))})

        monkeypatch.setattr(GuardRunner, "__init__", init)
        profile = replace(PROFILE, command=lambda _s, _e: (sys.executable, str(FAKE)))
        full = {**os.environ, "FAKE_ACP_AUTH_METHODS": auth,
                "GROK_HOME": str(tmp_path / "grok"), **(env or {})}
        for name in PROFILE.key_env:
            if name not in (env or {}):
                full.pop(name, None)
        host, endpoint = launch(profile, cwd=tmp_path, env=full, **given)
        started.append(endpoint)
        return host, endpoint

    yield start
    for endpoint in started:
        endpoint.stop("the test ended")
        assert endpoint.wait_closed(10)


def wait_for(read, timeout_s=5.0):
    deadline = time.monotonic() + timeout_s
    while not (got := read()):
        assert time.monotonic() < deadline, "it never came"
        time.sleep(0.01)
    return got


def emit(host, method, session_id, update):
    host._call("test/emit", {"method": method,  # noqa: SLF001 -- seam test
                             "params": {"sessionId": session_id, "update": update}})


# -- the launch ------------------------------------------------------------------------


def test_the_profile_is_registered_with_its_own_process():
    assert "grok" in profiles.names() and profiles.get("grok") is PROFILE
    assert PROFILE.command({}, {}) == ("grok", "agent", "--no-leader", "stdio")
    assert PROFILE.client_meta == {"x.ai/folderTrust": {"interactive": True}}
    assert PROFILE.session_meta({}) == {"askUserQuestion": True, "x.ai/hooks": grok.HOOKS}
    assert PROFILE.pre_tool_complete and PROFILE.hooks == {
        "after": True, "pre": True, "registered": True}


def test_a_session_updates_nothing_and_takes_its_instructions_as_its_rules(
        hosted, tmp_path):
    log = tmp_path / "agent.jsonl"
    host, endpoint = hosted(instructions="the seat", env={"FAKE_ACP_LOG": str(log)})
    ended = endpoint.wait(endpoint.deliver("hello").id, "ended", 5)
    assert ended.outcome == "answer" and "the seat" not in ended.answer
    frames = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    [new] = [f["params"] for f in frames if f.get("method") == "session/new"]
    assert set(new) == {"_meta", "cwd", "mcpServers"}
    assert new["_meta"] == {"askUserQuestion": True, "x.ai/hooks": grok.HOOKS,
                            "rules": "the seat"}
    ended = endpoint.wait(
        endpoint.deliver("show-env GROK_DISABLE_AUTOUPDATER").id, "ended", 5)
    assert ended.answer == "answer:1"


@pytest.mark.parametrize("auth", [
    "grok.com", "xai.api_key,grok.com", "oidc", "xai.api_key,oidc", "another"])
def test_grok_is_known_whatever_sign_in_it_offers(hosted, auth):
    host, _ = hosted(auth=auth)
    assert host.auth_methods == tuple(auth.split(",")) and host.session_id


@pytest.mark.parametrize("env", [{}, {"FAKE_ACP_AUTH_METHODS": "xai.api_key,grok.com",
                                      "FAKE_ACP_NO_MARKS": "1"}])
def test_another_program_named_grok_is_refused_in_plain_words(hosted, env):
    with pytest.raises(Exception, match="did not answer as Grok Build does") as caught:
        hosted(auth="", env=env)
    assert "acp.commands" in str(caught.value)


def test_a_grok_that_ends_at_its_start_is_said_to_have_ended(turns_env, tmp_path):
    profile = replace(PROFILE, command=lambda _s, _e: (
        sys.executable, "-c", "raise SystemExit(7)"))
    env = {**os.environ, "GROK_HOME": str(tmp_path / "grok")}
    with pytest.raises(Exception, match="ended with status 7 before it answered") as caught:
        launch(profile, cwd=tmp_path, env=env)
    said = str(caught.value)
    assert "this launch's log" in said and "another program may have" not in said


def test_a_signed_out_grok_says_how_to_sign_in(hosted):
    with pytest.raises(ValueError, match="Grok Build is not signed in: run `grok`") as caught:
        hosted(env={"FAKE_ACP_SIGNED_OUT": "1"})
    assert "or set XAI_API_KEY" in str(caught.value)


@pytest.mark.parametrize("name", PROFILE.key_env)
def test_a_key_grok_does_not_take_is_named_and_not_asked_for(hosted, name):
    with pytest.raises(ValueError, match=f"did not accept the API key in {name}") as caught:
        hosted(env={"FAKE_ACP_SIGNED_OUT": "1", name: "made-up"})
    said = str(caught.value)
    assert "made-up" not in said and "not signed in" not in said and "or set" not in said


@pytest.mark.parametrize("method", ["initialize", "session/new"])
def test_an_agent_that_never_answers_is_named_with_the_call(hosted, monkeypatch, method):
    # Only the silent call is cut short: the one before it needs the agent's own start.
    call, start_call = AcpHost._call, AcpHost._start_call  # noqa: SLF001 -- seam test
    monkeypatch.setattr(AcpHost, "_call", lambda self, name, params=None, timeout_s=30:
                        call(self, name, params, timeout_s=0.2 if name == method
                             else timeout_s))
    monkeypatch.setattr(AcpHost, "_start_call", lambda self, name, params, timeout_s:
                        start_call(self, name, params, 0.2 if name == method
                                   else timeout_s))
    with pytest.raises(TimeoutError) as caught:
        hosted(env={"FAKE_ACP_SILENT": method})
    assert str(caught.value) == f"Grok Build did not answer {method} within 0.2 s"


# -- the turns it begins by itself ---------------------------------------------------------


def test_the_idle_mark_ends_only_a_turn_grok_began_under_the_sessions_own_id(hosted):
    host, endpoint = hosted()
    chunk = {"sessionUpdate": "agent_message_chunk",
             "content": {"type": "text", "text": "the build ended"}}
    emit(host, "session/update", host.session_id, chunk)
    turn = wait_for(lambda: endpoint.ledger.open)
    emit(host, MARK, "child-1", {"sessionUpdate": "turn_completed"})
    emit(host, MARK, host.session_id, {"sessionUpdate": "subagent_started"})
    assert endpoint.ledger.open is turn
    emit(host, MARK, host.session_id,
         {"sessionUpdate": "turn_completed", "stop_reason": "end_turn"})
    wait_for(lambda: endpoint.ledger.open is None)
    last = endpoint._last_closed  # noqa: SLF001 -- seam test
    assert (last.outcome, last.answer) == ("answer", "the build ended")


def test_the_mark_before_a_prompts_answer_leaves_that_turn_to_the_answer(hosted):
    host, endpoint = hosted()
    delivery = endpoint.deliver("hold-me")
    wait_for(lambda: endpoint.ledger.open)
    emit(host, MARK, host.session_id, {"sessionUpdate": "turn_completed"})
    assert endpoint.ledger.open is not None
    host.cancel()
    assert endpoint.wait(delivery.id, "ended", 5).outcome == "aborted"


def test_a_subagents_updates_are_reported_as_busy(hosted):
    host, _ = hosted()
    emit(host, "session/update", "child-1", {"sessionUpdate": "tool_call", "toolCallId": "c"})
    assert wait_for(lambda: host.agents().busy()) == 1 and host.live().busy() is True


def test_groks_question_is_an_interaction_and_uses_its_answer_shape(hosted):
    _, endpoint = hosted()
    delivery = endpoint.deliver("ask-grok-question")
    [record] = wait_for(endpoint.interactions)
    assert record["title"] == "Pick?" and record["schema"]["required"] == ["Pick?"]
    assert endpoint.answer_interaction(record["interaction"], {
        "action": "accept", "content": {"Pick?": "A"}})
    ended = endpoint.wait(delivery.id, "ended", 5)
    assert '"answers": {"Pick?": "A"}' in ended.answer
    assert '"outcome": "accepted"' in ended.answer


def test_question_mode_declines_groks_question_locally(hosted):
    _, endpoint = hosted(on=[found({"grok": ("ask_user_question",)}, step="ask")])
    ended = endpoint.wait(endpoint.deliver("ask-grok-question").id, "ended", 5)
    assert '"outcome": "cancelled"' in ended.answer


def page_answer(record, **answer):
    """Answer a request as the Sessions page does, by the session the record names."""
    return pagehandlers._take_answer(SimpleNamespace(body={  # noqa: SLF001 -- the page's route
        "session": record["session_id"], "interaction": record["interaction"], **answer}))


def test_a_subagents_private_question_names_the_host_and_is_answered_from_the_page(hosted):
    host, endpoint = hosted()
    delivery = endpoint.deliver("ask-grok-child-question")
    [record] = wait_for(endpoint.interactions)
    assert record["session_id"] == host.session_id
    assert record["agent_id"] == "child-9"
    assert page_answer(record, action="accept", content='{"Pick?": "B"}') == {"taken": True}
    ended = endpoint.wait(delivery.id, "ended", 5)
    assert '"answers": {"Pick?": "B"}' in ended.answer


def test_a_question_of_a_session_a_clear_replaced_is_not_answered_into_the_new_one(hosted):
    host, endpoint = hosted()
    old = host.session_id
    host.command(CommandRequest("c1", "clear"))
    assert host.session_id != old
    grok.ask_user_question(host, {
        "sessionId": old, "_meta": {"x.ai/requestingSessionId": old}, "toolCallId": "q-old",
        "questions": [{"question": "Pick?"}]})
    [record] = wait_for(endpoint.interactions)
    assert record["session_id"] == old and record["agent_id"] is None
    with pytest.raises(pagehandlers.lb.Refused, match="no longer live"):
        page_answer(record, action="decline")
    assert endpoint.answer_interaction(record["interaction"], {"action": "decline"})


def hook(host, **more):
    params = {"hookCallbackId": "moxi-pre", "hookEventName": "pre_tool_use",
              "sessionId": host.session_id, "cwd": host.cwd,
              "toolName": "run_terminal_command", "toolUseId": "call-1",
              "toolInput": {"command": "cd t && rm -rf *"}, **more}
    answer = host._call("test/request-client", {  # noqa: SLF001 -- wire seam
        "method": "_x.ai/hooks/run", "params": params})
    return answer["client_answer"]


def test_client_hook_denies_a_covered_call_and_answers_when_the_host_is_late(
        hosted, monkeypatch):
    host, _ = hosted(on=[found({"grok": ("run_terminal_command",)})])
    real = host.pre_tool

    def late(frame):
        time.sleep(0.1)
        return real(frame)

    monkeypatch.setattr(host, "pre_tool", late)
    assert hook(host) == {"decision": "deny", "reason": "no"}


def test_an_unjudgeable_covered_hook_call_is_denied_not_answered_with_an_error(
        hosted, monkeypatch):
    host, _ = hosted(on=[found({"grok": ("run_terminal_command",)})])
    monkeypatch.setattr(host, "pre_tool", lambda _frame: (_ for _ in ()).throw(
        RuntimeError("judge broke")))
    answer = hook(host)
    assert answer["decision"] == "deny" and "judge broke" in answer["reason"]


def test_a_hook_call_left_from_before_clear_and_a_subagents_call_are_judged(hosted):
    host, _ = hosted(on=[found({"grok": ("run_terminal_command",)})])
    old = host.session_id
    host.command(CommandRequest("clear", "clear"))
    assert host.session_id != old
    assert hook(host, sessionId=old)["decision"] == "deny"
    assert hook(host, sessionId="child-7")["decision"] == "deny"
    assert hook(host, sessionId=host.session_id,
                _meta={"x.ai/requestingSessionId": "child-8"})["decision"] == "deny"


def after(host, **more):
    return hook(host, hookCallbackId="moxi-post", hookEventName="post_tool_use",
                toolResult="ok", **more)


def test_text_a_guard_adds_to_an_allowed_call_is_given_once_after_the_call(
        hosted, monkeypatch):
    host, _ = hosted()
    monkeypatch.setattr(host, "pre_tool", lambda _frame: {"context": "wrap up soon"})
    monkeypatch.setattr(host, "post_tool", lambda _frame: {})
    assert hook(host) == {}
    assert hook(host, toolUseId="call-2") == {}
    assert after(host) == {"additionalContext": "wrap up soon"}
    assert after(host, toolUseId="call-2") == {}


def test_a_subagents_added_text_waits_for_its_own_call_and_joins_the_listeners(
        hosted, monkeypatch):
    host, _ = hosted()
    monkeypatch.setattr(host, "pre_tool", lambda _frame: {"context": "wrap up soon"})
    monkeypatch.setattr(host, "post_tool", lambda _frame: {"context": "a listener's"})
    assert hook(host, sessionId="child-7") == {}
    assert after(host) == {"additionalContext": "a listener's"}
    assert after(host, sessionId="child-7") == {
        "additionalContext": "wrap up soon\na listener's"}


def test_added_text_outlasts_a_refused_call(hosted, monkeypatch):
    host, _ = hosted()
    monkeypatch.setattr(host, "post_tool", lambda _frame: {})
    monkeypatch.setattr(host, "pre_tool", lambda _frame: {"context": "wrap up soon"})
    assert hook(host) == {}
    monkeypatch.setattr(host, "pre_tool", lambda _frame: {"deny": "no"})
    assert hook(host, toolUseId="call-2") == {"decision": "deny", "reason": "no"}
    assert after(host) == {"additionalContext": "wrap up soon"}


#: turns' own guards by name, as they ship.
SHIPPED = {g.name: g for g in GUARDS}
#: A hook call of the main agent, and of a subagent: in its own session, or in the main
#: one with the child named.
CHILDREN = ({"sessionId": "child-7"}, {"_meta": {"x.ai/requestingSessionId": "child-8"}})


def shipped(name):
    return On(Found(f"turns.{name}", SHIPPED[name], "py", path="/g/turns.py"), ("switch",))


def denied(answer) -> bool:
    return answer.get("decision") == "deny"


@pytest.mark.parametrize("child", [{}, *CHILDREN])
@pytest.mark.parametrize("tool", ["Shell", "run_terminal_command"])
def test_the_shipped_removal_row_refuses_the_cursor_sets_shell_as_the_normal_one(
        hosted, tool, child):
    host, _ = hosted(on=[shipped("removal")])
    rm = {"command": "cd t && rm -rf *", "working_directory": str(host.cwd),
          "description": "d"}
    assert denied(hook(host, toolName=tool, toolInput=rm, **child))
    assert not denied(hook(host, toolName=tool, toolInput={**rm, "command": "ls"}, **child))


@pytest.mark.parametrize("tool", ["Task", "spawn_subagent"])
def test_the_shipped_no_nested_agents_row_refuses_a_subagents_task(hosted, tool):
    host, _ = hosted(on=[shipped("no-nested-agents")])
    spawn = {"description": "d", "prompt": "p", "subagent_type": "generalPurpose"}
    for child in CHILDREN:
        assert denied(hook(host, toolName=tool, toolInput=spawn, **child)), child
    assert not denied(hook(host, toolName=tool, toolInput=spawn))


@pytest.mark.parametrize("tool", ["AskQuestion", "ask_user_question"])
def test_the_shipped_question_mode_row_judges_the_cursor_sets_askquestion(hosted, tool):
    host, _ = hosted(on=[shipped("question-mode")])
    asked = {"title": "t", "questions": [{"id": "q", "prompt": "Pick?", "options": [
        {"id": "a", "label": "A"}, {"id": "b", "label": "B"}]}]}
    answer = hook(host, toolName=tool, toolInput=asked)
    assert answer == {"decision": "deny",
                      "reason": qm.R_NOT_ASKED.replace("AskUserQuestion", tool)}
    for child in CHILDREN:
        assert denied(hook(host, toolName=tool, toolInput=asked, **child)), child
    host._prompts.append(("composer", "any questions?"))  # noqa: SLF001 -- seam test
    assert not denied(hook(host, toolName=tool, toolInput=asked))


def test_live_subagents_and_tasks_merge_with_notifications(hosted):
    def task(name, **more):
        return {"task_id": name, "command": "sleep 9", "description": f"does {name}",
                "completed": False, "exit_code": None, "explicitly_killed": False,
                "is_backgrounded": True, **more}

    env = {
        "FAKE_ACP_SUBAGENTS": json.dumps([{
            "subagentId": "child-list", "childSessionId": "child-list",
            "parentSessionId": "main", "description": "a child"}]),
        "FAKE_ACP_TASKS": json.dumps([
            task("runs"), task("ends", completed=True, exit_code=0),
            task("fails", completed=True, exit_code=3),
            task("killed", completed=True, explicitly_killed=True),
            task("waited-for", is_backgrounded=False)]),
    }
    host, _ = hosted(env=env)
    emit(host, MARK, host.session_id, {"sessionUpdate": "subagent_finished",
                                      "subagent_id": "child-notice", "status": "completed"})
    agents = host.agents()
    assert agents.complete
    assert {a.id: (a.kind, a.state, a.final, a.description, a.parent_id)
            for a in agents.entries} == {
        "child-list": ("subagent", "running", False, "a child", "main"),
        "child-notice": ("subagent", "done", True, None, None),
        "runs": ("shell", "running", False, "does runs", None),
        "ends": ("shell", "done", True, "does ends", None),
        "fails": ("shell", "failed", True, "does fails", None),
        "killed": ("shell", "stopped", True, "does killed", None)}


def test_a_live_list_grok_answers_without_the_list_is_incomplete(hosted):
    host, _ = hosted(env={"FAKE_ACP_TASKS": "null"})
    agents = host.agents()
    assert agents.entries == () and agents.complete is False


def test_a_background_tasks_notice_records_every_command_it_lists(hosted):
    host, _ = hosted()

    def tell(**states):
        emit(host, MARK, host.session_id, {"sessionUpdate": "background_tasks", "tasks": [
            {"task_id": name, "command": "sleep 9", "description": f"does {name}",
             "kind": "bash", "status": status} for name, status in states.items()]})
        return {a.id: (a.kind, a.state, a.final) for a in host.agents().entries}

    assert tell(one="running", two="running") == {
        "one": ("shell", "running", False), "two": ("shell", "running", False)}
    assert host.agents().busy()
    assert tell(one="completed", two="failed") == {
        "one": ("shell", "done", True), "two": ("shell", "failed", True)}
    assert not host.agents().busy()


def test_a_clear_leaves_the_old_sessions_background_work_behind(hosted):
    host, _ = hosted()
    old = host.session_id

    def tell(session_id, name):
        emit(host, MARK, session_id, {"sessionUpdate": "background_tasks", "tasks": [
            {"task_id": name, "description": name, "status": "running"}]})
        return [a.id for a in host.agents().entries]

    assert tell(old, "one") == ["one"]
    host.command(CommandRequest("c1", "clear"))
    assert host.session_id != old and host.agents().entries == ()
    assert tell(old, "late") == []
    assert tell(host.session_id, "two") == ["two"]


def test_a_subagents_later_notices_keep_its_description_and_parent(hosted):
    host, _ = hosted()
    def notice(**update):
        emit(host, MARK, host.session_id, {"subagent_id": "child-1", **update})

    notice(sessionUpdate="subagent_spawned", description="a child", parent_session_id="main")
    emit(host, "session/update", "child-1", {"sessionUpdate": "tool_call", "toolCallId": "c",
                                             "title": "Execute `ls`"})
    notice(sessionUpdate="subagent_progress", parent_session_id="main")
    notice(sessionUpdate="subagent_finished", status="cancelled")
    [entry] = host.agents().entries
    assert (entry.id, entry.state, entry.final, entry.description, entry.parent_id) == (
        "child-1", "stopped", True, "a child", "main")


@pytest.mark.parametrize("command", ["/always-approve", "/hooks-remove", "/yolo"])
def test_interject_steers_groks_commands_as_plain_text(hosted, tmp_path, command):
    log = tmp_path / "agent.jsonl"
    host, endpoint = hosted(env={"FAKE_ACP_LOG": str(log)})
    delivery = endpoint.deliver("hold-me")
    wait_for(lambda: endpoint.ledger.open)
    steered = endpoint.steer(command, by="agent")
    assert endpoint.wait(steered.id, "started", 5).turn_id == endpoint.ledger.open.turn_id
    frames = [json.loads(line) for line in log.read_text().splitlines()]
    [sent] = [f for f in frames if f.get("method") == "_x.ai/interject"]
    assert sent["params"]["text"] == f"Message from agent:\n\n{command}"
    host.cancel()
    assert endpoint.wait(delivery.id, "ended", 5).outcome == "aborted"


# -- permissions and guards ----------------------------------------------------------------


def test_a_request_no_guard_covers_waits_for_the_person(hosted):
    host, endpoint = hosted(on=[found({"claude": ("Bash",)})])
    delivery = endpoint.deliver("ask-permission")
    [record] = wait_for(endpoint.interactions)
    time.sleep(0.05)
    assert record["closed_at"] is None and endpoint.ledger.open is not None
    assert host.answer_interaction(record["interaction"], {"option": "no"})
    assert '"optionId": "no"' in endpoint.wait(delivery.id, "ended", 5).answer


def test_an_ask_step_guard_judges_a_request_by_its_acp_kind(hosted):
    _, endpoint = hosted(on=[found({"acp": ("execute",)}, step="ask")])
    ended = endpoint.wait(endpoint.deliver("ask-permission").id, "ended", 5)
    assert '"optionId": "no"' in ended.answer


def test_client_hooks_replace_the_interaction_only_guard_warning(hosted, capfd):
    host, _ = hosted(on=[found({"grok": ("run_terminal_command",)})])
    assert host.session_id and "miss calls" not in capfd.readouterr().err


def claude_settings(tmp_path, data):
    path = tmp_path / ".claude" / "settings.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


@pytest.mark.parametrize("data", [
    {"permissions": {"allow": ["Write"]}}, {"defaultMode": "acceptEdits"}])
def test_a_setting_that_hides_permission_asks_does_not_hide_client_hooks(
        hosted, tmp_path, data):
    claude_settings(tmp_path, data)
    host, _ = hosted(on=[found({"grok": ("write",)})], off_posture=True)
    assert host.session_id


def test_a_setting_that_hides_only_edits_lets_a_shell_guard_start(hosted, tmp_path):
    claude_settings(tmp_path, {"defaultMode": "acceptEdits"})
    host, _ = hosted(on=[found({"acp": ("execute",)}, step="ask")], off_posture=True)
    assert host.session_id


# -- each session it opens -------------------------------------------------------------------


def test_a_mode_set_since_the_launch_refuses_a_start_and_a_resume(hosted, tmp_path):
    path = claude_settings(tmp_path, {"defaultMode": "acceptEdits"})
    for resume in (None, "kept-1"):
        with pytest.raises(ValueError, match="--off-posture") as caught:
            hosted(resume=resume)
        assert str(path) in str(caught.value)


def test_a_clear_reads_the_files_again_and_keeps_the_session_it_refuses(hosted, tmp_path):
    log = tmp_path / "agent.jsonl"
    host, endpoint = hosted(env={"FAKE_ACP_LOG": str(log)})
    first = host.session_id
    path = claude_settings(tmp_path, {"defaultMode": "acceptEdits"})
    host.command(CommandRequest("c1", "clear"))
    assert host.session_id == first and "session/close" not in log.read_text(encoding="utf-8")
    ended = endpoint.wait(endpoint.deliver("still here").id, "ended", 5)
    assert ended.outcome == "answer"
    path.unlink()
    host.command(CommandRequest("c2", "clear"))
    assert host.session_id != first


def test_a_clear_goes_on_off_posture_with_client_hooks(hosted, tmp_path):
    host, _ = hosted(on=[found({"acp": ("edit",)}, step="ask")], off_posture=True)
    first = host.session_id
    path = claude_settings(tmp_path, {"defaultMode": "dontAsk"})
    host.command(CommandRequest("c1", "clear"))
    second = host.session_id
    assert second != first
    path.write_text('{"permissions": {"allow": ["Edit(src/**)"]}}', encoding="utf-8")
    host.command(CommandRequest("c2", "clear"))
    assert host.session_id != second


# -- the settings files ----------------------------------------------------------------------


@pytest.fixture
def places(tmp_path, monkeypatch):
    """A home, and a repository with a folder two levels down to launch in."""
    monkeypatch.setattr(grok, "MANAGED", {sys.platform: str(tmp_path / "managed.json")})
    monkeypatch.setattr(grok, "SYSTEM_GROK", tmp_path / "etc-grok")
    home, repo = tmp_path / "person", tmp_path / "outer" / "repo"
    cwd = repo / "a" / "b"
    cwd.mkdir(parents=True)
    (repo / ".git").mkdir()
    home.mkdir()
    env = {"HOME": str(home), "USERPROFILE": str(home)}

    def config(text, base_dir=home):
        path = base_dir / ".grok" / "config.toml"
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(text if isinstance(text, bytes) else text.encode())
        return path

    def write(base_dir, data, name="settings.json"):
        path = base_dir / ".claude" / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(data if isinstance(data, str) else json.dumps(data),
                        encoding="utf-8")
        return path

    return SimpleNamespace(home=home, repo=repo, cwd=cwd, env=env, write=write,
                           config=config,
                           check=lambda: grok.off_posture(str(cwd), env))


@pytest.mark.parametrize("where", ["home", "repo", "cwd"])
@pytest.mark.parametrize("name", grok.SETTINGS)
def test_each_file_grok_reads_is_checked_and_named(places, where, name):
    assert places.check() is None
    path = places.write(getattr(places, where),
                        {"permissions": {"defaultMode": "acceptEdits"}}, name)
    assert str(path) in places.check() and "'acceptEdits'" in places.check()


def test_the_managed_file_is_checked(places, tmp_path):
    (tmp_path / "managed.json").write_text('{"defaultMode": "bypassPermissions"}',
                                           encoding="utf-8")
    assert str(tmp_path / "managed.json") in places.check()


@pytest.mark.parametrize("mode", grok.OFF_MODES)
def test_every_mode_that_changes_what_asks_is_off_posture(places, mode):
    places.write(places.cwd, {"defaultMode": mode})
    assert repr(mode) in places.check()


@pytest.mark.parametrize("data", [
    {"permissions": {"defaultMode": "default"}},
    {"permissions": {"defaultMode": "default"}, "defaultMode": "bypassPermissions"},
    {"permissions": {"allow": ["Bash(ls)"]}}, {"defaultMode": 3}, [], "{broken", "",
])
def test_a_file_with_no_other_mode_is_on_posture(places, data):
    places.write(places.cwd, data)
    assert places.check() is None


def test_a_place_grok_does_not_read_is_left_out(places, tmp_path):
    places.write(places.repo.parent, {"defaultMode": "auto"})
    other = tmp_path / "claude"
    other.mkdir()
    places.write(other, {"defaultMode": "auto"})
    places.env["CLAUDE_CONFIG_DIR"] = str(other / ".claude")
    assert places.check() is None
    # Outside a repository only the launch's own folder is read.
    places.write(places.repo, {"defaultMode": "auto"})
    (places.repo / ".git").rmdir()
    assert places.check() is None


@pytest.mark.parametrize("mode", grok.OWN_OFF_MODES)
def test_groks_own_config_is_read_where_grok_finds_it(places, tmp_path, mode):
    text = f'[ui]\npermission_mode = "{mode}"\n'
    path = places.config(text)
    assert str(path) in places.check() and repr(mode) in places.check()
    other = tmp_path / "gh"
    other.mkdir()
    places.env["GROK_HOME"] = str(other)
    assert places.check() is None
    (other / "config.toml").write_bytes(b"\xef\xbb\xbf" + text.encode())
    assert str(other / "config.toml") in places.check()


@pytest.mark.parametrize("text", [
    '[ui]\npermission_mode = "ask"\n', '[ui]\npermission_mode = "Always-Approve"\n',
    'permission_mode = "always-approve"\n', 'ui = 3\n', ""])
def test_a_config_that_leaves_grok_asking_is_on_posture(places, text):
    places.config(text)
    assert places.check() is None


def test_a_projects_config_sets_no_mode(places):
    places.config('[ui]\npermission_mode = "always-approve"\n', places.repo)
    assert places.check() is None


#: Grok reads no system file on Windows.
NO_SYSTEM = pytest.mark.skipif(sys.platform == "win32", reason="Grok has no system files here")


@pytest.mark.parametrize("name,base", [
    ("managed_config.toml", "home"), ("requirements.toml", "home"),
    pytest.param("managed_config.toml", "system", marks=NO_SYSTEM),
    pytest.param("requirements.toml", "system", marks=NO_SYSTEM)])
def test_every_grok_admin_file_that_can_turn_asking_off_is_read(places, name, base):
    grok_dir = places.home / ".grok" if base == "home" else grok.SYSTEM_GROK
    grok_dir.mkdir(parents=True, exist_ok=True)
    path = grok_dir / name
    path.write_text('[ui]\npermission_mode = "always-approve"\n', encoding="utf-8")
    assert str(path) in places.check()


def test_own_permission_mode_overrides_the_managed_default(places):
    grok_dir = places.home / ".grok"
    grok_dir.mkdir(parents=True, exist_ok=True)
    (grok_dir / "managed_config.toml").write_text(
        '[ui]\npermission_mode = "always-approve"\n', encoding="utf-8")
    places.config('[ui]\npermission_mode = "ask"\n')
    assert places.check() is None


@pytest.mark.parametrize("text,word", [
    ('[ui]\napproval_mode = "always-approve"\n', "approval_mode"),
    ('[ui]\nyolo = true\n', "yolo"),
    ('[sandbox]\nprofile = "workspace"\nauto_allow_bash = true\n', "auto_allow_bash")])
def test_each_older_or_sandbox_switch_is_off_posture(places, text, word):
    path = places.config(text)
    assert str(path) in places.check() and word in places.check()


@pytest.mark.parametrize("legacy", [
    'approval_mode = "always-approve"', "yolo = true"])
def test_permission_mode_ask_supersedes_a_legacy_always_switch(places, legacy):
    places.config(f'[ui]\npermission_mode = "ask"\n{legacy}\n')
    assert places.check() is None


@pytest.mark.parametrize("lock", [
    "yolo = false", "disable_bypass_permissions_mode = true"])
def test_a_requirements_lock_keeps_always_approve_from_being_off_posture(places, lock):
    places.config('[ui]\npermission_mode = "always-approve"\n')
    grok_dir = places.home / ".grok"
    (grok_dir / "requirements.toml").write_text(f"[ui]\n{lock}\n", encoding="utf-8")
    assert places.check() is None


@pytest.mark.parametrize("lock", [
    "yolo = false", "disable_bypass_permissions_mode = true"])
@pytest.mark.parametrize("always", [
    'permission_mode = "always-approve"', 'approval_mode = "always-approve"'])
@pytest.mark.parametrize("where, lock_in", [
    ("config.toml", "config.toml"), ("config.toml", "managed_config.toml"),
    ("managed_config.toml", "config.toml"), ("requirements.toml", "config.toml")])
def test_a_lock_outside_the_requirements_does_not_hide_always_approve(
        places, where, lock_in, always, lock):
    grok_dir = places.home / ".grok"
    grok_dir.mkdir(parents=True, exist_ok=True)
    texts = {}
    for name, line in ((where, always), (lock_in, lock)):
        texts[name] = texts.get(name, "[ui]\n") + line + "\n"
    for name, text in texts.items():
        (grok_dir / name).write_text(text, encoding="utf-8")
    assert "always-approve" in places.check() and str(grok_dir / where) in places.check()


def test_a_macos_mdm_lock_keeps_always_approve_from_being_off_posture(places, monkeypatch):
    monkeypatch.setattr(grok, "_mdm_config", lambda: {
        "ui": {"disable_bypass_permissions_mode": True}})
    places.config('[ui]\npermission_mode = "always-approve"\n')
    assert places.check() is None


def test_an_always_approve_lock_does_not_hide_auto_mode(places):
    places.config('[ui]\npermission_mode = "auto"\n')
    grok_dir = places.home / ".grok"
    (grok_dir / "requirements.toml").write_text(
        "[ui]\ndisable_bypass_permissions_mode = true\n", encoding="utf-8")
    assert "permission_mode 'auto'" in places.check()


def test_the_sandbox_env_switch_is_off_posture(places):
    places.env["GROK_SANDBOX"] = "workspace"
    places.env["GROK_SANDBOX_AUTO_ALLOW_BASH"] = "true"
    assert "GROK_SANDBOX_AUTO_ALLOW_BASH" in places.check()


def test_auto_allow_bash_leaves_asking_on_without_a_sandbox(places):
    places.config('[sandbox]\nprofile = "off"\nauto_allow_bash = true\n')
    places.env["GROK_SANDBOX_AUTO_ALLOW_BASH"] = "true"
    assert places.check() is None


@pytest.mark.parametrize("name", ["config.toml", "managed_config.toml", "requirements.toml"])
def test_an_unread_grok_file_is_never_taken_for_asking(places, name):
    grok_dir = places.home / ".grok"
    grok_dir.mkdir(parents=True, exist_ok=True)
    path = grok_dir / name
    path.write_text("[broken", encoding="utf-8")
    assert str(path) in places.check() and "could not be read" in places.check()


def test_macos_mdm_is_read_as_the_highest_requirement(places, monkeypatch):
    monkeypatch.setattr(grok, "_mdm_config", lambda: {"ui": {"yolo": True}})
    assert "macOS MDM ai.x.grok" in places.check()


def test_macos_mdm_reads_groks_base64_requirements_key(monkeypatch):
    payload = base64.b64encode(b'[ui]\npermission_mode = "always-approve"\n').decode()
    exported = grok.plistlib.dumps({grok.MDM_REQUIREMENTS: payload})
    answer = subprocess.CompletedProcess((), 0, stdout=exported)
    monkeypatch.setattr(grok.sys, "platform", "darwin")
    monkeypatch.setattr(grok.subprocess, "run", lambda *_a, **_kw: answer)
    assert grok._mdm_config() == {"ui": {"permission_mode": "always-approve"}}


def test_macos_mdm_refuses_an_unreadable_requirements_payload(monkeypatch):
    exported = grok.plistlib.dumps({grok.MDM_REQUIREMENTS: "not base64"})
    answer = subprocess.CompletedProcess((), 0, stdout=exported)
    monkeypatch.setattr(grok.sys, "platform", "darwin")
    monkeypatch.setattr(grok.subprocess, "run", lambda *_a, **_kw: answer)
    assert grok._mdm_config() is None


def test_posture_names_the_layer_that_supplied_the_effective_switch(places):
    grok_dir = places.home / ".grok"
    grok_dir.mkdir(parents=True, exist_ok=True)
    managed = grok_dir / "managed_config.toml"
    managed.write_text('[ui]\nyolo = true\n', encoding="utf-8")
    own = places.config('[models]\ndefault = "another"\n')
    said = places.check()
    assert str(managed) in said and not said.startswith(f"{own} sets yolo")


def test_a_config_that_does_not_read_is_never_taken_for_asking(places):
    # Grok's own reader takes an inline table over two lines.
    path = places.config('[ui]\npermission_mode = "always-approve"\n[x]\ny = { a = 1,\n b = 2, }\n')
    said = places.check()
    assert str(path) in said and "could not be read" in said


# -- the doctor ------------------------------------------------------------------------------


@pytest.fixture
def rows(monkeypatch):
    def read(on=(), run=None, command="/x/grok"):
        from moxi import proc

        from moxi_turns import guards

        seen = []

        def fake(argv, **kw):
            seen.append((tuple(argv), kw))
            return SimpleNamespace(returncode=0, stdout=b"grok 1.0.116\n", stderr=b"")

        monkeypatch.setattr(profiles, "_load", lambda: None)
        monkeypatch.setattr(profiles, "_PROFILES", {"grok": PROFILE})
        monkeypatch.setattr(doctor, "_found_command", lambda _word: command)
        monkeypatch.setattr(proc, "run", run or fake)
        monkeypatch.setattr(guards, "load", lambda **_kw: Loaded(on=tuple(on)))
        return {r.name: r for r in doctor._acp_rows({}, [])}, seen  # noqa: SLF001

    return read


def test_the_doctor_names_the_version_the_guards_and_the_terms(rows):
    got, seen = rows(on=[found({"claude": ("Bash",)})])
    assert got["ACP grok"].state == "ok" and "tested 1.0.116" in got["ACP grok"].detail
    [(argv, kw)] = seen
    assert argv == ("/x/grok", "--version") and kw["end_tree"] is True
    assert kw["env"]["GROK_DISABLE_AUTOUPDATER"] == "1"
    guard = got["ACP grok guards"]
    assert guard.state == "ok" and "client hooks judge every tool call" in guard.detail
    assert "leaves unanswered for 30 s" in guard.detail
    assert "terms" in got["ACP grok terms"].detail and "ACP grok sandbox" in got


def test_the_doctor_says_client_hooks_cover_calls_even_when_permission_asks_are_hidden(
        rows, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GROK_HOME", str(tmp_path / "grok"))
    on = [found({"acp": ("execute",)})]
    got, _ = rows(on=on)
    assert got["ACP grok guards"].state == "ok"
    claude_settings(tmp_path, {"permissions": {"allow": ["Bash(git *)"]}})
    got, _ = rows(on=on)
    assert got["ACP grok guards"].state == "ok"


def test_the_doctor_says_plainly_that_the_version_command_hung(rows):
    def slow(argv, **_kw):
        raise subprocess.TimeoutExpired(argv, 5)

    got, _ = rows(run=slow)
    detail = got["ACP grok"].detail
    assert "did not end within 5 s" in detail and "TimeoutExpired" not in detail


def test_a_machine_without_grok_gets_one_off_row_of_its_own(rows):
    got, _ = rows(command=None)
    assert got["ACP grok"].state == "off"
    assert got["ACP grok guards"].state == "off"
    assert not {"ACP grok terms", "ACP grok sandbox"} & set(got)


# -- Grok's own fields: the client, the rules and the modes ----------------------------------


def frames_of(log):
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]


def sent(log, method):
    return [f["params"] for f in frames_of(log) if f.get("method") == method]


def answers_to(log, request_id):
    return [f for f in frames_of(log) if f.get("id") == request_id and "method" not in f]


def test_initialize_names_the_client_at_its_top_and_offers_to_ask_for_trust(hosted, tmp_path):
    log = tmp_path / "agent.jsonl"
    hosted(env={"FAKE_ACP_LOG": str(log)})
    [params] = sent(log, "initialize")
    assert params["_meta"] == {"clientIdentifier": "moxi"}
    assert params["clientCapabilities"]["_meta"] == {"x.ai/folderTrust": {"interactive": True}}


def test_another_profile_keeps_its_initialize_and_offers_no_shell_stop(turns_env, tmp_path):
    log = tmp_path / "agent.jsonl"
    env = {**os.environ, "FAKE_ACP_LOG": str(log)}
    _, endpoint = launch(profiles.test_profile((sys.executable, str(FAKE))), cwd=tmp_path,
                         env=env)
    try:
        [params] = sent(log, "initialize")
        assert "_meta" not in params and "_meta" not in params["clientCapabilities"]
        assert "stop-shells" not in endpoint.capabilities
    finally:
        endpoint.stop("the test ended")
        assert endpoint.wait_closed(10)


def test_stop_shells_is_offered_for_grok_and_for_no_other_shipped_profile(hosted):
    _, endpoint = hosted()
    assert "stop-shells" in endpoint.capabilities
    assert [name for name in profiles.names()
            if profiles.get(name).stop_shell is not None] == ["grok"]


@pytest.fixture
def start_context(monkeypatch):
    """The listeners' start context for every session a host opens."""
    real = Endpoint.ready

    def ready(self, source, session_id, **kw):
        real(self, source, session_id, **kw)
        return "the start"

    monkeypatch.setattr(Endpoint, "ready", ready)


def test_a_new_session_and_a_clears_take_the_start_context_and_instructions_as_rules(
        hosted, tmp_path, start_context):
    log = tmp_path / "agent.jsonl"
    host, endpoint = hosted(instructions="the seat", env={"FAKE_ACP_LOG": str(log)})
    ended = endpoint.wait(endpoint.deliver("hello").id, "ended", 5)
    assert ended.answer == "answer:hello"
    host.command(CommandRequest("c1", "clear"))
    assert [new["_meta"]["rules"] for new in sent(log, "session/new")] == [
        "the start\n\nthe seat", "the start\n\nthe seat"]
    [prompt] = sent(log, "session/prompt")
    assert "".join(part["text"] for part in prompt["prompt"]) == "hello"


def test_a_resume_sends_no_rules_and_puts_them_on_the_first_prompt(
        hosted, tmp_path, start_context):
    log = tmp_path / "agent.jsonl"
    _, endpoint = hosted(resume="kept-1", instructions="the seat",
                         env={"FAKE_ACP_LOG": str(log)})
    ended = endpoint.wait(endpoint.deliver("hello").id, "ended", 5)
    [resumed] = sent(log, "session/resume")
    assert "rules" not in resumed["_meta"]
    assert "the start" in ended.answer and "the seat" in ended.answer


def test_a_session_with_neither_sends_no_rules(hosted, tmp_path):
    log = tmp_path / "agent.jsonl"
    hosted(env={"FAKE_ACP_LOG": str(log)})
    [new] = sent(log, "session/new")
    assert "rules" not in new["_meta"]


def mode_fields(params):
    meta = params.get("_meta") or {}
    return {name: meta[name] for name in ("autoMode", "yoloMode") if name in meta}


@pytest.mark.parametrize("mode, field", [("bypassPermissions", "yoloMode"),
                                         ("auto", "autoMode")])
def test_each_mode_sets_its_field_on_every_session_it_opens(hosted, tmp_path, mode, field):
    log = tmp_path / "agent.jsonl"
    host, _ = hosted(mode=mode, env={"FAKE_ACP_LOG": str(log)}, off_posture=True)
    host.command(CommandRequest("c1", "clear"))
    hosted(mode=mode, resume="kept-1", env={"FAKE_ACP_LOG": str(log)}, off_posture=True)
    opened = [*sent(log, "session/new"), *sent(log, "session/resume")]
    assert len(opened) == 3
    assert [mode_fields(params) for params in opened] == [{field: True}] * 3


def test_the_default_mode_sends_neither_field_and_none_is_ever_sent_false(hosted, tmp_path):
    log = tmp_path / "agent.jsonl"
    host, _ = hosted(mode="default", env={"FAKE_ACP_LOG": str(log)})
    host.command(CommandRequest("c1", "clear"))
    assert [mode_fields(params) for params in sent(log, "session/new")] == [{}, {}]
    assert '"autoMode": false' not in log.read_text(encoding="utf-8")
    assert '"yoloMode": false' not in log.read_text(encoding="utf-8")


def test_no_mode_is_set_by_an_option_or_read_back(hosted, tmp_path):
    log = tmp_path / "agent.jsonl"
    host, _ = hosted(mode="auto", off_posture=True,
                     env={"FAKE_ACP_LOG": str(log), "FAKE_ACP_OPTIONS": "legacy"})
    assert host.mode == "auto" and host.posture() == {}
    assert not sent(log, "session/set_mode") and not sent(log, "session/set_config_option")
    record = json.loads((host.endpoint.dir / "agent.json").read_text(encoding="utf-8"))
    assert "posture" not in record and "mode" not in record


@pytest.mark.parametrize("mode", ["default", "auto", "bypassPermissions"])
def test_the_hooks_are_registered_and_deny_a_covered_call_in_every_mode(hosted, tmp_path,
                                                                        mode):
    log = tmp_path / "agent.jsonl"
    host, _ = hosted(mode=mode, off_posture=True, env={"FAKE_ACP_LOG": str(log)},
                     on=[found({"grok": ("run_terminal_command",)})])
    [new] = sent(log, "session/new")
    assert new["_meta"]["x.ai/hooks"] == grok.HOOKS
    assert hook(host) == {"decision": "deny", "reason": "no"}


@pytest.mark.parametrize("mode", ["auto", "bypassPermissions"])
def test_needs_guards_in_a_mode_where_nothing_asks_is_refused_before_a_session_opens(
        hosted, tmp_path, mode):
    log = tmp_path / "agent.jsonl"
    with pytest.raises(ValueError, match="attached without a tool call") as caught:
        hosted(mode=mode, needs_guards=True, off_posture=True, env={"FAKE_ACP_LOG": str(log)},
               on=[found({"grok": ("run_terminal_command",)})])
    assert "--needs-guards" in str(caught.value) and mode in str(caught.value)
    assert not log.exists() or not sent(log, "session/new")


@pytest.mark.parametrize("mode", [None, "default"])
def test_needs_guards_in_an_asking_mode_starts(hosted, mode):
    _, endpoint = hosted(mode=mode, needs_guards=True,
                         on=[found({"grok": ("run_terminal_command",)})])
    assert "guards" in endpoint.capabilities


# -- an MCP server's question and the plan -------------------------------------------------


def test_an_mcp_servers_question_carries_its_title_schema_and_server(hosted):
    _, endpoint = hosted()
    delivery = endpoint.deliver("ask-mcp")
    [record] = wait_for(endpoint.interactions)
    assert record["kind"] == "question" and record["title"] == "Which ticket?"
    assert record["schema"] == {"type": "object", "properties": {"ticket": {"type": "string"}}}
    assert record["detail"]["serverName"] == "tickets"
    assert "tickets" in pagehandlers._interaction_row(record)["detail"]["title"]  # noqa: SLF001
    assert endpoint.answer_interaction(record["interaction"], {
        "action": "accept", "content": {"ticket": "T-1"}})
    ended = endpoint.wait(delivery.id, "ended", 5)
    assert ended.answer == "interaction:" + json.dumps(
        {"content": {"ticket": "T-1"}, "outcome": "accept"}, sort_keys=True)


@pytest.mark.parametrize("action", ["decline", "cancel"])
def test_an_mcp_question_declined_or_cancelled_goes_as_it_is(hosted, action):
    _, endpoint = hosted()
    delivery = endpoint.deliver("ask-mcp")
    [record] = wait_for(endpoint.interactions)
    assert endpoint.answer_interaction(record["interaction"], {"action": action})
    ended = endpoint.wait(delivery.id, "ended", 5)
    assert ended.answer == "interaction:" + json.dumps({"outcome": action})


def test_an_mcp_question_in_another_mode_is_refused_as_the_standard_one_is(hosted, tmp_path):
    log = tmp_path / "agent.jsonl"
    _, endpoint = hosted(env={"FAKE_ACP_LOG": str(log)})
    ended = endpoint.wait(endpoint.deliver("ask-mcp-url").id, "ended", 5)
    assert ended.answer == "interaction:null" and endpoint.interactions() == []
    [answer] = answers_to(log, "grok-q")
    assert answer["error"]["code"] == -32601


@pytest.mark.parametrize("text", ["ask-mcp", "ask-plan"])
@pytest.mark.parametrize("calls", [{"grok": ("ask_user_question",)},
                                   {"acp": ("ask_user_question",)}])
def test_question_mode_judges_an_mcp_question_and_a_plan(hosted, text, calls):
    _, endpoint = hosted(on=[found(calls, step="ask")])
    ended = endpoint.wait(endpoint.deliver(text).id, "ended", 5)
    want = {"outcome": "decline"} if text == "ask-mcp" else {"outcome": "cancelled"}
    assert ended.answer == "interaction:" + json.dumps(want)


@pytest.mark.parametrize("text, call_id", [("ask-mcp", "mcp-elicit-1"), ("ask-plan", "plan-1")])
def test_grok_resolving_an_mcp_question_or_a_plan_withdraws_it(hosted, text, call_id):
    host, endpoint = hosted()
    delivery = endpoint.deliver(text)
    [record] = wait_for(endpoint.interactions)
    emit(host, MARK, host.session_id,
         {"sessionUpdate": "interaction_resolved", "tool_call_id": call_id})
    wait_for(lambda: endpoint.interactions() == [])
    closed = host._interactions[record["interaction"]]  # noqa: SLF001 -- seam test
    assert closed["how"] == "withdrawn"
    host.cancel()
    assert endpoint.wait(delivery.id, "ended", 5).outcome == "aborted"


@pytest.mark.parametrize("text", ["ask-mcp-child", "ask-plan-child"])
def test_a_subagents_mcp_question_or_plan_names_the_host_and_the_child(hosted, text):
    host, endpoint = hosted()
    delivery = endpoint.deliver(text)
    [record] = wait_for(endpoint.interactions)
    assert record["session_id"] == host.session_id
    assert record["agent_id"] == "child-9"
    assert endpoint.answer_interaction(record["interaction"], {"action": "cancel"})
    endpoint.wait(delivery.id, "ended", 5)


@pytest.mark.parametrize("content, want", [
    ({"choice": "Approve the plan"}, {"outcome": "approved"}),
    ({"choice": "Approve the plan", "feedback": "shorter"}, {"outcome": "approved"}),
    ({"choice": "Keep planning"}, {"outcome": "cancelled"}),
    ({"choice": "Keep planning", "feedback": "shorter"},
     {"feedback": "shorter", "outcome": "cancelled"}),
    ({"choice": "Drop the plan"}, {"outcome": "abandoned"}),
    ({"choice": "Drop the plan", "feedback": "shorter"}, {"outcome": "abandoned"}),
    ({}, {"outcome": "cancelled"}),
    ({"feedback": "shorter"}, {"outcome": "cancelled"}),
])
def test_each_choice_on_the_plan_answers_its_outcome(hosted, content, want):
    _, endpoint = hosted()
    delivery = endpoint.deliver("ask-plan")
    [record] = wait_for(endpoint.interactions)
    assert endpoint.answer_interaction(record["interaction"],
                                       {"action": "accept", "content": content})
    ended = endpoint.wait(delivery.id, "ended", 5)
    assert ended.answer == "interaction:" + json.dumps(want, sort_keys=True)


@pytest.mark.parametrize("action", ["decline", "cancel"])
def test_a_plan_declined_or_cancelled_keeps_planning(hosted, action):
    _, endpoint = hosted()
    delivery = endpoint.deliver("ask-plan")
    [record] = wait_for(endpoint.interactions)
    assert endpoint.answer_interaction(record["interaction"], {"action": action})
    ended = endpoint.wait(delivery.id, "ended", 5)
    assert ended.answer == "interaction:" + json.dumps({"outcome": "cancelled"})


def test_the_plan_is_one_question_whose_text_the_page_shows(hosted):
    _, endpoint = hosted()
    delivery = endpoint.deliver("ask-plan")
    [record] = wait_for(endpoint.interactions)
    row = pagehandlers._interaction_row(record)  # noqa: SLF001 -- what the page draws
    assert "1. read\\n2. write" in row["detail"]["rawInput"]
    fields = record["schema"]["properties"]
    assert fields["choice"]["enum"] == list(grok.PLAN_CHOICES)
    assert fields["feedback"]["type"] == "string" and "required" not in record["schema"]
    assert endpoint.answer_interaction(record["interaction"], {"action": "cancel"})
    endpoint.wait(delivery.id, "ended", 5)


def test_a_plan_grok_gave_no_text_for_says_so(hosted):
    _, endpoint = hosted()
    delivery = endpoint.deliver("ask-plan-null")
    [record] = wait_for(endpoint.interactions)
    assert "gave no plan" in record["title"]
    assert "gave no plan" in pagehandlers._interaction_row(record)["detail"]["rawInput"]  # noqa: SLF001
    assert endpoint.answer_interaction(record["interaction"], {
        "action": "accept", "content": {"choice": "Approve the plan"}})
    ended = endpoint.wait(delivery.id, "ended", 5)
    assert ended.answer == "interaction:" + json.dumps({"outcome": "approved"})


# -- folder trust ------------------------------------------------------------------------------


def trusting(hosted, tmp_path, *, when="after", **given):
    log = tmp_path / "agent.jsonl"
    host, endpoint = hosted(env={"FAKE_ACP_LOG": str(log), "FAKE_ACP_TRUST": when,
                                 **given.pop("env", {})}, **given)
    [record] = wait_for(endpoint.interactions)
    return host, endpoint, record, log


def trust_answer(log, request_id="trust-1"):
    [answer] = wait_for(lambda: answers_to(log, request_id))
    return answer["result"]


def test_the_trust_question_names_the_place_and_what_trusting_it_allows(hosted, tmp_path):
    host, _, record, _ = trusting(hosted, tmp_path)
    assert record["kind"] == "question" and str(tmp_path) in record["title"]
    assert "MCP servers and hooks run" in record["title"] and "mcp" in record["title"]
    assert record["agent_id"] is None
    assert record["schema"]["properties"]["choice"]["enum"] == list(grok.TRUST_CHOICES)
    assert "required" not in record["schema"]


def test_the_trusting_choice_answers_trust(hosted, tmp_path):
    _, endpoint, record, log = trusting(hosted, tmp_path)
    assert endpoint.answer_interaction(record["interaction"], {
        "action": "accept", "content": {"choice": grok.TRUST_CHOICES[0]}})
    assert trust_answer(log) == {"outcome": "trust"}


@pytest.mark.parametrize("answer", [
    {"action": "accept", "content": {"choice": grok.TRUST_CHOICES[1]}},
    {"action": "accept", "content": {}}, {"action": "decline"}, {"action": "cancel"}])
def test_any_other_answer_leaves_it_untrusted(hosted, tmp_path, answer):
    _, endpoint, record, log = trusting(hosted, tmp_path)
    assert endpoint.answer_interaction(record["interaction"], answer)
    assert trust_answer(log) == {"outcome": "reject"}


def test_the_trust_question_waits_whatever_guards_and_question_mode_are_on(hosted, tmp_path):
    on = [found({"grok": ("ask_user_question",)}, step="ask"),
          found({"acp": ("ask_user_question", "execute")}, name="h", step="ask")]
    _, endpoint, record, log = trusting(hosted, tmp_path, on=on)
    time.sleep(0.2)
    assert [r["interaction"] for r in endpoint.interactions()] == [record["interaction"]]
    assert answers_to(log, "trust-1") == []


def test_a_prompt_runs_while_the_trust_question_waits_and_it_is_answered_later(hosted,
                                                                             tmp_path):
    _, endpoint, record, log = trusting(hosted, tmp_path)
    assert endpoint.wait(endpoint.deliver("hello").id, "ended", 5).answer == "answer:hello"
    assert answers_to(log, "trust-1") == []
    assert endpoint.answer_interaction(record["interaction"], {
        "action": "accept", "content": {"choice": grok.TRUST_CHOICES[0]}})
    assert trust_answer(log) == {"outcome": "trust"}


def test_a_trust_request_before_the_sessions_answer_is_the_main_sessions(hosted, tmp_path):
    host, endpoint, record, log = trusting(hosted, tmp_path, when="before")
    assert record["agent_id"] is None
    assert endpoint.wait(endpoint.deliver("hello").id, "ended", 5).outcome == "answer"


def test_the_trust_question_open_at_a_clear_is_closed_as_a_cancel_closes_it(hosted, tmp_path):
    host, endpoint, record, log = trusting(hosted, tmp_path)
    host.command(CommandRequest("c1", "clear"))
    assert trust_answer(log) == {"outcome": "reject"}
    closed = host._interactions[record["interaction"]]  # noqa: SLF001 -- seam test
    assert (closed["how"], closed["by"]) == ("cancelled", "policy")
    # The new session's own question stays open.
    [again] = wait_for(endpoint.interactions)
    assert again["interaction"] != record["interaction"]


def test_the_trust_question_open_at_an_exit_is_closed_as_a_cancel_closes_it(hosted, tmp_path):
    host, _, record, log = trusting(hosted, tmp_path)
    host.command(CommandRequest("e1", "exit"))
    assert trust_answer(log) == {"outcome": "reject"}
    assert host._interactions[record["interaction"]]["how"] == "cancelled"  # noqa: SLF001


# -- a clear that stops background tasks -----------------------------------------------------


def listed_task(name, **more):
    return {"task_id": name, "command": "sleep 9", "description": f"does {name}",
            "completed": False, "exit_code": None, "explicitly_killed": False,
            "is_backgrounded": True, **more}


TWO_TASKS = json.dumps([listed_task("runs"), listed_task("ends", completed=True, exit_code=0)])


def stopping_clear(host, endpoint, monkeypatch, *, took=True):
    """`clear` with `stop_shells` handed to the host as the endpoint hands it: what it
    reported and how it settled."""
    ran, settled = [], []
    monkeypatch.setattr(endpoint, "command_took_effect", lambda _id: took)
    monkeypatch.setattr(endpoint, "command_ran", lambda _id, **kw: ran.append(kw))
    monkeypatch.setattr(endpoint, "command_settled", lambda _id, result: settled.append(result))
    host.command(CommandRequest("c1", "clear", stop_shells=True))
    return ran, settled


def test_a_clear_stopping_shells_opens_the_new_session_kills_then_closes_the_old(hosted,
                                                                                tmp_path):
    log = tmp_path / "agent.jsonl"
    host, endpoint = hosted(env={"FAKE_ACP_LOG": str(log), "FAKE_ACP_TASKS": TWO_TASKS,
                                 "MOXI_TURNS_COMMANDS": "clear"})
    old = host.session_id
    got = endpoint.command("clear", stop_shells=True)
    assert got == Ran(host.session_id, Shells(("runs",), (), complete=True))
    assert host.session_id != old
    order = [(f["method"], f["params"].get("sessionId"), f["params"].get("taskId"))
             for f in frames_of(log)
             if f.get("method") in ("session/new", "_x.ai/task/kill", "session/close")]
    assert order == [("session/new", None, None), ("session/new", None, None),
                     ("_x.ai/task/kill", old, "runs"), ("session/close", old, None)]


def test_a_clear_without_stop_shells_keeps_its_order(hosted, tmp_path):
    log = tmp_path / "agent.jsonl"
    host, endpoint = hosted(env={"FAKE_ACP_LOG": str(log), "FAKE_ACP_TASKS": TWO_TASKS})
    old = host.session_id
    host.command(CommandRequest("c1", "clear"))
    order = [(f["method"], f["params"].get("sessionId")) for f in frames_of(log)
             if f.get("method") in ("session/new", "_x.ai/task/kill", "session/close")]
    assert order == [("session/new", None), ("session/close", old), ("session/new", None)]


@pytest.mark.parametrize("how", ["not_found", "gone"])
def test_a_task_grok_no_longer_has_counts_as_stopped(hosted, monkeypatch, how):
    host, endpoint = hosted(env={"FAKE_ACP_TASKS": TWO_TASKS,
                                 "FAKE_ACP_KILL": json.dumps({"runs": how})})
    ran, _ = stopping_clear(host, endpoint, monkeypatch)
    assert ran == [{"new_session_id": host.session_id,
                    "shells": Shells(("runs",), (), complete=True)}]


def test_a_kill_that_fails_leaves_the_task_with_why(hosted, monkeypatch):
    host, endpoint = hosted(env={"FAKE_ACP_TASKS": TWO_TASKS,
                                 "FAKE_ACP_KILL": json.dumps({"runs": "error"})})
    [ran], _ = stopping_clear(host, endpoint, monkeypatch)
    [left] = ran["shells"].left
    assert left.id == "runs" and "the kill failed" in left.why
    assert ran["shells"].stopped == () and ran["shells"].complete


def test_a_kill_grok_does_not_answer_in_time_is_left_timeout(hosted, monkeypatch):
    from moxi_turns import harness

    monkeypatch.setattr(harness, "SHELL_STOP_S", 0.5)
    tasks = json.dumps([listed_task("runs"), listed_task("more")])
    host, endpoint = hosted(env={"FAKE_ACP_TASKS": tasks,
                                 "FAKE_ACP_KILL": json.dumps({"runs": "silent"})})
    started = time.monotonic()
    [ran], _ = stopping_clear(host, endpoint, monkeypatch)
    assert time.monotonic() - started < 5
    assert ran["shells"] == Shells((), (LeftShell("runs", "timeout"),
                                        LeftShell("more", "timeout")), complete=True)


def test_a_clear_whose_list_cannot_be_read_is_refused_and_says_so(hosted, tmp_path,
                                                                  monkeypatch, capfd):
    """Closing the session would end tasks nobody listed, so the host opens, stops and
    closes nothing."""
    log = tmp_path / "agent.jsonl"
    host, endpoint = hosted(env={"FAKE_ACP_LOG": str(log), "FAKE_ACP_TASKS": "null"})
    old = host.session_id
    ran, settled = stopping_clear(host, endpoint, monkeypatch)
    assert ran == [] and settled == [Refused("busy-agents")]
    assert "couldn't be read, so nothing was stopped or cleared" in capfd.readouterr().err
    assert host.session_id == old and len(sent(log, "session/new")) == 1
    assert not sent(log, "_x.ai/task/kill") and not sent(log, "session/close")
    monkeypatch.undo()
    assert endpoint.wait(endpoint.deliver("still here").id, "ended", 5).outcome == "answer"


def test_the_endpoint_refuses_a_clear_whose_list_cannot_be_read(hosted, tmp_path):
    log = tmp_path / "agent.jsonl"
    host, endpoint = hosted(env={"FAKE_ACP_LOG": str(log), "FAKE_ACP_TASKS": "null",
                                 "MOXI_TURNS_COMMANDS": "clear"})
    old = host.session_id
    for stop in (True, False):
        assert endpoint.command("clear", stop_shells=stop) == Refused("busy-agents")
    assert host.session_id == old
    assert not sent(log, "_x.ai/task/kill") and not sent(log, "session/close")


def test_a_new_session_that_fails_stops_nothing_and_the_old_session_goes_on(
        hosted, tmp_path, monkeypatch):
    log = tmp_path / "agent.jsonl"
    host, endpoint = hosted(env={"FAKE_ACP_LOG": str(log), "FAKE_ACP_TASKS": TWO_TASKS,
                                 "FAKE_ACP_FAIL_NEW": "2"})
    old = host.session_id
    ran, settled = stopping_clear(host, endpoint, monkeypatch)
    assert ran == [] and len(settled) == 1 and "the new session failed" in settled[0].reason
    assert host.session_id == old
    assert not sent(log, "_x.ai/task/kill") and not sent(log, "session/close")
    monkeypatch.undo()
    assert endpoint.wait(endpoint.deliver("still here").id, "ended", 5).outcome == "answer"


def test_a_clear_settled_before_it_took_effect_stops_nothing(hosted, tmp_path, monkeypatch):
    log = tmp_path / "agent.jsonl"
    host, endpoint = hosted(env={"FAKE_ACP_LOG": str(log), "FAKE_ACP_TASKS": TWO_TASKS})
    stopping_clear(host, endpoint, monkeypatch, took=False)
    assert not sent(log, "_x.ai/task/kill") and sent(log, "session/close")


def test_the_left_sessions_late_notices_open_no_turn_and_list_nothing(hosted, monkeypatch):
    host, endpoint = hosted(env={"FAKE_ACP_TASKS": TWO_TASKS, "FAKE_ACP_KILL_NOTICES": "1"})
    [ran], _ = stopping_clear(host, endpoint, monkeypatch)
    assert ran["shells"].stopped == ("runs",)
    time.sleep(0.3)
    assert endpoint.ledger.open is None
    assert host.agents().entries == () and not host.live().busy()
