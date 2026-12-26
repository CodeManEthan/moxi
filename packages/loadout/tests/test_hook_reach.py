"""Which of a hook's calls reach it in Codex, by what its matcher means in Claude."""

from __future__ import annotations

import pytest

from moxi_loadout.hook_reach import Reach, reach

RUNNING = "text typed into a shell that is already running doesn't reach it"
PATCH = "an edit reaches it as one patch in command, with no file_path"
AGENT = ("an agent's start reaches it as spawn_agent, with agent_type in place of "
         "subagent_type")


def files(names: str) -> str:
    return (f"{names} calls don't reach it, since codex reads and searches files through "
            "its shell")


def codex(matcher: str | None = None, event: str = "PreToolUse", **more) -> Reach:
    return reach("codex", {"event": event, "matcher": matcher, "command": "true", **more})


@pytest.mark.parametrize("matcher, partly", [
    ("Bash", RUNNING),
    ("^Bash$", RUNNING),
    ("Edit", PATCH),
    ("^(Edit|MultiEdit|Write)$", PATCH),
    ("Bash|Write", f"{RUNNING}; {PATCH}"),
    ("Agent", AGENT),
    ("Bash|Grep", f"{RUNNING}; {files('Grep')}"),
    ("Bash|WebFetch", f"{RUNNING}; WebFetch calls don't reach it"),
    ("Bash|TodoWrite|ToolSearch", RUNNING),
    ("Bash|PowerShell|Monitor", RUNNING),
    ("Agent|SendMessage", f"{AGENT}; SendMessage calls don't reach it"),
    ("mcp__probe__.*", ""),
    ("mcp__probe__look", ""),
    ("apply_patch", ""),
])
def test_what_a_matcher_means_and_doesnt_get_is_named(matcher, partly):
    for event in ("PreToolUse", "PostToolUse", "PermissionRequest"):
        assert codex(matcher, event) == Reach(partly)


@pytest.mark.parametrize("matcher", [None, "", "*", ".*"])
def test_no_matcher_means_every_tool_with_a_counterpart(matcher):
    assert codex(matcher) == Reach("; ".join([
        RUNNING, PATCH, AGENT, files("Read, Grep and Glob"),
        "WebSearch, WebFetch, Skill and AskUserQuestion calls don't reach it"]))


@pytest.mark.parametrize("matcher, off", [
    ("Read", files("Read")),
    ("Read|Grep|Glob", files("Read, Grep and Glob")),
    ("WebFetch", "no call in codex starts a hook on WebFetch"),
    ("MultiEdit", "no call in codex starts a hook on MultiEdit"),
    ("Skill", "no call in codex starts a hook on Skill"),
    ("PowerShell", "no call in codex starts a hook on PowerShell"),
    ("WebFetch, Skill", "no call in codex starts a hook on WebFetch, Skill"),
    ("Read, Grep", files("Read and Grep")),
    ("mcp__probe", "no call in codex starts a hook on mcp__probe"),   # no tool of a server
    ("exec_command", "no call in codex starts a hook on exec_command"),
    ("^(?!Bash)", "codex can't read the matcher ^(?!Bash), and leaves the hook out"),
    ("[", "codex can't read the matcher [, and leaves the hook out"),
])
def test_a_hook_no_call_reaches_is_off(matcher, off):
    assert codex(matcher) == Reach(off=off)


SPLITS = "codex splits a matcher at | alone, with no spaces"
HYPHENS = "codex has _ for each - in an MCP tool's name"
HYPHENED = "calls to an MCP server or tool with a - in its name"


def written(*whys: str, other: str) -> str:
    return (f"don't reach it, since {', and '.join(whys)}: write its matcher as {other}, "
            "which finds them in Claude and codex")


@pytest.mark.parametrize("matcher, off", [
    ("mcp__a__x, mcp__b__y",
     f"mcp__a__x and mcp__b__y calls {written(SPLITS, other='mcp__a__x|mcp__b__y')}"),
    ("mcp__a__x | mcp__b__y",
     f"mcp__a__x and mcp__b__y calls {written(SPLITS, other='mcp__a__x|mcp__b__y')}"),
    ("Edit, Write", f"Edit and Write calls {written(SPLITS, other='Edit|Write')}"),
    ("Edit ", f"Edit calls {written(SPLITS, other='Edit')}"),
    ("Read,Edit", f"Edit calls {written(SPLITS, other='Read|Edit')}; {files('Read')}"),
    ("Bash, WebFetch", f"Bash calls {written(SPLITS, other='Bash|WebFetch')}; "
                       "WebFetch calls don't reach it"),
    ("mcp__brave-search__.*",
     f"{HYPHENED} {written(HYPHENS, other='mcp__brave[-_]search__.*')}"),
    (r"^mcp__brave\-search__(a|b)$",
     f"{HYPHENED} {written(HYPHENS, other='^mcp__brave[-_]search__(a|b)$')}"),
    ("mcp__a__do-it",
     f"mcp__a__do-it calls {written(HYPHENS, other='mcp__a__do-it|mcp__a__do_it')}"),
    ("Bash, mcp__a-b__c", "Bash and mcp__a-b__c calls " + written(
        SPLITS, HYPHENS, other="Bash|mcp__a-b__c|mcp__a_b__c")),
])
def test_a_matcher_that_finds_nothing_in_codex_is_off_and_the_reason_mends_it(matcher, off):
    assert codex(matcher) == Reach(off=off, mendable=True)
    other = off.partition("write its matcher as ")[2].partition(", which")[0]
    assert not codex(other).off and not codex(other).mendable


@pytest.mark.parametrize("matcher, partly", [
    ("Bash, Edit|Write",
     f"Bash calls {written(SPLITS, other='Bash|Edit|Write')}; {PATCH}"),
    ("mcp__(brave-search|memory)__.*",
     f"{HYPHENED} {written(HYPHENS, other='mcp__(brave[-_]search|memory)__.*')}"),
    ("^(Bash|mcp__a-b__c)$",
     f"{HYPHENED} {written(HYPHENS, other='^(Bash|mcp__a[-_]b__c)$')}; {RUNNING}"),
    ("mcp__memory__x|mcp__a-b__c", "mcp__a-b__c calls " + written(
        HYPHENS, other="mcp__memory__x|mcp__a-b__c|mcp__a_b__c")),
])
def test_a_matcher_that_finds_some_in_codex_names_the_rest(matcher, partly):
    assert codex(matcher) == Reach(partly, mendable=True)


@pytest.mark.parametrize("matcher", ["mcp__[a-z-]+__.*", "mcp__[^_]+__get"])
def test_a_pattern_that_tells_a_hyphen_from_an_underscore_names_what_it_misses(matcher):
    assert codex(matcher) == Reach(f"{HYPHENED} don't reach it, since {HYPHENS}")


@pytest.mark.parametrize("matcher", [
    "mcp__.*", "mcp__.*__write.*", "mcp__brave_search__.*", "mcp__brave[-_]search__.*",
    "mcp__brave.search__.*", r"mcp__\w+__x", r"^mcp__(?:a|b_c)__x{2,3}$", "mcp__a__x|mcp__b__y",
    "mcp__reports__v2__x"])
def test_a_matcher_that_finds_every_mcp_tool_it_means_is_whole(matcher):
    assert codex(matcher) == Reach()


@pytest.mark.parametrize("event, matcher, lost, other", [
    ("SessionStart", "startup, resume", "startup and resume", "startup|resume"),
    ("SubagentStart", "code-reviewer, helper", "code-reviewer and helper",
     "code-reviewer|helper"),
    ("SubagentStop", "helper |other ", "helper and other", "helper|other"),
    ("PreCompact", "manual,auto", "manual and auto", "manual|auto"),
    ("SessionEnd", "other, clear", "other and clear", "other|clear"),
])
def test_a_list_of_values_is_read_by_the_same_two_rules(event, matcher, lost, other):
    assert codex(matcher, event) == Reach(mendable=True, off=(
        f"{event} on {lost} doesn't reach it, since {SPLITS}: write its matcher as {other}, "
        "which finds them in Claude and codex"))
    assert not codex(other, event).off
    assert codex(f"{matcher}|last", event).partly.startswith(f"{event} on {lost} doesn't")


def test_a_name_with_a_hyphen_that_is_no_mcp_tool_is_found():
    assert codex("code-reviewer", "SubagentStart") == Reach()


def test_a_pattern_for_a_smaller_tool_names_it():
    assert codex("Notebook.*").partly == "NotebookEdit and NotebookRead calls don't reach it"


@pytest.mark.parametrize("event", ["Notification", "PostToolUseFailure"])
def test_an_event_codex_doesnt_have_is_off(event):
    assert codex(event=event) == Reach(off=f"codex starts no hook on {event}")


def test_events_about_no_tool():
    for event in ("SessionStart", "SessionEnd", "Stop", "UserPromptSubmit", "PreCompact"):
        assert codex(event=event) == Reach()
    assert codex("startup|clear", "SessionStart") == Reach()
    assert codex("[", "Stop") == Reach()   # it takes no matcher
    assert codex("other", "SessionEnd") == codex("o.*", "SessionEnd") == Reach()
    assert codex("other|logout", "SessionEnd").partly == \
        "no run has shown codex start it on logout"
    assert codex("^clear$", "SessionEnd").partly == \
        "no run has shown codex start it on ^clear$"


def test_a_timeout_codex_cuts_is_named():
    assert codex(event="SessionEnd", timeout=3) == Reach()
    assert codex(event="SessionEnd", timeout=20).partly == "codex stops it after 3 s"
    assert codex("mcp__a__b", timeout=20) == Reach()


def test_every_call_reaches_a_hook_in_claude():
    assert reach("claude", {"event": "Notification", "matcher": "[", "command": "x"}) == Reach()
