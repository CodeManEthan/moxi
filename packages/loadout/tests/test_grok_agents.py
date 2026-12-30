"""An agent file for Grok: the names it may hold, and what of the source doesn't hold there."""

from __future__ import annotations

import re

import loadout_kit as kit
import pytest
import yaml

from moxi_loadout import convert, grok_agents, harness, hook_reach, install, stores, takes

MCP = ["search_tool", "use_tool"]


def grok(extra=None, **fields):
    made = convert.grok("helper", {"name": "helper", "description": "Helps.", **fields},
                        "Be kind.\n", extra)
    head, _, body = made.text.removeprefix("---\n").partition("\n---\n")
    assert body == "\nBe kind.\n"
    return made, yaml.safe_load(head)


def hook(event: str, matcher: str = "Bash", **more) -> dict:
    return {event: [{"matcher": matcher,
                     "hooks": [{"type": "command", "command": "guard", **more}]}]}


def test_an_agent_without_limits_gets_none():
    made, keys = grok(model="opus", color="red", tools="*")
    assert keys == {"name": "helper", "description": "Helps."}
    assert made.notes == ["dropped model", "dropped color"] and made.partly == ""


@pytest.mark.parametrize("tools, written, left_out", [
    ("Read, Grep, Glob", ["read_file", "grep", "list_dir"], []),
    ("Read, Edit, Write, Bash", ["read_file", "search_replace", "write", "run_terminal_cmd"], []),
    ("Read, Bash(git:*)", ["read_file"], ["left out Bash(git:*)"]),
    ("Read, Bsh, Agent, Skill", ["read_file"],
     ["left out Bsh", "left out Agent", "left out Skill"]),
    ("Read, Monitor", ["read_file"], ["left out Monitor"]),
    ("Read, Bash, Monitor", ["read_file", "run_terminal_cmd", "monitor"], []),
])
def test_a_list_of_allowed_tools_holds_only_names_grok_takes(tools, written, left_out):
    made, keys = grok(tools=tools)
    assert keys["tools"] == written and keys["disallowedTools"] == MCP
    assert (made.notes, made.partly) == (left_out, "")


@pytest.mark.parametrize("tools", ["Bash(git:*)", "", "Skill", ["NotATool"]])
def test_a_list_with_nothing_left_is_never_written_empty(tools):
    made, keys = grok(tools=tools)
    assert keys["tools"] == ["read_file"]
    assert made.partly == "nothing in grok takes Read away from it" and not made.mendable


@pytest.mark.parametrize("denied, written, partly", [
    ("Write", ["write"], ""),
    ("Bash(git:*)", ["run_terminal_command", "monitor"], ""),
    ("Monitor", ["monitor"], ""),
    ("mcp__*", MCP, ""),
    ("Bash, TaskOutput", ["run_terminal_command", "monitor"], ""),
    ("TaskOutput", None, "nothing in grok takes TaskOutput away from it"),
    ("NotebookEdit", None, "nothing in grok takes NotebookEdit away from it"),
    ("Bsh", None, "nothing in grok takes Bsh away from it"),
])
def test_a_denied_tool_is_denied_whole_by_groks_name(denied, written, partly):
    made, keys = grok(disallowedTools=denied)
    assert keys.get("disallowedTools") == written and "tools" not in keys
    assert made.partly == partly


@pytest.mark.parametrize("fields, servers", [
    ({"tools": "Read, mcp__docs__*, mcp__web"}, {"named": ["docs", "web"]}),
    ({"tools": "Read, mcp__docs, mcp__web__get"}, {"named": ["docs"]}),
    ({"tools": "Read, mcp__docs, mcp__web", "disallowedTools": "mcp__web__get"},
     {"named": ["docs"]}),
    ({"tools": "Read, mcp__*"}, None),
    ({"tools": "Read, mcp__*", "disallowedTools": "mcp__web"}, {"except": ["web"]}),
    ({"disallowedTools": "mcp__web__get"}, {"except": ["web"]}),
])
def test_whole_servers_are_named(fields, servers):
    made, keys = grok(**fields)
    assert keys.get("mcpInheritance") == servers
    assert "disallowedTools" not in keys
    assert set(MCP) <= set(keys.get("tools", MCP)) and made.partly == ""


@pytest.mark.parametrize("fields", [
    {"tools": "Read, mcp__docs__get"},
    {"tools": "Read, mcp__docs", "disallowedTools": "mcp__docs__get"},
    {"disallowedTools": "mcp__d*"},
])
def test_no_server_is_named_that_the_source_only_allows_in_part(fields):
    made, keys = grok(**fields)
    assert "mcpInheritance" not in keys and keys["disallowedTools"] == MCP
    assert made.partly == ""


@pytest.mark.parametrize("fields, tools, denied", [
    ({"tools": "Edit, Bash"}, ["run_terminal_cmd"], MCP),
    ({"tools": "Edit"}, ["read_file"], MCP),
    ({"disallowedTools": "Read"}, None, ["read_file", "search_replace"]),
])
def test_an_agent_grok_wouldnt_start_is_never_written(fields, tools, denied):
    made, keys = grok(**fields)
    assert (keys.get("tools"), keys["disallowedTools"]) == (tools, denied)
    assert "it can't edit files there" in made.partly and made.mendable


def test_what_follows_a_command_is_never_denied_beside_the_shell():
    denied = {"disallowedTools": ["kill_command_or_subagent", "grep"]}
    assert grok(denied)[1]["disallowedTools"] == ["grep"]


def test_a_worktree_holds_and_a_mode_doesnt():
    made, keys = grok(isolation="worktree", permissionMode="plan")
    assert keys["isolation"] == "worktree" and "permissionMode" not in keys
    assert made.partly == "permissionMode: plan doesn't hold in grok"
    assert "isolation: other doesn't hold" in grok(isolation="other")[0].partly


@pytest.mark.parametrize("event", ["PreToolUse", "PostToolUse", "Stop", "SubagentStop"])
def test_an_agents_own_hooks_stay_with_the_time_claude_gives_them(event, monkeypatch):
    monkeypatch.setenv("GROK_SHELL", "bash")
    made, keys = grok(hooks=hook(event))
    assert keys["hooks"] == hook(event, timeout=600)
    assert ("tool_name" in made.partly) == (event in hook_reach.TOOL_EVENTS)
    assert grok(hooks=hook(event, timeout=9))[1]["hooks"] == hook(event, timeout=9)


@pytest.mark.parametrize("hooks, named", [
    (hook("PostToolUseFailure"), "a hook on PostToolUseFailure"),
    (hook("UserPromptSubmit"), "a hook on UserPromptSubmit"),
    (hook("PreToolUse", **{"if": "Bash(rm:*)"}), "a hook with its own if"),
    (hook("PreToolUse", type="prompt"), "a prompt hook"),
    (hook("PreToolUse", "Monitor|Bash"), "a hook for Monitor calls"),
    (hook("PreToolUse", "TaskCreate"), "a hook for TaskCreate calls"),
    (hook("PreToolUse", "("), "a hook on ("),
    ({"PreToolUse": "guard"}, "hooks"),
    (["guard"], "hooks"),
])
def test_a_hook_that_doesnt_hold_is_named(hooks, named, monkeypatch):
    monkeypatch.setenv("GROK_SHELL", "bash")
    made, keys = grok(hooks=hooks)
    assert f"{named} doesn't hold in grok" in made.partly and "hooks" in keys


@pytest.mark.parametrize("matcher", ["", "*", ".*", "Bash", "Bash|PowerShell", "Edit|Write",
                                     "mcp__docs__get", "Agent"])
def test_a_matcher_that_finds_groks_tools_is_enough(matcher, monkeypatch):
    monkeypatch.setenv("GROK_SHELL", "bash")
    made, _ = grok(hooks=hook("PreToolUse", matcher))
    assert "tool_name" in made.partly and "doesn't hold" not in made.partly


def test_a_hook_for_a_tool_the_agent_lacks_misses_nothing(monkeypatch):
    monkeypatch.setenv("GROK_SHELL", "bash")
    made, _ = grok(tools="Read", hooks=hook("PreToolUse", "Monitor"))
    assert "tool_name" in made.partly and "Monitor calls" not in made.partly


@pytest.mark.parametrize("platform, env, warns", [
    ("darwin", {}, False),
    ("linux", {}, False),
    ("win32", {}, True),
    ("win32", {"GROK_SHELL": "powershell"}, True),
    ("win32", {"GROK_SHELL": "bash"}, False),
])
def test_windows_command_hooks_name_the_shell_without_changing_the_file(platform, env, warns):
    fields = {"hooks": hook("PreToolUse")}
    kept = grok_agents.keep(fields, {}, platform=platform, env=env)
    assert kept.keys == grok_agents.keep(fields, {}, platform="linux", env={}).keys
    assert "tool_name" in kept.partly
    assert ("PowerShell on Windows. Set GROK_SHELL=bash to use Git Bash" in kept.partly) == warns
    assert kept.mendable == warns


def test_windows_hook_shell_reason_keeps_the_event_if_and_matcher_reasons():
    hooks = {
        **hook("PreToolUse", "Bash|Monitor", **{"if": "Bash(git:*)"}),
        **hook("PostToolUseFailure"),
    }
    kept = grok_agents.keep({"hooks": hooks}, {}, platform="win32", env={})
    assert all(part in kept.partly for part in
               ("PowerShell", "tool_name", "PostToolUseFailure", "its own if", "Monitor calls"))
    assert kept.mendable


@pytest.mark.parametrize("event", hook_reach.TOOL_EVENTS)
@pytest.mark.parametrize("platform", ["linux", "darwin", "win32"])
@pytest.mark.parametrize("own", [False, True], ids=["frontmatter", "grok-key"])
def test_tool_hooks_report_groks_names(event, platform, own):
    written = hook(event, "Bash|Read")
    fields = {"hooks": written}
    kept = grok_agents.keep({} if own else fields, fields if own else {},
                            platform=platform, env={"GROK_SHELL": "bash"})
    assert "Grok sends its own tool names in tool_name" in kept.partly
    assert "read_file" in kept.partly and "run_terminal_command" in kept.partly
    assert "grep" not in kept.partly
    assert not kept.mendable
    if own:
        assert kept.keys["hooks"] == written


@pytest.mark.parametrize("matcher, payload_name", [
    ("mcp__own__ping", "own__ping"),
    ("Bash|mcp__own_docs-api__read_doc-file", "own_docs-api__read_doc-file"),
])
@pytest.mark.parametrize("own", [False, True], ids=["frontmatter", "grok-key"])
def test_mcp_tool_hooks_name_the_tool_grok_sends(matcher, payload_name, own):
    written = hook("PreToolUse", matcher)
    fields = {"hooks": written}
    kept = grok_agents.keep({} if own else fields, fields if own else {},
                            platform="linux", env={})
    assert f"Add Grok's names such as {payload_name}" in kept.partly
    assert "doesn't hold" not in kept.partly
    assert kept.keys["hooks"] == (written if own else hook("PreToolUse", matcher, timeout=600))


@pytest.mark.parametrize("matcher, wait_named, search_named", [
    ("", True, True),
    ("*", True, True),
    (".*", True, True),
    (".+", True, True),
    ("^.*$", True, True),
    (".*_.*", True, True),
    ("Bash|.*", True, True),
    ("search.*|wait.*", True, True),
    ("wait.*", True, False),
    (".*tool.*", False, True),
    ("search_tool", False, True),
    ("wait_commands_or_subagents", True, False),
    ("BashOutput", False, False),
    ("Bash", False, False),
    ("mcp__own__ping", False, False),
])
@pytest.mark.parametrize("with_shell", [True, False], ids=["with-shell", "without-shell"])
def test_broad_hooks_name_wait_and_search_tools_grok_sends(matcher, wait_named, search_named,
                                                          with_shell):
    written = hook("PreToolUse", matcher)
    fields = {"hooks": written}
    if not with_shell:
        fields["tools"] = "Read, mcp__*"
    kept = grok_agents.keep(fields, {}, platform="linux", env={})
    words = _named_payloads(kept.partly)
    assert ("wait_commands_or_subagents" in words) == (wait_named and with_shell)
    assert ("search_tool" in words) == search_named
    assert "use_tool" not in words
    assert "doesn't hold" not in kept.partly


def _named_payloads(partly: str) -> set[str]:
    found = re.search(r"such as ([^.]+)", partly)
    return set(found[1].replace(",", "").split()) if found else set()


def test_broad_hook_names_no_search_tool_the_agent_is_denied():
    written = hook("PreToolUse", "*")
    kept = grok_agents.keep({"hooks": written, "disallowedTools": "mcp__*"}, {},
                            platform="linux", env={})
    words = _named_payloads(kept.partly)
    assert "search_tool" not in words and "use_tool" not in words
    assert "wait_commands_or_subagents" in words


@pytest.mark.parametrize("matcher", [None, "*", ".*", "mcp__own_docs-api__.*"])
def test_mcp_tool_hooks_describe_the_payload_for_broad_matchers(matcher):
    written = hook("PreToolUse", matcher or "")
    if matcher is None:
        del written["PreToolUse"][0]["matcher"]
    kept = grok_agents.keep({"hooks": written}, {}, platform="linux", env={})
    assert "Grok sends MCP tools as server__tool in tool_name" in kept.partly
    assert "use_tool" not in _named_payloads(kept.partly)
    assert ("search_tool" in _named_payloads(kept.partly)) == (matcher != "mcp__own_docs-api__.*")
    assert "doesn't hold" not in kept.partly


@pytest.mark.parametrize("matcher, payload_name, caveat", [
    ("BashOutput", "get_command_or_subagent_output",
     "The BashOutput matcher did not start the hook for wait_commands_or_subagents"),
    ("TaskStop", "kill_command_or_subagent", ""),
    ("TaskOutput", "get_command_or_subagent_output",
     "The TaskOutput matcher is unverified in Grok"),
    ("KillShell", "kill_command_or_subagent", "The KillShell matcher is unverified in Grok"),
    ("BashOutput|TaskStop", "get_command_or_subagent_output, kill_command_or_subagent",
     "The BashOutput matcher did not start the hook for wait_commands_or_subagents"),
])
def test_command_followup_hooks_name_observed_payloads(matcher, payload_name, caveat):
    written = hook("PreToolUse", matcher)
    kept = grok_agents.keep({"hooks": written}, {}, platform="linux", env={})
    assert f"Add Grok's names such as {payload_name}" in kept.partly
    assert "doesn't hold" not in kept.partly
    if caveat:
        assert caveat in kept.partly
    else:
        assert "wait_commands_or_subagents" not in kept.partly
    assert kept.keys["hooks"] == hook("PreToolUse", matcher, timeout=600)


def test_windows_finds_a_command_after_a_prompt_in_an_own_hook_group():
    [group] = hook("Stop")["Stop"]
    group["hooks"].insert(0, {"type": "prompt", "prompt": "Check the result."})
    extra = {"hooks": {"Stop": group}}
    kept = grok_agents.keep({}, extra, platform="win32", env={})
    assert "PowerShell" in kept.partly and "tool_name" not in kept.partly
    assert kept.mendable and kept.keys["hooks"] == extra["hooks"]


def test_windows_shell_warning_needs_a_command_in_the_written_hooks():
    kept = grok_agents.keep({"hooks": hook("Stop", type="prompt")}, {}, platform="win32", env={})
    assert "PowerShell" not in kept.partly and not kept.mendable
    extra = {"hooks": hook("Stop")}
    kept = grok_agents.keep({}, extra, platform="win32", env={})
    assert "PowerShell" in kept.partly and kept.mendable
    assert kept.keys["hooks"] == extra["hooks"]


def test_the_items_own_keys_come_last_and_what_they_name_is_the_persons_choice():
    own = {"tools": ["read_file", "run_terminal_cmd"], "model": "grok-x", "name": "other"}
    made, keys = grok(own, tools="Read", isolation="worktree")
    assert keys["tools"] == own["tools"] and keys["model"] == "grok-x"
    assert keys["name"] == "helper" and keys["isolation"] == "worktree"
    assert keys["disallowedTools"] == MCP and made.partly == ""
    assert "disallowedTools" not in grok({"mcpInheritance": "all"}, tools="Read")[1]
    assert grok({"permissionMode": "default"}, permissionMode="plan")[0].partly == ""


@pytest.mark.parametrize("own, named", [
    ({"tools": ["read_file", "run_terminal_command"]}, "by the name run_terminal_command"),
    ({"tools": "read_file, Bash(git:*)"}, "by the name Bash(git:*)"),
    ({"capabilityMode": "read-only"}, "its capabilityMode gives it tools"),
    ({"disallowedTools": []}, "nothing in grok takes MCP tools away from it"),
])
def test_an_own_key_that_undoes_the_limits_is_said(own, named):
    assert named in grok(own, tools="Read")[0].partly


@pytest.mark.parametrize("text", ["use when: broken: yes", "1e3", "a\u2028b", 'say "x" # y', "é"])
def test_a_description_is_text_whatever_it_holds(text):
    assert grok(description=text)[1]["description"] == text


def test_every_name_a_file_may_hold_is_a_tool_of_its_own():
    whole = [tool.allowed_by for tool in takes.GROK_TOOLS if tool.allowed_by and not tool.part]
    assert len(whole) == len(set(whole))
    assert all(tool.denied_by for tool in takes.GROK_TOOLS)


# -- installed -----------------------------------------------------------------------------

@pytest.fixture
def loadout(loadout_dir):
    kit.configure(loadout_dir)
    kit.agent(loadout_dir / "agents" / "helper.md", "helper", "tools: Read, Bash(git:*)\n")
    kit.use_grok()
    kit.manifest(loadout_dir, '[user]\nagents = ["helper"]\n')
    return loadout_dir


def _row(outcome):
    return next(r for r in outcome.rows if (r.kind, r.harness) == ("agent", "grok"))


def _placed():
    return harness.home("grok") / "agents" / "helper.md"


def test_grok_gets_a_made_file_under_the_same_name(loadout):
    outcome = install.install()
    assert (outcome.code, _row(outcome).state) == (0, "ok"), outcome.text()
    assert kit.placed(_placed(), stores.generated_dir() / "grok" / "helper.md")
    assert 'tools: ["read_file"]' in _placed().read_text(encoding="utf-8")
    assert _row(install.status()).state == "ok"


@pytest.mark.parametrize("tools, written", [
    ("Bash", ["run_terminal_cmd"]),
    ("Read, Bash", ["read_file", "run_terminal_cmd"]),
])
@pytest.mark.parametrize("denied", [
    "BashOutput", "KillShell", "TaskOutput", "TaskStop",
    "BashOutput, KillShell, TaskOutput, TaskStop",
])
def test_grok_shell_allowlist_excludes_command_followups(loadout, tools, written, denied):
    kit.agent(loadout / "agents" / "helper.md", "helper",
              f"tools: {tools}\ndisallowedTools: {denied}\n")
    for outcome in (install.install(), install.status()):
        row = _row(outcome)
        assert row.state == "ok", row.reason
    head, _, _ = _placed().read_text(encoding="utf-8").removeprefix("---\n").partition("\n---\n")
    keys = yaml.safe_load(head)
    assert keys["tools"] == written
    assert keys["disallowedTools"] == MCP


@pytest.mark.parametrize("denied", ["BashOutput", "KillShell", "TaskOutput", "TaskStop"])
def test_grok_reports_denied_command_followups_without_an_allowlist(loadout, denied):
    kit.agent(loadout / "agents" / "helper.md", "helper", f"disallowedTools: {denied}\n")
    for outcome in (install.install(), install.status()):
        row = _row(outcome)
        assert row.state == "partly" and not row.mendable
        assert row.reason == f"nothing in grok takes {denied} away from it"
    head, _, _ = _placed().read_text(encoding="utf-8").removeprefix("---\n").partition("\n---\n")
    assert yaml.safe_load(head) == {"name": "helper", "description": "An agent."}


def test_an_agent_without_a_description_is_blocked_and_what_stands_stays(loadout):
    install.install()
    before = _placed().read_bytes()
    source = loadout / "agents" / "helper.md"
    source.write_text("---\nname: helper\n---\nYou help.\n", encoding="utf-8")
    row = _row(install.install())
    assert row.state == "blocked" and "add one to its frontmatter" in row.reason
    assert _placed().read_bytes() == before
    kit.manifest(loadout, '[user]\nagents = ["helper"]\n'
                          '[agent.helper.grok]\ndescription = "Helps."\n')
    assert _row(install.install()).state == "ok"


def test_an_agent_taken_out_goes(loadout):
    install.install()
    kit.manifest(loadout, "[user]\n")
    install.install()
    assert not _placed().exists()
