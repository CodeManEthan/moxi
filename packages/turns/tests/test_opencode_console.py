"""The OpenCode host's window in a Windows console of its own."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

import fake_opencode
from moxi_dev.testing import PROC_WAIT_S

pytestmark = pytest.mark.skipif(
    sys.platform != "win32",
    reason="the OpenCode window's Windows console modes and Ctrl+Break",
)

WAIT_S = 40.0

BOOT = textwrap.dedent("""\
    import ctypes, json, os, runpy, sys
    from pathlib import Path

    kernel = ctypes.WinDLL("kernel32")
    kernel.SetConsoleCtrlHandler(None, False)
    if os.environ.pop("MOXI_TEST_LIFELINE", None):
        import msvcrt
        os.dup2(0, 3)
        os.environ["MOXI_LIFELINE_FD"] = str(msvcrt.get_osfhandle(3))
    else:
        os.environ.pop("MOXI_LIFELINE_FD", None)
    os.dup2(os.open("CONIN$", os.O_RDWR), 0)

    def mode():
        import msvcrt
        from ctypes import wintypes
        value = wintypes.DWORD()
        handle = wintypes.HANDLE(msvcrt.get_osfhandle(0))
        if not kernel.GetConsoleMode(handle, ctypes.byref(value)):
            raise ctypes.WinError()
        return value.value

    before = mode()
    try:
        runpy.run_module("moxi_turns.opencode_host", run_name="__main__", alter_sys=True)
    except SystemExit as exc:
        code = exc.code
    else:
        code = 0
    Path(os.environ["MOXI_TEST_CONSOLE_RESULT"]).write_text(json.dumps({
        "before": before,
        "after": mode(),
        "code": code,
    }))
    raise SystemExit(code)
    """)

BREAK = textwrap.dedent("""\
    import ctypes, sys
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.FreeConsole()
    if not kernel.AttachConsole(int(sys.argv[1])):
        raise SystemExit(ctypes.get_last_error())
    kernel.SetConsoleCtrlHandler(None, True)
    if not kernel.GenerateConsoleCtrlEvent(1, int(sys.argv[1])):
        raise SystemExit(ctypes.get_last_error())
    """)


class Console:
    def __init__(self, tmp_path: Path, env: dict[str, str], *, lifeline: bool = False):
        self.records = tmp_path / "records"
        self.records.mkdir(parents=True)
        self.result_path = tmp_path / "console.json"
        out_path = tmp_path / "host.txt"
        child_env = dict(env)
        child_env.update(
            {
                "FAKE_OPENCODE_DIR": str(self.records),
                "FAKE_OPENCODE_WINDOW": "console-mode=0x0",
                "MOXI_TEST_CONSOLE_RESULT": str(self.result_path),
                "MOXI_TEST_LIFELINE": "1" if lifeline else "",
            }
        )
        flags = subprocess.CREATE_NEW_CONSOLE | subprocess.CREATE_NEW_PROCESS_GROUP
        with out_path.open("wb") as out_fh:
            self.proc = subprocess.Popen(
                [sys.executable, "-c", BOOT, "--cwd", str(tmp_path)],
                env=child_env,
                stdin=subprocess.PIPE if lifeline else subprocess.DEVNULL,
                stdout=out_fh,
                stderr=subprocess.STDOUT,
                creationflags=flags,
            )
        self.out_path = out_path

    def events(self, kind: str) -> list[dict]:
        return [
            event
            for event in fake_opencode.events(self.records)
            if event["event"] == kind
        ]

    def wait_for(self, read, timeout_s: float = WAIT_S):
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            value = read()
            if value:
                return value
            time.sleep(0.05)
        return read()

    def wait(self) -> int:
        try:
            return self.proc.wait(WAIT_S)
        except subprocess.TimeoutExpired:
            pytest.fail(
                f"the host did not end: {self.out_path.read_text(errors='replace')}"
            )

    def break_host(self) -> None:
        done = subprocess.run(
            [sys.executable, "-c", BREAK, str(self.proc.pid)],
            timeout=PROC_WAIT_S,
            check=False,
        )
        assert done.returncode == 0

    def close_lifeline(self) -> None:
        assert self.proc.stdin is not None
        self.proc.stdin.close()

    def restored(self) -> None:
        result = json.loads(self.result_path.read_text())
        [first, *_] = self.events("window")
        assert first["console"] not in (None, 0)
        assert result == {
            "before": first["console"],
            "after": first["console"],
            "code": 0,
        }

    def text(self) -> str:
        return self.out_path.read_text(errors="replace")

    def close(self) -> None:
        if self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait(PROC_WAIT_S)


@pytest.fixture
def launch(turns_env, tmp_path):
    binary = fake_opencode.install(tmp_path / "bin")
    env = dict(os.environ)
    env["PATH"] = f"{binary.parent}{os.pathsep}{env.get('PATH', '')}"
    made = []

    def make(*, lifeline: bool = False):
        console = Console(tmp_path / f"run-{len(made)}", env, lifeline=lifeline)
        made.append(console)
        return console

    yield make
    for console in made:
        console.close()


def test_the_windows_console_is_restored_after_the_window_exits(launch):
    console = launch()
    assert console.wait_for(lambda: console.events("window")), console.text()
    (console.records / "quit-window").touch()
    assert console.wait() == 0
    console.restored()


def test_a_lost_server_reopens_the_window_on_the_console_mode_it_found(launch):
    console = launch()
    assert console.wait_for(lambda: console.events("window")), console.text()
    (console.records / "stop-server").touch()
    windows = console.wait_for(
        lambda: console.events("window") if len(console.events("window")) == 2 else None
    )
    assert windows and windows[1]["console"] == windows[0]["console"]
    (console.records / "quit-window").touch()
    assert console.wait() == 0
    console.restored()


def test_ctrl_break_restores_the_windows_console_after_the_host_stops(launch):
    console = launch()
    assert console.wait_for(lambda: console.events("window")), console.text()
    console.break_host()
    assert console.wait() == 0
    console.restored()


def test_the_lifeline_restores_the_windows_console_after_the_host_stops(launch):
    console = launch(lifeline=True)
    assert console.wait_for(lambda: console.events("window")), console.text()
    console.close_lifeline()
    assert console.wait() == 0
    console.restored()
