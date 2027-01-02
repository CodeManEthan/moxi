"""Which of a hook's calls reach it in Codex, by what its matcher means in Claude."""

from __future__ import annotations

import random
import re
from pathlib import Path

import pytest

from moxi_loadout import antigravity_calls, grok_calls, muse_calls
from moxi_loadout.hook_reach import Reach, reach

RUNNING = "text typed into a shell that is already running doesn't reach it"
PATCH = "an edit reaches it as one patch in command, with no file_path"
AGENT = ("an agent's start reaches it as spawn_agent, with agent_type in place of "
         "subagent_type")


def _readme() -> str:
    return (Path(__file__).resolve().parents[1] / "README.md").read_text(encoding="utf-8")


def _readme_tables() -> dict[str, list[list[str]]]:
    """Each table of the README by its headings, as rows of cells without backticks."""
    tables: dict[str, list[list[str]]] = {}
    rows = None
    for line in _readme().splitlines():
        if not line.startswith("|"):
            rows = None
            continue
        cells = [cell.strip().replace("`", "") for cell in line.strip().strip("|").split("|")]
        if rows is None:
            rows = tables.setdefault(" | ".join(cells), [])
        elif not set(line) <= set("|-: "):
            rows.append(cells)
    return tables


def _table(tables: dict, heading: str) -> list[list[str]]:
    [rows] = [rows for headings, rows in tables.items() if headings.startswith(heading)]
    return rows


def test_readme_field_mappings_follow_the_hook_call_tables():
    readme = _readme()
    tables = _readme_tables()
    grok_rows = set()
    muse_rows = set()
    for heading, found in (("Grok tool sets", grok_rows), ("Muse tool", muse_rows)):
        for *columns, fields in _table(tables, heading):
            tools = columns[-1].split(", ")
            pairs = [tuple(pair.split(" → ")) for pair in fields.split(", ")]
            if heading == "Grok tool sets":
                found.update((toolset, tool, *pair) for toolset in columns[0].split(", ")
                             for tool in tools for pair in pairs)
            else:
                found.update((tool, *pair) for tool in tools for pair in pairs)

    assert grok_rows == {
        (toolset, tool, before, after)
        for toolset, calls in grok_calls.SETS.items()
        for tool, call in calls.items()
        for before, after in (*call.fields.items(),
                              *((f"questions[].{src}", f"questions[].{dest}")
                                for src, dest in call.question_fields.items()))
    }
    assert muse_rows == {
        (tool, before, after)
        for tool, call in muse_calls.CALLS.items()
        for before, after in (call.fields | call.lists).items()
    }
    for tool, call in muse_calls.CALLS.items():
        for field in (call.cwd_key, call.parts, *call.claude_only):
            if field:
                assert f"`{field}`" in readme, (tool, field)


def test_readme_says_what_antigravitys_runner_takes_from_its_tables():
    readme = _readme()
    tables = _readme_tables()
    assert {tuple(row) for row in _table(tables, "Antigravity tool")} == {
        (own, ", ".join(call.names),
         ", ".join(f"{before} → {after}" for before, after in sorted(call.fields.items())))
        for own, call in antigravity_calls.CALLS.items() if call.fields
    }
    events = dict(_table(tables, "Event | Coverage through the runner in Antigravity"))
    assert events == {
        **{event: f"partly. {why}" for event, why in antigravity_calls.EVENTS.items()},
        **{event: f"off. {why}" for event, why in antigravity_calls.OFF_EVENTS.items()},
    }
    assert f"Antigravity {antigravity_calls.SHOWN}" in readme
    for own, call in antigravity_calls.CALLS.items():
        for word in (own, *call.names, call.parts, *call.claude_only, *call.changes):
            if word:
                assert f"`{word}`" in readme, (own, word)
    for fields in antigravity_calls.ANSWER_FIELDS.values():
        for field in fields:
            assert f"{field}" in readme, field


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
    ("^[Ww]eb[Ff]etch$", "no call in codex starts a hook on ^[Ww]eb[Ff]etch$"),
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
    ("mcp__[Bb]rave-search__.*",
     f"{HYPHENED} {written(HYPHENS, other='mcp__[Bb]rave[-_]search__.*')}"),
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
    ("mcp__(probe|[Bb]rave-search)__.*",
     f"{HYPHENED} {written(HYPHENS, other='mcp__(probe|[Bb]rave[-_]search)__.*')}"),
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
    "mcp__reports__v2__x", "mcp__[Pp]robe__.*", "mcp__.*__[Ee]cho.*", "mcp__.*[Dd]elete.*",
    "mcp__[b-d]x__.*", r"mcp__\x62__.*", "mcp__[^a]__x"])
def test_a_matcher_that_finds_every_mcp_tool_it_means_is_whole(matcher):
    assert codex(matcher) == Reach()


@pytest.mark.parametrize("matcher", [
    "(?i)bash", "(?i:mcp)__.*", "(?P<n>mcp__a)__.*", "(?<n>mcp__a)__.*", r"\AEdit", r"^Edit\Z",
    "mcp__a++__x", "[[:alpha:]]+", r"\p{L}", "mcp__a{9999}"])
def test_a_pattern_the_two_may_read_differently_is_placed_and_says_so(matcher):
    for event in ("PreToolUse", "SessionStart", "SessionEnd", "SubagentStart"):
        assert codex(matcher, event) == Reach(
            f"loadout can't tell which calls in codex start a hook on {matcher}")


def test_a_pattern_too_large_to_ask_of_every_mcp_tool_is_placed_and_says_so():
    matcher = "Bash|(x|-)*x(x|-){14}__"
    assert codex(matcher) == Reach(
        f"{RUNNING}; loadout can't tell which MCP tools' calls in codex start a hook on {matcher}")


def test_a_smaller_tool_is_named_unless_the_matcher_means_every_whole_one():
    assert codex("An.*|^SendMessage$").partly == "SendMessage calls don't reach it"
    assert "SendMessage" not in codex(r"\w+").partly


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
    for matcher in ("other", "oth.*", ".*", "^[a-z_]+$"):
        assert codex(matcher, "SessionEnd") == Reach()
    assert codex("other|logout", "SessionEnd").partly == \
        "no run has shown codex start it on logout"
    for matcher in ("^clear$", "^(other|clear)$"):
        assert codex(matcher, "SessionEnd").partly == \
            "no run has shown codex start it on clear"
    assert codex("^[Qq]uit$", "SessionEnd").partly == \
        "no run has shown codex start it on ^[Qq]uit$"


def test_a_timeout_codex_cuts_is_named():
    assert codex(event="SessionEnd", timeout=3) == Reach()
    assert codex(event="SessionEnd", timeout=20).partly == "codex stops it after 3 s"
    assert codex("mcp__a__b", timeout=20) == Reach()


def test_every_call_reaches_a_hook_in_claude():
    assert reach("claude", {"event": "Notification", "matcher": "[", "command": "x"}) == Reach()


#: Pieces of a made-up pattern, each with some texts it finds.
PIECES = {
    "git": ["git"], "a": ["a"], "b": ["b"], "-": ["-"], "_": ["_"], "x?": ["", "x"], "-?": ["", "-"],
    "[Bb]": ["B", "b"], "[b-d]": ["b", "c", "d"], "[^a]": ["b", "-", "_"], "[a-z-]": ["q", "-"],
    "[-_]": ["-", "_"], "[^_]+": ["b", "x-y"], r"\w": ["a", "_"], r"\w+": ["ab", "a_b"],
    r"\W": ["-"], r"\x62": ["b"], r"\d{2}": ["07"], ".": ["a", "-", "_"], ".*": ["", "a-b", "x"],
    "[sS]*?": ["", "Ss"], r"\b": [""], "$": [""], "^": [""], "__": ["__"],
}


def made_up(rng: random.Random, depth: int = 0) -> tuple[str, list[str]]:
    """A made-up pattern and texts it may find."""
    text, texts = "", [""]
    for _ in range(rng.randint(1, 3)):
        if depth < 2 and rng.random() < 0.25:
            ways = [made_up(rng, depth + 1) for _ in range(rng.randint(1, 3))]
            piece, found = f"({'|'.join(way for way, _ in ways)})", [t for _, ts in ways for t in ts]
            if rng.random() < 0.3:
                piece, found = piece + "{1,2}", [*found, *(one + two for one in found for two in found)]
        else:
            piece = rng.choice(list(PIECES))
            found = PIECES[piece]
        text += piece
        texts = [one + two for one in texts for two in found]
        texts = rng.sample(texts, min(len(texts), 6))
    return text, texts


def test_no_made_up_pattern_is_said_to_find_or_miss_what_it_doesnt():
    rng, seen = random.Random(20261226), {"off": 0, "ok": 0, "partly": 0}
    for _ in range(300):
        (server, servers), (tool, tools) = made_up(rng), made_up(rng)
        matcher = rng.choice(["", "^"]) + f"mcp__{server}__{tool}" + rng.choice(["", "$"])
        names = {name for one in servers for two in tools for around in ("", "s")
                 if re.fullmatch(r"mcp__[\w-]+__[\w-]+",
                                 name := f"mcp__{around}{one}__{two}{around}")}
        asked = re.compile(matcher)
        found = {name for name in names if asked.search(name.replace("-", "_"))}
        lost = {name for name in names - found if asked.search(name)}
        said = codex(matcher)
        assert not (said.off and found), (matcher, found)
        assert said.off or said.partly or not lost, (matcher, lost)
        seen["off" if said.off else "partly" if said.partly else "ok"] += 1
        if said.mendable:
            other = (said.off or said.partly).partition("write its matcher as ")[2]
            mended = re.compile(other.partition(", which")[0])
            for name in names:
                if asked.search(name):
                    assert mended.search(name) and mended.search(name.replace("-", "_")), matcher
    assert min(seen.values()) > 15, seen


def grok(matcher=None, event="PreToolUse", **options):
    return reach("grok", {"event": event, "matcher": matcher}, **options)


@pytest.mark.parametrize("tool", ["Bash", "Read", "Grep", "Agent"])
def test_grok_runner_delivers_whole_calls(tool):
    assert grok(tool, platform="linux") == Reach()


@pytest.mark.parametrize("matcher", ["mcp__srv__ping", "mcp__two-b__.*"])
def test_grok_mcp_hooks_report_the_missing_server_field(matcher):
    assert "mcp_server" in grok(matcher, platform="linux").partly


@pytest.mark.parametrize("tool, gap", [
    ("Edit", "hashline_edit"),
    ("Write", "apply_patch"),
    ("Glob", "no glob pattern"),
    ("LS", "no glob pattern"),
    ("NotebookEdit", "NotebookEdit fields"),
    ("WebFetch", "web_fetch hook calls"),
    ("WebSearch", "web_search hook calls"),
])
def test_grok_runner_names_the_calls_that_cannot_be_whole(tool, gap):
    assert gap in grok(tool, platform="darwin").partly


@pytest.mark.parametrize("tool, shown", [
    ("Bash", ("run_terminal_command", "Shell", "PowerShell")),
    ("Read", ("read_file", "Read", "hashline_read", "target_file", "path", "file_path")),
    ("Write", ("write", "Write", "apply_patch", "contents", "content")),
    ("Edit", ("search_replace", "StrReplace", "hashline_edit", "apply_patch", "file_path")),
    ("Grep", ("grep", "Grep", "hashline_grep")),
    ("Glob", ("list_dir", "Glob", "target_directory", "dir_path", "glob_pattern")),
    ("mcp__srv__ping", ("server__tool", "tool_input", "arguments")),
])
def test_windows_plain_hook_names_each_shape(tool, shown):
    result = grok(tool, platform="win32")
    assert not result.off
    assert all(name in result.partly for name in shown)


@pytest.mark.parametrize("platform", ["linux", "darwin", "win32"])
@pytest.mark.parametrize(("matcher", "miss"), [
    ("Bash", "monitor"),
    ("Edit", "apply_patch"),
    ("Grep", "grep_files"),
    ("Write", "apply_patch"),
])
def test_plain_hook_names_missed_calls_instead_of_advising_more_names(platform, matcher, miss):
    reason = grok(matcher, platform=platform, runner=False).partly
    assert reason.startswith(f"{miss} calls don't start")
    assert miss not in reason.partition(". ")[2]


def test_unrestricted_plain_hook_names_the_patch_field():
    reason = grok(platform="win32", runner=False).partly
    assert "patch for apply_patch" in reason


@pytest.mark.parametrize(("event", "matcher"), [
    ("Notification", "permission_prompt"),
    ("PostCompact", "manual"),
    ("PreToolUse", "Agent"),
    ("PreToolUse", "Grep"),
    ("PreToolUse", "Read"),
    ("PreToolUse", "mcp__s__t"),
    ("Stop", None),
])
def test_grok_only_hooks_name_what_hasnt_been_shown_on_windows(event, matcher):
    got = grok(matcher, event, platform="win32", runner=True)
    assert not got.off
    assert "normal tool set" in got.partly
    assert "every hook answer" in got.partly


def test_grok_reason_summarizes_a_hook_on_every_tool():
    reason = grok(platform="linux", runner=True).partly
    assert "mcp_server" in reason and "Loadout README" in reason
    assert reason.count(". ") == 1


def test_grok_reason_explains_unknown_matcher_refusals():
    reason = grok("(?i)bash", platform="linux", runner=True).partly
    assert "refuses every Grok call on PreToolUse" in reason
    assert "list of names" in reason


@pytest.mark.parametrize("tool", ["Monitor", "Workflow", "Monitor|Workflow"])
def test_windows_plain_hook_skips_matchers_that_never_start(tool):
    assert grok(tool, platform="win32").off
    assert not grok(tool, platform="win32", runner=True).off


@pytest.mark.parametrize("event, matcher, partly, off", [
    ("Notification", "permission_prompt", "", ""),
    ("PostCompact", "auto|manual", "", ""),
    ("PostToolUse", "Bash", "tool_response still has Grok's fields", ""),
    ("PostToolUseFailure", "Bash", "", "Only MCP errors start PostToolUseFailure in Grok"),
    ("PostToolUseFailure", "mcp__srv__.*", "only MCP errors start this hook in Grok. "
     "Grok's runner can't provide Claude's mcp_server field", ""),
    ("PermissionRequest", None, "", "grok starts no hook on PermissionRequest"),
    ("PreCompact", None, "Grok compacts even when the hook refuses", ""),
    ("SessionEnd", "other", "Grok also starts this hook for each subagent", ""),
    ("SessionStart", "startup", "Grok drops text the hook adds", ""),
    ("Stop", "[", "", ""),
    ("SubagentStart", "Explore", "Grok ignores a stop at subagent start", ""),
    ("SubagentStop", "Explore", "a stop ends only the subagent in Grok", ""),
])
def test_grok_event_limits_follow_the_event(event, matcher, partly, off):
    assert grok(matcher, event, platform="linux") == Reach(partly=partly, off=off)
    if not off:
        assert grok(matcher, event, platform="win32").partly


def test_windows_power_shell_on_a_runner_hook_warns_about_the_commands():
    assert "Grok sends PowerShell commands to the hook" in grok(
        "Bash", platform="win32", runner=True).partly


def muse(matcher: str | None = None, event: str = "PreToolUse", platform: str = "linux") -> Reach:
    return reach("muse", {"event": event, "matcher": matcher, "command": "true"},
                 platform=platform)


@pytest.mark.parametrize("platform", ["linux", "darwin"])
@pytest.mark.parametrize("matcher", ["Read", "Write", "Edit", "Read|Write|Edit"])
def test_muse_file_tools_hold_before_a_call(matcher, platform):
    assert muse(matcher, platform=platform) == Reach()


@pytest.mark.parametrize("platform", ["linux", "darwin", "win32"])
@pytest.mark.parametrize("matcher", ["Bash", "Read|Write|Edit|Bash"])
def test_muse_shell_does_not_send_typed_text_to_a_bash_hook(matcher, platform):
    found = muse(matcher, platform=platform)
    assert not found.off
    assert "Text typed into a shell that is already running doesn't reach it" in found.partly


@pytest.mark.parametrize("matcher, partly", [
    ("Grep", "Muse's search sends lists of paths and globs"),
    ("mcp__srv__ping", "mcp_server field"),
    ("mcp__.*", "mcp_server field"),
    ("WebFetch", "without Claude's prompt"),
    ("WebSearch", "without Claude's domain lists"),
    ("Agent", "objective and task_name"),
    ("Skill", "Claude's Skill fields have not been shown"),
    ("Monitor", "Claude's Monitor fields have not been shown"),
    ("Bash|TodoWrite", "Muse starts no hook for write_todos"),
    ("", "Text typed into a shell that is already running"),
])
def test_muse_tools_that_arrive_otherwise_read_partly(matcher, partly):
    found = muse(matcher)
    assert not found.off and partly in found.partly


def test_muse_todo_write_alone_is_off():
    assert muse("TodoWrite").off == "Muse starts no hook for write_todos"


def test_muse_shell_on_windows_is_powershell():
    assert muse("Bash", platform="win32").partly.startswith(
        "Muse sends PowerShell commands to the hook.")
    assert muse("Read|Write|Edit", platform="win32") == Reach()


@pytest.mark.parametrize("event, matcher, state", [
    ("Notification", "", "off"),
    ("PermissionRequest", "Bash", "partly"),
    ("PostCompact", "auto", "ok"),
    ("PostToolUse", "Bash", "partly"),
    ("PostToolUseFailure", "Bash", "partly"),
    ("PreCompact", "auto", "partly"),
    ("SessionEnd", "other", "ok"),
    ("SessionStart", "startup", "ok"),
    ("SessionStart", "compact", "ok"),
    ("SessionStart", "resume", "partly"),
    ("Stop", "", "partly"),
    ("SubagentStart", "", "partly"),
    ("SubagentStart", "Explore", "off"),
    ("SubagentStop", "", "partly"),
    ("SubagentStop", "general-purpose", "off"),
    ("UserPromptSubmit", "", "ok"),
])
def test_muse_events_read_as_the_runs_showed(event, matcher, state):
    found = muse(matcher, event)
    assert ("off" if found.off else "partly" if found.partly else "ok") == state


@pytest.mark.parametrize("event, matcher, wording", [
    ("PermissionRequest", "Read", "The call is refused and the session continues"),
    ("PostToolUse", "Read", "The original output stands when the hook supplies a replacement"),
    ("PostToolUseFailure", "Read", "A stop at PostToolUseFailure ends the Muse run"),
    ("PreCompact", "auto", "A refusal at PreCompact ends the whole Muse run"),
])
def test_muse_status_names_the_effect_of_limits_and_replacements(event, matcher, wording):
    assert wording in muse(matcher, event).partly


def test_muse_reasons_are_at_most_two_sentences():
    for matcher in ("", "Grep|mcp__.*|WebFetch|Agent", "Bash|Grep"):
        for platform in ("linux", "win32"):
            reason = muse(matcher, platform=platform).partly
            assert reason.count(". ") <= 1, reason


def test_muse_unreadable_pattern_says_the_runner_refuses():
    found = muse("(?<=x)Bash")
    assert found.off or "Write the matcher as a list of names" in found.partly
