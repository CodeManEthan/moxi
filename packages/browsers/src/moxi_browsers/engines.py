"""The engines browsers knows, Google Chrome and Chromium, and where each lives.

`ENGINES` holds one `Engine` per engine a profile may name (`settings.ENGINES`): its
name for people, the places its binary is usually installed on each system, and the
person's own stores, the folders the engine keeps its everyday store in under the
account's home.

`binary(engine, policy, places)` is the engine's binary as an absolute path. The path
the config names (`[engines.<engine>] path`, with `~` the account's home) is used when
there is one; otherwise the first of the usual places that is a file. The binary is never
looked up on `PATH`, so a program of the same name earlier on it can't stand in for the
browser. `own_stores(places)` lists the person's own stores of every engine on this
system: Linux `~/.config/google-chrome` and `~/.config/chromium`, and the snap's and the
flatpaks' folders; macOS `~/Library/Application Support/Google/Chrome` and
`.../Chromium`; Windows the account's Local AppData `Google\\Chrome\\User Data` and
`Chromium\\User Data`.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .places import Places
    from .settings import Policy


@dataclass(frozen=True)
class Engine:
    """One engine: its name for people, its usual binaries and its own stores.

    Each path is a tuple of parts. A binary's first part is `/` (Linux and macOS), `~`
    (the account's home) or, on Windows, `ProgramFiles`, `ProgramFiles(x86)` or
    `LocalAppData`. A store's parts are under the account's home, or on Windows under its
    Local AppData."""

    name: str
    title: str
    linux: tuple[tuple[str, ...], ...]
    mac: tuple[tuple[str, ...], ...]
    windows: tuple[tuple[str, ...], ...]
    linux_stores: tuple[tuple[str, ...], ...]
    mac_stores: tuple[tuple[str, ...], ...]
    windows_stores: tuple[tuple[str, ...], ...]


ENGINES = {
    "chrome": Engine(
        name="chrome",
        title="Google Chrome",
        linux=(("/", "opt", "google", "chrome", "chrome"),
               ("/", "usr", "bin", "google-chrome-stable"),
               ("/", "usr", "bin", "google-chrome")),
        mac=(("/", "Applications", "Google Chrome.app", "Contents", "MacOS",
              "Google Chrome"),
             ("~", "Applications", "Google Chrome.app", "Contents", "MacOS",
              "Google Chrome")),
        windows=(("ProgramFiles", "Google", "Chrome", "Application", "chrome.exe"),
                 ("ProgramFiles(x86)", "Google", "Chrome", "Application", "chrome.exe"),
                 ("LocalAppData", "Google", "Chrome", "Application", "chrome.exe")),
        linux_stores=((".config", "google-chrome"),
                      (".var", "app", "com.google.Chrome", "config", "google-chrome")),
        mac_stores=(("Library", "Application Support", "Google", "Chrome"),),
        windows_stores=(("Google", "Chrome", "User Data"),),
    ),
    "chromium": Engine(
        name="chromium",
        title="Chromium",
        linux=(("/", "usr", "bin", "chromium"),
               ("/", "usr", "bin", "chromium-browser"),
               ("/", "usr", "lib", "chromium", "chromium"),
               ("/", "snap", "bin", "chromium")),
        mac=(("/", "Applications", "Chromium.app", "Contents", "MacOS", "Chromium"),
             ("~", "Applications", "Chromium.app", "Contents", "MacOS", "Chromium")),
        windows=(("LocalAppData", "Chromium", "Application", "chrome.exe"),
                 ("ProgramFiles", "Chromium", "Application", "chrome.exe")),
        linux_stores=((".config", "chromium"),
                      ("snap", "chromium", "common", "chromium"),
                      (".var", "app", "org.chromium.Chromium", "config", "chromium")),
        mac_stores=(("Library", "Application Support", "Chromium"),),
        windows_stores=(("Chromium", "User Data"),),
    ),
}
#: The variables Windows names its program folders in, and the folder each is when the
#: system names none.
PROGRAM_FILES = "ProgramFiles"
PROGRAM_FILES_X86 = "ProgramFiles(x86)"
WINDOWS_PROGRAM_FILES = {PROGRAM_FILES: "C:\\Program Files",
                         PROGRAM_FILES_X86: "C:\\Program Files (x86)"}


class EngineError(Exception):
    """The engine's binary can't be found or used. `reason` says why and `fix` what
    would let it."""

    def __init__(self, reason: str, fix: str):
        super().__init__(f"{reason}; {fix}")
        self.reason = reason
        self.fix = fix


def system() -> str:
    """This system's name in the table: linux, mac or windows."""
    if sys.platform == "win32":
        return "windows"
    return "mac" if sys.platform == "darwin" else "linux"


def binary(engine: str, policy: Policy, places: Places, *,
           system_name: str | None = None) -> Path:
    """The binary of `engine` as an absolute path: the config's, else the first usual
    one that is a file. Raises `EngineError`."""
    found = ENGINES[engine]
    named = policy.engine_path(engine)
    if named:
        path = _expand(named, places)
        if not path.is_file():
            raise EngineError(f"{found.title}'s binary {path}, which the config names, is "
                              "not a file",
                              f"fix engines.{engine}.path, or remove it to use the usual "
                              "install places")
        return path
    usual = usual_binaries(engine, places, system_name=system_name)
    for path in usual:
        if path.is_file():
            return path
    shown = ", ".join(str(path) for path in usual) or "none on this system"
    raise EngineError(f"{found.title} isn't installed in its usual places ({shown})",
                      f"install it, or set engines.{engine}.path to its binary's absolute "
                      "path")


def usual_binaries(engine: str, places: Places, *,
                   system_name: str | None = None) -> tuple[Path, ...]:
    """The places `engine`'s binary is usually installed on this system, in the order
    they are tried."""
    found = ENGINES[engine]
    name = system_name or system()
    return tuple(_place(parts, places) for parts in getattr(found, name))


def own_stores(places: Places, *, system_name: str | None = None
               ) -> tuple[tuple[str, Path], ...]:
    """The person's own stores of every engine on this system, whether they exist or
    not: `(engine, folder)` pairs in the table's order."""
    name = system_name or system()
    out = []
    for engine in ENGINES.values():
        for parts in getattr(engine, f"{name}_stores"):
            base = _local(places) if name == "windows" else places.home
            out.append((engine.name, base.joinpath(*parts)))
    return tuple(out)


def _expand(path: str, places: Places) -> Path:
    if path == "~" or path.startswith(("~/", "~" + os.sep)):
        return places.home / path[2:]
    return Path(path)


def _local(places: Places) -> Path:
    local = places.env.get("WIN_PD_OVERRIDE_LOCAL_APPDATA", "")
    return Path(local) if local else places.home / "AppData" / "Local"


def _place(parts: tuple[str, ...], places: Places) -> Path:
    first, rest = parts[0], parts[1:]
    if first == "/":
        return Path("/", *rest)
    if first == "~":
        return places.home.joinpath(*rest)
    if first == "LocalAppData":
        return _local(places).joinpath(*rest)
    named = (os.environ.get(PROGRAM_FILES) if first == PROGRAM_FILES
             else os.environ.get(PROGRAM_FILES_X86))
    return Path(named or WINDOWS_PROGRAM_FILES[first]).joinpath(*rest)


__all__ = [
    "ENGINES",
    "Engine",
    "EngineError",
    "PROGRAM_FILES",
    "PROGRAM_FILES_X86",
    "WINDOWS_PROGRAM_FILES",
    "binary",
    "own_stores",
    "system",
    "usual_binaries",
]
