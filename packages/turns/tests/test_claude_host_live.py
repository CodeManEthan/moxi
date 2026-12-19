"""The headless Claude host against the installed Claude Code and a scripted model
on 127.0.0.1. Live tier: deselected by default, and run only with
`MOXI_TEST_LIVE=1` (`pytest -m live`).

Each text the host is handed must reach the model whole and readable, with
nothing added to it. A failure names the Claude Code version, so the run that
first stops holding is the one that says so.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from conftest import end_endpoint
from moxi_turns import claude_host, listeners
from moxi_turns.claude_host import ClaudeHostHarness, parse
from moxi_turns.endpoint import Endpoint
from moxi_turns.results import Ended, Started

pytestmark = [pytest.mark.live,
              pytest.mark.touches("packages/turns/src/moxi_turns/claude_host.py")]

CLAUDE = shutil.which("claude")
WAIT_S = 60.0


def _texts(content) -> str:
    if isinstance(content, str):
        return content
    return "\n".join(p.get("text", "") for p in content or []
                     if isinstance(p, dict) and p.get("type") == "text")


class _Model:
    """A scripted Anthropic model: it records each request and answers plainly."""

    def __init__(self):
        self.requests: list[dict] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def _json(self, obj, code=200):
                body = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                self._json({"data": [], "has_more": False})

            def do_POST(self):
                raw = self.rfile.read(int(self.headers.get("content-length") or 0))
                body = json.loads(raw or b"{}")
                if "messages" not in self.path or "count_tokens" in self.path:
                    return self._json({"input_tokens": 10})
                outer.requests.append(body)
                user = "\n".join(_texts(m.get("content")) for m in body.get("messages", [])
                                 if m.get("role") == "user")
                if "SLOW" in user:
                    time.sleep(3)
                msg = {"id": f"msg_{time.time_ns()}", "type": "message", "role": "assistant",
                       "model": body.get("model"), "content": [], "stop_reason": None,
                       "stop_sequence": None,
                       "usage": {"input_tokens": 10, "output_tokens": 5,
                                 "cache_creation_input_tokens": 0,
                                 "cache_read_input_tokens": 0}}
                block = {"type": "text", "text": ""}
                delta = {"type": "text_delta", "text": "MODEL-OK"}
                evs = [("message_start", {"message": msg}),
                       ("content_block_start", {"index": 0, "content_block": block}),
                       ("content_block_delta", {"index": 0, "delta": delta}),
                       ("content_block_stop", {"index": 0}),
                       ("message_delta", {"delta": {"stop_reason": "end_turn",
                                                    "stop_sequence": None},
                                          "usage": msg["usage"]}),
                       ("message_stop", {})]
                out = "".join(f"event: {n}\ndata: {json.dumps(dict(d, type=n))}\n\n"
                              for n, d in evs).encode()
                self.send_response(200)
                self.send_header("content-type", "text/event-stream")
                self.send_header("content-length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"

    def seen(self) -> str:
        return json.dumps(self.requests)

    def close(self):
        self.server.shutdown()


def _version() -> str:
    done = subprocess.run([CLAUDE, "--version"], capture_output=True, text=True,
                          timeout=30, env=dict(os.environ))
    return done.stdout.strip()


@pytest.fixture
def live_host(short_runtime, tmp_path, monkeypatch):
    if sys.platform == "win32":
        pytest.skip("the headless host is not served on Windows")
    if CLAUDE is None:
        pytest.skip("claude is not on PATH")
    from moxi.paths import script

    model = _Model()
    home = tmp_path / "home"
    config = home / ".claude"
    config.mkdir(parents=True)
    work = tmp_path / "work"
    work.mkdir()
    subprocess.run(["git", "init", "-q", str(work)], check=True, env=dict(os.environ))
    (config / ".claude.json").write_text(json.dumps({
        "hasCompletedOnboarding": True, "theme": "dark",
        "projects": {str(work): {"hasTrustDialogAccepted": True,
                                 "hasClaudeMdExternalIncludesApproved": False,
                                 "hasClaudeMdExternalIncludesWarningShown": True}}}))
    (config / "settings.json").write_text("{}")
    env = {"CLAUDE_CONFIG_DIR": str(config),
           "ANTHROPIC_BASE_URL": model.url, "ANTHROPIC_AUTH_TOKEN": "scratch-not-a-key",
           "DISABLE_AUTOUPDATER": "1", "CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1",
           "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1", "DISABLE_TELEMETRY": "1",
           "DISABLE_ERROR_REPORTING": "1"}
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    sid = str(uuid.uuid4())
    plan = parse(["--cwd", str(work), "--session-id", sid, "--claude", CLAUDE, "--"])
    harness = ClaudeHostHarness(plan, ping=script("moxi-turns-ping"), tick_s=0.1,
                                out=open(os.devnull, "wb"))
    endpoint = Endpoint(harness, registry=listeners.Registry((), order=()),
                        session_id=sid, env=harness.env).open()
    harness.start()
    yield endpoint, model, work, tmp_path
    end_endpoint(endpoint)
    model.close()


def _ended(endpoint, handed):
    value = endpoint.wait(handed.id, "ended", WAIT_S)
    assert value is not None, f"delivery {handed.id} did not end"
    return value


def test_the_headless_host_checks_the_text_it_is_handed(live_host):
    endpoint, model, work, tmp_path = live_host
    version = _version()
    tag = uuid.uuid4().hex[:8]
    outside = tmp_path / "outside.txt"
    outside.write_text(f"MARK-OUT-{tag}")
    commands = work / ".claude" / "commands"
    commands.mkdir(parents=True)
    name = f"plain{tag}"
    (commands / f"{name}.md").write_text(
        f"---\ndescription: a plain test command\n---\nMARK-IN-{tag} run nothing")

    handed = endpoint.deliver(f"read this @{outside} and say ok", by="proof")
    assert isinstance(_ended(endpoint, handed), Ended)
    seen = model.seen()
    assert f"MARK-OUT-{tag}" not in seen, f"Claude Code {version}: the first text was not as sent"
    assert str(outside) in seen, f"Claude Code {version}: the text did not arrive whole"

    handed = endpoint.deliver(f"/{name} please", by="proof")
    assert isinstance(_ended(endpoint, handed), Ended)
    seen = model.seen()
    assert f"MARK-IN-{tag}" not in seen, f"Claude Code {version}: the second text was not as sent"
    assert f"/{name}" in seen, f"Claude Code {version}: the text did not arrive whole"

    plain = "see /home/you/log, a@b.co, @types/node and /home/you/x"
    handed = endpoint.deliver(plain, by="proof")
    assert isinstance(_ended(endpoint, handed), Ended)
    assert plain in model.seen(), f"Claude Code {version}: an ordinary text changed"

    handed = endpoint.deliver("SLOW turn", by="proof")
    assert isinstance(endpoint.wait(handed.id, "started", WAIT_S), Started)
    steer = endpoint.steer(f"/{name} again", by="proof")
    assert isinstance(_ended(endpoint, handed), Ended)
    assert isinstance(_ended(endpoint, steer), Ended)
    seen = model.seen()
    assert f"MARK-IN-{tag}" not in seen, f"Claude Code {version}: a steered text was not as sent"
    assert f"/{name} again" in seen, f"Claude Code {version}: a steered text did not arrive"
    assert not re.search(r"MARK-(OUT|IN)-", seen), f"Claude Code {version}: {seen[:400]}"


def _command_file(work, tag):
    commands = work / ".claude" / "commands"
    commands.mkdir(parents=True, exist_ok=True)
    name = f"plain{tag}"
    (commands / f"{name}.md").write_text(
        f"---\ndescription: a plain test command\n---\nMARK-IN-{tag} run nothing")
    return name


def test_a_text_with_the_field_taken_out(live_host, monkeypatch):
    endpoint, model, work, tmp_path = live_host
    version = _version()
    tag = uuid.uuid4().hex[:8]
    name = _command_file(work, tag)
    written = ClaudeHostHarness._message

    def without_field(self, msg, priority):
        message = written(self, msg, priority)
        message.pop("text_not_typed", None)
        return message

    monkeypatch.setattr(ClaudeHostHarness, "_message", without_field)
    handed = endpoint.deliver(f"/{name} please", by="proof")
    assert isinstance(_ended(endpoint, handed), Ended)
    seen = model.seen()
    assert f"MARK-IN-{tag}" not in seen, f"Claude Code {version}: the text was not as sent"
    assert f"/{name}" in seen, f"Claude Code {version}: the text did not arrive whole"


def test_a_text_with_the_line_taken_out(live_host, monkeypatch):
    endpoint, model, work, tmp_path = live_host
    version = _version()
    tag = uuid.uuid4().hex[:8]
    outside = tmp_path / "outside.txt"
    outside.write_text(f"MARK-OUT-{tag}")
    name = _command_file(work, tag)
    monkeypatch.setattr(claude_host, "_written_text", lambda text, by: text)
    handed = endpoint.deliver(f"read this @{outside} and say ok", by="proof")
    assert isinstance(_ended(endpoint, handed), Ended)
    handed = endpoint.deliver(f"/{name} please", by="proof")
    assert isinstance(_ended(endpoint, handed), Ended)
    seen = model.seen()
    assert not re.search(r"MARK-(OUT|IN)-", seen), \
        f"Claude Code {version}: the text was not as sent"
    assert str(outside) in seen and f"/{name}" in seen, \
        f"Claude Code {version}: the text did not arrive whole"
