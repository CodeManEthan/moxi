"""What other packages take from Audio: the devices, a speaker to play through, and what
plays now.

Sound is 16-bit signed, mono. The sound library is loaded at the first call that needs
it, never at import, so a package that imports this module loads no library.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from .output import OutputStream
    from .state import Playing, Status

__all__ = [
    # keep-sorted start
    "AudioUnavailable",
    "Busy",
    "Device",
    "DeviceLost",
    "Muted",
    "NoSuchDevice",
    "devices",
    "open_output",
    "status",
    # keep-sorted end
]

#: The words for a computer with no sound device that audio can use.
NO_DEVICE = "No sound device on this computer."


@dataclass(frozen=True)
class Device:
    """A sound device: its id (the system's own name for it, which opens it again), the
    name a person reads, whether it is an `input` or an `output`, and whether the system
    picks it when nobody names one."""

    id: str
    name: str
    kind: Literal["input", "output"]
    is_default: bool


class AudioError(Exception):
    """Audio's errors; `str()` is the line to show a person."""


class AudioUnavailable(AudioError):
    """No real sound backend works here, or it has no device of the kind asked for."""

    def __init__(self, why: str = NO_DEVICE):
        super().__init__(why)


class NoSuchDevice(AudioError):
    """The device asked for by its id is not there, or is not of that kind."""


class DeviceLost(AudioError):
    """An open device stopped taking sound: nothing played for 2 seconds while sound
    waited. The stream is over; it never moves to another device."""


class Muted(AudioError):
    """Nothing plays: someone muted audio, or quiet hours hold. What was written is
    dropped. `marks` names who muted (`person`, `agent`), and `quiet` is true in quiet
    hours."""

    def __init__(self, why: str, *, marks: tuple[str, ...] = (), quiet: bool = False):
        super().__init__(why)
        self.marks = marks
        self.quiet = quiet


class Busy(AudioError):
    """Another sound plays now; `by` names who plays it and `playing` what."""

    def __init__(self, playing: Playing):
        super().__init__(f"Another sound plays now, by {playing.by}: {playing.what}.")
        self.by = playing.by
        self.playing = playing


def devices() -> list[Device]:
    """Every sound device of this computer through its real backend: the outputs, then
    the inputs, a monitor of an output left out of the inputs. Raises `AudioUnavailable`
    when no real backend works."""
    from . import devices as found

    return found.listed()


def open_output(device_id: str | None = None, *, by: str, rate_hz: int = 24000,
                what: str = "sound") -> OutputStream:
    """A speaker to `write` sound to: the device `device_id` names, else the system's
    default output. Only one sound plays at a time on this account.

    `by` names the caller, in its own word; `what` says what it plays, for `status`.
    Raises `Muted` while either mute holds or in quiet hours, `Busy` while another sound
    plays, `NoSuchDevice` for an id that names no output, and `AudioUnavailable` when no
    real backend works."""
    from . import output

    return output.open_output(device_id, by=by, rate_hz=rate_hz, what=what)


def status() -> Status:
    """Both mutes, each with its end, whether quiet hours hold now, and what plays now."""
    from . import state

    return state.status()
