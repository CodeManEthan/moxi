"""The profile-open guard on Muse: its rows, the dialect of each shell tool, the calls of the
main loop and of subagents through turns' ACP host on the repo's fake Muse, text typed into
a running shell, MCP names, and `guard.ready` for a Muse session."""

from __future__ import annotations

import importlib
import json
import os
import shutil
import sys
import tempfile
import types
from dataclasses import replace
from pathlib import Path

import pytest

from moxi_browsers import guard

#: turns' own stand-in for `muse acp`.
FAKE_MUSE = Path(__file__).resolve().parents[2] / "turns" / "tests" / "fake_muse_acp.py"
SHELL_TOOLS = ("bash", "bash_input", "monitor", "powershell", "powershell_input")


def config(g):
    return str(g.places.config_file)


# --- the rows ---------------------------------------------------------------------------------

def test_the_rows_name_muse_s_own_tools():
    assert set(guard.CALLS["muse"]) == {
        *SHELL_TOOLS, "edit_file", "write_file",
        "mcp__*__browser_navigate", "mcp__*__browser_tabs"}
    assert guard.SHELLS["muse"] == SHELL_TOOLS
    assert "muse" in guard.COVERED and set(guard.CALLS) == set(guard.COVERED)


def test_the_shell_tools_are_turns_removal_guard_s_muse_tools():
    turns = importlib.import_module("moxi_turns.guards")
    (removal,) = [g for g in turns.GUARDS if g.name == "removal"]
    assert set(removal.calls["muse"]) == set(guard.SHELLS["muse"])
    assert "muse" in importlib.import_module("moxi_browsers.guards").DECLARED_CALLS


def test_each_shell_tool_s_dialect_is_the_same_on_every_system(guarded, monkeypatch):
    seen = []
    real = guard._shell  # noqa: SLF001

    def spy(command, dialect, *args):
        seen.append(dialect)
        return real(command, dialect, *args)

    monkeypatch.setattr(guard, "_shell", spy)
    for system in ("linux", "darwin", "win32"):
        monkeypatch.setattr(sys, "platform", system)
        for tool in SHELL_TOOLS:
            seen.clear()
            guarded("echo hi", harness="muse", tool=tool)
            assert seen == [guard.DIALECTS["muse"][tool]], (system, tool)
    assert guard.DIALECTS["muse"] == {"bash": "sh", "bash_input": "sh", "monitor": "sh",
                                      "powershell": "powershell",
                                      "powershell_input": "powershell"}


# --- what it refuses, beside what it lets run -------------------------------------------------

@pytest.mark.skipif(sys.platform == "win32", reason="sh paths")
def test_a_shell_call_on_a_profile_s_store_or_browsers_config_is_refused(guarded):
    store = guarded.store
    for tool in ("bash", "monitor"):
        assert "moxi browsers open work" in guarded(f"google-chrome --user-data-dir={store}",
                                                    harness="muse", tool=tool)
        assert guarded("google-chrome --user-data-dir=/tmp/throwaway", harness="muse",
                       tool=tool) is None
    assert guarded(f"rm {config(guarded)}", harness="muse", tool="bash")
    assert guarded(f"cat {config(guarded)}", harness="muse", tool="bash") is None


def test_a_powershell_call_on_browsers_config_is_refused(guarded):
    assert guarded(f"Remove-Item '{config(guarded)}'", harness="muse", tool="powershell")
    assert guarded(f"Get-Content '{config(guarded)}'", harness="muse",
                   tool="powershell") is None


@pytest.mark.skipif(sys.platform == "win32", reason="sh paths")
def test_a_bash_call_is_read_where_its_workdir_points(guarded):
    config_dir = str(guarded.places.config_file.parent)
    name = guarded.places.config_file.name
    assert guarded(f"rm {name}", harness="muse", tool="bash", workdir=config_dir)
    assert guarded(f"rm {name}", harness="muse", tool="bash",
                   workdir=str(guarded.home / "work")) is None


def test_a_powershell_call_is_read_where_its_workdir_points(guarded):
    config_dir = str(guarded.places.config_file.parent)
    name = guarded.places.config_file.name
    assert guarded(f"Remove-Item {name}", harness="muse", tool="powershell", workdir=config_dir)
    assert guarded(f"Remove-Item {name}", harness="muse", tool="powershell",
                   workdir=str(guarded.home / "work")) is None


def test_text_typed_into_a_running_powershell_is_judged_line_by_line(guarded):
    for verb in ("rm", "Remove-Item"):
        line = f"{verb} '{config(guarded)}'"
        assert guarded(line, harness="muse", tool="powershell_input")
        assert guarded(line + "\r\n", harness="muse", tool="powershell_input")
    assert guarded("Get-Date\r\n", harness="muse", tool="powershell_input") is None


@pytest.mark.skipif(sys.platform == "win32", reason="sh paths")
def test_text_typed_into_a_running_shell_is_judged_line_by_line(guarded):
    line = f"rm {config(guarded)}"
    assert guarded(line, harness="muse", tool="bash_input")
    assert guarded(line + "\n", harness="muse", tool="bash_input")
    assert guarded("ls\n", harness="muse", tool="bash_input") is None
    # A line typed in two parts is judged part by part, and neither part names the file:
    # a miss the README names.
    cut = len(line) - 4
    assert guarded(line[:cut], harness="muse", tool="bash_input") is None
    assert guarded(line[cut:] + "\n", harness="muse", tool="bash_input") is None


def test_a_write_to_browsers_config_is_refused_and_one_elsewhere_passes(guarded):
    for tool, extra in (("write_file", {"content": "x"}),
                        ("edit_file", {"find": "a", "replace": "b"})):
        assert "writes" in guarded(harness="muse", tool=tool, path=config(guarded), **extra)
        assert guarded(harness="muse", tool=tool, path=str(guarded.home / "work" / "a.txt"),
                       **extra) is None


def test_muse_s_mcp_names_are_read(guarded):
    servers = {"pw": "work"}
    assert guarded(harness="muse", tool="mcp__pw__browser_navigate",
                   url="https://other.test/", associations=servers)
    assert guarded(harness="muse", tool="mcp__pw__browser_navigate",
                   url="https://example.com/a", associations=servers) is None
    assert guarded(harness="muse", tool="mcp__pw__browser_tabs", action="new",
                   url="https://other.test/", associations=servers)
    assert guarded(harness="muse", tool="mcp__pw__browser_click",
                   url="https://other.test/", associations=servers) is None


# --- through turns' ACP host on the fake Muse --------------------------------------------------

#: The judge's limit for the host's guard entry in these tests. The first judged call in a
#: fresh test process shares the host with its session's start, which loads Moxi's other
#: modules; on Windows that alone has passed the guard's own limit, and the call then ran
#: unchecked. These tests are of the host's routing, so they wait on that once. Every
#: call must still come back judged.
HOST_JUDGE_LIMIT_MS = 30_000


@pytest.fixture
def muse_host(guarded, monkeypatch, tmp_path):
    """turns' ACP host on its fake Muse with the profile-open guard on, judging over the
    `guarded` account; gives the host."""
    acp_host = importlib.import_module("moxi_turns.acp.host")
    muse = importlib.import_module("moxi_turns.acp.muse")
    turns_guards = importlib.import_module("moxi_turns.guards")
    found_t, loaded_t, on_t = turns_guards.Found, turns_guards.Loaded, turns_guards.On
    guard_run = importlib.import_module("moxi_turns.guards.run")

    if not FAKE_MUSE.is_file():
        pytest.fail(f"turns' fake Muse is not at {FAKE_MUSE}")
    root = Path(tempfile.mkdtemp(prefix="mb"))
    (root / "cfg").mkdir()
    monkeypatch.setenv("MOXI_TURNS_RUNTIME_DIR", str(root / "rt"))
    monkeypatch.setenv("MOXI_TURNS_CONFIG_HOME", str(root / "cfg"))
    home = tmp_path / "muse-home"
    home.mkdir()
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home))
    monkeypatch.setattr(guard, "of_account", lambda: guarded.places)
    (one,) = importlib.import_module("moxi_browsers.guards").GUARDS
    one = replace(one, deadline_ms=HOST_JUDGE_LIMIT_MS)
    on = (on_t(found_t(guard.GUARD_ID, one, "py", path="/browsers/guards.py"), ("switch",)),)
    runner = guard_run.GuardRunner
    monkeypatch.setattr(guard_run, "GuardRunner", lambda *a, **k: runner(
        *a, **k, settings=lambda: ([], HOST_JUDGE_LIMIT_MS),
        load=lambda _on: loaded_t(on=on)))
    (guarded.home / "work").mkdir(parents=True, exist_ok=True)
    profile = replace(muse.PROFILE, command=lambda _s, _e: (sys.executable, str(FAKE_MUSE)),
                      hooks=replace(muse.PROFILE.hooks, systems=(sys.platform,)))
    host, endpoint = acp_host.launch(profile, cwd=guarded.home / "work",
                                     env={**os.environ, "XDG_CONFIG_HOME": str(home)})
    yield host
    endpoint.stop("the test ended")
    assert endpoint.wait_closed(10)
    shutil.rmtree(root, ignore_errors=True)


def _decision(host, tool, tool_input, **agent):
    answer = host.hook_server.answer({"event": "PreToolUse", "input": {
        "session_id": host.session_id, "hook_event_name": "PreToolUse", "tool_name": tool,
        "tool_input": tool_input, "cwd": str(Path(host.cwd)), **agent}})
    line = answer["line"]
    return None if line is None else json.loads(line)["hookSpecificOutput"]


#: The main loop, a `workflow` subagent and a call nested in that subagent's own work.
AGENTS = ({}, {"agent_id": "child-1", "agent_type": "workflow"},
          {"agent_id": "child-1.child-2", "agent_type": "workflow"})


def _host_cases(guarded):
    """`(tool, refused input, allowed input)`: Muse's shells on this system, a script handed
    to a shell, text typed into a running shell, and a write."""
    target = config(guarded)
    write = ("write_file", {"path": target, "content": "x"},
             {"path": str(guarded.home / "work" / "a.txt"), "content": "x"})
    if sys.platform == "win32":
        return (("powershell", {"command": f"Remove-Item '{target}'"}, {"command": "Get-Date"}),
                ("powershell", {"command": f"powershell -Command \"Remove-Item '{target}'\""},
                 {"command": "powershell -Command Get-Date"}),
                ("powershell_input", {"chars": f"Remove-Item '{target}'\r\n"},
                 {"chars": "Get-Date\r\n"}),
                write)
    return (("bash", {"command": f"rm {target}"}, {"command": "ls"}),
            ("bash", {"command": f"bash -c 'rm {target}'"}, {"command": "bash -c 'ls'"}),
            ("bash_input", {"chars": f"rm {target}\n"}, {"chars": "ls\n"}),
            write)


@pytest.mark.parametrize("agent", AGENTS, ids=["main", "subagent", "nested"])
def test_the_host_s_hook_refuses_a_covered_call_and_lets_its_neighbour_run(muse_host, guarded,
                                                                           agent):
    for tool, refused, allowed in _host_cases(guarded):
        said = _decision(muse_host, tool, refused, **agent)
        assert said is not None and said["permissionDecision"] == "deny", (tool, said)
        assert "profile-open" in said["permissionDecisionReason"]
        assert _decision(muse_host, tool, allowed, **agent) is None, tool


def test_the_host_s_table_sends_muse_s_mcp_navigation_to_the_guard(muse_host):
    guard_run = importlib.import_module("moxi_turns.guards.run")
    for tool in ("mcp__pw__browser_navigate", "mcp__pw__browser_tabs"):
        for agent in (None, "child-1"):
            found = guard_run.decide(muse_host.guards.entries, tool, agent,
                                     {"url": "https://other.test/"}, step="call")
            assert guard.GUARD_ID in found.ask, (tool, agent)
    found = guard_run.decide(muse_host.guards.entries, "mcp__pw__browser_click", None,
                             {}, step="call")
    assert guard.GUARD_ID not in found.ask


# --- admission ---------------------------------------------------------------------------------

class _Muse:
    def __init__(self, capabilities, guards):
        self.harness = "muse"
        self.capabilities = frozenset(capabilities)
        self.guards = guards
        self.closed = False

    def close(self):
        self.closed = True


@pytest.fixture
def switched_on(account_places, monkeypatch):
    account_places.config_file.parent.mkdir(parents=True, exist_ok=True)
    account_places.config_file.write_text("[guard]\nprofile_open = true\n", encoding="utf-8")
    monkeypatch.setattr(guard, "guard_state",
                        lambda env=None: (types.SimpleNamespace(by=("switch",)), None))
    return account_places


def _ready(places, monkeypatch, found):
    monkeypatch.setattr(guard, "_turns",
                        lambda interface=None: types.SimpleNamespace(find=lambda pid: found))
    return guard.ready(places, types.SimpleNamespace(session="m-1", harness="muse"))


@pytest.mark.parametrize(("found", "words"), [
    (None, "finds no Muse session"),
    (_Muse({"interaction-guards"}, None), "no turns hooks at its tool calls"),
    (_Muse({"guards"}, None), "doesn't say which guards this Muse session runs"),
    (_Muse({"guards"}, frozenset({"turns.removal"})), "started before the profile-open"),
    (_Muse({"guards"}, frozenset({guard.GUARD_ID})), "which Muse version"),
], ids=["no-session", "no-hooks", "guards-unread", "guard-not-held", "version-unread"])
def test_a_muse_session_is_refused_naming_what_is_missing(switched_on, monkeypatch, found,
                                                          words):
    reason = _ready(switched_on, monkeypatch, found)
    assert words in reason
    assert found is None or found.closed


def test_an_off_guard_refuses_muse_before_turns_is_asked(account_places, monkeypatch):
    monkeypatch.setattr(guard, "guard_state", lambda env=None: (None, None))
    reason = _ready(account_places, monkeypatch, _Muse({"guards"}, frozenset()))
    assert "is off" in reason
