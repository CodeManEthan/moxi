"""touched_files: which files a write call touches, read from the call's input."""

from __future__ import annotations

from collections.abc import Mapping

import pytest

import moxi_turns as turns
from moxi_turns.guards import (
    TOUCH_KINDS, ToolCall, TouchedFile, connected_tool, read_only_command, touched_files,
)
from moxi_turns.tool_list import READ_COMMANDS, SEARCH_COMMANDS


def _call(harness: str, tool: str, tool_input: object) -> ToolCall:
    return ToolCall(harness, "s", None, tool, input=tool_input)


def test_the_names_reach_the_package():
    for name in ("TouchedFile", "connected_tool", "read_only_command", "touched_files"):
        assert getattr(turns, name) is globals()[name]
        assert name in turns.__all__
    assert TOUCH_KINDS == ("write", "add", "update", "delete", "moved-from", "moved-to")


def test_the_tool_list_commands_only_read_the_paths_they_name():
    assert all(read_only_command(name) for name in (*READ_COMMANDS, *SEARCH_COMMANDS))


@pytest.mark.parametrize(("name", "args", "expected"), [
    ("Get-Content", ["draft.md"], True),
    (r"C:\bin\BAT.EXE", ["draft.md"], True),
    ("sed", ["-n", "1p", "draft.md"], True),
    ("sed", ["--in-place=.bak", "s/x/y/", "draft.md"], False),
    ("find", ["drafts", "-print"], True),
    ("find", ["drafts", "-execdir", "touch", "{}"], False),
    ("git", ["diff", "draft.md"], True),
    ("git", ["restore", "draft.md"], False),
    ("mv", ["source.md", "draft.md"], False),
])
def test_commands_that_only_read_paths(name, args, expected):
    assert read_only_command(name, args) is expected


@pytest.mark.parametrize(("harness", "tool", "tool_input", "expected"), [
    ("claude", "mcp__server_one__send_message", {}, ("server_one", "send_message")),
    ("codex", "mcp__server_one__send__message", {}, ("server_one", "send__message")),
    ("claude", "mcp__server_only", {}, None),
    ("claude", "Read", {}, None),
    ("opencode", "server_one_browser_navigate", {}, ("server_one", "browser_navigate")),
    ("opencode", "browser_tabs", {}, None),
    ("grok", "server_one__send_message", {}, ("server_one", "send_message")),
    ("grok", "use_tool", {"tool_name": "server_one__send_message"},
     ("server_one", "send_message")),
    ("grok", "use_tool", {"tool_name": None}, None),
    ("antigravity", "call_mcp_tool", {"ServerName": "server_one", "ToolName": "send_message"},
     ("server_one", "send_message")),
    ("antigravity", "call_mcp_tool", {"ToolName": "send_message"}, None),
])
def test_connected_tool(harness, tool, tool_input, expected):
    assert connected_tool(_call(harness, tool, tool_input)) == expected


def test_claude_write_and_edit_give_one_write_entry():
    assert touched_files(_call("claude", "Write", {"file_path": "a/b.txt", "content": "hi"})) \
        == (TouchedFile("a/b.txt", "write", "hi"),)
    edit = {"file_path": "/w/x.py", "old_string": "a", "new_string": "b"}
    assert touched_files(_call("claude", "Edit", edit)) == (TouchedFile("/w/x.py", "write", "b"),)


def test_claude_multiedit_and_notebookedit_give_one_write_entry():
    multi = {"file_path": "/w/x.py", "edits": [{"old_string": "a", "new_string": "b"},
                                               {"old_string": "c", "new_string": "d"}]}
    assert touched_files(_call("claude", "MultiEdit", multi)) \
        == (TouchedFile("/w/x.py", "write", "b\nd"),)
    notebook = {"notebook_path": "/w/n.ipynb", "cell_id": "c1", "new_source": "print(1)"}
    assert touched_files(_call("claude", "NotebookEdit", notebook)) \
        == (TouchedFile("/w/n.ipynb", "write", "print(1)"),)
    # An edit that doesn't read, or none at all, gives nothing.
    for edits in ([], [{"old_string": "a"}], ["b"], {"new_string": "b"}):
        assert touched_files(_call("claude", "MultiEdit",
                                   {"file_path": "/w/x.py", "edits": edits})) == ()


def test_copilot_and_muse_writes_read_their_own_fields():
    assert touched_files(_call("copilot", "Write", {"path": "a.txt", "file_text": "hi"})) \
        == (TouchedFile("a.txt", "write", "hi"),)
    edit = {"path": "/w/x.py", "old_str": "a", "new_str": "b"}
    assert touched_files(_call("copilot", "Edit", edit)) == (
        TouchedFile("/w/x.py", "write", "b"),)
    assert touched_files(_call("muse", "write_file", {"path": "a.txt", "content": "hi"})) \
        == (TouchedFile("a.txt", "write", "hi"),)
    assert touched_files(_call("muse", "edit_file",
                               {"path": "a.txt", "find": "a", "replace": "b"})) == (
        TouchedFile("a.txt", "write", "b"),)
    # Claude Code's field names, and a write with no new text, give nothing.
    assert touched_files(_call("copilot", "Write", {"file_path": "a", "content": "c"})) == ()
    assert touched_files(_call("copilot", "Write", {"path": "a"})) == ()
    assert touched_files(_call("muse", "edit_file", {"path": "a", "find": "a"})) == ()
    assert touched_files(_call("claude", "Write", {"path": "a", "file_text": "c"})) == ()


def test_opencode_write_and_edit_read_their_own_fields():
    assert touched_files(_call("opencode", "write", {"filePath": "p", "content": "c"})) \
        == (TouchedFile("p", "write", "c"),)
    assert touched_files(_call("opencode", "edit", {"filePath": "p", "newString": "n"})) \
        == (TouchedFile("p", "write", "n"),)


def test_opencode_2s_write_and_edit_read_their_path_field():
    assert touched_files(_call("opencode", "write", {"path": "p", "content": "c"})) \
        == (TouchedFile("p", "write", "c"),)
    edit = {"path": "p", "oldString": "o", "newString": "n"}
    assert touched_files(_call("opencode", "edit", edit)) == (TouchedFile("p", "write", "n"),)
    # OpenCode 1's field counts first; a path that isn't a string gives nothing.
    both = {"filePath": "a", "path": "b", "content": "c"}
    assert touched_files(_call("opencode", "write", both)) == (TouchedFile("a", "write", "c"),)
    assert touched_files(_call("opencode", "write", {"path": 3, "content": "c"})) == ()
    # Claude Code's tools have no `path` field.
    assert touched_files(_call("claude", "Write", {"path": "p", "content": "c"})) == ()


PATCH = """*** Begin Patch
*** Add File: new.txt
+one
+two
*** Update File: old.py
@@
-x
+y
 context
*** Delete File: gone.md
+not placed
*** Update File: from.py
*** Move to: to.py
@@
+moved
*** End Patch"""


def test_a_codex_patch_gives_one_entry_per_section_and_two_for_a_move():
    assert touched_files(_call("codex", "apply_patch", {"command": PATCH})) == (
        TouchedFile("new.txt", "add", "one\ntwo"),
        TouchedFile("old.py", "update", "y"),
        TouchedFile("gone.md", "delete", ""),
        TouchedFile("from.py", "moved-from", "moved"),
        TouchedFile("to.py", "moved-to", "moved"),
    )


def test_a_crlf_patch_reads_as_the_same():
    crlf = PATCH.replace("\n", "\r\n")
    assert touched_files(_call("codex", "apply_patch", {"command": crlf})) \
        == touched_files(_call("codex", "apply_patch", {"command": PATCH}))


def test_a_move_to_with_no_update_before_it_is_skipped():
    patch = "*** Move to: x\n*** Add File: a\n+1\n*** Move to: y\n"
    assert touched_files(_call("codex", "apply_patch", {"command": patch})) \
        == (TouchedFile("a", "add", "1"),)


def test_an_unknown_tool_or_wrong_input_gives_nothing():
    assert touched_files(_call("claude", "Bash", {"command": "rm x"})) == ()
    assert touched_files(_call("claude", "apply_patch", {"command": PATCH})) == ()
    assert touched_files(_call("claude", "Write", {"file_path": 3, "content": "c"})) == ()
    assert touched_files(_call("claude", "Write", {"file_path": "p"})) == ()
    assert touched_files(_call("claude", "Write", ["not", "a", "mapping"])) == ()
    assert touched_files(_call("codex", "apply_patch", {"command": None})) == ()
    assert touched_files(object()) == ()
    assert touched_files(None) == ()


class _Raising(Mapping):
    """Input that is a mapping but raises when a field is read."""

    def __getitem__(self, key):
        raise RuntimeError("unreadable")

    def __iter__(self):
        return iter(())

    def __len__(self):
        return 0


def test_input_that_raises_when_read_gives_nothing_and_never_raises():
    assert touched_files(_call("claude", "Write", _Raising())) == ()
    assert touched_files(_call("codex", "apply_patch", _Raising())) == ()
