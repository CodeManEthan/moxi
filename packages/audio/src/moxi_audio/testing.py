"""Audio with no device, for this package's tests and other packages' own.

`fake_devices()` puts a fake sound library and a clock the test moves in place of the
real ones for the length of a `with` block: a fake speaker keeps what was played, and the
kit can make the library raise. `null_backend()` puts in the library's own null backend
instead, named on purpose: it takes sound and plays it nowhere. Outside either, a test
that reaches the sound library fails (`moxi_audio.devices.library`), so no test reaches a
real device.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field

from . import devices, state
from .api import AudioUnavailable

#: The fake's devices: two outputs, a microphone and the monitor of the default output,
#: which `moxi_audio.api.devices` leaves out.
FAKE_DEVICES = (
    devices.Found(id="fake-speakers", name="Fake Speakers", kind="output", is_default=True),
    devices.Found(id="fake-headphones", name="Fake Headphones", kind="output",
                  is_default=False),
    devices.Found(id="fake-microphone", name="Fake Microphone", kind="input",
                  is_default=True),
    devices.Found(id="fake-speakers.monitor", name="Monitor of Fake Speakers", kind="input",
                  is_default=False),
)


class FakePlayback:
    """One open output of the fake library."""

    def __init__(self, speaker: FakeSpeaker, device: devices.Found, rate_hz: int, pull):
        self.speaker = speaker
        self.device = device
        self.rate_hz = rate_hz
        self.pull = pull
        self.is_open = True
        self._owed = 0.0

    def play_for(self, seconds: float) -> None:
        if not self.is_open or self.speaker.is_lost:
            return
        self._owed += seconds * self.rate_hz
        frames = int(self._owed)
        self._owed -= frames
        if frames:
            chunk = self.pull(frames)
            self.speaker.played.extend(chunk)
            self.speaker.played_on.append(self.device.id)

    def close(self) -> None:
        self.is_open = False


@dataclass
class FakeSpeaker:
    """What the fake outputs played, as 16-bit mono bytes, and on which device ids;
    `lose()` makes the open outputs stop taking sound, as a device pulled out does."""

    played: bytearray = field(default_factory=bytearray)
    played_on: list[str] = field(default_factory=list)
    opened: list[FakePlayback] = field(default_factory=list)
    is_lost: bool = False

    def lose(self) -> None:
        self.is_lost = True

    def open_now(self) -> list[FakePlayback]:
        return [playback for playback in self.opened if playback.is_open]


class FakeClock:
    """A clock that moves only when the test moves it, or when audio sleeps on it. While
    it moves, the fake speaker plays what waits, in steps of at most 10 ms."""

    STEP_S = 0.01

    def __init__(self, speaker: FakeSpeaker, *, start: float | None = None):
        self.speaker = speaker
        self.wall = time.time() if start is None else start
        self.steady = 1000.0
        self._due: list[tuple[float, Callable[[], object]]] = []

    def time(self) -> float:
        return self.wall

    def monotonic(self) -> float:
        return self.steady

    def sleep(self, seconds: float) -> None:
        self.move(seconds)

    def call_after(self, seconds: float, fn: Callable[[], object]) -> None:
        """Call `fn` once `seconds` more have passed on this clock."""
        self._due.append((self.steady + seconds, fn))

    def move(self, seconds: float) -> None:
        """Let `seconds` pass."""
        left = max(0.0, seconds)
        while left > 0:
            step = min(self.STEP_S, left)
            self.wall += step
            self.steady += step
            for playback in self.speaker.open_now():
                playback.play_for(step)
            due = [entry for entry in self._due if entry[0] <= self.steady]
            self._due = [entry for entry in self._due if entry[0] > self.steady]
            for _, fn in due:
                fn()
            left -= step


class FakeLibrary:
    """A sound library with the devices `listed` and no backend behind it. Set
    `unavailable` for a computer with no sound device, and `fail_open` to an error for the
    next open to raise."""

    def __init__(self, speaker: FakeSpeaker, listed=FAKE_DEVICES):
        self.speaker = speaker
        self.listed = list(listed)
        self.unavailable = False
        self.fail_open: Exception | None = None

    def found(self) -> list[devices.Found]:
        if self.unavailable:
            raise AudioUnavailable()
        return list(self.listed)

    def open_playback(self, device: devices.Found, *, rate_hz: int, pull) -> FakePlayback:
        if self.unavailable:
            raise AudioUnavailable()
        if self.fail_open is not None:
            failure, self.fail_open = self.fail_open, None
            raise failure
        playback = FakePlayback(self.speaker, device, rate_hz, pull)
        self.speaker.opened.append(playback)
        return playback


@dataclass
class FakeDevices:
    """The kit `fake_devices` gives: the library, its speaker and the clock."""

    library: FakeLibrary
    speaker: FakeSpeaker
    clock: FakeClock


@contextmanager
def fake_devices(*, listed=FAKE_DEVICES, start: float | None = None) -> Iterator[FakeDevices]:
    """Audio on fake devices (`listed`, default `FAKE_DEVICES`) and a fake clock that
    starts at the wall time `start` (default: now), for the length of the block."""
    speaker = FakeSpeaker()
    kit = FakeDevices(library=FakeLibrary(speaker, listed), speaker=speaker,
                      clock=FakeClock(speaker, start=start))
    devices.install(kit.library)
    state.use_clock(kit.clock)
    try:
        yield kit
    finally:
        for playback in speaker.open_now():
            playback.close()
        devices.install(None)
        state.use_clock(None)


@contextmanager
def null_backend() -> Iterator[devices.Miniaudio]:
    """Audio on the sound library's own null backend, named on purpose, and the
    computer's clock, for the length of the block."""
    library = devices.Miniaudio(names=("NULL",))
    devices.install(library)
    try:
        yield library
    finally:
        devices.install(None)
