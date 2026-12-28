"""The shell's health: whether a shell of this user runs, and how it is, without ever
starting one.

`probe()` is the one read, in this order, and the doctor's rows are built on it:

1. One try at `page.lock`, before `page.json` is read and whatever it says. A held lock
   means a shell of this user is running, starting or stopping: the runtime file is read
   and `GET /m/ui/api/servers` called through loopback's `call`, which proves the shell
   first; with no file, no answer or a failed proof, both are tried again for up to the
   wait. An answer is `running`, with the `/servers` data. A failed proof at the end is
   `held` (another program on the port); anything else at the end is `starting` (a shell
   that holds the lock and has not written its file yet, or removed it on the way out, is
   this user's own). A free lock means no shell runs; a runtime file then is a crash's or
   a reboot's leftover and counts as none.
2. The units' socket state: one that is `active` is `idle` (it holds the port, and the
   first browser connection starts the shell), with no connect. One that holds
   `127.0.0.1` and not `::1` (systemd's unit for `::1` failed or stopped) is `partial`:
   the shell starts there too, and refuses `localhost`. Any other installed socket is
   `socket`, not listening. A supervisor that could not be read is `unknown`, also with
   no connect, since a socket may hold the port. A socket `off` (Windows, where the
   shell binds its own) is none; there the logon task's state is read for the row, and
   the probe goes on.
3. With no socket, one connect to `127.0.0.1:<port>`, which wakes nothing: one that
   succeeds is `held`, since the lock is free; else `down`.

No pid is looked up and no clock compared. `check()` is the `HEALTH` target, the `shell`
row; the doctor builds the same row from the same probe.
"""

from __future__ import annotations

import socket
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any

from moxi.doctor import Row
from moxi_ui.loopback.api import NotOurServer, RuntimeInfo, call, read_runtime

from . import cli, config
from .session import SERVERS_PATH

__all__ = [
    "HEALTH_WAIT",
    "SHELL_BUDGET",
    "WAIT",
    "Probe",
    "check",
    "over_budget",
    "parse_size",
    "probe",
    "shell_row",
]

MODULE = "ui"
#: What the shell itself may cost, compared on its own process only: its page servers
#: are its children and have budgets of their own.
SHELL_BUDGET = MappingProxyType({"rss": "80M", "fds": 64})
#: Seconds the doctor waits for a shell that holds the lock to answer.
WAIT = 5.0
#: The same wait for `check()`: the doctor gives a `HEALTH` target 5 s in all, so its own
#: wait ends first and the row is its own rather than a time-out.
HEALTH_WAIT = 4.0
#: Seconds one `/servers` call may take.
CALL_WAIT = 2.0
#: Seconds the port's connect may take.
CONNECT_WAIT = 0.5
POLL = 0.1

_SIZE_UNITS = {"": 1, "K": 1024, "M": 1024**2, "G": 1024**3}
_INSTALL = ["moxi", "install", "ui"]


@dataclass(frozen=True)
class Probe:
    """What `probe()` found.

    `state` is one of `running`, `starting`, `held`, `idle`, `partial`, `socket`,
    `unknown`, `down` or `error` (see the module docstring). `info` is the runtime file read under a
    held lock; `servers` the `/servers` data of a running shell; `socket` and `task` the
    units' `UnitState`s (the socket, the Windows logon task) when installed; `port` the
    port the probe used; `detail` a line for a person.
    """

    state: str
    info: RuntimeInfo | None = None
    servers: Mapping[str, Any] | None = None
    socket: Any = None
    task: Any = None
    port: int | None = None
    detail: str = ""


# --- the seams tests replace ------------------------------------------------------------


def _units_status() -> list[Any] | None:
    """The ui module's units, or None when the supervisor can't be asked."""
    from moxi import units

    try:
        return list(units.status([MODULE]))
    except Exception:  # noqa: BLE001 - the probe says it could not read them
        return None


def _accepts(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=CONNECT_WAIT):
            return True
    except OSError:
        return False


_sleep = time.sleep
_clock = time.monotonic


def _platform() -> str:
    return sys.platform


# --- the probe --------------------------------------------------------------------------


def _servers(info: RuntimeInfo, timeout: float) -> Mapping[str, Any] | None:
    status, data = call(info, "GET", SERVERS_PATH, timeout=timeout)
    if status == 200 and isinstance(data, Mapping) and isinstance(data.get("shell"), Mapping):
        return data
    return None


def _held(wait: float) -> Probe:
    deadline = _clock() + wait
    while True:
        info = read_runtime(MODULE)
        # Only the last round's proof counts: a failed one followed by a round with no
        # file is this user's shell gone on its way out, not another program.
        foreign: RuntimeInfo | None = None
        if info is not None:
            left = max(deadline - _clock(), 0.5)
            try:
                data = _servers(info, min(CALL_WAIT, left))
            except NotOurServer:
                foreign = info
            except (OSError, TimeoutError, ValueError):
                pass
            else:
                if data is not None:
                    return Probe("running", info=info, servers=data, port=info.port)
        if _clock() >= deadline:
            break
        _sleep(POLL)
    if foreign is not None:
        return Probe("held", info=foreign, port=foreign.port,
                     detail=f"port {foreign.port} is held by another program")
    return Probe("starting", info=info, port=info.port if info else None,
                 detail="starting or stopping: page.lock is held and no shell answered "
                        f"within {wait:g} s")


def _task(rows: Sequence[Any]) -> Any:
    for row in rows:
        if (getattr(row, "module", None) == MODULE and getattr(row, "name", None) == cli.DAEMON
                and getattr(row, "kind", None) == "daemon"
                and getattr(row, "backend", None) == "schtasks"):
            return row
    return None


def probe(*, wait: float = WAIT) -> Probe:
    """Whether a shell of this user runs, and how it is, in the order the module
    docstring gives. Never starts a shell, and never connects to a port a socket of this
    user may hold."""
    # 1. The lock, before anything else is read.
    if cli.lock_held():
        return _held(wait)
    # 2. The units.
    rows = _units_status()
    if rows is None:
        return Probe("unknown", detail="the supervisor could not be read")
    ours = [row for row in rows if getattr(row, "module", None) == MODULE]
    # A socket may hold the port where the supervisor can't be read, so no connect then.
    # Windows has no socket: its probe goes on to the connect whatever the task read.
    unknown = [row for row in ours if row.state == "unknown"]
    if unknown and _platform() != "win32":
        return Probe("unknown", detail="the supervisor could not be read"
                     + (f": {unknown[0].detail}" if unknown[0].detail else ""))
    sock = cli.socket_row(ours)
    if sock is not None:
        if sock.state == "active":
            return Probe("idle", socket=sock, detail="idle, socket listening")
        if cli.socket_holds_v4(sock):
            return Probe("partial", socket=sock,
                         detail=f"idle, socket listening on 127.0.0.1 only ({sock.detail}); "
                                "localhost is refused, so use 127.0.0.1")
        return Probe("socket", socket=sock, detail="the shell's socket is not listening: "
                                                   + (sock.detail or sock.state))
    task = _task(ours) if _platform() == "win32" else None
    # 3. No socket: one connect, which wakes nothing.
    try:
        port = config.port()
    except Exception as exc:  # noqa: BLE001 - a bad setting is the row's detail
        return Probe("error", task=task, detail=f"the port can't be read: {exc}")
    if _accepts(port):
        return Probe("held", task=task, port=port,
                     detail=f"port {port} is held by another program")
    return Probe("down", task=task, port=port, detail="not running")


# --- the row ----------------------------------------------------------------------------


def parse_size(text: str) -> int:
    """A size in bytes: digits with an optional K, M or G, powers of 1024. Raises
    `ValueError`."""
    if not isinstance(text, str) or not text:
        raise ValueError(f"not a size: {text!r}")
    unit = text[-1] if text[-1] in "KMG" else ""
    digits = text[:-1] if unit else text
    if not digits.isdigit():
        raise ValueError(f"not a size: {text!r}")
    return int(digits) * _SIZE_UNITS[unit]


def over_budget(sample: Mapping[str, Any] | None, budget: Mapping[str, Any] | None) -> list[str]:
    """What of `sample` (`{"rss", "fds", ...}`) is over `budget` (`{"rss": <size>,
    "fds": <int>}`), one phrase each; empty when within it or when either is missing.
    CPU is reported, never compared. A Windows sample's `handles` is never compared
    either: the budget's `fds` is a POSIX fd limit, and a handle count also holds events,
    threads and registry keys."""
    if not sample or not budget:
        return []
    over = []
    try:
        limit = parse_size(budget["rss"])
    except (KeyError, ValueError):
        limit = None
    rss = sample.get("rss")
    if limit is not None and isinstance(rss, int) and rss > limit:
        over.append(f"RSS {_mb(rss)} over its {budget['rss']}")
    fds, cap = sample.get("fds"), budget.get("fds")
    if isinstance(fds, int) and isinstance(cap, int) and fds > cap:
        over.append(f"{fds} open fds over its {cap}")
    return over


def _mb(size: int) -> str:
    return f"{size / 1024**2:.0f} MB"


def _sample_text(sample: Mapping[str, Any]) -> str:
    """`sample` for a person: its RSS, its open fds or, on Windows, its open handles, and
    its CPU seconds."""
    parts = [f"RSS {_mb(sample['rss'])}"]
    if isinstance(sample.get("handles"), int):
        parts.append(f"{sample['handles']} open handles")
    elif isinstance(sample.get("fds"), int):
        parts.append(f"{sample['fds']} fds")
    parts.append(f"CPU {sample['cpu_s']:.1f} s")
    return ", ".join(parts)


def _uptime(seconds: float) -> str:
    seconds = int(seconds)
    if seconds < 120:
        return f"{seconds} s"
    if seconds < 7200:
        return f"{seconds // 60} min"
    return f"{seconds // 3600} h"


def _running_row(found: Probe) -> Row:
    own = found.servers["shell"] if found.servers else {}
    sample = own.get("sample") if isinstance(own.get("sample"), Mapping) else None
    parts = [f"running: pid {own.get('pid')}, port {own.get('port')}"]
    if isinstance(own.get("uptime_s"), (int, float)):
        parts.append(f"up {_uptime(own['uptime_s'])}")
    if sample:
        parts.append(_sample_text(sample))
    detail = ", ".join(parts)
    warns = over_budget(sample, own.get("budget") or SHELL_BUDGET)
    problem = "The browser shell is using more resources than its limit"
    localhost_refused = own.get("localhost") is False
    if localhost_refused:
        problem = ("The browser shell is over its resource limit and refuses localhost"
                   if warns else "The browser shell refuses localhost")
        warns.append("localhost is refused, since the shell does not hold [::1] on its "
                     "port; use 127.0.0.1")
    if warns:
        return Row(MODULE, "shell", "warn", f"{detail}; " + "; ".join(warns),
                   problem=problem, fix_words="Open the pages at 127.0.0.1" if localhost_refused
                   else None)
    return Row(MODULE, "shell", "ok", detail)


def _down_row(found: Probe) -> Row:
    task = found.task
    if _platform() != "win32":
        return Row(MODULE, "shell", "off", "not running")
    if task is None or task.state in ("missing", "nobackend"):
        return Row(MODULE, "shell", "warn",
                   "not running, and no logon task: the port is free whenever no shell runs",
                   problem="No Windows logon task is available to start the browser shell",
                   fix_words="Install UI again to set up the logon task", fix_command=_INSTALL)
    if task.state == "unknown":
        detail = getattr(task, "detail", "") or "no detail"
        return Row(MODULE, "shell", "warn",
                   f"not running, and the logon task's state could not be read: {detail}",
                   problem="Moxi could not read the browser shell's Windows logon task")
    if task.enabled is False:
        return Row(MODULE, "shell", "warn",
                   "not running, and the logon task is disabled: the port is free whenever "
                   "no shell runs",
                   problem="The Windows logon task that starts the browser shell is disabled",
                   fix_words="Install UI again to set up the logon task", fix_command=_INSTALL)
    if task.state == "failed":
        last = task.last if isinstance(task.last, Mapping) else {}
        code = last.get("exit")
        return Row(MODULE, "shell", "warn",
                   f"the shell last exited with {code if code is not None else 'an error'}; "
                   "the logon task restarts it within a minute while it runs, or "
                   "`moxi ui open` starts it",
                   problem="The browser shell's last run ended with an error",
                   fix_words="Start the shell and open Moxi in your browser",
                   fix_command=["moxi", "ui", "open"])
    return Row(MODULE, "shell", "off", "not running; starts at the next logon or `moxi ui open`")


def shell_row(found: Probe) -> Row:
    """The doctor's `shell` row for what `probe()` found."""
    state = found.state
    if state == "running":
        return _running_row(found)
    if state == "starting":
        return Row(MODULE, "shell", "warn", found.detail,
                   problem="The browser shell did not answer and may still be starting or stopping")
    if state == "held":
        problem = ("Moxi could not verify that its browser shell answered on the port"
                   if found.info is not None else "Another program is using the browser shell's port")
        return Row(MODULE, "shell", "fail", found.detail, problem=problem,
                   fix_words="If another program holds the port, set a free port with "
                             "moxi config set ui port N, replacing N with the port number")
    if state == "idle":
        return Row(MODULE, "shell", "off", found.detail)
    if state == "partial":
        return Row(MODULE, "shell", "warn", found.detail,
                   problem="The browser socket listens only on IPv4, so the shell refuses localhost",
                   fix_words="Install UI again to repair the socket, or use 127.0.0.1",
                   fix_command=_INSTALL)
    if state == "socket":
        return Row(MODULE, "shell", "fail", found.detail,
                   problem="The socket that starts the browser shell is not listening on IPv4",
                   fix_words="Install UI again to repair the socket", fix_command=_INSTALL)
    if state == "unknown":
        return Row(MODULE, "shell", "warn", found.detail,
                   problem="Moxi could not read the service status for the browser shell")
    if state == "error":
        return Row(MODULE, "shell", "fail", found.detail,
                   problem="Moxi could not read the browser shell's port setting",
                   fix_words="Fix the UI settings file if it cannot be read, then set a valid "
                             "port with moxi config set ui port N")
    return _down_row(found)


def check() -> Row:
    """The `HEALTH` target of the daemon `shell`: its `shell` row."""
    return shell_row(probe(wait=HEALTH_WAIT))
