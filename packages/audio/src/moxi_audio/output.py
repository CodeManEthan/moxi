"""The speaker: an output stream that plays what is written to it, one sound at a time.

`open_output` says no before anything opens while either mute holds or in quiet hours
(`Muted`), and while another sound plays (`Busy`). The open stream asks again at each
`write` and while `finish` waits, at most every `RECHECK_S`: a mute that begins midway
drops what waits and raises `Muted`, and the same stream takes sound again once the mute
is over.

A device that is gone is told by the clock, since the library's own sign for it is not
reliable: an output whose played time stands still for `LOST_AFTER_S` while sound waits
raises `DeviceLost`, and the stream is over.
"""

from __future__ import annotations

import threading
from contextlib import ExitStack

from moxi import files, times

from . import devices, state
from .api import Busy, DeviceLost, Muted

#: Bytes in one frame: 16-bit mono.
FRAME_BYTES = 2
#: Seconds an output may stand still while sound waits before it counts as gone.
LOST_AFTER_S = 2.0
#: Seconds between two looks at the mutes and the quiet hours while a stream is open.
RECHECK_S = 0.1
#: Seconds `finish` sleeps between two looks at what is left.
POLL_S = 0.02


def muted_now() -> Muted | None:
    """The `Muted` that holds now, or None: a mute first, then quiet hours."""
    now = state.clock().time()
    held = state.mutes(now)
    if held:
        return Muted(_mute_words(held, now), marks=tuple(mark.by for mark in held))
    between = state.quiet_between()
    if state.is_quiet(between, now):
        return Muted(f"Quiet hours hold ({between}): nothing plays.", quiet=True)
    return None


def _mute_words(held, now: float) -> str:
    parts = []
    for mark in held:
        who = "the person" if mark.by == "person" else "an agent"
        end = ("until unmuted" if mark.until is None
               else f"until {times.near(mark.until, now=now)}")
        parts.append(f"muted by {who} {end}")
    return "Audio is " + " and ".join(parts) + ": nothing plays."


class OutputStream:
    """An open speaker. `write` queues sound, `played_ms` says how much has played,
    `stop_now` drops what waits, `finish` waits until all of it played and `close` lets
    the device and the turn go."""

    def __init__(self, found: devices.Found, *, by: str, rate_hz: int, what: str,
                 hold: ExitStack):
        self.device = found.device()
        self.by = by
        self.rate_hz = rate_hz
        self.what = what
        self._hold = hold
        self._lock = threading.Lock()
        self._waiting = bytearray()
        self._played_frames = 0
        self._closed = False
        self._last_look = state.clock().monotonic()
        self._playback = devices.library().open_playback(found, rate_hz=rate_hz,
                                                         pull=self._pull)

    def _pull(self, frames: int) -> bytes:
        """The library's call for the next `frames` frames."""
        with self._lock:
            size = min(len(self._waiting), frames * FRAME_BYTES)
            size -= size % FRAME_BYTES
            chunk = bytes(self._waiting[:size])
            del self._waiting[:size]
            self._played_frames += size // FRAME_BYTES
        return chunk

    def _check_mute(self, *, force: bool = False) -> None:
        now = state.clock().monotonic()
        if not force and now - self._last_look < RECHECK_S:
            return
        self._last_look = now
        found = muted_now()
        if found is not None:
            self.stop_now()
            raise found

    def write(self, data: bytes) -> None:
        """Queue `data`, 16-bit mono at the stream's rate. Raises `Muted` (and drops what
        waits) while a mute or quiet hours hold."""
        self._open_or_raise()
        self._check_mute(force=True)
        with self._lock:
            self._waiting.extend(data)

    def played_ms(self) -> int:
        with self._lock:
            return self._played_frames * 1000 // self.rate_hz

    def waiting(self) -> bool:
        with self._lock:
            return len(self._waiting) >= FRAME_BYTES

    def stop_now(self) -> None:
        """Drop what waits; the stream takes new sound afterwards."""
        with self._lock:
            self._waiting.clear()

    def finish(self) -> None:
        """Wait until everything written has played. Raises `Muted` when a mute or quiet
        hours begin, and `DeviceLost` when nothing plays for `LOST_AFTER_S` while sound
        waits."""
        self._open_or_raise()
        clock = state.clock()
        played = self.played_ms()
        still_since = clock.monotonic()
        while self.waiting():
            self._check_mute()
            clock.sleep(POLL_S)
            now_played = self.played_ms()
            if now_played != played:
                played, still_since = now_played, clock.monotonic()
            elif clock.monotonic() - still_since >= LOST_AFTER_S:
                self.stop_now()
                self.close()
                raise DeviceLost(f"{self.device.name} stopped playing: is it still there?")
        self._check_mute(force=True)

    def _open_or_raise(self) -> None:
        if self._closed:
            raise ValueError("the stream is closed")

    def close(self) -> None:
        """Let the device go and give the turn to the next sound."""
        if self._closed:
            return
        self._closed = True
        try:
            self._playback.close()
        finally:
            state.clear_playing()
            self._hold.close()

    def __enter__(self) -> OutputStream:
        return self

    def __exit__(self, *exc_info) -> None:
        self.close()


def open_output(device_id: str | None = None, *, by: str, rate_hz: int = 24000,
                what: str = "sound") -> OutputStream:
    """`moxi_audio.api.open_output`."""
    found_mute = muted_now()
    if found_mute is not None:
        raise found_mute
    hold = ExitStack()
    stream = None
    try:
        try:
            hold.enter_context(state.claim())
        except (files.LockTimeout, state.TurnHeld):
            playing = state.playing()
            raise Busy(playing or state.Playing(by="unknown", what="sound", pid=0,
                                                at=0.0)) from None
        found = devices.output_for(device_id)
        stream = OutputStream(found, by=by, rate_hz=rate_hz, what=what, hold=hold)
        state.write_playing(by=by, what=what)
        return stream
    except BaseException:
        if stream is not None:
            stream.close()
        else:
            hold.close()
        raise
