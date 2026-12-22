"""Muse's ACP profile: its hooks, its mode, busy prompts, refusals and doctor rows."""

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

from moxi_turns import codex_hooks
from moxi_turns.acp import host as acp_host
from moxi_turns.acp import muse, profiles
from moxi_turns.acp.hookcmd import form_command
from moxi_turns.acp.profiles import HookLaunch, HookUnplaced
from moxi_turns.guards import Found, Guard, Loaded, On
from moxi_turns.guards import removal
from moxi_turns.guards import run as guard_run
from moxi_turns.harness import CommandRequest
from moxi_turns.results import Lost

FAKE = str(Path(__file__).with_name("fake_muse_acp.py"))
REAL_RUNNER = guard_run.GuardRunner
DENY = Guard(name="writes", calls={"muse": ("write_file",)}, deny="no writes",
             on_error="deny")


@pytest.fixture
def start(turns_env, tmp_path, monkeypatch):
    """Start the host on the fake Muse; `guard` is the one guard that is on. The host's
    config folder is the test process's too: an endpoint refuses a session whose Moxi
    places are not its own process's."""
    made = []
    home = tmp_path / "muse-home"
    home.mkdir()
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home))

    def go(*, guard=None, env=None, systems=(sys.platform,), **kw):
        on = () if guard is None else (On(Found("t.writes", guard, "py", path="/g.py"),
                                          ("list",)),)
        monkeypatch.setattr(guard_run, "GuardRunner", lambda *a, **k: REAL_RUNNER(
            *a, **k, settings=lambda: ([], 3000), load=lambda _on: Loaded(on=on)))
        given = {**os.environ, "XDG_CONFIG_HOME": str(home), **(env or {})}
        profile = replace(muse.PROFILE, command=lambda _s, _e: (sys.executable, FAKE),
                          hooks=replace(muse.PROFILE.hooks, systems=systems))
        host, endpoint = acp_host.launch(profile, cwd=tmp_path, env=given, **kw)
        made.append(endpoint)
        return host, endpoint

    yield go
    for endpoint in made:
        endpoint.stop("the test ended")
        assert endpoint.wait_closed(10)


def ended(endpoint, text):
    return endpoint.wait(endpoint.deliver(text, by="test").id, "ended", 10)


def frame(host, event, *, session_id=None, **given):
    return host.hook_server.answer({"event": event, "input": {
        "session_id": host.session_id if session_id is None else session_id,
        "hook_event_name": event, **given}})


def test_the_profile_ships_and_offers_guards_with_its_hooks(start):
    assert profiles.get("muse") is muse.PROFILE and "muse" in profiles.names()
    host, endpoint = start(guard=DENY, needs_guards=True)
    assert {"guards", "turn-end"} <= set(endpoint.capabilities)
    table = json.loads((host.endpoint.dir / muse.HOOKS_FILE).read_text())["hooks"]
    assert set(table) == {"SessionStart", "PreToolUse"}


def test_the_hook_judges_a_subagents_write_and_takes_the_start_context_once(start):
    host, _ = start(guard=DENY)
    host._hook_context = "from the listeners"  # noqa: SLF001
    assert "from the listeners" in frame(host, "SessionStart")["line"]
    assert frame(host, "SessionStart")["line"] is None
    for agent in ({}, {"agent_id": "child-1"}):
        line = frame(host, "PreToolUse", tool_name="write_file", tool_input={}, **agent)["line"]
        assert json.loads(line)["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert frame(host, "PreToolUse", tool_name="read_file", tool_input={})["line"] is None


def test_a_hook_from_the_session_replaced_by_clear_is_still_judged(start):
    host, _ = start(guard=DENY, env={"FAKE_MUSE_NEW_IDS": "1"})
    old = host.session_id
    host.command(CommandRequest("c-clear", "clear"))
    assert host.session_id != old
    line = frame(host, "PreToolUse", session_id=old,
                 tool_name="write_file", tool_input={})["line"]
    assert json.loads(line)["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_clear_resets_whether_the_new_sessions_hook_was_heard(start):
    host, _ = start(guard=DENY, env={"FAKE_MUSE_NEW_IDS": "1"})
    host.hook_heard = True
    host.command(CommandRequest("c-clear", "clear"))
    assert host.hook_heard is False


def test_a_changed_hook_file_at_clear_ends_the_session(start):
    host, endpoint = start(guard=DENY)
    (host.endpoint.dir / muse.HOOKS_FILE).write_text("not the placed file")
    host.command(CommandRequest("c-clear", "clear"))
    assert endpoint.is_gone
    assert "managed hook file changed" in endpoint.gone_reason


def test_a_missing_ping_before_a_prompt_sends_no_prompt_and_ends_the_session(start, tmp_path):
    host, endpoint = start(guard=DENY)
    asked = []
    request = host._request  # noqa: SLF001 -- record the protocol seam

    def seen(method, params=None):
        asked.append(method)
        return request(method, params)

    host._request = seen  # noqa: SLF001 -- simulate the installed ping disappearing
    host._hook_ping = tmp_path / "gone-ping"  # noqa: SLF001 -- no real script is changed
    got = ended(endpoint, "hello")
    assert got.outcome == "error" and "hook ping" in got.error
    assert "session/prompt" not in asked and endpoint.is_gone


def test_a_turn_whose_hooks_never_ran_ends_with_the_reason(start):
    _, endpoint = start(guard=DENY)
    got = ended(endpoint, "hello")
    assert got.outcome == "error" and "ran none of turns' hooks" in got.error


def test_no_guard_means_a_silent_hook_stops_nothing_and_hook_runs_are_not_work(start):
    host, endpoint = start()
    assert ended(endpoint, "hello").outcome == "answer"
    assert not [i for i in host.chat()["items"] if i.get("kind") == "tool"]


def test_where_hooks_are_not_proved_a_covered_launch_is_refused_and_names_the_guard(start):
    with pytest.raises(ValueError, match="t.writes covers without asking"):
        start(guard=DENY, systems=())
    _, endpoint = start(systems=())
    assert "interaction-guards" in endpoint.capabilities


def test_an_unproved_macos_launch_names_macos_in_the_refusal(start, monkeypatch):
    monkeypatch.setattr(acp_host, "_system_name", lambda _system: "macOS")
    with pytest.raises(ValueError, match="not proved on macOS"):
        start(guard=DENY, systems=())


def test_a_guard_that_names_no_muse_tool_is_named_and_refuses_nothing(start, capfd):
    other = Guard(name="writes", calls={"claude": ("Write",)}, deny="no")
    _, endpoint = start(guard=other)
    assert ended(endpoint, "hello").outcome == "answer"
    assert "t.writes name no Muse tool" in capfd.readouterr().err


def test_a_guard_that_names_only_acp_kinds_is_said_to_judge_asks_alone(start, capfd):
    start(guard=Guard(name="writes", calls={"acp": ("edit",)}, deny="no"))
    said = capfd.readouterr().err
    assert "t.writes name only ACP kinds of call" in said and "when Muse asks" in said
    assert "name no Muse tool" not in said


def test_a_guard_that_names_a_muse_tool_gets_neither_line(start, capfd):
    start(guard=DENY)
    said = capfd.readouterr().err
    assert "name no Muse tool" not in said and "name only ACP kinds" not in said


def test_a_permission_named_by_id_alone_is_judged_by_its_calls_name(start):
    host, endpoint = start(guard=DENY)
    host.hook_heard = True
    assert '"optionId": "abort"' in ended(endpoint, "ask").answer


def test_a_permission_no_guard_refuses_stays_the_persons(start):
    _, endpoint = start()
    delivery = endpoint.deliver("ask", by="test")
    assert endpoint.wait(delivery.id, "ended", 0.5) is None or endpoint.interactions()
    record = endpoint.interactions()[0]
    assert record["detail"]["rawInput"] == {"path": "w.txt"}
    endpoint.answer_interaction(record["interaction"], {"option": "allow_once"})
    assert "allow_once" in endpoint.wait(delivery.id, "ended", 5).answer


def test_the_mode_is_set_and_read_back(start):
    host, _ = start(mode="allow-all")
    assert json.loads((host.endpoint.dir / "agent.json").read_text())["mode"] == "allowAll"
    with pytest.raises(Exception, match="runs in mode 'onRequest'"):
        start(mode="deny-unmatched", env={"FAKE_MUSE_KEEPS_MODE": "1"})


@pytest.mark.parametrize("own, kept", [("denyUnmatched", "denyUnmatched"),
                                       ("promptUnmatched", "promptUnmatched"),
                                       ("allowAll", "onRequest")])
def test_a_default_mode_never_loosens_the_persons_own(start, own, kept):
    host, _ = start(mode="on-request", keep_stricter=True, env={"FAKE_MUSE_MODE": own})
    assert json.loads((host.endpoint.dir / "agent.json").read_text())["mode"] == kept


def test_windows_starts_the_newest_program_beside_the_script(tmp_path, monkeypatch):
    for n, name in enumerate(("muse-bin-1.0.exe", "muse-bin-2.0.exe")):
        (tmp_path / name).write_text("")
        os.utime(tmp_path / name, (n, n))
    monkeypatch.setattr(muse.sys, "platform", "win32")
    monkeypatch.setattr(muse.shutil, "which", lambda _w, path=None: str(tmp_path / "muse.cmd"))
    assert muse.command({}, {}) == (str(tmp_path / "muse-bin-2.0.exe"), "acp")


def test_a_busy_prompt_is_sent_again_then_refused_with_the_reason(start, monkeypatch):
    monkeypatch.setattr(acp_host, "BUSY_WAITS", (0.02, 0.02))
    _, endpoint = start(env={"FAKE_MUSE_BUSY": "2"})
    assert ended(endpoint, "hello").outcome == "answer"
    _, endpoint = start(env={"FAKE_MUSE_BUSY": "9"})
    delivery = endpoint.deliver("hello", by="test")
    assert endpoint.wait(delivery.id, "ended", 5).reason == "busy-turn"


def test_a_cancel_during_a_busy_wait_ends_the_turn_aborted(start, monkeypatch):
    monkeypatch.setattr(acp_host, "BUSY_WAITS", (30.0,))
    host, endpoint = start(env={"FAKE_MUSE_BUSY": "9"})
    delivery = endpoint.deliver("hello", by="test")
    until = time.monotonic() + 5
    while host._retry is None and time.monotonic() < until:  # noqa: SLF001
        time.sleep(0.01)
    assert host.cancel() == "sent"
    assert endpoint.wait(delivery.id, "ended", 5).outcome == "aborted"


@pytest.mark.parametrize("env, resume, said", [
    ({"FAKE_MUSE_EXIT": "3"}, None, "run `muse login`"),
    ({"FAKE_MUSE_EXIT": "5"}, None, "MUSE_EXPERIMENTAL_ACP"),
    ({}, "m-1", "open in another process")])
def test_a_refused_start_says_why(start, env, resume, said):
    with pytest.raises(Exception, match=said):
        start(env=env, resume=resume)


@pytest.mark.parametrize("method", ["initialize", "session/new"])
def test_a_silent_start_timeout_has_a_plain_reason(start, monkeypatch, method):
    monkeypatch.setattr(acp_host, "STEP_WAIT_S", 1.0)
    with pytest.raises(TimeoutError) as caught:
        start(env={"FAKE_MUSE_NO_ANSWER": method})
    assert str(caught.value) == f"ACP {method} timed out after 1 s"


def test_a_silent_mode_change_at_the_start_has_the_same_plain_reason(start, monkeypatch):
    call = acp_host.Connection.call
    monkeypatch.setattr(acp_host.Connection, "call", lambda conn, method, params=None, *,
                        timeout_s=None: call(conn, method, params, timeout_s=0.5))
    with pytest.raises(TimeoutError) as caught:
        start(mode="allow-all", env={"FAKE_MUSE_NO_ANSWER": "session/set_config_option"})
    assert str(caught.value) == "ACP session/set_config_option timed out after 30 s"


def sent_by(host, monkeypatch):
    """What the host checks and sends, in order: "ping", then each prompt's texts."""
    seen = []
    request, check = host._request, host._check_hook_ping  # noqa: SLF001

    def asked(method, params=None):
        if method == "session/prompt":
            seen.append([block["text"] for block in params["prompt"]])
        return request(method, params)

    monkeypatch.setattr(host, "_request", asked)
    monkeypatch.setattr(host, "_check_hook_ping", lambda: (seen.append("ping"), check())[1])
    return seen


def test_an_agents_slash_stays_plain_text_each_time_a_busy_muse_is_asked(start, monkeypatch):
    monkeypatch.setattr(acp_host, "BUSY_WAITS", (0.02, 0.02))
    host, endpoint = start(env={"FAKE_MUSE_BUSY": "2"}, instructions="the seat")
    seen = sent_by(host, monkeypatch)
    got = endpoint.wait(endpoint.deliver("/review notes", by="comms").id, "ended", 5)
    texts = ["Message from comms:\n\n/review notes", "\n\nthe seat"]
    assert got.outcome == "answer" and [b["text"] for b in json.loads(got.answer)] == texts
    assert seen == ["ping", texts] * 3


def test_the_pages_slash_reaches_muse_as_typed_and_the_instructions_wait(start, monkeypatch):
    host, endpoint = start(instructions="the seat")
    seen = sent_by(host, monkeypatch)
    for text in ("/review", "next"):
        assert endpoint.wait(endpoint.deliver(text, by="page").id, "ended", 5)
    assert seen == ["ping", ["/review"], "ping", ["next", "\n\nthe seat"]]


def test_a_stop_reason_reaches_muse_as_plain_text_after_the_ping_check(start, monkeypatch):
    host, endpoint = start()
    seen = sent_by(host, monkeypatch)
    reasons = iter(["/go on"])
    host.endpoint.on_stop = lambda _facts: next(reasons, None)
    assert ended(endpoint, "hello").outcome == "answer"
    assert seen == ["ping", ["hello"], "ping", ["Message:\n\n/go on"]]


def test_a_prompt_muse_only_ran_a_hook_for_is_told_to_its_sender(start):
    _, endpoint = start(env={"FAKE_MUSE_SILENT": "1"})
    got = ended(endpoint, "hello")
    assert isinstance(got, Lost) and got.reason == acp_host.NO_ANSWER


def test_an_unguarded_turn_ends_once_with_its_reason_and_takes_no_more_prompts(
        start, monkeypatch):
    host, endpoint = start(guard=DENY)
    seen, lost, stops = sent_by(host, monkeypatch), [], []
    tell = host.endpoint.lost
    monkeypatch.setattr(host.endpoint, "lost", lambda *a: (lost.append(a), tell(*a))[1])
    monkeypatch.setattr(host.endpoint, "on_stop", lambda facts: stops.append(facts))
    got = ended(endpoint, "hello")
    assert got.outcome == "error" and "ran none of turns' hooks" in got.error
    assert seen == ["ping", ["hello"]] and not lost and not stops


def test_a_session_found_unguarded_in_a_busy_wait_is_not_asked_again(start, monkeypatch):
    monkeypatch.setattr(acp_host, "BUSY_WAITS", (0.5,))
    host, endpoint = start(guard=DENY, env={"FAKE_MUSE_BUSY": "1"})
    seen = sent_by(host, monkeypatch)
    delivery = endpoint.deliver("hello", by="test")
    until = time.monotonic() + 5
    while host._retry is None and time.monotonic() < until:  # noqa: SLF001
        time.sleep(0.01)
    host._update({"sessionUpdate": "agent_message_chunk",  # noqa: SLF001
                  "content": {"type": "text", "text": "x"}}, session_id=host.session_id)
    got = endpoint.wait(delivery.id, "ended", 5)
    assert got.outcome == "error" and "ran none of turns' hooks" in got.error
    assert seen == ["ping", ["hello"]]


def test_only_sessions_this_host_opened_are_judged_by_its_hooks(start):
    host, _ = start(guard=DENY)
    assert host.owns_session(host.session_id)
    assert not host.owns_session("someone-elses") and not host.owns_session(None)


def test_a_stop_ends_an_agent_that_keeps_running_and_the_hook_server(start, monkeypatch):
    from moxi import proc

    host, endpoint = start(guard=DENY, env={"FAKE_MUSE_OUTLIVE_EOF": "1"})
    agent = proc.ProcId(host.agent_pid, host.agent_started)
    lifeline = host._proc.lifeline  # noqa: SLF001 -- held, so only the host's stop ends it
    monkeypatch.setattr(host._proc, "lifeline", None)  # noqa: SLF001
    began = time.monotonic()
    try:
        endpoint.stop("the test ended")
        assert endpoint.wait_closed(20) and time.monotonic() - began < 30
        assert not proc.alive(agent)
    finally:
        lifeline.close()
    assert not host.hook_server._thread.is_alive()  # noqa: SLF001 -- it serves no more


def launch_of(tmp_path, **env):
    return HookLaunch({"XDG_CONFIG_HOME": str(tmp_path), **env}, str(tmp_path),
                      (("PreToolUse", "ping", 8),))


def settings(tmp_path, **given):
    (tmp_path / "muse").mkdir()
    (tmp_path / "muse" / "settings.json").write_text(json.dumps(given))


def test_the_persons_managed_hooks_and_variables_are_kept(tmp_path):
    own = tmp_path / "own.json"
    own.write_text(json.dumps({"hooks": {"PreToolUse": [{"hooks": ["theirs"]}], "Stop": []}}))
    settings(tmp_path, managed_hooks_path=str(own), managed_hooks_env_vars=["MINE"])
    flags = muse.place(launch_of(tmp_path, MOXI_HOME="/m"))
    table = json.loads((tmp_path / muse.HOOKS_FILE).read_text())["hooks"]
    assert table["PreToolUse"][0] == {"hooks": ["theirs"]} and len(table["PreToolUse"]) == 2
    assert "Stop" in table and not any(f.startswith("hooks") for f in flags)
    assert json.loads(flags[3].partition("=")[2]) == ["MINE", "MOXI_HOME", "XDG_CONFIG_HOME"]


@pytest.mark.parametrize("given, env", [
    ({"managed_hooks_path": "/not/there.json"}, {}),
    ({"managed_hooks_path": "relative.json"}, {}),
    ({"managed_hooks_env_vars": "X"}, {}),
    ({}, {"TBH_MANAGED_HOOKS_PATH": "/x"})])
def test_hooks_that_would_lose_the_persons_own_are_not_placed(tmp_path, given, env):
    settings(tmp_path, **given)
    with pytest.raises(HookUnplaced):
        muse.place(launch_of(tmp_path, **env))


def test_a_cmd_command_has_no_quotes_and_escapes_its_spaces():
    got = form_command([r"C:\My Tools\ping.exe", "PreToolUse"], shell="cmd-bare")
    assert got == r"C:\My^ Tools\ping.exe PreToolUse"
    for word in ('a"b', "50%", "a&b", ""):
        with pytest.raises(ValueError):
            form_command([word], shell="cmd-bare")


@pytest.mark.parametrize("tool, denied", [("write_file", True), ("read_file", False)])
def test_a_ping_with_no_host_refuses_what_a_deny_guard_covers(turns_env, tool, denied):
    table = codex_hooks.refuse_table([SimpleNamespace(
        calls=("write_file",), who=DENY.who, match=None, match_flags="", on_error="deny")])
    got = subprocess.run(
        [sys.executable, "-c", "from moxi_turns.codex_hooks import main; main()",
         "PreToolUse", "--hooks", "nobody-hooks", "--wait-s", "5",
         "--refuse-unanswered", table],
        input=json.dumps({"tool_name": tool, "tool_input": {}, "session_id": "s"}),
        capture_output=True, text=True, timeout=30)
    assert ("deny" in got.stdout) is denied


def test_text_typed_into_a_live_shell_is_read_as_a_command():
    typed = muse.tool_input("bash_input", {"chars": "cd /x && rm *"})
    assert removal.refusal(typed["command"], "muse") == removal.REASON_T_UNWATCHED
    assert muse.tool_input("write_file", {"chars": "a"}) == {"chars": "a"}


def test_moxis_servers_are_noted_where_the_workspace_is_not_trusted():
    assert "trust_cwd" in muse.mcp_note(()) and muse.mcp_note(("--trust-workspace",)) is None


def test_the_doctor_rows_read_contributor_mode_and_change_nothing(tmp_path):
    settings(tmp_path, contributor_mode_enabled=False)
    rows = {name: detail for name, _, detail in
            muse.doctor_rows({"XDG_CONFIG_HOME": str(tmp_path), "PATH": ""})}
    assert "off in Muse's settings" in rows["ACP muse contributor mode"]
    assert "MUSE_EXPERIMENTAL_ACP" in rows["ACP muse switch"]
    assert "without asking Moxi" in rows["ACP muse approvals"]


def test_the_doctor_warns_a_key_only_muse_user(tmp_path):
    rows = {name: (state, detail) for name, state, detail in
            muse.doctor_rows({"XDG_CONFIG_HOME": str(tmp_path), "PATH": "",
                              "META_API_KEY": "secret"})}
    state, detail = rows["ACP muse API key"]
    assert state == "warn" and "key-only account cannot use Muse over ACP" in detail
