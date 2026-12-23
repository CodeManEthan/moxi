"""Direct first-turn preparation against the installed Claude Code and Grok binaries
with a scripted model on 127.0.0.1. Live tier: deselected by default, and run only
with ``MOXI_TEST_LIVE=1`` (``pytest -m live``).

Each prepared first turn must reach the model with nothing added outside the prompt,
and an ordinary text with no existing path must arrive byte for byte. A failure names
the harness version, so the run that first stops holding is the one that says so.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from moxi import proc

from moxi_launcher import api, compose

pytestmark = [
    pytest.mark.live,
    pytest.mark.touches("packages/launcher/src/moxi_launcher/brief_text.py",
                        "packages/moxi/src/moxi/mentions.py"),
]

CLAUDE = shutil.which("claude")
GROK = shutil.which("grok")
WAIT_S = 60.0
WINDOW_WAIT_S = 35.0


def _texts(content) -> list[str]:
    if isinstance(content, str):
        return [content]
    return [
        part.get("text", "")
        for part in (content or [])
        if isinstance(part, dict) and part.get("type") == "text"
    ]


class _Model:
    """A scripted local HTTP model answering Anthropic and OpenAI requests."""

    def __init__(self) -> None:
        self.requests: list[dict] = []
        self._cond = threading.Condition()
        outer = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def _send(self, body: bytes, content_type: str = "application/json") -> None:
                self.send_response(200)
                self.send_header("content-type", content_type)
                self.send_header("content-length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def _json(self, obj: dict) -> None:
                self._send(json.dumps(obj).encode("utf-8"))

            def do_HEAD(self):  # noqa: N802 -- HTTP handler method name
                self._json({})

            def do_GET(self):  # noqa: N802 -- HTTP handler method name
                self._json({
                    "object": "list",
                    "data": [{"id": "fake", "object": "model"}],
                    "has_more": False,
                })

            def do_POST(self):  # noqa: N802 -- HTTP handler method name
                length = int(self.headers.get("content-length") or 0)
                raw = self.rfile.read(length) if length else b"{}"
                body = json.loads(raw or b"{}")
                if "count_tokens" in self.path:
                    self._json({"input_tokens": 10})
                    return
                if "messages" not in body:
                    self._json({})
                    return
                answer = "MODEL-OK"
                if "/messages" in self.path:
                    usage = {
                        "input_tokens": 10,
                        "output_tokens": 5,
                        "cache_creation_input_tokens": 0,
                        "cache_read_input_tokens": 0,
                    }
                    msg = {
                        "id": f"msg_{time.time_ns()}",
                        "type": "message",
                        "role": "assistant",
                        "model": body.get("model"),
                        "content": [],
                        "stop_reason": None,
                        "stop_sequence": None,
                        "usage": usage,
                    }
                    if body.get("stream"):
                        events = [
                            ("message_start", {"message": msg}),
                            ("content_block_start",
                             {"index": 0, "content_block": {"type": "text", "text": ""}}),
                            ("content_block_delta",
                             {"index": 0, "delta": {"type": "text_delta", "text": answer}}),
                            ("content_block_stop", {"index": 0}),
                            ("message_delta",
                             {"delta": {"stop_reason": "end_turn", "stop_sequence": None},
                              "usage": usage}),
                            ("message_stop", {}),
                        ]
                        payload = "".join(
                            f"event: {name}\ndata: {json.dumps(dict(data, type=name))}\n\n"
                            for name, data in events
                        ).encode("utf-8")
                        self._send(payload, "text/event-stream")
                    else:
                        self._json(dict(
                            msg,
                            content=[{"type": "text", "text": answer}],
                            stop_reason="end_turn",
                        ))
                else:
                    base = {"id": "c", "object": "chat.completion.chunk",
                            "created": 1, "model": "fake"}
                    usage = {"prompt_tokens": 10, "completion_tokens": 5,
                             "total_tokens": 15}
                    if body.get("stream"):
                        chunks = [
                            {"choices": [{"index": 0,
                                          "delta": {"role": "assistant", "content": answer},
                                          "finish_reason": None}]},
                            {"choices": [{"index": 0, "delta": {},
                                          "finish_reason": "stop"}],
                             "usage": usage},
                        ]
                        payload = (
                            "".join(f"data: {json.dumps({**base, **chunk})}\n\n"
                                    for chunk in chunks).encode("utf-8")
                            + b"data: [DONE]\n\n"
                        )
                        self._send(payload, "text/event-stream")
                    else:
                        self._json({
                            **base,
                            "object": "chat.completion",
                            "choices": [{"index": 0,
                                         "message": {"role": "assistant", "content": answer},
                                         "finish_reason": "stop"}],
                            "usage": usage,
                        })
                with outer._cond:
                    outer.requests.append(body)
                    outer._cond.notify_all()

        class _Server(ThreadingHTTPServer):
            daemon_threads = True

            def handle_error(self, *args):
                pass

        self.server = _Server(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.port = self.server.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}"

    def wait_main(self, timeout_s: float) -> dict | None:
        with self._cond:
            self._cond.wait_for(lambda: self.main_request() is not None, timeout_s)
            return self.main_request()

    def main_request(self) -> dict | None:
        for body in self.requests:
            if len(body.get("tools") or []) > 5:
                return body
        return None

    def all_messages(self) -> str:
        return json.dumps([body.get("messages") or [] for body in self.requests])

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


def _version(binary: str) -> str:
    run = subprocess.run([binary, "--version"], capture_output=True, text=True,
                         timeout=30, check=False)
    return (run.stdout or run.stderr).strip() or "unknown"


def _git(repo_dir: Path, *args: str, env: dict[str, str]) -> None:
    subprocess.run(
        ["git", "-C", str(repo_dir), "-c", "user.name=t", "-c", "user.email=t@x", *args],
        env=env, check=True, capture_output=True,
    )


def _setup_env(tmp_path: Path, work_dir: Path, model: _Model,
               monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    """Configure throwaway Claude Code and Grok homes pointing at the local model."""
    home_dir = Path(os.environ["HOME"])
    claude_dir = Path(os.environ["CLAUDE_CONFIG_DIR"])
    grok_dir = Path(os.environ["GROK_HOME"])
    claude_dir.mkdir(parents=True, exist_ok=True)
    grok_dir.mkdir(parents=True, exist_ok=True)

    trust = {
        "hasTrustDialogAccepted": True,
        "hasClaudeMdExternalIncludesApproved": False,
        "hasClaudeMdExternalIncludesWarningShown": True,
    }
    real_work = Path(os.path.realpath(work_dir))
    projects = {
        str(work_dir): trust,
        work_dir.as_posix(): trust,
        str(real_work): trust,
        real_work.as_posix(): trust,
    }
    (claude_dir / ".claude.json").write_text(
        json.dumps({"hasCompletedOnboarding": True, "theme": "dark",
                    "projects": projects}),
        encoding="utf-8",
    )
    (claude_dir / "settings.json").write_text("{}", encoding="utf-8")
    (grok_dir / "config.toml").write_text(
        '[models]\ndefault = "fake"\n'
        '[features]\ntelemetry = false\n'
        '[model.fake]\nmodel = "fake"\nname = "Fake"\napi_key = "x"\n'
        f'context_window = 200000\nbase_url = "{model.url}/v1"\n',
        encoding="utf-8",
    )
    extra_env = {
        "ANTHROPIC_BASE_URL": model.url,
        "ANTHROPIC_AUTH_TOKEN": "scratch-not-a-key",
        "DISABLE_AUTOUPDATER": "1",
        "CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1",
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
        "DISABLE_TELEMETRY": "1",
        "DISABLE_ERROR_REPORTING": "1",
        "GROK_DISABLE_AUTOUPDATER": "1",
        "GROK_ERROR_REPORTING": "0",
        "GROK_TELEMETRY_ENABLED": "0",
        "TERM": "xterm-256color",
    }
    for name, value in extra_env.items():
        monkeypatch.setenv(name, value)
    env = dict(os.environ)
    # Keep home_dir created and ready for ~/ path checks.
    home_dir.mkdir(parents=True, exist_ok=True)
    return env


def _compose(harness: str, target: str, brief: str, work_dir: Path,
             monkeypatch: pytest.MonkeyPatch, *,
             extra_flags: tuple[str, ...] = ()) -> tuple[list[str], dict[str, str], str]:
    binary = CLAUDE if harness == "claude" else GROK
    assert binary is not None
    monkeypatch.setattr(compose, "installed", lambda: frozenset())
    typed: dict[str, object] = {
        "harness": harness,
        "target": target,
        "brief": brief,
        "cwd": str(work_dir),
    }
    if extra_flags:
        typed["extra_flags"] = list(extra_flags)
    req = api.LaunchRequest(typed=typed, cwd=str(work_dir), actor="agent-x",
                            off_posture=bool(extra_flags))
    comp = api.preview(req)
    api._make_files(comp)
    argv = [binary, *comp.argv[1:]]
    env = {k: v for k, v in os.environ.items() if k not in comp.unset_env}
    env.update(comp.env)
    handed = comp.prompt if comp.prompt is not None else comp.brief_file.text
    return argv, env, handed


def _kill_tree(proc: subprocess.Popen) -> None:
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)],
                       capture_output=True, check=False)
    else:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def _run_headless(argv: list[str], env: dict[str, str], work_dir: Path,
                  log_path: Path) -> tuple[int | str, str]:
    with open(log_path, "wb") as fh:
        proc = subprocess.Popen(
            argv, cwd=work_dir, env=env, stdin=subprocess.DEVNULL,
            stdout=fh, stderr=fh, start_new_session=(os.name != "nt"),
        )
        try:
            rc: int | str = proc.wait(WAIT_S)
        except subprocess.TimeoutExpired:
            _kill_tree(proc)
            proc.wait()
            rc = "TIMEOUT"
    return rc, log_path.read_text(encoding="utf-8", errors="replace")


def _run_window(argv: list[str], env: dict[str, str], work_dir: Path,
                model: _Model) -> dict | None:
    proc.run(
        argv, timeout_s=WINDOW_WAIT_S, terminal=True, env=env, cwd=work_dir,
        watch=lambda _out: model.main_request() is not None,
    )
    return model.main_request()


def _user_texts(body: dict) -> str:
    return "\n".join(
        text
        for msg in body.get("messages") or ()
        if msg.get("role") == "user"
        for text in _texts(msg.get("content"))
    )


def _needs(harness: str) -> str:
    binary = CLAUDE if harness == "claude" else GROK
    if binary is None:
        pytest.skip(f"{harness} is not on PATH")
    return binary


@pytest.mark.parametrize("harness", ["claude", "grok"])
def test_headless_first_turn_reaches_model_as_text(tmp_path, monkeypatch, harness):
    binary = _needs(harness)
    version = _version(binary)
    tag = uuid.uuid4().hex[:8]
    work_dir = tmp_path / "work"
    work_dir.mkdir()
    model = _Model()
    try:
        env = _setup_env(tmp_path, work_dir, model, monkeypatch)
        _git(work_dir, "init", "-q", env=env)
        outside = tmp_path / "outside.txt"
        outside.write_text(f"MARK-OUT-{tag}", encoding="utf-8")
        (work_dir / "rel.txt").write_text(f"MARK-REL-{tag}", encoding="utf-8")
        home_file = Path(os.environ["HOME"]) / "homefile.txt"
        home_file.write_text(f"MARK-HOME-{tag}", encoding="utf-8")

        brief = (
            f"read @{outside} and @rel.txt and @~/homefile.txt; "
            f"also mail me@example.com, @types/node and @staticmethod"
        )
        if os.name == "nt" and harness == "grok":
            brief += r" and @~\homefile.txt"
        argv, cenv, handed = _compose(harness, "headless", brief, work_dir, monkeypatch)
        rc, out = _run_headless(argv, cenv, work_dir, tmp_path / f"{harness}-prep.out")
        main = model.main_request()
        assert main is not None, f"{harness} {version}: no request (rc={rc}): {out[-400:]}"
        assert not re.search(rf"MARK-(OUT|REL|HOME)-{tag}", model.all_messages()), (
            f"{harness} {version}: the first turn was not kept as plain text"
        )
        assert handed in _user_texts(main), (
            f"{harness} {version}: the prepared text did not arrive whole"
        )

        # An ordinary brief with no existing names arrives byte for byte.
        model.requests.clear()
        plain_brief = "check me@example.com, @types/node and @missing_file.txt"
        argv, cenv, handed = _compose(harness, "headless", plain_brief, work_dir, monkeypatch)
        rc, out = _run_headless(argv, cenv, work_dir, tmp_path / f"{harness}-plain.out")
        main = model.main_request()
        assert main is not None, f"{harness} {version}: no request (rc={rc}): {out[-400:]}"
        assert plain_brief in _user_texts(main), (
            f"{harness} {version}: an ordinary brief changed"
        )
    finally:
        model.close()


@pytest.mark.parametrize("harness", ["claude", "grok"])
def test_worktree_first_turn_reaches_model_as_text(tmp_path, monkeypatch, harness):
    binary = _needs(harness)
    version = _version(binary)
    tag = uuid.uuid4().hex[:8]
    work_dir = tmp_path / "repo"
    work_dir.mkdir()
    model = _Model()
    try:
        env = _setup_env(tmp_path, work_dir, model, monkeypatch)
        (work_dir / "base.txt").write_text("base", encoding="utf-8")
        _git(work_dir, "init", "-b", "main", env=env)
        _git(work_dir, "add", ".", env=env)
        _git(work_dir, "commit", "-m", "base", env=env)
        origin_dir = tmp_path / "origin.git"
        subprocess.run(["git", "clone", "-q", "--bare", str(work_dir), str(origin_dir)],
                       env=env, check=True, capture_output=True)
        _git(work_dir, "remote", "add", "origin", str(origin_dir), env=env)
        (work_dir / "new.txt").write_text(f"MARK-NEW-{tag}", encoding="utf-8")
        _git(work_dir, "add", ".", env=env)
        _git(work_dir, "commit", "-m", "ahead", env=env)
        _git(work_dir, "push", "-q", "origin", "main", env=env)
        _git(work_dir, "reset", "--hard", "HEAD~1", env=env)
        _git(work_dir, "fetch", "origin", env=env)
        _git(work_dir, "remote", "set-head", "origin", "main", env=env)

        extra = (
            ("--worktree=w1",)
            if harness == "claude"
            else ("--worktree=w1", "--worktree-ref", "origin/main")
        )
        argv, cenv, handed = _compose(harness, "headless", "read @new.txt",
                                      work_dir, monkeypatch, extra_flags=extra)
        rc, out = _run_headless(argv, cenv, work_dir, tmp_path / f"{harness}-wt.out")
        main = model.main_request()
        assert main is not None, f"{harness} {version}: no request (rc={rc}): {out[-400:]}"
        assert f"MARK-NEW-{tag}" not in model.all_messages(), (
            f"{harness} {version}: a worktree first turn was not kept as plain text"
        )
        assert handed in _user_texts(main), (
            f"{harness} {version}: the prepared worktree text did not arrive whole"
        )
    finally:
        model.close()


@pytest.mark.parametrize("harness", ["claude", "grok"])
def test_window_first_turn_reaches_model_as_text(tmp_path, monkeypatch, harness):
    binary = _needs(harness)
    version = _version(binary)
    tag = uuid.uuid4().hex[:8]
    work_dir = tmp_path / "work"
    work_dir.mkdir()
    model = _Model()
    try:
        env = _setup_env(tmp_path, work_dir, model, monkeypatch)
        _git(work_dir, "init", "-q", env=env)
        outside = tmp_path / "outside.txt"
        outside.write_text(f"MARK-OUT-{tag}", encoding="utf-8")
        (work_dir / "rel.txt").write_text(f"MARK-REL-{tag}", encoding="utf-8")

        brief = f"read @{outside} and @rel.txt"
        argv, cenv, handed = _compose(harness, "terminal", brief, work_dir, monkeypatch)
        main = _run_window(argv, cenv, work_dir, model)
        assert main is not None, f"{harness} {version}: window sent no model request"
        assert not re.search(rf"MARK-(OUT|REL)-{tag}", model.all_messages()), (
            f"{harness} {version}: the window first turn was not kept as plain text"
        )
        assert handed in _user_texts(main), (
            f"{harness} {version}: the prepared window text did not arrive whole"
        )
    finally:
        model.close()
