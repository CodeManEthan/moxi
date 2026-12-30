"""Codex hook trust, listener output, and the Stop hold."""

from __future__ import annotations

import io
import json
import os
import shlex
import signal
import socket
import sys
import time
from types import SimpleNamespace

import pytest

from fake_harness import FakeHarness
from moxi_dev.testing import wait_for
from moxi_turns import codex_hooks, codex_shell, listeners, protocol
from moxi_turns.client import Session
from moxi_turns.codex import CodexHarness
from moxi_turns.endpoint import Endpoint
from moxi_turns.results import StopFacts
from conftest import end_endpoint, write_config
import hook_asks
from hook_asks import serve_hooks, use_ipc_hooks

SH = codex_shell.HookShell(codex_shell.POSIX, "/bin/sh", ("-c",))


@pytest.mark.parametrize("window,source,agent_id,stamp", [
    (True, "startup", None, True),
    (True, "clear", "subagent", True),
    (True, "clear", None, False),
    (False, "clear", None, True),
])
def test_a_foreign_start_outside_the_windows_clear_gets_no_seat_context(
        tmp_path, window, source, agent_id, stamp):
    seat = tmp_path / "seat.md"
    seat.write_text("The seat instructions.\n", encoding="utf-8")
    env = {"MOXI_TURNS_CODEX_WINDOW_CLEAR_FILE": str(seat)} if stamp else {}
    host = CodexHarness(tmp_path, window=window, env=env,
                        instructions="Comms instructions.\n\nThe seat instructions.\n")
    host.session_id = "held-thread"
    answer = codex_hooks.answer_hook(host, {
        "event": "SessionStart", "source": source,
        "session_id": "windows-new-thread", "agent_id": agent_id,
    })

    assert answer.reply == {"ok": True}


class HookHarness(FakeHarness):
    name = "codex"
    can = frozenset({"deliver", "only-if-idle", "steer", "stop-handler"})

    def __init__(self):
        super().__init__(can=self.can)
        self.session_id = "thread-1"
        self.foreign = []
        self.settled = []
        self.ending = []

    def stop_facts(self, frame):
        return StopFacts(turn_id=frame.get("turn_id"), session_id=self.session_id,
                         stop_hook_active=frame.get("stop_hook_active"), crons=0)

    def settle_turn(self, turn_id, outcome):
        # No hook closes a turn; a call here is a failure the tests look for.
        self.settled.append((turn_id, outcome))
        self.endpoint.turn_ended(turn_id, outcome)

    def stop_answered(self, turn_id):
        self.ending.append(turn_id)
        self.endpoint.turn_ending(turn_id)

    def foreign_hook(self, event, session_id):
        self.foreign.append((event, session_id))


def _registry():
    def answer(event):
        return f"context at {event.event}"

    listener = listeners.Listener(
        "sample", frozenset({"start", "prompt"}), "sample.module:answer", _fn=answer,
    )
    return listeners.Registry((listener,), order=("sample",))


def _ping(monkeypatch, path, event, data, *extra):
    stdin = io.StringIO(json.dumps(data))
    stdout = io.StringIO()
    monkeypatch.setattr(sys, "stdin", stdin)
    monkeypatch.setattr(sys, "stdout", stdout)
    assert codex_hooks.main(["--socket", str(path), event, *extra]) == 0
    return stdout.getvalue()


def test_the_windows_clear_gets_the_seat_snapshot_without_moving_the_host(
        monkeypatch, tmp_path, turns_env):
    text = "The seat instructions.\n" * 500 + "The last line.\n"
    seat = tmp_path / "seat.md"
    seat.write_text(text, encoding="utf-8")
    env = {"MOXI_TURNS_CODEX_WINDOW_CLEAR_FILE": str(seat)}
    host = CodexHarness(tmp_path, window=True, env=env,
                        instructions=f"Comms instructions.\n\n{text}")
    host.session_id = "held-thread"
    seat.write_text("Edited after launch.", encoding="utf-8")
    endpoint = Endpoint(HookHarness(), registry=_registry(),
                        session_id=host.session_id).open()
    server = serve_hooks(host, endpoint)
    try:
        output = _ping(monkeypatch, server.address, "SessionStart",
                       {"session_id": "windows-new-thread", "source": "clear"})
        assert json.loads(output)["hookSpecificOutput"] == {
            "hookEventName": "SessionStart", "additionalContext": text,
        }
        assert host.session_id == "held-thread"
        assert "MOXI_TURNS_CODEX_WINDOW_CLEAR_FILE" not in host.env
    finally:
        server.stop()
        end_endpoint(endpoint)


def test_session_hooks_render_listener_context_through_turns_hook_code(
        monkeypatch, turns_env):
    harness = HookHarness()
    endpoint = Endpoint(harness, registry=_registry(),
                        session_id=harness.session_id).open()
    server = serve_hooks(harness, endpoint)
    try:
        output = _ping(monkeypatch, server.address, "SessionStart",
                       {"session_id": "thread-1", "source": "startup"})
        assert json.loads(output)["hookSpecificOutput"] == {
            "hookEventName": "SessionStart", "additionalContext": "context at start",
        }
        output = _ping(monkeypatch, server.address, "UserPromptSubmit",
                       {"session_id": "thread-1"})
        assert json.loads(output)["hookSpecificOutput"]["additionalContext"] == \
            "context at prompt"
    finally:
        server.stop()
        end_endpoint(endpoint)


def test_stop_blocks_only_after_the_ping_prints_the_reason(monkeypatch, turns_env):
    harness = HookHarness()
    endpoint = Endpoint(harness, session_id=harness.session_id).open()
    server = serve_hooks(harness, endpoint)
    session = Session(endpoint.address, endpoint.session(), endpoint_dir=endpoint.dir)
    hold = session.handle_stops(lambda facts: "reply before stopping")
    harness.start_turn()
    try:
        output = _ping(monkeypatch, server.address, "Stop", {
            "session_id": "thread-1", "turn_id": harness.open_turn,
            "stop_hook_active": False,
        })
        assert json.loads(output) == {
            "decision": "block", "reason": "reply before stopping",
        }
        # A blocked Stop: the turn runs on, open to steers.
        assert endpoint.facts().turn_open and harness.ending == []

        hold.close()
        output = _ping(monkeypatch, server.address, "Stop", {
            "session_id": "thread-1", "turn_id": harness.open_turn,
        })
        assert output == ""
        # Stop asks whether the turn may end; it ends on Codex's turn/completed. An
        # unblocked answer marks it ending: still open, but it takes no more steers.
        assert endpoint.facts().turn_open and harness.settled == []
        assert harness.ending == [harness.open_turn]
        assert endpoint.ledger.open.ending
    finally:
        hold.close()
        server.stop()
        end_endpoint(endpoint)


def test_a_stop_listener_holds_codex_once_and_the_handler_answers_the_second_try(
        monkeypatch, turns_env):
    listener_calls = []
    handler_calls = []

    def answer(event):
        listener_calls.append((event.event, event.turn_id))
        return "write the hand-off"

    registry = listeners.Registry((listeners.Listener(
        "sample", frozenset({"stop"}), "sample:answer", _fn=answer,
    ),))
    harness = HookHarness()
    endpoint = Endpoint(harness, registry=registry,
                        session_id=harness.session_id).open()
    server = serve_hooks(harness, endpoint)
    session = Session(endpoint.address, endpoint.session(), endpoint_dir=endpoint.dir)
    hold = session.handle_stops(lambda facts: handler_calls.append(facts) or "handler")
    harness.start_turn()
    stop = {"session_id": "thread-1", "turn_id": harness.open_turn,
            "stop_hook_active": False}
    try:
        output = _ping(monkeypatch, server.address, "Stop", stop)
        assert json.loads(output) == {"decision": "block", "reason": "write the hand-off"}
        assert handler_calls == []
        # The second try ignores the listener's hold, and the handler still answers it.
        output = _ping(monkeypatch, server.address, "Stop",
                       {**stop, "stop_hook_active": True})
        assert json.loads(output) == {"decision": "block", "reason": "handler"}
        assert listener_calls == [("stop", harness.open_turn),
                                  ("stop", harness.open_turn)]
        assert [facts.stop_hook_active for facts in handler_calls] == [True]
    finally:
        hold.close()
        server.stop()
        end_endpoint(endpoint)


def test_an_interrupt_ping_closes_no_turn(monkeypatch, turns_env):
    harness = HookHarness()
    endpoint = Endpoint(harness, session_id=harness.session_id).open()
    server = serve_hooks(harness, endpoint)
    harness.start_turn()
    try:
        assert _ping(monkeypatch, server.address, "Interrupt", {
            "session_id": "thread-1", "turn_id": harness.open_turn,
        }) == ""
        assert endpoint.facts().turn_open and harness.settled == []
        assert harness.ending == []
    finally:
        server.stop()
        end_endpoint(endpoint)


def test_each_hook_is_hashed_and_must_be_trusted():
    argv, keys = codex_hooks.session_flags(
        ["/env/bin/moxi-turns-ping"], "/run/hooks.sock"
    )
    assert len(keys) == len(codex_hooks.EVENTS)
    assert argv.count("-c") == len(codex_hooks.EVENTS) + 1
    result = {"data": [{"hooks": [
        {"key": key, "enabled": True, "trustStatus": "trusted"} for key in keys
    ]}]}
    assert codex_hooks.trust_problem(result, keys) is None
    result["data"][0]["hooks"][0]["trustStatus"] = "untrusted"
    assert "not trusted" in codex_hooks.trust_problem(result, keys)


def test_hook_commands_carry_the_endpoints_event_budget():
    argv, _ = codex_hooks.session_flags(
        ["/env/bin/moxi-turns-ping"], "/run/hooks.sock",
        hold_wait_s=4, listen_wait_s=6, shell=SH,
    )
    commands = [argv[index + 1] for index, value in enumerate(argv[:-1]) if value == "-c"]
    joined = "\n".join(commands)
    assert "--wait-s 5 Stop" in joined
    assert "--wait-s 7 SessionStart" in joined
    assert "--wait-s 7 UserPromptSubmit" in joined
    assert "--wait-s 7 PostCompact" in joined
    assert "--wait-s 3 Interrupt" in joined
    # The session's prompt bound is baked into UserPromptSubmit's command alone.
    argv, keys = codex_hooks.session_flags(
        ["/env/bin/moxi-turns-ping"], "/run/hooks.sock",
        hold_wait_s=4, listen_wait_s=6, prompt_wait_s=9, shell=SH,
    )
    joined = "\n".join(argv[index + 1] for index, value in enumerate(argv[:-1])
                       if value == "-c")
    assert "--wait-s 10 UserPromptSubmit" in joined
    assert "--wait-s 7 SessionStart" in joined
    assert shlex.split(codex_hooks.command(
        ["ping"], "/run/hooks.sock", codex_hooks.EVENTS[0], 5, shell=SH,
    )) == ["ping", "--socket", "/run/hooks.sock", "--wait-s", "5",
           "SessionStart"]


def test_the_ping_refuses_the_old_wait_flags(capsys):
    for old in ("--wait-seconds", "--wait"):
        with pytest.raises(SystemExit) as exc:
            codex_hooks.main(["--socket", "/run/hooks.sock", "Stop", old, "5"])
        assert exc.value.code == 2
        assert f"unrecognized arguments: {old}" in capsys.readouterr().err


def test_holder_and_listener_may_answer_after_three_seconds(monkeypatch, turns_env):
    write_config(turns_env, "stop_handler.wait_ms = 4000\nlisten.wait_ms = 4000\n")

    def answer(event):
        time.sleep(3.05)
        return "late but in budget"

    registry = listeners.Registry((listeners.Listener(
        "slow", frozenset({"start"}), "slow:answer", _fn=answer,
    ),), order=("slow",))
    harness = HookHarness()
    endpoint = Endpoint(harness, registry=registry,
                        session_id=harness.session_id).open()
    server = serve_hooks(harness, endpoint)
    session = Session(endpoint.address, endpoint.session(), endpoint_dir=endpoint.dir)
    hold = session.handle_stops(lambda facts: (time.sleep(3.05), "hold in budget")[1])
    harness.start_turn()
    try:
        output = _ping(monkeypatch, server.address, "SessionStart",
                       {"session_id": "thread-1"}, "--wait-s", "5")
        assert json.loads(output)["hookSpecificOutput"]["additionalContext"] == \
            "late but in budget"
        output = _ping(monkeypatch, server.address, "Stop", {
            "session_id": "thread-1", "turn_id": harness.open_turn,
        }, "--wait-s", "5")
        assert json.loads(output)["reason"] == "hold in budget"
    finally:
        hold.close()
        server.stop()
        end_endpoint(endpoint)


def test_late_hook_answers_produce_no_context_or_block(monkeypatch, turns_env):
    write_config(turns_env, "stop_handler.wait_ms = 50\nlisten.wait_ms = 50\n")

    def answer(event):
        time.sleep(0.2)
        return "too late"

    registry = listeners.Registry((listeners.Listener(
        "slow", frozenset({"start"}), "slow:answer", _fn=answer,
    ),), order=("slow",))
    harness = HookHarness()
    endpoint = Endpoint(harness, registry=registry,
                        session_id=harness.session_id).open()
    server = serve_hooks(harness, endpoint)
    session = Session(endpoint.address, endpoint.session(), endpoint_dir=endpoint.dir)
    hold = session.handle_stops(lambda facts: (time.sleep(0.2), "too late")[1])
    harness.start_turn()
    try:
        assert _ping(monkeypatch, server.address, "SessionStart",
                     {"session_id": "thread-1"}, "--wait-s", "0.1") == ""
        assert _ping(monkeypatch, server.address, "Stop", {
            "session_id": "thread-1", "turn_id": harness.open_turn,
        }, "--wait-s", "0.1") == ""
        assert endpoint.facts().turn_open and harness.settled == []
        # No block came: unblocked. The ping gives up at its 0.1 s while the server may
        # still be answering (on a slow machine its 50 ms wait ends later), and the server
        # marks the turn ending as it answers, so the mark can come after the ping's return.
        wait_for(lambda: harness.ending, what="the unblocked Stop's ending mark")
        assert harness.ending == [harness.open_turn]
    finally:
        hold.close()
        server.stop()
        end_endpoint(endpoint)


def test_load_hooks_ask_listeners_but_leave_ready_to_the_accepted_load(
        monkeypatch, turns_env):
    import threading

    harness = HookHarness()
    endpoint = Endpoint(harness, registry=_registry(),
                        session_id=harness.session_id).open()
    server = serve_hooks(harness, endpoint)
    events = []
    session = Session(endpoint.address, endpoint.session(), endpoint_dir=endpoint.dir)
    watcher = threading.Thread(target=lambda: events.extend(session.watch()), daemon=True)
    watcher.start()
    time.sleep(0.2)
    try:
        for event, source in (("SessionStart", "startup"), ("SessionStart", "resume"),
                              ("SessionStart", "clear"), ("PostCompact", "auto")):
            output = _ping(monkeypatch, server.address, event,
                           {"session_id": "thread-1", "source": source})
            assert json.loads(output)["hookSpecificOutput"]["additionalContext"] == \
                "context at start"
        deadline = time.monotonic() + 2
        while len(events) < 2 and time.monotonic() < deadline:
            time.sleep(0.02)
        time.sleep(0.1)
        assert [e.source for e in events] == ["clear", "auto"]
    finally:
        server.stop()
        end_endpoint(endpoint)
        watcher.join(2)


def test_a_clear_the_host_ran_raises_no_second_ready_at_its_start(monkeypatch, turns_env):
    harness = HookHarness()
    harness.start_source = lambda source: "clear"
    harness.start_raised = lambda source: source == "clear"
    settled = []
    harness.mcp_ready = lambda: settled.append("mcp")
    endpoint = Endpoint(harness, registry=_registry(),
                        session_id=harness.session_id).open()
    server = serve_hooks(harness, endpoint)
    try:
        output = _ping(monkeypatch, server.address, "SessionStart",
                       {"session_id": "thread-1", "source": "startup"})
        assert json.loads(output)["hookSpecificOutput"]["additionalContext"] == \
            "context at start"
        assert endpoint.facts().ready is None and settled == []
    finally:
        server.stop()
        end_endpoint(endpoint)


# -- the two servers: the raw socket and moxi.ipc answer the Codex ping alike ------------

#: The cover rule the `PreToolUse` rows of the table carry: a deny guard over `Boom`.
BOOM_TABLE = codex_hooks.refuse_table([SimpleNamespace(
    calls=("Boom",), who="any", match=None, match_flags="", on_error="deny")])


class TableHarness(HookHarness):
    """A Codex host's hook adapter that records what each hook asks of it, in order."""

    def __init__(self):
        super().__init__()
        self.asked: list[tuple] = []
        self.unturned = True

    def foreign_hook(self, event, session_id):
        self.asked.append(("foreign_hook", event, session_id))

    def stop_facts(self, frame):
        self.asked.append(("stop_facts", frame.get("turn_id"),
                           frame.get("stop_hook_active")))
        return super().stop_facts(frame)

    def stop_answered(self, turn_id):
        self.asked.append(("stop_answered", turn_id))
        super().stop_answered(turn_id)

    def start_source(self, source):
        self.asked.append(("start_source", source))
        return source

    def start_raised(self, source):
        self.asked.append(("start_raised", source))
        return False

    def start_answered(self):
        self.asked.append(("start_answered",))
        self.unturned = False

    def guards_ready(self):
        self.asked.append(("guards_ready",))
        return []

    def mcp_ready(self):
        self.asked.append(("mcp_ready",))

    def on_compacted(self):
        self.asked.append(("on_compacted",))

    def place_prompt(self, turn_id, text):
        self.asked.append(("place_prompt", turn_id, text))
        return None, None, True

    def prompt_seen(self, turn_id, text, origin):
        self.asked.append(("prompt_seen", turn_id, text, origin))

    def pre_tool(self, frame):
        tool = frame.get("tool_name")
        self.asked.append(("pre_tool", tool, frame.get("tool_input")))
        if tool == "Boom":
            raise RuntimeError("the judge broke")
        return {"Read": {"context": "judged"}, "Bash": {"deny": "no pushes"}}.get(tool, {})

    def post_tool(self, frame):
        tool = frame.get("tool_name")
        self.asked.append(("post_tool", tool))
        if tool == "Boom":
            raise RuntimeError("the row broke")
        return {"Read": {"context": "after the read"}}.get(tool, {})


def _table_registry():
    def answer(event):
        if event.event == "stop":
            return "write the hand-off"
        if event.source == "clear":
            return None
        return f"context at {event.event}"

    return listeners.Registry((listeners.Listener(
        "sample", frozenset({"start", "prompt", "stop"}), "sample.module:answer",
        _fn=answer),), order=("sample",))


@pytest.fixture(params=["socket", "pipe"])
def either_server(request, monkeypatch, turns_env):
    """Make a host's hook server: `HookServer` on its socket, or `IpcHookServer` with
    the ping given its address on `--socket` as Codex's commands give it."""
    if request.param == "socket" and sys.platform == "win32":
        pytest.skip("Windows: Python has no AF_UNIX, so the raw socket server can't listen")
    if request.param == "pipe":
        use_ipc_hooks(monkeypatch)
    else:
        monkeypatch.setattr(codex_hooks, "answers_over_ipc", lambda: False)
    made = []

    def make(harness, registry=None):
        endpoint = Endpoint(harness, registry=registry or _table_registry(),
                            session_id=harness.session_id).open()
        server = serve_hooks(harness, endpoint)
        made.append((endpoint, server))
        return endpoint, server

    yield make
    for endpoint, server in made:
        server.stop()
        end_endpoint(endpoint)


def _run(monkeypatch, address, event, data, *extra):
    """The ping run once in this process: its exit code and what it printed."""
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(data)))
    out = io.StringIO()
    monkeypatch.setattr(sys, "stdout", out)
    code = codex_hooks.main(["--socket", address, event, *extra])
    return code, out.getvalue()


def _context_line(event, text):
    return ('{"hookSpecificOutput":{"hookEventName":"%s","additionalContext":"%s"}}\n'
            % (event, text))


def _deny_line(reason):
    return ('{"hookSpecificOutput":{"hookEventName":"PreToolUse",'
            '"permissionDecision":"deny","permissionDecisionReason":"%s"}}\n' % reason)


def _block_line(reason):
    return '{"decision":"block","reason":"%s"}\n' % reason


def _table(turn):
    """The table: each step's event, the hook's input, the ping's extra words, what it
    prints, and what the harness is asked, in order. `release` closes the stop handler."""
    me = "thread-1"
    pre = {"session_id": me, "turn_id": turn, "tool_use_id": "u1", "cwd": os.sep}
    return [
        ("SessionStart", {"session_id": me, "source": "startup"}, (),
         _context_line("SessionStart", "context at start"),
         [("start_source", "startup"), ("guards_ready",), ("start_answered",)]),
        ("SessionStart", {"session_id": me, "source": "clear"}, (), "",
         [("start_source", "clear"), ("start_raised", "clear"), ("guards_ready",),
          ("mcp_ready",), ("start_answered",)]),
        ("SessionStart", {"session_id": "thread-other", "source": "startup"}, (), "",
         [("foreign_hook", "SessionStart", "thread-other")]),
        ("UserPromptSubmit", {"session_id": me, "turn_id": turn, "prompt": "hello"}, (),
         _context_line("UserPromptSubmit", "context at prompt"),
         [("place_prompt", turn, "hello"), ("prompt_seen", turn, "hello", None)]),
        ("UserPromptSubmit", {"session_id": me, "turn_id": turn, "prompt": "task",
                              "agent_id": "sub-1"}, (), "", []),
        ("Stop", {"session_id": me, "turn_id": turn, "stop_hook_active": False}, (),
         _block_line("write the hand-off"), [("stop_facts", turn, False)]),
        ("Stop", {"session_id": me, "turn_id": turn, "stop_hook_active": True}, (),
         _block_line("handler"), [("stop_facts", turn, True)]),
        "release",
        ("Stop", {"session_id": me, "turn_id": turn, "stop_hook_active": True}, (), "",
         [("stop_facts", turn, True), ("stop_answered", turn)]),
        ("Interrupt", {"session_id": me, "turn_id": turn}, (), "", []),
        ("PostCompact", {"session_id": me}, ("--source", "compact"),
         _context_line("PostCompact", "context at start"),
         [("guards_ready",), ("mcp_ready",), ("on_compacted",)]),
        ("PreToolUse", {**pre, "tool_name": "Read", "tool_input": {"path": "a"}},
         ("--refuse-unanswered", BOOM_TABLE), _context_line("PreToolUse", "judged"),
         [("pre_tool", "Read", {"path": "a"})]),
        ("PreToolUse", {**pre, "tool_name": "Bash", "tool_input": {"command": "x"}},
         ("--refuse-unanswered", BOOM_TABLE), _deny_line("no pushes"),
         [("pre_tool", "Bash", {"command": "x"})]),
        ("PreToolUse", {**pre, "tool_name": "Glob", "tool_input": {}},
         ("--refuse-unanswered", BOOM_TABLE), "", [("pre_tool", "Glob", {})]),
        ("PreToolUse", {**pre, "session_id": "thread-other", "tool_name": "Read",
                        "tool_input": {}}, ("--refuse-unanswered", BOOM_TABLE), "",
         [("foreign_hook", "PreToolUse", "thread-other")]),
        ("PreToolUse", {**pre, "tool_name": "Boom", "tool_input": {}},
         ("--refuse-unanswered", BOOM_TABLE), _deny_line(codex_hooks.CANNOT_CHECK),
         [("pre_tool", "Boom", {})]),
        ("PostToolUse", {**pre, "tool_name": "Read", "tool_response": "r"}, (),
         _context_line("PostToolUse", "after the read"), [("post_tool", "Read")]),
        ("PostToolUse", {**pre, "tool_name": "Glob", "tool_response": "r"}, (), "",
         [("post_tool", "Glob")]),
        # A harness fault answers not-ok: nothing is printed.
        ("PostToolUse", {**pre, "tool_name": "Boom", "tool_response": "r"}, (), "",
         [("post_tool", "Boom")]),
    ]


def test_both_hook_servers_answer_the_codex_ping_alike(monkeypatch, either_server):
    harness = TableHarness()
    endpoint, server = either_server(harness)
    session = Session(endpoint.address, endpoint.session(), endpoint_dir=endpoint.dir)
    hold = session.handle_stops(lambda facts: "handler")
    harness.start_turn()
    try:
        for step in _table(harness.open_turn):
            if step == "release":
                hold.close()
                continue
            event, data, extra, printed, asked = step
            harness.asked.clear()
            code, out = _run(monkeypatch, server.address, event, data, *extra)
            # What a server runs once its answer is out has run by the next hook.
            with server._event_lock:
                pass
            assert (event, code, out, harness.asked) == (event, 0, printed, asked)
    finally:
        hold.close()


# -- the first start's mark ----------------------------------------------------------------

def test_the_first_starts_mark_clears_once_the_ping_has_the_answer(monkeypatch,
                                                                    either_server):
    harness = TableHarness()
    endpoint, server = either_server(harness)
    seen = []
    harness.place_prompt = lambda turn_id, text: (seen.append(harness.unturned)
                                                  or (None, None, True))
    _run(monkeypatch, server.address, "SessionStart",
         {"session_id": "thread-1", "source": "startup"})
    _run(monkeypatch, server.address, "UserPromptSubmit",
         {"session_id": "thread-1", "prompt": "next"})
    # Cleared before the next hook was answered.
    assert seen == [False]
    assert harness.asked.count(("start_answered",)) == 1


def test_a_client_that_dies_before_it_reads_the_start_leaves_the_mark(either_server):
    import threading

    harness = TableHarness()
    gate = threading.Event()
    entered = threading.Event()

    def held():
        entered.set()
        gate.wait(5)
        return []

    harness.guards_ready = held
    endpoint, server = either_server(harness)
    frame = {"event": "SessionStart", "session_id": "thread-1", "source": "startup"}
    if hook_asks.is_ipc(server):
        from moxi import ipc

        client = ipc.connect(server.address, timeout_s=3)
        client.hello(codex_hooks.HOOKS_VERSIONS)
        params = {"event": "SessionStart", "source": "startup",
                  "input": {"session_id": "thread-1", "source": "startup"}}
        asking = threading.Thread(target=lambda: _quietly(
            client.call, codex_hooks.HOOK_METHOD, params, timeout_s=5), daemon=True)
        asking.start()
        assert entered.wait(3)
        client.close()
    else:
        conn = protocol.connect(server.address, 3)
        conn.send(frame)
        assert entered.wait(3)
        conn.close()
    gate.set()
    # The server answered into a closed connection: the mark stays.
    time.sleep(0.3)
    with server._event_lock:
        pass
    assert harness.unturned and ("start_answered",) not in harness.asked


def _quietly(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except Exception:  # noqa: BLE001 - the test looks at the server, not this call
        return None


@pytest.fixture
def ipc_server(monkeypatch, turns_env):
    """A host's `IpcHookServer`, its address taken as a pipe."""
    use_ipc_hooks(monkeypatch)
    made = []

    def make(harness, registry=None):
        endpoint = Endpoint(harness, registry=registry or _table_registry(),
                            session_id=harness.session_id).open()
        server = serve_hooks(harness, endpoint)
        assert hook_asks.is_ipc(server)
        made.append((endpoint, server))
        return endpoint, server

    yield make
    for endpoint, server in made:
        server.stop()
        end_endpoint(endpoint)


def _asked_start(client):
    client.hello(codex_hooks.HOOKS_VERSIONS)
    return client.call(codex_hooks.HOOK_METHOD, {
        "event": "SessionStart", "source": "startup",
        "input": {"session_id": "thread-1", "source": "startup"}}, timeout_s=3)


def test_over_the_pipe_only_the_asking_connections_receipt_clears_the_mark(ipc_server):
    from moxi import ipc

    harness = TableHarness()
    endpoint, server = ipc_server(harness)
    with ipc.connect(server.address, timeout_s=3) as asker, \
            ipc.connect(server.address, timeout_s=3) as other:
        reply = _asked_start(asker)
        assert reply["receipt"] is True and set(reply) == {"ok", "line", "block", "receipt"}
        # Read, never acknowledged: the mark stays.
        time.sleep(0.2)
        assert harness.unturned
        # Another connection's word runs nothing.
        other.hello(codex_hooks.HOOKS_VERSIONS)
        assert other.call(codex_hooks.RECEIVED_METHOD, timeout_s=3) == {"ok": True}
        assert harness.unturned
        # The asker's word clears it, once.
        assert asker.call(codex_hooks.RECEIVED_METHOD, timeout_s=3) == {"ok": True}
        assert not harness.unturned
        assert asker.call(codex_hooks.RECEIVED_METHOD, timeout_s=3) == {"ok": True}
        assert harness.asked.count(("start_answered",)) == 1
    # A connection that read the answer and ended without a word leaves the mark.
    harness.unturned = True
    with ipc.connect(server.address, timeout_s=3) as asker:
        _asked_start(asker)
    time.sleep(0.2)
    assert harness.unturned and harness.asked.count(("start_answered",)) == 1
    assert server._waiting == {}


def test_the_receipt_runs_while_a_stop_holds_the_event_lock(ipc_server):
    import threading

    from moxi import ipc

    harness = TableHarness()
    endpoint, server = ipc_server(harness)
    session = Session(endpoint.address, endpoint.session(), endpoint_dir=endpoint.dir)
    gate = threading.Event()
    stopping = threading.Event()
    hold = session.handle_stops(lambda facts: (stopping.set(), gate.wait(10), "go on")[2])
    harness.start_turn()
    try:
        with ipc.connect(server.address, timeout_s=3) as asker:
            _asked_start(asker)
            stop = threading.Thread(target=lambda: hook_asks.ask(server, {
                "event": "Stop", "session_id": "thread-1", "turn_id": harness.open_turn,
                "stop_hook_active": True}, wait_s=15), daemon=True)
            stop.start()
            assert stopping.wait(5)              # the Stop holds the event lock now
            assert asker.call(codex_hooks.RECEIVED_METHOD, timeout_s=3) == {"ok": True}
            assert not harness.unturned
        gate.set()
        stop.join(10)
    finally:
        gate.set()
        hold.close()


@pytest.mark.parametrize("wall", ["wall", "no wall"])
@pytest.mark.parametrize("trouble", ["fails", "hangs"])
def test_a_receipt_that_fails_or_hangs_still_lets_the_ping_print(monkeypatch, ipc_server,
                                                                 wall, trouble):
    import threading

    if wall == "no wall":
        _no_wall(monkeypatch)
    elif not hasattr(signal, "SIGALRM"):
        pytest.skip("Windows: no SIGALRM, so the ping holds no wall there")
    harness = TableHarness()
    gate = threading.Event()

    def answered():
        if trouble == "fails":
            raise RuntimeError("the mark could not be cleared")
        gate.wait(10)

    harness.start_answered = answered
    endpoint, server = ipc_server(harness)
    try:
        (code, out), took = hook_asks.elapsed(
            _run, monkeypatch, server.address, "SessionStart",
            {"session_id": "thread-1", "source": "startup"}, "--wait-s", "2")
        assert code == 0 and out == _context_line("SessionStart", "context at start")
        assert took < 2 + MARGIN_S
        if trouble == "hangs":
            assert took >= codex_hooks.RECEIVED_WAIT_S * 0.9
    finally:
        gate.set()


#: How far past its wait a ping may end without the wall: its own steps, the print and
#: a loaded machine's scheduling.
MARGIN_S = 0.75


def _no_wall(monkeypatch):
    """Take the wall away, as Windows has none: no SIGALRM, so the ping's run arms none."""
    monkeypatch.delattr(signal, "SIGALRM", raising=False)


# -- the other hosts make no new call ------------------------------------------------------

class _NoMark(TableHarness):
    """A host with no first-start mark, as every host but Codex's."""

    start_answered = None


def test_an_answer_without_on_sent_keeps_todays_keys(ipc_server):
    endpoint, server = ipc_server(_NoMark())
    for params in ({"event": "SessionStart", "source": "startup",
                    "input": {"session_id": "thread-1"}},
                   {"event": "UserPromptSubmit", "input": {"session_id": "thread-1"}},
                   {"event": "Interrupt", "input": {"session_id": "thread-1"}},
                   {"event": "PostToolUse", "input": {"session_id": "thread-1",
                                                      "tool_name": "Read"}}):
        assert set(server.answer(params)) == {"ok", "line", "block"}
    assert set(server.answer({"event": "PreToolUse", "input": {
        "session_id": "other", "tool_name": "Read"}})) == {"ok", "line", "block", "foreign"}
    # Codex's first start carries the receipt; with no connection its mark waits on none.
    harness = TableHarness()
    endpoint, server = ipc_server(harness)
    assert set(server.answer({"event": "SessionStart", "source": "startup",
                              "input": {"session_id": "thread-1"}})) == \
        {"ok", "line", "block", "receipt"}
    assert harness.unturned and server._waiting == {}


# -- hook.holds through host_answers at a pipe's address --------------------------------

class HoldsHarness(TableHarness):
    """A host that holds `thread-1` and whose matcher names `Bash`."""

    def __init__(self, *, fault=False):
        super().__init__()
        self.fault = fault

    def answers_for(self, session_id, tool):
        if self.fault:
            raise RuntimeError("the host can't say")
        return session_id == "thread-1" and codex_hooks.selects("Bash", tool)


def _other_runtime(tmp_path):
    """A ping's own environment naming another runtime directory than this process's."""
    return {**os.environ, "MOXI_TURNS_RUNTIME_DIR": str(tmp_path / "elsewhere")}


def test_host_answers_asks_the_pipe_its_address_names(ipc_server, tmp_path):
    endpoint, server = ipc_server(HoldsHarness())
    env = {**_other_runtime(tmp_path), codex_hooks.HOST_ENV: server.address}
    call = {"session_id": "thread-1", "tool_name": "Bash"}
    assert codex_hooks.host_answers(call, env)
    assert not codex_hooks.host_answers({**call, "session_id": "thread-2"}, env)
    assert not codex_hooks.host_answers({**call, "tool_name": "apply_patch"}, env)
    endpoint, faulty = ipc_server(HoldsHarness(fault=True))
    assert not codex_hooks.host_answers(
        call, {**env, codex_hooks.HOST_ENV: faulty.address})


def test_host_answers_says_no_for_nobody_at_the_pipe(monkeypatch, turns_env):
    pipes = use_ipc_hooks(monkeypatch)
    nobody = protocol.address(codex_hooks.hooks_name("codex-000000000000"))
    assert nobody in pipes
    assert not codex_hooks.host_answers({"session_id": "thread-1", "tool_name": "Bash"},
                                        {codex_hooks.HOST_ENV: nobody})


#: The hello of `moxi.ipc`'s own server is answered at once; a host slow at it is stood
#: up on a raw Unix socket.
slow_hello = pytest.mark.skipif(
    not hasattr(socket, "AF_UNIX"),
    reason="Windows: Python has no AF_UNIX to stand up a host slow at its hello")


def _slow(name, delays, answers=None):
    """A host at the hook address for `name` that answers each method after its delay."""
    if "rpc.hello" in delays:
        return hook_asks.SlowHelloServer(protocol.address(codex_hooks.hooks_name(name)),
                                         delays, answers)
    slow = hook_asks.SlowServer(codex_hooks.hooks_name(name), delays)
    slow.answers = answers or {}
    return slow.start()


@pytest.mark.parametrize("delays", [
    pytest.param({"rpc.hello": None}, marks=slow_hello), {"hook.holds": None},
    pytest.param({"rpc.hello": 0.6, "hook.holds": 0.6}, marks=slow_hello)],
    ids=["hello", "call", "each step"])
def test_host_answers_holds_one_wait_for_every_step(monkeypatch, turns_env, delays):
    use_ipc_hooks(monkeypatch)
    slow = _slow("codex-slow00000000", delays)
    try:
        answered, took = hook_asks.elapsed(
            codex_hooks.host_answers, {"session_id": "thread-1", "tool_name": "Bash"},
            {codex_hooks.HOST_ENV: slow.address})
        assert not answered
        assert took < codex_hooks.HOLDS_WAIT_S + MARGIN_S
    finally:
        slow.stop()


def test_the_user_level_hook_judges_a_call_the_pipes_host_doesnt_hold(
        ipc_server, tmp_path, turns_env):
    from moxi_turns import guards_ping

    write_config(turns_env, "[guards]\nremoval = true\n")
    endpoint, server = ipc_server(HoldsHarness())
    env = {**_other_runtime(tmp_path), codex_hooks.HOST_ENV: server.address}
    call = {"tool_name": "Bash", "tool_input": {"command": "cd /tmp/x && rm -rf *"},
            "tool_use_id": "u1", "cwd": os.sep}

    def ping(session_id):
        out = io.StringIO()
        guards_ping.run("codex", stream=io.StringIO(json.dumps(
            {**call, "session_id": session_id})), out=out, env=env)
        return out.getvalue().strip() or None

    # The host holds this thread and names the tool: it judges, so this hook passes.
    assert ping("thread-1") is None
    # Another thread: this hook judges it itself.
    assert json.loads(ping("thread-2"))["hookSpecificOutput"]["permissionDecision"] \
        == "deny"


def test_the_ping_takes_the_pipes_address_from_its_command_line(monkeypatch, ipc_server,
                                                                tmp_path):
    harness = TableHarness()
    endpoint, server = ipc_server(harness)
    address = server.address
    # Codex runs the hook with the session's saved environment, which may name another
    # runtime directory than the host's.
    monkeypatch.setenv("MOXI_TURNS_RUNTIME_DIR", str(tmp_path / "elsewhere"))
    assert _run(monkeypatch, address, "SessionStart",
                {"session_id": "thread-1", "source": "startup"}) == \
        (0, _context_line("SessionStart", "context at start"))
    assert not harness.unturned


# -- --refuse-unanswered over the pipe ----------------------------------------------------

def _refused():
    return _deny_line(codex_hooks.CANNOT_CHECK)


def _covered_and_not(monkeypatch, address, *extra):
    """The ping's output for a call `BOOM_TABLE` covers and for one it doesn't."""
    words = ("--refuse-unanswered", BOOM_TABLE, "--wait-s", "1", *extra)
    pre = {"session_id": "thread-1", "turn_id": "t", "tool_use_id": "u1", "cwd": os.sep}
    covered = _run(monkeypatch, address, "PreToolUse",
                   {**pre, "tool_name": "Boom", "tool_input": {}}, *words)
    loose = _run(monkeypatch, address, "PreToolUse",
                 {**pre, "tool_name": "Glob", "tool_input": {}}, *words)
    return covered, loose


@pytest.mark.parametrize("wall", ["wall", "no wall"])
@pytest.mark.parametrize("case", ["dead host", "host fault", "never answers"])
def test_an_unanswered_ping_over_the_pipe_refuses_only_a_covered_call(
        monkeypatch, ipc_server, case, wall):
    if wall == "no wall":
        _no_wall(monkeypatch)
    elif not hasattr(signal, "SIGALRM"):
        pytest.skip("Windows: no SIGALRM, so the ping holds no wall there")
    slow = None
    if case == "dead host":
        endpoint, server = ipc_server(TableHarness())
        address = server.address
        server.stop()
    elif case == "host fault":
        harness = TableHarness()
        harness.pre_tool = lambda frame: (_ for _ in ()).throw(RuntimeError("boom"))
        endpoint, server = ipc_server(harness)
        address = server.address
    else:
        slow = _slow("codex-mute000000000", {"hook": None})
        address = slow.address
    try:
        (covered, loose), took = hook_asks.elapsed(_covered_and_not, monkeypatch, address)
        assert covered == (0, _refused()) and loose == (0, "")
        assert took < 2 * (1 + MARGIN_S)
    finally:
        if slow is not None:
            slow.stop()


def test_a_table_that_doesnt_read_refuses_over_the_pipe(monkeypatch, turns_env):
    pipes = use_ipc_hooks(monkeypatch)
    nobody = protocol.address(codex_hooks.hooks_name("codex-000000000000"))
    assert nobody in pipes
    code, out = _run(monkeypatch, nobody, "PreToolUse",
                     {"session_id": "thread-1", "tool_name": "Glob", "tool_input": {}},
                     "--refuse-unanswered", "not base64 of a table", "--wait-s", "1")
    assert (code, out) == (0, _refused())


# -- one deadline for the whole ping ----------------------------------------------------

@pytest.mark.parametrize("delays", [
    pytest.param({"rpc.hello": 1.4, "hook": 1.4}, marks=slow_hello),
    pytest.param({"rpc.hello": 0.6, "hook": 0.6, "hook.received": 2}, marks=slow_hello),
    pytest.param({"rpc.hello": None}, marks=slow_hello),
    {"hook": 1.2, "hook.received": 2}],
    ids=["hello and call", "every step", "hello never", "call and receipt"])
def test_a_ping_slow_at_each_step_ends_by_its_wait_without_the_wall(monkeypatch, turns_env,
                                                                    delays):
    _no_wall(monkeypatch)
    use_ipc_hooks(monkeypatch)
    slow = _slow("codex-slow11111111", delays, {
        "hook": {"ok": True, "line": None, "block": False, "receipt": True}})
    try:
        (code, out), took = hook_asks.elapsed(
            _run, monkeypatch, slow.address, "PreToolUse",
            {"session_id": "thread-1", "tool_name": "Boom", "tool_input": {}},
            "--refuse-unanswered", BOOM_TABLE, "--wait-s", "1.5")
        # Answered in time it prints the (empty) answer; else the covered call is refused.
        assert (code, out) == (0, "" if "hook.received" in delays else _refused())
        assert took < 1.5 + MARGIN_S
    finally:
        slow.stop()


# -- the host's one address ---------------------------------------------------------------

def _words_after(command, flag):
    words = codex_shell.split_command(command)
    return words[words.index(flag) + 1]


def _attached(turns_env, **kwargs):
    """A Codex host on fakes, attached and started, with a deny guard over `Bash`, and
    the environment its app-server was given."""
    from test_codex_tool_hooks import found, host, runner

    seen = {}

    def before_open(harness):
        factory = harness._app_server_factory

        def made(socket_path, **app):
            seen.update(app)
            return factory(socket_path, **app)

        harness._app_server_factory = made

    endpoint, harness, app = host(turns_env, guards=runner(found(
        "t.strict", {"codex": ["Bash"]}, deny="no pushes", on_error="deny")),
        before_open=before_open, **kwargs)
    return endpoint, harness, seen


def _hook_commands(harness_argv):
    from test_codex_tool_hooks import hook_groups

    groups = hook_groups(harness_argv)["groups"]
    return {event: group[0]["hooks"][0]["command"] for event, group in groups.items()}


def test_on_the_pipe_the_commands_env_and_server_carry_one_address(monkeypatch,
                                                                   turns_env):
    pipes = use_ipc_hooks(monkeypatch)
    endpoint, harness, seen = _attached(turns_env)
    try:
        address = harness.hook_address
        assert address == protocol.address(codex_hooks.hooks_name(endpoint.name))
        assert address in pipes and isinstance(address, str)
        assert hook_asks.is_ipc(harness.hook_server)
        assert harness.hook_server.address == address
        assert seen["env"][codex_hooks.HOST_ENV] == address
        commands = _hook_commands(seen["argv"])
        assert set(commands) == {*codex_hooks.EVENT_NAMES, "PreToolUse"}
        assert {_words_after(c, "--socket") for c in commands.values()} == {address}
        # The host answers there.
        assert hook_asks.ask(harness.hook_server, {
            "event": "PreToolUse", "session_id": "thread-1", "tool_name": "Bash",
            "tool_input": {}})["deny"] == "no pushes"
    finally:
        end_endpoint(endpoint)


@pytest.mark.skipif(sys.platform == "win32",
                    reason="Windows: the host answers its hooks at a pipe, not a socket")
def test_on_the_socket_the_flags_and_trust_are_the_socket_paths(monkeypatch, turns_env):
    monkeypatch.setattr(codex_hooks, "answers_over_ipc", lambda: False)
    endpoint, harness, seen = _attached(turns_env)
    try:
        path = codex_hooks.hooks_socket(endpoint.dir)
        assert harness.hook_address == str(path) == harness.hook_server.address
        assert harness.hook_server.socket_path == path
        assert seen["env"][codex_hooks.HOST_ENV] == str(path)
        commands = _hook_commands(seen["argv"])
        assert {_words_after(c, "--socket") for c in commands.values()} == {str(path)}
        # The flags and their trust are what the socket's `Path` gives, byte for byte.
        flags, keys = codex_hooks.session_flags(
            ["/env/bin/moxi-turns-ping"], path, hold_wait_s=endpoint.stop_bound_s,
            listen_wait_s=endpoint.listen_wait_s, prompt_wait_s=endpoint.prompt_wait_s,
            pre_matcher="Bash", guard_wait_s=harness._guard_wait_ms / 1000,
            refuse=codex_hooks.refuse_table(harness.guards.entries),
            after_tool=False, after_wait_s=endpoint.after_tool_wait_s)
        assert [w for w in seen["argv"] if w.startswith("hooks.")] == \
            [w for w in flags if w.startswith("hooks.")]
        assert harness.hook_keys == keys
    finally:
        end_endpoint(endpoint)


#: A pipe's address as the host makes one on Windows.
PIPE = "\\\\.\\pipe\\moxi-turns-codex-0123456789ab-hooks-01234567-89abcdef"


@pytest.mark.parametrize("shell", [
    codex_shell.HookShell(codex_shell.POWERSHELL, "pwsh", ("-NoProfile", "-Command")),
    codex_shell.HookShell(codex_shell.POWERSHELL, "powershell.exe",
                          ("-NoProfile", "-Command")),
    codex_shell.HookShell(codex_shell.CMD, "cmd.exe", ("/c",))],
    ids=["pwsh", "windows powershell", "cmd"])
def test_a_pipes_address_is_one_word_in_each_windows_shell(shell):
    for event in (*codex_hooks.EVENTS, codex_hooks.PRE_TOOL):
        command = codex_hooks.command(["C:\\Users\\you\\moxi-turns-ping.exe"], PIPE, event,
                                      refuse=BOOM_TABLE, shell=shell)
        words = codex_shell.split_command(command, windows=True)
        assert words[words.index("--socket") + 1] == PIPE
    pwsh = codex_shell.HookShell(codex_shell.POWERSHELL, "pwsh", ("-NoProfile", "-Command"))
    if shell.program == "pwsh":
        flags, keys = codex_hooks.session_flags(["C:\\moxi\\moxi-turns-ping.exe"], PIPE,
                                                pre_matcher="Bash", refuse=BOOM_TABLE,
                                                shell=pwsh)
        assert len(keys) == len(codex_hooks.EVENTS) + 1
        assert sum(PIPE in word for word in flags) == len(keys)


def test_a_registered_hook_command_run_by_the_shell_reaches_the_host(turns_env):
    """The command a launch registers, with the installed ping, run through the shell
    Codex runs hooks with: the raw socket and `sh` here, the pipe and PowerShell on
    Windows."""
    from moxi.paths import script

    from test_codex_tool_hooks import ArgvAppServer, PathClient, found, pre, runner

    made = []
    harness = CodexHarness(
        turns_env, window=False, app_server_factory=ArgvAppServer,
        client_factory=lambda **kw: made.append(PathClient(harness, **kw)) or made[-1],
        guards=runner(found("t.strict", {"codex": ["Bash"]}, deny="no pushes",
                            on_error="deny")))
    endpoint = Endpoint(harness, session_id=None).open()
    harness.start()
    command = _hook_commands(harness.app_server.argv)["PreToolUse"]
    shell = codex_shell.hook_shell()
    assert codex_shell.split_command(command)[0] == str(script("moxi-turns-ping"))
    assert _words_after(command, "--socket") == harness.hook_address
    call = json.dumps(pre("Bash", {"command": "git push"}))

    def run():
        ran = codex_shell.run_command(command, shell, stdin=call, timeout_s=60,
                                      env=os.environ)
        assert ran.error is None and ran.returncode == 0, ran
        return ran.stdout

    try:
        assert run() == _deny_line("no pushes")
    finally:
        end_endpoint(endpoint)
    # The host is gone: the call a deny guard covers is refused.
    assert run() == _refused()


# -- a PreToolUse past the message cap ------------------------------------------------------

def test_a_pre_tool_ask_past_the_cap_counts_as_unanswered_over_the_socket_flag(
        monkeypatch, ipc_server):
    harness = TableHarness()
    endpoint, server = ipc_server(harness)
    big = {"command": "x" * codex_hooks.IO_MAX_BYTES}
    call = {"session_id": "thread-1", "tool_use_id": "u1", "tool_input": big}
    # Given the address (`--socket`), as Codex's commands give it: never sent without its
    # input, so a covered call is refused and any other passes.
    assert _run(monkeypatch, server.address, "PreToolUse", {**call, "tool_name": "Boom"},
                "--refuse-unanswered", BOOM_TABLE) == (0, _refused())
    assert _run(monkeypatch, server.address, "PreToolUse", {**call, "tool_name": "Read"},
                "--refuse-unanswered", BOOM_TABLE) == (0, "")
    assert harness.asked == []
    # By name (`--hooks`), as the other hosts' commands give it, the input is dropped and
    # the call asked about with `tool_io_dropped`.
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({**call, "tool_name": "Read"})))
    out = io.StringIO()
    monkeypatch.setattr(sys, "stdout", out)
    assert codex_hooks.main(["PreToolUse", "--hooks", server.name]) == 0
    assert out.getvalue() == _context_line("PreToolUse", "judged")
    assert harness.asked == [("pre_tool", "Read", None)]
