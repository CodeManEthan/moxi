"""The worker ceiling on Antigravity: a subagent found through its parent conversation's
tracking file, below the warn mark every call runs, between the marks the warning comes,
and past the hard mark only the wrap-up runs, read by Antigravity's own tool names. The
ceiling and the stop declare which harnesses they cover. sessions' testing kit has no
Antigravity builder, so the conversation here is the smallest one sessions reads: a
transcript of `PLANNER_RESPONSE` entries and an empty tracking file."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi_dev.testing import toml_string

from moxi import modules
from moxi_sessions import api as sessions
from moxi_usage import allowlist, ceiling

from conftest import write_config

PARENT = "parent-conversation-1"
CHILD = "child-conversation-1"
MODEL = "claude-opus-5-5"
WARN, HARD = 100_000, 150_000
BASE = 20_000

turns = modules.load("turns").api


@pytest.fixture(autouse=True)
def fresh():
    ceiling.reset()
    yield
    ceiling.reset()


class Conversation:
    """An Antigravity conversation with one subagent, whose context the test grows."""

    def __init__(self):
        brain = Path(sessions.root("antigravity")) / "brain"
        self.parent = self._transcript(brain / PARENT)
        self._write(self.parent, [self._request(0, 10_000)])
        tracking = brain / PARENT / ".system_generated" / "subagents" / f"{CHILD}.json"
        tracking.parent.mkdir(parents=True)
        tracking.write_text("{}\n", encoding="utf-8")
        self.child = self._transcript(brain / CHILD)
        self.entries: list[dict] = []

    @staticmethod
    def _transcript(conversation_dir: Path) -> Path:
        path = conversation_dir / ".system_generated" / "logs" / "transcript.jsonl"
        path.parent.mkdir(parents=True)
        return path

    @staticmethod
    def _request(step: int, tokens: int) -> dict:
        return {"type": "PLANNER_RESPONSE", "created_at": f"2026-12-01T01:02:{step:02d}Z",
                "step_index": step, "model": MODEL, "input_tokens": tokens,
                "output_tokens": 10, "status": "DONE", "source": "MODEL"}

    @staticmethod
    def _write(path: Path, entries: list[dict]) -> None:
        path.write_text("".join(json.dumps(e) + "\n" for e in entries), encoding="utf-8")

    def context(self, tokens: int) -> None:
        self.entries.append(self._request(len(self.entries), tokens))
        self._write(self.child, self.entries)

    def call(self, tool, tool_input, *, cwd):
        return SimpleNamespace(harness="antigravity", session_id=PARENT, agent_id=CHILD,
                               tool=tool, tool_use_id=f"{CHILD}:call-1", input=tool_input,
                               cwd=str(cwd), record_path=None, env={}, prompts=())


@pytest.fixture
def work(tmp_path):
    notes = tmp_path / "work" / "handoff"
    notes.mkdir(parents=True)
    write_config(f"[ceiling]\nwarn_tokens = {WARN}\nhard_tokens = {HARD}\n"
                 f"handoff_roots = [{toml_string(notes)}]\n")
    return SimpleNamespace(dir=tmp_path / "work", notes=notes, outside=tmp_path / "else",
                           conversation=Conversation())


def calls(work):
    """Every call the tests make, by what past the hard mark answers: wrap-up or not."""
    md, other = str(work.notes / "report.md"), str(work.outside / "report.md")
    wrap_up = [
        ("run_command", {"command": "git status --short", "CommandLine": "git status --short"}),
        ("run_command", {"CommandLine": "git add -A"}),
        ("run_command", {"command": "git commit -a -m 'the work'"}),
        ("write_file", {"Path": md, "file_path": md, "Content": "done"}),
        ("write_file", {"Path": md, "Content": "done"}),
        ("edit_file", {"Path": "handoff/report.md", "file_path": "handoff/report.md",
                       "Edits": []}),
    ]
    refused = [
        ("run_command", {"command": "pytest -q"}),
        ("run_command", {"command": "git status --short", "CommandLine": "pytest -q"}),
        ("write_file", {"Path": other, "file_path": other, "Content": "x"}),
        ("write_file", {"Path": md, "file_path": other, "Content": "x"}),
        ("edit_file", {"Path": str(work.notes / "report.txt"), "Edits": []}),
        ("read_file", {"Path": md}),
        ("Bash", {"command": "git status --short"}),
        ("Write", {"file_path": md, "content": "x"}),
        ("Edit", {"file_path": md, "old_string": "a", "new_string": "b"}),
    ]
    return wrap_up, refused


def test_below_the_warn_mark_every_call_runs(work):
    c = work.conversation
    c.context(BASE)
    c.context(BASE + WARN - 1)
    wrap_up, refused = calls(work)
    for tool, tool_input in wrap_up + refused:
        assert ceiling.judge(c.call(tool, tool_input, cwd=work.dir)) is None, tool


def test_between_the_marks_the_warning_comes(work):
    c = work.conversation
    c.context(BASE)
    c.context(BASE + WARN + 1)
    warned = ceiling.judge(c.call("run_command", {"command": "pytest -q"}, cwd=work.dir))
    assert isinstance(warned, turns.Allow) and warned.line
    assert ceiling.judge(c.call("read_file", {"Path": "a.py"}, cwd=work.dir)) is None


def test_past_the_hard_mark_only_the_wrap_up_runs_by_antigravitys_names(work):
    c = work.conversation
    c.context(BASE)
    c.context(BASE + HARD)
    wrap_up, refused = calls(work)
    for tool, tool_input in wrap_up:
        assert ceiling.judge(c.call(tool, tool_input, cwd=work.dir)) is None, tool_input
    for tool, tool_input in refused:
        got = ceiling.judge(c.call(tool, tool_input, cwd=work.dir))
        assert isinstance(got, turns.Deny), (tool, tool_input)
    got = ceiling.judge(c.call("Bash", {"command": "git status --short"}, cwd=work.dir))
    assert "Antigravity's Bash is not a wrap-up operation" in got.reason


def test_the_subagent_is_the_child_its_parent_lists_under_the_calls_agent_id(work):
    c = work.conversation
    c.context(BASE)
    main = sessions.Source("antigravity", str(c.parent), PARENT)
    [entry] = list(sessions.subagents(main))
    assert entry.agent_id == CHILD
    assert Path(entry.source.path) == c.child


def test_view_reads_antigravitys_tools_as_the_allowlists():
    view = allowlist.view
    assert view("antigravity", "run_command", {"CommandLine": "ls", "Cwd": "x"}) == (
        "Bash", {"command": "ls"})
    assert view("antigravity", "run_command", {"command": "ls", "CommandLine": "ls"}) == (
        "Bash", {"command": "ls"})
    assert view("antigravity", "run_command", {"command": "ls", "CommandLine": "rm x"}) == (
        "run_command", None)
    assert view("antigravity", "write_file", {"Path": "a.md", "Content": "x"}) == (
        "Write", {"file_path": "a.md"})
    assert view("antigravity", "edit_file", {"file_path": "a.md", "Path": "a.md"}) == (
        "Edit", {"file_path": "a.md"})
    assert view("antigravity", "edit_file", {"file_path": "a.md", "Path": ["a.md"]}) == (
        "edit_file", None)
    assert view("antigravity", "write_file", {}) == ("Write", {"file_path": None})
    for tool in ("Bash", "Edit", "Read", "Write", "apply_patch"):
        assert view("antigravity", tool, {"x": 1}) == (f"Antigravity's {tool}", {"x": 1})
    assert view("antigravity", "read_file", {"Path": "a.md"}) == (
        "read_file", {"Path": "a.md"})
    # Antigravity's names are read under Antigravity alone.
    assert view("claude", "run_command", {"command": "ls"}) == (
        "run_command", {"command": "ls"})
    assert view("opencode", "write_file", {"Path": "a.md"}) == (
        "write_file", {"Path": "a.md"})


def test_the_ceiling_names_neither_copilot_nor_pi_and_the_stop_is_unchanged():
    from moxi_usage.guards import GUARDS

    ceiling_guard, stop_guard = GUARDS
    assert ceiling_guard.calls == {"antigravity": ("*",), "claude": ("*",),
                                   "codex": ("*",), "grok": ("*",), "muse": ("*",),
                                   "opencode": ("*",)}
    assert "copilot" not in ceiling_guard.calls and "pi" not in ceiling_guard.calls
    assert stop_guard.calls == {"claude": ("*",), "codex": ("*",), "opencode": ("*",)}
    assert ceiling_guard.problems() == [] and stop_guard.problems() == []
