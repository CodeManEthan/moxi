"""This computer's id, the one a profile's `machines` grant names.

`read()` reads it from the system: on Linux `/etc/machine-id`, with
`/var/lib/dbus/machine-id` when that one is missing or empty; on macOS the platform
UUID `ioreg` gives (`IOPlatformUUID`); on Windows the `MachineGuid` value under
`HKLM\\SOFTWARE\\Microsoft\\Cryptography`, from the system's own registry view. It returns
a `MachineId`: the id in lower case, or "" with the reason it couldn't be read. An id that
is empty, can't be read or isn't of the form the system gives ("unrecognized") is no id,
and a grant can't name it.

`granted(profile, found)` says whether a profile's `machines` names this computer. The
`name` beside each id is a label for people and grants nothing. A system cloned from one
image can carry the same id as another; this is no proof of the hardware.
"""

from __future__ import annotations

import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .settings import Profile

#: The files Linux keeps its machine id in, in the order they are read.
LINUX_FILES = ("/etc/machine-id", "/var/lib/dbus/machine-id")
#: The program macOS gives its platform UUID through.
IOREG = "/usr/sbin/ioreg"
#: The registry key and value of Windows' machine id.
WINDOWS_KEY = "SOFTWARE\\Microsoft\\Cryptography"
WINDOWS_VALUE = "MachineGuid"

_LINUX_ID = re.compile(r"[0-9a-f]{32}")
_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
_IOREG_LINE = re.compile(r'"IOPlatformUUID"\s*=\s*"([^"]*)"')


@dataclass(frozen=True)
class MachineId:
    """This computer's id, lower case, or "" with `problem` saying why there is none."""

    id: str
    problem: str = ""

    @property
    def known(self) -> bool:
        return bool(self.id)


def read(*, system: str | None = None) -> MachineId:
    """This computer's id (module doc). `system` is "linux", "mac" or "windows",
    this one's by default."""
    name = system or _system()
    if name == "windows":
        return _windows()
    if name == "mac":
        return _mac()
    return _linux()


def parse(text: str, system: str) -> MachineId:
    """The id in `text` as `system` gives it, or why it is none."""
    found = text.strip().lower()
    if not found:
        return MachineId("", "the system's machine id is empty")
    pattern = _LINUX_ID if system == "linux" else _UUID
    if not pattern.fullmatch(found):
        return MachineId("", f"the system's machine id {found!r} is not one it would give")
    return MachineId(found)


def granted(profile: Profile, found: MachineId) -> bool:
    """Whether `profile`'s `machines` names this computer's id `found`."""
    return found.known and any(one.machine_id.lower() == found.id
                               for one in profile.machines)


def _system() -> str:
    if sys.platform == "win32":
        return "windows"
    return "mac" if sys.platform == "darwin" else "linux"


def _linux(files: tuple[str, ...] = LINUX_FILES) -> MachineId:
    problems = []
    for name in files:
        try:
            text = Path(name).read_text(encoding="ascii", errors="replace")
        except OSError as exc:
            problems.append(f"{name} can't be read ({exc.strerror or exc})")
            continue
        if text.strip():
            return parse(text, "linux")
        problems.append(f"{name} is empty")
    return MachineId("", "; ".join(problems))


def _mac() -> MachineId:
    try:
        done = subprocess.run([IOREG, "-rd1", "-c", "IOPlatformExpertDevice"],
                              capture_output=True, text=True, timeout=10, check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        return MachineId("", f"{IOREG} couldn't run ({exc})")
    match = _IOREG_LINE.search(done.stdout or "")
    if done.returncode != 0 or match is None:
        return MachineId("", f"{IOREG} gave no IOPlatformUUID (exit {done.returncode})")
    return parse(match.group(1), "mac")


def _windows() -> MachineId:
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, WINDOWS_KEY, 0,
                            winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
            value, _ = winreg.QueryValueEx(key, WINDOWS_VALUE)
    except OSError as exc:
        return MachineId("", f"HKLM\\{WINDOWS_KEY}\\{WINDOWS_VALUE} can't be read ({exc})")
    return parse(str(value), "windows")


__all__ = [
    "IOREG",
    "LINUX_FILES",
    "MachineId",
    "WINDOWS_KEY",
    "WINDOWS_VALUE",
    "granted",
    "parse",
    "read",
]
