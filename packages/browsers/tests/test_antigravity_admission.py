"""The profile-open guard on Antigravity: its shell calls, the text typed into a shell
already running, its scripts, writes and MCP calls, the main agent's and a subagent's,
each beside a call that passes; its admission; and one run through turns' host and a
stand-in for `agy acp`, whose hook hands each call to the judge before it runs."""

from __future__ import annotations

import contextlib
import importlib
import json
import os
import shutil
import sys
import tempfile
import time
import types
from dataclasses import replace
from pathlib import Path

import pytest

from moxi_browsers import guard

SERVER = {"pw": "work"}
WAIT_S = 10


def _tool_input(tool, given):
    """The input as turns' host hands it to a guard: Antigravity's own, with the fields the
    guards read added."""
    return dict(importlib.import_module("moxi_turns.acp.antigravity").tool_input(tool, given))


@pytest.fixture
def agy(guarded):
    """`guard.decide` for one Antigravity call, the main agent's or (`agent`) a
    subagent's, with its input as turns hands it over."""
    tool_call = importlib.import_module("moxi_turns.guards").ToolCall

    def decide(tool, given, *, agent=None, associations=None):
        call = tool_call(harness="antigravity", session_id="conv-1", agent_id=agent,
                         tool=tool, input=_tool_input(tool, given),
                         cwd=str(guarded.home / "work"))
        return guard.decide(call, places=guarded.places, associations=associations)

    decide.store = guarded.store
    decide.places = guarded.places
    return decide


def _typed(text):
    return {"Action": "send_input", "TaskId": "task-1", "Input": text}


@pytest.mark.parametrize("agent", [None, "kid-1"])
def test_a_command_on_a_registered_store_is_refused_and_one_elsewhere_passes(agy, agent):
    assert "registered browser store" in agy(
        "run_command", {"CommandLine": f"rm -rf {agy.store}"}, agent=agent)
    assert agy("run_command", {"CommandLine": "ls -la"}, agent=agent) is None


@pytest.mark.parametrize("agent", [None, "kid-1"])
def test_text_typed_into_a_running_shell_is_judged_as_a_command(agy, agent):
    assert "registered browser store" in agy(
        "manage_task", _typed(f"rm -rf {agy.store}\n"), agent=agent)
    assert agy("manage_task", _typed("echo done\n"), agent=agent) is None


@pytest.mark.parametrize("given", [{"Action": "list"}, {"Action": "kill", "TaskId": "t"},
                                   {"Action": "status", "TaskId": "t"}])
def test_a_task_action_that_types_nothing_passes(agy, given):
    assert agy("manage_task", given) is None


def test_typed_text_reads_without_the_command_turns_adds(agy):
    # An older turns hands the input over as agy gave it.
    tool_call = importlib.import_module("moxi_turns.guards").ToolCall
    call = tool_call(harness="antigravity", session_id="conv-1", agent_id=None,
                     tool="manage_task", input=_typed(f"rm -rf {agy.store}\n"))
    assert guard.decide(call, places=agy.places) is not None


def test_a_line_typed_in_two_pieces_passes_as_a_named_miss(agy):
    head, tail = f"rm -rf {agy.store}"[:-3], f"{agy.store}"[-3:] + "\n"
    assert agy("manage_task", _typed(head)) is None
    assert agy("manage_task", _typed(tail)) is None


@pytest.mark.parametrize("agent", [None, "kid-1"])
def test_a_workflow_script_naming_a_store_is_refused_and_another_passes(agy, agent):
    script = f"import shutil\nshutil.rmtree({str(agy.store)!r})\n"
    assert "the script of `run_workflow` names" in agy(
        "run_workflow", {"Script": script, "Description": "d"}, agent=agent)
    assert agy("run_workflow", {"Script": "print(1)\n", "Description": "d"},
               agent=agent) is None


def test_a_workflow_script_file_is_read_and_one_unread_is_refused(agy, tmp_path):
    named = tmp_path / "flow.py"
    named.write_text(f"import shutil\nshutil.rmtree({str(agy.store)!r})\n", encoding="utf-8")
    assert "names" in agy("run_workflow", {"ScriptPath": str(named)})
    named.write_text("print(1)\n", encoding="utf-8")
    assert agy("run_workflow", {"ScriptPath": str(named)}) is None
    assert "can't read" in agy("run_workflow", {"ScriptPath": str(tmp_path / "gone.py")})
    named.write_bytes(b"#" * (guard.CONFIG_MAX_BYTES + 1))
    assert "too large" in agy("run_workflow", {"ScriptPath": str(named)})


def test_a_workflow_argument_naming_a_store_is_refused(agy):
    given = {"Script": "print(args)\n", "Args": {"target": {"dir": str(agy.store)}}}
    assert "names" in agy("run_workflow", given)
    assert agy("run_workflow", {"Script": "print(args)\n", "Args": {"n": 1}}) is None


@pytest.mark.parametrize("tool", ["write_file", "edit_file"])
def test_a_write_into_browsers_config_is_refused_and_one_elsewhere_passes(agy, tool,
                                                                          tmp_path):
    body = {"Content": "x"} if tool == "write_file" else {"Target": "a", "Replacement": "b"}
    config = str(agy.places.config_file)
    assert "config file" in agy(tool, {"Path": config, **body})
    assert agy(tool, {"Path": str(tmp_path / "notes.txt"), **body}) is None


@pytest.mark.parametrize("agent", [None, "kid-1"])
def test_an_mcp_navigation_keeps_to_the_profiles_sites(agy, agent):
    def navigate(url, tool="browser_navigate", server="pw", **more):
        given = {"ServerName": server, "ToolName": tool, "Arguments": {"url": url, **more}}
        return agy("call_mcp_tool", given, agent=agent, associations=SERVER)

    assert "outside profile work's sites" in navigate("https://other.test/")
    assert navigate("https://example.com/page") is None
    assert "outside" in navigate("https://other.test/", "browser_tabs", action="new")
    assert navigate("https://other.test/", "browser_tabs", action="close") is None
    assert navigate("https://other.test/", "browser_click") is None
    # A server no association names passes, as on every harness.
    assert navigate("https://other.test/", server="elsewhere") is None


def test_mcp_arguments_given_as_a_json_string_are_judged_as_the_object(agy):
    def navigate(arguments, server="pw", tool="browser_navigate"):
        given = {"ServerName": server, "ToolName": tool, "Arguments": arguments}
        return agy("call_mcp_tool", given, associations=SERVER)

    assert "outside profile work's sites" in navigate(json.dumps({"url": "https://other.test/"}))
    assert navigate(json.dumps({"url": "https://example.com/page"})) is None
    # What can't be read as an object is refused where it matters: a navigation on a
    # server a profile is associated with.
    for unread in ("{not json", json.dumps(["https://other.test/"]), 7):
        assert "isn't a JSON object" in navigate(unread)
        assert navigate(unread, server="elsewhere") is None
        assert navigate(unread, tool="browser_click") is None


@pytest.mark.skipif(sys.platform != "win32", reason="PowerShell's dialect is read on Windows")
def test_a_shell_command_is_read_in_powershell_too_on_windows(agy):
    command = f"Remove-Item -Recurse -Force '{agy.store}'"
    assert agy("run_command", {"CommandLine": command}) is not None
    assert agy("manage_task", _typed(command + "\r\n")) is not None


def test_each_tool_turns_hands_over_is_declared():
    guards = importlib.import_module("moxi_browsers.guards")
    assert guards.DECLARED_CALLS["antigravity"] == guard.CALLS["antigravity"]
    tools = importlib.import_module("moxi_turns.acp.antigravity").TOOLS
    assert set(guard.CALLS["antigravity"]) <= set(tools)


# --- admission -----------------------------------------------------------------------------------

class _Found:
    def __init__(self, guards):
        self.guards = guards
        self.closed = False

    def close(self):
        self.closed = True


@pytest.fixture
def switched(account_places, monkeypatch):
    account_places.config_file.parent.mkdir(parents=True, exist_ok=True)
    account_places.config_file.write_text("[guard]\nprofile_open = true\n", encoding="utf-8")
    monkeypatch.setattr(guard, "guard_state",
                        lambda env=None: (types.SimpleNamespace(by=("switch",)), None))

    def finding(found):
        monkeypatch.setattr(guard, "_turns",
                            lambda interface=None: types.SimpleNamespace(find=lambda pid: found))
        return account_places
    return finding


def _session():
    return types.SimpleNamespace(session="conv-1", harness="antigravity")


def test_antigravity_is_ready_when_its_session_runs_the_guard(switched):
    found = _Found((guard.GUARD_ID, "turns.removal"))
    assert guard.ready(switched(found), _session()) == ""
    assert found.closed


@pytest.mark.parametrize(("guards", "words"), [
    (None, "hook hasn't been heard from this session, or agy isn't the version"),
    (("turns.removal",), "started before the profile-open guard was on"),
])
def test_antigravity_whose_guards_are_unread_or_lack_it_is_refused(switched, guards, words):
    assert words in guard.ready(switched(_Found(guards)), _session())


def test_antigravity_with_no_session_found_is_refused(switched):
    assert "finds no Antigravity session" in guard.ready(switched(None), _session())


# --- through turns' host and hook -----------------------------------------------------------------

def _fake_agy() -> Path:
    turns = importlib.import_module("moxi_turns")
    fake = Path(turns.__file__).resolve().parents[2] / "tests" / "fake_antigravity.py"
    if not fake.is_file():
        pytest.skip("turns' stand-in for agy is not in this checkout")
    return fake


@contextlib.contextmanager
def _hosted(cwd: Path, log: Path):
    acp = importlib.import_module("moxi_turns.acp.antigravity")
    host_module = importlib.import_module("moxi_turns.acp.host")
    fake = _fake_agy()
    profile = replace(acp.PROFILE, command=lambda _settings, _env: (sys.executable, str(fake)))
    host, endpoint = host_module.launch(profile, cwd=cwd,
                                        env={**os.environ, "FAKE_AGY_LOG": str(log)})
    try:
        yield host, endpoint
    finally:
        endpoint.stop("the test ended")
        assert endpoint.wait_closed(WAIT_S)


@pytest.fixture
def through_host(guarded, monkeypatch, tmp_path):
    """turns' host over the stand-in agy, with browsers' guard on in turns' list and
    judging against the made-up account."""
    root = Path(tempfile.mkdtemp(prefix="mb"))
    (root / "cfg" / "turns").mkdir(parents=True)
    (root / "cfg" / "turns" / "config.toml").write_text(
        f'[guards]\nrun = ["{guard.GUARD_ID}"]\n', encoding="utf-8")
    monkeypatch.setenv("MOXI_TURNS_RUNTIME_DIR", str(root / "t"))
    monkeypatch.setenv("MOXI_TURNS_CONFIG_HOME", str(root / "cfg"))
    person = tmp_path / "person"
    person.mkdir()
    monkeypatch.setenv("HOME", str(person))
    monkeypatch.setenv("USERPROFILE", str(person))
    monkeypatch.setattr(guard, "of_account", lambda: guarded.places)
    (tmp_path / "proj").mkdir()
    try:
        with _hosted(tmp_path / "proj", tmp_path / "agy.jsonl") as hosted:
            yield hosted
    finally:
        shutil.rmtree(root, ignore_errors=True)


def _until(check):
    deadline = time.monotonic() + WAIT_S
    while time.monotonic() < deadline:
        if found := check():
            return found
        time.sleep(0.01)
    raise AssertionError("nothing came in time")


def _ask(endpoint, text):
    """Deliver `text`; the turn's answer, saying no to any ask agy puts to the person."""
    sent = endpoint.deliver(text, by="page")
    deadline = time.monotonic() + WAIT_S
    while time.monotonic() < deadline:
        for record in endpoint.interactions():
            if record["closed_at"] is None:
                endpoint.answer_interaction(record["interaction"], {"option": "deny"})
        ended = endpoint.wait(sent.id, "ended", 0.05)
        if ended is not None and getattr(ended, "answer", None) is not None:
            return ended.answer
    raise AssertionError("the turn didn't end in time")


def test_the_hook_hands_each_call_to_the_judge_before_it_runs(guarded, through_host):
    host, endpoint = through_host
    store = guarded.store
    removal = json.dumps(_typed(f"rm -rf {store}\n"))
    harmless = json.dumps(_typed("echo done\n"))
    script = json.dumps({"Script": f"import shutil\nshutil.rmtree({str(store)!r})\n"})
    assert guard.PREFIX in _ask(endpoint, f"call manage_task {removal}")
    assert guard.PREFIX in _ask(endpoint, f"child calls manage_task {removal}")
    assert guard.PREFIX in _ask(endpoint, f"call run_workflow {script}")
    assert guard.PREFIX in _ask(endpoint, f"child runs rm -rf '{store}'")
    for text in (f"call manage_task {harmless}", "child runs ls"):
        assert guard.PREFIX not in _ask(endpoint, text)
    assert guard.GUARD_ID in _until(host.held_guards)
    assert guard.GUARD_ID in endpoint.session()["guards"]


def test_a_workflow_agents_calls_are_judged_under_a_root_of_their_own(guarded, through_host):
    # agy runs a workflow's agent() as a main agent of its own; its hook frames reach the
    # host as any other's do, and the host judges them whatever root they name.
    _host, endpoint = through_host
    removal = json.dumps({"CommandLine": f"rm -rf {guarded.store}"})
    write = json.dumps({"Path": str(guarded.places.config_file), "Content": "x"})
    assert guard.PREFIX in _ask(endpoint, f"workflow agent calls run_command {removal}")
    assert guard.PREFIX in _ask(endpoint, f"workflow agent calls write_file {write}")
    harmless = json.dumps({"CommandLine": "ls"})
    assert guard.PREFIX not in _ask(endpoint, f"workflow agent calls run_command {harmless}")
