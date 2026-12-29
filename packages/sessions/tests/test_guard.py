"""The transcript-read guard: sessions' guard for turns, its judge per tool and harness,
the `moxi sessions` escape and its setting, its switch and install question, and the
doctor's `guard` row. Calls are turns' own `ToolCall`; turns' guard loader reads the
installed entry points."""

from __future__ import annotations

import importlib
import logging
import os
import shlex
from pathlib import Path

import pytest
from moxi_dev.testing import toml_string
from conftest import write_config

from moxi import config, modules
from moxi.paths import Layout
from moxi.units import switch_problem
from moxi_sessions import api, doctor, readguard, settings
from moxi_sessions.testing import ClaudeTranscript
from moxi_sessions.testing.claude import START

turns = modules.load("turns").api

SESSION = "0190b000-0000-7000-8000-0000000004c1"


@pytest.fixture(autouse=True)
def fresh():
    readguard.reset()
    yield
    readguard.reset()


@pytest.fixture
def home(tmp_path, monkeypatch) -> Path:
    """A home of the test's own, with each harness's root made under it."""
    home = tmp_path / "own-home"
    for root in (".claude/projects/-work-project", ".codex/sessions/2026/11/07",
                 ".local/share/opencode"):
        (home / root).mkdir(parents=True)
    (home / ".local/share/opencode/opencode.db").write_bytes(b"")
    monkeypatch.setenv("HOME", str(home))
    if os.name == "nt":
        monkeypatch.setenv("USERPROFILE", str(home))
    for name in ("CLAUDE_CONFIG_DIR", "CODEX_HOME", "XDG_DATA_HOME"):
        monkeypatch.delenv(name, raising=False)
    return home


def call(tool, tool_input, *, harness="claude", cwd="/work/project", home=None):
    env = {"HOME": str(home)} if home is not None else {}
    if os.name == "nt" and home is not None:
        env["USERPROFILE"] = str(home)
    return turns.ToolCall(harness=harness, session_id=SESSION, agent_id=None, tool=tool,
                          tool_use_id="toolu_1", input=tool_input, cwd=cwd, env=env)


def refused(tool, tool_input, home, **kw) -> bool:
    answer = readguard.judge(call(tool, tool_input, home=home, **kw))
    if answer is None:
        return False
    assert isinstance(answer, turns.Deny)
    assert "moxi sessions read <session>" in answer.reason
    return True


def transcript(home: Path) -> str:
    return str(home / ".claude/projects/-work-project" / f"{SESSION}.jsonl")


def word(path) -> str:
    """A path as a shell command names it: with `/`, which Git Bash on Windows reads as
    it stands (a bare `\\` there escapes the next character)."""
    return Path(path).as_posix()


def loader():
    """turns' guard loader, which turns' own endpoint runs."""
    return importlib.import_module("moxi_turns.guards")


def write_turns_config(text: str) -> None:
    path = Layout("turns").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


# --- the declaration --------------------------------------------------------------------

def test_the_guard_is_declared_as_turns_reads_it():
    from moxi_sessions.guards import GUARDS

    (g,) = GUARDS
    assert isinstance(g, turns.Guard)
    assert (g.name, g.who, g.judge, g.switch, g.on_error) == (
        "transcript-read", "any", "moxi_sessions.readguard:judge",
        "guard.transcript_read", "allow")
    assert g.calls == {"antigravity": ("read_file", "run_command"),
                       "claude": ("Read", "Grep", "Glob", "Bash"), "codex": ("Bash",),
                       "copilot": ("Bash", "Glob", "Grep", "Read"),
                       "grok": ("Glob", "Grep", "Read", "Shell", "grep", "grep_files",
                                "hashline_grep", "hashline_read", "list_dir", "monitor",
                                "read_file", "run_terminal_command"),
                       "muse": ("bash", "bash_input", "monitor", "powershell",
                                "powershell_input", "read_file", "search"),
                       "pi": ("read", "grep", "find", "ls", "bash", "powershell")}
    assert g.problems() == []
    assert readguard.CALLS["pi"] == g.calls["pi"]
    assert set(readguard.SHELLS) <= set(readguard.CALLS)
    for harness, shells in readguard.SHELLS.items():
        assert set(shells) <= set(readguard.CALLS[harness]), harness


def test_a_row_turns_guard_table_does_not_list_is_left_out(monkeypatch):
    from moxi_sessions import guards

    monkeypatch.setattr(loader(), "HARNESSES",
                        tuple(h for h in loader().HARNESSES if h != "pi"))
    try:
        importlib.reload(guards)
        (g,) = guards.GUARDS
        assert "pi" not in g.calls
        assert g.calls == {h: tools for h, tools in readguard.CALLS.items() if h != "pi"}
        assert g.problems() == []
        assert "pi" in readguard.CALLS
    finally:
        monkeypatch.undo()
        importlib.reload(guards)
    (g,) = guards.GUARDS
    assert g.calls["pi"] == readguard.CALLS["pi"] and g.problems() == []


def test_the_entry_point_loads_through_turns_loader_and_is_off_by_default(own_config):
    got = loader().load(on=[])
    assert readguard.GUARD_ID in {f.id for f in got.off}
    assert got.get(readguard.GUARD_ID) is None
    assert not [p for p in got.problems if p.id in (readguard.GUARD_ID, "sessions")]


def test_the_switch_turns_it_on_in_turns_loader_and_the_judge_is_ours(own_config):
    write_config(own_config, "[guard]\ntranscript_read = true\n")
    found = loader().load(on=[]).get(readguard.GUARD_ID)
    assert found is not None and found.by == ("switch",)
    assert loader().judge_of(found.found) is readguard.judge


def test_naming_it_on_turns_list_turns_it_on(own_config):
    found = loader().load(on=[readguard.GUARD_ID]).get(readguard.GUARD_ID)
    assert found is not None and found.by == ("list",)


# --- the judge, per tool and harness ----------------------------------------------------

def test_claude_read_under_a_root_is_refused_and_elsewhere_runs(home):
    assert refused("Read", {"file_path": transcript(home)}, home)
    assert refused("Read", {"file_path": "~/.claude/projects/-work-project/x.jsonl"}, home)
    assert not refused("Read", {"file_path": "/work/project/README.md"}, home)
    assert not refused("Read", {"file_path": str(home / ".claude/projects-old/x")}, home)
    assert not refused("Read", {"file_path": str(home / ".claude/settings.json")}, home)


def test_claude_grep_by_its_path_or_the_work_dir(home):
    root = str(home / ".claude/projects")
    assert refused("Grep", {"pattern": "error", "path": root}, home)
    assert refused("Grep", {"pattern": "error"}, home, cwd=root + "/-work-project")
    assert not refused("Grep", {"pattern": "error"}, home)
    assert not refused("Grep", {"pattern": str(home / ".claude/projects"), "path": "/work"},
                       home)


def test_claude_glob_by_its_pattern_joined_to_its_path(home):
    root = str(home / ".claude/projects")
    assert refused("Glob", {"pattern": root + "/**/*.jsonl"}, home)
    assert refused("Glob", {"pattern": "**/*.jsonl", "path": root}, home)
    assert refused("Glob", {"pattern": "*.jsonl"}, home, cwd=root)
    assert not refused("Glob", {"pattern": "**/*.py"}, home)
    # Cut at the first wildcard: a pattern whose fixed part stops above the root runs.
    assert not refused("Glob", {"pattern": str(home / ".claude") + "/*/x.jsonl"}, home)


def test_claude_bash_words_naming_a_root_path_are_refused(home):
    t = word(transcript(home))
    for command in (f"cat {t}", f"tail -n 5 '{t}'", f"wc -l < {t}",
                    "grep -r error ~/.claude/projects", "ls $HOME/.claude/projects",
                    "jq . ${HOME}/.claude/projects/-work-project/a.jsonl",
                    f"python3 tool.py --file={t}", f"echo hi && head {t}",
                    f"x=$(cat {t})", f"ls `dirname {t}`",
                    "ls ~/.claude/projects/*/*.jsonl"):
        assert refused("Bash", {"command": command}, home), command
    for command in ("ls ~/.claude", "cat /work/project/notes.md", "git status",
                    "echo projects", "grep -r .claude/projects src"):
        assert not refused("Bash", {"command": command}, home), command


def test_a_substitution_in_double_quotes_is_read_as_commands(home):
    t = word(transcript(home))
    for command in (f'echo "$(cat {t})"', f'x="$(cat {t})"'):
        assert refused("Bash", {"command": command}, home), command


def test_text_after_a_substitution_that_starts_a_path_is_judged(home):
    t = word(transcript(home))
    for command in (f"cat $(x){t}", "ls `x`~/.claude/projects", "ls $(x)$HOME/.claude/projects",
                    f"python3 tool.py --file=$(x){t}"):
        assert refused("Bash", {"command": command}, home), command
    assert not refused("Bash", {"command": "cat $(x)/work/project/notes.md"}, home)


def test_text_between_two_substitutions_that_starts_a_path_is_judged(home):
    t = word(transcript(home))
    for command in (f"cat $(true){t}$(true)", f"cat x$(true){t}$(true)y",
                    f"cat $(a)$(b){t}", f"y=$(a){t}$(b)"):
        assert refused("Bash", {"command": command}, home), command
    for command in ("cat $(x)/work/project/notes.md$(y)", "cat $(x)notes$(y)/work"):
        assert not refused("Bash", {"command": command}, home), command


def test_each_word_bash_splits_a_default_into_is_judged(home):
    t = word(transcript(home))
    for command in (f"cat ${{x:- {t} }}", f"cat ${{x:- {t} }}cmd", f"cat ${{x:-{t}}}",
                    f"cat ${{y:+ a {t} }}", f"cat < ${{x:- {t} }}",
                    f"cat ${{x:- a ${{y:- {t} }} }}", f"cat ${{x:- ${{y:-{t}}}}}"):
        assert refused("Bash", {"command": command}, home), command
    for command in (f'cat "${{x:- {t} }}"', f"X=${{x:- {t} }} true"):
        assert not refused("Bash", {"command": command}, home), command


def test_a_quote_inside_a_value_s_double_quotes_ends_no_command(home):
    t = word(transcript(home))
    for command in (f"echo ${{x:-\"it's\"}}; cat {t}", f'echo ${{HOME:-"}}"}}; cat {t}'):
        assert refused("Bash", {"command": command}, home), command


def test_codex_shell_calls_under_its_root_are_refused(home):
    rollout = word(home / ".codex/sessions/2026/11/07/rollout.jsonl")
    assert refused("Bash", {"command": f"cat {rollout}"}, home, harness="codex")
    assert refused("Bash", {"command": ["bash", "-lc", f"cat {rollout}"]}, home,
                   harness="codex")
    assert refused("Bash", {"command": f"sqlite3 {word(home)}/.local/share/opencode/opencode.db"},
                   home, harness="codex")
    assert not refused("Bash", {"command": "cat README.md"}, home, harness="codex")


def pi_refusal(tool, tool_input, home, **kw) -> str | None:
    answer = readguard.judge(call(tool, tool_input, home=home, harness="pi", **kw))
    if answer is None:
        return None
    assert isinstance(answer, turns.Deny)
    return answer.reason


def test_pis_read_under_any_root_is_refused_and_elsewhere_runs(home):
    rollout = str(home / ".codex/sessions/2026/11/07/rollout.jsonl")
    database = str(home / ".local/share/opencode/opencode.db")
    reason = pi_refusal("read", {"path": transcript(home)}, home)
    assert reason is not None and "this read names" in reason
    assert "moxi sessions read <session>`" in reason and "--harness" not in reason
    reason = pi_refusal("read", {"path": rollout}, home)
    assert reason is not None
    assert "moxi sessions read <session> --harness codex" in reason
    reason = pi_refusal("read", {"path": database}, home)
    assert reason is not None
    assert "moxi sessions read <session> --harness opencode" in reason
    assert pi_refusal("read", {"path": "~/.claude/projects/-work-project/x.jsonl"},
                      home) is not None
    assert pi_refusal("read", {"path": "/work/project/README.md"}, home) is None
    assert pi_refusal("read", {"path": str(home / ".claude/settings.json")}, home) is None
    assert pi_refusal("read", {}, home) is None


@pytest.mark.parametrize("tool", ["grep", "find", "ls"])
def test_pis_grep_find_and_ls_are_judged_by_path_or_work_dir(home, tool):
    project = str(home / ".claude/projects/-work-project")
    tool_input = {"pattern": "x"} if tool != "ls" else {}
    assert pi_refusal(tool, {**tool_input, "path": project}, home) is not None
    assert pi_refusal(tool, {**tool_input, "path": str(home / ".codex/sessions")},
                      home) is not None
    assert pi_refusal(tool, tool_input, home, cwd=project) is not None
    assert pi_refusal(tool, {**tool_input, "path": "/work/project"}, home) is None
    assert pi_refusal(tool, tool_input, home) is None  # the working directory, elsewhere
    # A path above a root passes: only the path is judged, never a pattern.
    assert pi_refusal(tool, {**tool_input, "path": str(home)}, home) is None


@pytest.mark.parametrize("tool", ["read", "grep", "find", "ls"])
def test_pis_path_tools_read_a_path_as_pi_does(home, tool):
    named = Path(transcript(home))
    if tool != "read":
        named = named.parent
    tilde = "~/" + named.relative_to(home).as_posix()
    for given in ("@" + str(named), "@" + tilde, named.as_uri(), "@" + named.as_uri()):
        assert pi_refusal(tool, {"path": given}, home) is not None, given
    # A URL with a host: on Windows a share, no file under the root. Elsewhere Node
    # refuses it, so the core's reader can't place it and the call is refused; sessions'
    # own reader read it as naming no path, and the call ran.
    elsewhere = pi_refusal(tool, {"path": "file://elsewhere" + named.as_uri()[7:]}, home)
    if os.name == "nt":
        assert elsewhere is None
    else:
        assert elsewhere is not None and "can't place" in elsewhere
    # Node reads a fullwidth `localhost` host as `localhost`, so this names the file.
    assert pi_refusal(tool, {"path": "file://\uff4cocalhost" + named.as_uri()[7:]},
                      home) is not None
    assert pi_refusal(tool, {"path": "@/work/project/README.md"}, home) is None
    assert pi_refusal(tool, {"path": "@@" + str(named)}, home) is None  # only one @ goes
    if tool != "read":  # a bare `@` is the working directory
        assert pi_refusal(tool, {"path": "@"}, home, cwd=str(named)) is not None
        assert pi_refusal(tool, {"path": "@"}, home) is None


@pytest.mark.parametrize("tool", ["read", "grep", "find", "ls"])
def test_a_pi_path_the_core_reader_can_t_place_is_refused(home, tool):
    # Node refuses each of these URLs, so Pi opens nothing there; the guard can't tell
    # where the call points and refuses it rather than let it run.
    for given in ("file:///w/%zz", "file:///w/a%2Fb", "@file:///w/%ff"):
        reason = pi_refusal(tool, {"path": given}, home)
        assert reason is not None, given
        assert "can't place" in reason and repr(given) in reason, reason
        assert "moxi sessions read <session>" in reason
    # A shell word is the shell's to read, not Pi's reader's: it names no transcript.
    assert pi_refusal("bash", {"command": "cat 'file:///w/%zz'"}, home) is None


@pytest.mark.parametrize("tool", ["read", "grep", "find", "ls"])
def test_pis_path_tools_read_odd_spaces_as_plain_ones(tmp_path, tool):
    root = tmp_path / "Some One" / ".claude" / "projects"
    for space in (" ", " ", " ", "　"):
        given = str(root / "-p" / "a.jsonl").replace(" ", space)
        got = readguard.decide(turns.ToolCall(harness="pi", session_id=SESSION,
                                              agent_id=None, tool=tool,
                                              tool_use_id="toolu_1", input={"path": given},
                                              cwd=str(tmp_path), env={}),
                               roots=[("claude", str(root))], archives=(), cowork_roots=())
        assert got is not None, repr(space)


def test_a_pi_find_is_judged_by_its_path_alone(home):
    assert pi_refusal("find", {"pattern": ".claude/projects/**/*.jsonl",
                               "path": str(home)}, home) is None


def test_pis_bash_and_powershell_commands_are_judged(home):
    t = word(transcript(home))
    reason = pi_refusal("bash", {"command": f"cat {t}"}, home)
    assert reason is not None and "moxi sessions read <session>" in reason
    assert pi_refusal("bash", {"command": f"bash -lc 'cat {t}'"}, home) is not None
    assert pi_refusal("bash", {"command": f"moxi sessions find {t}"}, home) is None
    assert pi_refusal("bash", {"command": "cat README.md"}, home) is None
    reason = pi_refusal("powershell", {"command": f"Get-Content {t}"}, home)
    assert reason is not None and "moxi sessions read <session>" in reason
    rollout = word(home / ".codex/sessions/2026/11/07/rollout.jsonl")
    reason = pi_refusal("powershell", {"command": f"Get-Content '{rollout}'"}, home)
    assert reason is not None and "--harness codex" in reason
    assert pi_refusal("powershell", {"command": f"moxi sessions find {t}"}, home) is None
    assert pi_refusal("powershell", {"command": "Get-Content README.md"}, home) is None


def test_each_harness_s_tools_are_its_own(home):
    t = transcript(home)
    for tool, tool_input in (("Read", {"file_path": t}), ("Grep", {"path": t}),
                             ("Glob", {"pattern": t}), ("Bash", {"command": f"cat {word(t)}"})):
        assert pi_refusal(tool, tool_input, home) is None, tool
    for tool, tool_input in (("read", {"path": t}), ("grep", {"path": t}),
                             ("find", {"path": t}), ("ls", {"path": t}),
                             ("bash", {"command": f"cat {word(t)}"}),
                             ("powershell", {"command": f"Get-Content {word(t)}"})):
        assert not refused(tool, tool_input, home), tool
        assert not refused(tool, tool_input, home, harness="codex"), tool
    assert pi_refusal("codemode", {"code": f"read({{path: '{word(t)}'}})"}, home) is None


def harness_refusal(harness, tool, tool_input, home, **kw) -> str | None:
    answer = readguard.judge(call(tool, tool_input, home=home, harness=harness, **kw))
    if answer is None:
        return None
    assert isinstance(answer, turns.Deny)
    return answer.reason


def test_copilots_read_grep_glob_and_bash_are_judged_by_copilots_inputs(home):
    t = transcript(home)
    transcript_dir = str(Path(t).parent)
    for tool, tool_input in (("Read", {"path": t}), ("Grep", {"pattern": "x", "path": transcript_dir}),
                             ("Glob", {"pattern": f"{word(transcript_dir)}/*.jsonl"}),
                             ("Bash", {"command": f"cat {word(t)}"})):
        reason = harness_refusal("copilot", tool, tool_input, home)
        assert reason is not None and "moxi sessions read <session>" in reason, tool
    assert harness_refusal("copilot", "Grep", {"pattern": "x"}, home, cwd=transcript_dir) is not None
    assert harness_refusal("copilot", "Read", {"path": "README.md"}, home) is None
    assert harness_refusal("copilot", "Bash", {"command": f"moxi sessions find {word(t)}"},
                           home) is None
    assert harness_refusal("copilot", "Bash", {"command": "cat README.md"}, home) is None
    assert harness_refusal("copilot", "view", {"path": t}, home) is None


def test_copilots_bash_is_read_as_powershell_too_on_windows(windows_rules):
    # sh drops an unquoted backslash and PowerShell keeps it, so only PowerShell's reading
    # of this command names the path.
    path = f"~\\.claude\\projects\\-p\\{SESSION}.jsonl"
    assert win_refused("Bash", {"command": f"Get-Content {path}"}, harness="copilot")
    assert not win_refused("Bash", {"command": f"Get-Content {path}"})
    quoted = {"command": f"cat '{WIN_ROOT}\\-p\\{SESSION}.jsonl'"}
    assert win_refused("Bash", quoted, harness="copilot") and win_refused("Bash", quoted)


def test_muses_read_file_and_search_are_judged_by_their_paths(home):
    t = transcript(home)
    transcript_dir = str(Path(t).parent)
    for tool, tool_input in (("read_file", {"path": t}),
                             ("search", {"pattern": "x", "paths": [transcript_dir]}),
                             ("search", {"pattern": "x", "paths": ["src", transcript_dir]}),
                             ("search", {"pattern": "x", "path": transcript_dir})):
        reason = harness_refusal("muse", tool, tool_input, home)
        assert reason is not None and "moxi sessions read <session>" in reason, tool_input
    assert harness_refusal("muse", "search", {"pattern": "x"}, home, cwd=transcript_dir) is not None
    assert harness_refusal("muse", "search", {"pattern": "x", "paths": ["src"]}, home,
                           cwd=transcript_dir) is not None
    assert harness_refusal("muse", "search", {"pattern": "x"}, home) is None
    assert harness_refusal("muse", "read_file", {"path": "README.md"}, home) is None
    assert harness_refusal("muse", "read_file", {"file_path": t}, home) is None


def test_muses_shell_tools_are_judged_where_their_workdir_says(home):
    t = word(transcript(home))
    transcript_dir = word(Path(transcript(home)).parent)
    for tool in ("bash", "bash_input", "monitor"):
        reason = harness_refusal("muse", tool, {"command": f"cat {t}"}, home)
        assert reason is not None and "moxi sessions read <session>" in reason, tool
        assert harness_refusal("muse", tool, {"command": "cat README.md"}, home) is None
        assert harness_refusal("muse", tool, {"command": f"moxi sessions find {t}"},
                               home) is None
    relative = {"command": f"cat ./{SESSION}.jsonl", "workdir": transcript_dir}
    assert harness_refusal("muse", "bash", relative, home) is not None
    assert harness_refusal("muse", "bash", {"command": f"cat ./{SESSION}.jsonl"},
                           home) is None
    for tool in ("powershell", "powershell_input"):
        reason = harness_refusal("muse", tool, {"command": f"Get-Content '{t}'"}, home)
        assert reason is not None and "moxi sessions read <session>" in reason, tool
    for tool in ("Read", "Bash", "read"):
        assert harness_refusal("muse", tool, {"file_path": t, "path": t,
                                              "command": f"cat {t}"}, home) is None, tool


def test_a_shell_c_script_is_judged_as_commands_of_its_own(home):
    t = word(transcript(home))
    assert refused("Bash", {"command": f"bash -lc 'cat {t}'"}, home)
    assert not refused("Bash", {"command": f"bash -lc 'moxi sessions find {t}'"}, home)


def test_a_path_cut_at_a_substitution_is_judged_by_the_text_before_it(home):
    assert refused("Bash", {"command": "cat ~/.claude/projects/$(ls)/x.jsonl"}, home)


def test_every_script_handed_to_a_shell_is_judged_in_its_own_dialect(home):
    t = word(transcript(home))
    for command in (f"bash <<< 'cat {t}'", f"echo 'cat {t}' | sh",
                    f"bash <<'EOF'\ncat {t}\nEOF", f"cat <<'EOF' | bash\ncat {t}\nEOF",
                    f"pwsh -Command 'Get-Content {t}'", f"powershell.exe -c 'gc {t}'",
                    f'cmd /c "type {t}"', f"x=$(bash -c 'cat {t}')",
                    f"mksh -c 'cat {t}'", f"ash -c 'cat {t}'",
                    f"bash -co pipefail 'cat {t}'", f"bash --login -c 'cat {t}'"):
        assert refused("Bash", {"command": command}, home), command
    assert refused("Bash", {"command": ["pwsh", "-Command", f"Get-Content {t}"]}, home,
                   harness="codex")
    for command in (f"echo 'moxi sessions find {t}' | bash",
                    f"pwsh -c 'moxi sessions find {t}'",
                    f"cat <<'EOF'\ncat {t}\nEOF"):
        assert not refused("Bash", {"command": command}, home), command


def test_a_script_past_the_depth_is_judged_by_its_words(home):
    t = word(transcript(home))
    deep = f"cat {t}"
    depth = importlib.import_module("moxi_turns.guards.paths").SCRIPT_DEPTH
    for _ in range(depth):
        deep = f"bash -c {shlex.quote(deep)}"
    assert refused("Bash", {"command": deep}, home)
    past = t
    for _ in range(depth + 1):
        past = f"bash -c {shlex.quote(past)}"
    assert refused("Bash", {"command": past}, home)


def test_a_tool_it_does_not_cover_runs(home):
    assert not refused("Write", {"file_path": transcript(home), "content": ""}, home)
    assert not refused("Read", {"file_path": transcript(home)}, home, harness="codex")
    assert not refused("Read", {"file_path": transcript(home)}, home, harness="opencode")


@pytest.mark.usefixtures("needs_symlinks")
def test_a_link_into_a_root_is_refused_by_its_real_path(home, tmp_path):
    link = tmp_path / "elsewhere"
    link.symlink_to(home / ".claude/projects")
    assert refused("Read", {"file_path": str(link / "-work-project/a.jsonl")}, home)


def test_the_refusal_names_the_path_its_root_and_the_reader(home):
    answer = readguard.judge(call("Read", {"file_path": transcript(home)}, home=home))
    assert transcript(home) in answer.reason
    assert str(home / ".claude/projects") in answer.reason
    assert "moxi sessions read <session>" in answer.reason


def test_a_cut_lists_roots_are_guarded_beside_the_live_roots(home, own_config, tmp_path,
                                                              monkeypatch):
    """A cut list's folder no root of the seat's config names any more is still a root
    the guard refuses reads under, and the live roots stay covered."""
    old = tmp_path / "an-earlier-claude-home"
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(old))
    t = ClaudeTranscript(old / "projects", session_id=SESSION)
    t.user("one")
    t.assistant("two")
    kept = t.write()
    listed = tmp_path / "snap" / "cut-list.jsonl"
    api.make_cut_list(START + 10, listed)
    monkeypatch.delenv("CLAUDE_CONFIG_DIR")
    assert not refused("Read", {"file_path": str(kept)}, home)

    write_config(own_config, f"cut_list = {toml_string(str(listed))}\n")
    readguard.reset()
    assert refused("Read", {"file_path": str(kept)}, home)
    assert refused("Bash", {"command": f"cat {word(kept)}"}, home)
    assert refused("Grep", {"pattern": "one", "path": str(old / "projects")}, home)
    assert refused("Read", {"file_path": transcript(home)}, home)
    assert refused("Bash", {"command": f"cat {word(kept)}"}, home, harness="codex")


# --- Windows' paths, read by Windows' rules on every system -----------------------------

WIN_HOME = "C:\\Users\\Some One"
WIN_ROOT = WIN_HOME + "\\.claude\\projects"


@pytest.fixture
def windows_rules(monkeypatch):
    """The guard reading paths as it does on Windows."""
    monkeypatch.setattr(readguard, "_WINDOWS", True)
    monkeypatch.setattr(readguard, "_SEP", "\\")
    monkeypatch.setattr(readguard, "_SEPS", "/\\")
    monkeypatch.setattr(readguard, "own_moxi", lambda: "C:\\venv\\Scripts\\moxi")


def win_refused(tool, tool_input, *, env=None, cwd="C:\\work\\project", archives=(),
                harness="claude"):
    env = {"USERPROFILE": WIN_HOME} if env is None else env
    got = readguard.decide(turns.ToolCall(harness=harness, session_id=SESSION,
                                          agent_id=None, tool=tool, tool_use_id="toolu_1",
                                          input=tool_input, cwd=cwd, env=env),
                           roots=[("claude", WIN_ROOT)], archives=archives)
    return got is not None


def test_windows_paths_under_a_root_are_refused_in_either_spelling_and_any_case(
        windows_rules):
    for path in (WIN_ROOT + "\\-p\\a.jsonl", "C:/Users/Some One/.claude/projects/-p/a.jsonl",
                 "c:\\users\\SOME ONE\\.Claude\\Projects", "~/.claude/projects/-p",
                 "~\\.claude\\projects", "C:\\Users\\Some One\\x\\..\\.claude\\projects"):
        assert win_refused("Read", {"file_path": path}), path
    for path in ("C:\\Users\\Some One\\.claude\\projects-old\\a",
                 "D:\\Users\\Some One\\.claude\\projects\\a",
                 "\\Users\\Some One\\.claude\\projects\\a", "relative\\a"):
        assert not win_refused("Read", {"file_path": path}), path
    assert win_refused("Grep", {"pattern": "x"}, cwd=WIN_ROOT + "\\-p")
    assert win_refused("Glob", {"pattern": "**\\*.jsonl", "path": WIN_ROOT})
    assert not win_refused("Glob", {"pattern": "C:\\Users\\Some One\\*\\x.jsonl"})


@pytest.mark.parametrize("tool", ["read", "grep", "find", "ls"])
def test_pis_file_url_is_read_as_nodes_url_parser_reads_it(home, tool):
    named = Path(transcript(home))
    if tool != "read":
        named = named.parent
    rest = named.relative_to(home).as_posix()
    # The parser drops a tab, LF or CR and reads a backslash as a separator before it
    # takes `..` away: each of these names the transcript.
    for given in (f"{home.as_uri()}/x/.\t./{rest}", f"{home.as_uri()}/x/.\n./{rest}",
                  f"{home.as_uri()}/x/.\r./{rest}", f"{home.as_uri()}/x/..\\{rest}",
                  f"{home.as_uri()}/x/.%2e/{rest}", f"{named.as_uri()}\t"):
        assert pi_refusal(tool, {"path": given}, home) is not None, given


@pytest.fixture
def pi_windows(windows_rules):
    """The guard reading paths as it does on Windows; the core's reader, told the guard's
    rule, finds Pi's home as Pi finds it there (`USERPROFILE`)."""


@pytest.mark.parametrize("tool", ["read", "grep", "find", "ls"])
def test_pis_path_tools_read_shell_drive_paths_as_pi_does_on_windows(pi_windows, tool):
    tail = "/Users/Some One/.claude/projects/-p" + ("/a.jsonl" if tool == "read" else "")
    for given in ("/c" + tail, "/C" + tail, "/mnt/c" + tail, "/cygdrive/c" + tail,
                  "@/c" + tail, "file:///C:" + tail.replace(" ", "%20"),
                  "@file:///c:" + tail, "@~\\" + tail[len("/Users/Some One/"):]):
        assert win_refused(tool, {"path": given}, harness="pi"), given
    for given in ("/d" + tail, "//c" + tail, "/c" + tail.replace("/", "\\"),
                  "file://server/C:" + tail):
        assert not win_refused(tool, {"path": given}, harness="pi"), given
    # A URL with no drive and no host: Node refuses it on Windows, so the core's reader
    # can't place it and the call is refused (sessions' own reader read it as naming no
    # path, and the call ran).
    assert win_refused(tool, {"path": "file://" + tail}, harness="pi")


def test_windows_shell_words_are_read_as_git_bash_reads_them(windows_rules):
    for command in ("cat 'C:\\Users\\Some One\\.claude\\projects\\-p\\a.jsonl'",
                    'cat "C:\\Users\\Some One\\.claude\\projects\\-p\\a.jsonl"',
                    "cat C:/Users/Some\\ One/.claude/projects/-p/a.jsonl",
                    "ls ~/.claude/projects", "ls $HOME/.claude/projects",
                    "cat .claude\\\\projects\\\\-p",
                    "jq . --file=C:/Users/Some\\ One/.claude/projects",
                    "'C:\\Program Files\\Git\\bin\\BASH.EXE' -c 'cat ~/.claude/projects/x'",
                    "C:/venv/Scripts/moxi.exe usage C:/Users/Some\\ One/.claude/projects"):
        assert win_refused("Bash", {"command": command}, cwd=WIN_HOME), command
    for command in ("C:/venv/Scripts/moxi.exe sessions read ~/.claude/projects",
                    "c:\\\\VENV\\\\scripts\\\\moxi sessions find ~/.claude/projects",
                    # A bare backslash escapes, so bash reads `C:UsersSome`.
                    "cat C:\\Users\\Some One\\.claude\\projects\\a"):
        assert not win_refused("Bash", {"command": command}, cwd=WIN_HOME), command


def test_windows_home_is_home_else_the_profile(windows_rules):
    tilde = {"file_path": "~/.claude/projects/a"}
    assert win_refused("Read", tilde, env={"HOME": WIN_HOME})
    assert not win_refused("Read", tilde, env={"HOME": "C:\\elsewhere", "USERPROFILE": WIN_HOME})
    assert not win_refused("Read", tilde, env={"PATH": "x"})


@pytest.mark.parametrize("tool", ["read", "grep", "find", "ls"])
def test_a_pi_path_tools_tilde_is_the_profile_on_windows_even_with_home_apart(pi_windows,
                                                                              tool):
    apart = dict(HOME="C:\\elsewhere", USERPROFILE=WIN_HOME)
    for given in ("~\\.claude\\projects\\-p\\a.jsonl", "~/.claude/projects/-p/a.jsonl",
                  "@~/.claude/projects/-p/a.jsonl"):
        assert win_refused(tool, {"path": given}, harness="pi", env=apart), given
    # HOME alone is not where Pi looks on Windows.
    assert not win_refused(tool, {"path": "~/.claude/projects/-p/a.jsonl"}, harness="pi",
                           env=dict(HOME=WIN_HOME, USERPROFILE="C:\\elsewhere"))


@pytest.mark.parametrize("tool", ["read", "grep", "find", "ls"])
def test_a_pi_tilde_with_no_home_pi_finds_is_refused_on_windows(pi_windows, monkeypatch,
                                                                tool):
    monkeypatch.setattr("moxi.paths._WINDOWS", False)  # no profile folder to fall back on
    # Pi reads `~` as USERPROFILE on Windows, never HOME: with none, the core's reader
    # can't place the path and the call is refused.
    assert win_refused(tool, {"path": "~\\.claude\\projects\\-p\\a.jsonl"}, harness="pi",
                       env=dict(HOME=WIN_HOME))
    # A leading `$HOME` or `${HOME}` is taken as Pi's home too, so with none it is
    # refused the same way.
    for given in ("$HOME\\.claude\\projects\\-p\\a.jsonl", "${HOME}/.claude/projects/-p",
                  "$HOME"):
        reason = readguard.decide(turns.ToolCall(
            harness="pi", session_id=SESSION, agent_id=None, tool=tool,
            tool_use_id="toolu_1", input={"path": given}, cwd="C:\\work\\project",
            env=dict(HOME=WIN_HOME)), roots=[("claude", WIN_ROOT)], archives=())
        assert reason is not None, given
        assert "can't place" in reason and repr(given) in reason, reason
    assert not win_refused(tool, {"path": "C:\\work\\a.py"}, harness="pi",
                           env=dict(HOME=WIN_HOME))
    # `$HOMEX` is no home: a relative path, joined to the working directory.
    assert not win_refused(tool, {"path": "$HOMEX\\a.py"}, harness="pi",
                           env=dict(HOME=WIN_HOME))


@pytest.mark.skipif(os.name == "nt", reason="Pi's home on Windows is the profile folder")
@pytest.mark.parametrize("tool", ["read", "grep", "find", "ls"])
def test_a_pi_home_path_is_refused_when_pi_home_is_relative(tool):
    for given in ("$HOME/x", "${HOME}/x"):
        reason = readguard.decide(turns.ToolCall(
            harness="pi", session_id=SESSION, agent_id=None, tool=tool,
            tool_use_id="toolu_1", input={"path": given}, cwd="/work/project",
            env=dict(HOME="relative")), roots=[("claude", "/home/you/.claude/projects")],
            archives=())
        assert reason is not None, given
        assert "can't place" in reason and repr(given) in reason, reason


def test_a_claude_read_and_a_pi_shell_word_still_follow_home_on_windows(pi_windows):
    apart = dict(HOME="C:\\elsewhere", USERPROFILE=WIN_HOME)
    tilde = "~/.claude/projects/-p/a.jsonl"
    assert not win_refused("Read", {"file_path": tilde}, env=apart)
    assert not win_refused("bash", {"command": f"cat {tilde}"}, harness="pi", env=apart)
    home_is_profile = dict(HOME=WIN_HOME, USERPROFILE="C:\\elsewhere")
    assert win_refused("Read", {"file_path": tilde}, env=home_is_profile)
    assert win_refused("bash", {"command": f"cat {tilde}"}, harness="pi",
                       env=home_is_profile)


@pytest.mark.skipif(os.name == "nt", reason="Pi's home on Windows is the profile folder")
def test_a_pi_path_tools_tilde_follows_home_on_posix(home):
    elsewhere = home.parent / "elsewhere"
    tilde = "~/.claude/projects/-work-project/" + f"{SESSION}.jsonl"
    roots = [("claude", str(home / ".claude/projects"))]

    def decided(env):
        return readguard.decide(turns.ToolCall(
            harness="pi", session_id=SESSION, agent_id=None, tool="read", tool_use_id="t1",
            input={"path": tilde}, cwd="/work/project", env=env), roots=roots, archives=())

    got = decided(dict(HOME=str(home), USERPROFILE=str(elsewhere)))
    assert got is not None and transcript(home) in got
    assert decided(dict(HOME=str(elsewhere), USERPROFILE=str(home))) is None


def test_a_windows_archive_dir_is_compared_as_written_without_regard_to_case(
        windows_rules):
    kept = [("claude", "D:\\Arch\\claude-1")]
    assert win_refused("Read", {"file_path": "d:/arch/CLAUDE-1/-p/a.jsonl"}, archives=kept)
    assert not win_refused("Read", {"file_path": "D:\\Arch\\claude-10\\a"}, archives=kept)
    assert not win_refused("Read", {"file_path": "D:\\Arch\\x"},
                           archives=[("claude", "relative\\claude-1")])


# --- the escape -------------------------------------------------------------------------

def test_moxi_sessions_passes_whatever_paths_it_names(home):
    t = word(transcript(home))
    for command in (f"moxi sessions find {t}",
                    f"MOXI_HOME=/x moxi sessions read {SESSION} --root {t}",
                    f"{word(readguard.own_moxi())} sessions read {SESSION} {t}"):
        assert not refused("Bash", {"command": command}, home), command


def test_the_escapes_are_sessions_alone_by_default(home, own_config):
    assert readguard.escapes() == readguard.ESCAPES == frozenset({"sessions"})
    assert refused("Bash", {"command": f"moxi notes add --from {word(transcript(home))}"}, home)


def test_a_verb_added_to_the_escapes_setting_passes(home, own_config):
    t = word(transcript(home))
    write_config(own_config,
                 '[guard]\ntranscript_read_escapes = ["sessions", "notes"]\n')
    assert readguard.escapes() == frozenset({"sessions", "notes"})
    assert not refused("Bash", {"command": f"moxi notes add --from {t}"}, home)
    assert not refused("Bash", {"command": f"moxi sessions find {t}"}, home)
    assert refused("Bash", {"command": f"moxi usage {t}"}, home)


def test_the_escapes_setting_can_take_sessions_off(home, own_config):
    write_config(own_config, "[guard]\ntranscript_read_escapes = []\n")
    assert refused("Bash", {"command": f"moxi sessions find {word(transcript(home))}"}, home)


def test_the_command_after_the_escape_is_judged_on_its_own(home):
    t = word(transcript(home))
    for command in (f"moxi sessions root; cat {t}", f"moxi sessions root && cat {t}",
                    f"moxi sessions read {SESSION} | tee {t}",
                    f"moxi sessions root\ncat {t}",
                    f"moxi sessions find `cat {t}`", f"moxi sessions find $(cat {t})"):
        assert refused("Bash", {"command": command}, home), command


def test_another_moxi_or_another_verb_is_no_escape(home):
    t = word(transcript(home))
    for command in (f"/opt/other/bin/moxi sessions read {t}", f"moxi usage {t}",
                    f"echo moxi sessions {t}"):
        assert refused("Bash", {"command": command}, home), command


# --- the roots --------------------------------------------------------------------------

def test_a_root_moved_by_config_is_guarded(home, own_config, tmp_path):
    moved = tmp_path / "moved-projects"
    (moved / "-p").mkdir(parents=True)
    write_config(own_config, f'[claude]\nprojects = {toml_string(moved)}\n')
    assert refused("Read", {"file_path": str(moved / "-p/a.jsonl")}, home)
    assert refused("Bash", {"command": f"cat {word(moved)}/-p/a.jsonl"}, home)
    assert ("claude", str(moved)) in readguard.transcript_roots({"HOME": str(home)})


def test_the_roots_follow_the_launch_env(home, tmp_path):
    other = tmp_path / "claude-config"
    env = {"HOME": str(home), "CLAUDE_CONFIG_DIR": str(other)}
    path = str(other / "projects/-p/a.jsonl")
    got = readguard.judge(turns.ToolCall(harness="claude", session_id=SESSION,
                                         agent_id=None, tool="Read",
                                         input={"file_path": path}, cwd="/work", env=env))
    assert isinstance(got, turns.Deny)


# --- faults raise -----------------------------------------------------------------------

def test_a_config_that_cannot_be_read_makes_the_judge_raise(home, own_config, caplog):
    write_config(own_config, "[claude]\nunknown = 1\n")
    with caplog.at_level(logging.WARNING, logger="moxi.sessions"):
        with pytest.raises(config.ConfigError, match="claude.unknown"):
            readguard.judge(call("Read", {"file_path": transcript(home)}, home=home))
    assert "could not check a call" in caplog.text


def test_any_judge_fault_makes_the_judge_raise(home, monkeypatch, caplog):
    monkeypatch.setattr(readguard, "decide", lambda *a, **k: 1 / 0)
    with caplog.at_level(logging.WARNING, logger="moxi.sessions"):
        with pytest.raises(ZeroDivisionError):
            readguard.judge(call("Read", {"file_path": transcript(home)}, home=home))
    assert "could not check a call" in caplog.text


def test_a_fault_is_logged_once_per_kind(home, monkeypatch, caplog):
    monkeypatch.setattr(readguard, "decide", lambda *a, **k: 1 / 0)
    with caplog.at_level(logging.WARNING, logger="moxi.sessions"):
        for _ in range(3):
            with pytest.raises(ZeroDivisionError):
                readguard.judge(call("Read", {"file_path": transcript(home)}, home=home))
    assert len(caplog.records) == 1


def test_a_turns_it_cannot_reach_for_the_refusal_makes_the_judge_raise(home, monkeypatch,
                                                                       caplog):
    def gone(interface=None):
        raise LookupError("turns is missing")

    monkeypatch.setattr(readguard, "_turns", gone)
    with caplog.at_level(logging.WARNING, logger="moxi.sessions"):
        with pytest.raises(LookupError, match="turns is missing"):
            readguard.judge(call("Read", {"file_path": transcript(home)}, home=home))
    assert "could not reach turns for its refusal" in caplog.text


def test_a_list_of_accounts_that_cannot_be_read_makes_the_judge_raise(home, monkeypatch):
    from moxi import accounts

    def unread(env=None, *, settings=None):
        raise config.ConfigError("config.toml", "accounts", "entry 1 is not a table",
                                 "write each as an [[accounts]] table")

    monkeypatch.setattr(accounts, "configured", unread)
    with pytest.raises(config.ConfigError, match="accounts"):
        readguard.judge(call("Read", {"file_path": transcript(home)}, home=home))


def test_a_call_that_is_not_the_guards_stays_none_on_every_harness(home, monkeypatch):
    monkeypatch.setattr(readguard, "transcript_roots",
                        lambda *a: pytest.fail("a call not the guard's was judged"))
    for harness, tools in readguard.CALLS.items():
        assert readguard.judge(call("WebFetch", {"url": "x"}, harness=harness,
                                    home=home)) is None
        for tool in tools:
            got = turns.ToolCall(harness=harness, session_id=SESSION, agent_id=None,
                                 tool=tool, input=None, cwd="/work", env={"HOME": str(home)})
            assert readguard.judge(got) is None


def test_through_turns_runner_a_raising_judge_lets_the_call_run_with_one_line(home,
                                                                              monkeypatch):
    run = importlib.import_module("moxi_turns.guards.run")

    monkeypatch.setattr(readguard, "decide", lambda *a, **k: 1 / 0)
    runner = run.GuardRunner("claude", settings=lambda: (["sessions.transcript-read"], 3000),
                             record=lambda *a: None, clear=lambda *a: None)
    try:
        runner.reload()
        got = runner.ask(call("Read", {"file_path": transcript(home)}, home=home),
                         ["sessions.transcript-read"])
    finally:
        runner.close()
    assert got.deny is None
    assert got.broken == (run.break_line("sessions.transcript-read",
                                         "it raised ZeroDivisionError: division by zero"),)


def test_input_it_cannot_read_runs(home):
    assert not refused("Read", {"file_path": 7}, home)
    assert not refused("Bash", {"command": None}, home)
    assert not refused("Bash", {"command": "cat .claude/projects/x"}, home, cwd=None)


# --- the switch and the install question ------------------------------------------------

def test_the_switch_passes_the_cores_check_and_is_the_install_question():
    assert switch_problem(settings.schema(), "guard.transcript_read") is None
    found = modules.load("sessions")
    assert found.ok, found.reason
    text = found.questions["guard.transcript_read"]
    assert text.startswith("the transcript-read guard (") and "\n" not in text


def test_the_switch_is_off_until_someone_turns_it_on(own_config):
    now = settings.current()
    assert now["guard.transcript_read"] is False
    assert now.source("guard.transcript_read") == config.DEFAULT
    assert settings.schema().keys["guard.transcript_read"].default is False


# --- the doctor -------------------------------------------------------------------------

def test_the_doctor_row_is_off_by_default(home, own_config):
    row = doctor.guard_row()
    assert (row.module, row.name, row.state) == ("sessions", "guard", "off")
    assert "moxi config set sessions guard.transcript_read true" in row.detail
    rows = list(doctor.rows())
    assert rows[-3] == row
    assert [r.name for r in rows[-2:]] == ["cut list", "cloud"]


def test_the_doctor_row_is_ok_when_on_and_turns_enforces_it(home, own_config):
    write_config(own_config, "[guard]\ntranscript_read = true\n")
    row = doctor.guard_row()
    assert row.state == "ok", row.detail
    assert "guard.transcript_read" in row.detail
    assert str(home / ".claude/projects") in row.detail


def test_the_doctor_row_is_ok_when_turns_list_alone_turns_it_on(home, own_config):
    write_turns_config('[guards]\nrun = ["sessions.transcript-read"]\n')
    row = doctor.guard_row()
    assert row.state == "ok", row.detail
    assert "turns' guards.run" in row.detail


def test_the_doctor_row_warns_when_turns_offers_no_shell_interface(home, own_config,
                                                                  monkeypatch):
    write_config(own_config, "[guard]\ntranscript_read = true\n")
    real = modules.load

    def older(name, *, interface=None):
        found = real(name, interface=interface)
        if name == "turns" and interface is None:
            found = found._replace(interfaces=frozenset(
                n for n in found.interfaces if n != readguard.SHELL_INTERFACE))
        return found

    monkeypatch.setattr(modules, "load", older)
    row = doctor.guard_row()
    assert row.state == "warn", row.detail
    assert "shell commands aren't judged until turns is updated" in row.detail
    assert (row.problem, row.fix_words, row.fix_command) == (
        "The transcript-read guard does not judge shell commands, because the installed "
        "turns is too old",
        "Install turns again to bring it up to date", "moxi install turns")
    assert row.fix == "Install turns again to bring it up to date. Run: moxi install turns"


def test_the_doctor_row_warns_when_on_and_turns_is_absent(home, own_config, monkeypatch):
    write_config(own_config, "[guard]\ntranscript_read = true\n")
    real = modules.available
    monkeypatch.setattr(modules, "available",
                        lambda name, *a, **k: False if name == "turns" else real(name, *a, **k))
    command = "moxi install sessions --with turns"
    assert doctor.GUARD_FIX == command
    monkeypatch.setattr(doctor, "GUARD_FIX", "display text")
    row = doctor.guard_row()
    assert row.state == "warn"
    assert "nothing enforces it" in row.detail
    assert (row.problem, row.fix_words, row.fix_command) == (
        "The transcript-read guard is on, but turns is not installed, so nothing "
        "enforces it",
        "Install turns, the module that enforces the guard", command)


def test_the_doctor_row_warns_when_the_switch_cannot_be_read(home, own_config):
    write_config(own_config, "[guard]\ntranscript_read = \"maybe\"\n")
    row = doctor.guard_row()
    assert row.state == "warn" and "cannot be read" in row.detail
    assert (row.problem, row.fix_words, row.fix_command) == (
        "Sessions' settings cannot be read, so Moxi cannot tell whether the "
        "transcript-read guard is on",
        "Show sessions' settings to see what is wrong with their file, then correct it",
        "moxi config sessions")


def test_the_doctor_row_warns_while_the_cut_list_cannot_be_loaded(home, own_config,
                                                                  tmp_path):
    listed = tmp_path / "snap" / "cut-list.jsonl"
    api.make_cut_list(START + 10, listed)
    write_config(own_config, f"cut_list = {toml_string(str(listed))}\n"
                             "[guard]\ntranscript_read = true\n")
    readguard.reset()
    assert doctor.guard_row().state == "ok"

    listed.write_text("not a cut list\n", encoding="utf-8")
    readguard.reset()
    row = doctor.guard_row()
    assert row.state == "warn", row.detail
    assert f"cut list {listed} (cut_list) can't be loaded" in row.detail
    assert "refuses every call that names a path until it can" in row.detail
    assert (row.problem, row.fix_words, row.fix_command) == (
        "The transcript-read guard refuses every read that names a path while the cut "
        "list cannot be loaded",
        "Show sessions' settings to see the cut_list setting, then make the file it "
        "names a readable cut list or name another", "moxi config sessions")
    assert refused("Read", {"file_path": transcript(home)}, home)


# --- the roots a call reaches (named_under) ---------------------------------------------

@pytest.fixture
def spots(tmp_path) -> dict[str, Path]:
    """A protected folder two levels down, its parent, and a folder beside it."""
    top = tmp_path / "spots"
    for name in ("parent/kept", "beside"):
        (top / name).mkdir(parents=True)
    return {"parent": top / "parent", "kept": top / "parent" / "kept",
            "beside": top / "beside"}


def reach_call(tool, tool_input, *, cwd, harness="claude", home=None):
    return call(tool, tool_input, harness=harness, cwd=str(cwd), home=home)


def test_named_under_is_the_apis_and_takes_reach_by_keyword():
    import inspect

    from moxi_sessions import api

    assert api.named_under is readguard.named_under
    parameters = inspect.signature(api.named_under).parameters
    assert list(parameters) == ["call", "roots", "reach", "escapes", "exceptions",
                                "strict"]
    assert parameters["reach"].kind is inspect.Parameter.KEYWORD_ONLY
    assert parameters["reach"].default is False
    assert parameters["escapes"].kind is inspect.Parameter.KEYWORD_ONLY
    assert tuple(parameters["escapes"].default) == ()
    assert parameters["exceptions"].kind is inspect.Parameter.KEYWORD_ONLY
    assert parameters["exceptions"].default is None
    assert parameters["strict"].kind is inspect.Parameter.KEYWORD_ONLY
    assert parameters["strict"].default is False


def test_a_path_at_or_under_a_root_names_it_with_reach_or_without(spots):
    roots = [str(spots["beside"]), str(spots["kept"])]
    read = reach_call("Read", {"file_path": str(spots["kept"] / "a.md")}, cwd=spots["beside"])
    assert readguard.named_under(read, roots) == (str(spots["kept"]),)
    assert readguard.named_under(read, roots, reach=True) == (str(spots["kept"]),)
    grep = reach_call("Grep", {"pattern": "x", "path": str(spots["kept"])},
                      cwd=spots["beside"])
    assert readguard.named_under(grep, roots) == (str(spots["kept"]),)


def test_a_search_above_a_root_reaches_it_only_with_reach(spots):
    roots = [str(spots["kept"])]
    for tool, tool_input in (
            ("Grep", {"pattern": "x", "path": str(spots["parent"])}),
            ("Glob", {"pattern": "**/*.md", "path": str(spots["parent"])}),
            ("Bash", {"command": f"grep -r x {word(spots['parent'])}"})):
        searched = reach_call(tool, tool_input, cwd=spots["beside"])
        assert readguard.named_under(searched, roots) == (), tool
        assert readguard.named_under(searched, roots, reach=True) == (str(spots["kept"]),), tool


def test_copilot_and_muse_calls_reach_roots_as_the_guard_reads_them(spots):
    roots = [str(spots["kept"])]
    for harness, tool, tool_input in (
            ("copilot", "Read", {"path": str(spots["kept"] / "a.md")}),
            ("muse", "read_file", {"path": str(spots["kept"] / "a.md")})):
        read = reach_call(tool, tool_input, cwd=spots["beside"], harness=harness)
        assert readguard.named_under(read, roots) == (str(spots["kept"]),), harness
        assert readguard.named_under(read, roots, strict=True) == (str(spots["kept"]),), \
            harness
    for harness, tool in (("copilot", "Bash"), ("muse", "bash"), ("muse", "monitor")):
        at_parent = reach_call(tool, {"command": "ls"}, cwd=spots["parent"], harness=harness)
        assert readguard.named_under(at_parent, roots) == (), tool
        assert readguard.named_under(at_parent, roots, reach=True) == (str(spots["kept"]),)
    searched = reach_call("search", {"pattern": "x", "paths": [str(spots["parent"])]},
                          cwd=spots["beside"], harness="muse")
    assert readguard.named_under(searched, roots) == ()
    assert readguard.named_under(searched, roots, reach=True) == (str(spots["kept"]),)


def test_a_read_of_a_path_above_a_root_reaches_nothing(spots):
    read = reach_call("Read", {"file_path": str(spots["parent"])}, cwd=spots["beside"])
    assert readguard.named_under(read, [str(spots["kept"])], reach=True) == ()


def test_with_reach_a_shell_command_and_a_pathless_grep_search_where_they_run(spots):
    roots = [str(spots["kept"])]
    for tool, tool_input in (("Bash", {"command": "ls"}), ("Grep", {"pattern": "x"})):
        at_parent = reach_call(tool, tool_input, cwd=spots["parent"])
        assert readguard.named_under(at_parent, roots) == (), tool
        assert readguard.named_under(at_parent, roots, reach=True) == (str(spots["kept"]),)
        beside = reach_call(tool, tool_input, cwd=spots["beside"])
        assert readguard.named_under(beside, roots, reach=True) == (), tool


def test_write_calls_name_their_file(spots):
    roots = [str(spots["kept"])]
    target = str(spots["kept"] / "x.md")
    for harness, tool, tool_input in (
            ("claude", "Write", {"file_path": target, "content": "x"}),
            ("claude", "Edit", {"file_path": target, "old_string": "a", "new_string": "b"}),
            ("claude", "MultiEdit", {"file_path": target,
                                     "edits": [{"old_string": "a", "new_string": "b"}]}),
            ("claude", "NotebookEdit", {"notebook_path": target, "new_source": "x"}),
            ("opencode", "write", {"filePath": target, "content": "x"}),
            ("pi", "write", {"path": target, "content": "x"}),
            ("pi", "edit", {"path": target, "edits": [{"oldText": "a", "newText": "b"}]})):
        written = reach_call(tool, tool_input, harness=harness, cwd=spots["beside"])
        assert readguard.named_under(written, roots) == (str(spots["kept"]),), tool
    # The transcript-read guard itself still judges no write call.
    assert readguard.decide(reach_call("Write", {"file_path": target},
                                       cwd=spots["beside"]),
                            roots=[("claude", str(spots["kept"]))], archives=(),
                            cowork_roots=()) is None


def test_a_codex_patch_reaches_the_root_of_each_file_it_adds_updates_deletes_or_moves(
        spots):
    roots = [str(spots["kept"])]

    def patched(*sections):
        text = "\n".join(("*** Begin Patch", *sections, "*** End Patch"))
        return reach_call("apply_patch", {"command": text}, harness="codex",
                          cwd=spots["parent"])

    for sections in (("*** Add File: kept/new.md", "+one"),
                     ("*** Update File: kept/old.md", "@@", "-a", "+b"),
                     ("*** Delete File: kept/gone.md",),
                     ("*** Update File: ../beside/a.md", "*** Move to: kept/a.md", "+x"),
                     ("*** Update File: kept/b.md", "*** Move to: ../beside/b.md", "+x")):
        assert readguard.named_under(patched(*sections), roots) == (str(spots["kept"]),), \
            sections
    assert readguard.named_under(patched("*** Add File: ../beside/n.md", "+1"), roots) == ()


def test_on_macos_a_path_in_another_case_reaches_the_root(spots, monkeypatch):
    # macOS's default volume is case-insensitive, so either spelling names one file.
    monkeypatch.setattr(readguard, "_MACOS", True, raising=False)
    roots = [str(spots["kept"])]
    other_case = str(spots["parent"] / "KePt" / "a.md")
    for tool, tool_input in (("Write", {"file_path": other_case, "content": "x"}),
                             ("Read", {"file_path": other_case})):
        spelled = reach_call(tool, tool_input, cwd=spots["beside"])
        assert readguard.named_under(spelled, roots) == (str(spots["kept"]),), tool
    above = reach_call("Grep", {"pattern": "x", "path": str(spots["parent"]).upper()},
                       cwd=spots["beside"])
    assert readguard.named_under(above, roots, reach=True) == (str(spots["kept"]),)


def test_named_under_passes_only_the_escapes_its_caller_names(spots, own_config):
    roots = [str(spots["kept"])]
    write_config(own_config,
                 '[guard]\ntranscript_read_escapes = ["sessions", "memory"]\n')

    def shell(command):
        return reach_call("Bash", {"command": command}, cwd=spots["beside"])

    search = shell(f"moxi memory search x {word(spots['kept'])}")
    find = shell(f"moxi sessions find x {word(spots['kept'])}")
    # The transcript-read guard's own setting is not read.
    assert readguard.named_under(search, roots) == (str(spots["kept"]),)
    assert readguard.named_under(find, roots) == (str(spots["kept"]),)
    assert readguard.named_under(find, roots, escapes=["sessions"]) == ()
    assert readguard.named_under(search, roots, escapes=["sessions"]) == (str(spots["kept"]),)
    assert readguard.named_under(search, roots, escapes=["memory"]) == ()


def test_a_root_is_reached_through_its_real_path(spots, tmp_path):
    link = tmp_path / "link-to-parent"
    try:
        link.symlink_to(spots["parent"], target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"this account can't make a symbolic link here: {exc}")
    read = reach_call("Read", {"file_path": str(link / "kept" / "a.md")}, cwd=spots["beside"])
    assert readguard.named_under(read, [str(spots["kept"])]) == (str(spots["kept"]),)


def test_named_under_reads_no_call_it_does_not_know_and_lets_a_named_escape_through(
        spots):
    roots = [str(spots["kept"])]
    assert readguard.named_under(reach_call("WebFetch", {"url": "x"}, cwd=spots["kept"]),
                                 roots, reach=True) == ()
    assert readguard.named_under(reach_call("Read", {"file_path": str(spots["kept"])},
                                            harness="opencode", cwd=spots["beside"]),
                                 roots) == ()
    escape = reach_call("Bash", {"command": f"moxi sessions find x {word(spots['kept'])}"},
                        cwd=spots["beside"])
    assert readguard.named_under(escape, roots, escapes=["sessions"]) == ()
    chained = reach_call("Bash", {"command": f"moxi sessions root; cat "
                                             f"{word(spots['kept'] / 'a.md')}"},
                         cwd=spots["beside"])
    assert readguard.named_under(chained, roots, escapes=["sessions"]) == (
        str(spots["kept"]),)


def test_a_path_under_one_of_its_roots_exceptions_does_not_reach_that_root(spots):
    open_dir = spots["kept"] / "open"
    open_dir.mkdir()
    kept = str(spots["kept"])
    roots, exceptions = [kept], {kept: [str(open_dir)]}

    def under(tool, tool_input, *, reach=False, cwd=spots["beside"]):
        return readguard.named_under(reach_call(tool, tool_input, cwd=cwd), roots,
                                     reach=reach, exceptions=exceptions)

    excepted, other = word(open_dir / "a.md"), word(spots["kept"] / "b.md")
    assert under("Read", {"file_path": str(open_dir / "a.md")}) == ()
    assert under("Read", {"file_path": str(spots["kept"] / "b.md")}) == (kept,)
    assert under("Write", {"file_path": str(open_dir / "x.md"), "content": "x"}) == ()
    assert under("Edit", {"file_path": str(spots["kept"] / "x.md"), "old_string": "a",
                          "new_string": "b"}) == (kept,)
    assert under("Grep", {"pattern": "x", "path": str(open_dir)}, reach=True) == ()
    # A search below a folder holding the root reaches the rest of it too.
    for at in (spots["kept"], spots["parent"]):
        assert under("Grep", {"pattern": "x", "path": str(at)}, reach=True) == (kept,), at
    assert under("Bash", {"command": f"cat {excepted} {other}"}, reach=True) == (kept,)
    assert under("Bash", {"command": f"cat {excepted}"}, reach=True) == ()
    assert under("Bash", {"command": "ls"}, reach=True, cwd=open_dir) == ()
    # Without the mapping, or for another root, an exception means nothing.
    read = reach_call("Read", {"file_path": str(open_dir / "a.md")}, cwd=spots["beside"])
    assert readguard.named_under(read, roots) == (kept,)
    assert readguard.named_under(read, roots, exceptions={str(spots["beside"]): [
        str(open_dir)]}) == (kept,)


def test_a_path_reaches_its_root_through_a_real_form_under_no_exception(spots, tmp_path):
    open_dir = spots["kept"] / "open"
    open_dir.mkdir()
    (spots["kept"] / "b.md").write_text("x", encoding="utf-8")
    link_in = open_dir / "to-b.md"
    link_open = tmp_path / "link-to-open"
    try:
        link_in.symlink_to(spots["kept"] / "b.md")
        link_open.symlink_to(open_dir, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"this account can't make a symbolic link here: {exc}")
    kept = str(spots["kept"])

    def read(path, exception):
        return readguard.named_under(
            reach_call("Read", {"file_path": str(path)}, cwd=spots["beside"]), [kept],
            exceptions={kept: [str(exception)]})

    # Written under the exception, real outside it: the real form reaches the root.
    assert read(link_in, open_dir) == (kept,)
    # An exception named through a link excepts its real folder too.
    assert read(open_dir / "a.md", link_open) == ()


def test_on_windows_an_exception_holds_in_either_spelling_and_any_case(windows_rules):
    data = "C:\\Users\\Some One\\data"
    roots, exceptions = [data], {data: [data + "\\snap\\notes"]}
    shell_open, shell_other = ('"C:/Users/Some One/data/snap/notes/a.md"',
                               '"C:/Users/Some One/data/index.db"')

    def under(tool, tool_input, *, reach=False):
        got = turns.ToolCall(harness="claude", session_id=SESSION, agent_id=None, tool=tool,
                             tool_use_id="toolu_1", input=tool_input,
                             cwd="C:\\work\\project", env={"USERPROFILE": WIN_HOME})
        return readguard.named_under(got, roots, reach=reach, exceptions=exceptions)

    for path in ("C:\\Users\\Some One\\data\\snap\\notes\\a.md",
                 "c:/users/SOME ONE/Data/Snap/Notes/a.md", "~/data/snap/notes/a.md"):
        assert under("Read", {"file_path": path}) == (), path
    for path in ("C:\\Users\\Some One\\data\\index.db", "c:/users/some one/DATA/x",
                 "C:\\Users\\Some One\\data\\snap\\notes-old\\a.md"):
        assert under("Read", {"file_path": path}) == (data,), path
    assert under("Write", {"file_path": "C:/Users/Some One/data/snap/notes/x.md",
                           "content": "x"}) == ()
    assert under("Bash", {"command": f"cat {shell_open} {shell_other}"}) == (data,)
    assert under("Bash", {"command": f"cat {shell_open}"}, reach=True) == ()
    assert under("Grep", {"pattern": "x", "path": "C:/Users/Some One/data/snap"},
                 reach=True) == (data,)


def test_on_macos_an_exception_holds_in_any_case(spots, monkeypatch):
    monkeypatch.setattr(readguard, "_MACOS", True, raising=False)
    (spots["kept"] / "open").mkdir()
    kept = str(spots["kept"])

    def under(command, *, reach=False):
        return readguard.named_under(
            reach_call("Bash", {"command": command}, cwd=spots["beside"]), [kept],
            reach=reach, exceptions={kept: [str(spots["kept"] / "open")]})

    excepted = word(spots["parent"] / "KEPT" / "Open" / "a.md")
    other = word(spots["parent"] / "Kept" / "b.md")
    assert under(f"cat {excepted}", reach=True) == ()
    assert under(f"cat {excepted} {other}") == (kept,)


def test_a_pi_path_its_reader_cant_place_raises(spots):
    for tool in ("read", "write"):
        unplaced = reach_call(tool, {"path": "file:///w/%zz", "content": "x"}, harness="pi",
                              cwd=spots["beside"])
        with pytest.raises(ValueError, match="can't place"):
            readguard.named_under(unplaced, [str(spots["kept"])])
