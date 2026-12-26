"""Windows' separate display: a desktop of one open's own, never the input desktop; a
program started there draws there, a start that fails leaves nothing, and a killed
supervisor takes its programs with it. The live tests run on Windows only, each under a
generation of its own: a desktop's name is shared by every process of the session, tests
running beside this one included."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
import time

import pytest
from moxi import proc

from moxi_browsers import display, display_windows, lock, places
from moxi_browsers.records import Display

WINDOWS = pytest.mark.skipif(sys.platform != "win32", reason="a desktop is Windows' own")
CHROME = next((one for one in (
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
) if os.path.isfile(one)), "") if sys.platform == "win32" else ""


@pytest.fixture
def account_places(tmp_path):
    home = tmp_path / "account"
    for name in ("Roaming", "Local"):
        (home / "AppData" / name).mkdir(parents=True)
    return places.of_account(places.Account(home=str(home),
                                            roaming=str(home / "AppData" / "Roaming"),
                                            local=str(home / "AppData" / "Local")))


@pytest.fixture
def desktop(account_places):
    started = []

    def make(generation=None):
        one = display.start(account_places, generation or lock.new_generation())
        started.append(one)
        return one
    yield make
    for one in started:
        one.close()


def until(check, timeout_s=10.0):
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if check():
            return True
        time.sleep(0.1)
    return check()


@pytest.mark.skipif(sys.platform == "win32", reason="reads another system's answer")
def test_off_windows_no_desktop_is_made(account_places):
    assert not display_windows.status().available
    with pytest.raises(display.Unavailable, match="only on Windows"):
        display_windows.start(account_places, "g1")


@WINDOWS
def test_a_desktop_of_its_own_is_never_the_input_desktop(desktop):
    generation = lock.new_generation()
    one = desktop(generation)
    assert one.display.provider == "desktop" and one.display.proc is None
    assert one.name == display_windows.DESKTOP_PREFIX + generation
    assert display_windows.input_desktop() != one.name
    assert one.healthy() == "" and display.probe(one.display) == ""
    assert one.env == {} and "DISPLAY" not in one.child_env({"DISPLAY": ":0"})
    assert display.status().available


def _draws(one, argv):
    child = one.start_child(argv, env=dict(os.environ))
    try:
        assert until(lambda: one.windows(child), 20.0), "no window was made there"
        if display_windows.input_desktop() is None:
            pytest.skip("this session has no input desktop (one reached over SSH): its "
                        "windows draw nothing to capture")
        assert until(lambda: not one.capture(child).blank, 20.0), "nothing was drawn"
    finally:
        child.end()
    assert until(lambda: not child.alive())


@WINDOWS
def test_a_program_started_on_it_draws_there(desktop, tmp_path):
    pytest.importorskip("tkinter", reason="no tkinter to draw a window with")
    script = tmp_path / "draw.py"
    script.write_text(textwrap.dedent("""
        import tkinter
        root = tkinter.Tk()
        root.geometry("600x400+0+0")
        root.configure(bg="#c03")
        tkinter.Label(root, text="drawn", bg="#fff").pack()
        root.after(30000, root.destroy)
        root.mainloop()
    """))
    _draws(desktop(), [sys.executable, str(script)])


@pytest.mark.skipif(not CHROME, reason="no Chrome at its usual places")
@WINDOWS
def test_a_headed_browser_renders_on_it(desktop, tmp_path):
    _draws(desktop(), [CHROME, f"--user-data-dir={tmp_path / 'store'}",
                       "--no-first-run", "--no-default-browser-check",
                       "data:text/html,<body style='background:%23c03'><h1>x</h1>"])


@WINDOWS
def test_a_start_that_fails_leaves_nothing(desktop, tmp_path):
    one = desktop()
    with pytest.raises(OSError, match="CreateProcessW"):
        one.start_child([str(tmp_path / "missing.exe")], env=dict(os.environ))
    assert one.windows() == []


@WINDOWS
def test_a_killed_supervisor_takes_its_programs_with_it(account_places, tmp_path):
    generation = lock.new_generation()
    code = textwrap.dedent(f"""
        import json, os, sys, time
        from moxi_browsers import display, places
        found = places.of_account(places.Account(home={str(account_places.home)!r},
            roaming={str(account_places.home / "AppData" / "Roaming")!r},
            local={str(account_places.home / "AppData" / "Local")!r}))
        one = display.start(found, {generation!r})
        child = one.start_child([sys.executable, "-c", "import time; time.sleep(60)"],
                                env=dict(os.environ))
        print(json.dumps({{"pid": child.pid}}), flush=True)
        time.sleep(60)
    """)
    supervisor = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE,
                                  text=True)
    try:
        pid = json.loads(supervisor.stdout.readline())["pid"]
        child = proc.identity(pid)
        assert child is not None and proc.alive(child)
    finally:
        supervisor.kill()
        supervisor.wait(10)
        supervisor.stdout.close()
    assert until(lambda: not proc.alive(child), 10.0)
    left = Display(provider="desktop", resources={
        "desktop": display_windows.DESKTOP_PREFIX + generation})
    assert until(lambda: "has ended" in display.probe(left), 10.0), display.probe(left)
