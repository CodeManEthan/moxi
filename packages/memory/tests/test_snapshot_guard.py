"""The snapshot-read guard: in a snapshot seat, a call that reads, searches or writes a
live place the run's protected paths name is refused, a read in the snapshot's frozen
notes passes, a write in the snapshot outside the run's work folder is refused, a loopback address is refused,
a sandboxed seat's write to a Claude Code settings file is refused, and a call it can't
judge is refused. Outside a seat it never acts. Calls are turns' own
`ToolCall`; turns' guard loader reads the installed entry points."""

import importlib
import json
import os
import re
import subprocess
import time
from pathlib import Path

import pytest
from memory_old_sessions import sessions_at_12
from moxi import modules
from moxi.paths import Layout, claude_home
from moxi_sessions import api as sessions

from moxi_memory import (index, links, module, snapshot, snapshot_guard, snapshot_sandbox,
                         snapshot_seat)

turns = modules.load("turns").api
readguard = importlib.import_module("moxi_sessions.readguard")

SESSION = "0190b000-0000-7000-8000-00000000b002"
AT = float(int(time.time()) - 3600)


@pytest.fixture(autouse=True)
def live_index(short_home):
    """A live index whose first full read is done: what a cut asks before it copies."""
    with index.writer() as w:
        conn = w.connect()
        index.meta_set(conn, "first_read", 1)
        conn.close()


@pytest.fixture(autouse=True)
def fresh():
    snapshot_guard.reset()
    yield
    snapshot_guard.reset()


def call(tool, tool_input, *, env, cwd, harness="claude"):
    return turns.ToolCall(harness=harness, session_id=SESSION, agent_id=None, tool=tool,
                          tool_use_id="toolu_1", input=tool_input, cwd=str(cwd), env=env)


def word(path) -> str:
    return Path(path).as_posix()


def names(text: str, name: str) -> bool:
    """Whether `text` holds `name` as a word or a part of a path, not inside a longer
    name such as a random temp folder's."""
    return re.search(rf"(?<![\w.-]){re.escape(name)}(?![\w.-])", text) is not None


class Seat:
    """A run on a snapshot, as an agent in its seat sees it: `judge` answers a call made
    in the run's environment, by default from its working folder."""

    def __init__(self, run, work, snapshot_dir):
        self.run, self.work, self.snapshot_dir = run, work, snapshot_dir
        self.env = {**os.environ, **run.env}
        self.notes = snapshot_dir / snapshot.NOTES_DIR
        #: A file of the frozen notes root: a read of it passes, wherever it is.
        self.frozen = self.notes / snapshot.NOTES_ROOT_DIR / "plan.md"

    def judge(self, tool, tool_input, *, harness="claude", cwd=None):
        got = snapshot_guard.judge(call(tool, tool_input, env=self.env, harness=harness,
                                        cwd=self.work if cwd is None else cwd))
        if got is not None:
            assert isinstance(got, turns.Deny)
            return got.reason
        return None

    def refused(self, *args, **kw) -> bool:
        return self.judge(*args, **kw) is not None


@pytest.fixture
def seat(tmp_path):
    """A seat on a snapshot cut an hour ago, working in its run's clone of the repo."""
    root = links.load(links.NOTES, snapshot.NOTES_INTERFACE).api.root()
    root.mkdir(parents=True, exist_ok=True)
    (Path(sessions.root("claude")) / "-p").mkdir(parents=True, exist_ok=True)
    repo = tmp_path / "proj"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    (repo / "README").write_text("readme\n")
    _git(repo, "add", "README")
    _git(repo, "commit", "-q", "-m", "readme", when=int(AT) - 100)
    added = snapshot.add(snapshot.Ask(name="g1", at=AT, repo_dirs=(str(repo),)))
    with snapshot_seat.make_snapshot_run("g1", launch_id="l1", work_dir=repo) as run:
        yield Seat(run, run.plan.seat_dir, added.path)


def live_notes() -> Path:
    return links.load(links.NOTES, snapshot.NOTES_INTERFACE).api.root()


def transcript() -> Path:
    return Path(sessions.root("claude")) / "-p" / f"{SESSION}.jsonl"


# -- reads, searches and writes of the frozen notes and of live places ------------------

def test_a_read_in_the_snapshots_notes_passes_and_a_grep_at_the_snapshot_is_refused(seat):
    frozen = seat.frozen
    assert seat.judge("Read", {"file_path": str(frozen)}) is None
    assert seat.judge("Grep", {"pattern": "plan", "path": str(seat.notes)}) is None
    assert seat.refused("Grep", {"pattern": "plan", "path": str(seat.snapshot_dir)})
    assert seat.refused("Grep", {"pattern": "plan", "path": str(seat.run.run_dir)})


def test_a_write_naming_a_live_notes_file_is_refused(seat):
    reason = seat.judge("Write", {"file_path": str(live_notes() / "new.md"),
                                  "content": "x"})
    assert reason is not None and "a live notes folder" in reason


def test_an_edit_of_a_live_module_file_is_refused(seat):
    target = Layout("sessions").state_dir() / "x.json"
    reason = seat.judge("Edit", {"file_path": str(target), "old_string": "a",
                                 "new_string": "b"})
    assert reason is not None and "a live Moxi module folder" in reason


def test_a_write_to_a_transcript_file_is_refused(seat):
    reason = seat.judge("Write", {"file_path": str(transcript()), "content": "{}"})
    assert reason is not None and "a live transcript folder" in reason


def test_a_write_in_the_snapshots_notes_is_refused(seat):
    frozen = seat.frozen
    for tool, tool_input in (("Write", {"file_path": str(seat.notes / "n.md"),
                                        "content": "x"}),
                             ("Edit", {"file_path": str(frozen), "old_string": "the",
                                       "new_string": "a"})):
        reason = seat.judge(tool, tool_input)
        assert reason is not None and "no agent changes" in reason, tool


# -- every tool kind the guard reads ---------------------------------------------------

def test_a_write_in_the_runs_work_passes_and_the_live_repo_is_refused(tmp_path):
    main, other = _linked_repo(tmp_path)
    added = snapshot.add(snapshot.Ask(name="g2", at=AT, repo_dirs=(str(main),)))
    with snapshot_seat.make_snapshot_run("g2", launch_id="l2", work_dir=main) as run:
        clone = run.run_dir / "work" / main.name
        seat = Seat(run, clone, added.path)
        assert seat.judge("Read", {"file_path": str(clone / "README")}) is None
        assert seat.judge("Write", {"file_path": str(clone / "new.md"), "content": "x"}) is None
        assert seat.refused("Grep", {"pattern": "x", "path": str(run.run_dir)})
        for tool, tool_input in (
                ("Write", {"file_path": str(main / "new.md"), "content": "x"}),
                ("Edit", {"file_path": str(main / "README"), "old_string": "a",
                          "new_string": "b"})):
            reason = seat.judge(tool, tool_input)
            assert reason is not None and "a live git repository" in reason, tool
        for tool, tool_input in (
                ("Bash", {"command": f"git -C {word(other)} status"}),
                ("Write", {"file_path": str(other / "new.md"), "content": "x"}),
                ("Edit", {"file_path": str(other / "README"), "old_string": "a",
                          "new_string": "b"})):
            reason = seat.judge(tool, tool_input)
            assert reason is not None and "a live linked worktree" in reason, tool


def test_a_seat_launched_from_a_seat_writes_in_the_callers_clone(seat):
    clone = seat.work
    with snapshot_seat.make_snapshot_run(str(seat.run.run_dir), launch_id="inner",
                                         work_dir=clone, env=seat.env) as inner:
        nested = Seat(inner, clone, seat.snapshot_dir)
        assert nested.judge("Write", {"file_path": str(clone / "new.md"),
                                      "content": "x"}) is None
        assert nested.refused("Write", {"file_path": str(inner.run_dir / "x.md"),
                                        "content": "x"})


def _linked_repo(tmp_path):
    main = tmp_path / "main"
    main.mkdir()
    _git(main, "init", "-q", "-b", "main")
    (main / "README").write_text("readme\n")
    _git(main, "add", "README")
    _git(main, "commit", "-q", "-m", "readme", when=int(AT) - 100)
    sha = _git(main, "rev-parse", "HEAD").strip()
    _git(main, "branch", "feature", sha)
    other = tmp_path / "other"
    _git(main, "worktree", "add", "-q", str(other), "feature")
    return main, other


def _git(repo, *args, when=None):
    env = {**os.environ, "GIT_AUTHOR_NAME": "Snapshot Test",
           "GIT_AUTHOR_EMAIL": "snapshot@example.com",
           "GIT_COMMITTER_NAME": "Snapshot Test",
           "GIT_COMMITTER_EMAIL": "snapshot@example.com"}
    if when is not None:
        env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = f"{when} +0000"
    done = subprocess.run(["git", "-C", os.fspath(repo), *args], env=env,
                          capture_output=True, text=True)
    if done.returncode != 0:
        raise AssertionError(f"git {args[0]} failed: {done.stderr}")
    return done.stdout


def test_every_tool_kind_is_refused_on_a_live_place_and_passes_in_the_work_dir(seat):
    live = live_notes() / "plan.md"
    mine = seat.work / "mine.md"
    for harness, tool, form in (
            ("claude", "Read", lambda p: {"file_path": str(p)}),
            ("claude", "Grep", lambda p: {"pattern": "x", "path": str(p)}),
            ("claude", "Glob", lambda p: {"pattern": "*.md", "path": str(p.parent)}),
            ("claude", "Bash", lambda p: {"command": f"cat {word(p)}"}),
            ("claude", "Write", lambda p: {"file_path": str(p), "content": "x"}),
            ("claude", "Edit", lambda p: {"file_path": str(p), "old_string": "a",
                                          "new_string": "b"}),
            ("claude", "MultiEdit", lambda p: {"file_path": str(p), "edits": [
                {"old_string": "a", "new_string": "b"}]}),
            ("claude", "NotebookEdit", lambda p: {"notebook_path": str(p),
                                                  "new_source": "x"}),
            ("codex", "Bash", lambda p: {"command": ["cat", str(p)]}),
            ("codex", "apply_patch", lambda p: {"command": "\n".join((
                "*** Begin Patch", f"*** Update File: {p}", "@@", "-a", "+b",
                "*** End Patch"))}),
            ("opencode", "write", lambda p: {"filePath": str(p), "content": "x"}),
            ("opencode", "edit", lambda p: {"filePath": str(p), "oldString": "a",
                                            "newString": "b"}),
            ("pi", "read", lambda p: {"path": str(p)}),
            ("pi", "grep", lambda p: {"pattern": "x", "path": str(p)}),
            ("pi", "find", lambda p: {"pattern": "*.md", "path": str(p.parent)}),
            ("pi", "ls", lambda p: {"path": str(p.parent)}),
            ("pi", "bash", lambda p: {"command": f"cat {word(p)}"}),
            ("pi", "write", lambda p: {"path": str(p), "content": "x"}),
            ("pi", "edit", lambda p: {"path": str(p), "edits": [{"oldText": "a",
                                                                 "newText": "b"}]}),
            ("copilot", "Read", lambda p: {"path": str(p)}),
            ("copilot", "Grep", lambda p: {"pattern": "x", "path": str(p)}),
            ("copilot", "Glob", lambda p: {"pattern": "*.md", "path": str(p.parent)}),
            ("copilot", "Bash", lambda p: {"command": f"cat {word(p)}"}),
            ("copilot", "Write", lambda p: {"path": str(p), "file_text": "x"}),
            ("copilot", "Edit", lambda p: {"path": str(p), "old_str": "a", "new_str": "b"}),
            ("muse", "read_file", lambda p: {"path": str(p)}),
            ("muse", "search", lambda p: {"pattern": "x", "paths": [str(p)]}),
            ("muse", "bash", lambda p: {"command": f"cat {word(p)}"}),
            ("muse", "bash_input", lambda p: {"command": f"cat {word(p)}",
                                              "chars": f"cat {word(p)}"}),
            ("muse", "monitor", lambda p: {"command": f"tail -f {word(p)}"}),
            ("muse", "powershell", lambda p: {"command": f"Get-Content '{p}'"}),
            ("muse", "powershell_input", lambda p: {"command": f"Get-Content '{p}'",
                                                    "chars": f"Get-Content '{p}'"}),
            ("muse", "write_file", lambda p: {"path": str(p), "content": "x"}),
            ("muse", "edit_file", lambda p: {"path": str(p), "find": "a",
                                             "replace": "b"}),
            ("grok", "read_file", lambda p: {"target_file": str(p)}),
            ("grok", "grep", lambda p: {"pattern": "x", "path": str(p)}),
            ("grok", "list_dir", lambda p: {"target_directory": str(p.parent)}),
            ("grok", "run_terminal_command", lambda p: {"command": f"cat {word(p)}"}),
            ("grok", "monitor", lambda p: {"command": f"tail -f {word(p)}"}),
            ("antigravity", "read_file", lambda p: {"Path": str(p)}),
            ("antigravity", "run_command", lambda p: {"CommandLine": f"cat {word(p)}",
                                                      "command": f"cat {word(p)}"}),
            ("antigravity", "write_file", lambda p: agy_write(p, Content="x")),
            ("antigravity", "edit_file", lambda p: agy_write(p, Target="a",
                                                             Replacement="b"))):
        assert seat.refused(tool, form(live), harness=harness), (harness, tool)
        assert seat.judge(tool, form(mine), harness=harness) is None, (harness, tool)


def test_the_runs_state_and_its_protected_paths_are_refused(seat):
    for path in (seat.run.run_dir / "state", seat.run.protected,
                 seat.snapshot_dir / snapshot.CUT_LIST):
        assert seat.refused("Read", {"file_path": str(path)}), path


def test_a_shell_command_naming_an_excepted_and_a_protected_path_is_refused(seat):
    frozen = word(seat.frozen)
    index = word(Layout("memory").cache_dir() / "index")
    assert seat.refused("Bash", {"command": f"cat {frozen} {index}"})
    assert seat.judge("Bash", {"command": f"cat {frozen}"}) is None
    assert seat.judge("Bash", {"command": f"grep -r plan {word(seat.notes)}"}) is None


def test_a_search_from_above_a_protected_place_is_refused(seat):
    home = Path.home()
    assert seat.refused("Grep", {"pattern": "x", "path": str(home)})
    assert seat.refused("Glob", {"pattern": "**/*.jsonl", "path": "/"})
    assert seat.refused("Bash", {"command": "ls"}, cwd=home)
    assert seat.refused("Grep", {"pattern": "x"}, cwd=home)
    assert seat.judge("Bash", {"command": "ls"}) is None
    assert seat.refused("Grep", {"pattern": "x"}, harness="copilot", cwd=home)
    assert seat.refused("Glob", {"pattern": "**/*.jsonl"}, harness="copilot", cwd=home)
    assert seat.refused("search", {"pattern": "x"}, harness="muse", cwd=home)
    assert seat.refused("bash", {"command": "ls", "workdir": str(home)}, harness="muse")
    assert seat.judge("search", {"pattern": "x", "paths": [str(seat.work)]},
                      harness="muse") is None


def test_a_copilot_or_muse_write_in_the_snapshots_notes_is_refused(seat):
    frozen = seat.frozen
    for harness, tool, tool_input in (
            ("copilot", "Write", {"path": str(seat.notes / "n.md"), "file_text": "x"}),
            ("copilot", "Edit", {"path": str(frozen), "old_str": "the", "new_str": "a"}),
            ("muse", "write_file", {"path": str(seat.notes / "n.md"), "content": "x"}),
            ("muse", "edit_file", {"path": str(frozen), "find": "the", "replace": "a"})):
        reason = seat.judge(tool, tool_input, harness=harness)
        assert reason is not None and "no agent changes" in reason, (harness, tool)


def agy_write(path, **given):
    """An Antigravity `write_file` or `edit_file` input as turns hands it to a guard: the
    agent's own fields, with the `file_path` and `content` turns' profile adds."""
    text = given.get("Content", given.get("Replacement", ""))
    return {"Path": str(path), **given, "file_path": str(path), "content": text}


def test_an_antigravity_write_in_the_snapshots_notes_is_refused(seat):
    for tool, tool_input in (
            ("write_file", agy_write(seat.notes / "n.md", Content="x")),
            ("edit_file", agy_write(seat.frozen, Target="the", Replacement="a"))):
        reason = seat.judge(tool, tool_input, harness="antigravity")
        assert reason is not None and "no agent changes" in reason, tool


def test_an_antigravity_write_is_judged_by_the_file_it_writes_alone(seat):
    live = str(live_notes() / "plan.md")
    for tool, given in (("write_file", {"Content": live}),
                        ("edit_file", {"Target": "a", "Replacement": live})):
        assert seat.judge(tool, agy_write(seat.work / "a.md", **given),
                          harness="antigravity") is None, tool
        text = given.get("Content", given.get("Replacement"))
        reason = seat.judge(tool, {**given, "content": text}, harness="antigravity")
        assert reason is not None and "can't judge" in reason, tool


def test_an_antigravity_read_with_no_path_cant_be_judged(seat):
    for tool_input in ({}, {"Path": ""}, {"Path": 3}):
        reason = seat.judge("read_file", tool_input, harness="antigravity")
        assert reason is not None and "can't judge" in reason, tool_input


def test_a_grok_or_antigravity_tool_nobody_named_is_read_by_its_input(seat):
    live = str(live_notes() / "plan.md")
    for harness in ("grok", "antigravity"):
        reason = seat.judge("some_new_tool", {"target_file": live}, harness=harness)
        assert reason is not None and "a live notes folder" in reason, harness
        reason = seat.judge("some_new_tool", {"url": "http://localhost:8765/"},
                            harness=harness)
        assert reason is not None and "a loopback address" in reason, harness
        assert seat.judge("some_new_tool", {"target_file": str(seat.work / "a.md")},
                          harness=harness) is None, harness


def test_a_grok_write_under_the_snapshot_is_not_refused_as_a_write(seat):
    # Grok's write tools have no known names, so none is read as a write; a Grok call that
    # names the frozen notes passes as a read of them would.
    assert seat.judge("some_new_tool", {"target_file": str(seat.frozen),
                                        "content": "x"}, harness="grok") is None


def test_grok_and_antigravity_file_tools_are_not_read_for_loopback(seat):
    work = seat.work
    for harness, tool, tool_input in (
            ("grok", "grep", {"pattern": "localhost", "path": str(work)}),
            ("grok", "read_file", {"target_file": str(work / "localhost")}),
            ("antigravity", "write_file", agy_write(work / "a.md",
                                                    Content="serve on 127.0.0.1"))):
        assert seat.judge(tool, tool_input, harness=harness) is None, (harness, tool)
    for harness, tool, tool_input in (
            ("grok", "run_terminal_command", {"command": "curl localhost:9000"}),
            ("antigravity", "run_command", {"CommandLine": "curl localhost:9000",
                                            "command": "curl localhost:9000"})):
        reason = seat.judge(tool, tool_input, harness=harness)
        assert reason is not None and "a loopback address" in reason, (harness, tool)


def test_a_grok_search_from_above_a_protected_place_is_refused(seat):
    home = Path.home()
    assert seat.refused("grep", {"pattern": "x"}, harness="grok", cwd=home)
    assert seat.refused("list_dir", {"target_directory": str(home)}, harness="grok")
    assert seat.refused("run_terminal_command", {"command": "ls"}, harness="grok", cwd=home)
    assert seat.judge("grep", {"pattern": "x"}, harness="grok") is None


def test_a_copilot_write_with_no_new_text_cant_be_judged(seat):
    reason = seat.judge("Write", {"path": str(seat.work / "a.md")}, harness="copilot")
    assert reason is not None and "can't judge" in reason


def test_history_files_are_refused(seat):
    assert seat.refused("Read", {"file_path": str(claude_home() / "history.jsonl")})
    assert seat.refused("Bash", {"command": f"tail {word(claude_home() / 'file-history')}"})


def test_moxi_sessions_passes_and_other_moxi_verbs_are_judged(seat):
    assert seat.judge("Bash", {"command": f"moxi sessions read {word(transcript())}"}) is None
    assert seat.refused("Bash", {"command": f"moxi memory search x {word(live_notes())}"})
    assert seat.refused("Bash", {"command": f"moxi sessions root; cat {word(transcript())}"})


def test_moxi_sessions_passes_no_redirect_into_a_live_place(seat):
    live = word(live_notes() / "x.md")
    for command in (f"moxi sessions read a > {live}", f"moxi sessions read a 2>> {live}",
                    f"moxi sessions list | tee {live}"):
        reason = seat.judge("Bash", {"command": command})
        assert reason is not None and "a live notes folder" in reason, command
    assert seat.judge("Bash", {"command": "moxi sessions read a > out.txt"}) is None


def test_a_command_that_changes_a_variable_the_launch_set_is_refused(seat):
    for name in seat.run.env:
        for command in (f"{name}= moxi sessions read a", f"env -u {name} moxi sessions read a",
                        f"export {name}=/x", f"unset {name}; moxi sessions read a",
                        f"(({name} = 1)); moxi sessions read a", f"let {name}++",
                        f"export {{{name},B}}=x", f"unset {name[:-2]}{{{name[-2:]},X}}",
                        f"declare -n r={name}; r=/x", f"echo ${{{name}:=/x}}",
                        f"grep -r {name} ."):
            reason = seat.judge("Bash", {"command": command})
            assert reason is not None and name in reason, command
    assert seat.refused("Monitor", {"command": "env -i moxi sessions list"})
    assert seat.refused("Bash", {"command": "unset $name"})
    for command in ("echo $MOXI_MEMORY_SNAPSHOT", 'echo "${MOXI_MEMORY_SNAPSHOT}"'):
        assert seat.judge("Bash", {"command": command}) is None, command
    assert seat.judge("Bash", {"command": "LANG=C env -u TERM sort a.md"}) is None


def test_the_variables_the_guard_keeps_are_the_ones_a_launch_sets(seat):
    assert set(snapshot_seat.seat_variables()) == set(seat.run.env)


# -- every tool, link and spelling -----------------------------------------------------

def test_a_tool_the_reader_doesnt_know_is_refused_on_a_live_place(seat):
    live, mine = live_notes() / "plan.md", seat.work / "mine.md"
    for harness, tool, form in (
            ("claude", "Monitor", lambda p: {"command": f"tail -f {word(p)}"}),
            ("claude", "PowerShell", lambda p: {"command": f"Get-Content '{p}'"}),
            ("claude", "LSP", lambda p: {"operation": "hover", "filePath": str(p)}),
            ("claude", "EnterWorktree", lambda p: {"path": str(p.parent)}),
            ("claude", "mcp__files__read", lambda p: {"path": str(p)}),
            ("claude", "mcp__files__read_all", lambda p: {"paths": [str(p)]}),
            ("pi", "fetch_file", lambda p: {"target": str(p)}),
            ("opencode", "bash", lambda p: {"command": f"cat {word(p)}"}),
            ("opencode", "shell", lambda p: {"command": f"cat {word(p)}"})):
        assert seat.refused(tool, form(live), harness=harness), (harness, tool)
        assert seat.judge(tool, form(mine), harness=harness) is None, (harness, tool)
    assert seat.judge("Agent", {"prompt": f"say what {live} held"}) is None


def test_a_link_into_a_live_place_is_followed(seat):
    live = live_notes()
    for name in ("a", "b"):
        (live / name).mkdir()
    (live / "b" / "x.md").write_text("x")
    (seat.work / "fl.md").symlink_to(live / "b" / "x.md")
    (seat.work / "nl").symlink_to(live / "a")
    (seat.work / "sub" / "deep").mkdir(parents=True)
    up = word(os.path.relpath(live, seat.work))
    for tool, tool_input in (("Bash", {"command": "cat fl.md"}),
                             ("Bash", {"command": "grep -r x nl"}),
                             ("Bash", {"command": "echo x > fl.md"}),
                             ("Bash", {"command": "cat nl/../b/x.md"}),
                             ("Read", {"file_path": "nl/../b/x.md"}),
                             ("Bash", {"command": f"cat sub/*/../../{up}/b/x.md"}),
                             ("Glob", {"pattern": f"sub/*/../../{up}/**"})):
        assert seat.refused(tool, tool_input), tool_input
    assert seat.judge("Bash", {"command": "cat mine.md sub/../mine.md"}) is None


def test_a_live_path_written_in_full_is_refused_in_every_spelling(seat):
    live, home = word(live_notes()), word(Path.home())
    for command in (f"cat {{{live},/x}}/plan.md", f"curl file://{live}/plan.md",
                    f"grep -f{live}/plan.md a", f"tar -C{live} -cf - .",
                    f"docker run -v {live}:/m x"):
        assert seat.refused("Bash", {"command": command}), command
        assert seat.judge("Bash", {"command": command.replace(live, word(seat.work))}) \
            is None, command
    assert seat.refused("Glob", {"pattern": f"{{{live},{home}/x}}/**"})


def test_a_call_that_cant_be_read_is_refused(seat):
    no_home = dict(seat.run.env)

    def refused(tool, tool_input, *, env=seat.env, cwd=seat.work):
        got = snapshot_guard.judge(turns.ToolCall(
            harness="claude", session_id=SESSION, agent_id=None, tool=tool,
            input=tool_input, cwd=None if cwd is None else str(cwd), env=env))
        return got is not None and "can't judge" in got.reason

    assert refused("Bash", {"command": "$(" * 3000 + "cat x" + ")" * 3000})
    assert refused("Bash", {"command": "cat ../x.md"}, cwd=None)
    assert refused("Read", {"file_path": "x.md"}, cwd=None)
    assert refused("Grep", {"pattern": "x"}, cwd=None)
    assert refused("Bash", {"command": "cat ~/x.md"}, env=no_home)
    assert refused("Write", {"file_path": str(live_notes() / "x.md")})
    for command in ("date", "git status"):
        assert not refused("Bash", {"command": command}, cwd=None, env=no_home), command


def test_a_notebook_cell_cant_be_deleted_in_the_frozen_notes(seat):
    def delete(at):
        return seat.judge("NotebookEdit", {"notebook_path": str(at / "a.ipynb"),
                                           "cell_id": "1", "edit_mode": "delete"})

    assert "no agent changes" in (delete(seat.notes) or "")
    assert delete(live_notes()) is not None and delete(seat.work) is None


def test_a_long_command_works_out_each_path_once(seat, monkeypatch):
    for i in range(200):
        (seat.work / "src" / "pkg" / f"m{i}").mkdir(parents=True)
    asked: list[str] = []

    def counted(real):
        def counting(path, *a, **kw):
            asked.append(os.fspath(path))
            return real(path, *a, **kw)
        return counting

    for name in ("realpath", "lexists"):
        monkeypatch.setattr(os.path, name, counted(getattr(os.path, name)))
    command = "git add " + " ".join(f"src/pkg/m{i}/f{i}.py" for i in range(200))
    assert seat.judge("Bash", {"command": command}) is None
    # Each file and its folder looked up once, and the folder resolved once.
    assert 200 <= len([p for p in asked if "pkg" in Path(p).parts]) <= 3 * 200 + 1


def test_a_command_past_the_readers_bounds_is_refused_and_a_long_one_is_not(
        seat, monkeypatch):
    def judged(command):
        return seat.judge("Bash", {"command": command})

    names = " ".join(f"f{i}" for i in range(150))
    with monkeypatch.context() as patched:
        patched.setattr(importlib.import_module("moxi_sessions.strictread"), "LOOKUPS", 100)
        assert "can't judge" in (judged(f"ls {names}") or "")
    assert judged(f"ls {names}") is None
    assert judged("cat > a.md <<'E'\n" + "a / b, {c,d}\n" * 3000 + "E\n") is None
    assert judged("curl -d '" + '{"a":1,"b":{"c":"x/y"}},' * 800 + "' x") is None


# -- loopback --------------------------------------------------------------------------

def test_a_loopback_address_is_refused_outside_the_file_tools(seat):
    for tool, tool_input in (("Bash", {"command": "curl -s http://127.0.0.1:8765/api"}),
                             ("Bash", {"command": "curl localhost:9000"}),
                             ("WebFetch", {"url": "http://[::1]:3000/", "prompt": "x"}),
                             ("mcp__moxi__recall", {"query": "x", "at": "http://localhost"})):
        reason = seat.judge(tool, tool_input)
        assert reason is not None and "a loopback address" in reason, tool
    assert seat.judge("Grep", {"pattern": "localhost", "path": str(seat.work)}) is None
    assert seat.judge("Write", {"file_path": str(seat.work / "a.md"),
                                "content": "serve on 127.0.0.1"}) is None
    assert seat.judge("Bash", {"command": "curl https://example.org/localhost-dev"}) is None


# -- failing closed, and outside a seat ------------------------------------------------

def test_a_run_whose_protected_paths_dont_read_refuses_every_call(seat):
    os.chmod(seat.run.protected, 0o600)
    seat.run.protected.write_text("{}")
    reason = seat.judge("Read", {"file_path": str(seat.work / "a.md")})
    assert reason is not None and "can't judge" in reason
    seat.run.protected.unlink()
    assert seat.refused("Bash", {"command": "ls"})


def test_a_pi_path_its_reader_cant_place_is_refused(seat):
    reason = seat.judge("read", {"path": "file:///w/%zz"}, harness="pi")
    assert reason is not None and "can't judge" in reason


def test_outside_a_seat_the_guard_never_acts(tmp_path):
    env = {k: v for k, v in os.environ.items() if k != snapshot_guard.SNAPSHOT_ENV}
    got = snapshot_guard.judge(call("Read", {"file_path": str(live_notes() / "a.md")},
                                    env=env, cwd=tmp_path))
    assert got is None
    assert snapshot_guard.in_seat(env) is False


def test_in_a_seat_a_sessions_without_interface_14_has_every_call_refused(seat):
    with sessions_at_12():
        for harness, tool, tool_input in (
                ("claude", "Read", {"file_path": str(seat.work / "a.md")}),
                ("claude", "Read", {"file_path": str(seat.frozen)}),
                ("claude", "Write", {"file_path": str(seat.work / "a.md"), "content": "x"}),
                ("claude", "Bash", {"command": "ls"}),
                ("codex", "Bash", {"command": "ls"}),
                ("opencode", "bash", {"command": "ls"}),
                ("pi", "read", {"path": str(seat.work / "a.md")})):
            reason = seat.judge(tool, tool_input, harness=harness)
            assert reason is not None and "can't judge" in reason, (harness, tool)
            assert "sessions with interface 14" in reason, (harness, tool)
    assert seat.judge("Read", {"file_path": str(seat.work / "a.md")}) is None


def test_a_sessions_without_interface_14_leaves_a_session_outside_a_seat_alone(tmp_path):
    env = {k: v for k, v in os.environ.items() if k != snapshot_guard.SNAPSHOT_ENV}
    with sessions_at_12():
        with pytest.raises(LookupError, match="interface 14"):
            snapshot_guard.sessions_api()
        assert snapshot_guard.in_seat(env) is False
        for tool, tool_input in (("Read", {"file_path": str(live_notes() / "a.md")}),
                                 ("Bash", {"command": f"cat {word(transcript())}"})):
            assert snapshot_guard.judge(call(tool, tool_input, env=env, cwd=tmp_path)) is None


def test_the_guard_runs_in_a_seat_while_its_setting_reads_true(seat, tmp_path):
    assert snapshot_guard.in_seat(seat.env) is True
    off = tmp_path / "off"
    (off / "memory").mkdir(parents=True)
    (off / "memory" / "config.toml").write_text("[guard]\nsnapshot_read = false\n")
    assert snapshot_guard.in_seat({**seat.env, "MOXI_MEMORY_CONFIG_HOME": str(off)}) is False
    (off / "memory" / "config.toml").write_text("[guard\n")
    assert snapshot_guard.in_seat({**seat.env, "MOXI_MEMORY_CONFIG_HOME": str(off)}) is True


def test_the_refusal_points_to_the_frozen_notes_and_sessions_and_names_no_snapshot(seat):
    reason = seat.judge("Read", {"file_path": str(transcript())})
    assert str(seat.notes) in reason and "moxi sessions read <session>" in reason
    assert not names(reason, "g1")


def test_names_finds_a_word_or_a_path_part_and_not_a_random_temp_name():
    assert names("the snapshot g1 is cut", "g1")
    assert names("under /x/snapshots/g1/notes", "g1")
    assert names("C:\\x\\g1\\notes", "g1")
    assert not names("/tmp/mx-g1q_ZVuez7/pytest-0/home and /var/tmp/g1her0/g", "g1")


# -- the registration ------------------------------------------------------------------

def test_turns_loads_the_guard_from_memorys_entry_point():
    guards = importlib.import_module("moxi_turns.guards")

    loaded = guards.load(on=[snapshot_guard.GUARD_ID])
    found = {f.id: f for f in (*loaded.on, *loaded.off)}
    assert snapshot_guard.GUARD_ID in found, loaded.problems
    assert not [p for p in loaded.problems if snapshot_guard.GUARD_ID in str(p)]
    guard = found[snapshot_guard.GUARD_ID].guard
    assert guard.on_error == "deny" and guard.who == turns.Guard.who and guard.switch is None
    assert guard.sessions == "moxi_memory.snapshot_guard:in_seat"
    assert guard.calls == snapshot_guard.CALLS


def test_memory_declares_the_seat_variable_a_launch_stamps():
    assert snapshot_guard.SNAPSHOT_ENV in module.SESSION_ENV
    assert snapshot_guard.SNAPSHOT_ENV in module.INTERNAL_ENV
    assert snapshot_seat.SNAPSHOT_ENV == snapshot_guard.SNAPSHOT_ENV
    assert snapshot_guard.SNAPSHOT_ENV in modules.session_env()


# -- a sandboxed seat's Claude Code settings files -------------------------------------

@pytest.fixture
def sandboxed_seat(tmp_path, monkeypatch):
    """A seat like `seat`, made sandboxed. The sandbox runs on Linux and macOS; the guard's
    part of it is read here on every system, so the run is made as on Linux."""
    monkeypatch.setattr(snapshot_sandbox, "_platform", lambda: "linux")
    root = links.load(links.NOTES, snapshot.NOTES_INTERFACE).api.root()
    root.mkdir(parents=True, exist_ok=True)
    (Path(sessions.root("claude")) / "-p").mkdir(parents=True, exist_ok=True)
    repo = tmp_path / "proj"
    (repo / "sub").mkdir(parents=True)
    _git(repo, "init", "-q", "-b", "main")
    (repo / "sub" / "README").write_text("readme\n")
    _git(repo, "add", "sub/README")
    _git(repo, "commit", "-q", "-m", "readme", when=int(AT) - 100)
    added = snapshot.add(snapshot.Ask(name="g5", at=AT, repo_dirs=(str(repo),)))
    with snapshot_seat.make_snapshot_run("g5", launch_id="l5", work_dir=repo / "sub",
                                         sandboxed=True) as run:
        yield Seat(run, run.plan.seat_dir, added.path)


def settings_files(seat) -> list[Path]:
    """A settings file at the clone root, in the working folder, in the run's work/ and in
    the harness's own folder."""
    clone = seat.work.parent
    home = snapshot_sandbox.harness_home(seat.env)
    assert home is not None
    return [clone / ".claude" / "settings.json", seat.work / ".claude" / "settings.local.json",
            clone.parent / ".claude" / "settings.json", home / "settings.json",
            home / "settings.local.json"]


def test_a_sandboxed_seats_write_or_edit_to_a_claude_settings_file_is_refused(
        sandboxed_seat):
    for path in settings_files(sandboxed_seat):
        for tool, tool_input in (
                ("Write", {"file_path": str(path), "content": "{}"}),
                ("Edit", {"file_path": str(path), "old_string": "a", "new_string": "b"})):
            reason = sandboxed_seat.judge(tool, tool_input)
            assert reason is not None and "a Claude Code settings file" in reason, (tool, path)
    relative = sandboxed_seat.judge("Write", {"file_path": ".claude/settings.json",
                                              "content": "{}"})
    assert relative is not None and "settings file" in relative


def test_a_sandboxed_seats_other_writes_in_its_clone_pass(sandboxed_seat):
    work = sandboxed_seat.work
    for path in (work / "notes.md", work / ".claude" / "commands" / "x.md",
                 work / "settings.json"):
        assert sandboxed_seat.judge("Write", {"file_path": str(path), "content": "x"}) is None
    assert sandboxed_seat.judge("Read", {"file_path": str(work / ".claude" / "settings.json")
                                         }) is None


def test_an_unsandboxed_seat_writes_its_settings_files(seat):
    clone = seat.work
    home = snapshot_sandbox.harness_home(seat.env)
    for path in (clone / ".claude" / "settings.json", home / "settings.json"):
        assert seat.judge("Write", {"file_path": str(path), "content": "{}"}) is None, path


# -- Windows' and macOS' path forms ----------------------------------------------------

WIN_HOME = "C:\\Users\\Some One"
WIN_DATA = WIN_HOME + "\\AppData\\Local\\moxi\\memory"
WIN_SNAPSHOT = WIN_DATA + "\\snapshots\\0190"
WIN_NOTES = WIN_HOME + "\\notes"
WIN_ROOT = WIN_HOME + "\\.claude\\projects"


def hand_run(tmp_path, *, snapshot_dir, entries) -> dict[str, str]:
    """A run folder whose protected paths are `entries`, and the environment of its
    seat."""
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / snapshot_seat.PROTECTED).write_text(json.dumps({
        "protected": snapshot_seat.PROTECTED_FORMAT, "snapshot": snapshot_dir,
        "run": snapshot_dir + "\\runs\\l1",
        "entries": [{"kind": kind, "path": path, "real": path,
                     "exceptions": [{"path": e, "real": e} for e in outs]}
                    for kind, path, outs in entries]}))
    return {**dict(os.environ, HOME=WIN_HOME, USERPROFILE=WIN_HOME),
            snapshot_guard.SNAPSHOT_ENV: str(run_dir)}


@pytest.fixture
def windows_rules(monkeypatch):
    """sessions' reader reading paths as it does on Windows, on any system."""
    monkeypatch.setattr(readguard, "_WINDOWS", True)
    monkeypatch.setattr(readguard, "_SEP", "\\")
    monkeypatch.setattr(readguard, "_SEPS", "/\\")
    monkeypatch.setattr(readguard, "own_moxi", lambda: "C:\\venv\\Scripts\\moxi")


def test_on_windows_every_tool_kind_is_judged_in_either_spelling_and_any_case(
        windows_rules, tmp_path):
    env = hand_run(tmp_path, snapshot_dir=WIN_SNAPSHOT, entries=[
        ("module", WIN_DATA, [WIN_SNAPSHOT + "\\notes"]), ("notes", WIN_NOTES, []),
        ("transcripts", WIN_ROOT, [])])

    def refused(tool, tool_input, harness="claude"):
        return snapshot_guard.judge(call(tool, tool_input, env=env, harness=harness,
                                         cwd="C:\\work\\project")) is not None

    frozen = "c:/users/SOME ONE/appdata/local/MOXI/memory/snapshots/0190/notes/plan.md"
    for path in (WIN_NOTES + "\\plan.md", "c:/users/some one/NOTES/plan.md",
                 "~/notes/plan.md", WIN_ROOT + "\\-p\\a.jsonl", WIN_DATA + "\\index"):
        assert refused("Read", {"file_path": path}), path
        assert refused("Write", {"file_path": path, "content": "x"}), path
        assert refused("Bash", {"command": f'cat "{path.replace(chr(92), "/")}"'}), path
        assert refused("write", {"path": path, "content": "x"}, harness="pi"), path
    assert not refused("Read", {"file_path": frozen})
    assert not refused("Read", {"file_path": "C:\\work\\project\\a.md"})
    assert refused("Write", {"file_path": frozen, "content": "x"})
    assert refused("Grep", {"pattern": "x", "path": "C:/Users/Some One/AppData"})
    assert refused("Bash", {"command": f'cat "{frozen}" "C:/Users/Some One/notes/a.md"'})
    assert not refused("Bash", {"command": f'cat "{frozen}"'})


def test_on_macos_a_protected_path_in_another_case_is_judged(monkeypatch, tmp_path):
    monkeypatch.setattr(readguard, "_MACOS", True, raising=False)
    data, notes = str(tmp_path / "data"), str(tmp_path / "notes")
    snap = data + "/snapshots/0190"
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / snapshot_seat.PROTECTED).write_text(json.dumps({
        "protected": snapshot_seat.PROTECTED_FORMAT, "snapshot": snap, "run": str(run_dir),
        "entries": [{"kind": "module", "path": data, "real": data,
                     "exceptions": [{"path": snap + "/notes", "real": snap + "/notes"}]},
                    {"kind": "notes", "path": notes, "real": notes, "exceptions": []}]}))
    env = {**os.environ, snapshot_guard.SNAPSHOT_ENV: str(run_dir)}

    def refused(tool, tool_input):
        return snapshot_guard.judge(call(tool, tool_input, env=env, cwd=tmp_path / "w")) \
            is not None

    upper = str(tmp_path / "NOTES" / "a.md")
    assert refused("Read", {"file_path": upper})
    assert refused("Write", {"file_path": upper, "content": "x"})
    assert refused("Bash", {"command": f'cat "{upper}"'})
    assert not refused("Read", {"file_path": str(tmp_path / "DATA/Snapshots/0190/NOTES/a.md")})
    assert refused("Read", {"file_path": str(tmp_path / "DATA/Snapshots/0190/cache/x")})


