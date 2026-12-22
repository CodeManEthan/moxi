"""The first process on a private terminal in the Codex window's console tests.

    python codex_console_driver.py SPEC

`SPEC` is a JSON file the test wrote: `deed`, `work` (the host's `--cwd`), `records` (the
fake Codex's `FAKE_CODEX_DIR`), `result` (where this writes what it saw), `host_err` (the
host's standard error), `wait_s` and `bound_s`, and `input`, a file the host is given as
its standard input in place of the terminal. The environment carries the fake `codex` on
PATH and `FAKE_CODEX_CHILD`.

It reads the terminal's mode (POSIX: its termios attributes; Windows: the console's input
and output modes), starts the host by `run_codex_host.py` as a plain child on this same
terminal, waits for the window's event, does one deed, waits for the host's end, reads
the mode again, looks for each process the records name (the host, every window and
app-server, and the child each started) by `moxi.proc.identity` and `alive` until all
are gone or `bound_s` passes, and writes it all as JSON to `result`. Only then does it
exit: whatever is left in this terminal's group (POSIX) or job (Windows) is ended once it
does, so it has to look first. It records itself as a `driver` event, with the pid of the
host it started as `child`, so a test that fails can end both.

The deeds:

    quit         the window is told to quit (the fake's `quit` file)
    kill-window  the window's process is killed
    stop         the host is asked to stop: SIGTERM on POSIX, Ctrl-Break for the whole
                 console on Windows, which this process ignores
    kill-host    the host's own process is killed outright
    kill-server  the app-server is killed; once the next window is up, it is told to quit
    hold         nothing: the result so far is written, with this console's window on
                 Windows, and this process waits until its console is closed under it
"""

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import fake_codex  # noqa: E402 - found beside this script
from moxi import proc as moxi_proc  # noqa: E402

WINDOWS = os.name == "nt"
#: How long the window runs before the deed, so the watchdog's scan (each second) has
#: seen the window's child on POSIX.
SETTLE_S = 1.5
CTRL_BREAK_EVENT = 1


def terminal_mode() -> list:
    if WINDOWS:
        modes = []
        for name in ("CONIN$", "CONOUT$"):
            fd = os.open(name, os.O_RDWR)
            try:
                modes.append(fake_codex.console_mode(fd))
            finally:
                os.close(fd)
        return modes
    import termios

    attrs = termios.tcgetattr(0)
    return [*attrs[:6], [c if isinstance(c, int) else ord(c) for c in attrs[6]]]


def until(read, timeout_s: float):
    deadline = time.monotonic() + timeout_s
    while True:
        value = read()
        if value or time.monotonic() > deadline:
            return value
        time.sleep(0.05)


def gone(pid: int) -> bool:
    found = moxi_proc.identity(pid)
    return found is None or not moxi_proc.alive(found)


def kill(pid: int) -> None:
    """End `pid` outright: TerminateProcess on Windows, SIGKILL elsewhere."""
    os.kill(pid, signal.SIGTERM if WINDOWS else signal.SIGKILL)


def ask_to_stop(host_pid: int) -> None:
    if WINDOWS:
        import ctypes

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        if not kernel.GenerateConsoleCtrlEvent(CTRL_BREAK_EVENT, 0):
            raise ctypes.WinError(ctypes.get_last_error())
        return
    os.kill(host_pid, signal.SIGTERM)


def recorded_pids(records: Path) -> dict[str, list[int]]:
    found: dict[str, list[int]] = {"host": [], "window": [], "app-server": [], "child": []}
    for item in fake_codex.events(records):
        if item["event"] in ("host", "window", "app-server"):
            found[item["event"]].append(item["pid"])
            if item.get("child"):
                found["child"].append(item["child"])
    return found


def left_after(records: Path, bound_s: float) -> list[int]:
    """The recorded processes still running once all are gone or `bound_s` passes."""
    pids = [pid for group in recorded_pids(records).values() for pid in group]
    deadline = time.monotonic() + bound_s
    while True:
        left = [pid for pid in pids if not gone(pid)]
        if not left or time.monotonic() > deadline:
            return left
        time.sleep(0.05)


def write(path: Path, seen: dict) -> None:
    part = path.with_name(path.name + ".part")
    part.write_text(json.dumps(seen), encoding="utf-8")
    os.replace(part, path)


def act(spec: dict, seen: dict, host: subprocess.Popen) -> None:
    records = Path(spec["records"])
    wait_s = spec["wait_s"]
    deed = spec["deed"]
    hosts = until(lambda: fake_codex.events(records, "host"), wait_s)
    seen["host_pid"] = hosts[0]["pid"] if hosts else None
    if spec.get("input") and WINDOWS:
        return                      # no window opens; the host's end is the answer
    windows = until(lambda: fake_codex.events(records, "window"), wait_s)
    if not windows:
        seen["trouble"] = "no window opened"
        return
    window = windows[0]
    time.sleep(SETTLE_S)
    if deed in ("quit", "kill-server") or spec.get("input"):
        if deed == "kill-server":
            kill(fake_codex.events(records, "app-server")[0]["pid"])
            again = until(lambda: fake_codex.events(records, "window")[1:], wait_s)
            if not again:
                seen["trouble"] = "no second window opened"
                return
            seen["first_window_gone"] = gone(window["pid"])
            time.sleep(SETTLE_S)
        (records / "quit").touch()
    elif deed == "kill-window":
        kill(window["pid"])
    elif deed == "stop":
        ask_to_stop(seen["host_pid"])
    elif deed == "kill-host":
        kill(seen["host_pid"])
    elif deed == "hold":
        seen["pids"] = recorded_pids(records)
        if WINDOWS:
            import ctypes

            kernel = ctypes.WinDLL("kernel32")
            kernel.GetConsoleWindow.restype = ctypes.c_void_p
            seen["console_window"] = kernel.GetConsoleWindow()
        write(Path(spec["result"]), seen)
        while True:
            time.sleep(1)
    else:
        seen["trouble"] = f"no deed {deed!r}"


def main(argv: list[str]) -> int:
    spec = json.loads(Path(argv[0]).read_text(encoding="utf-8"))
    if WINDOWS:
        signal.signal(signal.SIGBREAK, signal.SIG_IGN)
    seen: dict = {"deed": spec["deed"], "before": terminal_mode()}
    command = [sys.executable, str(HERE / "run_codex_host.py"), "--cwd", spec["work"]]
    stdin = open(spec["input"], "rb") if spec.get("input") else None  # noqa: SIM115
    try:
        with open(spec["host_err"], "wb") as err_fh:
            host = subprocess.Popen(command, stdin=stdin, stderr=err_fh)
        fake_codex.event("driver", child=host.pid)
    finally:
        if stdin is not None:
            stdin.close()
    try:
        act(spec, seen, host)
        try:
            seen["code"] = host.wait(timeout=spec["wait_s"])
        except subprocess.TimeoutExpired:
            seen["trouble"] = seen.get("trouble") or "the host did not end"
            host.kill()
            seen["code"] = host.wait()
        seen["after"] = terminal_mode()
        seen["left"] = left_after(Path(spec["records"]), spec["bound_s"])
        seen["pids"] = recorded_pids(Path(spec["records"]))
    finally:
        if host.poll() is None:
            host.kill()
        seen["host_err"] = Path(spec["host_err"]).read_text(encoding="utf-8",
                                                            errors="replace")
        write(Path(spec["result"]), seen)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
