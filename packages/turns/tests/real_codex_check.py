"""The Codex host's window against a real Codex, for a person to run by hand.

    python packages/turns/tests/real_codex_check.py CASE [--codex PATH] [--keep]

Not a pytest module. It makes a throwaway folder of its own with an empty `CODEX_HOME`
and a `MOXI_HOME` in it, finds `codex` on PATH (or takes `--codex PATH`), says its
version, runs itself on a private terminal of its own (`moxi.proc.run(...,
terminal=True)`, a pseudo-console on Windows), prints one JSON object and exits 0 when all
it checks holds, else 1. It never signs in, sends no prompt and starts no turn. The folder
is removed at the end unless `--keep` is given; one that can't be is named on stderr.

The cases:

    window  a real app-server on its socket, and a real `WindowSession` on a small
            stand-in for the host with a made-up thread id (Codex shows its sign-in
            screen). The window is up after 5 s; `stop()` ends it; the terminal's modes
            read as before; no process of either tree is left. Then once more, with the
            window's own process terminated from outside.
    killed  the same in a process of its own, which is then killed outright: nothing of
            the app-server's or the window's tree is left within 10 s.
    load    the whole host by `run_codex_host.py`, its refusal of this system included,
            once with `--no-window` and once with a window. Whether Codex makes a thread
            with no sign-in isn't known, so it prints what came: loaded, or the host's
            reason.
            Where it loads, the host is killed outright and the thread's rollout file is
            read: its count of lines, whether its last line is whole JSON, and whether the
            opening item turns put in is there.
"""

import argparse
import json
import os
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

WINDOWS = os.name == "nt"
CASES = ("window", "killed", "load")
#: How long the window runs before it is looked at.
UP_S = 5.0
#: How long the processes get to be gone.
GONE_S = 10.0
#: How long a host gets to load.
LOAD_S = 90.0
RUN_S = 600.0


# -- the outer process -------------------------------------------------------------------

def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="real_codex_check.py")
    parser.add_argument("case", choices=CASES)
    parser.add_argument("--codex", help="the Codex program (default: codex on PATH)")
    parser.add_argument("--keep", action="store_true", help="keep the throwaway folder")
    parser.add_argument("--inner", help=argparse.SUPPRESS)
    parser.add_argument("--holder", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.holder:
        return holder(Path(args.holder), args.codex)
    if args.inner:
        return inner(args.case, Path(args.inner), args.codex)

    from moxi import proc as moxi_proc

    codex = args.codex or shutil.which("codex")
    if codex is None:
        print(json.dumps({"case": args.case, "ok": False, "error": "no codex on PATH"}))
        return 1
    codex = str(Path(codex).resolve())
    version = subprocess.run([codex, "--version"], capture_output=True, text=True,
                             timeout=60, check=False, stdin=subprocess.DEVNULL)
    scratch_dir = Path(tempfile.mkdtemp(prefix="mxc"))
    try:
        (scratch_dir / "codex-home").mkdir()
        env = dict(os.environ)
        env.pop(moxi_proc.LIFELINE_ENV, None)
        env.update({"CODEX_HOME": str(scratch_dir / "codex-home"),
                    "MOXI_HOME": str(scratch_dir / "moxi"),
                    "PATH": f"{Path(codex).parent}{os.pathsep}{env.get('PATH', '')}"})
        run = moxi_proc.run([sys.executable, str(Path(__file__).resolve()), args.case,
                             "--codex", codex, "--inner", str(scratch_dir)],
                            timeout_s=RUN_S, terminal=True, env=env)
        result_path = scratch_dir / "result.json"
        result = (json.loads(result_path.read_text(encoding="utf-8"))
                  if result_path.exists() else {"ok": False, "error": "no result"})
        result.update({"case": args.case, "codex": codex,
                       "version": (version.stdout or version.stderr).strip(),
                       "terminal": {"ended": run.ended, "code": run.code}})
        if not result_path.exists():
            result["screen"] = run.output[-4000:]
        if args.keep:
            result["folder"] = str(scratch_dir)
        print(json.dumps(result, indent=2))
        return 0 if result.get("ok") else 1
    finally:
        reason = None if args.keep else remove_dir(scratch_dir, GONE_S)
        if reason is not None:
            print(f"{scratch_dir} is still there: {reason}", file=sys.stderr)


def long_form(path: Path) -> Path:
    """`path` as Windows takes it past 260 characters; elsewhere `path`."""
    return Path(f"\\\\?\\{path.resolve()}") if WINDOWS else path


def remove_dir(scratch_dir: Path, wait_s: float) -> str | None:
    """Remove `scratch_dir` with all it holds, and give the reason when it stays. Codex
    puts a git clone in its home: git's object files are read-only, which Windows doesn't
    remove, and lie deep. A file still in use is tried again for up to `wait_s`."""
    root = long_form(scratch_dir)
    deadline = time.monotonic() + wait_s
    while True:
        try:
            for parent, dirs, files in os.walk(root):
                for name in dirs + files:
                    path = Path(parent, name)
                    if not path.is_symlink() and not path.is_junction():
                        path.chmod(stat.S_IRWXU)
            shutil.rmtree(root)
            return None
        except OSError as exc:
            if not root.exists():
                return None
            if time.monotonic() > deadline:
                return str(exc)
        time.sleep(0.2)


# -- on the private terminal ---------------------------------------------------------------

def terminal_mode() -> list:
    from codex_console_driver import terminal_mode as mode

    return mode()


def gone(pid: int) -> bool:
    from moxi import proc as moxi_proc

    found = moxi_proc.identity(pid)
    return found is None or not moxi_proc.alive(found)


def left_of(pids, timeout_s: float = GONE_S) -> list[int]:
    deadline = time.monotonic() + timeout_s
    while True:
        left = [pid for pid in pids if not gone(pid)]
        if not left or time.monotonic() > deadline:
            return left
        time.sleep(0.05)


def tree(pid: int) -> list[int]:
    """`pid` and every descendant it has now."""
    import psutil

    try:
        return [pid, *(child.pid for child in psutil.Process(pid).children(recursive=True))]
    except psutil.Error:
        return [pid]


def end_outright(pid: int) -> None:
    os.kill(pid, signal.SIGTERM if WINDOWS else signal.SIGKILL)


def terminate(pid: int) -> None:
    """End `pid` from outside: TerminateProcess on Windows, SIGTERM elsewhere."""
    os.kill(pid, signal.SIGTERM)


class Generation:
    def __init__(self) -> None:
        self.ready = threading.Event()
        self.ended = threading.Event()
        self.thread_id = str(uuid.uuid4())
        self.ready.set()


class StandIn:
    """What `WindowSession` asks of the host, with a made-up thread."""

    def __init__(self, socket_path: Path) -> None:
        self.app_socket = str(socket_path)
        self.generation = Generation()
        self.closings: list = []
        self.failed: list = []

    def generation_answers(self, generation, timeout) -> bool:
        return True

    def window_closed(self, status) -> None:
        self.closings.append(status)

    def window_failed(self, reason) -> None:
        self.failed.append(reason)

    def give_up_reason(self) -> str:
        return "the stand-in's thread is never ready"

    def drop_generation(self, generation) -> None:
        generation.ended.set()


def app_server(scratch_dir: Path, codex: str):
    from moxi_turns.codex_appserver import AppServer

    server = AppServer(scratch_dir / "s" / "app.sock", env=dict(os.environ), cwd=str(scratch_dir),
                       binary=codex, log_path=scratch_dir / "app-server.log")
    server.start()
    return server, server.wait_for_socket(30.0)


def one_window(scratch_dir: Path, codex: str, socket_path: Path, *, terminated: bool) -> dict:
    from moxi_turns.codex_window import WindowSession

    before = terminal_mode()
    host = StandIn(socket_path)
    session = WindowSession(host, binary=codex, cwd=str(scratch_dir), env=dict(os.environ),
                            ready_wait=30, say=lambda message: None).start()
    time.sleep(UP_S)
    window = session.windows[0] if session.windows else None
    seen: dict = {"up": window is not None and not window.exited}
    pids = tree(window.proc.pid) if window is not None else []
    if terminated and window is not None:
        terminate(window.proc.pid)
        deadline = time.monotonic() + GONE_S
        while not host.closings and time.monotonic() < deadline:
            time.sleep(0.05)
        seen["closings"] = host.closings
    session.stop()
    after = terminal_mode()
    seen.update({"before": before, "after": after, "modes_same": before == after,
                 "pids": pids, "left": left_of(pids), "failed": host.failed})
    seen["ok"] = (seen["up"] and seen["modes_same"] and not seen["left"]
                  and (not terminated or bool(host.closings)))
    return seen


def window_case(scratch_dir: Path, codex: str) -> dict:
    server, listening = app_server(scratch_dir, codex)
    found: dict = {"listening": listening}
    try:
        server_pids = tree(server.process.pid)
        found["stopped"] = one_window(scratch_dir, codex, server.socket_path, terminated=False)
        found["terminated"] = one_window(scratch_dir, codex, server.socket_path, terminated=True)
    finally:
        server.stop()
    found["server_pids"] = server_pids
    found["server_left"] = left_of(server_pids)
    found["ok"] = (listening and found["stopped"]["ok"] and found["terminated"]["ok"]
                   and not found["server_left"])
    return found


def holder(scratch_dir: Path, codex: str) -> int:
    """`killed`'s process of its own: an app-server and a window up, their trees written
    down, then a wait for the end."""
    from moxi_turns.codex_window import WindowSession

    server, listening = app_server(scratch_dir, codex)
    host = StandIn(server.socket_path)
    session = WindowSession(host, binary=codex, cwd=str(scratch_dir), env=dict(os.environ),
                            ready_wait=30, say=lambda message: None).start()
    time.sleep(UP_S)
    window = session.windows[0] if session.windows else None
    pids = tree(server.process.pid) + (tree(window.proc.pid) if window else [])
    (scratch_dir / "held.json").write_text(json.dumps({
        "pid": os.getpid(), "listening": listening, "pids": pids,
        "up": window is not None and not window.exited}), encoding="utf-8")
    while True:
        time.sleep(1)


def killed_case(scratch_dir: Path, codex: str) -> dict:
    held = scratch_dir / "held.json"
    started = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "killed",
                                "--codex", codex, "--holder", str(scratch_dir)])
    deadline = time.monotonic() + 60
    while not held.exists() and time.monotonic() < deadline:
        time.sleep(0.1)
    if not held.exists():
        started.kill()
        return {"ok": False, "error": "the holder never had a window up"}
    found = json.loads(held.read_text(encoding="utf-8"))
    end_outright(found["pid"])
    try:
        started.wait(GONE_S)
    except subprocess.TimeoutExpired:
        found["holder_left"] = True
    found["left"] = left_of(found["pids"])
    found["ok"] = found["listening"] and found["up"] and not found["left"]
    return found


def load_once(scratch_dir: Path, flags: list[str], name: str) -> dict:
    import fake_codex
    from moxi_turns import client as turns_client

    records = scratch_dir / f"records-{name}"
    records.mkdir()
    work = scratch_dir / f"work-{name}"
    work.mkdir()
    env = {**os.environ, "FAKE_CODEX_DIR": str(records)}
    err_path = scratch_dir / f"host-{name}.txt"
    with err_path.open("wb") as err_fh:
        host = subprocess.Popen([sys.executable, str(HERE / "run_codex_host.py"),
                                 "--cwd", str(work), *flags], env=env, stderr=err_fh)
    seen: dict = {"flags": flags}
    deadline = time.monotonic() + LOAD_S
    pid = None
    while pid is None and time.monotonic() < deadline and host.poll() is None:
        found = fake_codex.events(records, "host")
        pid = found[0]["pid"] if found else None
        time.sleep(0.05)
    session = None
    if pid is not None:
        try:
            session = turns_client.wait_ready(pid=pid, timeout_s=LOAD_S)
        except (TimeoutError, OSError) as exc:
            seen["wait"] = f"{type(exc).__name__}: {exc}"
    if session is None:
        if host.poll() is None:
            host.kill()
        seen.update({"loaded": False, "code": host.wait(GONE_S),
                     "reason": err_path.read_text(encoding="utf-8", errors="replace")})
        return seen
    thread = session.session_id
    session.close()
    seen.update({"loaded": True, "thread": thread})
    end_outright(pid)
    seen["code"] = host.wait(GONE_S)
    rollouts = [path for path in (scratch_dir / "codex-home").rglob("*.jsonl")
                if thread and thread in path.name]
    seen["rollout"] = str(rollouts[0]) if rollouts else None
    if rollouts:
        from moxi_turns.codex import READY_ITEM

        lines = rollouts[0].read_text(encoding="utf-8", errors="replace").splitlines()
        try:
            json.loads(lines[-1])
            whole = True
        except (IndexError, ValueError):
            whole = False
        seen.update({"lines": len(lines), "last_line_whole": whole,
                     "opening_item": any(READY_ITEM in line for line in lines)})
    return seen


def load_case(scratch_dir: Path, codex: str) -> dict:
    found = {"no_window": load_once(scratch_dir, ["--no-window"], "plain"),
             "window": load_once(scratch_dir, [], "window")}
    found["ok"] = True              # what came is the answer, either way
    return found


def inner(case: str, scratch_dir: Path, codex: str) -> int:
    run = {"window": window_case, "killed": killed_case, "load": load_case}[case]
    try:
        found = run(scratch_dir, codex)
    except Exception as exc:  # noqa: BLE001 - the person reads it in the JSON
        found = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    (scratch_dir / "result.json").write_text(json.dumps(found), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
