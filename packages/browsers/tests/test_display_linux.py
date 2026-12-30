"""Linux's separate display: Xvfb of one open's own, its private key, its framebuffer, a
failed start and a killed supervisor. The live tests skip, by name, where no Xvfb is at
one of its usual places."""

from __future__ import annotations

import json
import os
import signal
import stat
import struct
import subprocess
import sys
import textwrap
import time

import pytest
from moxi import proc

from moxi_browsers import display, display_linux, doctor, lock, places
from moxi_browsers.records import Display, OpenRecord, Owner, stamp

LINUX = sys.platform.startswith("linux")


def _found(paths) -> str:
    return next((one for one in paths if os.path.isfile(one) and os.access(one, os.X_OK)),
                "")


XVFB = _found(display_linux.PROGRAM_PLACES) if LINUX else ""
CHROME = _found(("/opt/google/chrome/chrome", "/usr/bin/chromium",
                 "/usr/lib/chromium/chromium", "/usr/lib64/chromium-browser/chromium-browser",
                 "/snap/bin/chromium")) if LINUX else ""
LIVE = pytest.mark.skipif(not XVFB, reason="no Xvfb at its usual places: the live display "
                          "tests need it")


@pytest.fixture
def account_places(tmp_path):
    home = tmp_path / "account"
    for name in ("Roaming", "Local"):
        (home / "AppData" / name).mkdir(parents=True)
    return places.of_account(places.Account(home=str(home),
                                            roaming=str(home / "AppData" / "Roaming"),
                                            local=str(home / "AppData" / "Local")))


@pytest.fixture
def running(account_places):
    started = []

    def make(generation="g1", **options):
        one = display.start(account_places, generation, **options)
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
        time.sleep(0.05)
    return check()


def test_the_program_comes_from_its_usual_places_never_the_path(tmp_path, monkeypatch):
    fake = tmp_path / "bin" / "Xvfb"
    fake.parent.mkdir()
    fake.write_text("#!/bin/sh\nexit 0\n")
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", str(fake.parent))
    monkeypatch.setattr(display_linux, "PROGRAM_PLACES", (str(tmp_path / "none" / "Xvfb"),))
    with pytest.raises(display.Unavailable) as caught:
        display_linux.find_program()
    assert str(tmp_path / "none" / "Xvfb") in caught.value.reason
    assert "install Xvfb" in caught.value.fix
    found = display_linux.status()
    assert not found.available and found.fix == display_linux.FIX_MISSING
    with pytest.raises(display.Unavailable, match="not absolute"):
        display_linux.find_program("Xvfb")
    with pytest.raises(display.Unavailable, match="no Xvfb program is at"):
        display_linux.find_program(str(tmp_path / "missing"))


def test_the_access_file_holds_one_key_for_any_host_and_display(tmp_path):
    cookie = bytes(range(16))
    entry = display_linux.authority_entry(cookie)
    assert entry[:2] == b"\xff\xff"
    path = tmp_path / "Xauthority"
    path.write_bytes(entry)
    assert display_linux.read_cookie(path) == cookie
    path.write_bytes(display_linux.authority_entry(b"short"))
    with pytest.raises(ValueError, match="no MIT-MAGIC-COOKIE-1"):
        display_linux.read_cookie(path)


def _dump(width, height, pixels) -> bytes:
    name = b"x\0"
    header_size = 100 + len(name)
    fields = [header_size, 7, 2, 24, width, height, 0, 0, 32, 0, 32, 32, width * 4, 4,
              0xFF0000, 0xFF00, 0xFF, 8, 0, 0, width, height, 0, 0, 0]
    return struct.pack(">25I", *fields) + name + b"".join(pixels)


def test_a_frame_counts_the_colours_a_dump_holds(tmp_path):
    path = tmp_path / "screen"
    path.write_bytes(_dump(4, 2, [b"\0\0\0\0"] * 8))
    assert display_linux.read_frame(path) == display.Frame(4, 2, 1)
    assert display_linux.read_frame(path).blank
    path.write_bytes(_dump(4, 2, [b"\0\0\0\0"] * 4 + [b"\x10\x20\x30\0"] * 4))
    assert display_linux.read_frame(path).colours == 2
    path.write_bytes(_dump(4, 2, [b"\0\0\0\0"] * 3))
    with pytest.raises(ValueError, match="shorter"):
        display_linux.read_frame(path)


def test_a_child_never_takes_the_display_of_whoever_ran_the_command():
    base = {"DISPLAY": ":0", "WAYLAND_DISPLAY": "wayland-0", "WAYLAND_SOCKET": "3",
            "XAUTHORITY": "/home/you/.Xauthority", "LANG": "C"}
    got = display.child_env(base, {"DISPLAY": ":7", "XAUTHORITY": "/s/Xauthority"})
    assert got == {"DISPLAY": ":7", "XAUTHORITY": "/s/Xauthority", "LANG": "C"}


@LIVE
def test_a_display_of_its_own_lets_in_only_its_key_and_ignores_the_ambient_one(
        account_places, running, monkeypatch):
    monkeypatch.setenv("DISPLAY", ":0")
    one = running("g1")
    assert one.display.provider == "xvfb" and one.display.proc is not None
    assert one.env["DISPLAY"] == one.display.resources["display"]
    assert one.healthy() == "" and display.probe(one.display) == ""
    assert display_linux.setup_reply(one.number, None) != 1
    gen_dir = display.generation_dir(account_places, "g1")
    assert stat.S_IMODE(gen_dir.stat().st_mode) == 0o700
    assert stat.S_IMODE((gen_dir / "Xauthority").stat().st_mode) == 0o600
    assert one.capture().blank
    assert display.status(account_places).available
    second = running("g2")
    assert second.number != one.number
    one.close()
    assert not gen_dir.exists() and display.probe(one.display)


def _render_check(one, argv, env):
    child = one.start_child(argv, env=env)
    try:
        assert until(lambda: not one.capture().blank, 20.0), "nothing was drawn"
    finally:
        child.end()
    assert until(lambda: not child.alive())


@LIVE
def test_a_program_started_on_it_draws_there(running, tmp_path):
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
    one = running("g1")
    probe = subprocess.run([sys.executable, "-c", "import tkinter; tkinter.Tk()"],
                           env=one.child_env(dict(os.environ)), capture_output=True,
                           timeout=20, check=False)
    if probe.returncode != 0:
        pytest.skip("tkinter can't open a window here")
    _render_check(one, [sys.executable, str(script)], dict(os.environ))


@pytest.mark.skipif(not CHROME, reason="no Chrome or Chromium at its usual places")
@LIVE
def test_a_headed_browser_renders_on_it(running, tmp_path):
    one = running("g1")
    store = tmp_path / "store"
    _render_check(one, [CHROME, f"--user-data-dir={store}", "--no-first-run",
                        "--no-default-browser-check",
                        "data:text/html,<body style='background:%23c03'><h1>drawn</h1>"],
                  dict(os.environ))


def _script(tmp_path, body: str) -> str:
    path = tmp_path / "fake-Xvfb"
    path.write_text("#!/bin/sh\n" + body)
    path.chmod(0o755)
    return str(path)


@LIVE
def test_a_start_that_fails_leaves_nothing(account_places, tmp_path, monkeypatch):
    with pytest.raises(display.Unavailable, match="ended before it was ready: boom"):
        display.start(account_places, "g1", program=_script(tmp_path, "echo boom >&2\n"))
    assert display.abandoned(account_places, []) == []
    monkeypatch.setattr(display, "READY_S", 1.0)
    marker = tmp_path / "pid"
    slow = _script(tmp_path, f"echo $$ > {marker}\nexec sleep 30\n")
    with pytest.raises(display.Unavailable, match="not ready within 1 seconds"):
        display.start(account_places, "g2", program=slow)
    left = proc.identity(int(marker.read_text()))
    assert left is None or not proc.alive(left)
    assert display.abandoned(account_places, []) == []


@LIVE
def test_a_killed_supervisor_takes_its_display_with_it(account_places, tmp_path):
    code = textwrap.dedent(f"""
        import json, sys, time
        from moxi_browsers import display, places
        found = places.of_account(places.Account(home={str(account_places.home)!r}))
        one = display.start(found, "g1")
        print(json.dumps({{"pid": one.display.proc.pid}}), flush=True)
        time.sleep(60)
    """)
    supervisor = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE,
                                  text=True)
    try:
        pid = json.loads(supervisor.stdout.readline())["pid"]
        xvfb = proc.identity(pid)
        assert xvfb is not None and proc.alive(xvfb)
    finally:
        supervisor.send_signal(signal.SIGKILL)
        supervisor.wait(10)
        supervisor.stdout.close()
    assert until(lambda: not proc.alive(xvfb), 10.0)
    gen_dir = display.generation_dir(account_places, "g1")
    assert display.abandoned(account_places, []) == [gen_dir]
    assert display.abandoned(account_places, ["g1"]) == []
    assert display.remove_abandoned(account_places, []) == [gen_dir]
    assert not gen_dir.exists()


@LIVE
def test_clean_ends_only_a_recorded_process_that_still_matches(account_places, running):
    one = running("g1")
    reused = Display(provider="xvfb", proc=proc.ProcId(one.display.proc.pid,
                                                       one.display.proc.started + 100),
                     resources={"generation": "g1"})
    assert display.clean(account_places, reused) == [
        str(display.generation_dir(account_places, "g1"))]
    assert proc.alive(one.display.proc)
    assert display.clean(account_places, one.display) == [str(one.display.proc.pid)]
    assert until(lambda: not proc.alive(one.display.proc))
    with pytest.raises(ValueError, match="plain name"):
        display.generation_dir(account_places, "../g1")


def _put(account_places, record: Display, name="work"):
    me = proc.identity(os.getpid())
    now = stamp(time.time())
    rec = OpenRecord(profile=name, generation="g1", phase="live", command=me,
                     owner=Owner(kind="person", session_proc=None), opened_at=now,
                     supervisor=me, browser=me, display=record, live_at=now)
    with lock.profile_mutex(account_places, name):
        lock.publish(account_places, rec)


def test_the_doctors_display_row_names_a_stopped_display_and_a_left_one(account_places,
                                                                       monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr(display, "status", lambda places: display.Status(
        "xvfb", available=True, detail="stand-in"))
    locks = account_places.state_dir / lock.LOCKS_DIR
    locks.mkdir(parents=True)
    names = ["home", "work"]
    for name in names:
        (locks / f"{name}.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(lock, "read_open", lambda places, name: SimpleNamespace(
        display=SimpleNamespace(resources={"generation": f"g{name}", "display": ":5"})))
    stopped = {"names": ["work"]}
    monkeypatch.setattr(display, "probe", lambda found: "it has ended" if found.resources[
        "generation"][1:] in stopped["names"] else "")
    left = {"paths": []}
    monkeypatch.setattr(display, "abandoned", lambda places, keep: left["paths"])

    def parts():
        row = doctor.check_display(account_places, None)
        return row.state, row.problem, row.fix_words, row.fix_command

    one = "The check couldn't confirm a profile's display still runs separately"
    several = "The check couldn't confirm some profiles' displays still run separately"
    next_open = "If a profile is still open, have its owner close it before trying a new open"
    check_work = f"Check the display problem in the detail for work. {next_open}"
    check_both = f"Check the display problem in the detail for home and work. {next_open}"
    assert parts() == ("warn", one, check_work, None)
    stopped["names"] = names
    assert parts() == ("warn", several, check_both, None)
    stopped["names"] = []
    stray_dir = account_places.state_dir / display.DISPLAYS_DIR / "stray"
    left["paths"] = [stray_dir]
    remove = f"Remove {stray_dir} by hand once you confirm its display has ended"
    assert parts() == ("warn", "A display folder is left without a readable open record "
                       "naming it", remove, None)
    left["paths"] = [stray_dir, stray_dir.with_name("other")]
    each = ("Remove each display folder the detail names by hand once you confirm its "
            "display has ended")
    assert parts() == ("warn", "Some display folders have no readable open record naming "
                       "them", each, None)
    stopped["names"] = ["work"]
    assert parts() == ("warn", f"{one}, and some display folders lack a readable open "
                       "record", f"{check_work}. {each}", None)
    stopped["names"], left["paths"] = names, [stray_dir]
    assert parts() == ("warn", f"{several}, and a display folder lacks a readable open "
                       "record", f"{check_both}. {remove}", None)


@LIVE
def test_the_doctors_display_row(account_places, running):
    row = doctor.check_display(account_places, None)
    assert row.state == "ok" and "Xvfb at" in row.detail
    one = running("g1")
    _put(account_places, one.display)
    row = doctor.check_display(account_places, None)
    assert row.state == "ok" and f"work ({one.env['DISPLAY']})" in row.detail
    one.close()
    row = doctor.check_display(account_places, None)
    assert row.state == "warn" and "profile work's display" in row.detail
    problem = "The check couldn't confirm a profile's display still runs separately"
    words = ("Check the display problem in the detail for work. If a profile is still open, "
             "have its owner close it before trying a new open")
    assert (row.problem, row.fix_words, row.fix_command) == (problem, words, None)
    stray_dir = display.generation_dir(account_places, "stray")
    stray_dir.mkdir(parents=True)
    row = doctor.check_display(account_places, None)
    assert "display folders no open keeps" in row.detail
    assert (row.problem, row.fix_words, row.fix_command) == (
        f"{problem}, and a display folder lacks a readable open record",
        f"{words}. Remove {stray_dir} by hand once you confirm its display has ended", None)



def test_the_doctors_display_row_limits_a_missing_window_station_to_this_process(
        account_places, monkeypatch):
    without_station = display.Status(
        "windows", available=False, detail="this process's window station can't be read",
        fix="open from a session that has a window station")
    monkeypatch.setattr(display, "status", lambda places: without_station)
    row = doctor.check_display(account_places, None)
    assert (row.state, row.problem, row.fix_words, row.fix_command, row.fix) == (
        "warn", "This process can't provide a separate display, so an agent opening a "
        "profile from here is refused", None, None, without_station.fix)
