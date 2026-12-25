"""Copilot's ACP profile: its hooks, session events, posture, refusals and doctor rows."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from moxi import proc
from moxi_turns import doctor
from moxi_turns.acp import copilot, profiles
from moxi_turns.acp import host as acp_host
from moxi_turns.acp.profiles import HookLaunch, HookUnplaced, ProcessLaunch
from moxi_turns.additions import McpServer
from moxi_turns.guards import GUARDS, Found, Guard, Loaded, On, removal
from moxi_turns.guards import run as guard_run
from moxi_turns.harness import CommandRequest

FAKE = str(Path(__file__).with_name("fake_copilot_acp.py"))
REAL_RUNNER = guard_run.GuardRunner
DENY = Guard(name="writes", calls={"copilot": ("Write",)}, deny="no writes", on_error="deny")
OFF = '{\n  // ours\n  "disableAllHooks": true\n}'


@pytest.fixture
def start(turns_env, tmp_path, monkeypatch):
    """Start the host on the fake Copilot; `guard` is the one guard that is on."""
    made = []
    (tmp_path / "project").mkdir()

    def go(*, guard=None, env=None, systems=(sys.platform,), **kw):
        on = () if guard is None else (On(Found("t.writes", guard, "py", path="/g.py"),
                                          ("list",)),)
        monkeypatch.setattr(guard_run, "GuardRunner", lambda *a, **k: REAL_RUNNER(
            *a, **k, settings=lambda: ([], 3000), load=lambda _on: Loaded(on=on)))
        given = {**os.environ, "COPILOT_HOME": str(tmp_path / "copilot"), **(env or {})}
        profile = replace(copilot.PROFILE, command=lambda _s, _e: (sys.executable, FAKE),
                          hooks=replace(copilot.PROFILE.hooks, systems=systems))
        host, endpoint = acp_host.launch(profile, cwd=tmp_path / "project", env=given, **kw)
        made.append(endpoint)
        return host, endpoint

    yield go
    for endpoint in made:
        endpoint.stop("the test ended")
        assert endpoint.wait_closed(10)


def ended(endpoint, text, wait_s=15):
    return endpoint.wait(endpoint.deliver(text, by="test").id, "ended", wait_s)


def until(found, wait_s=10):
    limit = time.monotonic() + wait_s
    while not (got := found()) and time.monotonic() < limit:
        time.sleep(0.02)
    return got


def record(host):
    return json.loads((host.endpoint.dir / "agent.json").read_text())


# -- hooks and guards --------------------------------------------------------------------

@pytest.mark.parametrize("text, made", [("write", "w-main.txt"), ("sub-write", "w-sub.txt")])
def test_the_hook_stops_a_covered_write_and_a_subagents(start, tmp_path, text, made):
    _, endpoint = start(guard=DENY, needs_guards=True)
    assert "guards" in endpoint.capabilities
    assert ended(endpoint, text).outcome == "answer"
    assert not (tmp_path / "project" / made).exists()


def test_an_uncovered_write_runs_and_the_start_context_comes_by_the_hook(start, tmp_path):
    host, endpoint = start()
    host._hook_context = "from the listeners"  # noqa: SLF001
    assert "from the listeners" in ended(endpoint, "write").answer
    assert (tmp_path / "project" / "w-main.txt").exists()


def test_a_stop_handler_holds_the_turn_once_through_the_hook(start, monkeypatch):
    _, endpoint = start()
    facts = []
    monkeypatch.setattr(endpoint, "on_stop",
                        lambda f: facts.append(f) or ("more" if len(facts) == 1 else None))
    assert ended(endpoint, "hello").answer.endswith("again: more")
    assert [f.stop_hook_active for f in facts] == [False, True]


def test_calls_left_from_before_a_clear_are_still_judged(start):
    host, _ = start(guard=DENY)
    line = host.hook_server.answer({"event": "PreToolUse", "input": {
        "session_id": "an-older-session", "tool_name": "Write", "tool_input": {}}})["line"]
    assert json.loads(line)["hookSpecificOutput"]["permissionDecision"] == "deny"


@pytest.mark.parametrize("lose", ["hooks.json", "plugin.json", "project"])
def test_hooks_lost_mid_session_end_it_before_the_prompt_goes(start, tmp_path, lose):
    host, endpoint = start(guard=DENY)
    assert ended(endpoint, "hello").outcome == "answer"
    if lose == "project":
        (tmp_path / "project" / ".claude").mkdir()
        (tmp_path / "project" / ".claude" / "settings.json").write_text(OFF)
    else:
        (host.endpoint.dir / copilot.PLUGIN / lose).unlink()
    endpoint.deliver("write", by="test")
    assert until(lambda: endpoint.is_gone)
    assert not (tmp_path / "project" / "w-main.txt").exists()


def test_a_turn_whose_hooks_never_ran_ends_with_the_reason(start):
    _, endpoint = start(guard=DENY, env={"FAKE_COPILOT_NO_HOOKS": "1"})
    got = ended(endpoint, "hello")
    assert got.outcome == "error" and "ran none of turns' hooks" in got.error


def test_where_hooks_cant_be_placed_a_covered_launch_is_refused(start, tmp_path):
    with pytest.raises(ValueError, match="t.writes covers without asking it.*not proved"):
        start(guard=DENY, systems=())
    given_dir = tmp_path / "project" / ".github" / "copilot"
    given_dir.mkdir(parents=True)
    (given_dir / "settings.local.json").write_text(OFF)
    with pytest.raises(ValueError, match=r"settings\.local\.json sets disableAllHooks"):
        start(guard=DENY)
    _, endpoint = start()
    assert "interaction-guards" in endpoint.capabilities


def test_the_project_files_are_read_up_to_the_repository_root(tmp_path):
    root, inner = tmp_path / "r", tmp_path / "r" / "a" / "b"
    inner.mkdir(parents=True)
    (tmp_path / ".claude").mkdir()
    (tmp_path / ".claude" / "settings.json").write_text(OFF)
    (root / ".git").mkdir()
    assert copilot.hooks_off(str(inner)) is None
    (root / ".claude").mkdir()
    (root / ".claude" / "settings.json").write_text(OFF)
    assert copilot.hooks_off(str(inner)) == root / ".claude" / "settings.json"


@pytest.mark.parametrize("text", [
    '\ufeff{ // line\n "disableAllHooks": true, }',
    '{"disableAllHooks": /* block */ true}',
    '{"disableAllHook\\u0073": true}',
])
def test_project_settings_use_copilots_json_with_comments(tmp_path, text):
    project = tmp_path / "project"
    settings = project / ".github" / "copilot" / "settings.json"
    settings.parent.mkdir(parents=True)
    (project / ".git").mkdir()
    settings.write_text(text, encoding="utf-8")
    assert copilot.hooks_off(str(project)) == settings


@pytest.mark.parametrize("text", [
    '// "disableAllHooks": true\n{}',
    '{"disableAllHooks": "true"}',
    '{"disableAllHooks": 1}',
])
def test_project_settings_that_do_not_turn_hooks_off_are_ignored(tmp_path, text):
    project = tmp_path / "project"
    settings = project / ".claude" / "settings.json"
    settings.parent.mkdir(parents=True)
    (project / ".git").mkdir()
    settings.write_text(text)
    assert copilot.hooks_off(str(project)) is None


def test_a_settings_file_below_the_repository_root_is_not_read(tmp_path):
    (tmp_path / ".git").mkdir()
    deep = tmp_path / "sub" / "deep"
    for project_dir in (deep, deep.parent):
        for name in copilot.PROJECT_SETTINGS:
            (project_dir / name).parent.mkdir(parents=True, exist_ok=True)
            (project_dir / name).write_text('{"disableAllHooks": true}')
    assert copilot.hooks_off(str(deep)) is None
    (tmp_path / ".git").rmdir()
    assert copilot.hooks_off(str(deep)) == deep / copilot.PROJECT_SETTINGS[0]


def test_an_unreadable_project_settings_file_refuses_a_covered_launch(start, tmp_path):
    settings = tmp_path / "project" / ".claude" / "settings.json"
    settings.parent.mkdir()
    settings.write_text('{"disableAllHooks":')
    with pytest.raises(ValueError, match=r"settings\.json cannot be read.*fix or remove"):
        start(guard=DENY)


def test_a_missing_ping_program_places_no_hook(tmp_path):
    launch = HookLaunch({}, str(tmp_path), (("Stop", [str(tmp_path / "gone"), "Stop"], 8),),
                        str(tmp_path))
    with pytest.raises(HookUnplaced, match="is gone"):
        copilot.place(launch)


def test_guards_that_miss_something_are_named_at_launch(start, tmp_path, capfd):
    start(guard=Guard(name="writes", calls={"claude": ("Write",)}, deny="no"))
    assert "t.writes name no Copilot tool" in capfd.readouterr().err
    (tmp_path / "copilot").mkdir()
    (tmp_path / "copilot" / "settings.json").write_text('{"experimental": true}')
    with pytest.raises(ValueError, match="t.writes cannot cover Copilot workflow scripts"):
        start(guard=DENY)


@pytest.mark.parametrize("text", [
    '\ufeff{ // ours\n "experimental": true, }',
    '{"experimenta\\u006c": /* ours */ true}',
])
def test_experimental_settings_refuse_a_covered_launch(start, tmp_path, text):
    settings = tmp_path / "copilot" / "settings.json"
    settings.parent.mkdir()
    settings.write_text(text, encoding="utf-8")
    with pytest.raises(ValueError, match=r"t\.writes.*settings\.json sets experimental"):
        start(guard=DENY)


def test_disabling_extensions_keeps_a_covered_launch(start, tmp_path):
    settings = tmp_path / "copilot" / "settings.json"
    settings.parent.mkdir()
    settings.write_text('{"experimental": true, "extensions": {"enabled": false}}')
    start(guard=DENY)


def test_a_guard_on_no_shell_or_file_write_starts_beside_workflow_scripts(
        start, tmp_path, capfd):
    settings = tmp_path / "copilot" / "settings.json"
    settings.parent.mkdir()
    settings.write_text('{"experimental": true}')
    start(guard=Guard(name="nested", calls={"copilot": ("Agent",)}, deny="no"))
    assert copilot.WORKFLOW_NOTE in capfd.readouterr().err
    with pytest.raises(ValueError, match="cannot cover Copilot workflow scripts"):
        start(guard=Guard(name="shell", calls={"copilot": ("Bash",)}, deny="no"))


def test_only_the_feature_flag_that_enables_workflows_refuses(start):
    with pytest.raises(ValueError, match=f"{copilot.FEATURE_FLAGS_ENV} enables EXTENSIONS"):
        start(guard=DENY, env={copilot.FEATURE_FLAGS_ENV: "EXTENSIONS"})
    start(guard=DENY, env={copilot.FEATURE_FLAGS_ENV: "DYNAMIC_WORKFLOWS"})


def test_the_acp_command_and_bad_settings_refuse_only_when_a_guard_covers(tmp_path):
    entry = SimpleNamespace(id="t.writes", step="call",
                            names=lambda tool, _kind=None: tool == "Write")
    launch = ProcessLaunch(argv=("copilot", "--acp", "--experimental"), cwd=str(tmp_path),
                           env={"COPILOT_HOME": str(tmp_path)}, guards=(entry,))
    assert "acp.commands" in copilot.guard_check(launch)
    assert copilot.guard_check(replace(launch, guards=())) is None
    (tmp_path / "settings.json").write_text("{")
    assert "cannot be read as Copilot settings" in copilot.guard_check(launch)


def test_the_doctor_uses_the_launch_refusals_words(tmp_path, monkeypatch):
    entry = SimpleNamespace(id="t.writes", step="call",
                            names=lambda tool, _kind=None: tool == "Write")
    launch = ProcessLaunch(argv=("copilot", "--acp", "--experimental"), cwd=str(tmp_path),
                           env={}, guards=(entry,))
    monkeypatch.setattr(doctor, "_guard_launch", lambda *_a, **_k: launch)
    row = doctor._acp_hook_guard_row(copilot.PROFILE)  # noqa: SLF001
    assert row.state == "fail" and row.detail == copilot.guard_check(launch)


# -- permissions -------------------------------------------------------------------------

def test_a_permission_is_judged_by_the_name_its_hook_gave(start):
    _, endpoint = start(guard=replace(DENY, step="ask"))
    assert "reject_once" in ended(endpoint, "ask").answer


def test_a_permission_no_guard_refuses_stays_the_persons(start):
    _, endpoint = start()
    delivery = endpoint.deliver("ask", by="test")
    one = until(endpoint.interactions)[0]
    assert one["agent_id"] == "child-1" and one["detail"]["rawInput"] == {"path": "w.txt"}
    assert endpoint.wait(delivery.id, "ended", 0.3) is None or endpoint.interactions()
    endpoint.answer_interaction(one["interaction"], {"option": "allow_once"})
    assert "allow_once" in endpoint.wait(delivery.id, "ended", 10).answer


def test_post_tool_maps_copilots_result_and_subagent(start, monkeypatch):
    host, endpoint = start()
    hooks = json.loads((host.endpoint.dir / copilot.PLUGIN / "hooks.json").read_text())["hooks"]
    assert "PostToolUse" in hooks and host.tool_points()["after"] is True
    seen = []
    monkeypatch.setattr(endpoint, "after_tool",
                        lambda tool, **kw: seen.append((tool, kw)) or "remember this")
    reply = host.hook_server.answer({"event": "PostToolUse", "input": {
        "session_id": "child-1", "agent_id": "child-1", "tool_name": "Write",
        "tool_use_id": "u1", "tool_input": {"path": "w.txt"},
        "tool_result": {"ok": True}}})
    assert seen == [("Write", {"tool_use_id": "u1", "agent_id": "child-1",
                                "tool_input": {"path": "w.txt"},
                                "tool_response": {"ok": True},
                                "tool_io_dropped": False})]
    assert json.loads(reply["line"])["additionalContext"] == "remember this"


def test_the_ping_carries_copilots_result_to_the_after_tool_rows(start, monkeypatch):
    host, endpoint = start()
    [one] = json.loads((host.endpoint.dir / copilot.PLUGIN / "hooks.json").read_text()
                       )["hooks"]["PostToolUse"]
    seen = []
    monkeypatch.setattr(endpoint, "after_tool",
                        lambda tool, **kw: seen.append((tool, kw)) or "remember this")
    said = subprocess.run(
        [one["exec"], *one["args"], "--io-tool", "Write"], capture_output=True, text=True,
        timeout=30, check=True, input=json.dumps({
            "hook_event_name": "PostToolUse", "session_id": host.session_id,
            "tool_name": "Write", "tool_use_id": "u1", "tool_input": {"path": "w.txt"},
            "tool_result": {"ok": True}}))
    [(tool, given)] = seen
    assert (tool, given["tool_input"], given["tool_response"]) == (
        "Write", {"path": "w.txt"}, {"ok": True})
    assert "remember this" in said.stdout


def test_a_call_too_big_for_the_ping_says_its_input_and_result_were_dropped(
        start, monkeypatch):
    host, endpoint = start()
    seen = []
    monkeypatch.setattr(endpoint, "after_tool", lambda _tool, **kw: seen.append(kw))
    host.hook_server.answer({"event": "PostToolUse", "input": {
        "session_id": host.session_id, "tool_name": "Write", "tool_io_dropped": True}})
    [given] = seen
    assert (given["tool_input"], given["tool_response"], given["tool_io_dropped"]) == (
        None, None, True)


@pytest.mark.parametrize("text, by, refused", [
    ("any questions for me?", "page", False),
    ("carry on", "page", True),
    ("any questions for me?", "comms", True),
])
def test_question_mode_judges_by_what_the_person_typed_this_turn(start, text, by, refused):
    [mode] = [one for one in GUARDS if one.name == "question-mode"]
    host, endpoint = start(guard=mode)
    endpoint.deliver("hang", by="page")
    until(lambda: host._pending is not None)  # noqa: SLF001
    host._prompts = [(by, text)]  # noqa: SLF001 -- the fake reads its orders from the prompt
    said = host.pre_tool({"tool_name": "AskUserQuestion", "tool_input": {"questions": []}})
    assert ("deny" in said) is refused


def test_a_question_is_not_allowed_on_what_was_typed_the_turn_before(start):
    [mode] = [one for one in GUARDS if one.name == "question-mode"]
    host, endpoint = start(guard=mode)
    ask = {"tool_name": "AskUserQuestion", "tool_input": {"questions": []}}
    assert endpoint.wait(endpoint.deliver("any questions for me?", by="page").id,
                         "ended", 15).outcome == "answer"
    assert "deny" in host.pre_tool(ask)
    host._update({"sessionUpdate": "tool_call", "toolCallId": "own",  # noqa: SLF001
                  "kind": "other", "title": "t", "status": "pending"},
                 session_id=host.session_id)
    assert "deny" in host.pre_tool(ask)


@pytest.mark.parametrize("reason", [None, "one more thing"])
def test_a_turn_the_idle_signal_ends_asks_the_stop_handler_first(start, monkeypatch, reason):
    host, endpoint = start(env={"FAKE_COPILOT_NO_STOP": "1"})
    asked, said = [], [reason]
    monkeypatch.setattr(endpoint, "on_stop",
                        lambda facts: (asked.append(facts.stop_hook_active),
                                       said.pop() if said else None)[1])
    assert endpoint.wait(endpoint.deliver("shell", by="test").id, "ended", 15
                         ).outcome == "answer"
    assert asked == ([False] if reason is None else [False, True])


def test_a_turns_prompt_and_its_sender_are_kept_for_its_judges(start):
    host, endpoint = start()
    endpoint.deliver("hang", by="page")
    assert until(lambda: host._pending is not None)  # noqa: SLF001
    assert host._prompts == [("page", "hang")]  # noqa: SLF001


def test_the_workflow_switch_in_the_command_words_is_named_at_launch(
        start, capfd, monkeypatch):
    monkeypatch.setattr(profiles.Profile, "argv", lambda _self, _settings, _env: (
        sys.executable, FAKE, "--experimental"))
    start(guard=Guard(name="nested", calls={"copilot": ("Agent",)}, deny="no"))
    said = capfd.readouterr().err
    assert "acp.commands for Copilot includes --experimental" in said
    assert copilot.WORKFLOW_NOTE in said


def test_a_stop_follow_up_is_not_sent_after_the_hook_is_lost(start, monkeypatch):
    host, endpoint = start(guard=DENY, env={"FAKE_COPILOT_NO_STOP": "1"})
    called = []

    def stop(_facts):
        called.append(True)
        (host.endpoint.dir / copilot.PLUGIN / "hooks.json").unlink()
        return "more"

    monkeypatch.setattr(endpoint, "on_stop", stop)
    delivery = endpoint.deliver("hello", by="test")
    assert until(lambda: endpoint.is_gone)
    assert called and endpoint.wait(delivery.id, "ended", 10).outcome == "error"


# -- turns -------------------------------------------------------------------------------

def test_a_shell_that_still_runs_holds_no_turn_and_its_late_response_changes_nothing(start):
    _, endpoint = start()
    first = ended(endpoint, "shell")
    assert (first.outcome, first.answer) == ("answer", "shell runs")
    assert ended(endpoint, "hello").outcome == "answer"


def test_a_cancel_ends_the_turn_aborted(start):
    host, endpoint = start()
    delivery = endpoint.deliver("hang", by="test")
    assert until(lambda: host._signal_heard)  # noqa: SLF001
    assert host.cancel() == "sent"
    assert endpoint.wait(delivery.id, "ended", 10).outcome == "aborted"


def test_a_turn_the_agent_begins_is_opened_and_closed_by_its_events(start, monkeypatch):
    _, endpoint = start()
    seen = []
    real = endpoint.turn_ended
    monkeypatch.setattr(endpoint, "turn_ended",
                        lambda t, how, **k: (seen.append((how, k.get("answer"))),
                                             real(t, how, **k)))
    ended(endpoint, "self")
    assert until(lambda: len(seen) == 2) and seen[1] == ("answer", "by itself")


def turn_ends(endpoint, monkeypatch):
    """How each turn ended, in order, beside the real endings."""
    seen, real = [], endpoint.turn_ended
    monkeypatch.setattr(endpoint, "turn_ended",
                        lambda t, how, **k: (seen.append(how), real(t, how, **k)))
    return seen


def test_a_cancelled_turn_the_agent_began_ends_aborted(start, monkeypatch):
    host, endpoint = start()
    seen = turn_ends(endpoint, monkeypatch)
    host._signal("turn-start", None, host.session_id)  # noqa: SLF001
    assert host.cancel() == "sent"
    host._signal("turn-end", None, host.session_id)  # noqa: SLF001
    assert seen == ["aborted"]


def test_a_turn_the_agent_began_with_no_hook_heard_ends_the_session(start, monkeypatch):
    host, endpoint = start(guard=DENY)
    seen = turn_ends(endpoint, monkeypatch)
    host.hook_heard = False
    host._signal("turn-start", None, host.session_id)  # noqa: SLF001
    host._check_hooks("tool_call")  # noqa: SLF001
    host._signal("turn-end", None, host.session_id)  # noqa: SLF001
    assert seen == ["error"] and until(lambda: endpoint.is_gone)


def test_a_turn_that_begins_while_a_response_is_late_is_opened(start, monkeypatch):
    host, endpoint = start()
    monkeypatch.setattr(acp_host, "IDLE_WAIT_S", 30)
    delivery = endpoint.deliver("shell", by="test")
    assert until(lambda: host._idle_timer is not None)  # noqa: SLF001
    first = host._turn_id  # noqa: SLF001
    host._signal("turn-start", None, host.session_id)  # noqa: SLF001
    assert endpoint.wait(delivery.id, "ended", 10).outcome == "answer"
    assert host._turn_self_started and host._turn_id not in (None, first)  # noqa: SLF001


def test_a_foreground_subagent_is_done_when_its_turn_is(start):
    host, endpoint = start()
    endpoint.deliver("hang", by="test")
    assert until(lambda: host._pending is not None)  # noqa: SLF001
    host._signal("turn-start", "child-1", host.session_id)  # noqa: SLF001
    assert any(a.busy for a in host.agents().entries)
    host._signal("turn-end", None, host.session_id)  # noqa: SLF001
    assert not any(a.busy for a in host.agents().entries)


def test_without_events_the_response_ends_the_turn(start):
    _, endpoint = start(env={"FAKE_COPILOT_NO_EVENTS": "1"})
    assert "turn-end" in endpoint.capabilities
    assert ended(endpoint, "hello").outcome == "answer"


def test_a_background_subagent_stays_listed_until_the_session_is_idle(start):
    host, endpoint = start()
    ended(endpoint, "background")
    assert [(a.id, a.busy) for a in host.agents().entries] == [("child-1", True)]
    host._incoming(copilot.EVENT_METHOD,  # noqa: SLF001
                   {"sessionId": "c-1", "type": "session.idle"})
    assert not any(a.busy for a in host.agents().entries)


def test_a_subagents_text_is_not_the_answer(start):
    _, endpoint = start()
    assert "wrote" not in (ended(endpoint, "sub-write").answer or "")


# -- posture, model and refusals ---------------------------------------------------------

def test_the_mode_and_model_are_set_and_read_back(start):
    # Copilot lists no model here, and an unlisted one is set all the same: the read-back
    # decides.
    host, _ = start(mode="allow-all", model="m2")
    assert record(host)["posture"] == copilot.MODES["allow-all"]
    assert host.options()[2]["currentValue"] == "m2"
    with pytest.raises(Exception, match="runs in mode '.*', not the '.*' this launch asked for"):
        start(mode="plan", env={"FAKE_COPILOT_KEEPS": "1"})
    with pytest.raises(Exception, match="did not take the model 'm2'; it has 'm'; type "
                                        "--model, or --leave-out model"):
        start(model="m2", env={"FAKE_COPILOT_KEEPS": "1"})


def test_a_launch_with_no_model_sets_the_one_in_force_again(start, monkeypatch):
    sent = []
    real = acp_host.AcpHost._set_option  # noqa: SLF001

    def spy(self, option, value):
        sent.append((option.get("id"), value))
        return real(self, option, value)

    monkeypatch.setattr(acp_host.AcpHost, "_set_option", spy)
    host, _ = start()
    assert ("model", "m") in sent
    sent.clear()
    host.command(CommandRequest("clear-1", "clear"))
    assert ("model", "m") in sent


def test_a_session_that_kept_allow_all_is_set_back_to_asking(start):
    host, _ = start(mode="agent", keep_stricter=True, env={"FAKE_COPILOT_ALLOW": "on"})
    assert record(host)["posture"]["allow_all"] == "off"


@pytest.mark.parametrize("env, mode, said", [
    ({"COPILOT_ALLOW_ALL": " Yes "}, "agent", "COPILOT_ALLOW_ALL is set"),
    ({"COPILOT_ALLOW_ALL": "1"}, None, "COPILOT_ALLOW_ALL is set"),
    ({"COPILOT_ALLOW_ALL": "0"}, "agent", None),
    ({"COPILOT_ALLOW_ALL": "1"}, "allow-all", None),
    ({"COPILOT_ASSISTED_APPROVAL": "true"}, "allow-all", "won't start over ACP")])
def test_the_persons_variables_never_quietly_drop_the_asking(start, env, mode, said):
    if said is None:
        start(env=env, mode=mode)
        return
    with pytest.raises(ValueError, match=said):
        start(env=env, mode=mode)


def test_a_resume_says_why_it_cant(start, tmp_path):
    with pytest.raises(Exception, match="has no such session"):
        start(resume="c-9")
    given_dir = tmp_path / "copilot" / "session-state" / "c-9"
    given_dir.mkdir(parents=True)
    (given_dir / f"inuse.{os.getpid()}.lock").write_text("")
    with pytest.raises(ValueError, match="open in another process"):
        start(resume="c-9")


def test_a_start_with_no_answer_says_so_in_plain_words(start, monkeypatch):
    monkeypatch.setattr(acp_host.AcpHost, "_call",
                        lambda *_a, **_k: (_ for _ in ()).throw(TimeoutError()))
    with pytest.raises(Exception, match="gave no answer in time"):
        start()


# -- command, MCP and doctor -------------------------------------------------------------

def program(bin_dir):
    bin_dir.mkdir(parents=True)
    name = bin_dir / ("copilot.cmd" if sys.platform == "win32" else "copilot")
    name.write_text("")
    name.chmod(0o755)
    return str(name)


def test_vs_codes_stand_in_is_passed_over_and_never_run(tmp_path, monkeypatch):
    shim, real = program(tmp_path / "copilot-shim"), program(tmp_path / "bin")
    only = {"PATH": str(Path(shim).parent)}
    with pytest.raises(profiles.NotInstalled, match="VS Code's stand-in"):
        copilot.command({}, only)
    both = {"PATH": os.pathsep.join((only["PATH"], str(Path(real).parent)))}
    assert copilot.command({}, both)[0].lower() == real.lower()
    monkeypatch.setenv("PATH", only["PATH"])
    monkeypatch.setattr(proc, "run", lambda *_a, **_k: pytest.fail("the stand-in was run"))
    row = next(r for r in doctor._acp_rows({}, []) if r.name == "ACP copilot")  # noqa: SLF001
    assert row.state == "off" and "stand-in" in row.detail
    guards_row = doctor._acp_hook_guard_row(copilot.PROFILE, {})  # noqa: SLF001
    assert guards_row.state == "off" and "stand-in" in guards_row.detail


def test_a_token_goes_by_reference():
    given = copilot.server_reference("s", McpServer("http://h/mcp", "TOKEN_VAR"))
    assert given["headers"] == [{"name": "Authorization", "value": "Bearer ${TOKEN_VAR}"}]
    assert copilot.server_reference("s", McpServer("http://h/mcp")) is None


def test_the_doctor_rows_name_the_workflow_gap_and_the_variable(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    env = {"COPILOT_HOME": str(tmp_path), "COPILOT_ALLOW_ALL": "true"}
    assert [s for _, s, _ in copilot.doctor_rows({"COPILOT_HOME": str(tmp_path)})] == ["ok"] * 4
    (tmp_path / "settings.json").write_text('{"experimental": true}')
    rows = {name: (state, said) for name, state, said in copilot.doctor_rows(env)}
    assert rows["ACP copilot workflows"][0] == "warn"
    assert copilot.WORKFLOW_NOTE in rows["ACP copilot workflows"][1]
    assert copilot.UNCHECKED in rows["ACP copilot workflows"][1]
    assert "COPILOT_ALLOW_ALL" in rows["ACP copilot asking"][1]


def _borrowed(cwd, env=None):
    rows = {name: (state, said) for name, state, said in copilot.doctor_rows(env or {}, str(cwd))}
    return rows["ACP copilot borrowed hooks"]


def test_the_borrowed_hooks_row_names_the_claude_files_that_hold_hooks(tmp_path):
    (tmp_path / ".git").mkdir()
    state, said = _borrowed(tmp_path)
    assert state == "ok" and copilot.BORROWED_NOTE in said and str(tmp_path) in said
    claude_dir = tmp_path / ".claude"
    claude_dir.mkdir()
    (claude_dir / "settings.json").write_text('{"permissions": {}, "hooks": {"Stop": []}}')
    assert _borrowed(tmp_path)[0] == "ok"
    (claude_dir / "settings.json").write_text(
        '{"hooks": {"PreToolUse": [{"hooks": []}], "Stop": []}}')
    (claude_dir / "settings.local.json").write_text(
        '{"hooks": {"PostToolUse": [{"matcher": "", "hooks": [{"type": "command", '
        '"command": "x"}]}]},}')
    deep = tmp_path / "a" / "b"
    deep.mkdir(parents=True)
    state, said = _borrowed(deep)
    local = claude_dir / "settings.local.json"
    shared = claude_dir / "settings.json"
    assert state == "warn" and f"{shared} holds hooks for PreToolUse; {local} holds hooks " \
        "for PostToolUse;" in said
    assert "Stop" not in said.split(copilot.BORROWED_NOTE)[0]
    assert copilot.BORROWED_NOTE in said and "trusts this folder is not read" in said


def test_the_borrowed_hooks_row_names_an_unreadable_claude_file(tmp_path):
    (tmp_path / ".claude").mkdir()
    (tmp_path / ".claude" / "settings.json").write_text("{not json")
    state, said = _borrowed(tmp_path)
    assert state == "warn" and "cannot be read as Copilot settings" in said
    assert list(copilot.borrowed_hooks(str(tmp_path / "elsewhere"))) == []


def test_the_borrowed_hooks_row_reads_no_copilot_settings_file(tmp_path):
    (tmp_path / ".github" / "copilot").mkdir(parents=True)
    (tmp_path / ".github" / "copilot" / "settings.json").write_text(
        '{"hooks": {"PreToolUse": [{"hooks": []}]}}')
    assert _borrowed(tmp_path)[0] == "ok"


def test_the_workflow_row_reads_every_switch_the_launch_check_reads(tmp_path, monkeypatch):
    def row(env=None):
        return next(copilot.doctor_rows({"COPILOT_HOME": str(tmp_path), **(env or {})}))

    assert row()[1] == "ok"
    _, state, said = row({copilot.FEATURE_FLAGS_ENV: "extensions"})
    assert state == "warn" and f"{copilot.FEATURE_FLAGS_ENV} enables EXTENSIONS" in said
    monkeypatch.setattr(copilot, "acp_command",
                        lambda _profile, _env: ("copilot", "--acp", "--experimental"))
    _, state, said = row()
    assert state == "warn" and "acp.commands for Copilot includes --experimental" in said


def test_the_doctor_says_question_mode_covers_copilot(tmp_path, monkeypatch):
    launch = ProcessLaunch(argv=("copilot", "--acp"), cwd=str(tmp_path), env={}, guards=())
    monkeypatch.setattr(doctor, "_guard_launch", lambda *_a, **_k: launch)
    row = doctor._acp_hook_guard_row(copilot.PROFILE)  # noqa: SLF001
    assert row.state == "ok" and "question mode" not in row.detail


def test_the_removal_guard_speaks_for_copilot():
    assert removal.refusal("cd /x && rm *", "copilot") == removal.REASON_T_UNWATCHED
