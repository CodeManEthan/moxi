"""A stub `codex` executable: the fake app-server, and a stub window, behind one binary.

The wrapper spawns `codex app-server --listen unix://SOCK` and, under `--window`,
`codex -c check_for_update_on_startup=false resume <thread> --remote unix://SOCK`. This
stub answers both, so the real wrapper can be run end to end with no model and no
network. `--version` prints a version line.

Everything it does is driven by the environment it inherits from the wrapper:

    FAKE_CODEX_DIR       a directory for its records:
                           events.jsonl   one line per process event (start, stop, exit)
                           calls.jsonl    every request the app-server received
                           threads.json   the threads, so a respawned app-server finds them
                           control.path   where the app-server's JSON-lines control
                                         socket is: `control.sock` beside it, or one
                                         under the temp directory when that path is
                                         too long for a Unix socket
    FAKE_CODEX_TAG       a label written into every event (which copy of the stub ran)
    FAKE_CODEX_SELF      set by the installed program: the path it was run as
    FAKE_CODEX_WINDOW    comma-separated window behaviours:
                           alt           enter the alternate screen and hide the cursor
                           raw           put the terminal in raw mode
                           exit-on-drop  exit 0 when the app-server connection drops
                           exit-after=S  exit 0 after S seconds, as an operator's quit
                           stop-self=S   after S seconds stop its own process group, as
                                         Codex does on Ctrl-Z, then exit 0 once continued
                           term-exit-0   on SIGTERM exit 0 at once, still on the alternate
                                         screen (a window killed from outside)
                           quit-file     exit 0, as an operator's quit, once a file named
                                         `quit` appears in FAKE_CODEX_DIR (it is removed)
                         Without exit-on-drop it stays up when the connection drops.

The app-server and its control socket listen through turns' link (`unix_link`), so they
serve on Windows too; there the installed program is a `codex.exe` (`console_script`),
elsewhere a sh script.

Control socket ops (one JSON object per line, one answer per line):
    {"op": "complete", "status": "completed"}   end the live turn of every thread
    {"op": "threads"}                           the threads and their turn statuses
    {"op": "pid"}                               the app-server's pid
"""

from __future__ import annotations

import json
import os
import signal
import socket
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "src"))

#: Turns' host on Windows takes no Codex before 0.172.0.
VERSION = "codex-cli 0.172.0 (stub)"
WINDOWS = sys.platform == "win32"


def record_dir() -> Path | None:
    value = os.environ.get("FAKE_CODEX_DIR")
    return Path(value) if value else None


def event(kind: str, **fields) -> None:
    records_dir = record_dir()
    if records_dir is None:
        return
    line = {"event": kind, "tag": os.environ.get("FAKE_CODEX_TAG", ""),
            "self": os.environ.get("FAKE_CODEX_SELF", ""),
            "pid": os.getpid(), "pgid": os.getpgrp() if os.name == "posix" else None,
            "t": time.time(), **fields}
    with open(records_dir / "events.jsonl", "a") as fh:
        fh.write(json.dumps(line) + "\n")


# --------------------------------------------------------------------------- app-server

def shell_hook_runner(argv):
    import subprocess
    import tomllib
    commands = {}
    for i, flag in enumerate(argv[:-1]):
        value = argv[i + 1]
        if flag == "-c" and value.startswith("hooks.") and not value.startswith("hooks.state="):
            key, _, rest = value.partition("=")
            commands[key.split(".", 1)[1]] = \
                tomllib.loads(f"v = {rest}")["v"][0]["hooks"][0]["command"]

    def run(hook_event, payload):
        command = commands.get(hook_event)
        if command:
            subprocess.run(command, shell=True, input=json.dumps(payload), text=True,
                           timeout=10, capture_output=True)
    return run


def app_server(socket_path: str) -> int:
    from fake_app_server import FakeAppServer

    records_dir = record_dir()

    class StubServer(FakeAppServer):
        def _dispatch(self, conn, msg):
            if records_dir is not None and msg.get("method"):
                with open(records_dir / "calls.jsonl", "a") as fh:
                    fh.write(json.dumps({"pid": os.getpid(), "method": msg.get("method"),
                                        "params": msg.get("params") or {}}) + "\n")
            return super()._dispatch(conn, msg)

        if WINDOWS:
            def start(self):
                # websockets binds a Unix socket by path only where Python has AF_UNIX.
                from websockets.sync.server import unix_serve

                self._server = unix_serve(self._handle, sock=_Listener(self.socket_path),
                                          compression=None,
                                          process_request=self._no_deflate)
                self._thread = threading.Thread(target=self._server.serve_forever,
                                                daemon=True)
                self._thread.start()
                return self

    store = str(records_dir / "threads.json") if records_dir is not None else None
    server = StubServer(socket_path, store=store)
    # Codex's hooks: listed and trusted as 0.153 would list them, and each run as Codex
    # runs it, through the shell with its JSON on stdin.
    server.hook_states = FakeAppServer.hook_states_from_argv(sys.argv)
    server.hook_runner = shell_hook_runner(sys.argv)
    server.load_store()
    server.start()
    event("app-server", argv=sys.argv, socket=socket_path)
    control_path = None
    if records_dir is not None:
        control_path = control_socket_path(records_dir)
        threading.Thread(target=control, args=(server, control_path),
                         daemon=True).start()
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    while not stop.wait(0.1):
        pass
    # The exit waits on no other thread. A graceful `server.stop()` hands off to the
    # serve thread, closes each open connection with a closing handshake and waits for
    # every handler thread; on a loaded machine that outlasts the host's grace and the
    # host kills the process before it writes its exit. Nothing is saved at the stop
    # (`threads.json` is written at each change), and the kernel closes the sockets.
    with_suppress(os.unlink, socket_path)
    if control_path is not None and control_path.parent != records_dir:
        with_suppress(os.unlink, str(control_path))
        with_suppress(os.rmdir, str(control_path.parent))
    event("app-server-exit")
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(0)


#: The longest Unix socket path every system binds: macOS caps a socket address at 104 bytes.
SOCKET_PATH_MAX_BYTES = 100


def control_socket_path(records_dir: Path) -> Path:
    """Where the control socket goes, recorded in `control.path` for `control_call`:
    `control.sock` in the records directory, or, when that path is too long to bind (a
    long temp root on macOS), `control.sock` in a new directory under the temp root."""
    import tempfile

    path = records_dir / "control.sock"
    if len(os.fsencode(path)) > SOCKET_PATH_MAX_BYTES:
        path = Path(tempfile.mkdtemp(prefix="fcx-")) / "control.sock"
    (records_dir / "control.path").write_text(str(path))
    return path


class _Listener:
    """turns' Windows listener (`unix_link.listen`) as websockets reads a listener: by its
    family, as it knows no Unix one on Windows, and with an address pair from `accept`."""

    family = socket.AF_INET

    def __init__(self, path) -> None:
        from moxi_turns import unix_link

        self._listener = unix_link.listen(path)

    def accept(self):
        sock, path = self._listener.accept()
        return sock, (path, 0)

    def getsockname(self):
        return self._listener.getsockname(), 0

    def fileno(self) -> int:
        return self._listener.fileno()

    def close(self) -> None:
        self._listener.close()


def control(server, path: Path) -> None:
    from moxi_turns import unix_link

    with_suppress(os.unlink, str(path))
    listener = unix_link.listen(path, 4)
    while True:
        conn, _ = listener.accept()
        threading.Thread(target=serve_control, args=(server, conn), daemon=True).start()


def serve_control(server, conn) -> None:
    with conn, conn.makefile("rw") as f:
        for line in f:
            op = json.loads(line)
            answer: dict = {"ok": True}
            if op.get("op") == "complete":
                done = []
                for thread_id in list(server.threads):
                    if server.active_turn_id(thread_id):
                        done.append(server.complete_turn(thread_id,
                                                         op.get("status", "completed")))
                answer["turns"] = done
            elif op.get("op") == "threads":
                answer["threads"] = {tid: [t["status"] for t in thread["turns"]]
                                     for tid, thread in server.threads.items()}
            elif op.get("op") == "pid":
                answer["pid"] = os.getpid()
            f.write(json.dumps(answer) + "\n")
            f.flush()


# --------------------------------------------------------------------------- window

def window(thread_id: str, remote: str) -> int:
    modes = dict(part.partition("=")[::2] for part in
                 os.environ.get("FAKE_CODEX_WINDOW", "").split(",") if part)
    event("window", argv=sys.argv, thread=thread_id,
          foreground=foreground(), modes=modes)
    dropped = threading.Event()
    client = AppServerClient(remote.removeprefix("unix://"), on_close=dropped.set,
                             timeout=5.0)
    try:
        client.connect()
        client.initialize()
        client.call("thread/resume", {"threadId": thread_id})
    except Exception as exc:                                   # noqa: BLE001
        print(f"Failed to resume session: thread/resume failed during TUI bootstrap: "
              f"{exc}", file=sys.stderr, flush=True)
        event("window-exit", code=1, why=str(exc))
        return 1
    if "term-exit-0" in modes:
        def killed(*_):
            event("window-exit", code=0, why="SIGTERM")
            os._exit(0)
        signal.signal(signal.SIGTERM, killed)
    if "raw" in modes and os.isatty(0):
        import tty
        tty.setraw(0)
    if "alt" in modes:
        os.write(1, b"\x1b[?1049h\x1b[?25l")
    started = time.monotonic()
    stop_after = float(modes["stop-self"]) if "stop-self" in modes else None
    exit_after = float(modes["exit-after"]) if "exit-after" in modes else None
    while True:
        time.sleep(0.05)
        elapsed = time.monotonic() - started
        if stop_after is not None and elapsed >= stop_after:
            stop_after = None
            event("window-stopping")
            os.killpg(os.getpgrp(), signal.SIGTSTP)
            event("window-continued", foreground=foreground())
            time.sleep(0.2)
            leave(modes)
            event("window-exit", code=0, why="continued")
            return 0
        if dropped.is_set() and "exit-on-drop" in modes:
            event("window-exit", code=0, why="connection dropped")
            return 0
        quit_file = record_dir() / "quit" if record_dir() is not None else None
        if "quit-file" in modes and quit_file is not None and quit_file.exists():
            with_suppress(os.unlink, str(quit_file))
            leave(modes)
            event("window-exit", code=0, why="quit")
            client.close()
            return 0
        if exit_after is not None and elapsed >= exit_after:
            leave(modes)
            event("window-exit", code=0, why="quit")
            client.close()
            return 0


class AppServerClient:
    """The window's link: a WebSocket over the app-server's Unix socket, enough to
    initialize and resume one thread, and to notice the connection drop."""

    def __init__(self, path, *, on_close, timeout):
        self.path, self.on_close, self.timeout = path, on_close, timeout
        self.ws = None
        self.n = 0

    def connect(self):
        from websockets.sync.client import unix_connect

        self.ws = unix_connect(self.path, uri="ws://localhost/", compression=None,
                               open_timeout=self.timeout)
        threading.Thread(target=self._drain, daemon=True).start()
        return self

    def _drain(self):
        try:
            for _ in self.ws:
                pass
        except Exception:                                    # noqa: BLE001
            pass
        self.on_close()

    def call(self, method, params=None):
        self.n += 1
        self.ws.send(json.dumps({"jsonrpc": "2.0", "id": self.n, "method": method,
                                 "params": params or {}}))

    def initialize(self):
        self.call("initialize", {"clientInfo": {"name": "fake-window", "version": "0"}})

    def close(self):
        if self.ws is not None:
            self.ws.close()


def leave(modes) -> None:
    """A quit the operator types leaves the alternate screen itself."""
    if "alt" in modes:
        os.write(1, b"\x1b[?1049l\x1b[?25h")


def foreground() -> bool | None:
    try:
        return os.tcgetpgrp(0) == os.getpgrp()
    except OSError:
        return None


def with_suppress(fn, *args) -> None:
    try:
        fn(*args)
    except OSError:
        pass


def main(argv) -> int:
    if "--version" in argv:
        print(VERSION)
        return 0
    if argv[:1] == ["app-server"]:
        return app_server(argv[argv.index("--listen") + 1].removeprefix("unix://"))
    if "resume" in argv:
        return window(argv[argv.index("resume") + 1], argv[argv.index("--remote") + 1])
    print(f"fake codex: unknown arguments {argv}", file=sys.stderr)
    return 2


def install(bin_dir: Path, *, tag: str = "", name: str = "codex") -> Path:
    """Write an executable `codex` into `directory` that runs this stub, and return its
    path: a `codex.exe` on Windows, a sh script elsewhere."""
    bin_dir.mkdir(parents=True, exist_ok=True)
    if WINDOWS:
        from moxi_dev.testing import console_script

        return console_script(bin_dir, name, (
            "import os, sys\n"
            f"os.environ.setdefault('FAKE_CODEX_TAG', {tag!r})\n"
            "os.environ['FAKE_CODEX_SELF'] = __file__\n"
            f"sys.path.insert(0, {str(HERE)!r})\n"
            "import fake_codex\n"
            "sys.exit(fake_codex.main(sys.argv[1:]))\n"))
    script = bin_dir / name
    script.write_text(f"#!/bin/sh\nFAKE_CODEX_TAG=${{FAKE_CODEX_TAG:-{tag}}} "
                      f"FAKE_CODEX_SELF=\"$0\" "
                      f"exec {sys.executable} {Path(__file__).resolve()} \"$@\"\n")
    script.chmod(0o755)
    return script


def control_call(records_dir: Path, op: dict, timeout: float = 5.0) -> dict:
    """One control op against the stub app-server whose records are in `directory`."""
    from moxi_turns import unix_link

    with unix_link.connect((records_dir / "control.path").read_text(), timeout) as s:
        s.settimeout(timeout)
        with s.makefile("rw") as f:
            f.write(json.dumps(op) + "\n")
            f.flush()
            return json.loads(f.readline())


def _written(path: Path) -> list:
    """The rows of a log the stand-in may still be writing: a last line with no line end
    is only half there, and the next read has it."""
    if not path.exists():
        return []
    text = path.read_text()
    whole = text[:text.rfind("\n") + 1]
    return [json.loads(line) for line in whole.splitlines() if line.strip()]


def events(records_dir: Path) -> list:
    return _written(records_dir / "events.jsonl")


def calls(records_dir: Path, method: str | None = None) -> list:
    rows = _written(records_dir / "calls.jsonl")
    return [r for r in rows if method is None or r["method"] == method]


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
