"""Tool lists: the form, the map's columns, the shell part, the stamp, the guard's judge,
and the stand-in a stamped session gets when its table lacks the guard."""

from __future__ import annotations

import os
import shlex

import pytest

from moxi_turns import cli
from moxi_turns import tool_list as tl
from moxi_turns import guards
from moxi_turns.guards import GUARDS, Deny, Found, Loaded, On, ToolCall
from moxi_turns.guards.run import GuardRunner

LISTED = ["read", "search", "command:moxi memory search", "command:moxi sessions read"]
#: Where Claude Code's bash is, as a person on Windows tells it: Claude Code has a shell
#: part there only where it finds a bash, so the tests that need one say where it is.
GIT_BASH = {"CLAUDE_CODE_GIT_BASH_PATH": os.path.join("Git", "bin", "bash.exe")}


@pytest.fixture(autouse=True)
def bash_is_named(monkeypatch):
    """This process's environment, which a map read with no `env` goes by, names a bash."""
    for name, value in GIT_BASH.items():
        monkeypatch.setenv(name, value)


def call(tool, tool_input=None, *, harness="claude", entries=LISTED, start_dir=None,
         cwd=None, stamp=None):
    env = {**GIT_BASH,
           tl.TOOLS_ENV: stamp if stamp is not None else tl.stamp(entries, start_dir)}
    return ToolCall(harness=harness, session_id="s1", agent_id=None, tool=tool,
                    input=tool_input or {}, cwd=cwd, env=env)


def denied(c) -> str | None:
    answer = tl.judge(c)
    return answer.reason if isinstance(answer, Deny) else None


def parent_call(tool, tool_input=None, *, rules=None, refuse_stamp=None, admit=None):
    rules = rules or [("recall", ["command:moxi memory search",
                                   "command:moxi sessions read",
                                   "tool:mcp__memory__search"])]
    env = {**GIT_BASH, tl.REFUSE_ENV: refuse_stamp if refuse_stamp is not None
           else tl.refuse_stamp(rules)}
    if admit is not None:
        env[tl.TOOLS_ENV] = tl.stamp(admit, None)
    return ToolCall(harness="claude", session_id="s1", agent_id=None, tool=tool,
                    input=tool_input or {}, cwd=None, env=env)


def shell_refusal(entries=LISTED, *causes) -> str:
    """A shell refusal naming `causes`, then the shell forms `entries` admit."""
    forms = []
    for entry in entries:
        if entry == "read":
            forms.append("read (cat, head, tail, wc, cut)")
        elif entry == "search":
            forms.append("search (grep, ls)")
        elif entry.startswith("command:"):
            forms.append(entry.removeprefix("command:"))
    return "not in this session's tool list: Bash; " + "".join(f"{c}; " for c in causes) \
        + "admitted shell forms: " + ("; ".join(forms) if forms else "none")


def unadmitted(word) -> str:
    return (f"{word} is not an admitted command; start each command with the bare words "
            "shown, not an executable path")


# -- the form ----------------------------------------------------------------------------

def test_the_form_takes_four_kinds_and_refuses_the_rest():
    assert [tl.entry_kind(e) for e in ("read", "search", "edit", "command:git log")] == \
        ["read", "search", "edit", "command"]
    for bad in ("write", "Read", "command:", "command:   ", "Bash(git log:*)", 3, None):
        assert tl.entry_problem(bad) is not None, bad
    assert tl.list_problems(["read", "write"], "claude") == [
        (tl.ENTRY, tl.entry_problem("write"))]


def test_the_parent_refusal_form_takes_commands_and_exact_tool_names():
    for entry in ("command:moxi memory search", "tool:mcp__memory__search", "tool:Bash"):
        assert tl.refuse_entry_problem(entry) is None
    for bad in ("read", "command:", "command:   ", "tool:", "tool:two names", 3, None):
        assert tl.refuse_entry_problem(bad) is not None, bad


def test_claude_maps_every_entry_and_codex_is_not_yet():
    assert tl.list_problems(LISTED + ["edit"], "claude") == []
    assert tl.list_problems(["read"], "codex") == [
        (tl.NOT_YET, "tool lists on codex are not built yet")]
    assert tl.list_problems(["read"], "opencode")[0][0] == tl.UNMAPPED


def test_a_claude_with_no_shell_refuses_command_entries_unmapped(monkeypatch):
    monkeypatch.setattr(tl.sys, "platform", "win32")
    monkeypatch.setattr(tl.shutil, "which", lambda name: None)
    column = tl.tool_map("claude", env={})
    assert column.shell is None
    problems = tl.list_problems(["read", "command:git log"], "claude", env={})
    assert problems == [(tl.UNMAPPED, "command:git log needs a shell turns can read, and "
                                      "claude has none here")]
    assert column.allowed_tools(["read"]) == ("TodoWrite", "Read")


def test_the_flags_allow_by_tool_name_with_bash_for_a_shell_part():
    claude = tl.tool_map("claude")
    assert claude.allowed_tools(tl.READ_ONLY) == ("TodoWrite", "Read", "Bash", "Grep", "Glob")
    assert claude.allowed_tools(["edit"]) == ("TodoWrite", "Write", "Edit", "NotebookEdit")
    assert claude.allowed_tools(["command:moxi turns report"]) == ("TodoWrite", "Bash")


# -- the shell part ----------------------------------------------------------------------

@pytest.mark.parametrize("command", [
    "cat notes.md", "grep -rn recall src | head -20", "ls ~/x/*.md",
    "moxi memory search 'a | b'", "moxi sessions read s1 | tail -5",
    "moxi memory search hold | grep -c x | wc -l",
])
def test_a_plain_pipeline_of_admitted_commands_runs(command):
    assert denied(call("Bash", {"command": command})) is None


def test_the_report_command_keeps_the_single_quoted_form():
    report = "# Recall\n- `notes/handoff.md` costs $5; use $(nothing) & keep | text"
    command = f"moxi turns report '{report}'"
    entries = ["command:moxi turns report"]
    assert tl.shell_admits({"command": command}, entries)
    assert denied(call("Bash", {"command": command}, entries=entries)) is None


def test_the_report_command_takes_an_apostrophe_in_one_safe_double_quoted_argument():
    command = 'moxi turns report "Found: the child\'s result"'
    entries = ["command:moxi turns report"]
    assert tl.shell_admits({"command": command}, entries)
    assert denied(call("Bash", {"command": command}, entries=entries)) is None


def test_a_copied_list_with_the_report_form_admits_the_report_command():
    copied = ["read", "command:git status"]
    command = 'moxi turns report "Found: the fork\'s result"'
    assert denied(call("Bash", {"command": command}, entries=copied)) == \
        shell_refusal(copied, unadmitted("moxi"))
    entries = [*copied, "command:moxi turns report"]
    assert denied(call("Bash", {"command": command}, entries=entries)) is None
    assert denied(call("Bash", {"command": "git status"}, entries=entries)) is None
    assert denied(call("Bash", {"command": "git push"}, entries=entries)) == \
        shell_refusal(entries, unadmitted("git"))


@pytest.mark.parametrize("command", [
    'moxi turns report --finding "Found: the child\'s result"',
    "moxi turns report --finding 'Found: one' --topic 'Deploy history'",
    'moxi turns report --topic Deploy --finding "Found: one"',
    'moxi turns report --topics "Deploy history, Config"',
    "moxi turns report --topic config.v2 --done",
])
def test_the_report_command_admits_its_finding_and_topic_words(command):
    entries = ["command:moxi turns report"]
    assert tl.shell_admits({"command": command}, entries)
    assert denied(call("Bash", {"command": command}, entries=entries)) is None


@pytest.mark.parametrize("command", [
    'moxi turns report "$(touch x)"',
    'moxi turns report --finding "$(touch x)"',
    "moxi turns report --topic $(touch x) --done",
    "moxi turns report --topic -x --done",
    "moxi turns report --topic A --done; rm x",
    "moxi turns report --topic A --done extra",
    "moxi turns report --file notes.md",
    "moxi turns report --finding'x'",
    'moxi turns report "`touch x`"',
    "moxi turns report 'ok'; rm x",
    'moxi turns report "child\'s result"; rm x',
    'moxi turns report "child\'s result"\nrm x',
    "moxi turns report 'ok' extra",
    "moxi turns report 'can'\\''t'",
])
def test_any_other_report_command_form_is_refused_with_its_form(command):
    assert denied(call("Bash", {"command": command},
                       entries=["command:moxi turns report"])) == tl.REPORT_REFUSAL


#: Report commands the guard admits: one text argument at most, and no quoted argument
#: that argparse could read as an option.
REPORT_ADMITTED = [
    "moxi turns report 'Found: one'",
    "moxi turns report '- a dash and a space stay text'",
    "moxi turns report '-1'",
    "moxi turns report --finding '- one bullet'",
    "moxi turns report --topic '- a b' --finding 'x'",
    "moxi turns report --finding 'x' --topic Deploy",
    'moxi turns report --topics "Deploy, Config"',
    "moxi turns report --topic config.v2 --done",
]

#: Report commands the guard refuses: a quoted flag, flag prefix or `--flag=` form in any
#: position, and a second text argument.
REPORT_REFUSED = [
    "moxi turns report '--file' 'notes.md'",
    'moxi turns report "--file" "notes.md"',
    "moxi turns report '--fil' 'notes.md'",
    "moxi turns report '--fi' 'notes.md'",
    "moxi turns report '--file=notes.md'",
    "moxi turns report '--file=a b.md'",
    "moxi turns report '--fil=a b.md'",
    'moxi turns report "--file=notes.md"',
    "moxi turns report --finding '--file' 'notes.md'",
    "moxi turns report 'x' '--file' 'notes.md'",
    "moxi turns report '--finding' '--file' 'notes.md'",
    "moxi turns report --topic '--file' 'notes.md'",
    "moxi turns report --topics '--file=notes.md'",
    "moxi turns report '-h'",
    "moxi turns report '-h x'",
    "moxi turns report '--' 'x'",
    "moxi turns report 'a' 'b'",
    "moxi turns report --finding 'a' 'b'",
    "moxi turns report",
    "moxi turns report   ",
]


@pytest.mark.parametrize("command", REPORT_ADMITTED)
def test_an_admitted_report_command_reads_no_option_from_a_quoted_word(command):
    entries = ["command:moxi turns report"]
    assert tl.shell_admits({"command": command}, entries)
    args = cli._parser("moxi turns").parse_args(shlex.split(command)[2:])
    assert args.file is None


@pytest.mark.parametrize("command", REPORT_REFUSED)
def test_a_quoted_flag_or_a_second_text_in_the_report_command_is_refused(command):
    entries = ["command:moxi turns report"]
    assert not tl.shell_admits({"command": command}, entries)
    assert denied(call("Bash", {"command": command}, entries=entries)) == tl.REPORT_REFUSAL


@pytest.mark.parametrize("command", [
    "rm -rf x", "cat a > b", "cat a; rm b", "cat a && ls", "cat a || ls", "cat $(ls)",
    "cat `ls`", "ls &", "cat a | python3", "moxi memory forget x", "moxi memory",
    "X=1 cat a", "cat a # c", "cat 'unclosed", "cat a |", "echo hi", "cat\ta\x07",
    "",
])
def test_anything_else_in_the_shell_is_refused(command):
    reason = denied(call("Bash", {"command": command}))
    assert reason is not None and reason.endswith(shell_refusal().split("; ", 1)[1])
    assert reason.startswith("not in this session's tool list: Bash; ")


def test_a_background_or_timed_shell_call_is_refused():
    assert denied(call("Bash", {"command": "ls", "run_in_background": True})) is not None
    assert denied(call("Bash", {"command": "ls", "timeout": 5000})) is not None
    assert denied(call("Bash", {"command": ["ls"]})) is not None


def test_read_and_search_admit_their_own_commands_only():
    assert denied(call("Bash", {"command": "grep x y"}, entries=["read"])) == \
        shell_refusal(["read"], unadmitted("grep"))
    assert denied(call("Bash", {"command": "cat y"}, entries=["search"])) == \
        shell_refusal(["search"], unadmitted("cat"))
    assert denied(call("Bash", {"command": "cat y"}, entries=["read"])) is None


def test_a_shell_refusal_names_every_admitted_command_form():
    entries = ["read", "command:moxi sessions read", "command:moxi turns report"]
    reason = denied(call("Bash", {"command": "/opt/moxi turns report 'found'"},
                         entries=entries))
    assert reason == shell_refusal(entries, unadmitted("/opt/moxi"))
    assert reason.endswith("admitted shell forms: read (cat, head, tail, wc, cut); "
                           "moxi sessions read; moxi turns report")


def test_the_admitted_forms_expand_each_kind_in_list_order_as_bare_words():
    entries = ["edit", "command:moxi turns report", "read", "search", "command:git  log"]
    assert tl.admitted_forms(entries) == ("moxi turns report; read (cat, head, tail, wc, "
                                          "cut); search (grep, ls); git log")
    assert tl.admitted_forms(["edit"]) == tl.admitted_forms([]) == "none"


def test_a_shell_refusal_with_no_shell_entry_says_none_are_admitted():
    assert denied(call("Bash", {"command": "pwd"}, entries=["edit"])) == \
        shell_refusal(["edit"], unadmitted("pwd"))


# -- the judge ---------------------------------------------------------------------------

def test_the_named_tools_and_the_bookkeeping_call_run():
    for tool in ("Read", "Grep", "Glob", "TodoWrite"):
        assert denied(call(tool)) is None, tool
    for tool in ("Write", "Edit", "Agent", "WebFetch", "PowerShell", "mcp__x__y",
                 "NotebookEdit", "AskUserQuestion"):
        assert denied(call(tool)) == f"not in this session's tool list: {tool}", tool


def test_edit_admits_writes_inside_the_start_dir_only(tmp_path):
    inside = tmp_path / "work"
    (inside / "sub").mkdir(parents=True)
    ok = dict(entries=["edit"], start_dir=str(inside), cwd=str(inside))
    assert denied(call("Write", {"file_path": "sub/a.py", "content": "x"}, **ok)) is None
    assert denied(call("Edit", {"file_path": str(inside / "b"), "new_string": "y"},
                       **ok)) is None
    assert denied(call("NotebookEdit", {"notebook_path": "n.ipynb"}, **ok)) is None
    assert denied(call("Write", {"file_path": "../out.py", "content": "x"}, **ok)) \
        is not None
    assert denied(call("Write", {"file_path": str(tmp_path / "o"), "content": "x"},
                       **ok)) is not None
    assert denied(call("Write", {"content": "x"}, **ok)) is not None
    assert denied(call("Read", **ok)) is not None


def test_a_symlink_out_of_the_start_dir_is_outside(tmp_path):
    inside = tmp_path / "work"
    inside.mkdir()
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    try:
        os.symlink(outside, inside / "link")
    except (OSError, NotImplementedError):
        pytest.skip("this system makes no symlink here")
    assert denied(call("Write", {"file_path": "link/x", "content": "x"}, entries=["edit"],
                       start_dir=str(inside), cwd=str(inside))) is not None


def test_a_stamp_that_does_not_read_refuses_every_call():
    for stamp in ("not json", "[]", '{"list": "read"}', '{"list": ["write"]}',
                  '{"list": ["read"], "dir": 3}'):
        assert denied(call("Read", stamp=stamp)) == tl.BAD_STAMP, stamp
    assert tl.read_stamp(tl.stamp(["read"], "/w")) == tl.Stamp(("read",), "/w")


def test_the_stamp_turns_the_guard_on():
    assert tl.stamped({tl.TOOLS_ENV: '{"list":[]}'}) is True
    assert tl.stamped({tl.REFUSE_ENV: '{"children":[]}'}) is True
    assert tl.stamped({tl.TOOLS_ENV: " "}) is False
    assert tl.stamped({}) is False


# -- the parent refusal ------------------------------------------------------------------

def test_the_parent_refusal_stamp_round_trips_children_and_entries():
    from moxi_turns import module

    assert tl.REFUSE_ENV in module.INTERNAL_ENV and tl.REFUSE_ENV in module.SESSION_ENV
    value = tl.refuse_stamp([
        ("recall", ["command:moxi memory search", "tool:mcp__memory__search"]),
        ("history", ["command:moxi sessions read"]),
    ])
    assert tl.read_refuse_stamp(value) == tl.RefuseStamp((
        tl.ChildRefusals("recall", ("command:moxi memory search",
                                    "tool:mcp__memory__search")),
        tl.ChildRefusals("history", ("command:moxi sessions read",)),
    ))


@pytest.mark.parametrize("command", [
    "moxi memory search notes",
    "cat x; moxi memory search notes",
    "cat x | moxi sessions read session-1",
    "echo $(moxi memory search notes)",
    "sh -c 'moxi sessions read session-1'",
])
def test_a_parent_refusal_finds_plain_chained_piped_and_nested_commands(command):
    reason = denied(parent_call("Bash", {"command": command}))
    assert reason is not None
    assert reason.startswith("command:moxi ")
    assert reason.endswith(
        'is refused while child recall is on: ask it with '
        '`moxi launcher child recall "<what>"`')


@pytest.mark.parametrize("tool, command", [
    ("Bash", "/home/you/.local/bin/moxi memory search notes"),
    ("Bash", "moxi.exe memory search notes"),
    ("PowerShell", r"& 'C:\Tools\moxi.exe' memory search notes"),
    ("Bash", "uv run moxi memory search notes"),
    ("Bash", "uvx moxi memory search notes"),
    ("Bash", "python -m moxi memory search notes"),
    ("Bash", "python3.13 -m moxi memory search notes"),
    ("Bash", "xargs moxi memory search notes"),
    ("Bash", "moxi memory --json search notes"),
])
def test_a_parent_refusal_normalizes_the_command_name_known_launchers_and_options(tool,
                                                                                  command):
    reason = denied(parent_call(tool, {"command": command}))
    assert reason is not None and reason.startswith("command:moxi memory search")


def test_a_parent_refusal_does_not_match_words_that_are_only_an_argument():
    for command in ("echo 'moxi memory search notes'", "printf '%s' moxi memory search"):
        assert denied(parent_call("Bash", {"command": command})) is None


def test_an_unreadable_shell_call_falls_back_to_its_text():
    command = "echo 'unfinished; moxi memory search notes"
    reason = denied(parent_call("Bash", {"command": command}))
    assert reason is not None and reason.startswith("command:moxi memory search")


def test_an_exact_tool_name_is_refused_and_a_near_name_runs():
    reason = denied(parent_call("mcp__memory__search", {"query": "notes"}))
    assert reason == ('tool:mcp__memory__search is refused while child recall is on: '
                      'ask it with `moxi launcher child recall "<what>"`')
    assert denied(parent_call("mcp__memory__search_more")) is None


def test_the_parent_refusal_runs_before_an_admit_list():
    call_ = parent_call("Bash", {"command": "moxi memory search notes"},
                        admit=["command:moxi memory search"])
    assert denied(call_).startswith("command:moxi memory search is refused")


def test_a_parent_refusal_stamp_that_does_not_read_fails_closed():
    for value in ("not json", "[]", '{"children":[]}',
                  '{"children":[{"name":"recall","list":[]}]}'):
        assert denied(parent_call("Read", refuse_stamp=value)) == tl.BAD_REFUSE_STAMP


# -- whether a command is refused --------------------------------------------------------

REFUSING = {tl.REFUSE_ENV: tl.refuse_stamp([
    ("recall", ["tool:mcp__memory__search", "command:moxi memory"]),
    ("history", ["command:moxi sessions read"]),
])}


def test_refused_command_is_exported_from_turns():
    import moxi_turns

    assert moxi_turns.refused_command is tl.refused_command
    assert "refused_command" in moxi_turns.__all__


@pytest.mark.parametrize("env", [None, {}, {tl.REFUSE_ENV: ""}, {tl.REFUSE_ENV: "  "}])
def test_a_session_with_no_refuse_stamp_is_refused_nothing(env):
    assert tl.refused_command(env, "moxi memory search") is None


@pytest.mark.parametrize("value", ["not json", "[]", '{"children":[]}',
                                   '{"children":[{"name":"recall","list":[]}]}',
                                   '{"children":[{"name":"recall","list":["read"]}]}'])
def test_a_refuse_stamp_that_does_not_read_refuses_nothing(value):
    assert tl.refused_command({tl.REFUSE_ENV: value}, "moxi memory search") is None


@pytest.mark.parametrize("words", ["moxi memory search", ("moxi", "memory", "search"),
                                   ["moxi", "memory", "search", "--project", "shop"],
                                   "moxi memory"])
def test_an_entry_covers_a_command_it_starts(words):
    assert tl.refused_command(REFUSING, words) == "recall"


def test_an_entry_covers_the_exact_command():
    assert tl.refused_command(REFUSING, "moxi sessions read") == "history"
    assert tl.refused_command(REFUSING, "  moxi  sessions\tread  ") == "history"


@pytest.mark.parametrize("words", ["moxi sessions", "moxi sessions list", "moxi", "",
                                   (), "moxi memorys search", "memory search",
                                   "mcp__memory__search", "moxi sessions show read"])
def test_other_words_are_not_refused(words):
    assert tl.refused_command(REFUSING, words) is None


@pytest.mark.parametrize("first", ["moxi.exe", "moxi.EXE", "/usr/local/bin/moxi",
                                   "C:\\Tools\\moxi.exe", "./moxi"])
def test_an_entry_naming_the_program_by_path_or_exe_covers_the_plain_command(first):
    env = {tl.REFUSE_ENV: tl.refuse_stamp([("recall", [f"command:{first} memory"])])}
    assert tl.refused_command(env, "moxi memory search") == "recall"
    assert tl.refused_command(env, ["/opt/bin/moxi.exe", "memory", "search"]) == "recall"
    assert tl.refused_command(env, "moxi sessions read") is None


@pytest.mark.parametrize("words", ["moxi memory search", "moxi.exe memory search x",
                                   "/usr/local/bin/moxi memory", "uv run moxi memory search",
                                   "python -m moxi memory search", "moxi --quiet memory",
                                   "moxi sessions read", "moxi notes find",
                                   "uvx moxi sessions read s1"])
def test_the_helper_answers_as_the_guard_judges_the_plain_command(words):
    entries = ["command:moxi.exe memory", "command:/usr/bin/moxi sessions read"]
    call_ = parent_call("Bash", {"command": words}, rules=[("recall", entries)])
    env = {tl.REFUSE_ENV: tl.refuse_stamp([("recall", entries)])}
    assert (tl.refused_command(env, words) == "recall") == (denied(call_) is not None)


def test_the_first_child_whose_entry_covers_the_command_is_named():
    env = {tl.REFUSE_ENV: tl.refuse_stamp([("one", ["command:moxi memory search"]),
                                           ("two", ["command:moxi memory"])])}
    assert tl.refused_command(env, "moxi memory search") == "one"
    assert tl.refused_command(env, "moxi memory status") == "two"


# -- the guard and its stand-in ----------------------------------------------------------

GUARD = {g.name: g for g in GUARDS}["tool-list"]


def test_the_guard_covers_every_call_fails_closed_and_runs_by_the_stamp():
    assert GUARD.problems() == []
    assert GUARD.calls == {"claude": ("*",), "grok": ("*",), "pi": ("*",)} \
        and GUARD.who == guards.WHO[0]
    assert (GUARD.judge, GUARD.on_error, GUARD.sessions, GUARD.switch) == (
        "moxi_turns.tool_list:judge", "deny", "moxi_turns.tool_list:stamped", None)


def _runner(harness, env, loaded):
    return GuardRunner(harness, env=env, settings=lambda: ([], 3000),
                       load=lambda on: loaded, record=lambda *a: None,
                       clear=lambda *a: None)


def test_a_stamped_session_whose_table_lacks_the_guard_gets_its_stand_in(tmp_path):
    env = {tl.TOOLS_ENV: tl.stamp(["read"], None)}
    for harness in ("claude", "codex"):
        runner = _runner(harness, env, Loaded())
        runner.seen_path = tmp_path / "seen.json"
        try:
            table = runner.reload()
            if harness == "claude":
                assert tl.STAND_IN in runner.stand_in and table == []
            else:
                assert [e["id"] for e in table] == ["stand-in:tool_list"]
                assert table[0]["deny"] == tl.NO_GUARD and table[0]["calls"] == ["*"]
        finally:
            runner.close()


def test_a_stamped_session_with_the_guard_and_an_unstamped_one_get_no_stand_in(tmp_path):
    found = Found(tl.GUARD_ID, GUARD, "module", module="turns")
    on = Loaded(on=(On(found, ("sessions",)),))
    stamped = _runner("claude", {tl.TOOLS_ENV: tl.stamp(["read"], None)}, on)
    plain = _runner("codex", {}, Loaded())
    for runner in (stamped, plain):
        runner.seen_path = tmp_path / "seen.json"
        try:
            table = runner.reload()
            assert tl.STAND_IN not in runner.stand_in
            assert not any(e["id"].startswith("stand-in:tool") for e in table)
        finally:
            runner.close()


@pytest.mark.parametrize("fork_stamp", [
    "",
    tl.stamp(["command:moxi memory search"], None),
])
def test_a_fork_agent_keeps_the_calls_its_parent_reserves_for_it(tmp_path, fork_stamp):
    from moxi_turns.guards.run import decide

    found = Found(tl.GUARD_ID, GUARD, "module", module="turns")
    env = {**GIT_BASH,
           tl.REFUSE_ENV: tl.refuse_stamp([("recall", ["command:moxi memory search"])])}
    runner = _runner("claude", env, Loaded(on=(On(found, ("sessions",)),)))
    runner.seen_path = tmp_path / "seen.json"
    runner.set_fork_list("fork-1", fork_stamp)

    def ask(agent_id):
        the_call = ToolCall(harness="claude", session_id="s1", agent_id=agent_id,
                            tool="Bash", input={"command": "moxi memory search notes"},
                            cwd=None, env=env)
        decision = decide(runner.entries, the_call.tool, the_call.agent_id, the_call.input)
        return runner.ask(the_call, decision.ask).deny

    try:
        runner.reload()
        assert ask(None).startswith("command:moxi memory search is refused while child "
                                    "recall is on")
        assert ask("agent-2").startswith("command:moxi memory search is refused")
        assert ask("fork-1") is None
    finally:
        runner.close()


def test_a_session_stamped_only_with_refusals_gets_the_stand_in(tmp_path):
    env = {tl.REFUSE_ENV: tl.refuse_stamp([("recall", ["tool:mcp__memory__search"])])}
    runner = _runner("claude", env, Loaded())
    runner.seen_path = tmp_path / "seen.json"
    try:
        assert runner.reload() == [] and tl.STAND_IN in runner.stand_in
    finally:
        runner.close()


def test_a_powershell_call_is_read_in_its_own_dialect():
    for tool in ("PowerShell", "powershell"):
        reason = denied(parent_call(tool, {"command": "Get-Date; moxi memory search x"}))
        assert reason is not None and reason.startswith("command:moxi memory search")
    assert denied(parent_call("Read", {"file_path": "moxi memory search"})) is None


def test_the_runners_copy_of_the_stand_in_refusal_is_the_guards():
    import re
    from pathlib import Path

    import moxi_turns

    source = (Path(moxi_turns.__file__).parent / "claude" / "moxi-turns" / "hooks"
              / "register.ts").read_text()
    found = re.search(r'export const NO_TOOL_LIST_DENY = "([^"]*)"', source)
    assert found is not None and found.group(1) == tl.NO_GUARD
    assert f"'{tl.GUARD_ID}'" in source and f"'{tl.STAND_IN}'" in source


def test_the_column_answers_problems_stamp_and_read_only_on_the_api():
    import moxi_turns

    col = moxi_turns.tool_map("claude")
    assert col.problems(["read", "write"])[0][0] == tl.ENTRY
    assert col.problems(["read", "command:git log"]) == []
    assert moxi_turns.tool_map("codex").problems(["read"])[0][0] == tl.NOT_YET
    assert tuple(col.read_only) == ("read", "search")
    assert tl.read_stamp(col.stamp(["read"], "/w")) == tl.Stamp(("read",), "/w")


# -- Pi's column -------------------------------------------------------------------------

REPORT = "command:moxi turns report"


def pi(tool, tool_input=None, *, entries=tl.READ_ONLY, start_dir=None, cwd=None,
       tool_use_id="call_1", env=None):
    """A Pi call as the extension sends it: the model's, or one a `codemode` script
    makes, which comes under the tool's own name."""
    stamped = {tl.TOOLS_ENV: tl.stamp(list(entries), start_dir), **(env or {})}
    return ToolCall(harness="pi", session_id="s1", agent_id=None, tool=tool,
                    tool_use_id=tool_use_id, input=tool_input or {}, cwd=cwd, env=stamped)


def test_pi_maps_every_entry_and_its_column_is_live():
    column = tl.tool_map("pi")
    assert column.live and column.shell == "bash" and not column.shell_reads
    assert column.named("read") == ("read",)
    assert column.named("search") == ("grep", "find", "ls")
    assert column.named("edit") == ("write", "edit")
    assert column.named("codemode") == ("codemode",)
    assert column.named("always") == ("tool_search",)
    assert tl.list_problems(LISTED + ["edit", REPORT, "codemode"], "pi") == []


def test_a_list_that_names_codemode_is_refused_where_no_codemode_tool_is_mapped():
    assert tl.entry_problem("codemode") is None
    assert tl.list_problems(["read", "codemode"], "claude") == [
        (tl.UNMAPPED, "claude has no codemode tool turns maps")]
    assert tl.tool_map("claude").named("codemode") == ()


def test_pis_flags_name_its_own_tools_and_bash_only_for_a_command():
    column = tl.tool_map("pi")
    assert column.allowed_tools(tl.READ_ONLY) == ("tool_search", "read", "grep", "find", "ls")
    assert column.allowed_tools([*tl.READ_ONLY, REPORT]) == (
        "tool_search", "read", "grep", "find", "ls", "bash")
    assert column.allowed_tools(["edit"]) == ("tool_search", "write", "edit")
    assert column.allowed_tools(["read", "codemode"]) == ("tool_search", "read", "codemode")


def test_a_stamped_pi_session_admits_its_readers_under_read_only():
    for tool in ("read", "grep", "find", "ls", "tool_search"):
        assert denied(pi(tool, {"path": "a"})) is None, tool
    for tool in ("write", "edit", "codemode", "powershell", "mcp__srv__tool"):
        assert denied(pi(tool, {"path": "a"})) == f"not in this session's tool list: {tool}"
    # read and search reach no shell on Pi: its own tools do their work.
    refused = denied(pi("bash", {"command": "cat notes.md"}))
    assert refused is not None and refused.endswith("admitted shell forms: none")


def test_pis_shell_is_reached_by_a_command_entry_only():
    entries = [*tl.READ_ONLY, REPORT]
    assert denied(pi("bash", {"command": "moxi turns report 'done'"},
                     entries=entries)) is None
    refused = denied(pi("bash", {"command": "cat notes.md"}, entries=entries))
    assert refused is not None and refused.endswith("admitted shell forms: moxi turns report")
    assert denied(pi("bash", {"command": "moxi turns report done; rm x"},
                     entries=entries)) == tl.REPORT_REFUSAL
    assert denied(pi("powershell", {"command": "moxi turns report 'done'"},
                     entries=entries)) == "not in this session's tool list: powershell"


def test_only_a_list_that_names_codemode_admits_it_and_its_nested_calls_keep_to_it():
    script = {"code": "await write({path: '/x', content: 'y'})"}
    # A script can make model calls no guard sees, so codemode is never admitted unasked.
    for entries in (tl.READ_ONLY, ["edit"], [REPORT]):
        assert denied(pi("codemode", script, entries=entries)) == \
            "not in this session's tool list: codemode", entries
        assert denied(pi("codemode", script, entries=[*entries, "codemode"])) is None, entries
    # Each call the script makes is judged as the model's own would be.
    nested = {"tool_use_id": "call_1/1"}
    assert denied(pi("write", {"path": "a", "content": "x"}, **nested)) is not None
    assert denied(pi("read", {"path": "a"}, **nested)) is None
    assert denied(pi("bash", {"command": "ls"}, **nested)) is not None
    assert denied(pi("bash", {"command": "moxi turns report 'done'"},
                     entries=[*tl.READ_ONLY, REPORT], **nested)) is None


def test_the_guard_runner_judges_a_stamped_pi_sessions_calls(tmp_path):
    found = Found(tl.GUARD_ID, GUARD, "module", module="turns")
    env = {tl.TOOLS_ENV: tl.stamp(list(tl.READ_ONLY), str(tmp_path))}
    runner = _runner("pi", env, Loaded(on=(On(found, ("sessions",)),)))
    runner.seen_path = tmp_path / "seen.json"
    try:
        [entry] = runner.reload()
        assert entry["id"] == tl.GUARD_ID and entry["calls"] == ["*"]
        for tool, admitted in (("read", True), ("grep", True), ("find", True),
                               ("ls", True), ("codemode", False), ("write", False)):
            the_call = ToolCall(harness="pi", session_id="s1", agent_id=None, tool=tool,
                                input={"path": "a", "content": "x"}, env=env)
            got = runner.ask(the_call, [tl.GUARD_ID])
            assert (got.deny is None) is admitted, tool
    finally:
        runner.close()


# The file-URL case table this file held moved to the core's tests (test_paths.py), where
# every case of every copy is held for the one reader the guard calls, `moxi.paths.pi_path`,
# and that reader is held to Pi's own rule under Node. The cases below are turns' own,
# read through the guard. One answer changed: a bare `~` reads as the home itself
# (`/home/you`), where this file's copy joined an empty rest and had `/home/you/`, because
# Pi's `normalizePath` returns the home as it is. The paths the guard admits are the same.


def pi_edit_path(path, env):
    """The path the guard judges for a Pi `write` of `path` in `env`, None where the core's
    reader can't place it."""
    found = tl._edit_paths(pi("write", {"path": path, "content": "x"}, env=env))
    return None if found is None else found[0]


def test_pis_edit_paths_are_read_as_pi_reads_them(tmp_path):
    inside = tmp_path / "work"
    (inside / "sub").mkdir(parents=True)
    outside = tmp_path / "out"
    ok = dict(entries=["edit"], start_dir=str(inside), cwd=str(inside),
              env={"HOME": str(inside), "USERPROFILE": str(inside)})

    def refused(path, **kw):
        write = denied(pi("write", {"path": path, "content": "x"}, **{**ok, **kw}))
        edit = denied(pi("edit", {"path": path, "edits": [{"oldText": "a", "newText": "b"}]},
                         **{**ok, **kw}))
        assert (write is None) == (edit is None), path
        return write is not None

    url = (inside / "c").as_uri()
    for path in ("sub/a.py", "@sub/a.py", str(inside / "b"), "@" + str(inside / "b"),
                 url, "file://localhost" + url[len("file://"):], "@" + url,
                 "file://" + str(inside / "c"), "~/sub/a.py", "@~/sub/a.py",
                 "sub\u00a0x.py",
                 # Pi expands only `~` and `~/`: `~user` is a relative name.
                 "~user/x"):
        assert not refused(path), path
    for path in ("@" + str(outside / "x"), outside.as_uri() + "/x",
                 "@" + outside.as_uri() + "/x", "../x", "@../x",
                 # Node refuses a file URL with a host, or with an escaped separator.
                 "file://server" + str(inside / "x"), inside.as_uri() + "/a%2Fb",
                 # Node's URL parser drops a tab, LF or CR and reads a backslash as a
                 # separator before it takes `..` away, on every system.
                 inside.as_uri() + "/..\\out\\x", inside.as_uri() + "/.\t./out/x",
                 inside.as_uri() + "/.\n./out/x", inside.as_uri() + "/.\r./out/x",
                 inside.as_uri() + "/%2e%2E/out/x"):
        assert refused(path), path
    # The `~` is the session's home, as Pi finds it in the session's environment.
    assert refused("~/x", env={"HOME": str(outside), "USERPROFILE": str(outside)})


def test_pis_edit_path_takes_its_dots_before_a_link_as_pi_does(tmp_path):
    inside = tmp_path / "work"
    (inside / "a" / "b").mkdir(parents=True)
    try:
        (inside / "link").symlink_to(inside / "a" / "b", target_is_directory=True)
    except OSError:
        pytest.skip("this account can't make a symlink")
    ok = dict(entries=["edit"], start_dir=str(inside), cwd=str(inside))
    # Pi takes `..` from the path it joins before any link is followed, as Node's
    # `path.resolve` does: `link/../../x` is a file beside the folder, not in it.
    assert denied(pi("write", {"path": "link/../../x", "content": "x"}, **ok)) is not None
    assert denied(pi("write", {"path": "link/../a/x", "content": "x"}, **ok)) is None


def test_pi_reads_windows_drive_paths_and_its_profile_home(monkeypatch):
    monkeypatch.setattr("moxi.paths._WINDOWS", True)
    env = {"USERPROFILE": "C:\\Users\\Some One", "HOME": "C:\\elsewhere"}
    assert pi_edit_path("/c/work/a.py", env) == "C:\\work\\a.py"
    assert pi_edit_path("@/mnt/d/work", env) == "D:\\work"
    assert pi_edit_path("/cygdrive/c", env) == "C:\\"
    assert pi_edit_path("file:///C:/work/a%20b.py", env) == "C:\\work\\a b.py"
    assert pi_edit_path("file://server/share/a", env) == "\\\\server\\share\\a"
    assert pi_edit_path("file:///work/a", env) is None
    assert pi_edit_path("~\\a.py", env) == "C:\\Users\\Some One\\a.py"
    assert pi_edit_path("//c/work", env) == "//c/work"


def test_pi_reads_file_urls_and_the_home_as_node_does_off_windows(monkeypatch):
    monkeypatch.setattr("moxi.paths._WINDOWS", False)
    env = {"HOME": "/home/you", "USERPROFILE": "/elsewhere"}
    assert pi_edit_path("~/a", env) == "/home/you/a"
    assert pi_edit_path("~", env) == "/home/you"
    assert pi_edit_path("~\\a", env) == "~\\a"
    assert pi_edit_path("/c/work", env) == "/c/work"
    assert pi_edit_path("file:///w/a%20b", env) == "/w/a b"
    assert pi_edit_path("file://localhost/w", env) == "/w"
    assert pi_edit_path("file://\uff4cocalhost/w", env) == "/w"
    assert pi_edit_path("file://host/w", env) is None
    assert pi_edit_path("file:///w/%zz", env) is None
    assert pi_edit_path("@\u2003a", env) == " a"


def test_a_pi_path_the_core_reader_can_t_place_is_refused(tmp_path, monkeypatch):
    inside = tmp_path / "work"
    inside.mkdir()
    ok = dict(entries=["edit"], start_dir=str(inside), cwd=str(inside))
    assert denied(pi("write", {"path": "a.py", "content": "x"}, **ok)) is None
    # No home Pi finds: `~/a.py` names no place, so the write is refused.
    monkeypatch.setattr("moxi.paths._WINDOWS", False)
    monkeypatch.setattr("moxi.paths._account_home", lambda: None)
    assert pi_edit_path("~/a.py", {}) is None
    assert denied(pi("write", {"path": "~/a.py", "content": "x"}, **ok)) is not None
    assert denied(pi("edit", {"path": "@~/a.py", "edits": []}, **ok)) is not None
    # On Windows a host Node rewrites is one the reader doesn't spell: refused too.
    monkeypatch.setattr("moxi.paths._WINDOWS", True)
    for url in ("file://[::1]/w/a.py", "file://0x7f.1/w/a.py"):
        assert denied(pi("write", {"path": url, "content": "x"}, **ok)) is not None, url


def test_a_pi_file_url_nodes_read_differently_is_refused(tmp_path, monkeypatch):
    # Node 22 never takes away with `..` a first URL segment led by a drive letter that
    # runs on (`C:a`), Node 26 does: the path Pi writes turns on its Node, so the guard
    # refuses the call rather than judge a path Pi may not write.
    inside = tmp_path / "work"
    inside.mkdir()
    ok = dict(entries=["edit"], start_dir=str(inside), cwd=str(inside))
    # Node 26 reads it as a file inside the start folder, Node 22 as one under `C:a`.
    url = "file:///C:a/.." + inside.as_uri()[len("file://"):] + "/a.py"
    assert denied(pi("write", {"path": url, "content": "x"}, **ok)) is not None
    assert denied(pi("edit", {"path": "@" + url, "edits": []}, **ok)) is not None
    for windows in (False, True):
        monkeypatch.setattr("moxi.paths._WINDOWS", windows)
        assert pi_edit_path("file:///C:a/../w/x", {}) is None
        assert pi_edit_path("file:///C:a/./w/x", {}) == ("C:a\\w\\x" if windows
                                                       else "/C:a/w/x")
    assert pi_edit_path("file://h/C:a/../b", {}) is None
    # `C|a` is no drive to any Node: its `..` takes it away.
    monkeypatch.setattr("moxi.paths._WINDOWS", False)
    assert pi_edit_path("file:///C|a/../w/x", {}) == "/w/x"


def test_the_api_column_answers_for_pi():
    import moxi_turns

    col = moxi_turns.tool_map("pi")
    assert col.problems(list(col.read_only)) == []
    assert col.problems(["read", "command:git log", "edit"]) == []
