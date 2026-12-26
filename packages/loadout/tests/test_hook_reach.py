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
    ("Bash|Skill|TodoWrite", RUNNING),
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
        "WebSearch, WebFetch and AskUserQuestion calls don't reach it"]))


@pytest.mark.parametrize("matcher, off", [
    ("Read", files("Read")),
    ("Read|Grep|Glob", files("Read, Grep and Glob")),
    ("WebFetch", "no call in codex starts a hook on WebFetch"),
    ("MultiEdit", "no call in codex starts a hook on MultiEdit"),
    ("Skill", "no call in codex starts a hook on Skill"),
    ("exec_command", "no call in codex starts a hook on exec_command"),
    ("^(?!Bash)", "codex can't read the matcher ^(?!Bash), and leaves the hook out"),
    ("[", "codex can't read the matcher [, and leaves the hook out"),
])
def test_a_hook_no_call_reaches_is_off(matcher, off):
    assert codex(matcher) == Reach(off=off)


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
