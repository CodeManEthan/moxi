"""turns' three shipped guards: their declarations, the removal judge over the shell hook's
cases and its filter, no-nested-agents as data on both harnesses, question mode's judge and
reminder, and each through the Claude endpoint's guard runner with the real loader."""

from __future__ import annotations

import os
import random
import re
from dataclasses import replace
from itertools import product
import time
from types import SimpleNamespace

import pytest

import moxi_turns.guards as guards
import removal_cases as rc
from claude_runner import FakeRunner, pipe_pair
from conftest import write_config
from moxi_turns import claude_leg as leg
from moxi_turns import config, listeners, protocol
from moxi_turns.claude_endpoint import ClaudeHarness
from moxi_turns.endpoint import Endpoint
from moxi_turns.guards import (GUARDS, KILL_COMMAND_WORDS, Deny, Found, Guard, Prompt,
                               ToolCall, _kill_match, compile_match, judge_of,
                               regex_problem)
from moxi_turns.guards import question as qm
from moxi_turns.guards import removal
from moxi_turns.guards.kill import classify
from moxi_turns.guards.run import GuardRunner, break_deny, decide, entry_for
from moxi_turns.guards.shell import read_shell
from moxi_turns.results import SessionEvent

BY_NAME = {g.name: g for g in GUARDS}
REMOVAL = BY_NAME["removal"]
FILTER = compile_match(REMOVAL)["command"]
LETTERS = {text: letter for letter, text in removal.REASONS.items()}


def found(g: Guard) -> Found:
    return Found(f"turns.{g.name}", g, "module", module="turns")


# -- the declarations --------------------------------------------------------------------

def test_turns_declares_four_guards_by_switch_two_by_stamp_and_one_by_a_setting():
    assert [g.name for g in GUARDS] == ["removal", "kill", "no-nested-agents",
                                        "question-mode", "tool-list", "run-limit",
                                        "own-pane-keys"]
    assert BY_NAME["own-pane-keys"].sessions == "moxi_turns.guards.own_pane:runs"
    assert [g.name for g in GUARDS if g.switch is None] == ["tool-list", "run-limit",
                                                            "own-pane-keys"]
    schema = config.schema()
    from moxi.units import switch_problem

    assert BY_NAME["tool-list"].sessions == "moxi_turns.tool_list:stamped"
    assert BY_NAME["run-limit"].sessions == "moxi_turns.run_limit:stamped"
    for g in GUARDS[:4]:
        assert g.problems() == [], g.name
        assert g.switch in guards_switches()
        assert switch_problem(schema, g.switch) is None
        assert schema.keys[g.switch].default is False
        assert g.doc and "\n" not in g.doc


def guards_switches() -> set[str]:
    from moxi_turns import module

    return set(module.QUESTIONS)


def test_the_declarations_match_the_design():
    assert REMOVAL.calls == {"antigravity": ("run_command",),
                             "claude": ("Bash",), "codex": ("Bash",),
                             "copilot": ("Bash",),
                             "grok": ("run_terminal_command", "monitor", "Shell"),
                             "muse": ("bash", "bash_input", "monitor", "powershell",
                                      "powershell_input"),
                             "opencode": ("bash", "shell"), "pi": ("bash", "powershell")}
    assert REMOVAL.who == guards.WHO[0]
    assert REMOVAL.match == {"command": guards.REMOVAL_MATCH} and REMOVAL.match_flags == "i"
    assert regex_problem(guards.REMOVAL_MATCH) is None
    assert (REMOVAL.judge, REMOVAL.on_error, REMOVAL.switch) == (
        "moxi_turns.guards.removal:judge", "allow", "guards.removal")
    kill = BY_NAME["kill"]
    assert kill.calls == {
        "claude": ("Bash", "Monitor", "PowerShell"),
        "codex": ("Bash",),
        "opencode": ("bash", "shell"),
        "pi": ("bash", "powershell"),
    }
    assert (kill.who, kill.match, kill.match_flags) == (
        guards.WHO[0], {"command": guards.KILL_MATCH}, "i")
    assert regex_problem(guards.KILL_MATCH) is None
    assert (kill.judge, kill.on_error, kill.deadline_ms, kill.switch) == (
        "moxi_turns.guards.kill:judge", "deny", 2000, "kill_guard.enabled")
    nested = BY_NAME["no-nested-agents"]
    assert nested.calls == {"claude": ("Agent", "Task"),
                            "codex": ("spawn_agent", "collaborationspawn_agent"),
                            "copilot": ("Agent",),
                            "grok": ("spawn_subagent", "Task"),
                            "muse": ("workflow",),
                            "opencode": ("task", "subagent")}
    assert (nested.who, nested.judge, nested.switch) == ("agents", None,
                                                         "guards.no_nested_agents")
    assert nested.deny == guards.NO_NESTED_AGENTS_DENY
    q = BY_NAME["question-mode"]
    assert (q.calls, q.who, q.wants, q.on_error, q.switch) == (
        {"antigravity": ("ask_question",), "claude": ("AskUserQuestion",),
         "copilot": ("AskUserQuestion",), "grok": ("ask_user_question", "AskQuestion")},
        "any", ("prompts",), "deny", "guards.question_mode")
    assert q.judge == "moxi_turns.guards.question:judge"
    assert q.deadline_ms == 3000
    assert guards.LISTENERS == ((("prompt",), "moxi_turns.guards.question:on_prompt"),
                                (("start",), "moxi_turns.startline:answer",
                                 {"listed_only": True}))


def test_question_modes_deadline_is_clamped_by_max_wait():
    q = BY_NAME["question-mode"]
    assert q.deadline() == 3000                      # max_wait_ms's default
    assert q.deadline(10_000) == 3000
    assert q.deadline(1200) == 1200
    on = guards.On(found(q), ("switch",))
    assert entry_for(on, "claude", 3000).deadline_ms == 3000
    assert entry_for(on, "claude", 800).deadline_ms == 800


def test_each_judge_target_imports():
    for g in GUARDS:
        if g.judge:
            assert callable(judge_of(found(g)))


def test_the_entry_points_name_this_module_for_guards_and_listeners():
    from importlib.metadata import entry_points

    assert [e.value for e in entry_points(group=guards.GROUP) if e.name == "turns"] == \
        ["moxi_turns.guards"]
    assert [e.value for e in entry_points(group=listeners.GROUP) if e.name == "turns"] == \
        ["moxi_turns.guards"]


def test_the_real_loader_finds_them_off_and_the_switch_or_list_turns_each_on(turns_env):
    env = dict(os.environ)
    loaded = guards.load(env=env)
    assert {f.id for f in loaded.off} >= {"turns.removal", "turns.no-nested-agents",
                                          "turns.question-mode", "turns.kill"}
    assert [(o.id, o.by) for o in loaded.on] == [("turns.own-pane-keys", ("sessions",))]
    assert not [p for p in loaded.problems if p.id.startswith("turns")]
    write_config(turns_env, '[guards]\nrun = ["turns.no-nested-agents"]\nremoval = true\n'
                            '[kill_guard]\nenabled = true\n')
    loaded = guards.load(env=env)
    assert {(o.id, o.by) for o in loaded.on} == {("turns.removal", ("switch",)),
                                                 ("turns.kill", ("switch",)),
                                                 ("turns.no-nested-agents", ("list",)),
                                                 ("turns.own-pane-keys", ("sessions",))}


@pytest.mark.parametrize("command", [
    "/bin/kill 19",
    "/usr/bin/pkill worker",
    "/usr/bin/systemctl --user exit",
    "for pid in 19; do kill $pid; done",
    "if true; then kill 19; fi",
    "command kill 19",
    "nice kill 19",
    "setsid kill 19",
    "time kill 19",
    "! kill 19",
    "MODE=test kill 19",
    "bash -c 'kill 19'",
    "fuser -k socket",
    "taskkill.exe /PID 19",
    "C:\\Windows\\System32\\taskkill.exe /PID 19",
    "wmic.exe process where name='worker.exe' delete",
    "kill 19",
    "sudo -n kill 19",
    "env MODE=test timeout 5 pkill worker",
    "find . -exec kill 19 ;",
    "echo x | xargs kill",
    "systemctl --user status worker.service",
    "Get-Process worker | Stop-Process",
    "(Get-Process worker).Kill()",
    "ssh localhost kill 19",
])
def test_the_kill_filter_passes_calls_the_judge_may_refuse(command):
    assert compile_match(BY_NAME["kill"])["command"].search(command)


def test_the_kill_filter_passes_every_shell_script_shape_the_classifier_reads():
    kill_filter = compile_match(BY_NAME["kill"])["command"]
    prefixes = ("", "/bin/", "/usr/bin/")
    shells = ("sh", "bash", "dash", "ash", "zsh")
    options = ("-c", "-lc", "--posix -c")
    wrappers = ("", "command ", "env ", "sudo ")

    for prefix, shell, option, wrapper in product(prefixes, shells, options, wrappers):
        command = f"{wrapper}{prefix}{shell} {option} 'kill 19'"
        assert kill_filter.search(command), command


def test_adding_a_classifier_word_adds_it_to_the_kill_filter():
    words = (*KILL_COMMAND_WORDS, "terminate-worker")
    assert re.search(_kill_match(words), "env terminate-worker 19")


@pytest.mark.parametrize(("command", "dialect"), [
    ("k'i'll 19", "sh"),
    ('k"il"l 19', "sh"),
    ('"k"ill 19', "sh"),
    ('"kill" 19', "sh"),
    ("k\\ill 19", "sh"),
    ("kil\\\nl 19", "sh"),
    ("$'kill' 19", "sh"),
    ("pk''ill worker", "sh"),
    ("sys''temctl --user stop plasma-plasmashell.service", "sh"),
    ("bash -c 'k\"\"ill 19'", "sh"),
    ("Stop-Pro`cess -Id 19", "powershell"),
    ("St''op-Process -Id 19", "powershell"),
    ("tas^kkill /pid 19", "cmd"),
])
def test_the_kill_filter_reads_a_split_command_word_as_the_judge_does(command, dialect):
    assert classify(command, dialect=dialect, system="linux", local_names=())
    assert compile_match(BY_NAME["kill"])["command"].search(command), command


_SPLITS = {
    "sh": ("''", '""', "\\", "\\\n", "'$'"),
    "powershell": ("''", '""', "`"),
    "cmd": ('""', "^"),
}


def test_every_split_of_every_classifier_word_reaches_the_judge():
    kill_filter = compile_match(BY_NAME["kill"])["command"]
    for dialect, splits in _SPLITS.items():
        for word in KILL_COMMAND_WORDS:
            for at, split in product(range(1, len(word)), splits):
                rest = word[at:]
                if split == "`" and rest[0] in "0abefnrtuv":
                    continue
                command = (f"{word[:at]}$'{rest}' 19" if split == "'$'"
                           else f"{word[:at]}{split}{rest} 19")
                [first] = read_shell(command, dialect=dialect).commands[:1]
                assert first.words[0].text == word, (dialect, command)
                assert kill_filter.search(command), (dialect, command)


@pytest.mark.parametrize("command", [
    "e'c'ho \"skill\"",
    "'kil'n 19",
    "\"ki\"ln 19",
])
def test_a_quoted_word_that_is_no_kill_command_stays_out_of_the_judge(command):
    assert compile_match(BY_NAME["kill"])["command"].search(command) is None
    assert classify(command, system="linux", local_names=()) == ()


@pytest.mark.parametrize("command", [
    "cat ~/.claude/skills/killed-processes.md",
    "git log --grep=killed",
])
def test_the_kill_filter_keeps_unrelated_text_out_of_the_judge(command):
    assert compile_match(BY_NAME["kill"])["command"].search(command) is None


def test_the_listener_rows_load_from_the_group():
    reg = listeners.load(entries=[SimpleNamespace(name="turns", load=lambda: guards)],
                         order=())
    assert [(ls.module, ls.events, ls.target) for ls in reg.listeners] == [
        ("turns", frozenset({"prompt"}), "moxi_turns.guards.question:on_prompt"),
        ("turns", frozenset({"start"}), "moxi_turns.startline:answer")]
    assert not reg.broken


# -- the session id start line ---------------------------------------------------------------

@pytest.mark.parametrize("source", ["startup", "resume", "clear", "compact"])
def test_the_start_line_gives_the_sessions_id_at_every_source(source):
    reg = listeners.load(entries=[SimpleNamespace(name="turns", load=lambda: guards)],
                         order=("turns",))
    got = listeners.ask(reg, SessionEvent("ready", "claude", "s-9", source=source), 2.0)
    assert got == (f"This session's id is s-9 (as of this {source}). It replaces any "
                   "session id given at launch, which a clear makes stale.")


def test_the_start_line_says_nothing_without_an_id_or_off_the_list():
    on = listeners.load(entries=[SimpleNamespace(name="turns", load=lambda: guards)],
                        order=("turns",))
    assert listeners.ask(on, SessionEvent("ready", "claude", None, source="clear"), 2.0) \
        is None
    off = listeners.load(entries=[SimpleNamespace(name="turns", load=lambda: guards)],
                         order=None, limit=0)
    assert "turns" not in off.start_order()
    assert listeners.ask(off, SessionEvent("ready", "claude", "s-9", source="clear"),
                         2.0) is None


# -- the removal judge -------------------------------------------------------------------

def call_for(command, *, agent=None) -> ToolCall:
    return ToolCall("claude", "s-1", agent, "Bash", "tu-1", {"command": command}, rc.CWD,
                    None, {"HOME": rc.HOME})


def verdict(answer) -> str:
    if answer is None:
        return "pass"
    assert isinstance(answer, Deny)
    return LETTERS[answer.reason]


def test_the_case_labels_are_unique():
    labels = [c[0] for c in rc.CASES]
    assert len(labels) == len(set(labels)) and len(labels) > 250


@pytest.mark.parametrize("label,command,expect", rc.CASES, ids=[c[0] for c in rc.CASES])
def test_a_removal_case(label, command, expect):
    assert verdict(removal.judge(call_for(command))) == expect
    if expect != "pass":
        assert FILTER.search(command), "the filter must pass every call the judge refuses"


def test_a_subagents_call_is_judged_the_same():
    assert verdict(removal.judge(call_for("cd t && rm -rf *", agent="a-1"))) == "T"


@pytest.mark.parametrize("given", [{}, {"command": ["cd t && rm -rf *"]}, {"command": None},
                                   {"cmd": "cd t && rm -rf *"}])
def test_input_the_judge_cant_read_passes(given):
    assert removal.judge(ToolCall("claude", "s", None, "Bash", input=given)) is None


@pytest.mark.parametrize("text", [r"r\m", "r''m", "R''M", "rm''dir", "r\"m\"d'i'r"])
def test_the_filter_passes_a_removal_word_split_by_quotes_and_backslashes(text):
    command = f"cd t && {text} -rf x/*"
    assert FILTER.search(command)
    # Rule T reads the text with every quote and backslash deleted, and is case-sensitive.
    assert verdict(removal.judge(call_for(command))) == ("pass" if "R" in text else "T")


def test_the_filter_passes_over_commands_the_rule_could_not_refuse():
    for text in ["ls -la", "git status", "echo arm farm", "rmx sub/*", "cd t && ls *",
                 "bash -c 'echo $X'", "cd t && r{}m -rf *", "cd t && r$'m' -rf *"]:
        assert not FILTER.search(text)
        assert removal.judge(call_for(text)) is None


def test_the_filter_passes_every_command_the_judge_refuses_over_random_text():
    rng = random.Random(8)
    # Rule T needs all three of a cd, an rm and a *, so those come up more often.
    alphabet = list("rmdiRMDI'\"\\{}$ -c*/.;~ab") + ["bash ", "sh ", " -c ", "rmdir", "ı",
                                                       "ſ", "K"] + ["cd ", "rm", " *"] * 4
    refused = 0
    for _ in range(4000):
        text = "".join(rng.choice(alphabet) for _ in range(rng.randint(1, 14)))
        if removal.judge(call_for(text)) is not None:
            refused += 1
            assert FILTER.search(text), text
    assert refused > 200


@pytest.mark.parametrize("text,want", [
    ("cat > s <<'E'\nrm *\nE\necho", "cat > s <<'E'\nE\necho"),
    ("cat > s <<-'E'\n\trm *\n\tE", "cat > s <<-'E'\n\tE"),
    ("cat > a <<'A'; tee b <<\\B\nx\nA\ny\nB", "cat > a <<'A'; tee b <<\\B\nA\nB"),
    ("cat <<'E' | sh\nrm *\nE", "cat <<'E' | sh\nrm *\nE"),
    ("cat > s <<'E' || true\nrm *\nE", "cat > s <<'E' || true\nE"),
    ("cat > s <<E\nrm *\nE", "cat > s <<E\nrm *\nE"),
    ("cat > s <<'E'\nrm *\n", "cat > s <<'E'\nrm *\n")])
def test_the_heredoc_cut(text, want):
    assert removal.cut_heredocs(text) == want


def test_the_reason_gives_two_fixes_and_names_no_ones_paths():
    answer = removal.judge(call_for("cd t && rm -rf *"))
    assert answer.reason == removal.REASON_T and removal.REASONS == {"T": removal.REASON_T}
    assert answer.reason.startswith("Refused before it ran (turns removal guard")
    assert "(1) Drop the cd and use full paths" in answer.reason
    assert "(2) If the text is file content" in answer.reason
    assert "/home/" not in answer.reason and "operator" not in answer.reason
    assert "hook" not in answer.reason


@pytest.mark.parametrize("harness,tool", [("codex", "Bash"),
                                           ("grok", "run_terminal_command"),
                                           ("grok", "monitor"),
                                           ("grok", "Shell"),
                                           ("opencode", "bash"),
                                           ("opencode", "shell")])
def test_removal_refuses_a_codex_and_an_opencode_shell_call_with_that_harness_reason(
        harness, tool):
    on = guards.On(found(REMOVAL), ("switch",))
    entry = entry_for(on, harness, 3000)
    assert entry is not None and entry.judge is True and \
        entry.calls == REMOVAL.patterns(harness) and tool in entry.calls
    command = "cd t && rm -rf *"
    assert decide([entry], tool, None, {"command": command}).verdict == "ask"
    assert decide([entry], tool, None, {"command": "ls -la"}).verdict == "next"
    answer = removal.judge(ToolCall(harness, "s-1", None, tool, "tu-1", {"command": command}))
    assert isinstance(answer, Deny) and answer.reason == removal.REASON_T_UNWATCHED
    assert removal.HARNESS_REASONS[harness] == {"T": removal.REASON_T_UNWATCHED}
    assert removal.judge(ToolCall(harness, "s-1", None, tool,
                                  input={"command": "rm -rf ~/tmp/x/*"})) is None


def test_the_unwatched_reason_drops_the_approval_stop_and_keeps_the_fixes():
    reason = removal.REASON_T_UNWATCHED
    assert reason.startswith("Refused before it ran (turns removal guard")
    assert "Claude Code" not in reason and "approval" not in reason
    assert "nobody watching" in reason and "a folder nobody checked" in reason
    assert "(1) Drop the cd and use full paths" in reason and "git -C DIR" in reason
    assert "(2) If the text is file content" in reason
    assert "/home/" not in reason and "operator" not in reason and "hook" not in reason
    assert removal.refusal("cd t && rm -rf *") == removal.REASON_T
    assert removal.refusal("cd t && rm -rf *", "codex") == removal.REASON_T_UNWATCHED


def test_the_checked_claude_code_version_is_a_constant():
    assert removal.CHECKED_CLAUDE == "2.1.325"


# -- the plain definition the cut is checked against ---------------------------------------
# Kept here as the plain statement of the cut.

def _plain_feeds_a_file(cmd: str) -> bool:
    words = cmd.split()
    while words and (words[0] in removal.LEADERS or removal.ASSIGNMENT.match(words[0])):
        words.pop(0)
    if not words:
        return False
    name = words[0].rsplit("/", 1)[-1]
    return name in ("cat", "tee") or (name in ("python3", "node") and "-" in words[1:])


def _plain_closing_line(raw: str, start: int, delim: str, *, tabs: bool):
    j = start
    while True:
        k = raw.find("\n", j)
        line = raw[j:] if k < 0 else raw[j:k]
        if (line.lstrip("\t") if tabs else line) == delim:
            return j, (len(raw) if k < 0 else k + 1)
        if k < 0:
            return None
        j = k + 1


def _plain_cut(raw: str) -> str:
    keep, last = [], 0
    i, n = 0, len(raw)
    quote = None
    cmd_start = 0
    pending: list[list] = []
    while i < n:
        c = raw[i]
        if quote:
            if c == "\\" and quote != "'":
                i += 2
                continue
            if (c == "'" and quote in ("'", "$'")) or (c == '"' and quote == '"'):
                quote = None
            i += 1
        elif c == "\\":
            i += 2
        elif c in "'\"":
            quote = c
            i += 1
        elif raw.startswith("$'", i):
            quote = "$'"
            i += 2
        elif c == "#" and (i == 0 or raw[i - 1] in " \t\n;&|()"):
            j = raw.find("\n", i)
            i = n if j < 0 else j
        elif raw.startswith("<<<", i):
            i += 3
        elif raw.startswith("<<", i):
            m = removal.HEREDOC.match(raw, i + 2)
            if m:
                quoted = m.group(5) is None
                delim = next(g for g in m.group(2, 3, 4, 5) if g is not None)
                pending.append([delim, m.group(1) == "-",
                                quoted and _plain_feeds_a_file(raw[cmd_start:i])])
                i = m.end()
            else:
                i += 2
        elif raw.startswith("||", i):
            cmd_start = i = i + 2
        elif c == "|":
            for h in pending:
                h[2] = False
            cmd_start = i = i + 1
        elif c in ";&()":
            cmd_start = i = i + 1
        elif c == "\n":
            cmd_start = i = i + 1
            for delim, tabs, cut in pending:
                found = _plain_closing_line(raw, i, delim, tabs=tabs)
                if found is None:
                    break
                body_end, after = found
                if cut:
                    keep.append(raw[last:i])
                    last = body_end
                cmd_start = i = after
            pending = []
        else:
            i += 1
    keep.append(raw[last:])
    return "".join(keep)


def _whole_text_matches(text: str) -> bool:
    return any(removal.CD.search(t) and removal.RM.search(t) and "*" in t
               for t in (text, re.sub(r"['\"\\]", "", text)))


def test_the_cut_matches_the_plain_definition_over_random_text():
    rng = random.Random(20261218)
    writers = ["cat", "tee", "python3 -", "node -", "bash", "/usr/bin/cat", "LC_ALL=C cat"]
    bodies = ["cd x\nrm -rf *", "plain file text", "rm *", "x", ""]
    soups = ["cat", "tee ", "python3", " - ", "<<'A'", "<<-'A'", "<<A", "<<''", "\nA\n", "\n",
             " ", "|", "||", ";", "&", "(", ")", "'", '"', "\\", "$'", "#", "<<<", "x", "rm *"]
    total = cuts = 0
    for _ in range(4000):
        if rng.random() < 0.7:
            delimiters = [f"D{at}" for at in range(rng.randrange(2, 6))]
            between = [" ", " word ", " - ", " | shell ", " |& shell ", " || cat "]
            line = [rng.choice(writers)]
            tabs = []
            for at, delim in enumerate(delimiters):
                if at:
                    line.append(rng.choice(between))
                tabbed = rng.random() < 0.25
                tabs.append(tabbed)
                line.append(f"<<{'-' if tabbed else ''}'{delim}'")
            text = "".join(line) + "\n"
            for delim, tabbed in zip(delimiters, tabs, strict=True):
                closer = f"\t{delim}" if tabbed else delim
                text += f"{rng.choice(bodies)}\n{closer}\n"
        else:
            text = "".join(rng.choice(soups) for _ in range(rng.randrange(1, 22)))
        total += 1
        cuts += _plain_cut(text) != text
        assert removal.cut_heredocs(text) == _plain_cut(text), text
    assert cuts >= total // 10


@pytest.mark.parametrize("text", [
    "cat <<'A' <<'B' | shell\nfirst\nA\nsecond\nB\n",
    "cat <<'A' | shell\nfirst\nA\ncat <<'B'\nsecond\nB\n",
    "false || cat <<'A'\nbody\nA\n",
    "x<<''/cat <<'A'\n\nbody\nA\n",
    "python3 -<<'A'x <<'B'\nbody A\nA\nbody B\nB\n",
], ids=[
    "all-open-bodies-before-a-pipe",
    "pipe-count-resets-at-a-newline",
    "or-starts-a-new-command",
    "command-name-continues-after-an-operator",
    "an-interrupted-dash-is-not-carried",
])
def test_the_cut_carries_reader_state_across_operators(text):
    assert removal.cut_heredocs(text) == _plain_cut(text)


def test_the_uncut_text_covers_the_cut_text_over_random_text():
    rng = random.Random(7)
    tokens = ["cd ", "rm ", "*", "cat <<'E'\n", "\nE\n", "x", "'", '"', "\\", " ", "cd x\n"]
    for _ in range(4000):
        text = "".join(rng.choice(tokens) for _ in range(rng.randrange(1, 20)))
        if removal.rules(text) == "T":
            assert _whole_text_matches(text), text


def _best(read, text: str, readings: int = 5) -> float:
    best = None
    for _ in range(readings):
        start = time.perf_counter()
        read(text)
        took = time.perf_counter() - start
        best = took if best is None else min(best, took)
    return best


def test_the_reader_reads_in_step_with_the_text():
    def rep(word: str):
        return lambda size: (word * (size // len(word) + 1))[:size]

    rows = [
        rep("<<A\n"),
        lambda size: "".join(f"<<A{i}\n" for i in range(size // 8))[:size],
        lambda size: "cat " + rep("<<'A' ")(size),
        rep("<<'A'"),
        rep("<<A |"),
        rep("{ <<'A' "),
        lambda size: "python3 " + rep("x <<'A' ")(size),
    ]
    for build_text in rows:
        short, longer = build_text(2048), build_text(16384)
        short_best = _best(removal.rules, short)
        longer_early_best = _best(removal.rules, longer, readings=3)
        assert longer_early_best < 64 * max(short_best, 1e-9)
        longer_best = min(longer_early_best, _best(removal.rules, longer, readings=2))
        assert longer_best < 24 * max(short_best, 1e-9)


def _at_length(length: int) -> str:
    head = "cat > f <<'EOF'\ncd x\nrm -rf *\n"
    tail = "\nEOF"
    return head + "x" * (length - len(head) - len(tail)) + tail


def test_a_command_at_the_read_limit_is_read_and_one_past_it_is_not():
    at = _at_length(removal.READ_LIMIT)
    assert len(at) == removal.READ_LIMIT and removal.refusal(at) is None
    past = _at_length(removal.READ_LIMIT + 1)
    assert len(past) == removal.READ_LIMIT + 1
    assert removal.refusal(past) == removal.REASON_LONG


def test_the_cut_and_the_rules_take_any_length():
    text = _at_length(removal.READ_LIMIT * 2)
    assert removal.cut_heredocs(text) == "cat > f <<'EOF'\nEOF"
    assert removal.rules(text) == ""


@pytest.mark.parametrize("harness", ["claude", "codex", "opencode", "pi"])
def test_a_long_command_that_matches_only_in_its_body_is_refused_on_each_harness(harness):
    assert removal.refusal(_at_length(removal.READ_LIMIT + 5), harness) == removal.REASON_LONG
    assert removal.judge(ToolCall(harness, "s-1", None, "Bash", "tu-1",
                                  {"command": _at_length(removal.READ_LIMIT + 5)})).reason == \
        removal.REASON_LONG


def test_a_long_command_whose_whole_text_does_not_match_runs():
    text = "rm -rf /x/" + "y" * (removal.READ_LIMIT + 100)
    for harness in ("claude", "codex", "opencode", "pi"):
        assert removal.refusal(text, harness) is None


def test_long_commands_follow_the_whole_text_over_random_text():
    rng = random.Random(99)
    pieces = ["cd x ", "rm -rf ", "* ", "plain words ", "cat <<'E'\n", "\nE\n"]
    matches = 0
    total = 60
    for _ in range(total):
        text = "".join(rng.sample(pieces, rng.randrange(len(pieces) + 1)))
        text += "x" * (removal.READ_LIMIT + 1 - len(text))
        assert len(text) > removal.READ_LIMIT
        matches += _whole_text_matches(text)
        want = removal.REASON_LONG if _whole_text_matches(text) else None
        assert removal.refusal(text) == want
    assert 0 < matches < total


@pytest.mark.parametrize("harness,tool,watched", [
    ("claude", "Bash", True), ("claude", "Bash", False),
    ("codex", "Bash", True), ("codex", "Bash", False),
    ("opencode", "bash", True), ("opencode", "bash", False),
    ("opencode", "shell", True), ("pi", "bash", True), ("pi", "powershell", False)])
def test_a_long_call_is_refused_through_the_runner(harness, tool, watched):
    command = "cd t && rm -rf *\n" + "<<A\n" * 6000
    runner = GuardRunner(harness, settings=lambda: ([], 3000), watched=watched,
                         load=lambda on: guards.Loaded(
                             on=(guards.On(found(REMOVAL), ("switch",)),)),
                         record=lambda *a: None, clear=lambda *a: None)
    try:
        runner.reload()
        call = ToolCall(harness, "s-1", None, tool, "tu-1", {"command": command},
                        rc.CWD, None, {"HOME": rc.HOME})
        got = runner.ask(call, ["turns.removal"])
        want = removal.REASON_T if harness == "claude" else removal.REASON_T_UNWATCHED
        assert got.deny == want
    finally:
        runner.close()


# -- no-nested-agents ----------------------------------------------------------------------

@pytest.mark.parametrize("harness,tool,agent,want", [
    ("claude", "Agent", "a-1", "deny"), ("claude", "Task", "a-1", "deny"),
    ("claude", "Agent", None, "next"), ("claude", "Agent", "", "next"),
    ("claude", "Bash", "a-1", "next"),
    ("codex", "spawn_agent", "a-1", "deny"), ("codex", "spawn_agent", None, "next"),
    ("codex", "collaborationspawn_agent", "a-1", "deny"),
    ("codex", "collaborationspawn_agent", None, "next"),
    ("codex", "collaborationwait_agent", "a-1", "next"),
    ("codex", "Agent", "a-1", "next"),
    ("grok", "spawn_subagent", "child", "deny"),
    ("grok", "spawn_subagent", None, "next"),
    ("grok", "Task", "child", "deny"), ("grok", "Task", None, "next"),
    ("grok", "Shell", "child", "next"),
    ("opencode", "task", "ses_child", "deny"), ("opencode", "task", None, "next"),
    ("opencode", "subagent", "ses_child", "deny"),
    ("opencode", "subagent", None, "next"),
    ("opencode", "shell", "ses_child", "next")])
def test_no_nested_agents_is_data_only_on_every_harness(harness, tool, agent, want):
    on = guards.On(found(BY_NAME["no-nested-agents"]), ("switch",))
    entry = entry_for(on, harness, 3000)
    assert entry is not None and entry.judge is False
    d = decide([entry], tool, agent, {})
    assert d.verdict == want
    if want == "deny":
        assert d.deny == guards.NO_NESTED_AGENTS_DENY and not d.ask


def test_the_codex_matcher_names_both_spawn_names_exactly():
    from moxi_turns import codex_hooks

    nested = BY_NAME["no-nested-agents"]
    assert codex_hooks.matcher(nested.patterns("codex")) == \
        "spawn_agent|collaborationspawn_agent"


# -- question mode ---------------------------------------------------------------------------

@pytest.fixture
def argv(monkeypatch):
    """The Claude Code process's arguments, through a fake reader; `reads` counts asks."""
    state = SimpleNamespace(args=["claude", "--model", "x"], reads=[], fail=None)

    def cmdline(pid):
        state.reads.append(pid)
        if state.fail is not None:
            raise state.fail
        return list(state.args)

    monkeypatch.setattr(qm, "cmdline", cmdline)
    monkeypatch.setattr(qm, "harness_pid", lambda: 4242)
    return state


def ask(*prompts, agent=None, env=None) -> ToolCall:
    return ToolCall("claude", "s-1", agent, "AskUserQuestion", "tu-1", {"questions": []},
                    "/w", None, dict(os.environ) if env is None else env, tuple(prompts))


def test_a_subagent_is_refused(turns_env, argv):
    got = qm.judge(ask(Prompt("composer", "any questions?"), agent="a-1"))
    assert got == Deny(qm.R_SUBAGENT) and not argv.reads


def test_question_mode_judges_groks_askquestion_as_its_own_question(turns_env, argv):
    q = BY_NAME["question-mode"]
    for tool in ("ask_user_question", "AskQuestion"):
        assert tool in q.patterns("grok")
        call = replace(ask(Prompt("composer", "any questions?")), harness="grok", tool=tool)
        assert qm.judge(call) is None
        assert qm.judge(replace(call, prompts=())) == Deny(
            qm.R_NOT_ASKED.replace("AskUserQuestion", tool))
        assert qm.judge(replace(call, agent_id="child")) == Deny(
            qm.R_SUBAGENT.replace("AskUserQuestion", tool))


def test_a_typed_prompt_mentioning_a_question_allows(turns_env, argv):
    assert qm.judge(ask(Prompt("composer", "One QUESTION for you"))) is None
    assert argv.reads == [4242]


def test_a_prompt_from_the_claude_apps_counts_as_typed_by_default(turns_env, argv):
    assert qm.judge(ask(Prompt("bridge", "any questions?"))) is None
    assert qm.judge(ask(Prompt("plugin", "any questions?"))) == \
        Deny(qm.R_NOT_HERE.format(origin="plugin"))


def test_a_config_of_composer_alone_refuses_a_prompt_from_the_claude_apps(turns_env, argv):
    write_config(turns_env, '[prompt]\nown_origins = ["composer"]\n')
    assert qm.judge(ask(Prompt("bridge", "any questions?"))) == \
        Deny(qm.R_NOT_HERE.format(origin="bridge"))
    assert qm.judge(ask(Prompt("composer", "any questions?"))) is None


@pytest.mark.parametrize("prompts,want", [
    ((), qm.R_NOT_ASKED),
    ((Prompt("composer", "carry on"),), qm.R_NOT_ASKED),
    ((Prompt("plugin", "go through the open questions"),),
     qm.R_NOT_HERE.format(origin="plugin")),
    ((Prompt(None, "a question"),), qm.R_NOT_HERE.format(origin="none")),
    ((Prompt("composer", "carry on"), Prompt("plugin", "a question")),
     qm.R_NOT_HERE.format(origin="plugin")),
])
def test_without_a_typed_question_it_refuses_naming_why(turns_env, argv, prompts, want):
    assert qm.judge(ask(*prompts)) == Deny(want)
    assert not argv.reads, "no argument read unless a grant is in sight"


def test_the_launch_prompt_never_counts(turns_env, argv):
    argv.args = ["claude", "--model", "x", "  any questions about the plan?\n"]
    assert qm.judge(ask(Prompt("composer", "any questions about the plan?"))) == \
        Deny(qm.R_LAUNCH)
    # A second typed prompt that is not the launch prompt allows.
    assert qm.judge(ask(Prompt("composer", "any questions about the plan?"),
                        Prompt("composer", "one more question"))) is None
    # Only a whole argument counts.
    argv.args = ["claude", "any questions about the plan? and more"]
    assert qm.judge(ask(Prompt("composer", "any questions about the plan?"))) is None


def test_the_origins_come_from_turns_config(turns_env, argv):
    write_config(turns_env, '[prompt]\nown_origins = ["composer", "plugin"]\n')
    assert qm.judge(ask(Prompt("plugin", "a question"))) is None
    write_config(turns_env, '[prompt]\nown_origins = []\n')
    assert qm.judge(ask(Prompt("composer", "a question"))) == \
        Deny(qm.R_NOT_HERE.format(origin="composer"))


def test_a_failed_argument_read_raises_and_the_runner_refuses(turns_env, argv):
    argv.fail = ProcessLookupError("gone")
    with pytest.raises(ProcessLookupError):
        qm.judge(ask(Prompt("composer", "a question")))
    g = BY_NAME["question-mode"]
    runner = GuardRunner("claude", settings=lambda: ([], 3000),
                         load=lambda on: guards.Loaded(on=(guards.On(found(g), ("switch",)),)),
                         record=lambda *a: None, clear=lambda *a: None)
    try:
        runner.reload()
        got = runner.ask(ask(Prompt("composer", "a question")), ["turns.question-mode"])
        assert got.deny == break_deny("turns.question-mode",
                                      "it raised ProcessLookupError: gone")
    finally:
        runner.close()


def test_the_real_argument_reader_reads_a_process():
    args = qm.cmdline(os.getpid())
    assert args and isinstance(args[0], str)


# -- the reminder ----------------------------------------------------------------------------

@pytest.mark.parametrize("text,want", [
    ("let's go through open questions", True),
    ("lets go through the open questions, I'm ready", True),
    ("I'm ready to answer open questions", True),
    ("let's answer the open questions", True),
    ("Okay, let's start going through open questions.", True),
    ("Go through open-questions", True),
    ("I'm not ready to go through open questions", True),
    ("go through open questions in pros", True),
    ("let's go through open questions about the prosecution case", True),
    ("a question about X", False),
    ("quick question about the cache", False),
    ("there's an open question about the cache, what do you think?", False),
    ("what open questions are left?", False),
    ("go through the diff", False),
    ("let's go through open questions in prose", False),
    ("Let's go through open questions in PROSE", False),
    ("<channel source=\"x\">let's go through open questions</channel>", False),
    ("  <task-notification>go through open questions</task-notification>", False),
    ("say hi", False), ("", False), (None, False), (["go through open questions"], False)])
def test_nudges(text, want):
    assert qm.nudges(text, ("prose",)) is want


def test_nudges_reads_the_prose_words_it_is_given():
    text = "go through open questions in pros"
    assert qm.nudges(text, ("prose",)) is True
    assert qm.nudges(text, ("prose", "pros")) is False
    assert qm.nudges("go through open questions in prose", ()) is True


def prompt_event(text, origin, env=None) -> SessionEvent:
    """A `prompt` event as the endpoint makes it: `own` from `prompt.own_origins`."""
    env = dict(os.environ) if env is None else env
    own = origin is not None and origin in config.load(env)[qm.ORIGINS_KEY]
    return SessionEvent("prompt", "claude", "s-1", env=env, cwd="/w", text=text,
                        origin=origin, own=own)


def test_the_reminder_comes_only_with_question_mode_on_and_a_counted_origin(turns_env):
    text = "let's go through the open questions"
    assert qm.on_prompt(prompt_event(text, "composer")) is None            # off
    write_config(turns_env, "[guards]\nquestion_mode = true\n")
    assert qm.on_prompt(prompt_event(text, "composer")) == qm.REMINDER
    assert qm.on_prompt(prompt_event(text, "bridge")) == qm.REMINDER
    assert qm.on_prompt(prompt_event(text, "plugin")) is None
    assert qm.on_prompt(prompt_event(text, None)) is None
    assert qm.on_prompt(prompt_event("go through the open questions in prose",
                                     "composer")) is None
    write_config(turns_env, '[guards]\nrun = ["turns.question-mode"]\n')
    assert qm.on_prompt(prompt_event(text, "composer")) == qm.REMINDER
    write_config(turns_env, '[guards]\nrun = ["turns.question-mode"]\n'
                            '[prompt]\nown_origins = ["plugin"]\n')
    assert qm.on_prompt(prompt_event(text, "plugin")) == qm.REMINDER
    assert qm.on_prompt(prompt_event(text, "composer")) is None
    write_config(turns_env, '[guards]\nquestion_mode = true\n'
                            '[prompt]\nown_origins = ["composer"]\n')
    assert qm.on_prompt(prompt_event(text, "composer")) == qm.REMINDER
    assert qm.on_prompt(prompt_event(text, "bridge")) is None


def test_pros_asks_for_prose_by_default(turns_env):
    assert config.schema().keys[qm.PROSE_KEY].default == ["prose", "pros"]
    write_config(turns_env, "[guards]\nquestion_mode = true\n")
    for text in ("let's go through the open questions in pros",
                 "let's go through the open questions in prose"):
        assert qm.on_prompt(prompt_event(text, "composer")) is None
    assert qm.on_prompt(prompt_event("let's go through the open questions",
                                     "composer")) == qm.REMINDER


def test_the_reminder_reads_the_prose_words_setting(turns_env):
    text = "let's go through the open questions in pros"
    write_config(turns_env, '[guards]\nquestion_mode = true\n'
                            '[question_mode]\nprose_words = ["prose"]\n')
    assert qm.on_prompt(prompt_event(text, "composer")) == qm.REMINDER
    write_config(turns_env, '[guards]\nquestion_mode = true\n'
                            '[question_mode]\nprose_words = ["Prose", "PROS"]\n')
    assert qm.on_prompt(prompt_event(text, "composer")) is None
    assert qm.on_prompt(prompt_event("go through the open questions in prose",
                                     "composer")) is None
    assert qm.on_prompt(prompt_event("go through the open questions",
                                     "composer")) == qm.REMINDER


def test_the_reminder_leaves_the_agent_to_judge_whether_they_are_asking_now():
    assert qm.REMINDER == (
        "The person at the keyboard just asked to go through open questions. If they are "
        "asking now, put the questions that are open now to them with AskUserQuestion: up "
        "to four per call, as many calls as you need, each self-contained with your "
        "recommendation first. Once they have answered them, count any new questions at the "
        "end of your output, as always.")


# -- through the Claude endpoint -------------------------------------------------------------

@pytest.fixture
def endpoint(turns_env):
    """A Claude endpoint whose guard runner reads the real loader and turns' config, and
    whose listeners are turns' own row."""
    made = []

    def make(config_text: str):
        write_config(turns_env, config_text)
        env = dict(os.environ, HOME="/home/user")
        runner_ = GuardRunner("claude", env=env)
        rd, w = pipe_pair()
        harness = ClaudeHarness(w, pid=os.getpid(), cwd="/home/user/proj", guards=runner_)
        reg = listeners.load(entries=[SimpleNamespace(name="turns", load=lambda: guards)],
                             order=(), env=env)
        ep = Endpoint(harness, registry=reg, env=env)
        ep.prepare()
        harness.serve(str(ep.dir / protocol.MOD_SOCK))
        fake = FakeRunner(rd)
        harness.first_line()
        fake.wait_first()
        fake.session("s-1")
        ep.open()
        made.append((ep, w))
        return fake

    yield make
    for ep, w in made:
        ep.stop("the test ended")
        w.close()


def test_end_to_end_the_switched_on_guards_reach_the_table_and_judge(endpoint, argv):
    fake = endpoint("[guards]\nremoval = true\nquestion_mode = true\n")
    table = {e["id"]: e for e in fake.first["guards"]}
    assert set(table) == {"turns.removal", "turns.question-mode", "turns.own-pane-keys"}
    assert table["turns.removal"]["match"] == {"command": guards.REMOVAL_MATCH}
    assert table["turns.removal"]["match_flags"] == "i"
    assert table["turns.question-mode"]["wants"] == ["prompts"]

    refused = fake.post(leg.PATH_GUARD, {
        "call": {"tool": "Bash", "tool_use_id": "tu-1", "input": {"command": "cd t && rm -rf *"}},
        "guards": ["turns.removal"]})
    assert refused["deny"] == removal.REASON_T
    ran = fake.post(leg.PATH_GUARD, {
        "call": {"tool": "Bash", "input": {"command": "rm -rf ~/tmp/x/*"}},
        "guards": ["turns.removal"]})
    assert "deny" not in ran and ran["broken"] == []

    asked = fake.post(leg.PATH_GUARD, {
        "call": {"tool": "AskUserQuestion", "input": {},
                 "prompts": [{"origin": "composer", "text": "a question for you"}]},
        "guards": ["turns.question-mode"]})
    assert "deny" not in asked and asked["broken"] == []
    not_asked = fake.post(leg.PATH_GUARD, {
        "call": {"tool": "AskUserQuestion", "input": {}, "prompts": []},
        "guards": ["turns.question-mode"]})
    assert not_asked["deny"] == qm.R_NOT_ASKED

    reminded = fake.post(leg.PATH_CONTEXT, {"event": "prompt", "session_id": "s-1",
                                            "text": "go through the open questions",
                                            "origin": "composer"})
    assert reminded["context"] == qm.REMINDER


def test_end_to_end_a_subagents_agent_call_is_refused_without_a_trip(endpoint):
    fake = endpoint('[guards]\nrun = ["turns.no-nested-agents"]\n')
    entry, own_pane_keys = fake.first["guards"]
    assert own_pane_keys["id"] == "turns.own-pane-keys"
    assert entry["id"] == "turns.no-nested-agents" and entry["judge"] is False
    assert entry["deny"] == guards.NO_NESTED_AGENTS_DENY and entry["who"] == "agents"



# -- the record of the last table ------------------------------------------------------------

def test_the_first_line_and_each_ready_write_the_record_of_the_table(endpoint, turns_env):
    from moxi_turns.guards import seen

    fake = endpoint("[guards]\nremoval = true\nquestion_mode = true\n")
    record = seen.read_record()
    assert {k: record[k] for k in seen.FACTS} == {
        "removal": True, "no_nested_agents": False, "ask_step": False}
    assert isinstance(record["at"], float)
    assert set(record) == {"at", *seen.FACTS}       # no entry's text

    write_config(turns_env, '[guards]\nrun = ["turns.no-nested-agents"]\n')
    fake.post(leg.PATH_CONTEXT, {"event": "ready", "source": "clear", "session_id": "s-2"})
    assert [e["id"] for e in fake.tables.get(timeout=2)] == ["turns.no-nested-agents",
                                                             "turns.own-pane-keys"]
    record = seen.read_record()
    assert {k: record[k] for k in seen.FACTS} == {
        "removal": False, "no_nested_agents": True, "ask_step": False}


def test_an_empty_table_records_all_three_false(endpoint):
    from moxi_turns.guards import seen

    fake = endpoint("[guards]\nown_pane_keys_allowed = true\n")
    assert fake.first["guards"] == []
    record = seen.read_record()
    assert {k: record[k] for k in seen.FACTS} == dict.fromkeys(seen.FACTS, False)


def test_with_no_setting_the_table_holds_own_pane_keys_and_it_judges(endpoint, monkeypatch):
    from moxi_turns.guards import own_pane, seen

    socket = "/tmp/tmux-1000/default"

    class Panes(own_pane.PaneView):
        def tmux_pane(self, socket_kind, socket_, target, env):
            return {"%5": (socket, "%5"), "%6": (socket, "%6")}.get(target)

    monkeypatch.setenv("TMUX", f"{socket},4242,0")
    monkeypatch.setenv("TMUX_PANE", "%5")
    monkeypatch.setattr(own_pane, "PaneView", Panes)
    fake = endpoint("")
    (entry,) = fake.first["guards"]
    assert entry["id"] == own_pane.GUARD_ID and entry["judge"] is True
    assert entry["calls"] == ["Bash", "Monitor", "PowerShell"]
    assert entry["match"] == {"command": guards.OWN_PANE_KEYS_MATCH}
    assert (entry["match_flags"], entry["on_error"], entry["who"]) == ("i", "allow", "any")
    # It stands for none of the record's three facts.
    record = seen.read_record()
    assert {k: record[k] for k in seen.FACTS} == dict.fromkeys(seen.FACTS, False)

    refused = fake.post(leg.PATH_GUARD, {
        "call": {"tool": "Bash", "tool_use_id": "tu-1",
                 "input": {"command": "tmux send-keys -t %5 /relaunch Enter"}},
        "guards": [own_pane.GUARD_ID]})
    assert refused["deny"].startswith("Refused before it ran (turns own-pane-keys guard): ")
    assert "this session's own pane (%5)" in refused["deny"]
    ran = fake.post(leg.PATH_GUARD, {
        "call": {"tool": "Bash", "input": {"command": "tmux send-keys -t %6 hello Enter"}},
        "guards": [own_pane.GUARD_ID]})
    assert "deny" not in ran and ran["broken"] == []
