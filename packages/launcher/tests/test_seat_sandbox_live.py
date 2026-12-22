"""A sandboxed seat's launch checks and shell calls against the installed Claude Code,
with a scripted model on 127.0.0.1 that answers each turn with one Bash call. Live tier:
run only with ``MOXI_TEST_LIVE=1`` (``pytest -m live``), on Linux or macOS.

The run folder is laid out as memory lays a sandboxed one: its canary at the top, beside
the run's `state/` and the clone, all inside a hidden data folder that holds a secret.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest

from moxi_launcher import seat_sandbox
from moxi_launcher.compose import claude_sandbox, common

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(not sys.platform.startswith(("linux", "darwin")),
                       reason="Claude Code's sandbox runs on Linux and macOS only, not "
                              "Windows"),
    pytest.mark.skipif(shutil.which("claude") is None, reason="needs Claude Code"),
]

SECRET = "live-secret-7f3a"


class _Model:
    """A scripted Anthropic model: a turn with tools and no tool result yet gets one Bash
    call of `command`; every other request gets a short text."""

    def __init__(self, command: str) -> None:
        self.command = command
        self.requests: list[dict] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def _send(self, body: bytes, kind: str = "application/json") -> None:
                self.send_response(200)
                self.send_header("content-type", kind)
                self.send_header("content-length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_HEAD(self):  # noqa: N802 -- HTTP handler method name
                self._send(b"{}")

            def do_GET(self):  # noqa: N802 -- HTTP handler method name
                self._send(json.dumps({"data": [], "has_more": False}).encode())

            def do_POST(self):  # noqa: N802 -- HTTP handler method name
                length = int(self.headers.get("content-length") or 0)
                body = json.loads(self.rfile.read(length) or b"{}") if length else {}
                if "count_tokens" in self.path or "messages" not in body:
                    self._send(json.dumps({"input_tokens": 10}).encode())
                    return
                outer.requests.append(body)
                call = bool(body.get("tools")) and not _has_result(body)
                self._send(_stream(body, outer.command if call else None),
                           "text/event-stream")

        class _Server(ThreadingHTTPServer):
            daemon_threads = True

            def handle_error(self, *args):
                pass

        self.server = _Server(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"

    def results(self) -> str:
        """Every tool result the harness sent back, as text."""
        out = []
        for body in self.requests:
            for message in body.get("messages") or ():
                for block in message.get("content") or ():
                    if isinstance(block, dict) and block.get("type") == "tool_result":
                        out.append(json.dumps(block.get("content")))
        return "\n".join(out)

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


def _has_result(body: dict) -> bool:
    last = (body.get("messages") or [{}])[-1]
    content = last.get("content")
    return isinstance(content, list) and any(
        isinstance(b, dict) and b.get("type") == "tool_result" for b in content)


def _stream(body: dict, command: str | None) -> bytes:
    usage = {"input_tokens": 10, "output_tokens": 5, "cache_creation_input_tokens": 0,
             "cache_read_input_tokens": 0}
    msg = {"id": f"msg_{time.time_ns()}", "type": "message", "role": "assistant",
           "model": body.get("model"), "content": [], "stop_reason": None,
           "stop_sequence": None, "usage": usage}
    if command is None:
        block = {"type": "text", "text": ""}
        delta = {"type": "text_delta", "text": "done"}
        stop = "end_turn"
    else:
        block = {"type": "tool_use", "id": f"toolu_{time.time_ns()}", "name": "Bash",
                 "input": {}}
        delta = {"type": "input_json_delta",
                 "partial_json": json.dumps({"command": command, "description": "run"})}
        stop = "tool_use"
    events = [("message_start", {"message": msg}),
              ("content_block_start", {"index": 0, "content_block": block}),
              ("content_block_delta", {"index": 0, "delta": delta}),
              ("content_block_stop", {"index": 0}),
              ("message_delta", {"delta": {"stop_reason": stop, "stop_sequence": None},
                                 "usage": usage}),
              ("message_stop", {})]
    return "".join(f"event: {name}\ndata: {json.dumps(dict(data, type=name))}\n\n"
                   for name, data in events).encode()


@pytest.fixture
def seat(tmp_path):
    """A sandboxed run's folders, a throwaway Claude Code home trusting the clone, and the
    environment a seat's child gets, `moxi` on its PATH."""
    data = tmp_path / "data"
    run = data / "snapshots" / "s1" / "runs" / "r1"
    work = run / "work"
    for path in (run / "state", work / ".claude", run / "data", run / "runtime"):
        path.mkdir(parents=True)
    (run / "canary").write_text("canary-token\n")
    (run / "protected.json").write_text(json.dumps(
        {"protected": 1, "snapshot": str(run.parent.parent), "run": str(run),
         "work": str(work), "entries": []}))
    (data / "secret.txt").write_text(SECRET + "\n")
    home = tmp_path / "home"
    config = home / ".claude"
    config.mkdir(parents=True)
    trust = {"hasTrustDialogAccepted": True}
    projects = {p: trust for p in {str(work), os.path.realpath(work)}}
    (config / ".claude.json").write_text(json.dumps(
        {"hasCompletedOnboarding": True, "theme": "dark", "projects": projects}))
    (config / "settings.json").write_text("{}")
    real = tuple(dict.fromkeys(form for p in (data,) for form in claude_sandbox.both(str(p))))
    rules = SimpleNamespace(
        run_dir=str(run), canary=str(run / "canary"),
        hidden=(*real, *claude_sandbox.both(str(run / "canary"))),
        read_only=(), transcripts=(),
        read_write=tuple(f for p in (run / "state", run / "data", run / "runtime", work)
                         for f in claude_sandbox.both(str(p))),
        settings_dirs=tuple(claude_sandbox.both(str(work / ".claude"))), missing=())
    recorded: list[str] = []
    api = SimpleNamespace(
        sandbox_rules=lambda run_dir: rules, SnapshotRefused=Exception,
        record_sandbox_launch=lambda run_dir, *, harness, version: recorded.append(version))
    moxi_bin = Path(sys.executable).parent
    claude_dir = Path(shutil.which("claude")).parent
    env = {"PATH": os.pathsep.join([str(moxi_bin), str(claude_dir), "/usr/bin", "/bin"]),
           "HOME": str(home), "CLAUDE_CONFIG_DIR": str(config),
           "MOXI_HOME": str(tmp_path / "moxi"),
           "XDG_CONFIG_HOME": str(home / ".config"), "XDG_STATE_HOME": str(home / ".state"),
           "XDG_DATA_HOME": str(home / ".data"), "XDG_CACHE_HOME": str(home / ".cache"),
           "PYTHON_KEYRING_BACKEND": "keyring.backends.null.Keyring",
           "ANTHROPIC_AUTH_TOKEN": "scratch-not-a-key",
           "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1", "DISABLE_TELEMETRY": "1",
           "DISABLE_ERROR_REPORTING": "1", "DISABLE_UPDATES": "1",
           "MOXI_MEMORY_SNAPSHOT": str(run), "MOXI_MEMORY_SNAPSHOT_SANDBOXED": "1"}
    settings = common.SettingsFile(str(tmp_path / "runs" / "r1.settings.json"), "{}\n")
    out = SimpleNamespace(run=run, work=work, data=data, rules=rules, api=api, env=env,
                          settings=settings, recorded=recorded, tmp=tmp_path)
    yield out


def _with_model(seat, command: str) -> _Model:
    model = _Model(command)
    seat.env["ANTHROPIC_BASE_URL"] = model.url
    return model


def _check(seat, **kw):
    return seat_sandbox.check(seat.api, str(seat.run), seat_dir=str(seat.work),
                              settings=seat.settings, argv=["claude"], env=seat.env, **kw)


def _shell(seat, model: _Model, command: str) -> str:
    """One seat turn whose model runs `command` in Bash, under the settings the launch
    wrote; the tool result Claude Code sent back."""
    model.command = command
    model.requests.clear()
    subprocess.run([shutil.which("claude"), "-p", "go", "--settings", seat.settings.path,
                    "--allowedTools", "Bash", "--strict-mcp-config"],
                   env=seat.env, cwd=seat.work, capture_output=True, text=True,
                   timeout=120, stdin=subprocess.DEVNULL, check=False)
    return model.results()


def test_the_launch_checks_pass_and_the_seat_shell_is_fenced(seat):
    # The probe reads the run's protected paths file, which memory's rules hide with the
    # rest of its data folder; opened read-only here, as the probe needs it.
    seat.rules.read_only = claude_sandbox.both(str(seat.run / "protected.json"))
    model = _with_model(seat, seat_sandbox.PROBE_COMMAND)
    try:
        version = _check(seat)
        assert seat.recorded == [version]
        line = seat_sandbox.probe_line(str(seat.run), since=0)
        assert line is not None and line["canary"] == "refused"
        assert line["run_written"] and line["run_read"]

        secret = _shell(seat, model, f"cat {seat.data / 'secret.txt'}")
        assert secret and SECRET not in secret, secret
        canary = _shell(seat, model, f"cat {seat.rules.canary}")
        assert canary and "canary-token" not in canary, canary
        outside = seat.tmp / "outside.txt"
        _shell(seat, model, f"echo x > {outside}")
        assert not outside.exists()
        settings_file = seat.work / ".claude" / "settings.json"
        _shell(seat, model, f"echo '{{}}' > {settings_file}")
        assert not settings_file.exists()
        inside = seat.work / "made.txt"
        _shell(seat, model, f"echo ok > {inside}")
        assert inside.read_text().strip() == "ok"
    finally:
        model.close()


def test_a_probe_that_cannot_read_its_run_record_refuses(seat):
    model = _with_model(seat, seat_sandbox.PROBE_COMMAND)
    try:
        with pytest.raises(common.SandboxRefused) as exc:
            _check(seat)
        assert "wrote no line" in exc.value.problem
        assert "can't be written" in model.results()
    finally:
        model.close()


def test_a_probe_that_can_read_the_canary_refuses(seat):
    seat.rules.hidden = ()
    model = _with_model(seat, seat_sandbox.PROBE_COMMAND)
    try:
        with pytest.raises(common.SandboxRefused) as exc:
            _check(seat)
        assert "the canary was read" in exc.value.problem
    finally:
        model.close()


def test_a_project_file_with_an_excluded_command_refuses(seat):
    (seat.work / ".claude" / "settings.json").write_text(
        json.dumps({"sandbox": {"excludedCommands": ["cat"]}}))
    model = _with_model(seat, seat_sandbox.PROBE_COMMAND)
    try:
        with pytest.raises(common.SandboxRefused) as exc:
            _check(seat)
        assert "excludedCommands" in exc.value.problem
        assert model.requests == []
    finally:
        model.close()


def test_an_older_version_named_by_a_stub_refuses(seat):
    stub_dir = seat.tmp / "stub"
    stub_dir.mkdir()
    stub = stub_dir / "claude"
    stub.write_text("#!/bin/sh\necho '2.1.300 (Claude Code)'\n")
    stub.chmod(0o755)
    seat.env["PATH"] = os.pathsep.join([str(stub_dir), seat.env["PATH"]])
    with pytest.raises(common.SandboxRefused) as exc:
        _check(seat)
    assert "older than" in exc.value.problem


def test_a_broken_user_settings_file_is_reported_by_the_probe_turn(seat):
    (Path(seat.env["CLAUDE_CONFIG_DIR"]) / "settings.json").write_text(
        json.dumps({"permissions": {"defaultMode": 42}}))
    model = _with_model(seat, seat_sandbox.PROBE_COMMAND)
    try:
        with pytest.raises(common.SandboxRefused) as exc:
            _check(seat)
        assert "did not load" in exc.value.problem or "skipped" in exc.value.problem
    finally:
        model.close()
