"""turns' OpenCode wires: what the host says to each major version's server."""

from __future__ import annotations

import re

from moxi_turns import opencode, opencode_host, opencode_server
from moxi_turns.opencode_wire import Wire1, context_of, idle_from_status, mint_message_id


def test_wire1_is_opencode_1s_serve_and_attach():
    assert Wire1.serve_argv("/x/opencode") == opencode_server.serve_argv("/x/opencode")
    assert Wire1.serve_argv("/x/opencode") == [
        "/x/opencode", "serve", "--hostname", "127.0.0.1", "--port", "0", "--print-logs",
        "--log-level", "INFO"]
    assert Wire1.window_argv("/x/opencode", "http://127.0.0.1:1", "ses_1") == [
        "/x/opencode", "attach", "http://127.0.0.1:1", "--session", "ses_1"]
    assert opencode_host.window_argv("/x/opencode", "u", "s") == Wire1.window_argv(
        "/x/opencode", "u", "s")


def test_wire1_gives_the_session_request_of_a_create_a_resume_and_a_fork():
    assert Wire1.session_request(resume=None, fork=None) == (
        "creating the session", "POST", "/session", {})
    assert Wire1.session_request(resume="ses_a", fork=None) == (
        "loading session ses_a", "GET", "/session/ses_a", None)
    assert Wire1.session_request(resume=None, fork="ses_b") == (
        "forking session ses_b", "POST", "/session/ses_b/fork", {})


def test_wire1_routes_and_bodies():
    w = Wire1()
    assert (w.status, w.events, w.health) == ("/session/status", "/event",
                                              "/global/health")
    assert w.prompt("s") == "/session/s/prompt_async"
    assert w.prompt_body("m", "hi") == {"messageID": "m",
                                        "parts": [{"type": "text", "text": "hi"}]}
    assert w.no_reply_body("m", "hi")["noReply"] is True
    assert w.permission_reply("r", "once") == ("/permission/r/reply", {"reply": "once"})
    assert w.question_reject("q") == ("/question/q/reject", None)
    assert w.silence == 30.0


def test_the_harness_speaks_wire1_and_can_what_it_can(tmp_path):
    h = opencode.OpenCodeHarness(tmp_path)
    assert isinstance(h.wire, Wire1)
    assert h.can == Wire1.can


def test_the_moved_readers_read_as_before():
    assert idle_from_status(200, {}, "s") and not idle_from_status(500, {}, "s")
    assert idle_from_status(200, {"s": {"type": "idle"}}, "s")
    assert not idle_from_status(200, {"s": {"type": "busy"}}, "s")
    assert context_of({"tokens": {"input": 3, "cache": {"read": 2, "write": 1}}}) == 6
    assert context_of({"tokens": {}}) is None
    assert re.fullmatch(r"msg_[0-9a-f]{12}[0-9A-Za-z]{14}", mint_message_id())
