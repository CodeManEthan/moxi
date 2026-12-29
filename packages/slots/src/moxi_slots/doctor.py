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
    registry      fail when the registry or the server can't be read; warn once per
                  drift row (a registered slot with no session, a session with no row,
                  a slot with two run windows)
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

from moxi import proc
from moxi.config import ConfigError
from moxi.doctor import Row

from . import backend, places, server, shell, support, tmux
from .errors import PaneCapError, TmuxError, TryAgain
from .settings import REINSTALL, NotSetUp

MODULE = places.MODULE
#: Seconds after which a launch file is stale: `start` gives the trampoline 5 s.
STALE_LAUNCH = 60.0
#: The trampoline's console script.
TRAMPOLINE = "moxi-slots-exec"
#: Seconds the linger read gets.
LINGER_TIMEOUT = 3.0
#: Days back the hooks row looks for failed run-end writes.
HOOK_FAILURES_DAYS = 7


def _row(name: str, state: str, detail: str, fix: str | None = None) -> Row:
    return Row(MODULE, name, state, detail, fix)


def system_row() -> Row:
    kind = support.system()
    if not support.system_ok(kind):
        return _row("system", "off", support.unsupported_words(kind))
    if kind == support.WINDOWS:
        from .wezterm import windows_system_row

        return windows_system_row()
    return _row("system", "ok", support.label(kind))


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
        return _row(name, "warn", f"Slot memory limits could not be checked. {exc}")
    if suggestion.max_mib is None:
        return _row(name, "off", f"No slot memory limit can be made here ({suggestion.why}).{gate}")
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
        return _row(name, "ok", f"Slots have a configured memory limit of {cap.max_mib} MiB"
                    f"{swap_words}. {suggested_words}")
    return Row(MODULE, name, "off", f"Slots have no memory limit. {suggested_words}",
               fix_words=fix_words)


def tmux_row() -> Row:
    from moxi.config import ConfigError

    from .settings import current
    from .setup import install_hint

    try:
        value = current()["tmux"]
    except ConfigError as exc:
        return _row("tmux", "fail", f"slots' config cannot be read: {exc}")
    fix = f"install tmux if it is missing ({install_hint()}), then {REINSTALL}"
    if not os.path.isabs(value):
        return _row("tmux", "fail", f"tmux's path is not recorded (the setting reads "
                                    f"{value!r})", fix)
    if not (os.path.isfile(value) and os.access(value, os.X_OK)):
        return _row("tmux", "fail", f"the recorded tmux, {value}, is not an executable "
                                    "file (moved or removed)", fix)
    found = tmux.version(value)
    if not found.ok:
        return _row("tmux", "fail", f"{value} is {found.text}; slots needs tmux "
                                    f"{tmux.FLOOR_TEXT} or newer",
                    f"install a newer tmux ({install_hint()}), then {REINSTALL}")
    return _row("tmux", "ok", f"{value} ({found.text})")


def server_mode_row() -> Row:
    from moxi import units

    backend = units.backend()
    if backend is not None:
        return _row("server mode", "ok", f"supervised by {backend}")
    if support.system() == support.WSL2:
        return _row("server mode", "warn",
                    "no supervisor (WSL2 without systemd): the server starts on first use "
                    "and dies with the WSL VM, ending every slot's session",
                    "turn systemd on: put `[boot]` and `systemd=true` in /etc/wsl.conf, "
                    "run `wsl --shutdown` from Windows, then " + REINSTALL)
    return _row("server mode", "warn",
                "no supervisor here: the server starts on first use, and nothing restarts "
                "it if it stops")


def linger_row() -> Row | None:
    """On systemd only; None elsewhere."""
    import getpass
    import shutil
    import subprocess

    from moxi import proc, units

    if units.backend() != "systemd":
        return None
    user = os.environ.get("USER") or getpass.getuser()
    loginctl = shutil.which("loginctl")
    if loginctl is None:
        return _row("linger", "warn", "loginctl is not on PATH, so linger can't be read")
    try:
        done = proc.run([loginctl, "show-user", user, "--property=Linger"],
                        timeout_s=LINGER_TIMEOUT)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return _row("linger", "warn", f"loginctl could not be read: {exc}")
    text = (done.stdout or b"").decode("utf-8", "replace").strip()
    if done.returncode != 0 or "=" not in text:
        return _row("linger", "warn", f"loginctl show-user {user} gave no Linger value")
    value = text.split("=", 1)[1].strip()
    if value == "no":
        return _row("linger", "warn",
                    "linger is off: the server and every slot stop at your last logout",
                    f"loginctl enable-linger {user}")
    return _row("linger", "ok", f"linger is {value}")


def options_row() -> Row:
    args: list[str] = []
    for scope, name, _ in server.OPTIONS:
        if args:
            args.append(";")
        args += ["show-options", scope, "-v", name]
    try:
        result = tmux.call(*args, timeout=tmux.PING_TIMEOUT)
    except TryAgain:
        return _row("options", "off", "not checked: no server answers")
    except NotSetUp:
        return _row("options", "off", "not checked: tmux's path is not recorded")
    except TmuxError as exc:
        return _row("options", "warn", f"could not be read: {exc}")
    values = result.out.split("\n")
    wrong = [f"{name} is {values[i].strip() if i < len(values) else '(unread)'}, "
             f"not {want}"
             for i, (_, name, want) in enumerate(server.OPTIONS)
             if i >= len(values) or not server.holds(name, want, values[i].strip())]
    if wrong:
        return _row("options", "warn",
                    "; ".join(wrong) + ": a slot may end when it should not, or a pane "
                    "start outside its memory cap",
                    "remove the setting from your tmux config, or set it back by hand "
                    "with tmux -S " + places.socket() + " set-option")
    return _row("options", "ok", ", ".join(f"{name} {want}"
                                            for _, name, want in server.OPTIONS))


def _private(path: str) -> str | None:
    """Why directory `path` is not private to this user, or None when it is."""
    try:
        st = os.stat(path)
    except FileNotFoundError:
        return None
    except OSError as exc:
        return f"{path} cannot be read: {exc}"
    problems = []
    mode = stat.S_IMODE(st.st_mode)
    if mode != 0o700:
        problems.append(f"mode {mode:04o}, not 0700")
    if hasattr(os, "getuid") and st.st_uid != os.getuid():
        problems.append(f"owned by uid {st.st_uid}, not you")
    return f"{path}: {', '.join(problems)}" if problems else None


def socket_row() -> Row:
    runtime = str(places.runtime_dir())
    socket = places.socket()
    dirs = [runtime]
    if os.path.dirname(socket) != runtime:
        dirs.append(os.path.dirname(socket))
    problems = [p for p in (_private(d) for d in dirs) if p]
    if problems:
        return _row("socket", "fail", "; ".join(problems),
                    "chmod 700 " + " ".join(dirs))
    if not os.path.isdir(runtime):
        return _row("socket", "ok", f"{runtime} is made when the server first starts")
    return _row("socket", "ok", f"{socket}, in a private directory")


def launch_files_row() -> Row:
    launch_dir = places.launch_dir()
    removed = server.sweep_launch_files(launch_dir, older_than=STALE_LAUNCH)
    problem = _private(str(launch_dir))
    if problem:
        return _row("launch files", "fail", problem, f"chmod 700 {launch_dir}")
    if removed:
        return _row("launch files", "warn",
                    f"removed {len(removed)} launch file(s) older than a minute from "
                    f"{launch_dir}; each held a launch's environment, and a start removes "
                    "its own, so one was left by a start that did not finish")
    return _row("launch files", "ok", "none older than a minute")


def trampoline_row() -> Row:
    from moxi import paths

    try:
        found = paths.script(TRAMPOLINE)
    except FileNotFoundError as exc:
        return _row("trampoline", "fail", str(exc), f"reinstall: {REINSTALL}")
    return _row("trampoline", "ok", str(found))


def mismatches_row() -> Row:
    mismatches_dir = places.mismatches_dir()
    try:
        count = sum(1 for e in os.scandir(mismatches_dir) if e.is_file(follow_symlinks=False))
    except FileNotFoundError:
        count = 0
    except OSError as exc:
        return _row("mismatches", "warn", f"{mismatches_dir} cannot be read: {exc}")
    return _row("mismatches", "ok", f"{count} saved in {mismatches_dir}")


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
    return [_row(MAX_SLOTS_KEY, "warn",
                 f"{MAX_SLOTS_KEY} is written as {written} and read as {used}",
                 f"moxi config set {MODULE} {MAX_SLOTS_KEY} {used}")]


def registry_rows() -> list[Row]:
    from . import registry
    from .errors import RegistryError

    path = places.registry()
    try:
        reg = registry.read()
    except RegistryError as exc:
        return [_row("registry", "fail", str(exc))]
    try:
        listing = backend.current().snapshot(reg)
    except NotSetUp as exc:
        return [_row("registry", "off", f"{len(reg.rows)} slot(s) in {path}; server not "
                                        f"checked: {exc}")]
    except (TryAgain, TmuxError) as exc:
        return [_row("registry", "fail", f"the server could not be read: {exc}")]
    if not listing.drift:
        return [_row("registry", "ok", f"{len(reg.rows)} slot(s) in {path}, all as the "
                                       "server has them")]
    return [_row("registry", "warn", drift.words, _drift_fix(drift))
            for drift in listing.drift]


def _drift_fix(drift) -> str | None:
    if drift.kind == "no-session":
        return f"moxi slots create {drift.number}, or moxi slots remove {drift.number}"
    if drift.kind == "no-row":
        return f"moxi slots remove {drift.number} (it kills the session)"
    return None


def holds_rows() -> list[Row]:
    from . import registry
    from .errors import RegistryError

    try:
        reg = registry.read()
    except RegistryError:
        return [_row("holds", "off", "not checked: the registry can't be read")]
    expired = registry.expired_holds(reg)
    if not expired:
        live = sum(1 for row in reg.rows.values() if row.live_hold() is not None)
        return [_row("holds", "ok", f"{live} live hold(s), none run out")]
    return [_row("holds", "warn",
                 "; ".join(f"slot {n}'s hold by {hold.holder} ran out" for n, hold in
                           expired) + "; it reads as absent",
                 "the next change to the registry drops it, or `moxi slots release N "
                 "--holder H`")]


def hooks_rows() -> list[Row]:
    import time

    from moxi import files

    path = places.hooks_log()
    try:
        records = files.read_records(path)
    except FileNotFoundError:
        records = []
    except (OSError, ValueError) as exc:
        return [_row("hooks", "warn", f"{path} cannot be read: {exc}")]
    since = time.time() - HOOK_FAILURES_DAYS * 86400
    recent = [r for r in records if isinstance(r.get("at"), (int, float)) and r["at"] >= since]
    if not recent:
        return [_row("hooks", "ok", f"no failed run-end writes in {HOOK_FAILURES_DAYS} days")]
    last = recent[-1]
    return [_row("hooks", "warn",
                 f"the pane-died hook failed to write {len(recent)} run end(s) in "
                 f"{HOOK_FAILURES_DAYS} days, the last for slot {last.get('slot')}: "
                 f"{last.get('error')}",
                 f"each run it missed reads crashed after the next server start; {path} "
                 "has every one")]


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


__all__ = ["STALE_LAUNCH", "TRAMPOLINE", "CHECKS", "system_row", "tmux_row",
           "max_slots_rows", "server_mode_row", "linger_row", "options_row", "socket_row",
           "launch_files_row", "trampoline_row", "mismatches_row", "registry_rows",
           "holds_rows", "hooks_rows", "HOOK_FAILURES_DAYS", "tmux_rows", "rows"]
