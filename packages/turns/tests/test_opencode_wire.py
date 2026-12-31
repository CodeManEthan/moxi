"""turns' OpenCode wires: what the host says to each major version's server."""

from __future__ import annotations

import os
import re
import subprocess
import sys
import time

import pytest

from moxi_dev.testing import PROC_WAIT_S
from moxi_turns import opencode, opencode_host, opencode_server
from moxi_turns.opencode_wire import (Wire1, Wire2, context_of, idle_from_status,
                                      mint_message_id, wire_for)
from test_opencode_host import World, host  # noqa: F401 -- the fixture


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


# -- the version and the refusals ----------------------------------------------------------

WAY_ON = "Install a 2.x: npm install -g @opencode/cli@2"


@pytest.mark.parametrize(("text", "wire"), [
    ("1.19.6", Wire1),
    ("1.18.34 (fake)", Wire1),
    ("opencode v2.4.3", Wire2),
    ("opencode v2.7.0", Wire2),
    ("opencode v2.31.4", Wire2),     # a 2.x the host was never tried on runs
])
def test_the_wire_is_picked_by_the_major_number(text, wire):
    picked = opencode.pick_wire("/x/opencode", text)
    assert type(picked) is wire and picked.major == wire.major


@pytest.mark.parametrize("text", ["opencode v3.0.0", "0.9.1"])
def test_an_unknown_major_is_refused_with_its_version_and_the_way_on(text):
    with pytest.raises(opencode.OpenCodeRefused) as refused:
        opencode.pick_wire("/x/opencode", text)
    number = opencode.version_number(text)
    assert str(refused.value) == (f"turns can't run OpenCode {number}; it runs 1.x and "
                                  f"2.x. {WAY_ON}")


@pytest.mark.parametrize(("text", "said"), [
    (None, "it printed nothing"),
    ("opencode dev", "it printed 'opencode dev'"),
])
def test_an_unreadable_version_is_refused_with_what_it_printed(text, said):
    with pytest.raises(opencode.OpenCodeRefused) as refused:
        opencode.pick_wire("/path/opencode", text)
    assert str(refused.value) == f"/path/opencode didn't say its version; {said}. {WAY_ON}"


@pytest.mark.parametrize(("done", "said"), [
    (subprocess.CompletedProcess([], 3, b"", b"Error: no such module\nat load\n"),
     "it exited 3 and printed:\n  Error: no such module\n  at load"),
    (subprocess.CompletedProcess([], 1, b"", b""), "it exited 1 and printed nothing"),
    (subprocess.CompletedProcess([], 2, b"usage\n" + b"x" * 300 + b"\n", b"bad\n"),
     "it exited 2 and printed:\n  usage\n  " + "x" * 200 + "\n  bad"),
    (subprocess.TimeoutExpired("opencode", 10), "it did not end within 10 s"),
    (FileNotFoundError("no such file"), "it could not be started (no such file)"),
], ids=["stderr", "nothing", "cut", "timed-out", "not-started"])
def test_a_version_that_fails_is_refused_with_what_it_printed_and_its_exit(
        turns_env, tmp_path, monkeypatch, done, said):
    from moxi import proc as moxi_proc

    def run(argv, **_kwargs):
        assert argv[1:] == ["--version"]
        if isinstance(done, BaseException):
            raise done
        return done

    monkeypatch.setattr(moxi_proc, "run", run)
    world = World(tmp_path)
    h = opencode.OpenCodeHarness(tmp_path, binary="/x/opencode",
                                 server_factory=world.factory)
    with pytest.raises(opencode.OpenCodeRefused) as refused:
        opencode._run(h)
    assert str(refused.value) == f"/x/opencode didn't say its version; {said}. {WAY_ON}"
    assert world.made == 0
    assert opencode.version_text("/x/opencode") is None      # the doctor row's reader


@pytest.mark.parametrize("text", ["opencode v3.0.0", None])
def test_a_refused_version_starts_no_server(turns_env, tmp_path, text):
    world = World(tmp_path)
    read = []
    h = opencode.OpenCodeHarness(tmp_path, binary="/x/opencode",
                                 server_factory=world.factory,
                                 version=lambda binary: read.append(binary) or text)
    with pytest.raises(opencode.OpenCodeRefused, match=re.escape(WAY_ON)):
        opencode._run(h)
    assert read == ["/x/opencode"] and world.made == 0


def test_on_opencode_2_the_harness_names_its_store_and_offers_no_clear_or_compact(tmp_path):
    h = opencode.OpenCodeHarness(tmp_path, version=lambda _binary: "opencode v2.7.0")
    assert h.cache_store is None
    h._pick_wire("/x/opencode")
    assert isinstance(h.wire, Wire2) and h.version == "2.7.0"
    assert h.cache_store == "opencode-2"
    assert {"clear", "compact"}.isdisjoint(h.can) and "deliver" in h.can
    one = opencode.OpenCodeHarness(tmp_path, version=lambda _binary: "1.19.6")
    one._pick_wire("/x/opencode")
    assert one.cache_store is None and one.can == Wire1.can


def test_wire2_speaks_opencode_2s_serve_window_and_health():
    assert Wire2.serve_argv("/x/opencode") == [
        "/x/opencode", "serve", "--hostname", "127.0.0.1", "--port", "0", "--print-logs",
        "--log-level", "info"]
    assert Wire2.window_argv("/x/opencode", "http://127.0.0.1:1", "ses_1") == [
        "/x/opencode", "--server", "http://127.0.0.1:1", "--session", "ses_1"]
    assert (Wire2.health, Wire2.silence) == ("/api/info", 45.0)
    assert Wire2.session_request(resume="s", fork=None)[1:3] == ("GET", "/api/session/s")
    assert wire_for(3) is None and wire_for(None) is None


def test_a_major_that_changed_at_a_restart_ends_the_session(host):
    s, h, world = host()
    h._version = lambda _binary: "opencode v2.7.0"
    world.servers[-1].kill()
    deadline = time.monotonic() + PROC_WAIT_S
    while h.endpoint.gone_reason is None and time.monotonic() < deadline:
        time.sleep(0.05)
    assert h.endpoint.gone_reason == (
        "/x/opencode is OpenCode 2.7.0 now, a major version other than the 1.19.6 this "
        "session started on; start the session again")
    assert len(world.servers) == 1


def _exits_saying_its_password(binary, *, env, cwd, on_line=None, argv=None):
    script = ("import os, sys\n"
              "print('starting with ' + os.environ['OPENCODE_SERVER_PASSWORD'])\n"
              "print('Error: the port is taken', file=sys.stderr)\n"
              "sys.exit(3)\n")
    return opencode_server.Server(binary, env=env, cwd=cwd, on_line=on_line,
                                  argv=[sys.executable, "-c", script])


def test_a_server_that_exits_before_it_listens_shows_its_last_lines_masked(turns_env,
                                                                           tmp_path):
    h = opencode.OpenCodeHarness(tmp_path, binary="/x/opencode",
                                 server_factory=_exits_saying_its_password,
                                 version=lambda _binary: "1.19.6")
    with pytest.raises(opencode.OpenCodeOffline) as failed:
        opencode._run(h)
    text = str(failed.value)
    assert text.startswith("the OpenCode 1.19.6 server never said where it listens "
                           "(exit 3); its last lines:\n")
    assert "starting with ***" in text and "Error: the port is taken" in text
    assert h.password not in text


def test_the_server_keeps_its_last_lines_with_the_password_masked(tmp_path):
    env = dict(os.environ, OPENCODE_SERVER_PASSWORD="pw-secret-1", OPENCODE_PASSWORD="pw-2")
    script = ("for n in range(30): print(f'line {n} pw-secret-1 pw-2')\n")
    seen = []
    server = opencode_server.Server("/x/opencode", env=env, cwd=str(tmp_path),
                                    on_line=seen.append, log_path=tmp_path / "s.log",
                                    argv=[sys.executable, "-c", script]).start()
    assert server.wait_listening(PROC_WAIT_S) is None
    deadline = time.monotonic() + PROC_WAIT_S
    while len(seen) < 30 and time.monotonic() < deadline:
        time.sleep(0.02)
    assert list(server.last_lines) == [f"line {n} *** ***" for n in range(10, 30)]
    assert all("pw-" not in line for line in seen)
    logged = (tmp_path / "s.log").read_text()
    assert "pw-" not in logged and "line 29 *** ***" in logged


def test_the_basic_token_and_a_password_cut_by_a_lines_end_are_masked(tmp_path):
    import base64

    env = dict(os.environ, OPENCODE_SERVER_PASSWORD="pw-secret-1")
    token = base64.b64encode(b"opencode:pw-secret-1").decode()
    script = (f"print('authorization: Basic {token}')\n"
              "print('cut pw-sec')\nprint('ret-1 there', flush=True)\n")
    seen = []
    server = opencode_server.Server("/x/opencode", env=env, cwd=str(tmp_path),
                                    on_line=seen.append,
                                    argv=[sys.executable, "-c", script]).start()
    assert server.wait_listening(PROC_WAIT_S) is None
    text = "\n".join(server.last_lines)
    assert token not in text and "pw-sec" not in text and "ret-1" not in text
    assert "authorization: Basic ***" in text and "cut *** there" in text
    assert all(token not in line for line in seen)


def test_a_later_page_of_messages_carries_its_cursor_alone_quoted():
    assert Wire2.messages("ses_1") == "/api/session/ses_1/message?order=desc&limit=100"
    assert Wire2.messages("ses_1", cursor="a+b/c=") == (
        "/api/session/ses_1/message?limit=100&cursor=a%2Bb%2Fc%3D")


# -- OpenCode 2's report -------------------------------------------------------------------

def test_the_database_is_the_db_line_of_debug_paths():
    from moxi_turns.opencode_wire import database_of

    assert database_of("home  /h\ndb    /h/data/opencode.db\nlog /h/log\n") == \
        "/h/data/opencode.db"
    assert database_of("db C:\\Users\\a b\\opencode.db\r\n") == "C:\\Users\\a b\\opencode.db"
    assert database_of("home /h\n") is None
    assert database_of("db\n") is None
    assert database_of(None) is None


def test_the_default_agent_is_build_unless_the_last_document_naming_one_says_else():
    from moxi_turns.opencode_wire import default_agent_2

    doc = {"type": "document", "path": "/p", "info": {}}
    assert default_agent_2([]) == "build"
    assert default_agent_2([doc]) == "build"
    named = [{**doc, "info": {"default_agent": "a"}}, {"type": "directory", "path": "/d"},
             {**doc, "info": {"default_agent": "b"}}, doc]
    assert default_agent_2(named) == "b"
    assert default_agent_2([{**doc, "info": {"default_agent": 3}}]) is None
    assert default_agent_2({"agent": {}}) is None


def test_the_default_agents_model_reads_from_the_agents_list():
    from moxi_turns.opencode_wire import agent_model_2

    build = {"id": "build", "mode": "primary", "hidden": False,
             "model": {"id": "m", "providerID": "p"}}
    assert agent_model_2([build], []) == {"agent": "build", "model": "p/m"}
    assert agent_model_2([{**build, "model": None}], []) == {"agent": "build", "model": None}
    assert agent_model_2([{k: v for k, v in build.items() if k != "model"}], []) == {
        "agent": "build", "model": None}
    assert agent_model_2([{**build, "mode": "all"}], [])["agent"] == "build"
    for bad in ([{**build, "mode": "subagent"}], [{**build, "hidden": True}], [],
                [build, build], [{**build, "model": {"id": "m"}}],
                [{**build, "model": "p/m"}], None):
        assert agent_model_2(bad, []) is None
    assert agent_model_2([build], None) is None
