"""macOS's separate display: none in this version.

No way to start native Chrome on a display of its own, apart from the person's screen,
is proven on macOS. An X virtual framebuffer doesn't take native windows, and a Space, a
hidden app or a window moved off the screen is still on the person's screen. So an
agent's open on macOS is refused, and nothing else is tried: no virtual machine, other
account, other computer or visible window stands in for a separate display.
"""

from __future__ import annotations

from pathlib import Path

from . import display
from .places import Places
from .records import Display

PROVIDER = "macos"
REASON = ("agent open refused: no separate headed display provider is available on "
          "macOS")
FIX = ("an agent's browser can't run on macOS in this version of browsers, which has no "
       "way to keep it off the person's screen")


def status(places: Places | None = None, *, program: str | None = None) -> display.Status:
    return display.Status("", available=False, detail=REASON, fix=FIX)


def start(places: Places, generation: str, *, program: str | None = None):
    raise display.Unavailable(REASON, FIX)


def probe(record: Display) -> str:
    return REASON


def dir_in_use(gen_dir: Path) -> bool:
    return False


__all__ = [
    "FIX",
    "PROVIDER",
    "REASON",
    "dir_in_use",
    "probe",
    "start",
    "status",
]
