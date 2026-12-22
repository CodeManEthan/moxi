"""A stub `codex` binary for the host entry's process tests: an app-server and a window.

`codex app-server --listen unix://SOCK [-c KEY=VALUE]...` serves a WebSocket on the unix
socket with the app-server methods the host calls, and
`codex -c ... resume THREAD --remote unix://SOCK` is a window that stays up until told
to quit. No model runs: a turn completes a moment after it starts.

Driven by the environment it inherits from the host:

    FAKE_CODEX_DIR        a folder for its records:
                            events.jsonl   one line per process event
                            calls.jsonl    every request the app-server answered
                            threads.json   the threads, so a later app-server resumes them
                            quit           made by a test: the window exits 0
    FAKE_CODEX_UNTRUSTED  set: `hooks/list` lists every turns hook as untrusted
    FAKE_CODEX_REPORT     a JSON sandbox policy every load answer reports, in place of
                          the one the load asked for
    FAKE_CODEX_ECHO       a variable name: its value in the app-server's environment is
                          written into the app-server's start event
    FAKE_CODEX_LIMITS     JSON: what `account/rateLimits/read` answers (else `LIMITS`);
                          `error` answers it with an error
    FAKE_CODEX_NO_INJECT  set: the app-server has no `thread/inject_items`, as an older
                          Codex
    FAKE_CODEX_HOOKS_ERROR  set: `hooks/list` answers with an error
    FAKE_CODEX_SILENT     set: the app-server opens its socket and never answers
    FAKE_CODEX_TTY        how `features list` answers for `unified_exec_tty`: `absent`
                          leaves its row out, `on` reads true whatever is set, `hang`
                          never answers; else the row is the last `-c` given for it, then
                          `CODEX_HOME`'s config.toml, then true
    FAKE_CODEX_CHILD      set: the window and the app-server each start one long-lived
                          child and record its pid in their event, as `child`
    FAKE_CODEX_VERSION    what `codex --version` prints, in place of `VERSION_LINE`;
                          `hang` records a `version` event (with its `child`, as
                          above) and never answers

`codex features list [-c KEY=VALUE]...` prints a feature list, and exits 1 with a reason
when the config.toml doesn't parse.

`hooks/list` also lists the user's hooks in `CODEX_HOME` (else `~/.codex`), from
`hooks.json` and the `[hooks]` table of `config.toml`, each trusted by Codex's rule: the
`hooks.state` entry at its key in `config.toml` against the hash of its event, handler and
matcher (`user_hooks`).

Each event records the process's pid, parent, process group and session, and whether
its stdin is a terminal. The window's event also says whether its stdin and stdout are a
console (on Windows by the console's mode, which the NUL device lacks; elsewhere by
`isatty`). On Windows the window turns line input, echo and processed input off in the
console's input mode, as Codex does, and puts nothing back, so a test sees who does.
"""

from __future__ import annotations

import contextlib
import json
import os
import signal
import subprocess
import sys
import threading
import time
import tomllib
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
#: The console input mode bits the window turns off on Windows: processed input, line
#: input and echo.
RAW_INPUT_OFF = 0x0001 | 0x0002 | 0x0004
# The children `FAKE_CODEX_CHILD` starts, held so they are never collected.
_children: list = []
#: What `codex --version` prints by default: a version the host takes on Windows.
VERSION_LINE = "codex-cli 0.172.0 (stub)"
#: What `account/rateLimits/read` answers by default: the shape Codex 0.153 gave.
LIMITS = {"rateLimits": {"limitId": "codex", "primary": {"usedPercent": 12,
                                                         "windowDurationMins": 300}},
          "accountId": "acct-fake", "planType": "pro"}


def install(bin_dir: Path, name: str = "codex") -> Path:
    """Write a stand-in program `name` into `bin_dir` that runs this stub, and return its
    path."""
    from moxi_dev.testing import console_script

    bin_dir.mkdir(parents=True, exist_ok=True)
    return console_script(bin_dir, name, (
        "import sys\n"
        f"sys.path.insert(0, {str(HERE)!r})\n"
        "import fake_codex\n"
        "sys.exit(fake_codex.main(sys.argv[1:]))\n"))


def records() -> Path | None:
    value = os.environ.get("FAKE_CODEX_DIR")
    return Path(value) if value else None


def event(kind: str, **fields) -> None:
    records_dir = records()
    if records_dir is None:
        return
    try:
        stdin_tty = os.isatty(0)
    except OSError:
        stdin_tty = None
    line = {"event": kind, "pid": os.getpid(), "ppid": os.getppid(),
            "pgid": os.getpgrp() if os.name == "posix" else None,
            "sid": os.getsid(0) if os.name == "posix" else None, "stdin_tty": stdin_tty,
            "t": time.time(), **fields}
    with open(records_dir / "events.jsonl", "a") as fh:
        fh.write(json.dumps(line) + "\n")


def child() -> int | None:
    """With `FAKE_CODEX_CHILD` set, start one long-lived child and return its pid."""
    if not os.environ.get("FAKE_CODEX_CHILD"):
        return None
    python = getattr(sys, "_base_executable", None) or sys.executable
    started = subprocess.Popen([python, "-c", "import time; time.sleep(3600)"],
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL)
    _children.append(started)
    return started.pid


def console_mode(fd: int) -> int | None:
    """The console mode of `fd` on Windows, or None when it is not a console."""
    import ctypes
    import msvcrt
    from ctypes import wintypes

    mode = wintypes.DWORD()
    try:
        handle = msvcrt.get_osfhandle(fd)
    except OSError:
        return None
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    if not kernel.GetConsoleMode(wintypes.HANDLE(handle), ctypes.byref(mode)):
        return None
    return mode.value


def is_console(fd: int) -> bool | None:
    if os.name == "nt":
        return console_mode(fd) is not None
    try:
        return os.isatty(fd)
    except OSError:
        return None


def events(records_dir: Path, kind: str | None = None) -> list[dict]:
    path = records_dir / "events.jsonl"
    if not path.exists():
        return []
    found = [json.loads(line) for line in path.read_text().splitlines() if line]
    return [e for e in found if kind is None or e["event"] == kind]


def end_recorded(records_dir: Path) -> list[int]:
    """End every process the events name that still runs (each event's process and its
    `child`), and wait until all are gone; the pids that still run when the wait is over.
    A process that started after its event was written has a pid the system gave out
    again: it is left alone."""
    from moxi import proc as moxi_proc
    from moxi_dev.testing import PROC_WAIT_S

    # SIGTERM is TerminateProcess on Windows, which has no SIGKILL.
    kill = getattr(signal, "SIGKILL", signal.SIGTERM)
    deadline = time.monotonic() + PROC_WAIT_S
    while True:
        left = []
        for item in events(records_dir):
            for pid in (item["pid"], item.get("child")):
                found = moxi_proc.identity(pid) if pid and pid != os.getpid() else None
                # A start time read is right to within a second.
                if (found is not None and found.started <= item["t"] + 1
                        and moxi_proc.alive(found)):
                    left.append(pid)
        if not left or time.monotonic() > deadline:
            return left
        for pid in left:
            with contextlib.suppress(OSError):
                os.kill(pid, kill)
        time.sleep(0.05)


def calls(records_dir: Path) -> list[dict]:
    path = records_dir / "calls.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line]


def version() -> int:
    said = os.environ.get("FAKE_CODEX_VERSION") or VERSION_LINE
    if said == "hang":
        event("version", child=child())
        while True:
            time.sleep(0.05)
    print(said)
    return 0


def main(argv: list[str]) -> int:
    if argv[:1] == ["--version"]:
        return version()
    if argv[:2] == ["features", "list"]:
        return features(argv[2:])
    if argv[:1] == ["app-server"]:
        socket = argv[argv.index("--listen") + 1].removeprefix("unix://")
        return AppServer(socket, argv).run()
    if "resume" in argv and "--remote" in argv:
        return window(argv[argv.index("resume") + 1])
    print(f"fake codex: unknown command {argv}", file=sys.stderr)
    return 2


# -- the feature list --------------------------------------------------------------------

def features(flags: list[str]) -> int:
    event("features", flags=flags, cwd=os.getcwd())
    given = os.environ.get("FAKE_CODEX_TTY")
    while given == "hang":
        time.sleep(0.05)
    config = codex_home() / "config.toml"
    try:
        value = tomllib.loads(config.read_text() if config.exists() else "").get(
            "features", {}).get("unified_exec_tty", True)
    except tomllib.TOMLDecodeError as exc:
        print(f"Error: failed to load configuration\n\nCaused by:\n    {config}: {exc}",
              file=sys.stderr)
        return 1
    for word in flags:
        key, _, text = word.partition("=")
        if key == "features.unified_exec_tty":
            value = text == "true"
    rows = {"hooks": True, "unified_exec": True, "unified_exec_tty": value or given == "on"}
    if given == "absent":
        del rows["unified_exec_tty"]
    for name, on in rows.items():
        print(f"{name:<40} {'under development':<18} {str(on).lower()}")
    return 0


# -- the app-server ----------------------------------------------------------------------

class _Error(Exception):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code, self.message = code, message


class AppServer:
    def __init__(self, socket: str, argv: list[str]):
        self.socket = socket
        self.argv = argv
        self.keys = _hook_keys(argv)
        self.lock = threading.RLock()
        self.conns: list = []
        self.threads: dict = {}
        self.store = records() / "threads.json" if records() is not None else None
        if self.store is not None and self.store.exists():
            self.threads = json.loads(self.store.read_text())
            for thread in self.threads.values():
                thread["loaded"] = None

    def run(self) -> int:
        from websockets.sync.server import unix_serve

        import unix_listener

        stop = threading.Event()
        signal.signal(signal.SIGTERM, lambda *_: stop.set())
        server = unix_serve(self.handle, sock=unix_listener.listen(self.socket),
                            compression=None)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        echo = os.environ.get("FAKE_CODEX_ECHO")
        event("app-server", echo=os.environ.get(echo) if echo else None,
              argv=self.argv, child=child())
        while not stop.wait(0.05):
            pass
        server.shutdown()
        event("app-server-exit")
        return 0

    def handle(self, ws) -> None:
        if os.environ.get("FAKE_CODEX_SILENT"):
            for _ in ws:
                pass
            return
        with self.lock:
            self.conns.append(ws)
        try:
            for raw in ws:
                message = json.loads(raw)
                rid = message.get("id")
                if rid is None:
                    continue
                method, params = message.get("method"), message.get("params") or {}
                records_dir = records()
                if records_dir is not None:
                    with open(records_dir / "calls.jsonl", "a") as fh:
                        fh.write(json.dumps({"pid": os.getpid(), "method": method,
                                            "params": params}) + "\n")
                try:
                    frame = {"id": rid, "result": self.answer(method, params)}
                except _Error as exc:
                    frame = {"id": rid, "error": {"code": exc.code,
                                                  "message": exc.message}}
                self.send(ws, frame)
        except Exception:  # noqa: BLE001 - a dropped connection
            pass
        finally:
            with self.lock:
                if ws in self.conns:
                    self.conns.remove(ws)

    def send(self, ws, frame: dict) -> None:
        with self.lock:
            try:
                ws.send(json.dumps(frame))
            except Exception:  # noqa: BLE001
                pass

    def notify(self, method: str, params: dict) -> None:
        with self.lock:
            conns = list(self.conns)
        for ws in conns:
            self.send(ws, {"jsonrpc": "2.0", "method": method, "params": params})

    def save(self) -> None:
        if self.store is not None:
            kept = {tid: {k: v for k, v in t.items() if k != "loaded"}
                    for tid, t in self.threads.items()}
            self.store.write_text(json.dumps(kept))

    def answer(self, method: str, params: dict) -> dict:
        if method == "initialize":
            return {"userAgent": "fake/0.160.0"}
        if method == "hooks/list":
            if os.environ.get("FAKE_CODEX_HOOKS_ERROR"):
                raise _Error(-32603, "hooks/list failed in the stub")
            trust = "untrusted" if os.environ.get("FAKE_CODEX_UNTRUSTED") else "trusted"
            hooks = [{"key": key, "enabled": True, "trustStatus": trust}
                     for key in self.keys]
            return {"data": [{"hooks": user_hooks() + hooks}]}
        if method == "thread/start":
            thread = {"id": str(uuid.uuid4()), "cwd": params.get("cwd"), "turns": [],
                      "loaded": _policy(params)}
            with self.lock:
                self.threads[thread["id"]] = thread
                self.save()
            return self.load_answer(thread)
        if method == "thread/resume":
            thread = self.thread(params)
            with self.lock:
                if thread.get("loaded") is None:
                    if not thread["turns"] and not thread.get("injected"):
                        raise _Error(-32600, f"no rollout found for thread id "
                                             f"{thread['id']}")
                    thread["loaded"] = _policy(params)
            return self.load_answer(thread)
        if method == "thread/fork":
            # A copy of the thread's history in a new thread, whose rollout is written at
            # once, so a later app-server resumes it.
            parent = self.thread(params)
            thread = {"id": str(uuid.uuid4()), "cwd": params.get("cwd") or parent["cwd"],
                      "turns": [dict(t) for t in parent["turns"]],
                      "injected": parent.get("injected", 0) or 1,
                      "forked_from": parent["id"], "loaded": _policy(params)}
            with self.lock:
                self.threads[thread["id"]] = thread
                self.save()
            return self.load_answer(thread)
        if method == "thread/inject_items" and not os.environ.get("FAKE_CODEX_NO_INJECT"):
            thread = self.thread(params)
            if not params.get("items"):
                raise _Error(-32600, "items must not be empty")
            with self.lock:
                # The item writes the rollout, so a later app-server resumes the thread.
                thread["injected"] = thread.get("injected", 0) + len(params["items"])
                self.save()
            return {}
        if method == "turn/start":
            thread = self.thread(params)
            turn = {"id": str(uuid.uuid4()), "status": "inProgress"}
            with self.lock:
                thread["turns"].append(turn)
                self.save()
            self.notify("turn/started", {"threadId": thread["id"], "turn": dict(turn)})
            threading.Timer(0.1, self.complete, args=(thread, turn)).start()
            return {"turn": dict(turn)}
        if method == "turn/steer":
            raise _Error(-32600, "no active turn to steer")
        if method == "thread/turns/list":
            thread = self.thread(params)
            return {"data": [dict(t) for t in reversed(thread["turns"])]}
        if method == "thread/read":
            thread = self.thread(params)
            return {"thread": {"id": thread["id"], "turns": []}}
        if method == "thread/backgroundTerminals/list":
            return {"data": []}
        if method == "account/rateLimits/read":
            given = os.environ.get("FAKE_CODEX_LIMITS")
            if given == "error":
                raise _Error(-32603, "rate limits are not available")
            return json.loads(given) if given else LIMITS
        raise _Error(-32601, f"method not found: {method}")

    def thread(self, params: dict) -> dict:
        with self.lock:
            thread = self.threads.get(params.get("threadId"))
        if thread is None:
            raise _Error(-32600, f"thread not found: {params.get('threadId')}")
        return thread

    def load_answer(self, thread: dict) -> dict:
        report = os.environ.get("FAKE_CODEX_REPORT")
        sandbox = json.loads(report) if report else thread["loaded"]
        return {"thread": {"id": thread["id"], "status": {"type": "idle"},
                           "cwd": thread["cwd"], "turns": []},
                "sandbox": sandbox, "cwd": thread["cwd"]}

    def complete(self, thread: dict, turn: dict) -> None:
        with self.lock:
            turn["status"] = "completed"
            self.save()
        self.notify("turn/completed", {"threadId": thread["id"], "turn": dict(turn)})


def _policy(params: dict) -> dict:
    mode = params.get("sandbox")
    settings = (params.get("config") or {}).get("sandbox_workspace_write") or {}
    if mode == "workspace-write":
        return {"type": "workspaceWrite",
                "writableRoots": list(settings.get("writable_roots") or []),
                "networkAccess": bool(settings.get("network_access"))}
    if mode == "danger-full-access":
        return {"type": "dangerFullAccess"}
    return {"type": "readOnly", "networkAccess": False}


def _label(event_name: str) -> str:
    return "".join("_" + ch.lower() if ch.isupper() else ch for ch in event_name).lstrip("_")


def _hash(label: str, handler: dict, matcher) -> str:
    import hashlib

    one = {"type": handler.get("type", "command"), "command": handler.get("command"),
           "timeout": handler.get("timeout", 600), "async": bool(handler.get("async", False))}
    ident = {"event_name": label, "hooks": [one]}
    if matcher is not None:
        ident["matcher"] = matcher
    blob = json.dumps(ident, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(blob.encode("utf-8")).hexdigest()


def codex_home() -> Path:
    given = os.environ.get("CODEX_HOME")
    return Path(os.path.realpath(given)) if given else Path.home() / ".codex"


def user_hooks() -> list[dict]:
    """The user layer's hooks, as Codex lists them: each handler's key, matcher, whether
    it is enabled and its trust by the `hooks.state` entry at its key."""
    home = codex_home()
    config: dict = {}
    if (home / "config.toml").exists():
        config = tomllib.loads((home / "config.toml").read_text())
    state = (config.get("hooks") or {}).get("state") or {}
    sources = []
    if (home / "hooks.json").exists():
        sources.append((home / "hooks.json",
                        json.loads((home / "hooks.json").read_text()).get("hooks") or {}))
    sources.append((home / "config.toml", config.get("hooks") or {}))
    listed = []
    for path, hooks in sources:
        for event_name, groups in hooks.items():
            if event_name == "state" or not isinstance(groups, list):
                continue
            label = _label(event_name)
            for g, group in enumerate(groups):
                for h, handler in enumerate(group.get("hooks") or []):
                    key = f"{path}:{label}:{g}:{h}"
                    current = _hash(label, handler, group.get("matcher"))
                    entry = state.get(key) or {}
                    trusted = entry.get("trusted_hash")
                    listed.append({
                        "key": key, "source": "user", "matcher": group.get("matcher"),
                        "enabled": entry.get("enabled", True), "currentHash": current,
                        "trustStatus": ("untrusted" if not trusted else
                                        "trusted" if trusted == current else "modified")})
    return listed


def _hook_keys(argv: list[str]) -> list[str]:
    """The hook keys the host trusts, from its `-c hooks.state={...}`."""
    for i, flag in enumerate(argv[:-1]):
        value = argv[i + 1]
        if flag == "-c" and value.startswith("hooks.state="):
            return list(tomllib.loads(f"v = {value.partition('=')[2]}")["v"])
    return []


# -- the window --------------------------------------------------------------------------

def window(thread_id: str) -> int:
    try:
        foreground = os.tcgetpgrp(0) == os.getpgrp()
    except (OSError, AttributeError):    # Windows has no terminal process groups
        foreground = None
    console = None
    if os.name == "nt":
        import ctypes
        import msvcrt
        from ctypes import wintypes

        console = console_mode(0)
        if console is not None:
            kernel = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel.SetConsoleMode(wintypes.HANDLE(msvcrt.get_osfhandle(0)),
                                  wintypes.DWORD(console & ~RAW_INPUT_OFF))
    event("window", thread=thread_id, foreground=foreground, console=console,
          stdin_console=is_console(0), stdout_console=is_console(1), child=child())
    quit_file = records() / "quit" if records() is not None else None

    def ended(*_):
        event("window-exit", why="SIGTERM")
        os._exit(0)

    signal.signal(signal.SIGTERM, ended)
    while True:
        time.sleep(0.05)
        if quit_file is not None and quit_file.exists():
            quit_file.unlink()
            event("window-exit", why="quit")
            return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
