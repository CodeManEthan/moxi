"""Writing rules reads and stops, using stand-in calls and a local skill."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import modules

from moxi_launcher import compose, skills, writing_rules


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


def write(world, path, **kwargs):
    return call(world, tool="Write", given={"file_path": str(path), "content": "Plain words."},
                **kwargs)


def read(world, path, **kwargs):
    return call(world, given={"file_path": str(path)}, **kwargs)


def bash(world, command, **kwargs):
    return call(world, tool="Bash", given={"command": command}, **kwargs)


def quote(path):
    return f'"{path.as_posix()}"'


def launch(world, *, given=True):
    from moxi_launcher import listeners, store

    world.env[listeners.REQUEST_ENV] = "sample-request"
    conn = store.connect(env=world.env)
    try:
        store.insert(conn, request_id="sample-request", by="operator", harness="claude",
                     target="headless", cwd=str(world.main.parent),
                     values={skills.WRITING_GIVEN: given}, argv=(), env=world.env,
                     posture="go", session_id="s1")
        store.learn_session(conn, "sample-request", "learned", source="resume")
    finally:
        conn.close()


def refusal(request):
    answer = writing_rules.judge(request)
    return "" if answer is None else answer.reason


def test_session_without_stamp_has_no_stop_or_marks(world):
    world.env.pop(skills.WRITING_SKILL_ENV)
    assert not writing_rules.on_for(world.env)
    assert not refusal(read(world, world.main))
    assert not refusal(write(world, world.drafts_dir / "field-notes" / "entry.md"))
    assert not refusal(bash(world, "git commit"))
    assert not writing_rules._mark_dir("s1", None, world.env).exists()


def test_draft_writes_require_the_page_and_main_rules(world):
    path = world.drafts_dir / "field-notes" / "entry.md"
    message = refusal(write(world, path))
    assert str(world.main) in message
    assert str(world.page) in message
    assert not refusal(read(world, world.page))
    assert str(world.main) in refusal(write(world, path))
    assert not refusal(read(world, world.main))
    assert not refusal(write(world, path))


def test_giving_main_only_counts_for_the_launchs_main_agent(world):
    launch(world)
    path = world.drafts_dir / "field-notes" / "entry.md"
    for session_id in ("s1", "learned"):
        request = write(world, path, session_id=session_id)
        message = refusal(request)
        assert str(world.page) in message
        assert str(world.main) not in message
    for session_id, agent_id in (("s1", "worker"), ("inherited", None)):
        scope = {"session_id": session_id, "agent_id": agent_id}
        request = write(world, path, **scope)
        assert str(world.main) in refusal(request)
        assert not refusal(read(world, world.main, **scope))
        assert not refusal(read(world, world.page, **scope))
        assert not refusal(request)


def test_false_given_record_and_compaction(world):
    launch(world, given=False)
    path = world.drafts_dir / "field-notes" / "entry.md"
    assert str(world.main) in refusal(write(world, path))
    assert not refusal(read(world, world.main))
    assert not refusal(read(world, world.page))
    assert not refusal(write(world, path))
    writing_rules.on_ready(SimpleNamespace(source="compact", session_id="s1", env=world.env))
    assert str(world.main) in refusal(write(world, path))
    assert str(world.page) in refusal(write(world, path))


def test_existing_uncovered_drafts_are_free(world):
    existing = world.drafts_dir / "loose.md"
    existing.touch()
    old_dir = world.drafts_dir / "old"
    old_dir.mkdir()
    elsewhere = world.drafts_dir.parent / "another-project" / "drafts" / "entry.md"
    assert not refusal(write(world, existing))
    assert not refusal(write(world, old_dir / "entry.md"))
    assert not refusal(write(world, elsewhere))
    assert not refusal(bash(world, f"mv {quote(existing)} {quote(existing.with_name('renamed.md'))}"))
    assert not refusal(bash(world, f"mv {quote(existing)} {quote(elsewhere)}"))
    page_target = world.drafts_dir / "field-notes" / "entry.md"
    assert str(world.page) in refusal(bash(world, f"mv {quote(existing)} {quote(page_target)}"))


def test_new_drafts_need_a_page_dir(world):
    existing = world.drafts_dir.parent / "incoming.md"
    existing.touch()
    for path in ("loose.md", "field-notes", "misspelled/entry.md"):
        message = refusal(write(world, world.drafts_dir / path))
        assert "has no page folder" in message
        assert "field-notes" in message
    assert "has no page folder" in refusal(bash(
        world, f"cp {quote(existing)} {quote(world.drafts_dir)}"))
    assert "has no page folder" in refusal(bash(
        world, f"mkdir {quote(world.drafts_dir / 'misspelled')}"))
    assert str(world.page) in refusal(bash(
        world, f"mkdir {quote(world.drafts_dir / 'field-notes')}"))


def test_shell_reads_do_not_stop_but_redirection_does(world):
    path = world.drafts_dir / "field-notes" / "entry.md"
    assert not refusal(bash(world, f"cat {quote(path)}"))
    assert not refusal(bash(world, f"rg words {quote(path)}"))
    assert str(world.page) in refusal(bash(world, f"printf text > {quote(path)}"))


def test_a_shell_call_cannot_read_and_write_together(world):
    launch(world)
    path = world.drafts_dir / "field-notes" / "entry.md"
    command = f"cat {quote(world.page)}; echo draft > {quote(path)}"
    assert str(world.page) in refusal(bash(world, command))
    assert not writing_rules._has_read(writing_rules._mark_dir("s1", None, world.env), world.page)
    assert not refusal(bash(world, f"cat {quote(world.page)}"))
    assert str(world.page) in refusal(bash(world, command))
    assert not refusal(bash(world, f"echo draft > {quote(path)}"))


@pytest.mark.parametrize(("harness", "tool", "path_key", "text_key"), [
    ("antigravity", "write_file", "file_path", "content"),
    ("claude", "Edit", "file_path", "new_string"),
    ("copilot", "Write", "path", "file_text"),
    ("grok", "write", "file_path", "content"),
    ("muse", "write_file", "path", "content"),
    ("opencode", "write", "path", "content"),
    ("pi", "write", "path", "content"),
])
def test_write_tools_ask_for_draft_pages(world, harness, tool, path_key, text_key):
    path = world.drafts_dir / "field-notes" / "entry.md"
    request = call(world, harness, tool, given={path_key: str(path), text_key: "words"})
    assert str(world.page) in refusal(request)


@pytest.mark.parametrize(("harness", "tool"), [("codex", "apply_patch"), ("opencode", "patch")])
def test_patch_asks_for_all_the_draft_pages_it_adds(world, harness, tool):
    path = world.drafts_dir / "field-notes" / "entry.md"
    patch = f"*** Begin Patch\n*** Add File: {path}\n+words\n*** End Patch\n"
    assert str(world.page) in refusal(call(world, harness, tool, given={"command": patch}))


def test_draft_paths_follow_the_system_case_rules(world):
    import sys

    path = world.drafts_dir / "FIELD-NOTES" / "entry.md"
    expected = str(world.page) if os.name == "nt" or sys.platform == "darwin" else "no page folder"
    assert expected in refusal(write(world, path))


@pytest.mark.parametrize("place", ["site example.com", "app Example", "tool Example"])
def test_each_page_covers_its_drafts_dir(world, place):
    other = world.main.parent / "other.md"
    other.write_text(f"---\nplace: {place}\n---\nWords.\n", encoding="utf-8")
    page_dir = world.drafts_dir / "other"
    create = bash(world, f"mkdir {quote(page_dir)}")
    save = write(world, page_dir / "entry.md")

    for request in (create, save):
        message = refusal(request)
        assert str(world.main) in message
        assert str(other) in message
        assert str(world.page) not in message

    assert not refusal(read(world, world.main))
    assert not refusal(read(world, other))
    assert not refusal(create)
    page_dir.mkdir()
    assert not refusal(save)
    pages, _ = skills.writing_pages(world.main.parent)
    assert writing_rules.uncovered_drafts(world.drafts_dir, pages) == ()
    assert "Available pages: field-notes, other." in refusal(
        write(world, world.drafts_dir / "misspelled" / "entry.md"))


@pytest.mark.parametrize(("command", "place"), [
    ("git commit", "commit"),
    ("git -C 'work tree' -c core.editor=sample --no-pager commit --amend", "commit"),
    ("git commit -m '--dry-run'", "commit"),
    ("gh pr create --editor", "pull-request"),
    ("gh pr new", "pull-request"),
    ("gh pr --repo owner/project edit 7 --body-file words.md", "pull-request"),
    ("gh pr comment 7 --edit-last", "comment"),
    ("gh pr review 7 --comment", "comment"),
    ("gh issue comment 7 --editor", "comment"),
    ("gh discussion comment 7 --edit --body words", "comment"),
    ("gh release create v1 --notes-file notes.md", "release"),
    ("gh release edit v1 --notes words", "release"),
    ("gh release new v1", "release"),
    ("glab mr create", "pull-request"),
    ("glab mr new --description '--web'", "pull-request"),
    ("glab -R owner/project mr update 7 --description words", "pull-request"),
    ("glab mr approve 7", "comment"),
    ("glab mr note -m list 7", "comment"),
    ("glab mr comment update 7 --message words", "comment"),
    ("glab mr note draft update", "comment"),
    ("glab mr note draft publish", "comment"),
    ("glab issue note update 7 --message words", "comment"),
    ("glab release create v1", "release"),
])
def test_code_commands_require_their_own_pages(world, command, place):
    world.page.write_text(f"---\nplace: code {place}\n---\nWords.\n", encoding="utf-8")
    other = world.main.with_name("other.md")
    other.write_text("---\nplace: drafts\n---\nWords.\n", encoding="utf-8")
    world.env[skills.WRITING_SKILL_ENV] = json.dumps({
        "skill_dir": str(world.main.parent), "drafts_dir": None,
    })
    request = bash(world, command)
    message = refusal(request)
    assert str(world.page) in message and str(world.main) in message
    assert str(other) not in message
    assert not refusal(read(world, world.main))
    assert str(world.page) in refusal(request)
    assert not refusal(read(world, world.page))
    assert not refusal(request)


@pytest.mark.parametrize("command", [
    "echo git commit",
    "git -C commit log",
    "git --exec-path commit",
    "git commit --dry-run",
    "git commit -h",
    "gh pr create --help",
    "gh pr create --web",
    "gh pr create --dry-run",
    "gh pr view",
    "gh pr comment 7 --delete-last --yes",
    "gh api repos/owner/project/pulls --method POST",
    "gh release view v1",
    "glab mr note list 7",
    "glab mr note draft delete",
    "glab mr view 7",
    "glab mr create --fill --web=true",
    "glab release download v1",
])
def test_code_calls_that_do_not_create_or_edit_text_are_free(world, command):
    world.page.write_text("---\nplace: code commit, code pull-request, code comment, code release\n"
                          "---\nWords.\n", encoding="utf-8")
    assert not refusal(bash(world, command))


def test_code_and_draft_commands_ask_for_all_pages(world):
    launch(world)
    second = world.main.with_name("commit.md")
    second.write_text("---\nplace: code commit\n---\nWords.\n", encoding="utf-8")
    draft = world.main.with_name("applications.md")
    draft.write_text("---\nplace: drafts\n---\nWords.\n", encoding="utf-8")
    target = quote(world.drafts_dir / "applications" / "entry.md")
    command = f"git commit && echo draft > {target}"
    message = refusal(bash(world, command))
    assert all(str(page) in message for page in (world.page, second, draft))
    assert str(world.main) not in message
    for page in (world.page, second, draft):
        assert not refusal(read(world, page))
    assert not refusal(bash(world, command))
    assert str(world.main) in refusal(bash(world, "git commit", agent_id="helper"))
    assert str(world.main) in refusal(bash(world, "git commit", session_id="inherited"))


def test_powershell_call_operator_runs_a_code_command(world):
    command = f"& {quote(world.main.with_name('git.exe'))} commit"
    request = call(world, tool="PowerShell", given={"command": command})
    assert str(world.page) in refusal(request)


def test_reading_in_the_same_command_does_not_clear_the_code_stop(world):
    command = f"cat {quote(world.page)} && git commit"
    assert str(world.page) in refusal(bash(world, command))
    assert not writing_rules._has_read(writing_rules._mark_dir("s1", None, world.env), world.page)


def test_launch_warning_names_the_drafts_the_guard_leaves_free(world):
    (world.drafts_dir / "field-notes").mkdir()
    (world.drafts_dir / "archives").mkdir()
    (world.drafts_dir / "messages").mkdir()
    other = world.main.with_name("messages.md")
    other.write_text("---\nplace: tool Example\n---\nWords.\n", encoding="utf-8")
    pages, invalid = skills.writing_pages(world.main.parent)
    ctx = SimpleNamespace(writing_main=world.main, writing_drafts_dir=world.drafts_dir,
                          writing_invalid_places=invalid, writing_pages=pages, windows=False,
                          modules=())
    composition = SimpleNamespace(harness="claude", target="terminal", mode="interactive",
                                  expects_writing_main=True, start_plan=None)
    assert compose._writing_warnings(composition, ctx) == [
        "writes in my name: this launch can't stop the agent; it only gets the main page. "
        "The stop needs turns and sessions.",
        "writes in my name: no page covers drafts/archives",
    ]


def test_a_broken_check_allows_the_call_and_names_the_guard(world, monkeypatch):
    import importlib

    guards = importlib.import_module("moxi_turns.guards")
    run = importlib.import_module("moxi_turns.guards.run")
    guard_id = "launcher.writing-rules"
    loaded = guards.load(on=[guard_id], sessions=lambda target: (False, None))
    runner = run.GuardRunner("claude", settings=lambda: ([], 3000), load=lambda on: loaded,
                             record=lambda *args: None, clear=lambda key: None)

    def broken(*args):
        raise OSError("writing pages cannot be read")

    try:
        runner.reload()
        path = world.drafts_dir / "field-notes" / "entry.md"
        assert runner.ask(write(world, path), [guard_id]).deny is not None
        monkeypatch.setattr(skills, "writing_pages", broken)
        answer = runner.ask(write(world, path), [guard_id])
        assert answer.deny is None
        assert answer.broken == (run.break_line(guard_id, "it raised OSError: writing pages "
                                                "cannot be read"),)
    finally:
        runner.close()
