"""The separate display an agent's browser runs on: headed, never on the person's screen.

An agent's browser is never headless and never opens a window on the person's own
screen. It runs headed on a display of its own, which a provider of this system makes
for one open and ends with it:

- Linux: `display_linux`, an X virtual framebuffer (Xvfb) of the open's own, which only
  a client holding its private key may use. The program is found at an absolute path
  given in code or at one of the system's usual places, never on the PATH.
- Windows: `display_windows`, a desktop of the open's own in this session's window
  station, which is never made the input desktop.
- macOS: `display_mac`, none. An agent's open there is refused, saying so.

`start(places, generation)` makes the display for open `generation` and returns a
`Running`, or raises `Unavailable`, which says what is missing and what would let it;
nothing is left behind by a start that fails. It never falls back to headless, to a
minimized or moved window, or to the person's screen. A `Running` gives:

- `display`, the `records.Display` an open record keeps: the provider, the process that
  serves the display (none for a Windows desktop, which has none) and its resources;
- `env`, the variables a child needs to reach it, and `child_env(base)`, `base` with every
  display variable of whoever ran the command removed (`AMBIENT_ENV`) and `env` put in;
- `start_child(argv, env=...)`, which starts a child on the display, tied to this process:
  it ends when this process ends, by any death, as the display does (`moxi.proc.tie`'s
  watchdog on Linux, a kill-on-close job on Windows);
- `healthy()`, "" while the display runs and stays separate, else why not;
- `capture(child)`, a `Frame` of what the display shows (on Windows, of the child's own
  windows), so a caller can see that its browser renders;
- `close()`, which ends the display and removes its private files.

`status(places)` says, without starting anything, whether this system's provider can
make a display and why not. `probe(display)` says whether a recorded display still runs.
`clean(places, display)` is the cleaner a recovery hands a recorded display to: it ends
the display's recorded process when it still runs, by its `moxi.proc.ProcId` and never by
its name, and removes the display's private files under browsers' state folder.
`abandoned(places, keep)` names the display folders no open record keeps, and
`remove_abandoned(places, keep)` removes those whose display has ended.
"""

from __future__ import annotations

import shutil
import sys
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from moxi import proc

from .places import Places
from .records import Display

#: The folder under browsers' state folder that holds one private folder per display.
DISPLAYS_DIR = "displays"
#: The longest wait for a display to be ready, in seconds.
READY_S = 10.0
#: The display variables of whoever ran a command, which a child on a separate display
#: never inherits.
AMBIENT_ENV = ("DISPLAY", "WAYLAND_DISPLAY", "WAYLAND_SOCKET", "XAUTHORITY")


class Unavailable(Exception):
    """No separate display can be made. `reason` says why and `fix` what would let one;
    the message is the two on one line."""

    def __init__(self, reason: str, fix: str):
        super().__init__(f"{reason}; {fix}")
        self.reason = reason
        self.fix = fix


@dataclass(frozen=True)
class Status:
    """Whether a system's provider can make a display, found without starting one."""

    #: The provider's name, as a `records.Display` keeps it ("" for none).
    provider: str
    available: bool
    #: What it uses when available, else why it can't.
    detail: str
    #: What would make it available ("" when it is).
    fix: str = ""


@dataclass(frozen=True)
class Frame:
    """What a display showed at one moment: its size and how many colours a sample of
    its pixels holds; a display that renders nothing shows one colour."""

    width: int
    height: int
    colours: int

    @property
    def blank(self) -> bool:
        return self.colours <= 1


class Child:
    """A process started on a display and tied to this process's life."""

    def __init__(self, pid: int, proc_id: proc.ProcId | None, lifeline, popen=None):
        self.pid = pid
        self.proc = proc_id
        self.lifeline = lifeline
        self.popen = popen

    def alive(self) -> bool:
        return self.proc is not None and proc.alive(self.proc)

    def end(self, grace_s: float | None = None) -> None:
        """End the child and every process it started, then let go of its lifeline."""
        if self.proc is not None:
            proc.end_tree(self.proc, grace_s=grace_s)
        if self.popen is not None:
            self.popen.poll()
        self.lifeline.close()


class Running(Protocol):
    display: Display
    env: Mapping[str, str]

    def child_env(self, base: Mapping[str, str]) -> dict[str, str]: ...

    def start_child(self, argv: Sequence[str], *, env: Mapping[str, str],
                    cwd: str | None = None) -> Child: ...

    def healthy(self) -> str: ...

    def capture(self, child: Child | None = None) -> Frame: ...

    def close(self) -> None: ...


def child_env(base: Mapping[str, str], env: Mapping[str, str]) -> dict[str, str]:
    """`base` without any `AMBIENT_ENV` variable, with `env` put in."""
    out = {key: value for key, value in base.items() if key not in AMBIENT_ENV}
    out.update(env)
    return out


def system_module(system: str | None = None):
    """The provider module of `system` (`sys.platform` without one)."""
    system = sys.platform if system is None else system
    if system == "win32":
        from . import display_windows as module
    elif system == "darwin":
        from . import display_mac as module
    else:
        from . import display_linux as module
    return module


def status(places: Places | None = None, *, system: str | None = None,
           program: str | None = None) -> Status:
    """Whether `system`'s provider (this one's without it) can make a display; starts
    nothing. `program` is an absolute path to use in place of the usual places."""
    return system_module(system).status(places, program=program)


def start(places: Places, generation: str, *, program: str | None = None) -> Running:
    """A display of open `generation`'s own, ready to use. Raises `Unavailable`."""
    return system_module().start(places, generation, program=program)


def probe(display: Display) -> str:
    """"" while the recorded `display` still runs and stays separate, else why not."""
    return _module_of(display).probe(display)


def generation_dir(places: Places, generation: str) -> Path:
    """The private folder of open `generation`'s display. Raises `ValueError` for a
    generation that is no plain name."""
    if not generation or not generation.isalnum():
        raise ValueError(f"a display's generation is a plain name, not {generation!r}")
    return places.state_dir / DISPLAYS_DIR / generation


def clean(places: Places, display: Display) -> list[str]:
    """End the recorded `display`'s process when it still runs, by its identity, and
    remove its private folder; returns what it ended and removed."""
    done = []
    if display.proc is not None and proc.alive(display.proc):
        proc.end_tree(display.proc)
        done.append(str(display.proc.pid))
    generation = display.resources.get("generation", "")
    if generation:
        found = generation_dir(places, generation)
        if found.is_dir():
            shutil.rmtree(found, ignore_errors=True)
            done.append(str(found))
    return done


def abandoned(places: Places, keep: Iterable[str]) -> list[Path]:
    """The display folders under browsers' state folder that no generation in `keep`
    names, in name order."""
    root = places.state_dir / DISPLAYS_DIR
    if not root.is_dir():
        return []
    kept = set(keep)
    return sorted(path for path in root.iterdir()
                  if path.is_dir() and path.name not in kept)


def remove_abandoned(places: Places, keep: Iterable[str]) -> list[Path]:
    """Remove each folder `abandoned` names whose display process has ended; returns
    the folders removed."""
    gone = []
    for path in abandoned(places, keep):
        if system_module().dir_in_use(path):
            continue
        shutil.rmtree(path, ignore_errors=True)
        gone.append(path)
    return gone


def _module_of(display: Display):
    for system in ("linux", "win32", "darwin"):
        module = system_module(system)
        if module.PROVIDER == display.provider:
            return module
    raise ValueError(f"no display provider is named {display.provider!r}")


__all__ = [
    "AMBIENT_ENV",
    "DISPLAYS_DIR",
    "READY_S",
    "Child",
    "Frame",
    "Running",
    "Status",
    "Unavailable",
    "abandoned",
    "child_env",
    "clean",
    "generation_dir",
    "probe",
    "remove_abandoned",
    "start",
    "status",
    "system_module",
]
