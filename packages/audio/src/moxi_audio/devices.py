"""The computer's sound devices, through the sound library `miniaudio`.

Audio always names the real backends: WASAPI on Windows, Core Audio on macOS, PulseAudio
and then ALSA elsewhere (`real_backends`). Left to choose, the library falls back to a
null device that takes sound and plays it nowhere, so a sound would read as played on a
computer with no sound at all. With none of the real ones there, `AudioUnavailable`.

A monitor is what the computer plays, never a microphone. PulseAudio and PipeWire list
each one among the inputs, named after its output with `.monitor` at the end, and that
name is the device's id: `listed` leaves those out. PulseAudio with no sound card offers
the output `auto_null` in its place, a stand-in that plays nowhere: it is left out as a
monitor is, by its id (its shown name is translated), so it is no default either.

Every call reaches the library through `library()`. Inside a test run it refuses the real
library unless `moxi_audio.testing` put a fake, or the null backend named on purpose, in
its place, so a test that forgot its fake fails instead of reaching a device.
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Literal, Protocol

from moxi import paths

from .api import AudioUnavailable, Device, NoSuchDevice

#: The end of a monitor's id.
MONITOR_SUFFIX = ".monitor"
#: The ids of outputs a sound server offers when there is no sound card, which play
#: nowhere.
STAND_IN_OUTPUTS = frozenset({
    "auto_null",
})

#: Each backend's name as the library reports it, and how its device id is spelled in the
#: id's bytes: text in 8-bit units, text in 16-bit units, or a number.
_ID_SPELLING = {
    "ALSA": "bytes",
    "Core Audio": "bytes",
    "Null": "number",
    "PulseAudio": "bytes",
    "WASAPI": "wide",
}


def real_backends(platform: str | None = None) -> tuple[str, ...]:
    """The backends audio names on `platform` (default: this one), by their names in the
    library's `Backend`, in the order they are tried."""
    platform = sys.platform if platform is None else platform
    if platform == "win32":
        return ("WASAPI",)
    if platform == "darwin":
        return ("COREAUDIO",)
    return ("PULSEAUDIO", "ALSA")


@dataclass(frozen=True)
class Found:
    """A device as a library lists it: `Device`'s fields and the library's own handle
    for opening it again (None for a fake's)."""

    id: str
    name: str
    kind: Literal["input", "output"]
    is_default: bool
    handle: object = field(default=None, compare=False)

    def device(self) -> Device:
        return Device(id=self.id, name=self.name, kind=self.kind, is_default=self.is_default)


class Playback(Protocol):
    """An open output: the library pulls sound by calling the `pull` it was given."""

    def close(self) -> None: ...


#: A speaker's pull: given a number of frames, the bytes to play now (fewer, or none,
#: when less waits).
Pull = Callable[[int], bytes]


class Library(Protocol):
    """What audio asks of a sound library."""

    def found(self) -> list[Found]:
        """Every device, outputs and inputs; raises `AudioUnavailable` with no backend."""
        ...

    def open_playback(self, device: Found, *, rate_hz: int, pull: Pull) -> Playback:
        """Start playing on `device`, pulling mono 16-bit sound; raises
        `AudioUnavailable` when it can't open."""
        ...


class Miniaudio:
    """The library `miniaudio`, always with the backends `names` (default: this
    platform's real ones), loaded at first use."""

    def __init__(self, *, names: Sequence[str] | None = None, module=None):
        self.names = tuple(real_backends() if names is None else names)
        self._module = module

    def _library(self):
        if self._module is None:
            import miniaudio

            self._module = miniaudio
        return self._module

    def _backends(self) -> list:
        ma = self._library()
        return [ma.Backend[name] for name in self.names]

    def found(self) -> list[Found]:
        ma = self._library()
        try:
            context = ma.Devices(backends=self._backends())
        except ma.MiniaudioError as exc:
            raise AudioUnavailable() from exc
        spelling = _ID_SPELLING.get(context.backend, "bytes")
        ffi, lib = ma.ffi, ma.lib
        outputs, output_count = ffi.new("ma_device_info**"), ffi.new("ma_uint32*")
        inputs, input_count = ffi.new("ma_device_info**"), ffi.new("ma_uint32*")
        result = lib.ma_context_get_devices(context._context, outputs, output_count,  # noqa: SLF001 -- the binding gives the default flag only through its context
                                            inputs, input_count)
        if result != lib.MA_SUCCESS:
            raise AudioUnavailable()
        listed: list[Found] = []
        for infos, count, kind in ((outputs, output_count, "output"),
                                   (inputs, input_count, "input")):
            for index in range(count[0]):
                info = infos[0][index]
                raw = bytes(ffi.buffer(ffi.addressof(info, "id"), ffi.sizeof("ma_device_id")))
                listed.append(Found(id=_id_text(raw, spelling),
                                    name=ffi.string(info.name).decode("utf-8", "replace"),
                                    kind=kind, is_default=bool(info.isDefault), handle=raw))
        return listed

    def open_playback(self, device: Found, *, rate_hz: int, pull: Pull) -> Playback:
        ma = self._library()
        device_id = None
        if isinstance(device.handle, bytes):
            device_id = ma.ffi.new("ma_device_id*")
            ma.ffi.memmove(device_id, device.handle, len(device.handle))
        try:
            playback = ma.PlaybackDevice(output_format=ma.SampleFormat.SIGNED16, nchannels=1,
                                         sample_rate=rate_hz, buffersize_msec=20,
                                         device_id=device_id, backends=self._backends(),
                                         app_name="moxi audio")
            feed = _feed(pull)
            next(feed)
            playback.start(feed)
        except ma.MiniaudioError as exc:
            raise AudioUnavailable() from exc
        return playback


def _feed(pull: Pull):
    """The generator the library's playback sends a number of frames and takes sound
    from."""
    frames = yield b""
    while True:
        frames = yield pull(frames)


def _id_text(raw: bytes, spelling: str) -> str:
    if spelling == "number":
        return str(int.from_bytes(raw[:4], "little"))
    if spelling == "wide":
        units = raw.decode("utf-16-le", "replace")
        return units.split("\0", 1)[0]
    return raw.split(b"\0", 1)[0].decode("utf-8", "replace")


class RefusedInTests:
    """The library as a test run sees it before a fake is put in: every call fails."""

    WHY = ("a test reached the real sound library: use moxi_audio.testing.fake_devices() "
           "or moxi_audio.testing.null_backend()")

    def found(self) -> list[Found]:
        raise RuntimeError(self.WHY)

    def open_playback(self, device: Found, *, rate_hz: int, pull: Pull) -> Playback:
        raise RuntimeError(self.WHY)


_installed: list[Library] = []


def library() -> Library:
    """The library audio uses now: the one a test kit put in, else, outside a test run,
    `miniaudio` with the real backends."""
    if _installed:
        return _installed[-1]
    if paths.running_under_pytest():
        return RefusedInTests()
    return Miniaudio()


def install(replacement: Library | None) -> None:
    """Use `replacement` from now on; None goes back to the real library."""
    _installed.clear()
    if replacement is not None:
        _installed.append(replacement)


def is_monitor(found: Found) -> bool:
    return found.kind == "input" and found.id.endswith(MONITOR_SUFFIX)


def is_stand_in(found: Found) -> bool:
    """Whether `found` is an output that plays nowhere, offered when there is no card."""
    return found.kind == "output" and found.id in STAND_IN_OUTPUTS


def _kept() -> list[Found]:
    return [found for found in library().found()
            if not (is_monitor(found) or is_stand_in(found))]


def listed() -> list[Device]:
    """Every device, outputs then inputs, monitors left out of the inputs and stand-ins
    out of the outputs."""
    kept = _kept()
    return ([found.device() for found in kept if found.kind == "output"]
            + [found.device() for found in kept if found.kind == "input"])


def output_for(device_id: str | None) -> Found:
    """The output `device_id` names, else the system's default output (the first one
    when none says it is). Raises `NoSuchDevice` and `AudioUnavailable`."""
    outputs = [found for found in _kept() if found.kind == "output"]
    if device_id is not None:
        for found in outputs:
            if found.id == device_id:
                return found
        raise NoSuchDevice(f"No output has the id {device_id!r}: moxi audio devices list "
                           "names them.")
    if not outputs:
        raise AudioUnavailable()
    return next((found for found in outputs if found.is_default), outputs[0])
