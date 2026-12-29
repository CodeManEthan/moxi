"""The own-pane-keys guard: the forms it reads, the pane each reaches by a table of panes
and by a real tmux server, and that it is on with no setting and off by its one setting."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

import moxi_turns.guards as guards
from conftest import write_config
from moxi_turns.guards import Deny, Found, ToolCall, compile_match, judge_of, regex_problem
from moxi_turns.guards import own_pane
from moxi_turns.guards.own_pane import (
    LOOKUP_FAILED,
    RUNTIME_TARGET,
    KeysAction,
    PaneLookupError,
    PaneView,
    classify,
    decide,
)

GUARD = {g.name: g for g in guards.GUARDS}[own_pane.NAME]
FILTER = compile_match(GUARD)["command"]
SOCKET = "/tmp/tmux-1000/default"
#: A session in tmux pane %5 on `SOCKET`, and in WezTerm pane 7.
TMUX_ENV = {"TMUX": f"{SOCKET},4242,0", "TMUX_PANE": "%5", "PATH": os.defpath}
WEZTERM_ENV = {"WEZTERM_PANE": "7", "PATH": os.defpath}


class Panes(PaneView):
    """A table of tmux targets: `{(socket kind, socket, target): (socket path, pane)}`. A
    value that is an exception is raised. Every lookup is kept in `asked`."""

    def __init__(self, table=None):
        self.table = dict(table or {})
        self.asked = []

    def tmux_pane(self, socket_kind, socket, target, env):
        self.asked.append((socket_kind, socket, target))
        found = self.table.get((socket_kind, socket, target))
        if isinstance(found, Exception):
            raise found
        return found


def call(command, env=None, *, harness="claude", tool="Bash"):
    return ToolCall(harness, "s-1", None, tool, "t-1", {"command": command},
                    os.getcwd(), None, TMUX_ENV if env is None else env)


def own(*targets):
    """A table in which each of `targets` resolves to the session's own pane."""
    return Panes({("", "", target): (SOCKET, "%5") for target in targets})


# -- the declaration ---------------------------------------------------------------------

def test_the_guard_is_declared_with_a_sessions_function_and_no_switch():
    assert GUARD.calls == {"claude": ("Bash", "Monitor", "PowerShell"),
                           "pi": ("bash", "powershell")}
    # On with no setting, it names no harness where a shell guard that is on changes
    # what a launch may do: Codex's plain-shell check, OpenCode's need of its plugin.
    assert not GUARD.patterns("codex") and not GUARD.patterns("opencode")
    assert not GUARD.patterns("acp")
    assert (GUARD.who, GUARD.match, GUARD.match_flags) == (
        "any", {"command": guards.OWN_PANE_KEYS_MATCH}, "i")
    assert regex_problem(guards.OWN_PANE_KEYS_MATCH) is None
    assert (GUARD.judge, GUARD.sessions, GUARD.switch) == (
        "moxi_turns.guards.own_pane:judge", "moxi_turns.guards.own_pane:runs", None)
    assert GUARD.problems() == [] and GUARD.cloud_carried is False
    assert GUARD.doc and "\n" not in GUARD.doc
    assert guards.SETTING_KEYS[own_pane.NAME] == (own_pane.ALLOWED_KEY,)
    assert callable(judge_of(Found(own_pane.GUARD_ID, GUARD, "module", module="turns")))


# -- on with no setting, off by the one setting ------------------------------------------

def test_it_is_on_with_no_setting_and_off_by_its_one_setting(turns_env):
    env = dict(os.environ)
    assert own_pane.runs(env) is True
    loaded = guards.load(env=env)
    assert [(o.id, o.by) for o in loaded.on] == [(own_pane.GUARD_ID, ("sessions",))]
    assert not [p for p in loaded.problems if p.id.startswith("turns")]

    write_config(turns_env, "[guards]\nown_pane_keys_allowed = false\n")
    assert own_pane.runs(env) is True

    write_config(turns_env, "[guards]\nown_pane_keys_allowed = true\n")
    assert own_pane.runs(env) is False
    loaded = guards.load(env=env)
    assert own_pane.GUARD_ID in {f.id for f in loaded.off}
    assert own_pane.GUARD_ID not in {o.id for o in loaded.on}
    assert not [p for p in loaded.problems if p.id.startswith("turns")]


def test_the_setting_is_a_bool_that_ships_false():
    from moxi_turns import config

    key = config.schema().keys[own_pane.ALLOWED_KEY]
    assert (key.type, key.default, key.env) == ("bool", False, None)


def test_a_config_that_does_not_read_leaves_it_on(turns_env):
    write_config(turns_env, "[guards]\nown_pane_keys_allowed = 3\n")
    assert own_pane.runs(dict(os.environ)) is True


def test_the_other_guards_switches_do_not_move_it(turns_env):
    write_config(turns_env, "[guards]\nremoval = true\n[kill_guard]\nenabled = true\n")
    on = {o.id: o.by for o in guards.load(env=dict(os.environ)).on}
    assert on[own_pane.GUARD_ID] == ("sessions",)


# -- the forms ---------------------------------------------------------------------------

@pytest.mark.parametrize(("command", "expected"), [
    ("tmux send-keys -t %5 hello Enter", KeysAction("tmux", "send-keys", "%5")),
    ("tmux send -t %5 hello", KeysAction("tmux", "send-keys", "%5")),
    ("tmux send-k -t%5 hello", KeysAction("tmux", "send-keys", "%5")),
    ("tmux send-keys -lt %5 hello", KeysAction("tmux", "send-keys", "%5")),
    ("tmux send-keys -N 3 -t main:1.0 Up", KeysAction("tmux", "send-keys", "main:1.0")),
    ("tmux send-keys hello Enter", KeysAction("tmux", "send-keys")),
    ("tmux send-keys hello -t %9", KeysAction("tmux", "send-keys")),
    ("tmux paste-buffer -t %5", KeysAction("tmux", "paste-buffer", "%5")),
    ("tmux pasteb -p -b note -t %5", KeysAction("tmux", "paste-buffer", "%5")),
    ("tmux paste -d", KeysAction("tmux", "paste-buffer")),
    ("TMUX_TMPDIR=/x /usr/bin/tmux send-keys -t %5 y",
     KeysAction("tmux", "send-keys", "%5")),
    ("tmux -L work send-keys -t %5 y", KeysAction("tmux", "send-keys", "%5", "-L", "work")),
    ("tmux -2u -S /run/t.sock -f /dev/null send-keys -t %5 y",
     KeysAction("tmux", "send-keys", "%5", "-S", "/run/t.sock")),
    ("tmux -S/run/t.sock send-keys y", KeysAction("tmux", "send-keys", "", "-S", "/run/t.sock")),
    ("tmux set-buffer hi \\; paste-buffer -t %5", KeysAction("tmux", "paste-buffer", "%5")),
    ("tmux select-pane -t %5\\; send-keys y", KeysAction("tmux", "send-keys")),
    ("tmux select-pane -t %5 ';' send-keys y", KeysAction("tmux", "send-keys")),
    ("bash -c 'tmux send-keys -t %5 y'", KeysAction("tmux", "send-keys", "%5")),
    ("echo $(tmux send-keys -t %5 y)", KeysAction("tmux", "send-keys", "%5")),
    ("sleep 1 && tmux send-keys -t %5 y | cat", KeysAction("tmux", "send-keys", "%5")),
    ("wezterm cli send-text --pane-id 7 --no-paste hi",
     KeysAction("wezterm", "send-text", "7")),
    ("wezterm cli send-text --no-paste --pane-id=7 hi",
     KeysAction("wezterm", "send-text", "7")),
    ("wezterm cli send-text hi", KeysAction("wezterm", "send-text")),
    ("echo hi | wezterm.exe cli --no-auto-start send-text", KeysAction("wezterm", "send-text")),
    ("wezterm --config-file w.lua cli --class moxi send-text --pane-id 7 hi",
     KeysAction("wezterm", "send-text", "7")),
])
def test_each_form_is_read_with_its_target(command, expected):
    assert classify(command) == (expected,)
    assert FILTER.search(command)


@pytest.mark.parametrize("command", [
    "tmux send-keys -t \"$PANE\" y",
    "tmux send-keys -t $(tmux display -p '#{pane_id}') y",
    "tmux send-keys -t${TMUX_PANE} y",
    "tmux -S \"$SOCK\" send-keys -t %5 y",
    "tmux paste-buffer -t `cat pane`",
    "wezterm cli send-text --pane-id $WEZTERM_PANE hi",
    "wezterm cli send-text --pane-id=$(cat pane) hi",
])
def test_a_target_fed_at_run_time_is_marked(command):
    (action,) = classify(command)
    assert action.refusal == RUNTIME_TARGET
    assert FILTER.search(command)


@pytest.mark.parametrize("command", [
    "tmux list-panes -a",
    "tmux send-prefix -t %5",
    "tmux kill-pane -t %5",
    "tmux capture-pane -p -t %5",
    "tmux new-session -d -s send",
    "tmux display-message -p send-keys",
    "tmux set-buffer hello",
    "tmux pipe-pane -t %5",
    "tmux -L send-keys list-panes",
    "echo tmux send-keys -t %5 y",
    "grep -r 'send-keys' docs",
    "wezterm cli list",
    "wezterm cli get-text --pane-id 7",
    "wezterm cli spawn -- send-text",
    "wezterm start send-text",
    "ls",
])
def test_other_commands_are_no_form(command):
    assert classify(command) == ()


def test_powershell_text_is_read_in_its_dialect():
    command = 'wezterm cli send-text --pane-id 7 --no-paste "hi"; tmux send-keys -t %5 y'
    assert classify(command, dialect="powershell") == (
        KeysAction("wezterm", "send-text", "7"), KeysAction("tmux", "send-keys", "%5"))
    (action,) = classify("wezterm cli send-text --pane-id $env:WEZTERM_PANE hi",
                         dialect="powershell")
    assert action.refusal == RUNTIME_TARGET


def test_text_that_is_no_string_reads_as_nothing():
    assert classify(None) == ()
    assert decide(ToolCall("claude", "s-1", None, "Bash", input={"command": 3})) is None
    assert decide(ToolCall("claude", "s-1", None, "Bash")) is None


# -- tmux, by a table of panes -----------------------------------------------------------

@pytest.mark.parametrize("command", [
    "tmux send-keys -t %5 /relaunch Enter",
    "tmux send -t %5 y",
    "tmux send-keys -l -t %5 y",
    "tmux paste-buffer -t %5",
    "tmux pasteb -t %5",
    "tmux set-buffer /relaunch \\; paste-buffer -t %5 \\; send-keys -t %5 Enter",
    "bash -c 'tmux send-keys -t %5 y'",
    "tmux send-keys -t %5 y &",
])
def test_keys_or_text_to_the_sessions_own_pane_are_refused_with_the_reason(command):
    reason = decide(call(command), view=own("%5"))
    assert reason is not None
    assert reason.startswith("Refused before it ran (turns own-pane-keys guard): `tmux ")
    assert "would type into this session's own pane (%5)" in reason
    assert "read as the person's" in reason
    assert FILTER.search(command)


@pytest.mark.parametrize("target", ["", "main", "main:1", "main:1.0", "{last}", "!", "."])
def test_the_target_is_what_tmux_resolves_it_to(target):
    command = f"tmux send-keys -t '{target}' y" if target else "tmux send-keys y"
    view = own(target)
    assert decide(call(command), view=view) is not None
    assert view.asked == [("", "", target)]
    # The same words, resolved to another pane, run.
    other = Panes({("", "", target): (SOCKET, "%6")})
    assert decide(call(command), view=other) is None


@pytest.mark.parametrize("command", [
    "tmux send-keys -t %6 y",
    "tmux paste-buffer -t %6",
    "tmux send-keys -t worker:0.1 'run the tests' Enter",
])
def test_keys_to_another_pane_run(command):
    view = Panes({("", "", "%6"): (SOCKET, "%6"),
                  ("", "", "worker:0.1"): (SOCKET, "%12")})
    assert decide(call(command), view=view) is None
    assert len(view.asked) == 1


def test_the_same_pane_id_on_another_server_is_another_pane():
    view = Panes({("-L", "work", "%5"): ("/tmp/tmux-1000/work", "%5"),
                  ("-S", SOCKET, "%5"): (SOCKET, "%5")})
    assert decide(call("tmux -L work send-keys -t %5 y"), view=view) is None
    reason = decide(call(f"tmux -S {SOCKET} send-keys -t %5 y"), view=view)
    assert reason is not None and "own pane (%5)" in reason


def test_a_socket_named_by_another_path_is_the_same_server(tmp_path):
    real = tmp_path / "default"
    real.write_text("")
    link = tmp_path / "link"
    try:
        link.symlink_to(real)
    except OSError:
        pytest.skip("no symlinks here")
    env = {**TMUX_ENV, "TMUX": f"{link},4242,0"}
    view = Panes({("", "", "%5"): (str(real), "%5")})
    assert decide(call("tmux send-keys -t %5 y", env), view=view) is not None


def test_a_target_tmux_does_not_find_runs():
    view = Panes()
    assert decide(call("tmux send-keys -t %99 y"), view=view) is None
    assert view.asked == [("", "", "%99")]


def test_a_runtime_target_is_refused_and_nothing_is_looked_up():
    view = Panes()
    reason = decide(call('tmux send-keys -t "$PANE" y'), view=view)
    assert reason is not None and RUNTIME_TARGET in reason
    assert reason.startswith("Refused before it ran (turns own-pane-keys guard): ")
    assert view.asked == []


def test_a_lookup_that_does_not_finish_is_refused():
    view = Panes({("", "", "%5"): PaneLookupError("the tmux lookup could not finish")})
    reason = decide(call("tmux send-keys -t %5 y"), view=view)
    assert reason is not None
    assert f"{LOOKUP_FAILED}: the tmux lookup could not finish" in reason


def test_a_session_outside_tmux_has_no_own_tmux_pane():
    view = Panes({("", "", "%5"): (SOCKET, "%5")})
    for env in ({"PATH": os.defpath}, {"TMUX_PANE": "%5", "PATH": os.defpath},
                {"TMUX": f"{SOCKET},1,0", "PATH": os.defpath}, WEZTERM_ENV):
        assert decide(call("tmux send-keys -t %5 y", env), view=view) is None
        assert decide(call('tmux send-keys -t "$PANE" y', env), view=view) is None
    assert view.asked == []


def test_a_command_that_types_nowhere_starts_no_lookup():
    view = Panes()
    for command in ("tmux list-panes -a", "tmux kill-pane -t %5", "wezterm cli list", "ls"):
        assert decide(call(command), view=view) is None
    assert view.asked == []


def test_the_judge_answers_a_deny_or_nothing(monkeypatch):
    monkeypatch.setattr(own_pane, "PaneView", lambda: own("%5"))
    answer = own_pane.judge(call("tmux send-keys -t %5 y"))
    assert isinstance(answer, Deny) and "own pane (%5)" in answer.reason
    assert own_pane.judge(call("tmux list-panes")) is None


@pytest.mark.parametrize(("harness", "tool"), [
    ("claude", "Bash"), ("claude", "Monitor"), ("pi", "bash")])
def test_each_covered_shell_call_is_judged(harness, tool):
    assert tool in GUARD.patterns(harness)
    assert decide(call("tmux send-keys -t %5 y", harness=harness, tool=tool),
                  view=own("%5"), system="linux") is not None


def test_a_subagents_call_is_judged_as_the_main_loops():
    sub = ToolCall("claude", "s-1", "agent-1", "Bash", "t-1",
                   {"command": "tmux send-keys -t %5 y"}, os.getcwd(), None, TMUX_ENV)
    assert decide(sub, view=own("%5")) is not None


# -- WezTerm -----------------------------------------------------------------------------

@pytest.mark.parametrize("command", [
    "wezterm cli send-text --pane-id 7 --no-paste /relaunch",
    "wezterm cli send-text --pane-id=7 hi",
    "wezterm cli send-text --pane-id 07 hi",
    "wezterm cli send-text --no-paste hi",
    "echo hi | wezterm cli send-text",
    "wezterm.exe cli send-text --pane-id 7 hi",
    "'C:\\Program Files\\WezTerm\\wezterm.exe' cli send-text hi",
])
def test_wezterm_text_to_the_sessions_own_pane_is_refused_with_the_reason(command):
    reason = decide(call(command, WEZTERM_ENV))
    assert reason is not None
    assert reason.startswith(
        "Refused before it ran (turns own-pane-keys guard): `wezterm cli send-text` "
        "would type into this session's own pane (7)")
    assert FILTER.search(command)


def test_wezterm_text_to_another_pane_runs():
    assert decide(call("wezterm cli send-text --pane-id 8 --no-paste hi", WEZTERM_ENV)) is None
    assert decide(call("wezterm cli send-text --pane-id=70 hi", WEZTERM_ENV)) is None


def test_a_wezterm_runtime_target_is_refused():
    reason = decide(call("wezterm cli send-text --pane-id $P hi", WEZTERM_ENV))
    assert reason is not None and RUNTIME_TARGET in reason


def test_a_session_outside_wezterm_has_no_own_wezterm_pane():
    for command in ("wezterm cli send-text --pane-id 7 hi", "wezterm cli send-text hi",
                    "wezterm cli send-text --pane-id $P hi"):
        assert decide(call(command, TMUX_ENV), view=Panes()) is None


def test_powershells_wezterm_call_is_refused_on_windows():
    ps = call("wezterm cli send-text --pane-id 7 --no-paste 'hi'", WEZTERM_ENV,
              tool="PowerShell")
    assert decide(ps, system="win32") is not None
    other = call("wezterm cli send-text --pane-id 9 --no-paste 'hi'", WEZTERM_ENV,
                 tool="PowerShell")
    assert decide(other, system="win32") is None


# -- a real tmux server ------------------------------------------------------------------

@pytest.fixture
def tmux_server():
    """A tmux server of the test's own, with one session of two panes: its socket, the
    first pane's id and the second's."""
    if shutil.which("tmux") is None:
        pytest.skip("tmux is not installed")
    root = Path(tempfile.mkdtemp(prefix="mt"))
    socket = root / "s"
    env = {k: v for k, v in os.environ.items() if k not in ("TMUX", "TMUX_PANE")}

    def tmux(*words):
        return subprocess.run(["tmux", "-S", str(socket), "-f", os.devnull, *words],
                              capture_output=True, text=True, timeout=20, env=env)

    try:
        made = tmux("new-session", "-d", "-s", "own", "-x", "80", "-y", "24", "cat")
        if made.returncode:
            pytest.skip(f"tmux starts no server here: {made.stderr.strip()}")
        tmux("split-window", "-d", "-t", "own", "cat")
        panes = tmux("list-panes", "-t", "own", "-F", "#{pane_id}").stdout.split()
        assert len(panes) == 2
        yield socket, panes[0], panes[1], tmux
    finally:
        tmux("kill-server")
        shutil.rmtree(root, ignore_errors=True)


def test_a_real_tmux_resolves_the_target_and_nothing_is_typed(tmux_server):
    socket, first, second, tmux = tmux_server
    env = {**{k: v for k, v in os.environ.items() if k != "TMUX"},
           "TMUX": f"{socket},1,0", "TMUX_PANE": first}
    for command in (f"tmux send-keys -t {first} typed Enter",
                    "tmux send-keys typed Enter",
                    "tmux send-keys -t own typed Enter",
                    "tmux send-keys -t own:0.0 typed Enter",
                    f"tmux -S {socket} paste-buffer -t {first}",
                    f"tmux paste-buffer -t '{first}'"):
        reason = decide(call(command, env))
        assert reason is not None and f"own pane ({first})" in reason, command
    for command in (f"tmux send-keys -t {second} typed Enter",
                    "tmux send-keys -t own:0.1 typed Enter",
                    "tmux send-keys -t '{last}' typed Enter",
                    "tmux send-keys -t '{marked}' typed Enter",
                    "tmux send-keys -t own:9 typed Enter",
                    "tmux send-keys -t nosuch typed Enter",
                    "tmux send-keys -t %999 typed Enter",
                    f"tmux -S {socket}.absent send-keys -t {first} typed Enter",
                    "tmux -L moxi-test-no-such-server send-keys -t %0 typed Enter"):
        assert decide(call(command, env)) is None, command
    # From the second pane's session the first pane is another's, and it is the one tmux
    # sends to by default: the active pane of the session's current window.
    env_second = {**env, "TMUX_PANE": second}
    assert decide(call(f"tmux send-keys -t {first} typed Enter", env_second)) is None
    assert decide(call("tmux send-keys typed Enter", env_second)) is None
    assert decide(call(f"tmux send-keys -t {second} typed Enter", env_second)) is not None
    assert decide(call("tmux send-keys -t own:0.1 typed Enter", env_second)) is not None
    assert decide(call("tmux send-keys -t '{bottom}' typed Enter", env_second)) is not None
    for pane in (first, second):
        assert "typed" not in tmux("capture-pane", "-p", "-t", pane).stdout
