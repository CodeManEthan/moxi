"""The transcript-read guard on Grok's and Antigravity's tools: each judged by its own
fields, a relative path placed in the working directory, a pathless search reading the
working directory, their shell tools read as sh (and as PowerShell too on Windows), an
Antigravity `read_file` with no `Path` it can read raising, and `named_under`, plain and
strict, reading the same tools. Calls are turns' own `ToolCall`."""

from __future__ import annotations

import dataclasses
import importlib
import logging
from pathlib import Path

import pytest

from moxi import modules
from moxi_sessions import readguard

turns = modules.load("turns").api

SESSION = "0190b000-0000-7000-8000-0000000004c1"
TRANSCRIPT = f"{SESSION}.jsonl"


@pytest.fixture(autouse=True)
def fresh():
    readguard.reset()
    yield
    readguard.reset()


@pytest.fixture
def spots(tmp_path) -> dict[str, Path]:
    """A Grok root and an Antigravity root, each holding a transcript, and a work folder
    beside them."""
    top = tmp_path / "spots"
    grok = top / "grok-sessions"
    antigravity = top / "antigravity-brain"
    for made_dir in (grok / "s1", antigravity / "c1", top / "work" / "src"):
        made_dir.mkdir(parents=True)
    for session_dir in (grok / "s1", antigravity / "c1"):
        (session_dir / TRANSCRIPT).write_text("{}\n", encoding="utf-8")
    return {"top": top, "grok": grok, "antigravity": antigravity, "work": top / "work"}


def word(path) -> str:
    return Path(path).as_posix()


def make(harness, tool, tool_input, *, cwd, env=None):
    return turns.ToolCall(harness=harness, session_id=SESSION, agent_id=None, tool=tool,
                          tool_use_id="toolu_1", input=tool_input, cwd=str(cwd),
                          env=env or {"HOME": "/home/you"})


def refusal(spots, harness, tool, tool_input, *, cwd=None) -> str | None:
    """The guard's refusal of the call against the two roots, or None."""
    return readguard.decide(make(harness, tool, tool_input,
                                 cwd=spots["work"] if cwd is None else cwd),
                            roots=[("grok", str(spots["grok"])),
                                   ("antigravity", str(spots["antigravity"]))],
                            archives=(), cowork_roots=())


def assert_refused(reason, harness, root):
    assert reason is not None
    assert f"the {harness} transcript root {root}" in reason, reason
    assert f"moxi sessions read <session> --harness {harness}" in reason, reason


# --- each tool by its fields ------------------------------------------------------------

def test_groks_read_file_is_judged_by_its_target_file(spots):
    t = spots["grok"] / "s1" / TRANSCRIPT
    assert_refused(refusal(spots, "grok", "read_file", {"target_file": str(t)}),
                   "grok", spots["grok"])
    assert_refused(refusal(spots, "grok", "read_file", {"target_file": TRANSCRIPT},
                           cwd=spots["grok"] / "s1"), "grok", spots["grok"])
    assert refusal(spots, "grok", "read_file", {"target_file": "src/a.py"}) is None
    assert refusal(spots, "grok", "read_file",
                   {"target_file": str(spots["work"] / "a.py")}) is None
    # Another field than its own names nothing.
    assert refusal(spots, "grok", "read_file", {"path": str(t)}) is None


@pytest.mark.parametrize(("tool", "key"), [("grep", "path"),
                                           ("list_dir", "target_directory")])
def test_groks_grep_and_list_dir_reach_what_they_name_and_below(spots, tool, key):
    extra = {"pattern": "x", "glob": "*.jsonl"} if tool == "grep" else {}
    for given in (str(spots["grok"]), str(spots["grok"] / "s1"),
                  str(spots["grok"] / "s1" / TRANSCRIPT)):
        assert_refused(refusal(spots, "grok", tool, {key: given, **extra}),
                       "grok", spots["grok"])
    assert_refused(refusal(spots, "grok", tool, {key: "s1", **extra}, cwd=spots["grok"]),
                   "grok", spots["grok"])
    assert refusal(spots, "grok", tool, {key: "src", **extra}) is None
    assert refusal(spots, "grok", tool, {key: str(spots["work"]), **extra}) is None
    # A search above a root passes, as every harness's does.
    assert refusal(spots, "grok", tool, {key: str(spots["top"]), **extra}) is None


@pytest.mark.parametrize("tool", ["grep", "list_dir"])
def test_a_pathless_grok_search_reads_its_working_dir(spots, tool):
    extra = {"pattern": "x"} if tool == "grep" else {}
    for empty in ({}, {"path": ""}, {"target_directory": ""}):
        tool_input = {**extra, **empty}
        assert_refused(refusal(spots, "grok", tool, tool_input, cwd=spots["grok"]),
                       "grok", spots["grok"])
        assert_refused(refusal(spots, "grok", tool, tool_input, cwd=spots["grok"] / "s1"),
                       "grok", spots["grok"])
        assert refusal(spots, "grok", tool, tool_input, cwd=spots["work"]) is None


def test_a_grok_greps_glob_filters_names_and_is_not_joined(spots):
    glob = f"{word(spots['grok'])}/**/*.jsonl"
    assert refusal(spots, "grok", "grep", {"pattern": "x", "glob": glob}) is None
    assert refusal(spots, "grok", "grep", {"pattern": "x", "glob": "s1/*.jsonl"},
                   cwd=spots["top"]) is None


# --- the tools of Grok's other tool sets ------------------------------------------------

@pytest.mark.parametrize(("tool", "key"), [("Read", "path"), ("hashline_read", "target_file")])
def test_the_other_sets_reads_are_judged_by_their_own_field(spots, tool, key):
    t = spots["grok"] / "s1" / TRANSCRIPT
    assert_refused(refusal(spots, "grok", tool, {key: str(t), "offset": 1}),
                   "grok", spots["grok"])
    assert_refused(refusal(spots, "grok", tool, {key: TRANSCRIPT}, cwd=spots["grok"] / "s1"),
                   "grok", spots["grok"])
    assert refusal(spots, "grok", tool, {key: "src/a.py"}) is None
    assert refusal(spots, "grok", tool, {key: str(spots["work"] / "a.py")}) is None
    # A read reaches only its file: the folder above a root passes.
    assert refusal(spots, "grok", tool, {key: str(spots["top"])}) is None


def test_the_codex_sets_read_file_is_judged_by_its_file_path_too(spots):
    t = spots["grok"] / "s1" / TRANSCRIPT
    beside = str(spots["work"] / "a.py")
    assert_refused(refusal(spots, "grok", "read_file", {"file_path": str(t)}),
                   "grok", spots["grok"])
    assert_refused(refusal(spots, "grok", "read_file", {"file_path": TRANSCRIPT},
                           cwd=spots["grok"] / "s1"), "grok", spots["grok"])
    assert refusal(spots, "grok", "read_file", {"file_path": "src/a.py"}) is None
    assert refusal(spots, "grok", "read_file", {"file_path": beside}) is None
    assert refusal(spots, "grok", "read_file", {"file_path": str(spots["top"])}) is None
    # A call that names both fields is read by both.
    for both in ({"target_file": beside, "file_path": str(t)},
                 {"target_file": str(t), "file_path": beside}):
        assert_refused(refusal(spots, "grok", "read_file", both), "grok", spots["grok"])
    assert refusal(spots, "grok", "read_file",
                   {"target_file": beside, "file_path": "src/a.py"}) is None
    got = make("grok", "read_file", {"file_path": str(t)}, cwd=spots["work"])
    assert readguard.named_under(got, [str(spots["grok"])]) == (str(spots["grok"]),)


def test_the_codex_sets_list_dir_is_judged_by_its_dir_path_too(spots):
    for given in (str(spots["grok"]), str(spots["grok"] / "s1")):
        assert_refused(refusal(spots, "grok", "list_dir", {"dir_path": given}),
                       "grok", spots["grok"])
    assert_refused(refusal(spots, "grok", "list_dir", {"dir_path": "s1"}, cwd=spots["grok"]),
                   "grok", spots["grok"])
    assert refusal(spots, "grok", "list_dir", {"dir_path": "src"}) is None
    assert refusal(spots, "grok", "list_dir", {"dir_path": str(spots["work"])}) is None
    assert refusal(spots, "grok", "list_dir", {"dir_path": str(spots["top"])}) is None
    # A call that names both fields is read by both, and the working directory only when
    # it names neither.
    work = str(spots["work"])
    for both in ({"target_directory": work, "dir_path": str(spots["grok"])},
                 {"target_directory": str(spots["grok"]), "dir_path": work}):
        assert_refused(refusal(spots, "grok", "list_dir", both), "grok", spots["grok"])
    assert refusal(spots, "grok", "list_dir", {"target_directory": work,
                                               "dir_path": str(spots["work"] / "src")},
                   cwd=spots["grok"]) is None
    assert refusal(spots, "grok", "list_dir", {"dir_path": work}, cwd=spots["grok"]) is None
    for neither in ({}, {"dir_path": ""}, {"target_directory": "", "dir_path": ""}):
        assert_refused(refusal(spots, "grok", "list_dir", neither, cwd=spots["grok"]),
                       "grok", spots["grok"])
        assert refusal(spots, "grok", "list_dir", neither, cwd=spots["work"]) is None
    got = make("grok", "list_dir", {"dir_path": str(spots["top"])}, cwd=spots["work"])
    assert readguard.named_under(got, [str(spots["grok"])], reach=True) == (
        str(spots["grok"]),)


SET_SEARCHES = (("Grep", "path"), ("hashline_grep", "path"), ("grep_files", "path"),
                ("Glob", "target_directory"))


@pytest.mark.parametrize(("tool", "key"), SET_SEARCHES)
def test_the_other_sets_searches_reach_what_they_name_and_below(spots, tool, key):
    extra = {"glob_pattern": "**/*.py"} if tool == "Glob" else {
        "pattern": "x", "glob": "*.jsonl", "include": "*.jsonl"}
    for given in (str(spots["grok"]), str(spots["grok"] / "s1")):
        assert_refused(refusal(spots, "grok", tool, {key: given, **extra}),
                       "grok", spots["grok"])
    assert_refused(refusal(spots, "grok", tool, {key: "s1", **extra}, cwd=spots["grok"]),
                   "grok", spots["grok"])
    assert refusal(spots, "grok", tool, {key: "src", **extra}) is None
    assert refusal(spots, "grok", tool, {key: str(spots["top"]), **extra}) is None
    # With no path it searches the working directory.
    assert_refused(refusal(spots, "grok", tool, extra, cwd=spots["grok"]), "grok",
                   spots["grok"])
    assert refusal(spots, "grok", tool, extra, cwd=spots["work"]) is None


def test_a_globs_pattern_is_joined_to_its_base_up_to_its_first_wildcard(spots):
    glob = {"target_directory": str(spots["top"])}
    assert_refused(refusal(spots, "grok", "Glob", {**glob, "glob_pattern": "grok-sessions/*"}),
                   "grok", spots["grok"])
    assert_refused(refusal(spots, "grok", "Glob", {
        "glob_pattern": f"{word(spots['grok'])}/**/*.jsonl"}), "grok", spots["grok"])
    assert refusal(spots, "grok", "Glob", {**glob, "glob_pattern": "**/*.jsonl"}) is None
    assert refusal(spots, "grok", "Glob", {**glob, "glob_pattern": "work/*"}) is None


def test_the_other_sets_shell_is_read_in_its_working_dir(spots):
    t = word(spots["grok"] / "s1" / TRANSCRIPT)
    assert_refused(refusal(spots, "grok", "Shell", {"command": f"cat {t}"}),
                   "grok", spots["grok"])
    assert_refused(refusal(spots, "grok", "Shell", {
        "command": f"tail -f s1/{TRANSCRIPT}", "working_directory": str(spots["grok"])}),
                   "grok", spots["grok"])
    assert_refused(refusal(spots, "grok", "Shell", {
        "command": f"cat s1/{TRANSCRIPT}", "working_directory": "../grok-sessions"}),
                   "grok", spots["grok"])
    # The same words pass where they run in a folder that holds no transcript.
    assert refusal(spots, "grok", "Shell", {
        "command": f"cat s1/{TRANSCRIPT}", "working_directory": str(spots["work"])}) is None
    assert refusal(spots, "grok", "Shell", {"command": f"cat s1/{TRANSCRIPT}"},
                   cwd=spots["grok"]) is not None
    assert refusal(spots, "grok", "Shell", {"command": f"moxi sessions find {t}"}) is None
    assert refusal(spots, "grok", "Shell", {"command": "pytest -q"}) is None


def test_antigravitys_read_file_is_judged_by_its_path(spots):
    t = spots["antigravity"] / "c1" / TRANSCRIPT
    assert_refused(refusal(spots, "antigravity", "read_file", {"Path": str(t)}),
                   "antigravity", spots["antigravity"])
    assert_refused(refusal(spots, "antigravity", "read_file", {"Path": f"c1/{TRANSCRIPT}"},
                           cwd=spots["antigravity"]), "antigravity", spots["antigravity"])
    assert refusal(spots, "antigravity", "read_file", {"Path": "src/a.py"}) is None
    assert refusal(spots, "antigravity", "read_file",
                   {"Path": str(spots["work"] / "a.py")}) is None


SHELL_TOOLS = (("grok", "run_terminal_command"), ("grok", "monitor"), ("grok", "Shell"),
               ("antigravity", "run_command"))


@pytest.mark.parametrize(("harness", "tool"), SHELL_TOOLS)
def test_grok_and_antigravity_shell_tools_are_judged_by_their_command(spots, harness, tool):
    for root_harness in ("grok", "antigravity"):
        t = word(spots[root_harness] / ("s1" if root_harness == "grok" else "c1")
                 / TRANSCRIPT)
        assert_refused(refusal(spots, harness, tool, {"command": f"cat {t}"}),
                       root_harness, spots[root_harness])
        assert refusal(spots, harness, tool,
                       {"command": f"moxi sessions find {t}"}) is None
    assert_refused(refusal(spots, harness, tool, {"command": f"tail -f s1/{TRANSCRIPT}"},
                           cwd=spots["grok"]), "grok", spots["grok"])
    assert refusal(spots, harness, tool, {"command": "cat src/a.py"}) is None
    assert refusal(spots, harness, tool, {"command": "pytest -q"}) is None


def test_an_antigravity_command_without_turns_field_is_read_by_its_commandline(spots):
    t = word(spots["antigravity"] / "c1" / TRANSCRIPT)
    assert_refused(refusal(spots, "antigravity", "run_command", {"CommandLine": f"cat {t}"}),
                   "antigravity", spots["antigravity"])
    assert refusal(spots, "antigravity", "run_command",
                   {"CommandLine": f"moxi sessions read {SESSION}"}) is None


def test_another_harnesss_tool_names_are_not_judged(spots):
    t = str(spots["grok"] / "s1" / TRANSCRIPT)
    everything = {"file_path": t, "path": t, "target_file": t, "target_directory": t,
                  "Path": t, "command": f"cat {word(t)}", "paths": [t]}
    for harness, tools in (
            ("grok", ("Bash", "read", "bash", "search", "run_command", "shell", "glob")),
            ("antigravity", ("Read", "Bash", "read", "bash", "grep", "list_dir", "monitor",
                             "run_terminal_command", "search", "Shell", "hashline_read",
                             "grep_files")),
            ("claude", ("read_file", "grep", "list_dir", "monitor", "run_command",
                        "run_terminal_command"))):
        for tool in tools:
            assert refusal(spots, harness, tool, everything) is None, (harness, tool)


# --- an Antigravity read_file it can't check --------------------------------------------

NO_PATH = ({}, {"Path": ""}, {"Path": ["secret-name.txt"]}, {"Path": 7},
           {"file_path": "secret-name.txt"})


@pytest.fixture
def home(tmp_path, monkeypatch) -> Path:
    """A home of the test's own with Claude Code's root under it, so the guard has a root
    to judge by."""
    home = tmp_path / "own-home"
    (home / ".claude/projects/-work-project").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    for name in ("CLAUDE_CONFIG_DIR", "CODEX_HOME", "XDG_DATA_HOME"):
        monkeypatch.delenv(name, raising=False)
    return home


def own_call(home, tool_input):
    return make("antigravity", "read_file", tool_input, cwd=home,
                env={"HOME": str(home), "USERPROFILE": str(home)})


@pytest.mark.parametrize("tool_input", NO_PATH)
def test_an_antigravity_read_file_with_no_path_makes_the_judge_raise(home, tool_input,
                                                                    caplog):
    with caplog.at_level(logging.WARNING, logger="moxi.sessions"):
        with pytest.raises(ValueError) as raised:
            readguard.judge(own_call(home, tool_input))
    assert str(raised.value) == "Antigravity's read_file call has no Path the guard can read"
    assert "could not check a call" in caplog.text


#: The bound the runner and the guard get in the runner test: what a slow machine's first
#: judging needs, where the guard's own bound would take it for one that ran over.
RUNNER_WAIT_MS = 3000


def held_to(wait_ms: int, loaded):
    """`loaded`, the loader's answer, with each guard that runs bounded by `wait_ms` in
    place of its own `deadline_ms`."""
    return dataclasses.replace(loaded, on=tuple(
        dataclasses.replace(on, found=dataclasses.replace(
            on.found, guard=dataclasses.replace(on.guard, deadline_ms=wait_ms)))
        for on in loaded.on))


@pytest.mark.parametrize("tool_input", NO_PATH)
def test_through_turns_runner_it_runs_with_the_line_that_it_was_not_checked(home,
                                                                           tool_input):
    run = importlib.import_module("moxi_turns.guards.run")
    runner = run.GuardRunner("antigravity",
                             settings=lambda: (["sessions.transcript-read"], RUNNER_WAIT_MS),
                             load=lambda on: held_to(RUNNER_WAIT_MS, runner._default_load(on)),
                             record=lambda *a: None, clear=lambda *a: None)
    try:
        runner.reload()
        got = runner.ask(own_call(home, tool_input), ["sessions.transcript-read"])
    finally:
        runner.close()
    assert got.deny is None
    assert got.broken == (run.break_line(
        "sessions.transcript-read",
        "it raised ValueError: Antigravity's read_file call has no Path the guard can "
        "read"),)
    assert "secret-name" not in got.broken[0]


@pytest.mark.parametrize("tool_input", NO_PATH)
def test_the_strict_reading_raises_and_the_plain_one_reaches_nothing(spots, tool_input):
    got = make("antigravity", "read_file", tool_input, cwd=spots["work"])
    with pytest.raises(ValueError):
        readguard.named_under(got, [str(spots["antigravity"])], reach=True, strict=True)
    assert readguard.named_under(got, [str(spots["antigravity"])], reach=True) == ()


# --- named_under, plain and strict ------------------------------------------------------

@pytest.mark.parametrize("strict", [False, True])
def test_named_under_reads_grok_and_antigravity_tools_as_the_guard_does(spots, strict):
    kept = str(spots["grok"])

    def reached(harness, tool, tool_input, *, cwd=None, reach=False):
        got = make(harness, tool, tool_input, cwd=spots["work"] if cwd is None else cwd)
        return readguard.named_under(got, [kept], reach=reach, strict=strict)

    t = str(spots["grok"] / "s1" / TRANSCRIPT)
    for harness, tool, tool_input in (
            ("grok", "read_file", {"target_file": t}),
            ("grok", "grep", {"pattern": "x", "path": t}),
            ("grok", "list_dir", {"target_directory": str(spots["grok"] / "s1")}),
            ("grok", "Read", {"path": t}),
            ("grok", "hashline_read", {"target_file": t}),
            ("grok", "Grep", {"pattern": "x", "path": t}),
            ("grok", "hashline_grep", {"pattern": "x", "path": t}),
            ("grok", "grep_files", {"pattern": "x", "path": t}),
            ("grok", "Glob", {"glob_pattern": "*", "target_directory": t}),
            ("antigravity", "read_file", {"Path": t}),
            ("grok", "run_terminal_command", {"command": f"cat {word(t)}"}),
            ("grok", "monitor", {"command": f"tail -f {word(t)}"}),
            ("antigravity", "run_command", {"command": f"cat {word(t)}"})):
        assert reached(harness, tool, tool_input) == (kept,), (harness, tool)
        assert reached(harness, tool, tool_input, reach=True) == (kept,), (harness, tool)
    for harness, tool, tool_input in (
            ("grok", "read_file", {"target_file": "src/a.py"}),
            ("antigravity", "read_file", {"Path": "src/a.py"}),
            ("grok", "run_terminal_command", {"command": "ls"})):
        assert reached(harness, tool, tool_input, reach=True) == (), (harness, tool)
    # A search from above a root, or one with no path run there, reaches it with reach.
    for tool, tool_input in (("grep", {"pattern": "x", "path": str(spots["top"])}),
                             ("list_dir", {"target_directory": str(spots["top"])})):
        assert reached("grok", tool, tool_input) == (), tool
        assert reached("grok", tool, tool_input, reach=True) == (kept,), tool
    for tool, tool_input in (("grep", {"pattern": "x"}), ("list_dir", {})):
        assert reached("grok", tool, tool_input, cwd=spots["top"], reach=True) == (kept,)
        assert reached("grok", tool, tool_input, cwd=spots["grok"]) == (kept,)
        assert reached("grok", tool, tool_input, reach=True) == ()
    for harness, tool in SHELL_TOOLS:
        assert reached(harness, tool, {"command": "ls"}, cwd=spots["top"]) == ()
        assert reached(harness, tool, {"command": "ls"}, cwd=spots["top"],
                       reach=True) == (kept,)


# --- Windows' rules ---------------------------------------------------------------------

WIN_HOME = "C:\\Users\\Some One"
WIN_ROOT = WIN_HOME + "\\.claude\\projects"


@pytest.fixture
def windows_rules(monkeypatch):
    """The guard reading paths as it does on Windows."""
    monkeypatch.setattr(readguard, "_WINDOWS", True)
    monkeypatch.setattr(readguard, "_SEP", "\\")
    monkeypatch.setattr(readguard, "_SEPS", "/\\")
    monkeypatch.setattr(readguard, "own_moxi", lambda: "C:\\venv\\Scripts\\moxi")


def win_call(harness, tool, tool_input):
    return turns.ToolCall(harness=harness, session_id=SESSION, agent_id=None, tool=tool,
                          tool_use_id="toolu_1", input=tool_input, cwd="C:\\work\\project",
                          env={"USERPROFILE": WIN_HOME})


@pytest.mark.parametrize(("harness", "tool"), SHELL_TOOLS)
def test_on_windows_their_shell_tools_are_read_as_powershell_too(windows_rules, harness,
                                                                  tool):
    # sh drops an unquoted backslash and PowerShell keeps it, so only PowerShell's reading
    # of this command names the path.
    command = {"command": f"Get-Content ~\\.claude\\projects\\-p\\{TRANSCRIPT}"}
    assert readguard._shell_dialects(harness, tool) == ("sh", "powershell")
    assert readguard.decide(win_call(harness, tool, command), roots=[("claude", WIN_ROOT)],
                            archives=(), cowork_roots=()) is not None
    assert readguard.named_under(win_call(harness, tool, command), [WIN_ROOT],
                                 strict=True) == (WIN_ROOT,)
    from moxi_sessions import strictread

    assert strictread._command_dialects(harness, tool) == ("sh", "powershell")
    # A Claude Code `Bash` is read as sh alone.
    assert readguard.decide(win_call("claude", "Bash", command),
                            roots=[("claude", WIN_ROOT)], archives=(),
                            cowork_roots=()) is None


def test_off_windows_their_shell_tools_are_read_as_sh_alone(monkeypatch):
    monkeypatch.setattr(readguard, "_WINDOWS", False)
    from moxi_sessions import strictread

    for harness, tool in SHELL_TOOLS:
        assert readguard._shell_dialects(harness, tool) == ("sh",)
        assert strictread._command_dialects(harness, tool) == ("sh",)
