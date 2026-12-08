"""The hook path over `moxi.ipc`: the shared event handling, the ping's `--hooks` and
the one command form."""

from __future__ import annotations

import io
import json
import sys

import pytest

from fake_harness import FakeHarness
from moxi_turns import codex_hooks, listeners
from moxi_turns.client import Session
from moxi_turns.endpoint import Endpoint
from moxi_turns.results import StopFacts
from conftest import end_endpoint

needs_endpoint = pytest.mark.skipif(sys.platform == "win32",
                                    reason="moxi.ipc's named pipe server comes later")


class IpcHarness(FakeHarness):
    name = "claude"
    can = frozenset({"deliver", "only-if-idle", "stop-handler", "after-tool"})
    ready_at_load = False

    def __init__(self):
        super().__init__(can=self.can)
        self.session_id = "sess-1"
        self.foreign = []
        self.ending = []
        self.openings = []
        self.placed = []
        self.posted = []

    def session_opening(self, source):
        self.openings.append(source)
        return None if source == "resume" and len(self.openings) > 1 else source

    def place_prompt(self, turn_id, text):
        self.placed.append((turn_id, text))
        return None, None, True

    def stop_facts(self, frame):
        return StopFacts(turn_id=frame.get("turn_id"), session_id=self.session_id,
                         stop_hook_active=frame.get("stop_hook_active"),
                         task_types=tuple(t["type"] for t in frame.get("tasks", ())),
                         crons=0)

    def stop_answered(self, turn_id):
        self.ending.append(turn_id)

    def foreign_hook(self, event, session_id):
        self.foreign.append((event, session_id))

    def post_tool(self, frame):
        self.posted.append((frame.get("tool_name"), frame.get("agent_id")))
        return {"context": "after the call"}


def _registry():
    def answer(event):
        return f"context at {event.event}"

    listener = listeners.Listener(
        "sample", frozenset({"start", "prompt"}), "sample.module:answer", _fn=answer,
    )
    return listeners.Registry((listener,), order=("sample",))


def _ping(monkeypatch, name, event, data, *extra):
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(data)))
    stdout = io.StringIO()
    monkeypatch.setattr(sys, "stdout", stdout)
    assert codex_hooks.main([event, "--hooks", name, "--wait-s", "5", *extra]) == 0
    return stdout.getvalue()


@pytest.fixture
def served(turns_env):
    harness = IpcHarness()
    endpoint = Endpoint(harness, registry=_registry(),
                        session_id=harness.session_id).open()
    server = codex_hooks.IpcHookServer(
        harness, codex_hooks.hooks_name(endpoint.name)).start()
    try:
        yield harness, endpoint, server
    finally:
        server.stop()
        end_endpoint(endpoint)


@needs_endpoint
def test_session_hooks_answer_in_claude_codes_form_over_ipc(monkeypatch, served):
    harness, endpoint, server = served
    output = _ping(monkeypatch, server.name, "SessionStart",
                   {"session_id": "sess-1", "source": "startup"})
    assert json.loads(output)["hookSpecificOutput"] == {
        "hookEventName": "SessionStart", "additionalContext": "context at start",
    }
    # A later run's resume is answered empty: the host said it is no session start.
    assert _ping(monkeypatch, server.name, "SessionStart",
                 {"session_id": "sess-1", "source": "resume"}) == ""
    assert harness.openings == ["startup", "resume"]
    output = _ping(monkeypatch, server.name, "UserPromptSubmit",
                   {"session_id": "sess-1", "prompt_id": "p-1", "prompt": "hello"})
    assert json.loads(output)["hookSpecificOutput"]["additionalContext"] == \
        "context at prompt"
    # Claude Code names the turn by its prompt id.
    assert harness.placed == [("p-1", "hello")]
    # A subagent's prompt is no prompt of the session's.
    assert _ping(monkeypatch, server.name, "UserPromptSubmit",
                 {"session_id": "sess-1", "agent_id": "a1", "prompt": "task"}) == ""
    assert len(harness.placed) == 1


@needs_endpoint
def test_a_tool_hook_and_a_foreign_session_over_ipc(monkeypatch, served):
    harness, endpoint, server = served
    output = _ping(monkeypatch, server.name, "PostToolUse",
                   {"session_id": "sess-1", "tool_name": "Bash", "agent_id": "a1",
                    "tool_use_id": "u1"})
    assert json.loads(output)["hookSpecificOutput"] == {
        "hookEventName": "PostToolUse", "additionalContext": "after the call",
    }
    assert harness.posted == [("Bash", "a1")]
    assert _ping(monkeypatch, server.name, "SessionStart",
                 {"session_id": "other", "source": "startup"}) == ""
    assert harness.foreign == [("SessionStart", "other")]


@needs_endpoint
def test_a_stop_block_over_ipc_is_acknowledged_once_printed(monkeypatch, served):
    harness, endpoint, server = served
    session = Session(endpoint.address, endpoint.session(), endpoint_dir=endpoint.dir)
    hold = session.handle_stops(lambda facts: "reply before stopping")
    harness.start_turn()
    try:
        output = _ping(monkeypatch, server.name, "Stop", {
            "session_id": "sess-1", "prompt_id": "p-1", "stop_hook_active": False,
            "background_tasks": [{"id": "b1", "type": "shell"}, {"id": 5}],
        })
        assert json.loads(output) == {"decision": "block", "reason": "reply before stopping"}
        assert server.printed == 1 and harness.ending == []
        hold.close()
        assert _ping(monkeypatch, server.name, "Stop",
                     {"session_id": "sess-1", "prompt_id": "p-1"}) == ""
        assert harness.ending == ["p-1"]
    finally:
        hold.close()


def test_hook_fields_forward_the_prompt_id_and_each_background_entry():
    fields = codex_hooks.hook_fields({
        "session_id": "s", "prompt_id": "p", "background_tasks": [
            {"id": "b1", "type": "shell", "status": "running"}, {"id": "a2"}, "junk"],
    }, event="Stop")
    assert fields["prompt_id"] == "p"
    assert fields["tasks"] == [{"id": "b1", "type": "shell"},
                               {"id": "a2", "type": "unknown"}]
    assert fields["task_types"] == ("shell", "unknown", "unknown")


def test_the_ping_takes_one_of_socket_and_hooks():
    with pytest.raises(SystemExit):
        codex_hooks.main(["Stop"])
    with pytest.raises(SystemExit):
        codex_hooks.main(["Stop", "--socket", "/x", "--hooks", "claude-ab-hooks"])


def test_an_unserved_hooks_address_prints_nothing(monkeypatch, turns_env):
    assert _ping(monkeypatch, "claude-000000000000-hooks", "SessionStart",
                 {"session_id": "s", "source": "startup"}) == ""


# -- the command form ------------------------------------------------------------------

def test_the_command_form_quotes_every_word_and_names_no_address():
    command = codex_hooks.hook_command("/opt/my tools/moxi-turns-ping",
                                       codex_hooks.EVENTS[0], "claude-0a1b-hooks", 4)
    assert command == ('"/opt/my tools/moxi-turns-ping" "SessionStart" "--hooks" '
                       '"claude-0a1b-hooks" "--wait-s" "4"')
    compact = codex_hooks.HookEvent("SessionStart", "session_start", 600, "compact")
    assert codex_hooks.hook_command("/p", compact, "h", 1.5).endswith(
        '"--wait-s" "1.5" "--source" "compact"')


@pytest.mark.parametrize("char", sorted(codex_hooks.UNSAFE_CHARS) + ["\n"])
def test_the_command_form_refuses_a_word_no_shell_reads_alike(char):
    ping = f"/opt/a{char}b/ping"
    if char == "\\" and sys.platform == "win32":
        # On Windows a backslash in the ping's path is a separator, written as /.
        assert codex_hooks.hook_command(ping, codex_hooks.EVENTS[0], "h", 1).startswith(
            '"/opt/a/b/ping" ')
        return
    with pytest.raises(codex_hooks.CommandFormError):
        codex_hooks.hook_command(ping, codex_hooks.EVENTS[0], "h", 1)
