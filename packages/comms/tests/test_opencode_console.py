"""`moxi-comms-opencode <identity>` on Windows, in a console of its own as a person's
terminal runs it: the real wrapper, the rig's daemon, and the stub `opencode`
(`tests/fake_opencode.py`) as both the server and the window.

The wrapper is started in a new console (hidden: the test machine's session has no
desktop). Its own output goes to a file; the window's input and output are the
console's. A helper attached to that console sends it Ctrl-C or closes its window."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import textwrap
import time

import pytest
from conftest import ADDITIONS_COMMS_ONLY_PATCH, wait_until, write_config

import fake_opencode
from moxi_comms.adapters import opencode as oc
from moxi_dev.testing import PROC_WAIT_S
from pty_kit import alive

pytestmark = pytest.mark.skipif(
    sys.platform != "win32",
    reason="Windows' console: a new console, its modes, its Ctrl-C and close events; "
           "Linux and macOS run the wrapper on a pty in test_opencode_window")

IDENTITY = "coder@proj-a"

#: The wrapper as its script runs it, its stdin the new console's input. The ssh
#: session the tests run under starts everything with Ctrl-C turned off, which a
#: console passes on; a person's console has it on, so it is turned back on here.
BOOT = textwrap.dedent("""\
    import ctypes, os, runpy
    ctypes.WinDLL("kernel32").SetConsoleCtrlHandler(None, False)
    os.dup2(os.open("CONIN$", os.O_RDWR), 0)
    runpy.run_module("moxi_comms.adapters.opencode", run_name="__main__", alter_sys=True)
    """)

#: Run in the wrapper's console by `Console.event`: Ctrl-C to every process there, or
#: the window a person sees closed. Where Windows hands a new console to Windows
#: Terminal (GitHub's hosted runner does), the console's own window is a stand-in of
#: class PseudoConsoleWindow that ignores a close; the terminal's window owns it, and
#: closing that one closes the console.
HELPER = textwrap.dedent("""\
    import ctypes, sys
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    u = ctypes.WinDLL("user32", use_last_error=True)
    k.FreeConsole()
    if not k.AttachConsole(int(sys.argv[1])):
        raise SystemExit(f"attach: {ctypes.get_last_error()}")
    k.SetConsoleCtrlHandler(None, True)
    if sys.argv[2] == "ctrl-c":
        ok = k.GenerateConsoleCtrlEvent(0, 0)
    else:
        window = k.GetConsoleWindow()
        kind = ctypes.create_unicode_buffer(64)
        u.GetClassNameW(window, kind, 64)
        if kind.value == "PseudoConsoleWindow":
            window = u.GetAncestor(window, 3) or window  # GA_ROOTOWNER
        ok = u.PostMessageW(window, 0x0010, 0, 0)
    raise SystemExit(0 if ok else f"{sys.argv[2]}: {ctypes.get_last_error()}")
    """)


#: The exit status of a process its console's close ended (STATUS_CONTROL_C_EXIT).
CLOSED_EXIT = 0xC000013A


class Console:
    """The wrapper in a console of its own."""

    def __init__(self, argv, env, out_path):
        self.out_path = out_path
        with open(out_path, "wb") as out_fh:
            self.proc = subprocess.Popen(
                [sys.executable, "-c", ADDITIONS_COMMS_ONLY_PATCH + BOOT, *argv], env=env,
                stdout=out_fh, stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NEW_CONSOLE)

    def text(self) -> str:
        return self.out_path.read_bytes().decode(errors="replace")

    def wait(self, timeout: float = 20.0):
        try:
            return self.proc.wait(timeout)
        except subprocess.TimeoutExpired:
            return None

    def event(self, what: str) -> None:
        done = subprocess.run([sys.executable, "-c", HELPER, str(self.proc.pid), what],
                              timeout=PROC_WAIT_S, check=False)
        # A helper in a console whose window it closed is ended with the console.
        assert done.returncode in ((0, CLOSED_EXIT) if what == "close" else (0,))

    def close(self):
        if self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait(PROC_WAIT_S)


@pytest.fixture
def oc_console(rig, tmp_path):
    records = tmp_path / "rec"
    records.mkdir()
    stub = fake_opencode.install(tmp_path / "bin")
    work = tmp_path / "work"
    work.mkdir()
    roster = write_config(None, f'[opencode.agents."{IDENTITY}"]\ncwd = \'{work}\'\n')
    launched = []

    class Rig:
        pass

    w = Rig()
    w.records, w.roster, w.rig = records, roster, rig

    def launch(window):
        env = dict(os.environ)
        env.update({"FAKE_OPENCODE_DIR": str(records), "FAKE_OPENCODE_WINDOW": window})
        console = Console([IDENTITY, "--opencode", str(stub), "--notice-hold-s", "0",
                           "--ready-wait-s", "20"], env,
                          tmp_path / f"out-{len(launched)}.txt")
        launched.append(console)
        return console

    def events(kind=None):
        return [e for e in fake_opencode.events(records) if kind is None or e["event"] == kind]

    w.launch, w.events = launch, events
    yield w
    for console in launched:
        console.close()
    for e in events():
        if e["event"] in ("serve", "window") and alive(e["pid"]):
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(e["pid"])],
                           capture_output=True, check=False)


def bound(rig) -> bool:
    return IDENTITY in rig.daemon.bindings


def log_text() -> str:
    path = oc.wrapper_log_file(IDENTITY)
    return path.read_text(errors="replace") if path.exists() else ""


def test_the_window_runs_in_the_console_and_a_close_takes_the_identity_offline(oc_console):
    w = oc_console
    console = w.launch("exit-after=1.5")
    opened = wait_until(lambda: w.events("window"), 30.0)
    assert opened, console.text()
    assert opened[0]["console"] is not None, "the window's input is the console"
    serve = w.events("serve")[-1]
    assert bound(w.rig)
    assert console.wait(30.0) == 0, console.text()
    assert wait_until(lambda: not bound(w.rig)), "closing the window took it offline"
    assert wait_until(lambda: not alive(serve["pid"]), PROC_WAIT_S), "the server stopped"
    assert f"`moxi-comms-opencode {IDENTITY}` launches it again" in console.text()


def test_a_lost_server_reopens_the_window_on_the_console_mode_it_found(oc_console):
    """The first window leaves the console's input mode changed; the wrapper puts back
    the mode it saved, so the second window finds the first's starting mode."""
    w = oc_console
    console = w.launch("console-mode=0x0")
    assert wait_until(lambda: w.events("window"), 30.0), console.text()
    first = w.events("serve")[-1]
    os.kill(first["pid"], signal.SIGTERM)          # TerminateProcess
    assert wait_until(lambda: len(w.events("window")) == 2, 40.0), console.text()
    before, after = (e["console"] for e in w.events("window"))
    assert before not in (None, 0)
    assert after == before, f"the console's input mode was {before:#x}, then {after:#x}"
    assert "the OpenCode server was lost" in console.text()
    assert bound(w.rig), "the identity stayed online through it"


def test_ctrl_c_goes_to_the_window_and_not_the_wrapper(oc_console):
    w = oc_console
    console = w.launch("")
    assert wait_until(lambda: w.events("window"), 30.0), console.text()
    time.sleep(0.5)
    console.event("ctrl-c")
    assert wait_until(lambda: w.events("window-exit"), PROC_WAIT_S), console.text()
    assert w.events("window-exit")[-1]["why"] == "interrupt"
    assert console.wait(30.0) == 0, console.text()
    out = console.text()
    assert "the opencode window exited with status 130" in out
    assert f"{IDENTITY} is offline" in out
    assert ": stopping" not in log_text(), "the wrapper took no Ctrl-C of its own"


def test_a_closed_console_ends_the_window_and_the_wrapper(oc_console):
    w = oc_console
    console = w.launch("")
    assert wait_until(lambda: w.events("window"), 30.0), console.text()
    window_pid = w.events("window")[-1]["pid"]
    pids = [w.events("serve")[-1]["pid"], window_pid]
    console.event("close")
    assert console.wait(PROC_WAIT_S) is not None, "the wrapper ended with its console"
    assert wait_until(lambda: not any(alive(pid) for pid in pids), PROC_WAIT_S), \
        f"still running after the console closed: {pids}"
    assert wait_until(lambda: not bound(w.rig)), "the identity went offline"
    cause_line = f"ending window pid {window_pid}: console closed"
    assert wait_until(lambda: cause_line in log_text()), log_text()


def test_a_killed_wrapper_takes_its_window_and_server_with_it(oc_console):
    w = oc_console
    console = w.launch("")
    assert wait_until(lambda: w.events("window"), 30.0), console.text()
    pids = [w.events("serve")[-1]["pid"], w.events("window")[-1]["pid"]]
    assert all(alive(pid) for pid in pids)
    console.proc.kill()
    assert wait_until(lambda: not any(alive(pid) for pid in pids), PROC_WAIT_S), \
        f"still running after the wrapper was killed: {pids}"
