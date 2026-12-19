"""Moxi's MCP servers on ACP session calls, the bridge, and the doctor's MCP row."""

from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import threading
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from moxi_turns import additions, doctor
from moxi_turns.acp import mcp
from moxi_turns.acp.host import launch
from moxi_turns.acp.profiles import Mcp
from moxi_turns.acp.profiles import test_profile as make_test_profile
from moxi_turns.additions import Contributor, Group, McpServer
from moxi_turns.harness import CommandRequest


FAKE = Path(__file__).with_name("fake_acp_agent.py")
SECRET = "s3cret-value"
BRIDGE = "/opt/moxi/bin/moxi-turns-mcp-bridge"
SERVERS = {"comms": McpServer("http://127.0.0.1:9/mcp", "MX_TOKEN"),
           "open": McpServer("http://127.0.0.1:9/open")}


def _profile(**kwargs):
    return replace(make_test_profile((sys.executable, str(FAKE))), mcp=Mcp(**kwargs))


def test_each_server_takes_the_first_path_its_harness_offers():
    http = {"mcpCapabilities": {"http": True}}
    bridged = mcp.plan(_profile(), SERVERS, {}, bridge=BRIDGE)
    assert bridged.paths() == {"comms": "bridge", "open": "bridge"}
    assert bridged.carried[0].entry == {
        "name": "comms", "command": BRIDGE, "env": [],
        "args": ["--url", "http://127.0.0.1:9/mcp", "--token-env", "MX_TOKEN"]}
    assert mcp.plan(_profile(), SERVERS, http, bridge=BRIDGE).paths()["open"] == "direct"

    def reference(name, spec):
        return {"type": "http", "name": name, "url": spec.url,
                "headers": [{"name": "Authorization", "value": f"Bearer ${{{spec.token_env}}}"}]
                } if spec.token_env else None

    assert mcp.plan(_profile(reference=reference), SERVERS, http,
                    bridge=BRIDGE).paths() == {"comms": "reference", "open": "direct"}

    stdin_http = mcp.plan(_profile(bridge=False, stdin=True), SERVERS, http, bridge=None)
    stdin_bridge = mcp.plan(_profile(bridge=False, stdin=True), SERVERS, {}, bridge=BRIDGE)
    skipped = mcp.plan(_profile(bridge=False), SERVERS, {}, bridge=BRIDGE)
    assert stdin_http.paths()["comms"] == stdin_bridge.paths()["comms"] == "stdin"
    assert skipped.paths() == {"comms": "skipped", "open": "bridge"}
    assert "'comms' skipped on Test ACP" in skipped.notes[0]
    assert "not installed" in mcp.plan(_profile(), SERVERS, {}, bridge=None).notes[0]

    env = {"MX_TOKEN": SECRET}
    header = stdin_http.servers(env)[0]
    assert header["headers"] == [{"name": "Authorization", "value": f"Bearer {SECRET}"}]
    assert stdin_bridge.servers(env)[0]["env"] == [{"name": "MX_TOKEN", "value": SECRET}]
    assert SECRET not in json.dumps([c.entry for c in stdin_http.carried])
    assert SECRET not in json.dumps(bridged.servers(env))
    assert [s["name"] for s in stdin_http.servers({})] == ["open"]
    assert [s["name"] for s in skipped.servers(env)] == ["open"]


def test_acp_servers_keeps_the_launch_rules_and_leaves_tool_rules_out(monkeypatch):
    def comms(_request):
        return additions.Contribution(
            mcp_servers={"comms": McpServer("http://127.0.0.1:9/mcp", "MX_TOKEN"),
                         "Bad": McpServer("http://127.0.0.1:9/x")},
            tool_permissions={"test-acp": ("mcp__comms__send",)})

    monkeypatch.setattr(additions, "load",
                        lambda: Group((Contributor("comms", comms),)))
    servers, notes = additions.acp_servers("test-acp", cwd="/", env={"MX_TOKEN": "x"})
    assert list(servers) == ["comms"]
    assert any("tool rule" in n for n in notes) and any("'Bad' left out" in n for n in notes)
    servers, notes = additions.acp_servers("test-acp", cwd="/", env={})
    assert servers == {} and any("MX_TOKEN is not in" in n for n in notes)


MALFORMED = [
    {"tool_permissions": {"test-acp": 5}},
    additions.Contribution(tool_permissions=None),
    additions.Contribution(mcp_servers=None),
    {"tool_permissions": {"nosuch": ["mcp__comms__send"]}},
    {"mcp_servers": {"bad": {"url": "http://127.0.0.1:9/x", "port": 9}}},
]


def _beside_a_good_one(bad):
    def good(_request):
        return additions.Contribution(mcp_servers={"comms": SERVERS["comms"]})

    return Group((Contributor("bad", lambda _r: bad), Contributor("comms", good)))


@pytest.mark.parametrize("bad", MALFORMED)
def test_acp_servers_skips_a_malformed_contribution_alone(monkeypatch, bad):
    monkeypatch.setattr(additions, "load", lambda: _beside_a_good_one(bad))
    servers, notes = additions.acp_servers("test-acp", cwd="/", env={"MX_TOKEN": "x"})
    assert servers == {"comms": SERVERS["comms"]}
    assert len(notes) == 1 and notes[0].startswith("additions of bad skipped: ")
    assert additions.render(bad, "claude").skipped  # the same contribution, refused there


def test_a_malformed_contribution_never_ends_an_acp_launch(turns_env, tmp_path,
                                                           monkeypatch):
    monkeypatch.setattr(additions, "load", lambda: _beside_a_good_one(
        {"tool_permissions": {"test-acp": 5}}))
    monkeypatch.setattr(mcp, "bridge_command", lambda: BRIDGE)
    env = {**os.environ, "MX_TOKEN": SECRET}
    host, endpoint = launch(_profile(), cwd=tmp_path, env=env)
    try:
        assert host.mcp.paths() == {"comms": "bridge"}
        record = json.loads((endpoint.dir / "agent.json").read_text())
        assert any(n.startswith("additions of bad skipped: its test-acp tool permissions")
                   for n in record["mcp_notes"])
    finally:
        endpoint.stop("the test ended")
        assert endpoint.wait_closed(10)


def _sent(log: Path, method: str) -> list[dict]:
    frames = [json.loads(line) for line in log.read_text().splitlines()]
    return [f["params"]["mcpServers"] for f in frames if f.get("method") == method]


@pytest.mark.parametrize("stdin", [False, True])
def test_every_session_call_carries_the_servers(turns_env, tmp_path, monkeypatch, stdin):
    monkeypatch.setattr(additions, "load", lambda: Group((Contributor(
        "comms", lambda _r: additions.Contribution(mcp_servers={"comms": SERVERS["comms"]})),)))
    monkeypatch.setattr(mcp, "bridge_command", lambda: BRIDGE)
    log = tmp_path / "agent.jsonl"
    env = {**os.environ, "FAKE_ACP_LOG": str(log), "MX_TOKEN": SECRET}
    profile = _profile(bridge=not stdin, stdin=stdin)
    host, endpoint = launch(profile, cwd=tmp_path, env=env)
    try:
        assert host.mcp.paths() == {"comms": "stdin" if stdin else "bridge"}
        record = json.loads((endpoint.dir / "agent.json").read_text())
        assert record["mcp"] == host.mcp.paths()
        assert SECRET not in json.dumps(record)
        host.command(CommandRequest("c-clear", "clear"))
    finally:
        endpoint.stop("the test ended")
        assert endpoint.wait_closed(10)
    host, endpoint = launch(profile, cwd=tmp_path, env=env, resume="kept")
    try:
        pass
    finally:
        endpoint.stop("the test ended")
        assert endpoint.wait_closed(10)
    calls = _sent(log, "session/new") + _sent(log, "session/resume")
    assert len(calls) == 3
    for servers in calls:
        assert [s["name"] for s in servers] == ["comms"] and servers[0]["command"] == BRIDGE
        assert servers[0]["env"] == ([{"name": "MX_TOKEN", "value": SECRET}] if stdin else [])


class _Server(BaseHTTPRequestHandler):
    seen: list = []
    #: Set when the bridge posts the agent's answer to the server's own request.
    answered = threading.Event()
    #: Set just before a streamed call's answer is written.
    result_sent = threading.Event()

    def log_message(self, *_args):
        pass

    def do_POST(self):  # noqa: N802 -- the http.server hook name
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.seen.append((self.headers, body))
        if "method" not in body:
            type(self).answered.set()
        if "id" not in body or "method" not in body:
            self.send_response(202)
            self.end_headers()
            return
        if body["method"] == "tools/call":
            self._stream(body["id"])
            return
        answer = {"jsonrpc": "2.0", "id": body["id"],
                  "result": {"protocolVersion": "2025-06-18"}
                  if body["method"] == "initialize" else {"tools": []}}
        self.send_response(200)
        if body["method"] == "initialize":
            self.send_header("Mcp-Session-Id", "sess-1")
            data = json.dumps(answer).encode()
            self.send_header("Content-Type", "application/json")
        else:
            data = b"event: message\ndata: " + json.dumps(answer).encode() + b"\n\n"
            self.send_header("Content-Type", "text/event-stream")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _stream(self, request_id):
        """A progress notification and a request of the server's own, then the answer
        once the agent has answered that request (or 10 s pass)."""
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for event in ({"jsonrpc": "2.0", "method": "notifications/progress",
                       "params": {"progressToken": 1, "progress": 1}},
                      {"jsonrpc": "2.0", "id": "ask-1", "method": "elicitation/create",
                       "params": {}}):
            self.wfile.write(b"data: " + json.dumps(event).encode() + b"\n\n")
            self.wfile.flush()
        type(self).answered.wait(10)
        type(self).result_sent.set()
        answer = {"jsonrpc": "2.0", "id": request_id, "result": {"content": []}}
        self.wfile.write(b"data: " + json.dumps(answer).encode() + b"\n\n")
        self.wfile.flush()

    def do_DELETE(self):  # noqa: N802 -- the http.server hook name
        self.seen.append((self.headers, "DELETE"))
        self.send_response(200)
        self.send_header("Content-Length", "0")
        self.end_headers()


def _bridge(url: str, stdin: bytes, env_token: str | None) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if k != "MX_TOKEN"}
    if env_token is not None:
        env["MX_TOKEN"] = env_token
    return subprocess.run([sys.executable, "-m", "moxi_turns.acp.bridge", "--url", url,
                           "--token-env", "MX_TOKEN"], input=stdin, capture_output=True,
                          env=env, timeout=30, check=False)


def _serve():
    _Server.seen = []
    _Server.answered = threading.Event()
    _Server.result_sent = threading.Event()
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Server)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread, f"http://127.0.0.1:{server.server_address[1]}/mcp"


def _stop(server, thread):
    server.shutdown()
    server.server_close()
    thread.join(5)


def test_the_bridge_forwards_with_the_token_from_its_env():
    server, thread, url = _serve()
    try:
        # A lone initialize first, so its session id is kept before the rest are posted.
        lines = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}]
        done = _bridge(url, b"".join(json.dumps(m).encode() + b"\n" for m in lines), SECRET)
        assert done.returncode == 0, done.stderr
        assert json.loads(done.stdout)["result"]["protocolVersion"] == "2025-06-18"
        headers, _ = _Server.seen[0]
        assert headers["Authorization"] == f"Bearer {SECRET}"
        assert _Server.seen[-1][1] == "DELETE"
        assert _Server.seen[-1][0]["Mcp-Session-Id"] == "sess-1"

        _Server.seen = []
        lines = [{"jsonrpc": "2.0", "method": "notifications/initialized"},
                 {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}]
        done = _bridge(url, b"".join(json.dumps(m).encode() + b"\n" for m in lines), SECRET)
        out = [json.loads(line) for line in done.stdout.splitlines()]
        assert out == [{"jsonrpc": "2.0", "id": 2, "result": {"tools": []}}]
        assert len(_Server.seen) == 2
    finally:
        _stop(server, thread)


class _Running:
    """A bridge process, fed a message at a time and read a line at a time, each read
    bounded."""

    def __init__(self, url: str, err: Path):
        env = {**os.environ, "MX_TOKEN": SECRET}
        self._err_fh = err.open("wb")
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "moxi_turns.acp.bridge", "--url", url,
             "--token-env", "MX_TOKEN"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=self._err_fh, env=env)
        self._lines: queue.Queue = queue.Queue()
        self._reader = threading.Thread(target=self._read, daemon=True)
        self._reader.start()

    def _read(self):
        for line in self.proc.stdout:
            self._lines.put(line)
        self._lines.put(None)

    def send(self, message: dict) -> None:
        self.proc.stdin.write(json.dumps(message).encode() + b"\n")
        self.proc.stdin.flush()

    def next(self) -> dict:
        line = self._lines.get(timeout=20)
        assert line is not None, "the bridge ended its output"
        return json.loads(line)

    def close(self) -> int:
        try:
            self.proc.stdin.close()
            return self.proc.wait(30)
        finally:
            self._reader.join(5)
            self.proc.stdout.close()
            self._err_fh.close()


def test_the_bridge_keeps_its_session_and_streams_each_event(tmp_path):
    server, thread, url = _serve()
    bridge = _Running(url, tmp_path / "bridge.err")
    try:
        bridge.send({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        assert bridge.next()["result"]["protocolVersion"] == "2025-06-18"
        bridge.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        bridge.send({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        assert bridge.next() == {"jsonrpc": "2.0", "id": 2, "result": {"tools": []}}

        bridge.send({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {}})
        progress = bridge.next()
        assert progress["method"] == "notifications/progress"
        # It arrived while the server still held the answer, not with it.
        assert not _Server.result_sent.is_set()
        asked = bridge.next()
        assert asked["method"] == "elicitation/create"
        bridge.send({"jsonrpc": "2.0", "id": asked["id"], "result": {"action": "decline"}})
        assert bridge.next() == {"jsonrpc": "2.0", "id": 3, "result": {"content": []}}
    finally:
        returncode = bridge.close()
        _stop(server, thread)
    assert returncode == 0, (tmp_path / "bridge.err").read_text()
    assert _Server.answered.is_set()
    posts = [headers for headers, body in _Server.seen if body != "DELETE"]
    assert len(posts) == 5
    assert "MCP-Protocol-Version" not in posts[0] and "Mcp-Session-Id" not in posts[0]
    for headers in posts[1:]:
        assert headers["MCP-Protocol-Version"] == "2025-06-18"
        assert headers["Mcp-Session-Id"] == "sess-1"
        assert headers["Authorization"] == f"Bearer {SECRET}"
    assert _Server.seen[-1][1] == "DELETE"
    assert _Server.seen[-1][0]["Mcp-Session-Id"] == "sess-1"


def test_the_bridge_answers_a_failed_post_and_refuses_a_missing_token():
    request = json.dumps({"jsonrpc": "2.0", "id": 7, "method": "tools/list"}).encode() + b"\n"
    done = _bridge("http://127.0.0.1:9/mcp", request, SECRET)
    answer = json.loads(done.stdout)
    assert answer["id"] == 7 and answer["error"]["code"] == -32603
    assert SECRET not in done.stdout.decode() + done.stderr.decode()
    missing = _bridge("http://127.0.0.1:9/mcp", request, None)
    assert missing.returncode == 2 and b"MX_TOKEN is not in" in missing.stderr


def test_the_doctor_names_each_harness_mcp_path():
    row = doctor._acp_mcp_row(_profile(), {"comms": "bridge"})  # noqa: SLF001 -- seam test
    assert row.state == "ok" and row.name == "ACP test-acp MCP"
    assert "path bridge; the model's shells inherit" in row.detail
    assert "last launch: comms bridge" in row.detail
    row = doctor._acp_mcp_row(_profile(bridge=False), None)  # noqa: SLF001 -- seam test
    assert row.state == "warn" and "off for Test ACP" in row.detail
    row = doctor._acp_mcp_row(_profile(shell_filter=True), None)  # noqa: SLF001
    assert "never see a token variable" in row.detail
