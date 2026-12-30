"""The profile-open guard on Grok: the tools Grok offers, each call it judges for the main
agent and a subagent with a refused case beside an allowed one, the same calls through
turns' Grok ping, and Grok's part of `guard.ready`. The live tier reads the tool list of
the Grok installed here, with a scripted model on 127.0.0.1 and a throwaway GROK_HOME."""

from __future__ import annotations

import importlib
import io
import json
import os
import shutil
import subprocess
import sys
import threading
import types
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from moxi_browsers import guard

#: The tools Grok 1.0.116 offers its main agent, as its own tool list names them, with the
#: names of their inputs. The unit tests check the rows only against this copy, so a new
#: tool in a later Grok fails none of them; the live test below reads the installed
#: Grok's own list and fails when it differs.
GROK_TOOLS = {
    "ask_user_question": ("questions",),
    "enter_plan_mode": (),
    "exit_plan_mode": (),
    "get_command_or_subagent_output": ("task_ids", "timeout_ms"),
    "grep": ("-A", "-B", "-C", "-i", "glob", "head_limit", "multiline", "path", "pattern",
             "type"),
    "image_edit": ("aspect_ratio", "image", "prompt"),
    "image_gen": ("aspect_ratio", "filename", "prompt"),
    "image_to_video": ("duration", "image", "prompt", "resolution_name"),
    "kill_command_or_subagent": ("task_id",),
    "list_dir": ("target_directory",),
    "monitor": ("command", "description", "persistent", "timeout_ms"),
    "read_file": ("format", "limit", "offset", "pages", "target_file"),
    "reference_to_video": ("aspect_ratio", "duration", "first_frame", "images", "keyframes",
                           "last_frame", "prompt", "resolution_name", "voices"),
    "run_terminal_command": ("block_until_ms", "command", "description"),
    "scheduler_create": ("durable", "fire_immediately", "interval", "prompt", "task_id"),
    "scheduler_delete": ("task_id",),
    "scheduler_list": (),
    "search_replace": ("file_path", "new_string", "old_string", "replace_all"),
    "search_tool": ("limit", "query"),
    "send_feedback": ("details", "draft_id", "failure_mode", "product_area",
                      "task_category", "title", "type"),
    "spawn_subagent": ("background", "cwd", "description", "isolation", "model", "prompt",
                       "resume_from"),
    "todo_write": ("merge", "todos"),
    "use_tool": ("tool_input", "tool_name"),
    "workflow": ("agent_budget", "args", "source", "validate_only"),
    "write": ("content", "file_path"),
}
#: The tools that run a shell command, write a file or run an MCP server's tool.
CHANGING = {"monitor", "run_terminal_command", "search_replace", "use_tool", "write"}
#: The names Grok's hooks give an MCP call that navigates: `<server>__<tool>`, the
#: `tool_name` of its `use_tool`.
NAVIGATING = {"*browser_navigate", "*browser_tabs"}
#: The tools that start agents, whose own calls reach the guard one by one.
AGENTS = {"scheduler_create", "spawn_subagent", "workflow"}
#: The tools that touch a command already running: they read its output or stop it.
RUNNING = {"get_command_or_subagent_output", "kill_command_or_subagent"}
SERVER = {"pw": "work"}
GROK = shutil.which("grok")
#: How long the live test waits for one `grok -p` run, in seconds.
GROK_RUN_S = 90


def _call(guarded, tool, tool_input, *, agent_id=None, cwd=None):
    tool_call = importlib.import_module("moxi_turns.guards").ToolCall
    call = tool_call(harness="grok", session_id="s-1", agent_id=agent_id, tool=tool,
                     input=tool_input, cwd=str(cwd or guarded.home / "work"))
    return call


def _decide(guarded, tool, tool_input, *, agent_id=None, associations=None, cwd=None):
    return guard.decide(_call(guarded, tool, tool_input, agent_id=agent_id, cwd=cwd),
                        places=guarded.places, associations=associations)


# --- the declaration ------------------------------------------------------------------------

def test_the_rows_name_each_grok_tool_that_changes_something():
    assert set(guard.CALLS["grok"]) == CHANGING | NAVIGATING
    assert set(guard.SHELLS["grok"]) == {"monitor", "run_terminal_command"}
    assert "grok" in guard.COVERED
    assert set(GROK_TOOLS) >= CHANGING | AGENTS | RUNNING


def test_no_grok_tool_types_into_a_running_command():
    for tool in RUNNING:
        assert not {"command", "input", "text", "chars"} & set(GROK_TOOLS[tool])
    assert not {"input", "stdin", "text", "chars"} & set(GROK_TOOLS["run_terminal_command"])


def test_turns_registers_the_grok_row():
    guards = importlib.import_module("moxi_browsers.guards")
    (one,) = guards.GUARDS
    assert guards.DECLARED_CALLS["grok"] == guard.CALLS["grok"]
    assert one.problems() == []
    assert set(one.patterns("grok")) == CHANGING | NAVIGATING


# --- the judge, for the main agent and a subagent ---------------------------------------------

@pytest.mark.parametrize("agent_id", [None, "child-1"], ids=["main", "subagent"])
@pytest.mark.parametrize("tool", ["run_terminal_command", "monitor"])
def test_a_shell_call_that_changes_state_is_refused_and_a_read_passes(guarded, tool,
                                                                       agent_id):
    config = str(guarded.places.config_file)
    reason = _decide(guarded, tool, {"command": f"rm {_quoted(config)}", "description": "d"},
                     agent_id=agent_id)
    assert reason and "config file" in reason
    assert _decide(guarded, tool, {"command": f"cat {_quoted(config)}",
                                   "description": "d"}, agent_id=agent_id) is None


@pytest.mark.parametrize("agent_id", [None, "child-1"], ids=["main", "subagent"])
def test_a_write_into_state_is_refused_and_one_elsewhere_passes(guarded, agent_id):
    inside = str(guarded.places.state_dir / "holds.json")
    reason = _decide(guarded, "write", {"file_path": inside, "content": "{}"},
                     agent_id=agent_id)
    assert reason and "this write writes" in reason
    assert _decide(guarded, "write", {"file_path": str(guarded.home / "work" / "a.txt"),
                                      "content": "x"}, agent_id=agent_id) is None


@pytest.mark.parametrize("agent_id", [None, "child-1"], ids=["main", "subagent"])
def test_a_search_replace_is_read_by_its_path_from_the_call_s_cwd(guarded, agent_id):
    config = guarded.places.config_file
    edit = {"old_string": "", "new_string": "x", "replace_all": False}
    reason = _decide(guarded, "search_replace", {**edit, "file_path": config.name},
                     agent_id=agent_id, cwd=config.parent)
    assert reason and "config file" in reason
    assert _decide(guarded, "search_replace", {**edit, "file_path": "notes.md"},
                   agent_id=agent_id) is None


@pytest.mark.parametrize("agent_id", [None, "child-1"], ids=["main", "subagent"])
def test_an_mcp_navigation_through_use_tool_keeps_to_the_lists(guarded, agent_id):
    def use(tool, **tool_input):
        return _decide(guarded, "use_tool", {"tool_name": tool, "tool_input": tool_input},
                       agent_id=agent_id, associations=SERVER)

    assert "deny list" in use("pw__browser_navigate", url="https://mail.google.com/")
    assert use("pw__browser_navigate", url="https://example.com/a") is None
    assert use("pw__browser_tabs", action="new", url="https://other.test/")
    assert use("pw__browser_tabs", action="select", url="https://other.test/") is None
    assert use("pw__browser_click", url="https://mail.google.com/") is None
    assert use("other__browser_navigate", url="https://mail.google.com/") is None


@pytest.mark.parametrize("agent_id", [None, "child-1"], ids=["main", "subagent"])
def test_an_mcp_navigation_as_grok_s_hooks_name_it_keeps_to_the_lists(guarded, agent_id):
    """Grok's hooks name a `use_tool` call by its `tool_name` and give `use_tool`'s own
    input, as the installed Grok 1.0.116 sends it to both of turns' routes."""
    def hooked(tool, **tool_input):
        return _decide(guarded, tool, {"tool_name": tool, "tool_input": tool_input},
                       agent_id=agent_id, associations=SERVER)

    assert "deny list" in hooked("pw__browser_navigate", url="https://mail.google.com/")
    assert hooked("pw__browser_navigate", url="https://example.com/a") is None
    assert "outside profile work" in hooked("pw__browser_tabs", action="new",
                                            url="https://other.test/")
    assert hooked("pw__browser_tabs", action="select", url="https://other.test/") is None
    assert hooked("other__browser_navigate", url="https://mail.google.com/") is None
    assert "deny list" in _decide(guarded, "pw__browser_navigate",
                                  {"url": "https://mail.google.com/"}, agent_id=agent_id,
                                  associations=SERVER)


def test_a_use_tool_of_the_wrong_shape_passes(guarded):
    for tool_input in ({}, {"tool_name": 3}, {"tool_name": "pw__browser_navigate",
                                             "tool_input": "https://mail.google.com/"}):
        assert _decide(guarded, "use_tool", tool_input, associations=SERVER) is None


def test_another_grok_tool_is_not_judged(guarded):
    config = str(guarded.places.config_file)
    assert _decide(guarded, "read_file", {"target_file": config}) is None
    assert _decide(guarded, "spawn_subagent", {"prompt": f"rm {config}"}) is None


def test_on_windows_a_grok_shell_call_is_read_in_both_dialects(guarded, monkeypatch):
    seen = []

    def shell(command, dialect, *args):
        seen.append(dialect)

    monkeypatch.setattr(guard, "_shell", shell)
    monkeypatch.setattr(guard.sys, "platform", "win32")
    assert _decide(guarded, "run_terminal_command", {"command": "ls"}) is None
    assert seen == ["sh", "powershell"]
    seen.clear()
    monkeypatch.setattr(guard.sys, "platform", "linux")
    _decide(guarded, "monitor", {"command": "ls"})
    assert seen == ["sh"]


@pytest.mark.skipif(sys.platform != "win32", reason="PowerShell's own removal of a path")
def test_on_windows_a_powershell_removal_from_grok_is_refused(guarded):
    config = str(guarded.places.config_file)
    reason = _decide(guarded, "run_terminal_command",
                     {"command": f"Remove-Item -LiteralPath '{config}'"})
    assert reason and "config file" in reason


# --- through turns' Grok ping -----------------------------------------------------------------

def _payload(tool, tool_input, **extra):
    data = {"session_id": "s-1", "cwd": "/", "tool_name": tool, "tool_input": tool_input,
            "tool_use_id": "call-1", "transcript_path": "", "permission_mode": "default"}
    data.update({"sessionId": "s-1", "toolName": tool, "toolInput": tool_input,
                 "toolUseId": "call-1", "transcriptPath": "", "permissionMode": "default"})
    data.update(extra)
    return data


def _ping(data):
    turns_guards = importlib.import_module("moxi_turns.guards")
    ping = importlib.import_module("moxi_turns.guards_ping")
    runner_class = importlib.import_module("moxi_turns.guards.run").GuardRunner
    (one,) = importlib.import_module("moxi_browsers.guards").GUARDS
    found = turns_guards.Found(guard.GUARD_ID, one, "module", module="browsers")
    runner = runner_class("grok", settings=lambda: ([], 3000),
                          load=lambda _on: turns_guards.Loaded(
                              on=(turns_guards.On(found, ("list",)),)),
                          record=lambda *a: None, clear=lambda k: None, watched=False)
    out = io.StringIO()
    assert ping.run("grok", stream=io.StringIO(json.dumps(data)), out=out,
                    guards=runner) == 0
    text = out.getvalue()
    answer = json.loads(text) if text.strip() else {}
    spec = answer.get("hookSpecificOutput") or {}
    return spec.get("permissionDecisionReason") \
        if spec.get("permissionDecision") == "deny" else None


@pytest.mark.parametrize("child", [{}, {"session_id": "child-1", "sessionId": "child-1",
                                        "subagentType": "general"}],
                         ids=["main", "subagent"])
def test_turns_grok_ping_hands_each_call_to_the_guard(guarded, monkeypatch, child):
    monkeypatch.setattr(guard, "of_account", lambda: guarded.places)
    config = str(guarded.places.config_file)
    shell = {"command": f"rm {_quoted(config)}", "description": "d"}
    assert "config file" in (_ping(_payload("run_terminal_command", shell, **child)) or "")
    assert "config file" in (_ping(_payload("monitor", shell, **child)) or "")
    assert "config file" in (_ping(_payload("write", {"file_path": config, "content": ""},
                                            **child)) or "")
    assert _ping(_payload("run_terminal_command", {"command": "ls", "description": "d"},
                          **child)) is None
    assert _ping(_payload("write", {"file_path": str(guarded.home / "work" / "a"),
                                    "content": ""}, **child)) is None
    decide = guard.decide
    monkeypatch.setattr(guard, "decide",
                        lambda call, **kw: decide(call, **{**kw, "associations": SERVER}))
    for url, refused in (("https://mail.google.com/", True), ("https://example.com/", False)):
        mcp = {"tool_name": "pw__browser_navigate", "tool_input": {"url": url}}
        assert bool(_ping(_payload("pw__browser_navigate", mcp, **child))) is refused


# --- admission ----------------------------------------------------------------------------------

def _session():
    return types.SimpleNamespace(session="s-1", harness="grok")


@pytest.fixture
def grok_ready(account_places, monkeypatch):
    """The guard on, and a Grok route as turns would report it: hook placed and naming the
    guard, Grok listing it, Grok at the tested version. Each part can be changed."""
    account_places.config_file.parent.mkdir(parents=True, exist_ok=True)
    account_places.config_file.write_text("[guard]\nprofile_open = true\n", encoding="utf-8")
    monkeypatch.setattr(guard, "guard_state",
                        lambda env=None: (types.SimpleNamespace(by=("switch",)), None))
    profile = types.SimpleNamespace(tested="1.0.116", version_cmd=("grok", "--version"),
                                    spawn_env={})
    route = types.SimpleNamespace(
        points={"pre": True, "after": False, "reason": ""}, profile=profile,
        row=types.SimpleNamespace(state="ok", detail="Grok lists turns' hook"),
        program="/usr/bin/grok", version="1.0.116")
    turns = types.SimpleNamespace(grok_points=lambda env=None: route.points,
                                  acp_profile=lambda name: route.profile)
    grok_user = types.SimpleNamespace(row=lambda env=None: route.row,
                                      find_program=lambda env=None: route.program)
    monkeypatch.setattr(guard, "_turns", lambda interface=None: turns)
    monkeypatch.setattr(guard, "_import", lambda name: grok_user)
    monkeypatch.setattr(guard, "_grok_version", lambda program, profile: route.version)
    route.places = account_places
    return route


def test_with_its_hook_heard_at_the_tested_version_grok_is_still_refused(grok_ready):
    """The toolset and route a Grok session runs can't be read, so the four checks passing
    is not enough; the refusal names both, after every earlier one."""
    reason = guard.ready(grok_ready.places, _session())
    assert "which toolset and which route this Grok session runs" in reason
    assert "can't open a profile" in reason
    assert "moxi install turns" not in reason and "tested on" not in reason


def test_a_grok_hook_not_in_place_is_named(grok_ready):
    grok_ready.points = {"pre": False, "after": False,
                         "reason": "turns' Grok hook is not in /home/you/.grok/hooks"}
    reason = guard.ready(grok_ready.places, _session())
    assert "is not in /home/you/.grok/hooks" in reason and "moxi install turns" in reason


def test_a_matcher_without_the_guard_is_named(grok_ready):
    grok_ready.points = {"pre": True, "after": False,
                         "reason": f"turns.removal, {guard.GUARD_ID}"}
    reason = guard.ready(grok_ready.places, _session())
    assert "doesn't name the profile-open guard's tools" in reason
    grok_ready.points = {"pre": True, "after": False, "reason": "turns.removal"}
    grok_ready.row = types.SimpleNamespace(state="fail", detail="the matcher lacks removal")
    assert "the matcher lacks removal" in guard.ready(grok_ready.places, _session())


@pytest.mark.parametrize("state", ["fail", "warn", "off"])
def test_a_hook_grok_isn_t_shown_to_run_refuses(grok_ready, state):
    grok_ready.row = types.SimpleNamespace(state=state, detail="could not ask Grok")
    reason = guard.ready(grok_ready.places, _session())
    assert "isn't shown to run turns' hook" in reason and "could not ask Grok" in reason


@pytest.mark.parametrize(("version", "words"), [
    ("1.0.117", "Grok 1.0.117"),
    (None, "Grok's version can't be read"),
])
def test_a_grok_version_turns_hasn_t_tested_refuses(grok_ready, version, words):
    grok_ready.version = version
    reason = guard.ready(grok_ready.places, _session())
    assert words in reason and "tested on 1.0.116 only" in reason


def test_no_grok_program_refuses(grok_ready):
    grok_ready.program = None
    assert "knows no Grok" in guard.ready(grok_ready.places, _session())


def test_an_off_guard_is_named_before_the_route(grok_ready, monkeypatch):
    monkeypatch.setattr(guard, "guard_state", lambda env=None: (None, None))
    assert "is off" in guard.ready(grok_ready.places, _session())


def test_the_version_is_read_from_grok_s_own_line():
    def says(text, code=0):
        script = f"import sys; print({text!r}); sys.exit({code})"
        return types.SimpleNamespace(version_cmd=("grok", "-c", script), spawn_env={})

    assert guard._grok_version(sys.executable, says("grok 1.0.116 (d45bc0d81417)")) \
        == "1.0.116"
    assert guard._grok_version(sys.executable, says("grok 1.0.116", code=1)) is None
    assert guard._grok_version(sys.executable, says("no version here")) is None
    assert guard._grok_version(str(guard.__file__) + ".missing", says("x")) is None


def test_with_no_hook_in_grok_s_home_turns_own_answer_refuses(account_places, monkeypatch,
                                                                 tmp_path):
    account_places.config_file.parent.mkdir(parents=True, exist_ok=True)
    account_places.config_file.write_text("[guard]\nprofile_open = true\n", encoding="utf-8")
    monkeypatch.setattr(guard, "guard_state",
                        lambda env=None: (types.SimpleNamespace(by=("switch",)), None))
    grok_dir = tmp_path / "grok-home"
    grok_dir.mkdir()
    monkeypatch.setenv("GROK_HOME", str(grok_dir))
    reason = guard.ready(account_places, _session())
    assert "reach no guard" in reason and "moxi install turns" in reason


# --- the installed Grok's own tool list (live) ------------------------------------------------

class _Model(ThreadingHTTPServer):
    """A scripted model on 127.0.0.1 that answers every request with "ok" and keeps each
    request's body."""

    daemon_threads = True

    def __init__(self):
        super().__init__(("127.0.0.1", 0), _ModelHandler)
        self.bodies = []
        self.url = f"http://127.0.0.1:{self.server_address[1]}"
        threading.Thread(target=self.serve_forever, daemon=True).start()


class _ModelHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def _json(self, obj):
        body = json.dumps(obj).encode("utf-8")
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # noqa: N802 -- HTTP handler method name
        self._json({"object": "list", "data": [{"id": "fake", "object": "model"}]})

    def do_POST(self):  # noqa: N802 -- HTTP handler method name
        raw = self.rfile.read(int(self.headers.get("content-length") or 0))
        body = json.loads(raw or b"{}")
        self.server.bodies.append(body)
        base = {"id": "c", "object": "chat.completion.chunk", "created": 1, "model": "fake"}
        usage = {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}
        if not body.get("stream"):
            self._json({**base, "object": "chat.completion", "usage": usage, "choices": [
                {"index": 0, "message": {"role": "assistant", "content": "ok"},
                 "finish_reason": "stop"}]})
            return
        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.send_header("connection", "close")
        self.end_headers()
        for choice in ({"index": 0, "delta": {"role": "assistant", "content": "ok"},
                        "finish_reason": None},
                       {"index": 0, "delta": {}, "finish_reason": "stop"}):
            chunk = {**base, "choices": [choice], "usage": usage}
            self.wfile.write(b"data: " + json.dumps(chunk).encode("utf-8") + b"\n\n")
        self.wfile.write(b"data: [DONE]\n\n")
        self.close_connection = True


def _offered(tmp_path, agent_type):
    """The tools the installed Grok offers its main agent in one `grok -p` run against the
    scripted model, by name with the names of their inputs. The model's config entry
    carries `agent_type` when it is given."""
    model = _Model()
    try:
        root = tmp_path / "grok-run"
        home, grok_home, work = root / "home", root / "grok-home", root / "work"
        for one in (home, grok_home, work):
            one.mkdir(parents=True)
        chosen = f'agent_type = "{agent_type}"\n' if agent_type else ""
        (grok_home / "config.toml").write_text(
            '[models]\ndefault = "fake"\n[features]\ntelemetry = false\n'
            '[model.fake]\nmodel = "fake"\nname = "Fake"\napi_key = "x"\n'
            f'context_window = 200000\nbase_url = "{model.url}/v1"\n{chosen}',
            encoding="utf-8")
        kept = ("PATH", "SYSTEMROOT", "TMPDIR", "TEMP", "TMP", "LANG")
        env = {name: os.environ[name] for name in kept if name in os.environ}
        env.update({"HOME": str(home), "USERPROFILE": str(home), "GROK_HOME": str(grok_home),
                    "GROK_MODELS_LIST_URL": f"{model.url}/models",
                    "GROK_DISABLE_AUTOUPDATER": "1", "GROK_ERROR_REPORTING": "0",
                    "GROK_TELEMETRY_ENABLED": "0"})
        done = subprocess.run([GROK, "-p", "hello", "--output-format", "json"], cwd=work,
                              env=env, capture_output=True, text=True, timeout=GROK_RUN_S,
                              stdin=subprocess.DEVNULL, check=False, encoding="utf-8",
                              errors="replace")
        assert done.returncode == 0, done.stderr[-2000:]
        lists = [body["tools"] for body in model.bodies if len(body.get("tools") or ()) > 1]
    finally:
        model.shutdown()
        model.server_close()
    assert lists, "the installed Grok sent the model no tool list"
    offered = {}
    for tool in lists[0]:
        function = tool.get("function", tool)
        names = (function.get("parameters") or {}).get("properties") or {}
        offered[function["name"]] = tuple(sorted(names))
    return offered


@pytest.mark.live
@pytest.mark.skipif(GROK is None, reason="Grok isn't installed here")
@pytest.mark.parametrize("agent_type", [None, "grok-build-plan"],
                         ids=["no-agent-type", "grok-build-plan"])
def test_the_installed_grok_offers_these_tools(tmp_path, agent_type):
    """A model with no `agent_type` and one marked `grok-build-plan`, the type the real
    models carry, are offered the same tools as `GROK_TOOLS`."""
    offered = _offered(tmp_path, agent_type)
    assert offered == {name: tuple(sorted(inputs)) for name, inputs in GROK_TOOLS.items()}


@pytest.mark.live
@pytest.mark.skipif(GROK is None, reason="Grok isn't installed here")
def test_another_agent_type_gives_the_installed_grok_tools_the_rows_don_t_name(tmp_path):
    """Why `ready` refuses Grok: the model's `agent_type`, which Grok's model list may send,
    gives it another set of tools, none of which the Grok rows name."""
    offered = _offered(tmp_path, "cursor")
    assert set(offered) != set(GROK_TOOLS)
    assert not set(guard.CALLS["grok"]) & set(offered)


def _quoted(path: str) -> str:
    import shlex

    return shlex.quote(path)
