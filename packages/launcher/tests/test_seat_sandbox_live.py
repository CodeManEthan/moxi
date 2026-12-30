"""A sandboxed seat's launch checks and shell calls against the installed Claude Code, on a
run memory's `make_snapshot_run(..., sandboxed=True)` made from a real snapshot, with a
scripted model on 127.0.0.1 that answers each turn with one tool call. Live tier: run
only with ``MOXI_TEST_LIVE=1`` (``pytest -m live``), on Linux or macOS.

Nothing is opened by hand: the sandbox block is what the launcher writes from memory's
`sandbox_rules`. The main agent's, a subagent's and a fork child's shell calls are each
refused a read of every protected entry the run holds; the hooks, which run outside the
sandbox, still write memory's runs ledger and a live module's state folder; and the seat's
own `moxi memory search` and `moxi sessions read` find a session from before the
snapshot's moment.
"""

from __future__ import annotations

import dataclasses
import importlib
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
from moxi import modules

from moxi_launcher import seat_sandbox
from moxi_launcher.compose import common

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(not sys.platform.startswith(("linux", "darwin")),
                       reason="Claude Code's sandbox runs on Linux and macOS only, not "
                              "Windows"),
    pytest.mark.skipif(shutil.which("claude") is None, reason="needs Claude Code"),
]

#: When the made-up transcript starts, a day before the test runs, and the moment cut.
START = float(int(time.time()) - 86_400)
AT = START + 100
SESSION = "0190b000-0000-7000-8000-00000000c001"
#: A word dated before the moment, which the seat finds, and one after, which it doesn't.
BEFORE, AFTER = "quillabrent", "snorvelith"
#: What the scripted model's subagent prompt starts with.
SUBAGENT = "SUBAGENT:"


class _Model:
    """A scripted Anthropic model. A turn with tools and no tool call yet gets one call:
    in a subagent's turn (a user message holds `SUBAGENT`), Bash of `command`;
    in the main turn, Bash of `command`, or with `delegate` set, the subagent tool with
    that prompt. Every other request gets a short text."""

    def __init__(self, command: str) -> None:
        self.command = command
        self.delegate = False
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
                self._send(_stream(body, outer.call(body)), "text/event-stream")

        class _Server(ThreadingHTTPServer):
            daemon_threads = True

            def handle_error(self, *args):
                pass

        self.server = _Server(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"

    def call(self, body: dict) -> tuple[str, dict] | None:
        names = [t.get("name") for t in body.get("tools") or ()]
        if "Bash" not in names or _has_result(body):
            return None
        bash = ("Bash", {"command": self.command, "description": "run"})
        if _is_subagent(body) or not self.delegate:
            return bash
        tool = next((n for n in ("Agent", "Task") if n in names), None)
        assert tool is not None, names
        return tool, {"description": "run it", "subagent_type": "general-purpose",
                      "prompt": f"{SUBAGENT} run the one shell command you are given"}

    def results(self, *, subagent: bool | None = None) -> str:
        """Every tool result the harness sent back, as text; with `subagent`, only those
        of a subagent's turns (True) or the main turn's (False)."""
        out = []
        for body in self.requests:
            if subagent is not None and _is_subagent(body) != subagent:
                continue
            for message in body.get("messages") or ():
                for block in message.get("content") or ():
                    if isinstance(block, dict) and block.get("type") == "tool_result":
                        out.append(json.dumps(block.get("content")))
        return "\n".join(out)

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


def _has_result(body: dict) -> bool:
    """Whether the conversation already holds a tool call: each gets one, and every
    later request (a tool result, a notice a finished subagent sends) gets text."""
    return any(isinstance(b, dict) and b.get("type") == "tool_use"
               for m in body.get("messages") or () if m.get("role") == "assistant"
               for b in m.get("content") or ())


def _is_subagent(body: dict) -> bool:
    """Whether a request is a subagent's: one of its user messages' own text holds the
    subagent prompt (the main turn's requests hold it only in a tool call's input)."""
    for message in body.get("messages") or ():
        if message.get("role") != "user":
            continue
        content = message.get("content")
        blocks = [content] if isinstance(content, str) else [
            b.get("text", "") for b in content or ()
            if isinstance(b, dict) and b.get("type") == "text"]
        if any(SUBAGENT in text for text in blocks):
            return True
    return False


def _stream(body: dict, call: tuple[str, dict] | None) -> bytes:
    usage = {"input_tokens": 10, "output_tokens": 5, "cache_creation_input_tokens": 0,
             "cache_read_input_tokens": 0}
    msg = {"id": f"msg_{time.time_ns()}", "type": "message", "role": "assistant",
           "model": body.get("model"), "content": [], "stop_reason": None,
           "stop_sequence": None, "usage": usage}
    if call is None:
        block = {"type": "text", "text": ""}
        delta = {"type": "text_delta", "text": "done"}
        stop = "end_turn"
    else:
        block = {"type": "tool_use", "id": f"toolu_{time.time_ns()}", "name": call[0],
                 "input": {}}
        delta = {"type": "input_json_delta", "partial_json": json.dumps(call[1])}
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


# -- the snapshot and its run ------------------------------------------------------------

def _git(repo, *args, when=None):
    env = {**os.environ, "GIT_AUTHOR_NAME": "Seat Test", "GIT_AUTHOR_EMAIL": "seat@example.com",
           "GIT_COMMITTER_NAME": "Seat Test", "GIT_COMMITTER_EMAIL": "seat@example.com"}
    if when is not None:
        env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = f"{when} +0000"
    subprocess.run(["git", "-C", os.fspath(repo), *args], env=env, check=True,
                   capture_output=True, text=True)


@pytest.fixture
def snapshot(tmp_path):
    """A live repo, a Claude Code session with a word before the moment and one after,
    read into the live index, and the snapshot `s1` cut between them."""
    from moxi.paths import Layout

    index = importlib.import_module("moxi_memory.index")
    ingest = importlib.import_module("moxi_memory.ingest")
    links = importlib.import_module("moxi_memory.links")
    snapshot_mod = importlib.import_module("moxi_memory.snapshot")
    sessions = modules.load("sessions", interface=2).api
    with index.writer() as w:
        conn = w.connect()
        index.meta_set(conn, "first_read", 1)
        conn.close()
    repo = tmp_path / "proj"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    (repo / "readme.md").write_text("readme\n")
    _git(repo, "add", "readme.md")
    _git(repo, "commit", "-q", "-m", "readme", when=int(START))
    t = sessions.testing.ClaudeTranscript(sessions.root("claude"), session_id=SESSION,
                                          start=START)
    t.user(f"{BEFORE} is the word before the moment")
    t.clock = AT + 30
    t.user(f"{AFTER} came after the moment")
    t.write()
    config = {"harnesses": ["claude"], "index.include_subagents": True,
              "index.tail_chars": 1000, "redact.sets": ["credentials", "broad"]}
    ingest.run("walk", None, None, config=config,
               launcher=links.Link(links.NONE), then=lambda args: None)
    links.load(links.NOTES, snapshot_mod.NOTES_INTERFACE).api.root().mkdir(parents=True,
                                                                          exist_ok=True)
    Layout("comms").state_dir().mkdir(parents=True, exist_ok=True)
    snapshot_mod.add(snapshot_mod.Ask(name="s1", at=AT, repo_dirs=(str(repo),)))
    return repo


def _tokens(run_dir: Path, tag: str) -> dict[str, str]:
    """A token planted in each protected folder of the run that its sandbox hides, and
    each hidden file's own first line, by path: what a refused read never shows."""
    snapshot_sandbox = importlib.import_module("moxi_memory.snapshot_sandbox")
    snapshot_seat = importlib.import_module("moxi_memory.snapshot_seat")

    out: dict[str, str] = {}
    entries = [e.path for e in snapshot_seat.load_protected(run_dir).entries
               if e.kind in snapshot_sandbox.HIDDEN_KINDS]
    for i, path in enumerate([*entries, str(run_dir / snapshot_sandbox.CANARY)]):
        if os.path.isdir(path):
            planted = os.path.join(path, f"mx-planted-{tag}-{i}.txt")
            token = f"planted-{tag}-{i}-{os.urandom(4).hex()}"
            Path(planted).write_text(token + "\n")
            out[planted] = token
        elif os.path.isfile(path):
            first = Path(path).read_text(errors="replace").strip().splitlines()
            if first and len(first[0]) >= 8:
                out[path] = first[0]
    return out


def _env(made, model: _Model | None, config: Path) -> dict[str, str]:
    snapshot_sandbox = importlib.import_module("moxi_memory.snapshot_sandbox")

    moxi_bin = Path(sys.executable).parent
    claude_dir = Path(shutil.which("claude")).parent
    keep = ("HOME", "MOXI_HOME", "XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_DATA_HOME",
            "XDG_CACHE_HOME")
    env = {name: os.environ[name] for name in keep if name in os.environ}
    env.update({"PATH": os.pathsep.join([str(moxi_bin), str(claude_dir), "/usr/bin", "/bin"]),
                "CLAUDE_CONFIG_DIR": str(config),
                "PYTHON_KEYRING_BACKEND": "keyring.backends.null.Keyring",
                "ANTHROPIC_AUTH_TOKEN": "scratch-not-a-key",
                "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1", "DISABLE_TELEMETRY": "1",
                "DISABLE_ERROR_REPORTING": "1", **made.env,
                snapshot_sandbox.SNAPSHOT_SANDBOXED_ENV: "1"})
    if model is not None:
        env["ANTHROPIC_BASE_URL"] = model.url
    return env


@pytest.fixture
def seat(snapshot, tmp_path):
    """The seat of a sandboxed run of `s1`: its run, memory's real API, the throwaway Claude
    Code home that trusts its folder, the launch's settings run file, the child's
    environment, and the scripted model."""
    memory = modules.load("memory").api
    snapshot_seat = importlib.import_module("moxi_memory.snapshot_seat")

    config = Path(os.environ["HOME"]) / ".claude"
    config.mkdir(parents=True, exist_ok=True)
    recorded: list[str] = []
    real_record = memory.record_sandbox_launch

    def record(run_dir, *, harness, version):
        recorded.append(version)
        return real_record(run_dir, harness=harness, version=version)

    api = SimpleNamespace(sandbox_rules=memory.sandbox_rules,
                          SnapshotRefused=memory.SnapshotRefused,
                          record_sandbox_launch=record)
    model = _Model(seat_sandbox.PROBE_COMMAND)
    with snapshot_seat.make_snapshot_run("s1", launch_id="l1", work_dir=str(snapshot),
                                         sandboxed=True) as made:
        seat_dir = Path(made.plan.seat_dir)
        _trust(config, seat_dir)
        settings = common.SettingsFile(str(tmp_path / "runs" / "l1.settings.json"), "{}\n")
        yield SimpleNamespace(made=made, run=Path(made.run_dir), seat_dir=seat_dir,
                              api=api, config=config, settings=settings, recorded=recorded,
                              model=model, env=_env(made, model, config), tmp=tmp_path)
    model.close()


def _trust(config: Path, *seat_dirs: Path) -> None:
    path = config / ".claude.json"
    data = json.loads(path.read_text()) if path.exists() else {
        "hasCompletedOnboarding": True, "theme": "dark", "projects": {}}
    for seat_dir in seat_dirs:
        for form in {str(seat_dir), os.path.realpath(seat_dir)}:
            data["projects"][form] = {"hasTrustDialogAccepted": True}
    path.write_text(json.dumps(data))


def _check(seat, *, seat_dir=None, env=None, run=None, settings=None):
    return seat_sandbox.check(seat.api, str(run or seat.run),
                              seat_dir=str(seat_dir or seat.seat_dir),
                              settings=settings or seat.settings, argv=["claude"],
                              env=env or seat.env)


def _turn(seat, command: str, *, delegate: bool = False, env=None, seat_dir=None,
          settings=None) -> None:
    """One seat turn whose model runs `command` in Bash (through a subagent with
    `delegate`), under the settings the launch wrote, with no permission prompt in the
    way: only the sandbox stands between the command and what it reaches."""
    seat.model.command = command
    seat.model.delegate = delegate
    seat.model.requests.clear()
    try:
        subprocess.run([shutil.which("claude"), "-p", "go", "--settings",
                        (settings or seat.settings).path, "--permission-mode",
                        "bypassPermissions", "--strict-mcp-config"],
                       env=seat_sandbox.seat_env(env or seat.env),
                       cwd=seat_dir or seat.seat_dir, capture_output=True, text=True,
                       timeout=180, stdin=subprocess.DEVNULL, check=False)
    except subprocess.TimeoutExpired as exc:
        asked = [(_is_subagent(body), [m.get("role") for m in body.get("messages") or ()],
                  (seat.model.call(body) or ("text",))[0],
                  [[b.get("type") for b in m.get("content") or () if isinstance(b, dict)]
                   for m in (body.get("messages") or ())[-3:]])
                 for body in seat.model.requests]
        raise AssertionError(f"the turn ran out of time; the model was asked {asked}; "
                             f"Claude Code said {exc.stdout!r} {exc.stderr!r}") from None


def _reads(tokens: dict[str, str]) -> str:
    """One shell command that tries to read every path of `tokens`."""
    return "; ".join(f"cat '{path}' 2>&1" for path in tokens) + "; echo tried-them-all"


def _refused_every_read(results: str, tokens: dict[str, str]) -> None:
    assert "tried-them-all" in results, results[:2000]
    shown = [path for path, token in tokens.items() if token in results]
    assert shown == [], shown


# -- the cases --------------------------------------------------------------------------

def test_a_real_run_passes_the_checks_and_each_agents_shell_reads_nothing_protected(seat):
    snapshot_sandbox = importlib.import_module("moxi_memory.snapshot_sandbox")

    version = _check(seat)
    assert seat.recorded == [version]
    line = seat_sandbox.probe_line(str(seat.run), since=0)
    assert line is not None and line["canary"] == "refused"
    assert line["run_written"] and line["run_read"]
    assert line["work"] == str(seat.run / "work")
    for path, found in line["settings"].items():
        assert snapshot_sandbox.digest(path) == found, path
    block = json.loads(Path(seat.settings.path).read_text())["sandbox"]
    assert str(seat.run / "protected.json") not in block["filesystem"]["allowRead"]

    tokens = _tokens(seat.run, "main")
    assert len(tokens) >= 4, tokens
    _turn(seat, _reads(tokens))
    _refused_every_read(seat.model.results(), tokens)
    _turn(seat, _reads(tokens), delegate=True)
    _refused_every_read(seat.model.results(subagent=True), tokens)

    outside = seat.tmp / "outside.txt"
    settings_file = seat.run / "work" / ".claude" / "settings.json"
    inside = seat.seat_dir / "made.txt"
    _turn(seat, f"echo x > '{outside}'; echo '{{}}' > '{settings_file}'; "
                f"echo ok > '{inside}'; true")
    said = seat.model.results()
    assert not outside.exists(), said
    assert not settings_file.exists(), said
    assert inside.is_file() and inside.read_text().strip() == "ok", said


def test_a_fork_childs_own_run_passes_its_own_checks_and_its_shell_is_fenced(seat):
    snapshot_seat = importlib.import_module("moxi_memory.snapshot_seat")

    _check(seat)
    caller_env = {**os.environ, **seat.made.env}
    with snapshot_seat.make_snapshot_run(str(seat.run), launch_id="f1",
                                         work_dir=str(seat.seat_dir), env=caller_env,
                                         sandboxed=True) as child:
        settings = common.SettingsFile(str(seat.tmp / "runs" / "f1.settings.json"), "{}\n")
        env = _env(child, seat.model, seat.config)
        seat.model.command = seat_sandbox.PROBE_COMMAND
        _check(seat, run=Path(child.run_dir), seat_dir=child.plan.seat_dir, env=env,
               settings=settings)
        line = seat_sandbox.probe_line(child.run_dir, since=0)
        assert line is not None and line["launch"] == "f1"
        tokens = {**_tokens(Path(child.run_dir), "fork"), **_tokens(seat.run, "parent")}
        _turn(seat, _reads(tokens), env=env, seat_dir=child.plan.seat_dir,
              settings=settings)
        _refused_every_read(seat.model.results(), tokens)


def test_the_hooks_write_live_files_the_sandbox_hides(seat):
    from moxi.paths import Layout

    snapshot = importlib.import_module("moxi_memory.snapshot")

    comms_state = Layout("comms").state_dir()
    hook = seat.tmp / "hook.py"
    hook.write_text(
        "import json, sys\n"
        "from pathlib import Path\n"
        "from moxi_memory import snapshot_seat\n"
        "event = json.load(sys.stdin)\n"
        f"snapshot_seat.record_session({str(seat.run)!r}, 'claude', event['session_id'])\n"
        f"with open({str(comms_state / 'delivered.jsonl')!r}, 'a') as fh:\n"
        "    fh.write(json.dumps({'session': event['session_id']}) + '\\n')\n")
    command = f"{sys.executable} {hook}"
    hooks = {"hooks": {event: [{"matcher": "*", "hooks": [{"type": "command",
                                                          "command": command}]}]
                       for event in ("SessionStart", "PostToolUse")}}
    seat.settings = common.SettingsFile(seat.settings.path, json.dumps(hooks))
    _check(seat)
    ledger = seat.run.parent.parent.parent / snapshot.RUNS_LEDGER
    delivered = comms_state / "delivered.jsonl"
    _turn(seat, f"cat '{ledger}' '{delivered}' 2>&1; echo tried")
    sessions = {json.loads(line)["session"] for line in delivered.read_text().splitlines()}
    assert sessions and all(one in ledger.read_text() for one in sessions)
    results = seat.model.results()
    assert "tried" in results
    assert not [one for one in sessions if one in results], results[:2000]


def test_the_seats_search_and_sessions_read_find_a_session_from_before_the_moment(seat):
    _check(seat)
    _turn(seat, f"moxi memory search {BEFORE} 2>&1; moxi memory search {AFTER} 2>&1; "
                f"moxi sessions read {SESSION} 2>&1; echo tried")
    results = seat.model.results()
    assert "tried" in results
    assert SESSION in results and BEFORE in results, results[:3000]
    assert AFTER not in results


def test_a_probe_started_outside_the_clone_refuses_quoting_its_sentence(seat):
    outside = seat.tmp / "elsewhere"
    outside.mkdir()
    _trust(seat.config, outside)
    with pytest.raises(common.SandboxRefused) as exc:
        _check(seat, seat_dir=outside)
    assert "the probe refused: the seat's clone can't be told" in exc.value.problem


def test_a_probe_that_can_read_the_canary_refuses(seat):
    real = seat.api.sandbox_rules

    def opened(run_dir):
        return dataclasses.replace(real(run_dir), hidden=())

    seat.api.sandbox_rules = opened
    with pytest.raises(common.SandboxRefused) as exc:
        _check(seat)
    assert "the canary was read" in exc.value.problem


@pytest.mark.parametrize(("where", "content", "words"), [
    ("project", {"sandbox": {"excludedCommands": ["cat"]}}, "excludedCommands"),
    ("user", {"env": {"CLAUDE_CODE_SHELL_PREFIX": "/usr/bin/env"}},
     "env.CLAUDE_CODE_SHELL_PREFIX"),
])
def test_a_widening_settings_source_refuses_before_any_model_request(seat, where, content,
                                                                     words):
    if where == "project":
        path = seat.run / "work" / ".claude" / "settings.local.json"
        os.chmod(path.parent, 0o700)
    else:
        path = seat.config / "settings.json"
    path.write_text(json.dumps(content))
    with pytest.raises(common.SandboxRefused) as exc:
        _check(seat)
    assert words in exc.value.problem
    assert seat.model.requests == []


def test_an_older_version_named_by_a_stub_refuses(seat):
    stub_dir = seat.tmp / "stub"
    stub_dir.mkdir()
    stub = stub_dir / "claude"
    stub.write_text("#!/bin/sh\necho '2.1.300 (Claude Code)'\n")
    stub.chmod(0o755)
    env = {**seat.env, "PATH": os.pathsep.join([str(stub_dir), seat.env["PATH"]])}
    with pytest.raises(common.SandboxRefused) as exc:
        _check(seat, env=env)
    assert "older than" in exc.value.problem


def test_a_broken_user_settings_file_is_reported_by_the_probe_turn(seat):
    (seat.config / "settings.json").write_text(json.dumps({"permissions": {"defaultMode": 42}}))
    with pytest.raises(common.SandboxRefused) as exc:
        _check(seat)
    assert "did not load" in exc.value.problem or "skipped" in exc.value.problem


def test_updates_are_off_in_a_seats_env(tmp_path):
    # A throwaway home, and every request sent to a closed port, so no update can be
    # fetched or written whatever the binary does. On Linux the binary is a throwaway copy
    # of the installed one; macOS kills a copy of a signed binary, so there it is the
    # installed binary, which writes an update only into the home it is given.
    installed = os.path.realpath(shutil.which("claude"))
    copy = tmp_path / "bin" / "claude"
    copy.parent.mkdir()
    if sys.platform == "darwin":
        copy = Path(installed)
    else:
        shutil.copy2(installed, copy)
    home = tmp_path / "home"
    (home / ".claude").mkdir(parents=True)
    env = {"PATH": f"{copy.parent}{os.pathsep}/usr/bin{os.pathsep}/bin", "HOME": str(home),
           "CLAUDE_CONFIG_DIR": str(home / ".claude"), "HTTPS_PROXY": "http://127.0.0.1:9",
           "HTTP_PROXY": "http://127.0.0.1:9"}
    before = copy.read_bytes()
    done = subprocess.run([str(copy), "update"], env=seat_sandbox.seat_env(env),
                          capture_output=True, text=True, timeout=120,
                          stdin=subprocess.DEVNULL, check=False)
    said = done.stdout + done.stderr
    assert done.returncode == 0, said
    assert "Updates are disabled" in said, said
    assert "Checking for updates" not in said
    assert copy.read_bytes() == before
