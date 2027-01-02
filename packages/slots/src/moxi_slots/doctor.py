"""slots' rows in `moxi doctor`, the announcement's `DOCTOR`.

The core's doctor already reads the server's unit, runs its `HEALTH` and checks the
declared stores. These rows add what only slots knows, and write no doctor record:

    system        the platform and whether slots can run on it
    memory cap    suggests the pane limit the platform can enforce
    tmux          the recorded path the server uses: fail when unset, not absolute,
                  missing or below 3.2
    max_slots     only when the value written lies outside 1 to 999: warn, naming the
                  value written and the value used
    server mode   warn where no supervisor runs (the server starts on demand)
    linger        on systemd, warn when linger is off: the server and every slot stop at
                  the user's last logout
    options       warn when a live value of an option slots sets differs
    socket        fail when the runtime directory is not 0700 and the user's
    launch files  removes launch files older than a minute (each holds a launch's
                  environment) and warns that it did
    trampoline    fail when `moxi-slots-exec` is not installed
    mismatches    ok, with the count and the path
    registry      fail when the registry, the server or the settings needed to read the
                  server can't be read; warn once per drift row (a registered slot with
                  no session, a session with no row, a slot with two run windows)
    holds         warn on holds in the registry that have run out
    hooks         warn when the `pane-died` hook failed to write a run's end, or did not
                  start, in the last `HOOK_FAILURES_DAYS` days (`hooks.log`): those runs
                  read crashed after the next server start

Further rows come from `CHECKS`, each a function returning rows, run after these.
"""

from __future__ import annotations

import os
import stat
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass

from moxi import proc
from moxi.config import ConfigError
from moxi.doctor import Row

from . import backend, places, server, shell, support, tmux
from .errors import PaneCapError, TmuxError, TryAgain
from .settings import NotSetUp

MODULE = places.MODULE
#: Seconds after which a launch file is stale: `start` gives the trampoline 5 s.
STALE_LAUNCH = 60.0
#: The trampoline's console script.
TRAMPOLINE = "moxi-slots-exec"
#: Seconds the linger read gets.
LINGER_TIMEOUT = 3.0
#: Days back the hooks row looks for failed run-end writes.
HOOK_FAILURES_DAYS = 7


#: The command that installs slots again and runs its setup, which finds the platform's
#: multiplexer and records where it is.
INSTALL_AGAIN = ("moxi", "install", MODULE)
SETTINGS_UNREADABLE = "Slots' settings cannot be read"
TMUX_UNRECORDED = "Slots has no record of where tmux is"


def tmux_setup_words() -> str:
    """The words of a remedy that installs slots again to record tmux, `INSTALL_AGAIN`."""
    from .setup import install_hint

    return ("Install slots again, which runs its setup and records where tmux is. If tmux "
            f"is missing, install it first with {install_hint()}")


def recorded_program_failure(key: str, program: str, detail: str, problem: str,
                             *, setup_words: str, setup_wrote: bool) -> Row:
    """Give the repair for a failed executable path according to how it was recorded."""
    if setup_wrote:
        return Row(MODULE, key, "fail", detail, problem=problem,
                   fix_words=setup_words, fix_command=list(INSTALL_AGAIN))
    return Row(MODULE, key, "fail", detail, problem=problem,
               fix_words=(f"This {program} path was set by hand and setup keeps it as it is. "
                          f"Clear it, then run moxi install {MODULE} to look up {program} on "
                          f"PATH. Or set the right path with moxi config set {MODULE} {key} PATH"),
               fix_command=["moxi", "config", "unset", MODULE, key])


def _recorded_tmux_failure(detail: str, problem: str) -> Row:
    from .setup import setup_wrote

    return recorded_program_failure("tmux", "tmux", detail, problem,
                                    setup_words=tmux_setup_words(), setup_wrote=setup_wrote())


def system_row() -> Row:
    kind = support.system()
    if not support.system_ok(kind):
        return Row(MODULE, "system", "off", support.unsupported_words(kind))
    if kind == support.WINDOWS:
        from .wezterm import windows_system_row

        return windows_system_row()
    return Row(MODULE, "system", "ok", support.label(kind))


def memory_cap_row() -> Row:
    name = "memory cap"
    try:
        reserve_mib = proc.cap_policy().reserve_mib
        gate = (" With the queue's memory gate on, each session also holds the part of its "
                "limit it doesn't use, and queue jobs may wait for it." if reserve_mib > 0 else "")
        windows_job = support.system() == support.WINDOWS
        suggestion = proc.suggested_cap()
        cap = shell.pane_cap(windows_job=windows_job)
    except (ConfigError, OSError, PaneCapError, ValueError) as exc:
        return Row(MODULE, name, "warn", f"Slot memory limits could not be checked. {exc}",
                   problem="Slots could not check the memory limit of the sessions in them")
    if suggestion.max_mib is None:
        return Row(MODULE, name, "off",
                   f"No slot memory limit can be made here ({suggestion.why}).{gate}")
    suggested_words = f"For this computer: {suggestion.max_mib} MiB"
    fix_words = f"Turn it on with `moxi config set {MODULE} {shell.MAX_KEY} {suggestion.max_mib}`"
    if not windows_job:
        suggested_words += f", and {suggestion.swap_max_mib} MiB of swap"
        fix_words += f", then `moxi config set {MODULE} {shell.SWAP_KEY} {suggestion.swap_max_mib}`"
    suggested_words += f".{gate}"
    if cap is not None and cap.max_mib:
        swap_words = (f". Windows slot runs ignore the swap setting ({cap.swap_max_mib} MiB)"
                      if windows_job
                      else f" and {cap.swap_max_mib} MiB of swap")
        return Row(MODULE, name, "ok", f"Slots have a configured memory limit of {cap.max_mib} "
                   f"MiB{swap_words}. {suggested_words}")
    return Row(MODULE, name, "off", f"Slots have no memory limit. {suggested_words}",
               fix_words=fix_words)


def tmux_row() -> Row:
    from .settings import current
    from .setup import install_hint

    try:
        value = current()["tmux"]
    except ConfigError as exc:
        return Row(MODULE, "tmux", "fail", f"slots' config cannot be read: {exc}", exc.fix,
                   problem=SETTINGS_UNREADABLE)
    if not os.path.isabs(value):
        return Row(MODULE, "tmux", "fail",
                   f"tmux's path is not recorded (the setting reads {value!r})",
                   problem=TMUX_UNRECORDED,
                   fix_words=tmux_setup_words(), fix_command=list(INSTALL_AGAIN))
    if not (os.path.isfile(value) and os.access(value, os.X_OK)):
        return _recorded_tmux_failure(
            f"the recorded tmux, {value}, is not an executable file (moved or removed)",
            "The tmux that slots recorded can no longer be run")
    found = tmux.version(value)
    detail = f"{value} is {found.text}; slots needs tmux {tmux.FLOOR_TEXT} or newer"
    if not found.ran:
        return _recorded_tmux_failure(
            detail, "The tmux that slots recorded did not answer when asked its version")
    if not found.ok:
        return Row(MODULE, "tmux", "fail", detail,
                   problem=f"Slots needs tmux {tmux.FLOOR_TEXT} or newer, and the tmux it "
                           "recorded is not",
                   fix_words=(f"Install a newer tmux with {install_hint()}, then install "
                              "slots again with moxi install slots, so its setup records it"))
    return Row(MODULE, "tmux", "ok", f"{value} ({found.text})")


def server_mode_row() -> Row:
    from moxi import units

    backend = units.backend()
    if backend is not None:
        return Row(MODULE, "server mode", "ok", f"supervised by {backend}")
    if support.system() == support.WSL2:
        return Row(MODULE, "server mode", "warn",
                   "no supervisor (WSL2 without systemd): the server starts on first use "
                   "and dies with the WSL VM, ending every slot's session",
                   problem=("Without systemd, the slots server stops with WSL and ends every "
                            "session in every slot"),
                   fix_words=("Turn systemd on: put [boot] and systemd=true in "
                              "/etc/wsl.conf, then run wsl --shutdown from Windows, which "
                              "stops WSL and ends every session in every slot, then install "
                              "slots again with moxi install slots"))
    return Row(MODULE, "server mode", "warn",
               "no supervisor here: the server starts on first use, and nothing restarts "
               "it if it stops",
               problem="No supervisor runs the slots server here, so nothing restarts it if "
                       "it stops")


def linger_row() -> Row | None:
    """On systemd only; None elsewhere."""
    import getpass
    import shutil
    import subprocess

    from moxi import proc, units

    if units.backend() != "systemd":
        return None
    user = os.environ.get("USER") or getpass.getuser()
    unread = "Slots cannot tell whether its server keeps running after you log out"
    loginctl = shutil.which("loginctl")
    if loginctl is None:
        return Row(MODULE, "linger", "warn", "loginctl is not on PATH, so linger can't be read",
                   problem=unread)
    ask = ["loginctl", "show-user", user, "--property=Linger"]
    try:
        done = proc.run([loginctl, *ask[1:]], timeout_s=LINGER_TIMEOUT)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return Row(MODULE, "linger", "warn", f"loginctl could not be read: {exc}",
                   problem=unread, fix_words="Ask loginctl yourself whether linger is on",
                   fix_command=ask)
    text = (done.stdout or b"").decode("utf-8", "replace").strip()
    if done.returncode != 0 or "=" not in text:
        return Row(MODULE, "linger", "warn", f"loginctl show-user {user} gave no Linger value",
                   problem=unread, fix_words="Ask loginctl yourself whether linger is on",
                   fix_command=ask)
    value = text.split("=", 1)[1].strip()
    if value == "no":
        return Row(MODULE, "linger", "warn",
                   "linger is off: the server and every slot stop at your last logout",
                   problem=("Linger is off, so the slots server and every session in it stop "
                            "when you last log out"),
                   fix_words="Turn linger on for your account",
                   fix_command=["loginctl", "enable-linger", user])
    return Row(MODULE, "linger", "ok", f"linger is {value}")


def options_row() -> Row:
    args: list[str] = []
    for scope, name, _ in server.OPTIONS:
        if args:
            args.append(";")
        args += ["show-options", scope, "-v", name]
    try:
        result = tmux.call(*args, timeout=tmux.PING_TIMEOUT)
    except TryAgain:
        return Row(MODULE, "options", "off", "not checked: no server answers")
    except NotSetUp:
        return Row(MODULE, "options", "off", "not checked: tmux's path is not recorded")
    except TmuxError as exc:
        return Row(MODULE, "options", "warn", f"could not be read: {exc}",
                   problem="Slots could not read the tmux options it sets on its server")
    values = result.out.split("\n")
    wrong = [f"{name} is {values[i].strip() if i < len(values) else '(unread)'}, "
             f"not {want}"
             for i, (_, name, want) in enumerate(server.OPTIONS)
             if i >= len(values) or not server.holds(name, want, values[i].strip())]
    if wrong:
        one = len(wrong) == 1
        them = "it" if one else "them"
        return Row(MODULE, "options", "warn",
                   "; ".join(wrong) + ": a slot may end when it should not, or a pane "
                   "start outside its memory cap",
                   problem=("A tmux option slots sets has been changed, so a slot may end "
                            "early or a pane escape its memory cap" if one else
                            "Tmux options slots sets have been changed, so a slot may end "
                            "early or a pane escape its memory cap"),
                   fix_words=(f"Set {them} back by hand with tmux -S {places.socket()} "
                              f"set-option and the value the detail names, and take out "
                              f"what changes {them} in your tmux config. A restart of the "
                              f"slots server also sets {them} back, but it ends every "
                              "session in every slot"))
    return Row(MODULE, "options", "ok", ", ".join(f"{name} {want}"
                                                  for _, name, want in server.OPTIONS))


@dataclass(frozen=True)
class Open:
    """Why a directory is not private to this user: `detail` says how; `unreadable` when
    it can't be read, `owner` when another account owns it, else only its mode is open."""

    detail: str
    unreadable: bool = False
    owner: bool = False


def _private(path: str) -> Open | None:
    """Why directory `path` is not private to this user, or None when it is."""
    try:
        st = os.stat(path)
    except FileNotFoundError:
        return None
    except OSError as exc:
        return Open(f"{path} cannot be read: {exc}", unreadable=True)
    problems = []
    mode = stat.S_IMODE(st.st_mode)
    if mode != 0o700:
        problems.append(f"mode {mode:04o}, not 0700")
    owner = hasattr(os, "getuid") and st.st_uid != os.getuid()
    if owner:
        problems.append(f"owned by uid {st.st_uid}, not you")
    return Open(f"{path}: {', '.join(problems)}", owner=owner) if problems else None


def _open_row(name: str, state: str, what: str, found: list[tuple[str, Open]]) -> Row:
    """The failing row for directories `found` that are not private: `what` names what
    they hold, read on after "The folder that holds". One kind of fault gets its own
    sentence; mixed kinds get the sentence that holds for all of them."""
    detail = "; ".join(open_.detail for _, open_ in found)
    many = len(found) > 1
    opening = "The folders that hold" if many else "The folder that holds"
    unreadable = [path for path, open_ in found if open_.unreadable]
    owned = [path for path, open_ in found if open_.owner]
    loose = [path for path, open_ in found if not (open_.unreadable or open_.owner)]
    words = []
    if owned:
        words.append(f"Have the account that owns {', '.join(owned)} or an administrator "
                     "remove it, and slots makes it again, private to you, when it next "
                     "needs it")
    if unreadable:
        words.append(f"Find out why {', '.join(unreadable)} cannot be read: slots cannot "
                     "tell who else may reach it")
    if loose:
        words.append("Make " + ("them" if len(loose) > 1 else "it") + " private to you")
    kinds = sum(map(bool, (unreadable, owned, loose)))
    if kinds > 1:
        problem = f"Slots cannot be sure that {opening.lower()} {what} are private to you"
    elif owned:
        problem = f"{opening} {what} {'belong' if many else 'belongs'} to another account"
    elif unreadable:
        problem = f"Slots cannot read {opening.lower()} {what}"
    else:
        problem = f"{opening} {what} {'are' if many else 'is'} open to other accounts"
    command = ["chmod", "700", *loose] if loose and kinds == 1 else None
    if loose and kinds > 1:
        words[-1] += " with chmod 700 " + " ".join(loose)
    return Row(MODULE, name, state, detail, problem=problem, fix_words=". ".join(words),
               fix_command=command)


def socket_row() -> Row:
    runtime = str(places.runtime_dir())
    socket = places.socket()
    dirs = [runtime]
    if os.path.dirname(socket) != runtime:
        dirs.append(os.path.dirname(socket))
    found = [(d, p) for d in dirs if (p := _private(d)) is not None]
    if found:
        return _open_row("socket", "fail", "the slots server's socket", found)
    if not os.path.isdir(runtime):
        return Row(MODULE, "socket", "ok", f"{runtime} is made when the server first starts")
    return Row(MODULE, "socket", "ok", f"{socket}, in a private directory")


def launch_files_row() -> Row:
    launch_dir = places.launch_dir()
    removed = server.sweep_launch_files(launch_dir, older_than=STALE_LAUNCH)
    found = _private(str(launch_dir))
    if found:
        return _open_row("launch files", "fail", "each launch's environment",
                         [(str(launch_dir), found)])
    if removed:
        one = len(removed) == 1
        return Row(MODULE, "launch files", "warn",
                   f"removed {len(removed)} launch file(s) older than a minute from "
                   f"{launch_dir}; each held a launch's environment, and a start removes "
                   "its own, so one was left by a start that did not finish",
                   problem=("A launch that did not finish left its environment behind, and "
                            "the doctor removed it" if one else
                            "Launches that did not finish left their environments behind, "
                            "and the doctor removed them"))
    return Row(MODULE, "launch files", "ok", "none older than a minute")


def trampoline_row() -> Row:
    from moxi import paths

    try:
        found = paths.script(TRAMPOLINE)
    except FileNotFoundError as exc:
        return Row(MODULE, "trampoline", "fail", str(exc),
                   problem="The program slots starts each launch with is not installed",
                   fix_words="Install slots again, which puts its programs back",
                   fix_command=list(INSTALL_AGAIN))
    return Row(MODULE, "trampoline", "ok", str(found))


def mismatches_row() -> Row:
    mismatches_dir = places.mismatches_dir()
    try:
        count = sum(1 for e in os.scandir(mismatches_dir) if e.is_file(follow_symlinks=False))
    except FileNotFoundError:
        count = 0
    except OSError as exc:
        return Row(MODULE, "mismatches", "warn", f"{mismatches_dir} cannot be read: {exc}",
                   problem="Slots cannot read the folder where it keeps screens it misread")
    return Row(MODULE, "mismatches", "ok", f"{count} saved in {mismatches_dir}")


def max_slots_rows() -> list[Row]:
    """A warning when `max_slots` is written outside 1 to 999 and read as the nearest
    end; none otherwise, and none when the config can't be read (the tmux row fails)."""
    from .settings import MAX_SLOTS_KEY, max_slots

    try:
        used, written = max_slots()
    except NotSetUp:
        return []
    if written is None:
        return []
    return [Row(MODULE, MAX_SLOTS_KEY, "warn",
                f"{MAX_SLOTS_KEY} is written as {written} and read as {used}",
                problem=("The most slots there can be is set outside 1 to 999, so slots "
                         "uses the nearest end"),
                fix_words=f"Set it to {used}, the number slots uses now",
                fix_command=["moxi", "config", "set", MODULE, MAX_SLOTS_KEY, str(used)])]


def registry_rows() -> list[Row]:
    from . import registry
    from .errors import RegistryError

    path = places.registry()
    try:
        reg = registry.read()
    except RegistryError as exc:
        return [Row(MODULE, "registry", "fail", str(exc),
                    problem="Slots cannot read its record of the slots")]
    try:
        listing = backend.current().snapshot(reg)
    except NotSetUp as exc:
        return [Row(MODULE, "registry", "off", f"{len(reg.rows)} slot(s) in {path}; server "
                                               f"not checked: {exc}")]
    except ConfigError as exc:
        return [Row(MODULE, "registry", "fail", f"slots' config cannot be read: {exc}",
                    exc.fix, problem=("Slots cannot compare its record with the server "
                                      "because its settings cannot be read"))]
    except (TryAgain, TmuxError) as exc:
        return [Row(MODULE, "registry", "fail", f"the server could not be read: {exc}",
                    problem=("Slots could not read its server, so it cannot compare the "
                             "slots with its record"))]
    if not listing.drift:
        return [Row(MODULE, "registry", "ok", f"{len(reg.rows)} slot(s) in {path}, all as "
                                              "the server has them")]
    return [_drift_row(drift) for drift in listing.drift]


def _drift_row(drift) -> Row:
    """The warning for one thing the server and the registry disagree on."""
    n = str(drift.number)
    if drift.kind == "no-session":
        return Row(MODULE, "registry", "warn", drift.words,
                   problem=f"Slot {n} is in the record, but its terminal is gone",
                   fix_words=(f"Make slot {n} again, or take it out of the record with "
                              f"moxi slots remove {n}"),
                   fix_command=["moxi", "slots", "create", n])
    if drift.kind == "no-row":
        return Row(MODULE, "registry", "warn", drift.words,
                   problem=f"Slot {n}'s terminal runs, but it is not in the record",
                   fix_words=(f"Remove it with moxi slots remove {n} if nothing in it is "
                              "needed: that ends whatever runs in it"))
    return Row(MODULE, "registry", "warn", drift.words,
               problem=f"Slot {n} has more than one window for its runs")


def holds_rows() -> list[Row]:
    from . import registry
    from .errors import RegistryError

    try:
        reg = registry.read()
    except RegistryError:
        return [Row(MODULE, "holds", "off", "not checked: the registry can't be read")]
    expired = registry.expired_holds(reg)
    if not expired:
        live = sum(1 for row in reg.rows.values() if row.live_hold() is not None)
        return [Row(MODULE, "holds", "ok", f"{live} live hold(s), none run out")]
    number, first = expired[0]
    one = len(expired) == 1
    return [Row(MODULE, "holds", "warn",
                "; ".join(f"slot {n}'s hold by {hold.holder} ran out" for n, hold in
                          expired) + "; it reads as absent",
                problem=("A hold on a slot has run out, so the slot is no longer held" if one
                         else "Holds on some slots have run out, so those slots are no "
                              "longer held"),
                fix_words=("Nothing needs doing: the next change to the slots drops it. To "
                           "drop it now, release it" if one else
                           "Nothing needs doing: the next change to the slots drops them. To "
                           f"drop them now, release each, starting with slot {number}'s"),
                fix_command=["moxi", "slots", "release", str(number), "--holder",
                             first.holder])]


def hooks_rows() -> list[Row]:
    import time

    from moxi import files

    path = places.hooks_log()
    try:
        records = files.read_records(path)
    except FileNotFoundError:
        records = []
    except (OSError, ValueError) as exc:
        return [Row(MODULE, "hooks", "warn", f"{path} cannot be read: {exc}",
                    problem="Slots cannot read its log of the run ends it failed to record")]
    since = time.time() - HOOK_FAILURES_DAYS * 86400
    recent = [r for r in records if isinstance(r.get("at"), (int, float)) and r["at"] >= since]
    if not recent:
        return [Row(MODULE, "hooks", "ok",
                    f"no failed run-end writes in {HOOK_FAILURES_DAYS} days")]
    last = recent[-1]
    return [Row(MODULE, "hooks", "warn",
                f"the pane-died hook failed to write {len(recent)} run end(s) in "
                f"{HOOK_FAILURES_DAYS} days, the last for slot {last.get('slot')}: "
                f"{last.get('error')}",
                problem=("Slots could not record how a run ended, so it reads as crashed "
                         "after the next server start" if len(recent) == 1 else
                         "Slots could not record how some runs ended, so they read as "
                         "crashed after the next server start"),
                fix_words=f"See each run it missed, and why, in {path}")]


#: The checks after the fixed rows, in order; each returns rows.
CHECKS: list[Callable[[], Iterable[Row]]] = [registry_rows, holds_rows, hooks_rows]


def tmux_rows() -> Iterator[Row]:
    """slots' doctor rows on the tmux backend."""
    yield tmux_row()
    yield from max_slots_rows()
    yield server_mode_row()
    if (linger := linger_row()) is not None:
        yield linger
    yield options_row()
    yield socket_row()
    yield launch_files_row()
    yield trampoline_row()
    yield mismatches_row()
    for check in CHECKS:
        yield from check()


def rows() -> Iterator[Row]:
    """The system and pane limit rows, then the backend's rows where slots runs."""
    first = system_row()
    yield first
    if first.state == "off":
        return
    yield memory_cap_row()
    yield from backend.current().doctor_rows()


__all__ = ["STALE_LAUNCH", "TRAMPOLINE", "CHECKS", "INSTALL_AGAIN", "Open", "system_row",
           "tmux_row", "tmux_setup_words", "max_slots_rows", "server_mode_row", "linger_row",
           "options_row", "socket_row", "launch_files_row", "trampoline_row",
           "mismatches_row", "registry_rows", "holds_rows", "hooks_rows",
           "HOOK_FAILURES_DAYS", "tmux_rows", "rows"]
