"""Writing rules reads and stops, using stand-in calls and a local skill."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import modules

from moxi_launcher import skills, writing_rules


@pytest.fixture
def world(tmp_path):
    skill_dir = tmp_path / "sample-writing"
    skill_dir.mkdir()
    main = skill_dir / "SKILL.md"
    main.write_text("---\nname: sample-writing\n---\nUse plain words.\n", encoding="utf-8")
    page = skill_dir / "field-notes.md"
    page.write_text("---\nplace: drafts, code commit\n---\nWrite short notes.\n", encoding="utf-8")
    drafts_dir = tmp_path / "drafts"
    drafts_dir.mkdir()
    env = {
        "HOME": str(tmp_path),
        "MOXI_HOME": str(tmp_path / "moxi"),
        "XDG_STATE_HOME": str(tmp_path / "state"),
        skills.WRITING_SKILL_ENV: json.dumps({
            "skill_dir": str(skill_dir), "drafts_dir": str(drafts_dir),
        }),
    }
    return SimpleNamespace(main=main, page=page, drafts_dir=drafts_dir, env=env)


def call(world, harness="claude", tool="Read", *, given=None, agent_id=None, session_id="s1"):
    turns = modules.load("turns").api
    return turns.ToolCall(harness, session_id, agent_id, tool,
                          input=given or {}, cwd=str(world.main.parent), env=world.env)


def reads(world, request):
    return writing_rules._read_paths(request, world.main, skills.writing_pages(world.main.parent)[0],
                                    writing_rules._shell(request))


@pytest.mark.parametrize(("harness", "tool", "field"), [
    ("antigravity", "read_file", "Path"),
    ("claude", "Read", "file_path"),
    ("copilot", "Read", "path"),
    ("grok", "read_file", "file_path"),
    ("grok", "hashline_read", "target_file"),
    ("muse", "read_file", "path"),
    ("opencode", "read", "filePath"),
    ("pi", "read", "path"),
])
def test_read_tools_name_only_the_file(world, harness, tool, field):
    request = call(world, harness, tool, given={field: world.page.name})
    assert reads(world, request) == (world.page,)


@pytest.mark.parametrize("command", ["cat", "bat", "head", "tail", "nl", "less", "more",
                                     "type", "Get-Content", "gc", "sed -n '1,3p'"])
def test_shell_mark_requires_a_full_path(world, command):
    tool = "PowerShell" if command in {"type", "Get-Content", "gc"} else "Bash"
    path = world.page.as_posix()
    assert reads(world, call(world, tool=tool, given={"command": f'{command} "{path}"'})) == (
        world.page,)
    assert not reads(world, call(world, tool=tool, given={"command": f"{command} {world.page.name}"}))


@pytest.mark.parametrize("command", ["rg a", "ls", "sed -i 's/a/b/'", "echo"])
def test_search_list_and_write_are_not_reads(world, command):
    assert not reads(world, call(world, tool="Bash",
                                 given={"command": f'{command} "{world.page.as_posix()}"'}))


def test_skill_tool_reads_main_page_for_its_own_skill(world, monkeypatch):
    def writing_main(name, *_args):
        return world.main if name == "sample-writing" else Path("another/SKILL.md")

    monkeypatch.setattr(skills, "writing_main", writing_main)
    for harness, tool, key in (("claude", "Skill", "skill"), ("opencode", "skill", "name")):
        assert reads(world, call(world, harness, tool, given={key: "sample-writing"})) == (
            world.main,)
        assert not reads(world, call(world, harness, tool, given={key: "another"}))


def test_marks_survive_resume_but_compaction_clears_only_main(world):
    main_dir = writing_rules._mark_dir("s1", None, world.env)
    helper_dir = writing_rules._mark_dir("s1", "worker", world.env)
    writing_rules._mark_read(main_dir, (world.main, world.page))
    writing_rules._mark_read(helper_dir, (world.page,))
    for source in ("resume", "clear", "fork"):
        session_id = "s1" if source == "resume" else f"s-{source}"
        writing_rules.on_ready(SimpleNamespace(source=source, session_id=session_id, env=world.env))
        scope = writing_rules._mark_dir(session_id, None, world.env)
        assert writing_rules._has_read(scope, world.page) == (source == "resume")
    writing_rules.on_ready(SimpleNamespace(source="compact", session_id="s1", env=world.env))
    assert not writing_rules._has_read(main_dir, world.page)
    assert not writing_rules._has_read(main_dir, world.main)
    assert writing_rules._has_read(helper_dir, world.page)
    assert not writing_rules._has_read(helper_dir, world.main)


def test_only_an_openable_page_leaves_a_mark(world):
    mark_dir = writing_rules._mark_dir("s1", None, world.env)
    missing = world.page.with_name("missing.md")
    writing_rules._mark_read(mark_dir, (missing, world.page.parent))
    assert not mark_dir.exists()
    writing_rules._mark_read(mark_dir, (world.page,))
    assert writing_rules._has_read(mark_dir, world.page)
    assert not writing_rules._has_read(mark_dir, missing)


def test_new_sessions_sweep_old_marks(world):
    old = writing_rules._mark_dir("s1", None, world.env)
    current = writing_rules._mark_dir("s2", None, world.env)
    new = writing_rules._mark_dir("s3", None, world.env)
    for mark_dir in (old, current):
        writing_rules._mark_read(mark_dir, (world.page,))
    at = time.time() - 31 * 24 * 60 * 60
    os.utime(old.parent, (at, at))
    writing_rules._mark_read(new, (world.page,))
    assert not old.parent.exists()
    assert writing_rules._has_read(current, world.page)
    assert writing_rules._has_read(new, world.page)
