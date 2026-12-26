"""What an agent's source allows, and what it ends up with beyond that in a harness."""

from __future__ import annotations

import pytest

from moxi_loadout import limits, takes


def left_in(harness: str, **fields) -> list[str]:
    """What an agent whose frontmatter holds `fields` has beyond its source in `harness`,
    when its file there takes nothing away."""
    return limits.beyond(harness, limits.read(fields))


@pytest.mark.parametrize("value, entries", [
    ("Read, Bash(git:*), Agent(a, b)", ["Read", "Bash(git:*)", "Agent(a, b)"]),
    (["Read", " Bash "], ["Read", "Bash"]),
    ("Agent(a, b", ["Agent(a, b"]),
    ("", []),
    (None, []),
])
def test_the_entries_of_a_list(value, entries):
    assert limits.entries(value) == entries


def test_a_source_without_limits_has_none():
    assert limits.read({"name": "x", "model": "opus"}) == limits.Limits()
    assert limits.read({"tools": "*"}).allowed is None
    for harness in ("codex", "opencode"):
        assert left_in(harness) == []
        assert left_in(harness, tools="Read, *") == []


def test_an_empty_list_allows_nothing():
    assert limits.read({"tools": None}).allowed == ()
    assert limits.read({"tools": ""}).allowed == ()


def test_the_limits_that_are_not_about_tools():
    found = limits.read({"isolation": "worktree", "permissionMode": "plan", "maxTurns": 3,
                         "hooks": {"PreToolUse": []}, "model": "opus"})
    assert found.others == ("isolation: worktree", "permissionMode: plan", "hooks")
    assert limits.read({"permissionMode": "acceptEdits"}).others == ()
    assert limits.read({"hooks": {"Stop": [{}]}}).others == ("hooks",)


def test_every_tool_the_list_lacks_counts():
    assert left_in("codex", tools="Read, Grep, Glob") == [
        "Bash", "Edit", "Write", "WebSearch", "WebFetch", "Agent", "Skill", "AskUserQuestion",
        "create_goal", "image_generation", "MCP tools"]
    assert left_in("opencode", tools="Read, Grep, Glob") == [
        "Bash", "Edit", "Write", "Agent", "WebFetch", "WebSearch", "TodoWrite", "Skill",
        "AskUserQuestion", "ExitPlanMode", "LSP", "REPL", "MCP tools"]


def test_a_part_of_a_tool_is_none_of_it_when_allowed_and_all_of_it_when_denied():
    assert "Bash" in left_in("codex", tools="Read, Bash(git:*)")
    assert "Bash" not in left_in("codex", tools="Read, Bash(*)")
    assert left_in("codex", disallowedTools="Bash(git:*)") == ["Bash(git:*)"]


def test_a_denied_tool_wins_over_an_allowed_one():
    assert left_in("codex", tools="*", disallowedTools="Bash") == ["Bash"]
    assert "Bash" in left_in("codex", tools="Bash", disallowedTools="Bash")


def test_a_tool_that_does_two_things_needs_both_allowed():
    assert left_in("codex", disallowedTools="Edit") == ["Edit"]
    patch = next(t for t in takes.CODEX_TOOLS if t.names == ("apply_patch",))
    assert limits.refused(patch, limits.read({"tools": "Write"})) == ["Edit"]
    assert limits.refused(patch, limits.read({"tools": "Edit, Write"})) == []


def test_claudes_other_names_for_a_tool():
    assert left_in("opencode", disallowedTools="Task") == ["Task"]
    assert "TodoWrite" not in left_in("opencode", tools="Read, TaskCreate")


@pytest.mark.parametrize("harness", ["codex", "opencode"])
def test_mcp_tools(harness):
    assert left_in(harness, disallowedTools="mcp__probe__look") == ["mcp__probe__look"]
    assert "MCP tools" in left_in(harness, tools="Read, mcp__probe")
    assert "MCP tools" not in left_in(harness, tools="Read, mcp__*")


@pytest.mark.parametrize("harness", ["codex", "opencode"])
def test_an_unknown_name_is_no_tool_when_allowed_and_a_limit_when_denied(harness):
    assert "Bash" in left_in(harness, tools="Read, Bsh")
    assert left_in(harness, disallowedTools="Bsh") == ["Bsh"]


def test_a_tool_only_claude_has_leaves_nothing_to_hold():
    assert left_in("codex", disallowedTools="EnterWorktree, KillShell, Grep, TodoWrite") == []


def test_codex_gives_an_agent_its_skills_without_a_call():
    assert left_in("codex", disallowedTools="Skill") == ["Skill"]
    assert "Skill" not in left_in("codex", tools="Read, Skill")
    assert limits.anything_left("codex", limits.read({"tools": "Skill"}))


#: Every tool of Claude Code's tools reference, by what denying it alone leaves: nothing
#: here, or the tool, in Codex alone or in both.
PAGE = {
    "neither": "Artifact CodeHost CronCreate CronDelete CronList EndConversation EnterPlanMode "
               "EnterWorktree ExitPlanMode ExitWorktree Glob Grep LSP McpEvents "
               "PushNotification ReadNotifications RemoteTrigger ReportFindings "
               "ScheduleWakeup SearchSkills SendFeedback SendUserFile ShareOnboardingGuide "
               "SubagentHandback SuggestSkills TaskCreate TaskGet TaskList TaskUpdate "
               "TodoWrite ToolSearch WaitForMcpServers Workflow propose_skills",
    "codex": "Agent AskUserQuestion Bash Edit ListAgents ListConnectors ListMcpResourcesTool "
             "ListPlugins Monitor PowerShell REPL Read ReadMcpResourceTool "
             "SearchMcpRegistry SearchPlugins Skill SuggestConnectors SuggestPluginInstall "
             "TaskOutput TaskStop WebFetch WebSearch Write",
    "both": "ListSkills NotebookEdit SendMessage",
}


@pytest.mark.parametrize("where, name", [
    (where, name) for where, names in PAGE.items() for name in names.split()])
def test_every_tool_of_claudes_page_is_known(where, name):
    from moxi_loadout import opencode_agents

    denied = limits.read({"disallowedTools": name})
    assert limits.unknown(denied) == []
    assert left_in("codex", disallowedTools=name) == ([] if where == "neither" else [name])
    kept = opencode_agents.keep("x", denied, {}, opencode_agents.Added(saw_project=True))
    assert (name in kept.partly) is (where == "both")


def test_a_smaller_tool_is_asked_about_only_when_it_is_denied():
    assert not {"SendMessage", "Monitor", "TaskStop"} & set(left_in("codex", tools="Read"))
    assert not limits.anything_left("codex", limits.read({"tools": "SendMessage"}))


def test_a_part_of_editing_is_held_only_with_all_of_it():
    denied = limits.read({"disallowedTools": "NotebookEdit"})
    editing = [t for t in takes.OPENCODE_TOOLS if t.denied_by == "edit"]
    assert limits.beyond("opencode", denied) == ["NotebookEdit"]
    assert limits.beyond("opencode", denied, editing) == []


def test_what_the_file_takes_away_is_not_left():
    everything = takes.OPENCODE_TOOLS
    source = limits.read({"tools": "Read", "disallowedTools": "Bash(git:*), mcp__a__b"})
    assert limits.beyond("opencode", source, everything) == []
    shell = [t for t in everything if t.denied_by != "bash"]
    assert limits.beyond("opencode", source, shell) == ["Bash(git:*)", "Bash"]


def test_what_doesnt_hold_is_said_in_one_line():
    assert limits.shortfall("codex", ["Edit", "Write", "MCP tools"], ["hooks"]) == (
        "nothing in codex takes Edit, Write and MCP tools away from it, and hooks doesn't "
        "hold in codex")
    assert limits.shortfall("codex", [], ["isolation: worktree"]) == (
        "isolation: worktree doesn't hold in codex")
