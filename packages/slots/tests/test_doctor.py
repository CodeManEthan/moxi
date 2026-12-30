"""slots' doctor rows and the server's health check, on fakes."""

from __future__ import annotations

import os
import sys
import time
from types import SimpleNamespace

import pytest

from moxi import config, files, paths, proc, units
from moxi.config import ConfigError
from moxi.doctor import Row
from moxi.terminal import pasted_line
from moxi.units import UnitState
from moxi_slots import doctor, health, places, runs, server, settings, shell, support, tmux
from moxi_slots.errors import PaneCapError, RegistryError, TmuxError, TryAgain
from moxi_slots.model import Drift, Hold
from moxi_slots.registry import Registry
from moxi_slots.registry import Row as SlotRow
from moxi_slots.setup import install_hint

from slots_kit import record, write_tool

pytestmark = pytest.mark.touches("packages/slots/src/moxi_slots/doctor.py",
                                 "packages/slots/src/moxi_slots/settings.py",
                                 "packages/slots/src/moxi_slots/health.py")


@pytest.fixture(autouse=True)
def linux(monkeypatch):
    monkeypatch.setattr(support, "system", lambda *a: support.LINUX)


POSIX = pytest.mark.skipif(sys.platform == "win32", reason="POSIX tmux/socket test")


def by_name(rows) -> dict[str, Row]:
    return {row.name: row for row in rows}


def parts(row: Row) -> tuple[str | None, str | None, str | None]:
    """A row's sentence, its words and its command line."""
    return row.problem, row.fix_words, row.fix_command


def line(*words: str) -> str:
    return pasted_line(list(words))


def tmux_setup_words(kind: str) -> str:
    return ("Install slots again, which runs its setup and records where tmux is. If tmux "
            f"is missing, install it first with {install_hint(kind)}")


TMUX_HAND_SET = (
    "This tmux path was set by hand and setup keeps it as it is. Clear it, then run "
    "moxi install slots to look up tmux on PATH. Or set the right path with "
    "moxi config set slots tmux PATH"
)


def test_an_unsupported_os_shows_one_off_row(monkeypatch):
    monkeypatch.setattr(support, "system", lambda *a: "freebsd14")
    rows = list(doctor.rows())
    assert len(rows) == 1
    assert rows[0].name == "system" and rows[0].state == "off"
    assert "in-terminal and headless" in rows[0].detail


@POSIX
def test_the_rows_on_a_system_slots_runs_on(fake_tmux, monkeypatch):
    record("tmux", str(fake_tmux()))
    monkeypatch.setattr(units, "backend", lambda: None)
    names = [row.name for row in doctor.rows()]
    assert names == ["system", "memory cap", "tmux", "server mode", "options", "socket",
                     "launch files", "trampoline", "mismatches", "registry", "holds", "hooks"]


@pytest.mark.parametrize("reserve_mib", [0, 4096])
def test_native_windows_slots_uses_the_core_memory_limit_suggestion(monkeypatch, reserve_mib):
    monkeypatch.setattr(support, "system", lambda: support.WINDOWS)
    suggested_cap = proc.suggested_cap
    system = SimpleNamespace(platform="win32")
    monkeypatch.setattr(proc, "suggested_cap",
                        lambda: suggested_cap(total_mib=32 * 1024, system=system))
    config.set_value("moxi", "memory_gate.reserve_mib", reserve_mib, by="test")

    row = doctor.memory_cap_row()
    assert row.state == "off"
    assert "For this computer: 5632 MiB." in row.detail
    assert "swap" not in row.detail
    assert ("queue jobs may wait for it" in row.detail) == bool(reserve_mib)
    assert row.fix == "Turn it on with `moxi config set slots memory.pane_max_mib 5632`"

    record("memory.pane_swap_mib", 1024)
    assert doctor.memory_cap_row() == row
    record("memory.pane_max_mib", 2048)
    row = doctor.memory_cap_row()
    assert row.state == "ok"
    assert "2048 MiB. Windows slot runs ignore the swap setting (1024 MiB)." in row.detail
    assert "For this computer: 5632 MiB." in row.detail
    assert ("queue jobs may wait for it" in row.detail) == bool(reserve_mib)
    assert row.fix is None


def test_linux_slots_doctor_recommends_both_memory_and_swap(monkeypatch):
    monkeypatch.setattr(proc, "suggested_cap", lambda: proc.SuggestedCap(5632, 3072, 32768))

    row = doctor.memory_cap_row()
    assert row.state == "off"
    assert "5632 MiB, and 3072 MiB of swap" in row.detail
    assert row.fix == ("Turn it on with `moxi config set slots memory.pane_max_mib 5632`, "
                       "then `moxi config set slots memory.pane_swap_mib 3072`")


def test_slots_doctor_explains_an_unavailable_memory_limit(monkeypatch):
    monkeypatch.setattr(proc, "suggested_cap",
                        lambda: proc.SuggestedCap(None, None, 8192, "no systemd user manager"))
    row = doctor.memory_cap_row()
    assert row.state == "off"
    assert row.detail == "No slot memory limit can be made here (no systemd user manager)."
    assert row.fix is None


def test_slots_doctor_shows_the_configured_memory_limit(monkeypatch):
    monkeypatch.setattr(proc, "suggested_cap", lambda: proc.SuggestedCap(5632, 3072, 32768))
    record("memory.pane_max_mib", 4096)
    record("memory.pane_swap_mib", 2048)
    row = doctor.memory_cap_row()
    assert row.state == "ok"
    assert "4096 MiB and 2048 MiB" in row.detail
    assert "5632 MiB, and 3072 MiB of swap" in row.detail
    assert row.fix is None


@POSIX
@pytest.mark.parametrize("kind", [support.LINUX, support.MACOS])
def test_the_tmux_row(fake_tmux, fence, monkeypatch, kind):
    monkeypatch.setattr(support, "system", lambda *a: kind)
    row = doctor.tmux_row()
    assert row.state == "fail" and "not recorded" in row.detail
    assert parts(row) == ("Slots has no record of where tmux is", tmux_setup_words(kind),
                          line("moxi", "install", "slots"))
    record("tmux", str(fake_tmux("tmux 3.1")))
    row = doctor.tmux_row()
    assert row.state == "fail" and "tmux 3.1" in row.detail
    assert parts(row) == (
        "Slots needs tmux 3.2 or newer, and the tmux it recorded is not",
        f"Install a newer tmux with {install_hint(kind)}, then install slots again with moxi "
        "install slots, so its setup records it", None)
    path = fake_tmux("tmux 3.5a", where="new")
    record("tmux", str(path))
    assert doctor.tmux_row() == Row("slots", "tmux", "ok", f"{path} (tmux 3.5a)")


@POSIX
@pytest.mark.parametrize("by", [settings.SETUP_BY, "test"])
def test_the_tmux_row_repairs_a_bad_path_by_who_set_it(fence, by):
    if by == settings.SETUP_BY:
        words = tmux_setup_words(support.LINUX)
        command = line("moxi", "install", "slots")
    else:
        words = TMUX_HAND_SET
        command = line("moxi", "config", "unset", "slots", "tmux")

    record("tmux", str(fence.short / "gone" / "tmux"), by=by)
    row = doctor.tmux_row()
    assert row.state == "fail" and "not an executable file" in row.detail
    assert parts(row) == ("The tmux that slots recorded can no longer be run", words, command)

    record("tmux", str(write_tool(fence.short / "broken" / "tmux", "exit 2\n")), by=by)
    row = doctor.tmux_row()
    assert row.state == "fail" and "-V exited 2" in row.detail
    assert parts(row) == (
        "The tmux that slots recorded did not answer when asked its version", words, command)


@pytest.mark.parametrize(("written", "used"), [(0, 1), (-4, 1), (1200, 999)])
def test_max_slots_outside_its_range_reads_as_the_nearest_end_with_a_warning(written, used):
    from moxi_slots import settings

    record("max_slots", written)
    assert settings.max_slots() == (used, written)
    [row] = doctor.max_slots_rows()
    assert (row.name, row.state) == ("max_slots", "warn")
    assert row.detail == f"max_slots is written as {written} and read as {used}"
    assert parts(row) == (
        "The most slots there can be is set outside 1 to 999, so slots uses the nearest end",
        f"Set it to {used}, the number slots uses now",
        line("moxi", "config", "set", "slots", "max_slots", str(used)))


@pytest.mark.parametrize("written", [1, 7, 999])
def test_max_slots_inside_its_range_gives_no_row(written):
    from moxi_slots import settings

    record("max_slots", written)
    assert settings.max_slots() == (written, None)
    assert doctor.max_slots_rows() == []


def test_max_slots_defaults_to_999():
    from moxi_slots import settings

    assert settings.max_slots() == (999, None)


def test_the_server_mode_row(monkeypatch):
    monkeypatch.setattr(units, "backend", lambda: "systemd")
    assert doctor.server_mode_row().state == "ok"
    monkeypatch.setattr(units, "backend", lambda: None)
    row = doctor.server_mode_row()
    assert row.state == "warn" and "first use" in row.detail
    assert parts(row) == ("No supervisor runs the slots server here, so nothing restarts it "
                          "if it stops", None, None)
    monkeypatch.setattr(support, "system", lambda *a: support.WSL2)
    row = doctor.server_mode_row()
    assert "dies with the WSL VM" in row.detail
    assert parts(row) == (
        "Without systemd, the slots server stops with WSL and ends every session in every "
        "slot",
        "Turn systemd on: put [boot] and systemd=true in /etc/wsl.conf, then run wsl "
        "--shutdown from Windows, which stops WSL and ends every session in every slot, then "
        "install slots again with moxi install slots", None)


@POSIX
@pytest.mark.parametrize("value, state", [("no", "warn"), ("yes", "ok")])
def test_the_linger_row_on_systemd(fence, monkeypatch, value, state):
    monkeypatch.setattr(units, "backend", lambda: "systemd")
    bin_dir = fence.short / "lbin"
    write_tool(bin_dir / "loginctl", f'echo "Linger={value}"\n')
    monkeypatch.setenv("PATH", str(bin_dir))
    monkeypatch.setenv("USER", "someone")
    row = doctor.linger_row()
    assert row.state == state
    if value == "no":
        assert parts(row) == ("Linger is off, so the slots server and every session in it "
                              "stop when you last log out", "Turn linger on for your account",
                              line("loginctl", "enable-linger", "someone"))


LINGER_UNREAD = "Slots cannot tell whether its server keeps running after you log out"


@POSIX
def test_the_linger_row_when_loginctl_gives_no_answer(fence, monkeypatch):
    monkeypatch.setattr(units, "backend", lambda: "systemd")
    monkeypatch.setenv("USER", "some one")
    monkeypatch.setenv("PATH", str(fence.short / "none"))
    row = doctor.linger_row()
    assert row.state == "warn" and "not on PATH" in row.detail
    assert parts(row) == (LINGER_UNREAD, None, None)
    bin_dir = fence.short / "lbin"
    write_tool(bin_dir / "loginctl", "exit 1\n")
    monkeypatch.setenv("PATH", str(bin_dir))
    row = doctor.linger_row()
    assert row.detail == "loginctl show-user some one gave no Linger value"
    ask = line("loginctl", "show-user", "some one", "--property=Linger")
    assert parts(row) == (LINGER_UNREAD, "Ask loginctl yourself whether linger is on", ask)

    def refused(*a, **kw):
        raise PermissionError("not allowed")

    monkeypatch.setattr(proc, "run", refused)
    row = doctor.linger_row()
    assert row.detail == "loginctl could not be read: not allowed"
    assert parts(row) == (LINGER_UNREAD, "Ask loginctl yourself whether linger is on", ask)


def test_no_linger_row_without_systemd(monkeypatch):
    monkeypatch.setattr(units, "backend", lambda: "launchd")
    assert doctor.linger_row() is None


@POSIX
def test_the_options_row_reads_the_live_values(fake_tmux, monkeypatch):
    record("tmux", str(fake_tmux()))
    shell_command = shell.command(str(paths.script(shell.SCRIPT)), {})
    calls = []

    def call(*args, timeout):
        calls.append(args)
        return tmux.Result(args, 0, f"off\non\n{shell_command}\noff\n", "")

    monkeypatch.setattr(tmux, "call", call)
    row = doctor.options_row()
    assert row.state == "warn" and "exit-unattached is on, not off" in row.detail
    assert "default-command" not in row.detail
    assert parts(row) == (
        "A tmux option slots sets has been changed, so a slot may end early or a pane "
        "escape its memory cap",
        f"Set it back by hand with tmux -S {places.socket()} set-option and the value the "
        "detail names, and take out what changes it in your tmux config. A restart of the "
        "slots server also sets it back, but it ends every session in every slot", None)
    assert calls[0] == ("show-options", "-s", "-v", "exit-empty", ";", "show-options", "-s",
                        "-v", "exit-unattached", ";", "show-options", "-g", "-v",
                        "default-command", ";", "show-options", "-g", "-v",
                        "destroy-unattached")
    monkeypatch.setattr(tmux, "call", lambda *a, timeout: tmux.Result(
        a, 0, f"off\noff\n{shell_command} MOXI_HOME=/m\noff\n", ""))
    assert doctor.options_row().state == "ok"


@POSIX
def test_the_options_row_warns_of_a_default_command_that_is_not_slots_shell(fake_tmux,
                                                                           monkeypatch):
    record("tmux", str(fake_tmux()))
    monkeypatch.setattr(tmux, "call", lambda *a, timeout: tmux.Result(
        a, 0, "off\noff\nexec zsh\noff\n", ""))
    row = doctor.options_row()
    assert row.state == "warn"
    assert "default-command is exec zsh, not moxi-slots-shell" in row.detail
    assert "outside its memory cap" in row.detail
    monkeypatch.setattr(tmux, "call", lambda *a, timeout: tmux.Result(
        a, 0, "on\non\nexec zsh\noff\n", ""))
    row = doctor.options_row()
    assert parts(row) == (
        "Tmux options slots sets have been changed, so a slot may end early or a pane "
        "escape its memory cap",
        f"Set them back by hand with tmux -S {places.socket()} set-option and the value the "
        "detail names, and take out what changes them in your tmux config. A restart of the "
        "slots server also sets them back, but it ends every session in every slot", None)


@POSIX
def test_the_options_row_says_when_the_options_could_not_be_read(fake_tmux, monkeypatch):
    record("tmux", str(fake_tmux()))

    def broken(*a, timeout):
        raise TmuxError("tmux show-options exited 1: lost server")

    monkeypatch.setattr(tmux, "call", broken)
    row = doctor.options_row()
    assert row.state == "warn" and "lost server" in row.detail
    assert parts(row) == ("Slots could not read the tmux options it sets on its server", None,
                          None)


@POSIX
def test_the_socket_row_fails_on_an_open_runtime_dir():
    runtime = places.runtime_dir(create=True)
    assert doctor.socket_row().state == "ok"
    runtime.chmod(0o755)
    row = doctor.socket_row()
    assert row.state == "fail" and "0755" in row.detail
    assert parts(row) == ("The folder that holds the slots server's socket is open to other "
                          "accounts", "Make it private to you", line("chmod", "700", str(runtime)))


@POSIX
@pytest.mark.parametrize("name", ["run dir", "run\\dir"])
def test_the_socket_rows_command_keeps_a_path_with_a_space_or_a_backslash_whole(
        fence, monkeypatch, name):
    runtime = fence.short / name
    runtime.mkdir(mode=0o755)
    runtime.chmod(0o755)
    monkeypatch.setattr(places, "runtime_dir", lambda create=False: runtime)
    monkeypatch.setattr(places, "socket", lambda: str(runtime / "tmux.sock"))
    row = doctor.socket_row()
    assert row.fix_command == pasted_line(["chmod", "700", str(runtime)])
    assert row.fix_command == f"chmod 700 '{runtime}'"


def test_a_place_that_is_not_private_gets_the_sentence_of_its_fault():
    loose = ("/r/a", doctor.Open("/r/a: mode 0755, not 0700"))
    other = ("/r/b", doctor.Open("/r/b: owned by uid 7, not you", owner=True))
    unread = ("/r/c", doctor.Open("/r/c cannot be read: denied", unreadable=True))
    what = "the slots server's socket"
    row = doctor._open_row("socket", "fail", what, [loose, ("/r/d", loose[1])])
    assert parts(row) == ("The folders that hold the slots server's socket are open to other "
                          "accounts", "Make them private to you",
                          line("chmod", "700", "/r/a", "/r/d"))
    row = doctor._open_row("socket", "fail", what, [other])
    assert row.detail == "/r/b: owned by uid 7, not you"
    assert parts(row) == (
        "The folder that holds the slots server's socket belongs to another account",
        "Have the account that owns /r/b or an administrator remove it, and slots makes it "
        "again, private to you, when it next needs it", None)
    row = doctor._open_row("socket", "fail", what, [unread])
    assert parts(row) == (
        "Slots cannot read the folder that holds the slots server's socket",
        "Find out why /r/c cannot be read: slots cannot tell who else may reach it", None)
    row = doctor._open_row("socket", "fail", what, [loose, other])
    assert row.detail == "/r/a: mode 0755, not 0700; /r/b: owned by uid 7, not you"
    assert parts(row) == (
        "Slots cannot be sure that the folders that hold the slots server's socket are "
        "private to you",
        "Have the account that owns /r/b or an administrator remove it, and slots makes it "
        "again, private to you, when it next needs it. Make it private to you with chmod 700 "
        "/r/a", None)


@POSIX
def test_the_launch_files_row_fails_on_an_open_launch_dir():
    launch_dir = places.launch_dir()
    launch_dir.mkdir(parents=True, mode=0o700)
    launch_dir.chmod(0o755)
    row = doctor.launch_files_row()
    assert row.state == "fail" and "0755" in row.detail
    assert parts(row) == ("The folder that holds each launch's environment is open to other "
                          "accounts", "Make it private to you",
                          line("chmod", "700", str(launch_dir)))


@POSIX
def test_the_launch_files_row_removes_stale_ones():
    launch_dir = places.launch_dir()
    launch_dir.mkdir(parents=True, mode=0o700)
    stale = launch_dir / "a1"
    stale.write_text("{}")
    past = time.time() - 600
    os.utime(stale, (past, past))
    row = doctor.launch_files_row()
    assert row.state == "warn" and "removed 1" in row.detail
    assert parts(row) == ("A launch that did not finish left its environment behind, and the "
                          "doctor removed it", None, None)
    assert not stale.exists()
    assert doctor.launch_files_row().state == "ok"
    for name in ("b1", "b2"):
        (launch_dir / name).write_text("{}")
        os.utime(launch_dir / name, (past, past))
    row = doctor.launch_files_row()
    assert "removed 2" in row.detail
    assert parts(row) == ("Launches that did not finish left their environments behind, and "
                          "the doctor removed them", None, None)


def test_the_trampoline_row_fails_without_its_script(monkeypatch):
    from moxi import paths

    def missing(name):
        raise FileNotFoundError(f"{name} is not installed in this environment")

    monkeypatch.setattr(paths, "script", missing)
    row = doctor.trampoline_row()
    assert row.state == "fail" and "moxi-slots-exec" in row.detail
    assert parts(row) == ("The program slots starts each launch with is not installed",
                          "Install slots again, which puts its programs back",
                          line("moxi", "install", "slots"))


def test_the_mismatches_row_counts():
    assert doctor.mismatches_row().detail.startswith("0 saved")
    mismatches_dir = places.mismatches_dir()
    mismatches_dir.mkdir(parents=True)
    (mismatches_dir / "one.txt").write_text("")
    assert doctor.mismatches_row().detail.startswith("1 saved")


def test_the_mismatches_row_warns_when_its_saved_screens_cannot_be_read(monkeypatch):
    def refused(path):
        raise PermissionError("denied")

    monkeypatch.setattr(os, "scandir", refused)
    row = doctor.mismatches_row()
    assert row.state == "warn" and "cannot be read: denied" in row.detail
    assert parts(row) == ("Slots cannot read the folder where it keeps screens it misread",
                          None, None)


def test_the_memory_cap_row_warns_when_the_limit_cannot_be_checked(monkeypatch):
    def refused(**kw):
        raise PaneCapError("memory.pane_max_mib is -1, below 0")

    monkeypatch.setattr(shell, "pane_cap", refused)
    row = doctor.memory_cap_row()
    assert row.state == "warn" and "below 0" in row.detail
    assert parts(row) == ("Slots could not check the memory limit of the sessions in them",
                          None, None)


def test_the_tmux_row_hands_on_the_settings_own_fix(monkeypatch):
    def unreadable():
        raise ConfigError("/c/slots.toml", None, "it is not TOML", "correct the file")

    monkeypatch.setattr(settings, "current", unreadable)
    row = doctor.tmux_row()
    assert row.state == "fail" and "cannot be read" in row.detail
    assert row.problem == "Slots' settings cannot be read"
    assert row.fix == "correct the file"
    assert (row.fix_words, row.fix_command) == (None, None)


def _registry_with(monkeypatch, *, drift=(), error=None):
    registry_ = Registry(rows={1: SlotRow(created=1.0)})
    monkeypatch.setattr("moxi_slots.registry.read", lambda: registry_)

    class Listing:
        pass

    listing = Listing()
    listing.drift = tuple(drift)

    def snapshot(reg):
        if error is not None:
            raise error
        return listing

    monkeypatch.setattr(doctor.backend, "current",
                        lambda: type("B", (), {"snapshot": staticmethod(snapshot)})())


def test_the_registry_rows_say_what_the_record_and_the_server_disagree_on(monkeypatch):
    _registry_with(monkeypatch, drift=[
        Drift(3, "no-session", "slot 3 is registered but has no session"),
        Drift(4, "no-row", "session slot-4 runs with no registry row"),
        Drift(5, "two-run-windows", "slot 5 has 2 run windows")])
    gone, stray, two = doctor.registry_rows()
    assert (gone.state, gone.detail) == ("warn", "slot 3 is registered but has no session")
    assert parts(gone) == ("Slot 3 is in the record, but its terminal is gone",
                           "Make slot 3 again, or take it out of the record with moxi slots "
                           "remove 3", line("moxi", "slots", "create", "3"))
    assert parts(stray) == ("Slot 4's terminal runs, but it is not in the record",
                            "Remove it with moxi slots remove 4 if nothing in it is needed: "
                            "that ends whatever runs in it", None)
    assert parts(two) == ("Slot 5 has more than one window for its runs", None, None)


def test_the_registry_row_fails_when_the_server_cannot_be_read(monkeypatch):
    _registry_with(monkeypatch, error=TryAgain("no answer"))
    [row] = doctor.registry_rows()
    assert (row.state, row.detail) == ("fail", "the server could not be read: no answer")
    assert parts(row) == ("Slots could not read its server, so it cannot compare the slots "
                          "with its record", None, None)


def test_the_registry_row_fails_when_the_record_cannot_be_read(monkeypatch):
    def unreadable():
        raise RegistryError("slots.json cannot be read: not JSON")

    monkeypatch.setattr("moxi_slots.registry.read", unreadable)
    [row] = doctor.registry_rows()
    assert (row.state, row.detail) == ("fail", "slots.json cannot be read: not JSON")
    assert parts(row) == ("Slots cannot read its record of the slots", None, None)


@pytest.mark.parametrize("holder", ["queue job", "it's $me"])
def test_the_holds_row_releases_the_first_hold_that_ran_out(monkeypatch, holder):
    rows = {2: SlotRow(created=1.0, hold=Hold(holder, 5.0))}
    monkeypatch.setattr("moxi_slots.registry.read", lambda: Registry(rows=rows))
    [row] = doctor.holds_rows()
    assert row.state == "warn"
    assert row.detail == f"slot 2's hold by {holder} ran out; it reads as absent"
    release = line("moxi", "slots", "release", "2", "--holder", holder)
    assert parts(row) == ("A hold on a slot has run out, so the slot is no longer held",
                          "Nothing needs doing: the next change to the slots drops it. To "
                          "drop it now, release it", release)
    rows[7] = SlotRow(created=1.0, hold=Hold("other", 6.0))
    [row] = doctor.holds_rows()
    assert parts(row) == ("Holds on some slots have run out, so those slots are no longer "
                          "held",
                          "Nothing needs doing: the next change to the slots drops them. To "
                          "drop them now, release each, starting with slot 2's", release)


@POSIX
def test_further_checks_run_after_the_fixed_rows(fake_tmux, monkeypatch):
    record("tmux", str(fake_tmux()))
    monkeypatch.setattr(units, "backend", lambda: None)
    monkeypatch.setattr(doctor, "CHECKS", [lambda: [Row("slots", "registry", "ok", "x")]])
    assert [row.name for row in doctor.rows()][-1] == "registry"


# -- health ------------------------------------------------------------------------------

@POSIX
def test_health_fails_with_no_answer(monkeypatch):
    monkeypatch.setattr(tmux, "ping", lambda timeout: None)
    row = health.check()
    assert row.state == "fail" and "no tmux server answered" in row.detail
    assert parts(row) == ("The slots server does not answer", None, None)


@POSIX
def test_health_fails_when_tmux_cannot_be_run(monkeypatch):
    def broken(timeout):
        raise TmuxError("tmux could not be run (/x/tmux: gone)")

    monkeypatch.setattr(tmux, "ping", broken)
    row = health.check()
    assert row.state == "fail" and "/x/tmux: gone" in row.detail
    assert parts(row) == ("Slots could not run tmux to ask after its server",
                          tmux_setup_words(support.LINUX),
                          line("moxi", "install", "slots"))


@POSIX
def test_health_fails_when_tmux_settings_cannot_be_read(monkeypatch):
    def unreadable():
        raise ConfigError("/c/slots.toml", None, "it is not TOML", "correct the file")

    monkeypatch.setattr(settings, "current", unreadable)
    row = health.check()
    assert row.state == "fail" and "it is not TOML" in row.detail
    assert parts(row) == ("Slots' settings cannot be read", None, None)
    assert row.fix == "correct the file"


@POSIX
def test_health_fails_when_tmux_path_is_not_recorded():
    row = health.check()
    assert row.state == "fail" and "not recorded" in row.detail
    assert parts(row) == ("Slots has no record of where tmux is",
                          tmux_setup_words(support.LINUX), line("moxi", "install", "slots"))


@POSIX
def test_health_compares_the_supervisors_pid(monkeypatch):
    monkeypatch.setattr(tmux, "ping", lambda timeout: 100)
    monkeypatch.setattr(server, "supervised", lambda: True)
    monkeypatch.setattr(server, "unit_state", lambda: UnitState(
        "slots", "server", "daemon", "systemd", "active", pid=100))
    assert health.check().state == "ok"
    monkeypatch.setattr(server, "unit_state", lambda: UnitState(
        "slots", "server", "daemon", "systemd", "active", pid=200))
    row = health.check()
    assert row.state == "fail" and "another tmux server" in row.detail
    assert parts(row) == ("Another tmux server holds the slots server's socket", None, None)


@POSIX
def test_health_without_a_supervisor_compares_the_recorded_pid(monkeypatch):
    monkeypatch.setattr(tmux, "ping", lambda timeout: 100)
    monkeypatch.setattr(server, "supervised", lambda: False)
    monkeypatch.setattr(server, "recorded_pid", lambda: 100)
    assert health.check().state == "ok"
    monkeypatch.setattr(server, "recorded_pid", lambda: None)
    row = health.check()
    assert row.state == "warn"
    assert parts(row) == ("A tmux server answers for slots, but slots cannot tell whether it "
                          "is its own", None, None)


def test_health_is_off_on_an_unsupported_os(monkeypatch):
    monkeypatch.setattr(support, "system", lambda *a: "freebsd14")
    assert health.check().state == "off"


def test_a_run_end_the_hook_failed_to_write_is_logged_and_the_doctor_warns():
    assert doctor.hooks_rows()[0].state == "ok"
    places.state_dir().mkdir(parents=True, exist_ok=True)
    places.registry().write_text("not json")
    assert runs.main([str(places.state_dir()), "2", "t-1", "0", "", "5"]) == 0
    [logged] = files.read_records(places.hooks_log())
    assert (logged["slot"], logged["run"]) == ("2", "t-1")
    assert logged["error"].startswith("RegistryError")
    [row] = doctor.hooks_rows()
    assert row.state == "warn" and "slot 2" in row.detail
    assert parts(row) == ("Slots could not record how a run ended, so it reads as crashed "
                          "after the next server start",
                          f"See each run it missed, and why, in {places.hooks_log()}", None)
    files.append_record(places.hooks_log(), {"at": time.time(), "slot": "3", "run": "t-2",
                                             "error": "TryAgain: lock"})
    [row] = doctor.hooks_rows()
    assert parts(row) == ("Slots could not record how some runs ended, so they read as "
                          "crashed after the next server start",
                          f"See each run it missed, and why, in {places.hooks_log()}", None)


def test_the_hooks_row_warns_when_its_log_cannot_be_read(monkeypatch):
    def unreadable(path):
        raise ValueError("line 1 is not JSON")

    monkeypatch.setattr(files, "read_records", unreadable)
    [row] = doctor.hooks_rows()
    assert row.state == "warn" and "line 1 is not JSON" in row.detail
    assert parts(row) == ("Slots cannot read its log of the run ends it failed to record",
                          None, None)


def test_failed_hook_writes_older_than_the_days_looked_back_are_not_reported():
    places.state_dir().mkdir(parents=True, exist_ok=True)
    old = time.time() - (doctor.HOOK_FAILURES_DAYS + 1) * 86400
    files.append_record(places.hooks_log(), {"at": old, "slot": "2", "run": "t",
                                             "error": "TryAgain: lock"})
    assert doctor.hooks_rows()[0].state == "ok"


def test_the_announcement_gives_the_short_line_and_the_servers_words():
    from moxi import modules
    from moxi_slots import module as announcement

    assert announcement.SHORT_SUMMARY == "numbered terminals to launch sessions into"
    assert announcement.ANNOUNCES == 6
    daemon = announcement.DAEMONS["server"]
    assert daemon["title"] == "Slots server"
    assert daemon["purpose"] == ("Keeps the numbered terminals that sessions are launched "
                                 "into, and every session running in them.")
    assert daemon["needed_by"] == ("Every session in a slot ends when it stops, and the slots "
                                   "stay empty until it runs again.")
    assert modules.words_schema_problem("DAEMONS['server']", "daemon", daemon, 6) is None
    # The words ride along: no unit file and no digest changes with them, and the digest
    # is the one the declaration had before they were written.
    bare = {k: v for k, v in daemon.items() if k not in ("title", "purpose", "needed_by")}
    assert units.digest(daemon) == units.digest(bare) == (
        "5b4de670b6d82a6c643c6faf9d6c431baa5dea90e8043cdf14ad78cdd9e12a73")
