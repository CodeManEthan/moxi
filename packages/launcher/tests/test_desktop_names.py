"""The desktop's names a launch into a slot reads fresh from the user manager
(`desktop_names`): the answer read as systemd writes it, a quoted value included; what
wins over what; a desktop that changed; the three display names kept out; no call off
Linux, without systemd, or for a launch that isn't into a slot; a failed, late or strange
answer, which leaves the launch as it was; the warning line where it can matter and
nowhere else; and the real call refused in a test run. Every answer is a stand-in's."""

from __future__ import annotations

import dataclasses
import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

import launcher_fake_slots as fake
import launcher_fake_turns as fake_turns
from launcher_fake_harness import Harness
from moxi_launcher import api, desktop_names, slots, store
from moxi_launcher.api import LaunchRequest, ReplayRequest
from moxi_launcher.compose import common

TESTS = Path(__file__).resolve().parent
SID = "5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f"
SID2 = "0b1c2d3e-4f50-4617-8899-aabbccddeeff"

#: What a KDE desktop's user manager holds, beside names of its own.
KDE = ("HOME=/home/you\nLANG=C.UTF-8\nPATH=/usr/bin:/bin\n"
       "XDG_CURRENT_DESKTOP=KDE\nXDG_SESSION_DESKTOP=KDE\nDESKTOP_SESSION=plasma\n"
       "KDE_FULL_SESSION=true\nKDE_SESSION_VERSION=6\n"
       "DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus\n"
       "DISPLAY=:0\nWAYLAND_DISPLAY=wayland-0\nXAUTHORITY=/run/user/1000/xauth_abc\n")
#: What a GNOME desktop's user manager holds.
GNOME = ("HOME=/home/you\nXDG_CURRENT_DESKTOP=ubuntu:GNOME\nXDG_SESSION_DESKTOP=ubuntu\n"
         "DESKTOP_SESSION=ubuntu\nGNOME_DESKTOP_SESSION_ID=this-is-deprecated\n"
         "DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus\n"
         "DISPLAY=:0\nWAYLAND_DISPLAY=wayland-0\n")
#: What a machine without a desktop holds.
HEADLESS = ("HOME=/home/you\nPATH=/usr/bin:/bin\n"
            "DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus\n")
#: A desktop whose session put its screen into the user manager but none of its names.
SCREEN_ONLY = "HOME=/home/you\nDISPLAY=:0\nWAYLAND_DISPLAY=wayland-0\n"

#: What the slots' server holds of the names: those of a desktop that ran before.
OLD = {"XDG_CURRENT_DESKTOP": "GNOME", "DESKTOP_SESSION": "gnome",
       "GNOME_DESKTOP_SESSION_ID": "old", "DBUS_SESSION_BUS_ADDRESS": "unix:path=/old/bus"}

KDE_NAMES = {"XDG_CURRENT_DESKTOP": "KDE", "XDG_SESSION_DESKTOP": "KDE",
             "DESKTOP_SESSION": "plasma", "KDE_FULL_SESSION": "true",
             "KDE_SESSION_VERSION": "6",
             "DBUS_SESSION_BUS_ADDRESS": "unix:path=/run/user/1000/bus"}


class Manager:
    """A stand-in user manager: answers `text` (with `code`), or raises `raises`, and
    keeps each call it is asked."""

    def __init__(self, text: str = KDE, *, code: int = 0,
                 raises: BaseException | None = None, found: bool = True):
        self.text, self.code, self.raises, self.found = text, code, raises, found
        self.calls: list[tuple[tuple[str, ...], float]] = []

    def __call__(self, argv, *, timeout_s):
        self.calls.append((tuple(argv), timeout_s))
        if self.raises is not None:
            raise self.raises
        if not self.found:
            return None
        return subprocess.CompletedProcess(list(argv), self.code, self.text, "")


@pytest.fixture
def manager(monkeypatch):
    def put(text: str = KDE, **kwargs) -> Manager:
        made = Manager(text, **kwargs)
        monkeypatch.setattr(desktop_names, "RUNNER", made)
        return made
    return put


@pytest.fixture
def on_linux(monkeypatch):
    """The launch reads as one on Linux, wherever the test runs."""
    monkeypatch.setattr(desktop_names, "_platform", lambda: "linux")


@pytest.fixture(autouse=True)
def no_turns(monkeypatch):
    fake_turns.hide(monkeypatch)


@pytest.fixture
def harness(tmp_path, monkeypatch) -> Harness:
    return Harness.on_path(tmp_path, monkeypatch)


@pytest.fixture
def work(tmp_path) -> Path:
    path = tmp_path / "work"
    path.mkdir()
    return path


@pytest.fixture
def rig(tmp_path, monkeypatch):
    slots_dir = tmp_path / "fake-slots"
    slots_dir.mkdir()
    monkeypatch.setenv(slots.SLOTS_ENV, "launcher_fake_slots")
    monkeypatch.setenv(fake.DIR, str(slots_dir))
    monkeypatch.syspath_prepend(str(TESTS))
    fake.reset()
    script = slots_dir / "script.json"

    def plan(**keys):
        now = json.loads(script.read_text()) if script.exists() else {}
        script.write_text(json.dumps({**now, **keys}))

    return SimpleNamespace(plan=plan, calls=lambda name=None: fake.calls(slots_dir, name))


@pytest.fixture
def old_names(monkeypatch):
    """The launching process holds an old desktop's names, as the slots' server does."""
    for name in (*desktop_names.NAMES, *desktop_names.DISPLAY_NAMES):
        monkeypatch.delenv(name, raising=False)
    for name, value in OLD.items():
        monkeypatch.setenv(name, value)


def row(rid: str = "r1") -> store.LaunchRow:
    conn = store.connect(create=False)
    try:
        found = store.get(conn, rid)
    finally:
        conn.close()
    assert found is not None
    return found


def free(rig, number: int) -> None:
    rig.plan(slots={str(number): {"state": "free", "launchable": True}})


def slot_launch(work: Path, rig, *, rid: str = "r1", number: int = 3, sid: str = SID):
    free(rig, number)
    return api.launch(LaunchRequest(typed={"target": "slot", "slot": str(number)},
                                    cwd=str(work), request_id=rid, session_id=sid,
                                    actor="ann"))


def started_env(rig) -> dict[str, str]:
    calls = rig.calls("start") + rig.calls("respawn")
    return calls[-1]["env"]


def desktop_of(env) -> dict[str, str]:
    return {name: env[name] for name in (*desktop_names.NAMES, *desktop_names.DISPLAY_NAMES)
            if name in env}


# -- the answer ---------------------------------------------------------------------------


def test_the_answer_is_read_as_systemd_writes_it_a_quoted_value_too():
    text = ("XDG_CURRENT_DESKTOP=KDE\nDESKTOP_SESSION=$'plasma\\x20wayland\\n'\n"
            "KDE_SESSION_VERSION=5\nKDE_SESSION_VERSION=6\nOTHER=$'not\\qread'\n")
    got = desktop_names.shown_env(text, desktop_names.NAMES)
    assert got == {"XDG_CURRENT_DESKTOP": "KDE", "DESKTOP_SESSION": "plasma wayland\n",
                   "KDE_SESSION_VERSION": "6"}


@pytest.mark.parametrize("text", ["no equals sign here\n", "=value\n",
                                  "DESKTOP_SESSION=$'open\n",
                                  "DESKTOP_SESSION=$'a\\qb'\n"])
def test_a_strange_answer_is_no_answer(manager, text):
    made = manager(text)
    assert desktop_names.read(platform="linux") is None
    assert len(made.calls) == 1


def test_the_call_is_the_read_only_one_with_its_short_limit(manager):
    made = manager()
    answer = desktop_names.read(platform="linux")
    assert made.calls == [(("systemctl", "--user", "show-environment"),
                           desktop_names.TIMEOUT_S)]
    assert desktop_names.TIMEOUT_S <= 5
    assert answer.values["KDE_SESSION_VERSION"] == "6"


@pytest.mark.parametrize("kind", ["no-systemd", "failed", "late", "unstartable"])
def test_no_systemd_a_failed_or_a_late_call_is_no_answer(manager, kind):
    made = {"no-systemd": lambda: manager(found=False),
            "failed": lambda: manager("Failed to connect to bus", code=1),
            "late": lambda: manager(raises=subprocess.TimeoutExpired(
                ["systemctl"], desktop_names.TIMEOUT_S)),
            "unstartable": lambda: manager(raises=PermissionError("denied"))}[kind]()
    assert desktop_names.read(platform="linux") is None
    assert len(made.calls) == 1


@pytest.mark.parametrize("platform", ["darwin", "win32", "cygwin", "freebsd14"])
def test_off_linux_no_call_is_made(manager, platform):
    made = manager()
    assert desktop_names.read(platform=platform) is None
    assert made.calls == []


def test_the_real_call_is_refused_in_a_test_run(monkeypatch):
    from moxi import proc

    def no_run(*args, **kwargs):
        raise AssertionError("a real call to the user manager")

    monkeypatch.setattr(proc, "run", no_run)
    with pytest.raises(desktop_names.RealCallRefused):
        desktop_names.default_runner()
    # A launch with no stand-in, in a test of any package, has no answer.
    monkeypatch.setattr(desktop_names, "RUNNER", None)
    assert desktop_names.read(platform="linux") is None


# -- what wins ----------------------------------------------------------------------------


def answer(text: str) -> desktop_names.Answer:
    return desktop_names.Answer(desktop_names.shown_env(
        text, (*desktop_names.NAMES, *desktop_names.DISPLAY_NAMES)))


def test_the_fresh_names_win_over_the_old_ones_and_a_changed_desktop_leaves_none():
    got, line = desktop_names.apply({"HOME": "/h", **OLD}, answer(KDE))
    assert got == {"HOME": "/h", **KDE_NAMES}
    assert "GNOME_DESKTOP_SESSION_ID" not in got and line is None


def test_a_gnome_answer():
    got, line = desktop_names.apply({"HOME": "/h", "KDE_SESSION_VERSION": "5",
                                     "KDE_FULL_SESSION": "true"}, answer(GNOME))
    assert got == {"HOME": "/h", "XDG_CURRENT_DESKTOP": "ubuntu:GNOME",
                   "XDG_SESSION_DESKTOP": "ubuntu", "DESKTOP_SESSION": "ubuntu",
                   "GNOME_DESKTOP_SESSION_ID": "this-is-deprecated",
                   "DBUS_SESSION_BUS_ADDRESS": "unix:path=/run/user/1000/bus"}
    assert line is None


def test_the_display_names_never_come_in_though_the_manager_holds_them():
    assert {"DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY"} == set(desktop_names.DISPLAY_NAMES)
    assert not set(desktop_names.DISPLAY_NAMES) & set(desktop_names.NAMES)
    got, _ = desktop_names.apply({"HOME": "/h"}, answer(KDE))
    assert not set(desktop_names.DISPLAY_NAMES) & set(got)


def test_without_a_desktop_nothing_is_taken_out():
    got, line = desktop_names.apply({"HOME": "/h", "XDG_CURRENT_DESKTOP": "mine"},
                                    answer(HEADLESS))
    assert got == {"HOME": "/h", "XDG_CURRENT_DESKTOP": "mine",
                   "DBUS_SESSION_BUS_ADDRESS": "unix:path=/run/user/1000/bus"}
    assert line is None


def test_no_answer_leaves_the_environment_as_it_is():
    assert desktop_names.apply({"HOME": "/h", **OLD}, None) == ({"HOME": "/h", **OLD}, None)


def test_the_launch_and_the_account_win_over_the_fresh_names(work, harness, rig,
                                                             manager, on_linux):
    manager(KDE)
    free(rig, 3)
    request = LaunchRequest(typed={"target": "slot", "slot": "3"}, cwd=str(work),
                            request_id="r1", session_id=SID, actor="ann")
    base, _ = api._child_base(request, {"HOME": "/h", **OLD}, target="slot")
    composition = api.preview(request)
    own = dataclasses.replace(
        composition, env={**composition.env, "KDE_SESSION_VERSION": "launch's"},
        values={**composition.values, "account_env": {"DESKTOP_SESSION": "account's",
                                                      "XDG_CURRENT_DESKTOP": None}})
    got = common.child_env(base, own)
    assert got["KDE_SESSION_VERSION"] == "launch's"
    assert got["DESKTOP_SESSION"] == "account's"
    assert "XDG_CURRENT_DESKTOP" not in got
    assert got["KDE_FULL_SESSION"] == "true"


# -- each kind of launch into a slot ------------------------------------------------------


@pytest.mark.slot_target
def test_a_first_launch_into_a_slot_gets_the_fresh_names(work, harness, rig, manager,
                                                         on_linux, old_names):
    made = manager(KDE)
    got = slot_launch(work, rig)
    assert got.state == "started"
    assert desktop_of(started_env(rig)) == KDE_NAMES
    assert len(made.calls) == 1
    assert desktop_names.MISSING not in got.warnings


def record_old(work, rig, manager, monkeypatch) -> None:
    """A launch made while the user manager couldn't be read: its row records the old
    names the launching process held."""
    manager(found=False)
    slot_launch(work, rig)
    assert row("r1").base_env["XDG_CURRENT_DESKTOP"] == "GNOME"
    assert row("r1").base_env["DBUS_SESSION_BUS_ADDRESS"] == "unix:path=/old/bus"


@pytest.mark.slot_target
@pytest.mark.parametrize("kind", ["relaunch", "resume", "fork", "unrecorded"])
def test_each_replay_into_a_slot_gets_the_fresh_names_never_the_recorded_ones(
        work, harness, rig, manager, on_linux, old_names, monkeypatch, kind):
    record_old(work, rig, manager, monkeypatch)
    original = row("r1")
    if kind == "unrecorded":
        original = dataclasses.replace(original, base_env_json=None)
    made = manager(KDE)
    free(rig, 5)
    asked = {"relaunch": lambda: ReplayRequest(original, relaunch_of="r1", request_id="r2",
                                               slot=5),
             "unrecorded": lambda: ReplayRequest(original, relaunch_of="r1",
                                                 request_id="r2", slot=5),
             "resume": lambda: ReplayRequest(original, resume_of="r1", request_id="r2",
                                             slot=5),
             "fork": lambda: ReplayRequest(original, fork_of=SID, request_id="r2",
                                           target="slot", slot=5)}[kind]()
    got = api.launch(asked)
    assert got.state == "started", got
    assert desktop_of(started_env(rig)) == KDE_NAMES
    assert len(made.calls) == 1
    # The row records the fresh ones it was given, under the names it records.
    assert row("r2").base_env["XDG_CURRENT_DESKTOP"] == "KDE"


@pytest.mark.slot_target
def test_a_replay_with_no_answer_takes_its_names_as_before(work, harness, rig, manager,
                                                           on_linux, old_names,
                                                           monkeypatch):
    record_old(work, rig, manager, monkeypatch)
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", "unix:path=/caller/bus")
    manager("Failed to connect to bus", code=1)
    free(rig, 5)
    api.launch(ReplayRequest(row("r1"), relaunch_of="r1", request_id="r2", slot=5))
    env = started_env(rig)
    assert env["XDG_CURRENT_DESKTOP"] == "GNOME"
    assert env["DBUS_SESSION_BUS_ADDRESS"] == "unix:path=/caller/bus"


@pytest.mark.slot_target
def test_the_preview_of_a_slot_launch_reads_the_names_too(work, harness, rig, manager,
                                                          on_linux, old_names):
    manager(KDE)
    free(rig, 3)
    request = LaunchRequest(typed={"target": "slot", "slot": "3"}, cwd=str(work),
                            request_id="r1", session_id=SID, actor="ann")
    composition = api.preview(request)
    assert desktop_of(api.child_env(request, composition)) == KDE_NAMES


# -- where no call is made ----------------------------------------------------------------


@pytest.mark.parametrize("target", ["terminal", "headless"])
def test_a_launch_that_isnt_into_a_slot_makes_no_call(work, harness, manager, on_linux,
                                                      old_names, monkeypatch, target):
    made = manager(KDE)
    seen = []
    import launcher_starts as starts

    starts.stand_in(monkeypatch, lambda command, argv, env, cwd: seen.append(env))
    from moxi_launcher import targets

    monkeypatch.setattr(targets, "_spawn", lambda *args, **kwargs: 999999)
    typed = {"target": target}
    if target == "headless":
        typed.update(brief="Start it.", posture="go")
    request = LaunchRequest(typed=typed, cwd=str(work), request_id="r1", session_id=SID,
                            actor="ann")
    api.preview(request)
    api.launch(request)
    assert made.calls == []
    if seen:
        assert desktop_of(seen[-1]) == OLD


@pytest.mark.slot_target
@pytest.mark.parametrize("platform", ["darwin", "win32"])
def test_a_slot_launch_off_linux_makes_no_call(work, harness, rig, manager, old_names,
                                               monkeypatch, platform):
    made = manager(KDE)
    monkeypatch.setattr(desktop_names, "_platform", lambda: platform)
    got = slot_launch(work, rig)
    assert made.calls == []
    assert desktop_of(started_env(rig)) == OLD
    assert desktop_names.MISSING not in got.warnings


# -- the warning line ---------------------------------------------------------------------


@pytest.mark.slot_target
def test_the_warning_where_a_desktop_runs_and_its_names_are_missing(
        work, harness, rig, manager, on_linux, monkeypatch):
    for name in (*desktop_names.NAMES, *desktop_names.DISPLAY_NAMES):
        monkeypatch.delenv(name, raising=False)
    manager(SCREEN_ONLY)
    said: list[str] = []
    free(rig, 3)
    got = api.launch(LaunchRequest(typed={"target": "slot", "slot": "3"}, cwd=str(work),
                                   request_id="r1", session_id=SID, actor="ann"),
                     warn=said.append)
    assert desktop_names.MISSING in got.warnings and desktop_names.MISSING in said
    assert not set(desktop_names.DISPLAY_NAMES) & set(started_env(rig))


@pytest.mark.slot_target
@pytest.mark.parametrize("text", [KDE, GNOME, HEADLESS, "", None])
def test_no_warning_where_it_cant_matter(work, harness, rig, manager, on_linux,
                                         monkeypatch, text):
    for name in (*desktop_names.NAMES, *desktop_names.DISPLAY_NAMES):
        monkeypatch.delenv(name, raising=False)
    if text is None:
        manager(found=False)
    else:
        manager(text)
    got = slot_launch(work, rig)
    assert desktop_names.MISSING not in got.warnings


def test_no_warning_where_the_launch_holds_the_names_itself():
    got, line = desktop_names.apply({"XDG_CURRENT_DESKTOP": "KDE"}, answer(SCREEN_ONLY))
    assert got == {"XDG_CURRENT_DESKTOP": "KDE"} and line is None
    _, line = desktop_names.apply({}, answer(SCREEN_ONLY))
    assert line == desktop_names.MISSING
