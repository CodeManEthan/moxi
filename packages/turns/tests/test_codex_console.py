"""The Codex host's window on a terminal of its own: how each of its processes ends, and
the terminal's mode after. The first process on the terminal is `codex_console_driver.py`,
which starts the host by `run_codex_host.py` over the fake `codex`, does one deed and
writes what it saw; Windows' pseudo-console and Linux's or macOS's pseudo-terminal both
come from `moxi.proc.run(..., terminal=True)`. The close of a console under the host is
tried on Windows alone, on a console the driver is given of its own."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from fake_codex import end_recorded, events, install
from moxi import proc as moxi_proc
from moxi_dev.testing import PROC_WAIT_S
from moxi_turns import codex_host

pytestmark = pytest.mark.skipif(moxi_proc.terminal_here() is not None,
                                reason=moxi_proc.terminal_here() or "a private terminal")
WINDOWS_ONLY = pytest.mark.skipif(sys.platform != "win32",
                                  reason="closing a Windows console under the host")

HERE = Path(__file__).resolve().parent
DRIVER = HERE / "codex_console_driver.py"
#: How long the host gets to come up, or to end once asked.
WAIT_S = 30.0
#: How long the whole run on the terminal may take.
RUN_S = 150.0
WORDS = "a Codex window needs a console, and standard input is not one"
WM_CLOSE = 0x0010
GA_ROOTOWNER = 3


class Console:
    def __init__(self, tmp_path: Path):
        self.root = tmp_path
        self.records = tmp_path / "records"
        self.records.mkdir()
        self.work = tmp_path / "work"
        self.work.mkdir()
        self.result = tmp_path / "seen.json"
        binary = install(tmp_path / "bin")
        self.env = dict(os.environ)
        self.env.pop(moxi_proc.LIFELINE_ENV, None)
        self.env.update({"PATH": f"{binary.parent}{os.pathsep}{self.env.get('PATH', '')}",
                         "FAKE_CODEX_DIR": str(self.records), "FAKE_CODEX_CHILD": "1"})

    def spec(self, deed: str, **given) -> Path:
        path = self.root / "spec.json"
        path.write_text(json.dumps({
            "deed": deed, "work": str(self.work), "records": str(self.records),
            "result": str(self.result), "host_err": str(self.root / "host-err.txt"),
            "wait_s": WAIT_S, "bound_s": PROC_WAIT_S, **given}), encoding="utf-8")
        return path

    def drive(self, deed: str, **given) -> dict:
        run = moxi_proc.run([sys.executable, str(DRIVER), str(self.spec(deed, **given))],
                            timeout_s=RUN_S, terminal=True, env=self.env)
        assert self.result.exists(), run.output
        seen = json.loads(self.result.read_text(encoding="utf-8"))
        assert "trouble" not in seen, (seen, run.output)
        assert run.ended == moxi_proc.ENDED_EXIT and run.code == 0, (seen, run.output)
        return seen

    def events(self, kind: str | None = None) -> list[dict]:
        return events(self.records, kind)

    def show(self) -> None:
        """Print what the host said, which pytest shows for a test that failed."""
        print("events:", *(json.dumps(item) for item in self.events()), sep="\n  ")
        said = [self.root / "host-err.txt",
                *Path(os.environ["MOXI_TURNS_STATE_HOME"]).rglob(codex_host.LOG_FILE)]
        for path in said:
            if path.exists():
                print(f"{path}:", path.read_text(encoding="utf-8", errors="replace"), sep="\n")


@pytest.fixture
def console(turns_env, tmp_path):
    made = Console(tmp_path)
    yield made
    left = end_recorded(made.records)
    made.show()
    assert left == [], "still running after the test"


def _ended_clean(seen: dict, *, mode: bool = True) -> None:
    """Exit 0, nothing the records name left running, and the mode as it was."""
    assert seen["code"] == 0, seen
    assert seen["left"] == [], seen
    pids = seen["pids"]
    assert pids["host"] and pids["window"] and pids["app-server"], seen
    # The window and the app-server each started a child; it is gone too.
    assert len(pids["child"]) == len(pids["window"]) + len(pids["app-server"]), seen
    if mode:
        assert seen["after"] == seen["before"], seen


def test_a_window_told_to_quit_ends_the_host_and_leaves_the_terminal_as_it_was(console):
    seen = console.drive("quit")
    _ended_clean(seen)
    (window,) = console.events("window")
    assert window["stdin_console"] is True and window["stdout_console"] is True


def test_a_killed_window_ends_the_host_and_leaves_the_terminal_as_it_was(console):
    _ended_clean(console.drive("kill-window"))


def test_a_host_asked_to_stop_ends_every_process_and_gives_the_terminal_back(console):
    # SIGTERM on Linux and macOS; Ctrl-Break for the whole console on Windows, which
    # reaches the window too.
    _ended_clean(console.drive("stop"))


def test_a_host_killed_outright_leaves_no_window_app_server_or_child(console):
    seen = console.drive("kill-host")
    # The host's code is that of a killed process, so it isn't asked for; nor is the
    # mode: no one is left to put it back.
    assert seen["left"] == [], seen
    pids = seen["pids"]
    assert pids["window"] and pids["app-server"] and len(pids["child"]) == 2, seen


def test_a_killed_app_server_opens_the_next_window_on_the_next_one(console):
    seen = console.drive("kill-server")
    _ended_clean(seen)
    # The old window ended before the next opened: one window at a time.
    assert seen["first_window_gone"] is True
    assert len(seen["pids"]["window"]) == 2 and len(seen["pids"]["app-server"]) == 2


def test_a_host_whose_input_is_a_file(console):
    """On Windows the window can't have the console then: the host exits 1 with its
    words and starts no Codex. On Linux and macOS a window opens on the terminal its
    output is, as before."""
    stdin = console.root / "input.txt"
    stdin.write_text("", encoding="utf-8")
    seen = console.drive("quit", input=str(stdin))
    if sys.platform == "win32":
        assert seen["code"] == 1, seen
        assert seen["host_err"] == f"moxi-turns-codex-host: {WORDS}: run the host in a " \
                                   "console window, or give --no-window\n"
        assert sorted(e["event"] for e in console.events()) == ["driver", "host"]
        assert seen["after"] == seen["before"]
    else:
        _ended_clean(seen)
        (window,) = console.events("window")
        assert window["stdin_tty"] is True      # the terminal, not the file


@WINDOWS_ONLY
def test_a_console_closed_under_a_running_host_leaves_nothing(console):
    """The driver runs in a console of its own, which is closed as a person closes it:
    its window is told to close, and every process on it hears the close. Nothing else
    ends them: no job of the test's holds them.

    The console starts hidden, so it stays off a person's screen and out of their Windows
    Terminal. Where Windows hands it to Windows Terminal all the same, its own window is a
    stand-in of class PseudoConsoleWindow that ignores a close, and the terminal's window,
    which owns it, is closed instead."""
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM,
                                    wintypes.LPARAM]
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetAncestor.restype = wintypes.HWND
    hidden = subprocess.STARTUPINFO()
    hidden.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    hidden.wShowWindow = subprocess.SW_HIDE
    driver = subprocess.Popen([sys.executable, str(DRIVER), str(console.spec("hold"))],
                              env=console.env, startupinfo=hidden,
                              creationflags=subprocess.CREATE_NEW_CONSOLE)
    try:
        deadline = time.monotonic() + WAIT_S * 2
        while not console.result.exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        assert console.result.exists(), console.events()
        seen = json.loads(console.result.read_text(encoding="utf-8"))
        pids = [pid for group in seen["pids"].values() for pid in group]
        assert len(pids) == 5, seen         # host, window, app-server and two children
        assert seen["console_window"], seen
        window = seen["console_window"]
        kind = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(window, kind, 64)
        if kind.value == "PseudoConsoleWindow":
            window = user32.GetAncestor(window, GA_ROOTOWNER) or window
        if not user32.PostMessageW(window, WM_CLOSE, 0, 0):
            raise ctypes.WinError(ctypes.get_last_error())
        deadline = time.monotonic() + PROC_WAIT_S
        left = pids
        while left and time.monotonic() < deadline:
            left = [pid for pid in pids if _alive(pid)]
            time.sleep(0.05)
        assert left == [], (kind.value, seen)
    finally:
        # The fixture ends whatever the records name and is left.
        driver.kill()
        driver.wait(PROC_WAIT_S)


def _alive(pid: int) -> bool:
    found = moxi_proc.identity(pid)
    return found is not None and moxi_proc.alive(found)
