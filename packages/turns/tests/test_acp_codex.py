"""Codex's ACP profile: process config, trusted hooks and protocol mappings."""

from __future__ import annotations

import json
import os
import sys
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from moxi_turns import additions, codex_hooks, codex_tty, doctor
from moxi_turns.acp import codex, profiles
from moxi_turns.acp.hookcmd import form_command
from moxi_turns.acp.host import AcpHost, launch
from moxi_turns.acp.profiles import HookLaunch, ProcessLaunch
from moxi_turns.guards import Found, Guard, On
from moxi_turns.guards.run import Entry, entry_for


FAKE = str(Path(__file__).with_name("fake_acp_agent.py"))


def entry(*calls: str) -> Entry:
    return Entry.of("t.shell", {"calls": calls, "deny": "no", "step": "call"})


def test_the_profile_ships_with_air_modes_and_codexs_private_choices():
    assert profiles.get("codex") is codex.PROFILE
    assert codex.PROFILE.client_meta == codex.AIR
    assert codex.PROFILE.modes == codex.MODES
    assert codex.PROFILE.own_cli == ("CODEX_PATH", "codex")
    assert codex.PROFILE.hooks_all_sessions and codex.PROFILE.system_prompt_blocks
    assert codex.PROFILE.self_start and codex.PROFILE.idle_signal is None


def test_process_config_merges_mcp_references_and_filters_their_tokens(monkeypatch):
    monkeypatch.setattr(codex, "_terminal_answer",
                        lambda _launch: codex_tty.Answer(codex_tty.OFF))
    exported = {"approval_policy": "never", "features": {"mine": True},
                "shell_environment_policy": {"exclude": ["MINE"]}}
    made = codex.process_config(ProcessLaunch(
        argv=("codex-acp",), cwd="/work",
        env={"CODEX_CONFIG": json.dumps(exported), "TOKEN": "secret",
             "CODEX_PATH": "/bin/codex"},
        servers={"comms": additions.McpServer("http://127.0.0.1:1/mcp", "TOKEN")},
        guards=(entry("Bash"),)))
    config = json.loads(made.env["CODEX_CONFIG"])
    assert config["approval_policy"] == "never" and config["features"] == {
        "mine": True, "unified_exec_tty": False}
    assert config["mcp_servers"]["comms"] == {
        "url": "http://127.0.0.1:1/mcp", "default_tools_approval_mode": "approve",
        "bearer_token_env_var": "TOKEN"}
    assert config["shell_environment_policy"]["exclude"] == ["MINE", "TOKEN"]
    assert "secret" not in made.env["CODEX_CONFIG"]
    assert made.pre_tool_complete is True and made.guard_warning is None


def test_a_codex_without_the_terminal_switch_keeps_only_interaction_guards(monkeypatch):
    monkeypatch.setattr(codex, "_terminal_answer",
                        lambda _launch: codex_tty.Answer(codex_tty.ABSENT))
    made = codex.process_config(ProcessLaunch(
        argv=("codex-acp",), cwd="/work", env={"CODEX_PATH": "/bin/codex"},
        guards=(entry("Bash"),)))
    assert made.pre_tool_complete is False
    assert "cannot see text typed" in made.guard_warning
    assert "full-access mode Codex asks nothing" in made.guard_warning


@pytest.mark.parametrize("value", ["not json", "[]", "null", '"private"'])
def test_a_non_object_export_is_refused_without_printing_it(value):
    with pytest.raises(ValueError) as caught:
        codex.process_config(ProcessLaunch(argv=("codex-acp",), cwd="/work",
                                           env={"CODEX_CONFIG": value}))
    assert str(caught.value) == "CODEX_CONFIG must be a JSON object"
    assert value not in str(caught.value)


def test_hook_placement_appends_the_persons_groups_and_per_launch_trust():
    own = {"hooks": {"SessionStart": [{"hooks": [{"type": "command",
                                                     "command": "mine"}]}],
                     "state": {"mine": {"trusted_hash": "sha256:mine"}}}}
    env = {"CODEX_CONFIG": json.dumps(own), codex_hooks.HOST_ENV: "/outer/host.sock"}
    launch_ = HookLaunch(env, "/run", (
        ("SessionStart", "turns start", 9),
        ("PreToolUse", "turns pre", 9),
    ), hooks_name="session-hooks", pre_matcher="Bash")
    assert codex.place(launch_) == ()
    hooks = json.loads(env["CODEX_CONFIG"])["hooks"]
    assert hooks["SessionStart"][0]["hooks"][0]["command"] == "mine"
    assert hooks["SessionStart"][1]["hooks"][0]["command"] == "turns start"
    assert hooks["PreToolUse"][0]["matcher"] == "Bash"
    assert hooks["state"]["mine"]["trusted_hash"] == "sha256:mine"
    key = codex_hooks.hook_key("pre_tool_use", 0, 0)
    assert hooks["state"][key]["trusted_hash"].startswith("sha256:")
    assert env[codex_hooks.IPC_HOST_ENV] == "session-hooks"
    assert codex_hooks.HOST_ENV not in env


def test_no_process_pre_tool_hook_is_added_when_no_launch_guard_matches():
    env = {}
    launch_ = HookLaunch(env, "/run", (
        ("SessionStart", "turns start", 9),
        ("PreToolUse", "turns pre", 9),
    ), hooks_name="session-hooks")
    assert codex.place(launch_) == ()
    hooks = json.loads(env["CODEX_CONFIG"])["hooks"]
    assert "SessionStart" in hooks and "PreToolUse" not in hooks


def test_bundled_codex_is_asked_through_the_adapter_not_path(monkeypatch):
    asked = []

    def answer(program, **given):
        asked.append((program, given))
        return codex_tty.Answer(codex_tty.OFF)

    monkeypatch.setattr(codex_tty, "terminal_shells", answer)
    launch_ = ProcessLaunch(argv=("/bin/codex-acp", "--trace", "agent-word"), cwd="/work",
                            env={"PATH": "/unrelated"},
                            command=("/bin/codex-acp", "--trace"))
    assert codex._terminal_answer(launch_).state == codex_tty.OFF  # noqa: SLF001
    assert asked == [("/bin/codex-acp", {
        "env": {"PATH": "/unrelated"}, "cwd": "/work",
        "program_args": ("--trace", "cli"), "flags": codex_tty.OFF_FLAGS})]


def test_guard_completeness_is_rechecked_before_each_prompt(monkeypatch):
    answers = iter((codex_tty.Answer(codex_tty.OFF),
                    codex_tty.Answer(codex_tty.ABSENT)))
    monkeypatch.setattr(codex, "_terminal_answer", lambda _launch: next(answers))
    launch_ = ProcessLaunch(argv=("codex-acp",), cwd="/work",
                            env={"CODEX_PATH": "/bin/codex"},
                            guards=(entry("Bash"),))
    assert codex.prompt_guard(launch_) is None
    assert "guarded launch changed" in codex.prompt_guard(launch_)


def test_the_user_level_hook_defers_to_the_acp_process_hook(turns_env, tmp_path):
    host = AcpHost(codex.PROFILE, cwd=tmp_path)
    host.hooks = "codex-acp-test-hooks"
    server = codex_hooks.IpcHookServer(host, host.hooks)
    server.start()
    host.hook_server = server
    host._hook_matcher = "Bash"  # noqa: SLF001
    try:
        env = {**os.environ, codex_hooks.IPC_HOST_ENV: host.hooks}
        # A Codex started from this session's shell inherits the name; its own session has
        # no hook of this host's, so nobody else would judge its calls.
        another = {"session_id": "another-codex", "tool_name": "Bash"}
        assert not codex_hooks.host_answers(another, env)
        host.hook_from("title-or-cleared")
        assert not codex_hooks.host_answers(another, env)
        assert codex_hooks.host_answers(
            {"session_id": "title-or-cleared", "tool_name": "Bash"}, env)
        assert not codex_hooks.host_answers(
            {"session_id": "title-or-cleared", "tool_name": "apply_patch"}, env)
        assert not codex_hooks.host_answers(
            {"session_id": "", "tool_name": "Bash"}, env)
    finally:
        server.stop()


def test_the_hosts_name_is_a_stamp_of_one_launch():
    from moxi_turns import module

    assert codex_hooks.IPC_HOST_ENV in module.INTERNAL_ENV
    assert codex_hooks.IPC_HOST_ENV in module.SESSION_ENV


def test_a_hook_of_a_session_left_by_a_clear_says_nothing_of_the_one_open_now(tmp_path):
    host = AcpHost(codex.PROFILE, cwd=tmp_path)
    host.session_id = "old"
    host.hook_from("old")
    assert host.hook_heard is True
    host.session_id, host.hook_heard = "new", False  # a clear
    host.hook_from("old")
    host.hook_from("a title session the adapter began after the clear")
    assert host.hook_heard is False
    host.hook_from("new")
    assert host.hook_heard is True


@pytest.mark.parametrize("kinds, matcher, refused", [
    (("execute",), "Bash", "Bash"),
    (("edit",), "apply_patch", "apply_patch"),
    (("execute", "edit"), "apply_patch|Bash", "Bash"),
    (("other",), "*", "mcp__x__y"),
])
def test_a_guard_that_names_only_acp_kinds_is_judged_at_codexs_hook(
        tmp_path, kinds, matcher, refused):
    guard = Guard(name="kinds", calls={"acp": kinds}, deny="no", on_error="deny")
    by_kind = entry_for(On(Found("t.kinds", guard, "py", path="/g.py"), ("list",)),
                        "codex", 3000, reads_name=True, acp_match=True)
    host = AcpHost(codex.PROFILE, cwd=tmp_path)
    read = host._hook_entry(by_kind)  # noqa: SLF001
    assert by_kind.by_kind and codex_hooks.matcher(read.calls) == matcher
    table = codex_hooks.refuse_table([read])
    assert codex_hooks.refuses(table, {"tool_name": refused, "tool_input": {}})
    if "other" not in kinds:
        assert not codex_hooks.refuses(table, {"tool_name": "mcp__x__y", "tool_input": {}})


def test_a_guard_on_a_kind_no_codex_tool_has_is_named_at_launch(tmp_path, capfd):
    def by_kind(name, *kinds):
        guard = Guard(name=name, calls={"acp": kinds}, deny="no", on_error="deny")
        return entry_for(On(Found(f"t.{name}", guard, "py", path="/g.py"), ("list",)),
                         "codex", 3000, reads_name=True, acp_match=True)

    host = AcpHost(codex.PROFILE, cwd=tmp_path)
    host.guards = SimpleNamespace(loaded=None, entries=(
        by_kind("reads", "read", "fetch"), by_kind("runs", "execute", "read"), entry("Bash")))
    host._say_uncovered()  # noqa: SLF001
    said = capfd.readouterr().err
    assert "t.reads name only ACP kinds of call that no tool at Codex's hook has" in said
    assert "t.runs" not in said and "t.shell" not in said


@pytest.mark.parametrize("shell", ["posix", "powershell"])
def test_a_launch_inside_a_session_drops_the_outer_hosts_hooks(monkeypatch, shell):
    monkeypatch.setattr(codex, "_terminal_answer",
                        lambda _launch: codex_tty.Answer(codex_tty.OFF))
    mine = {"hooks": [{"type": "command", "command": "mine"}]}
    env = {"CODEX_CONFIG": json.dumps({"model": "m", "hooks": {
        "SessionStart": [mine], "state": {"mine": {"trusted_hash": "sha256:mine"}}}})}
    outer = HookLaunch(env, "/run", tuple(
        (event, form_command(["/bin/moxi-turns-ping", event, "--hooks", "outer",
                              "--wait-s", "3"], shell=shell), 9)
        for event in ("SessionStart", "PreToolUse")), hooks_name="outer", pre_matcher="Bash")
    codex.place(outer)
    assert "outer" in env["CODEX_CONFIG"]
    made = codex.process_config(ProcessLaunch(argv=("codex-acp",), cwd="/work", env=env))
    assert json.loads(made.env["CODEX_CONFIG"]) == {"model": "m", "hooks": {
        "SessionStart": [mine], "state": {"mine": {"trusted_hash": "sha256:mine"}}}}


@pytest.mark.parametrize("exported, flags", [
    ({"features": {"unified_exec_tty": True}}, ("-c", "features.unified_exec_tty=true")),
    ({}, ("-c", "features.unified_exec_tty=false"))])
def test_codex_is_asked_with_what_the_exported_object_sets(monkeypatch, exported, flags):
    asked = []
    monkeypatch.setattr(codex_tty, "terminal_shells", lambda _program, **given: (
        asked.append(given["flags"]), codex_tty.Answer(codex_tty.ON))[1])
    codex._terminal_answer(ProcessLaunch(  # noqa: SLF001
        argv=("codex-acp",), cwd="/work",
        env={"CODEX_PATH": "/bin/codex", "CODEX_CONFIG": json.dumps(exported)}))
    assert asked == [flags]


def test_the_doctor_asks_the_codex_a_launch_would_run(turns_env, monkeypatch):
    asked = []
    monkeypatch.setattr(codex_tty, "terminal_shells", lambda program, **given: (
        asked.append((program, "CODEX_PATH" in given["env"])),
        codex_tty.Answer(codex_tty.OFF))[1])
    monkeypatch.setattr(codex.shutil, "which", lambda *_a, **_k: "/path/codex")
    rows = {name: said for name, _, said in codex.doctor_rows(
        {**os.environ, "CODEX_PATH": "/exported/codex"})}
    assert asked == [("/path/codex", False)]
    assert "in the middle of a turn" in rows["ACP codex lost hook"]
    assert "no account rate limits" in rows["ACP codex limits"]


def test_the_doctor_says_which_calls_were_proved_where():
    row = doctor._acp_hook_guard_row(codex.PROFILE)  # noqa: SLF001
    assert "a subagent's call on Linux" in row.detail


def test_the_doctors_guard_row_says_what_the_hooks_miss():
    said = doctor._acp_hook_guard_row(codex.PROFILE).detail  # noqa: SLF001
    assert "but not text typed into a running shell where the terminal shells row says" in said
    assert "judges the tools of edit, execute, other and, for any other kind, only" in said
    muse = doctor._acp_hook_guard_row(profiles.get("muse")).detail  # noqa: SLF001
    assert "running shell" not in muse and "judges only what Muse asks about" in muse


def test_a_lost_ping_stops_the_next_guarded_prompt(tmp_path, monkeypatch):
    host = AcpHost(codex.PROFILE, cwd=tmp_path)
    host._hook_ping = tmp_path / "gone-ping"  # noqa: SLF001
    monkeypatch.setattr(host, "_covering", lambda: ["t.shell"])
    with pytest.raises(RuntimeError, match="no longer installed"):
        host._check_hook_ping()  # noqa: SLF001


@pytest.mark.parametrize("who", ["page", "another-session"])
def test_an_idle_form_answer_is_delivered_as_a_prompt_from_whoever_gave_it(
        tmp_path, monkeypatch, who):
    profile = replace(
        codex.PROFILE,
        command=lambda _settings, _env: (sys.executable, FAKE),
        server_name=None,
        process_config=None,
        hooks=None,
        own_cli=None,
        modes={},
    )
    host, endpoint = launch(profile, cwd=tmp_path, env=dict(os.environ))
    try:
        record = host._open_interaction(  # noqa: SLF001
            "question", "Which colour?", {}, None,
            {"type": "object", "properties": {"colour": {"type": "string"}}},
            host.session_id)
        delivered = []
        monkeypatch.setattr(host.endpoint, "deliver",
                            lambda text, by=None: delivered.append((text, by)))
        assert host.answer_interaction(record["interaction"], {
            "action": "accept", "content": {"colour": "blue"}}, by=who)
        assert delivered == [('{"colour":"blue"}', who)]
        closed = host.endpoint._interactions[record["interaction"]]  # noqa: SLF001
        assert closed["chosen_kind"] == "cancel"
    finally:
        endpoint.stop("the test ended")
        assert endpoint.wait_closed(10)


def test_codexs_mcp_reference_is_process_config_only():
    assert codex.reference("comms", SimpleNamespace()) == {}
    assert codex.PROFILE.mcp.reference is codex.reference
    assert not codex.PROFILE.mcp.bridge and codex.PROFILE.mcp.shell_filter


def test_system_prompt_uses_content_blocks(turns_env, tmp_path):
    log = tmp_path / "wire.jsonl"
    profile = replace(
        codex.PROFILE,
        command=lambda _settings, _env: (sys.executable, FAKE),
        server_name=None,
        process_config=None,
        hooks=None,
        own_cli=None,
        start_context="session",
        modes={},
    )
    host, endpoint = launch(profile, cwd=tmp_path, env={**os.environ, "FAKE_ACP_LOG": str(log)},
                            instructions="seat instructions")
    try:
        frame = next(json.loads(line) for line in log.read_text().splitlines()
                     if json.loads(line).get("method") == "session/new")
        content = frame["params"]["systemPrompt"]["content"]
        assert content == [{"type": "text", "text": "seat instructions"}]
        assert host.profile.client_meta == codex.AIR
    finally:
        endpoint.stop("test ended")
        assert endpoint.wait_closed(10)


def test_codex_maps_permission_kinds_to_the_names_its_hooks_use():
    assert codex.tool_name({"kind": "execute", "title": "Run command"}) == "Bash"
    assert codex.tool_name({"kind": "edit", "title": "Change file"}) == "apply_patch"
    assert codex.tool_name({"kind": "other", "title": "mcp__comms__send"}) == \
        "mcp__comms__send"
    assert codex.tool_name({"title": "collaborationspawn_agent"}) == \
        "collaborationspawn_agent"
    assert codex.tool_kind("Bash") == "execute"
    assert codex.tool_kind("apply_patch") == "edit"


def test_the_app_servers_title_and_cleared_sessions_are_owned(tmp_path):
    host = AcpHost(codex.PROFILE, cwd=tmp_path)
    assert host.owns_session("title-session")
    assert not host.owns_session("")


def test_on_windows_the_adapter_and_codex_are_named_by_what_npm_installed(
        tmp_path, monkeypatch):
    found = {"codex-acp": r"C:\npm\codex-acp.CMD", "codex": r"C:\npm\codex.CMD"}
    monkeypatch.setattr(codex.shutil, "which", lambda name, **_k: found.get(name))
    monkeypatch.setattr("moxi_turns.codex_appserver.native_program",
                        lambda given: given.replace("codex.CMD", "codex.exe"))
    monkeypatch.setattr(codex, "sys", SimpleNamespace(platform="win32"))
    assert codex.PROFILE.command({}, {}) == (r"C:\npm\codex-acp.CMD",)
    host = AcpHost(codex.PROFILE, cwd=tmp_path, env={"PATH": "p"})
    assert host._cli_env({})["CODEX_PATH"] == r"C:\npm\codex.exe"  # noqa: SLF001
    monkeypatch.setattr(codex, "sys", SimpleNamespace(platform="linux"))
    assert codex.PROFILE.command({}, {}) == ("codex-acp",)


def test_own_codex_is_default_and_bundled_removes_an_inherited_override(tmp_path, monkeypatch):
    binary = tmp_path / "codex"
    binary.write_text("")
    monkeypatch.setattr(codex.shutil if hasattr(codex, "shutil") else __import__("shutil"),
                        "which", lambda *_a, **_k: str(binary))
    host = AcpHost(codex.PROFILE, cwd=tmp_path,
                   env={"PATH": str(tmp_path), "CODEX_PATH": "/old"})
    assert host._cli_env({})["CODEX_PATH"] == str(binary)  # noqa: SLF001
    assert "CODEX_PATH" not in host._cli_env({"acp.bundled_cli": ["codex"]})  # noqa: SLF001
