"""The desktop's names, read fresh from the user manager for a launch into a slot.

slots' server is a service that starts before the desktop does, so its environment, which
a slot's session takes, holds none of the names by which a program finds the desktop it
runs beside. A browser started there takes the machine for one without a desktop and
can't open the desktop's key store. A launch into a slot therefore asks the user manager
for them as it is at that moment (`read`) and puts them into its child's base (`apply`),
for a first launch and for each replay (a relaunch, a resume, a fork).

`read` runs `systemctl --user show-environment`, read only, through `moxi.proc.run` with
its own short limit (`TIMEOUT_S`), on Linux only. No systemd, a failed call, a late one or
an answer it can't read gives None, and the launch goes on as it would without it.

The core reads the user manager the same way, in its private units modules, which no
other package may import; a public call of the core is to replace `read` and
`shown_env`.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass

#: The names a program reads to find the desktop it runs beside and the desktop's key
#: store: the desktop's own names (Chromium chooses between KWallet, the Secret Service
#: and no key store by `XDG_CURRENT_DESKTOP`, `DESKTOP_SESSION`, `KDE_SESSION_VERSION`,
#: `KDE_FULL_SESSION` and `GNOME_DESKTOP_SESSION_ID`), and the user's session bus, over
#: which the key store is reached.
NAMES = ("XDG_CURRENT_DESKTOP", "XDG_SESSION_DESKTOP", "DESKTOP_SESSION",
         "KDE_FULL_SESSION", "KDE_SESSION_VERSION", "GNOME_DESKTOP_SESSION_ID",
         "DBUS_SESSION_BUS_ADDRESS")
#: Of `NAMES`, the ones that name a desktop: an answer holding one shows a desktop.
DESKTOP_NAMES = tuple(name for name in NAMES if name != "DBUS_SESSION_BUS_ADDRESS")
#: The names of the person's screen. They show that a desktop runs, and never come into
#: a launch from here: with them git and ssh could open password windows on the
#: person's screen from a session no one watches.
DISPLAY_NAMES = ("DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY")

#: Seconds the user manager may take to answer. It answers from memory in a few
#: milliseconds; a manager that takes longer is stuck, and the launch doesn't wait on it.
TIMEOUT_S = 2.0
#: The command, read only.
ARGV = ("systemctl", "--user", "show-environment")

#: The warning of a slot launch whose desktop's names are missing.
MISSING = ("the user manager shows a desktop's screen but none of the desktop's names "
           "(XDG_CURRENT_DESKTOP, DESKTOP_SESSION and the like), and this launch holds "
           "none either: a program started in the slot may not find the desktop's key "
           "store")

#: A runner: `runner(argv, timeout_s=...)` returns an object with `returncode` and
#: `stdout` (text), or None when there is no `systemctl`; it may raise `OSError` or
#: `subprocess.TimeoutExpired`.
Runner = Callable[..., object]

#: The runner `read` uses when it is given none; None is `default_runner()`'s. Tests put
#: a stand-in here.
RUNNER: Runner | None = None


class RealCallRefused(RuntimeError):
    """A real call to the user manager in a test run."""


@dataclass(frozen=True)
class Answer:
    """What the user manager holds of `NAMES` and `DISPLAY_NAMES`, by name."""

    values: Mapping[str, str]

    @property
    def names_desktop(self) -> bool:
        """Whether the answer names a desktop (one of `DESKTOP_NAMES`, not empty)."""
        return any(self.values.get(name) for name in DESKTOP_NAMES)

    @property
    def shows_screen(self) -> bool:
        """Whether the answer holds a screen (`DISPLAY` or `WAYLAND_DISPLAY`)."""
        return any(self.values.get(name) for name in ("DISPLAY", "WAYLAND_DISPLAY"))


def default_runner() -> Runner:
    """The runner that asks the real user manager, through `moxi.proc.run` (its own
    process group, stdin closed, ended at its limit). Refuses in a test run
    (`moxi.paths.running_under_pytest`, or pytest imported in this process), as the
    core's own supervisor calls do; `read` then has no answer, so a launch in a test of
    any package goes on as on a machine without systemd."""
    from moxi import paths

    if paths.running_under_pytest() is not None or "pytest" in sys.modules:
        raise RealCallRefused("a real call to the user manager in a test run; put a "
                              "stand-in in desktop_names.RUNNER")

    def run(argv, *, timeout_s: float):
        from moxi import proc

        if shutil.which(argv[0]) is None:
            return None
        env = {**os.environ, "SYSTEMD_COLORS": "0", "NO_COLOR": "1"}
        done = proc.run(list(argv), timeout_s=timeout_s, env=env)
        out = done.stdout
        if isinstance(out, bytes):
            out = out.decode("utf-8", errors="replace")
        return subprocess.CompletedProcess(done.args, done.returncode, out or "", "")
    return run


def _platform() -> str:
    return sys.platform


def read(*, runner: Runner | None = None, platform: str | None = None) -> Answer | None:
    """The user manager's answer, or None when there is none to go by: not Linux
    (`platform`, else this one's), no `systemctl`, a call that fails, ends late or
    answers what `shown_env` can't read, or a test run with no stand-in, where
    `default_runner` refuses the real call. Makes no call off Linux."""
    if not (platform or _platform()).startswith("linux"):
        return None
    try:
        run = runner or RUNNER or default_runner()
    except RealCallRefused:
        return None
    try:
        done = run(ARGV, timeout_s=TIMEOUT_S)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if done is None or getattr(done, "returncode", 1) != 0:
        return None
    stdout = getattr(done, "stdout", None)
    if not isinstance(stdout, str):
        return None
    try:
        return Answer(shown_env(stdout, (*NAMES, *DISPLAY_NAMES)))
    except ValueError:
        return None


def apply(env: Mapping[str, str], answer: Answer | None) -> tuple[dict[str, str], str | None]:
    """`env` with the desktop's names of `answer` put in, and the warning line, if any.

    Each of `NAMES` the answer holds wins over `env`'s. Where the answer names a desktop,
    each of `NAMES` it doesn't hold is taken out of `env`, so a name of a desktop that no
    longer runs doesn't stand beside the one that does; where it names none, nothing is
    taken out. `DISPLAY_NAMES` never come in. With no answer `env` is as given. The
    warning (`MISSING`) is given only where the answer shows a screen, names no desktop,
    and `env` names none either."""
    out = dict(env)
    if answer is None:
        return out, None
    if answer.names_desktop:
        for name in NAMES:
            out.pop(name, None)
    out.update({name: answer.values[name] for name in NAMES if name in answer.values})
    missing = (answer.shows_screen and not answer.names_desktop
               and not any(out.get(name) for name in DESKTOP_NAMES))
    return out, MISSING if missing else None


def shown_env(text: str, names: tuple[str, ...]) -> dict[str, str]:
    """The last value of each of `names` in `show-environment`'s output `text`, a value
    systemd quotes (`$'...'`) unquoted. Raises `ValueError` on a line that is not
    `NAME=value`, or a quoted value of one of `names` that can't be read."""
    out: dict[str, str] = {}
    for line in text.splitlines():
        if not line:
            continue
        name, sep, value = line.partition("=")
        if not sep or not name:
            raise ValueError("a line that is not NAME=value")
        if name in names:
            out[name] = _unquoted(value)
    return out


_SIMPLE = {"\\": "\\", "'": "'", '"': '"', "n": "\n", "t": "\t", "r": "\r",
           "a": "\a", "b": "\b", "f": "\f", "v": "\v", "e": "\x1b"}


def _unquoted(value: str) -> str:
    """A value as `show-environment` writes it, unquoted: plain, or `$'...'` with C-style
    escapes."""
    if not value.startswith("$'"):
        return value
    if len(value) < 3 or not value.endswith("'"):
        raise ValueError("a dollar-single-quoted value has no closing quote")
    source = value[2:-1]
    out: list[str] = []
    place = 0
    while place < len(source):
        ch = source[place]
        if ch == "'":
            raise ValueError("an unescaped quote in a dollar-single-quoted value")
        if ch != "\\":
            out.append(ch)
            place += 1
            continue
        place += 1
        if place >= len(source):
            raise ValueError("a trailing backslash in a dollar-single-quoted value")
        escaped = source[place]
        if escaped in _SIMPLE:
            out.append(_SIMPLE[escaped])
            place += 1
            continue
        if escaped == "x":
            found = re.match(r"[0-9A-Fa-f]{1,2}", source[place + 1:])
            if found:
                out.append(chr(int(found.group(), 16)))
                place += 1 + len(found.group())
                continue
        if escaped in "01234567":
            found = re.match(r"[0-7]{1,3}", source[place:])
            out.append(chr(int(found.group(), 8)))
            place += len(found.group())
            continue
        raise ValueError(f"unknown escape \\{escaped} in a dollar-single-quoted value")
    return "".join(out)


__all__ = ["ARGV", "DESKTOP_NAMES", "DISPLAY_NAMES", "MISSING", "NAMES", "RUNNER",
           "TIMEOUT_S", "Answer", "RealCallRefused", "Runner", "apply", "default_runner",
           "read", "shown_env"]
