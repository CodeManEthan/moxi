"""The moxi audio command: play a sound file, list the devices, mute, unmute and say how
things stand.

Muted, quiet and busy are said in the output and by exit 75, so an agent never takes a
sound for heard. With no sound device `play` exits 1 and says so; it never says
"Played" there.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable, Sequence
from pathlib import Path

from moxi import exit as codes
from moxi import times

from .module import SUMMARY

#: The rate files are played at: what `open_output` takes by default.
RATE_HZ = 24000
#: Bytes in one frame: 16-bit mono.
FRAME_BYTES = 2
#: Seconds between two tries for the turn while another sound plays.
RETRY_S = 0.2

UNMUTE = ("moxi", "audio", "unmute")


def main(argv: Sequence[str] | None = None, *, prog: str = "moxi audio",
         say: Callable[[str], None] = print) -> int:
    parser = argparse.ArgumentParser(prog=prog, description=SUMMARY)
    commands = parser.add_subparsers(dest="command", metavar="COMMAND")

    play = commands.add_parser(
        "play", help="play a sound file",
        description="Play a WAV, MP3, FLAC or Ogg Vorbis file on the default output. "
                    "Exits 75 and plays nothing while muted, in quiet hours, or when "
                    "another sound still plays after --wait-s.")
    play.add_argument("file", metavar="FILE", help="the sound file")
    play.add_argument("--wait-s", type=_seconds, default=30.0, metavar="N",
                      help="seconds to wait while another sound plays (default 30)")

    listed = commands.add_parser("devices", help="the sound devices")
    device_commands = listed.add_subparsers(dest="devices_command", metavar="COMMAND")
    device_commands.add_parser("list", help="list the outputs and the microphones")

    mute = commands.add_parser(
        "mute", help="silence what audio plays",
        description="Silence what audio plays, until unmuted or for N minutes. Anyone "
                    "may mute; an agent's mute never changes yours.")
    mute.add_argument("--for-minutes", type=_minutes, metavar="N",
                      help="end the mute after N minutes")

    commands.add_parser("unmute", help="end both mutes (from your own terminal only)")
    commands.add_parser("status", help="both mutes, the quiet hours and what plays now")

    args = parser.parse_args(argv)
    if args.command == "play":
        return play_file(Path(args.file), wait_s=args.wait_s, say=say)
    if args.command == "devices" and args.devices_command == "list":
        return list_devices(say=say)
    if args.command == "mute":
        return mute_now(for_minutes=args.for_minutes, say=say)
    if args.command == "unmute":
        return unmute_now(say=say)
    if args.command == "status":
        return show_status(say=say)
    (listed if args.command == "devices" else parser).print_help()
    return codes.OK


def _seconds(text: str) -> float:
    value = float(text)
    if not value >= 0:
        raise argparse.ArgumentTypeError("a number of seconds, 0 or more")
    return value


def _minutes(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("a whole number of minutes, 1 or more")
    return value


def _is_person() -> bool:
    from moxi import terminal

    return terminal.person()


def _decoded(path: Path) -> bytes:
    """The file as 16-bit mono at `RATE_HZ`. Raises `OSError` for a file that can't be
    opened and `ValueError` for one that holds no sound the library reads."""
    if not path.is_file():
        raise FileNotFoundError(path)
    import miniaudio

    try:
        sound = miniaudio.decode_file(str(path), output_format=miniaudio.SampleFormat.SIGNED16,
                                      nchannels=1, sample_rate=RATE_HZ)
    except miniaudio.MiniaudioError as exc:
        raise ValueError(str(exc)) from None
    return sound.samples.tobytes()


def play_file(path: Path, *, wait_s: float, say: Callable[[str], None]) -> int:
    from . import api, settings, state

    found = settings.current()
    if not found["play.enabled"]:
        say("Not played: playing is turned off (play.enabled).")
        return codes.ERROR
    try:
        sound = _decoded(path)
    except OSError:
        say(f"Not played: there is no file {path}.")
        return codes.ERROR
    except ValueError:
        say(f"Not played: {path.name} is no sound file this reads (WAV, MP3, FLAC or Ogg "
            "Vorbis).")
        return codes.ERROR
    seconds = len(sound) / FRAME_BYTES / RATE_HZ
    is_person = _is_person()
    longest_s = found["play.longest_s"]
    if not is_person and seconds > longest_s:
        say(f"Not played: {path.name} lasts {seconds:.1f} s, and an agent's sound lasts at "
            f"most {longest_s} s (play.longest_s).")
        return codes.ERROR
    by = "the person" if is_person else "an agent"
    clock = state.clock()
    deadline = clock.monotonic() + wait_s
    while True:
        try:
            stream = api.open_output(by=by, rate_hz=RATE_HZ, what=path.name)
            break
        except api.Busy as exc:
            left = deadline - clock.monotonic()
            if left <= 0:
                say(f"Not played: {exc} Waited {wait_s:g} s.")
                return codes.TEMPFAIL
            clock.sleep(min(RETRY_S, left))
        except api.Muted as exc:
            say(f"Not played: {exc}")
            return codes.TEMPFAIL
        except (api.AudioUnavailable, api.NoSuchDevice) as exc:
            say(f"Not played: {exc}")
            return codes.ERROR
    try:
        stream.write(sound)
        stream.finish()
    except api.Muted as exc:
        say(f"Stopped after {stream.played_ms() / 1000:.1f} s of {seconds:.1f} s: {exc}")
        return codes.TEMPFAIL
    except api.DeviceLost as exc:
        say(f"Stopped after {stream.played_ms() / 1000:.1f} s of {seconds:.1f} s: {exc}")
        return codes.ERROR
    finally:
        stream.close()
    say(f"Played {path.name}, {seconds:.1f} s, on {stream.device.name}.")
    return codes.OK


def list_devices(*, say: Callable[[str], None]) -> int:
    from . import api

    try:
        listed = api.devices()
    except api.AudioUnavailable as exc:
        say(str(exc))
        return codes.OK
    for kind, title in (("output", "Outputs"), ("input", "Microphones")):
        say(f"{title}:")
        rows = [device for device in listed if device.kind == kind]
        if not rows:
            say("  none")
        for device in rows:
            mark = " (default)" if device.is_default else ""
            say(f"  {device.name}{mark}  [{device.id}]")
    return codes.OK


def _until(until: float | None) -> str:
    return "until unmuted" if until is None else f"until {times.near(until)}"


def mute_now(*, for_minutes: int | None, say: Callable[[str], None]) -> int:
    from . import state

    by = "person" if _is_person() else "agent"
    mark = state.mute(by=by, for_minutes=for_minutes)
    who = "you" if by == "person" else "an agent"
    say(f"Muted by {who}, {_until(mark.until)}. Audio plays nothing meanwhile.")
    return codes.OK


def unmute_now(*, say: Callable[[str], None]) -> int:
    from moxi import terminal

    from . import state

    if not _is_person():
        say("Not unmuted: only the person at the computer can unmute. In their own "
            f"terminal: {terminal.pasted_line(UNMUTE)}")
        return codes.REFUSED
    held = state.unmute()
    say("Unmuted." if held else "Nothing was muted.")
    return codes.OK


def show_status(*, say: Callable[[str], None]) -> int:
    from . import api

    found = api.status()
    for title, mark in (("The person's mute", found.person_mute), ("An agent's mute", found.agent_mute)):
        say(f"{title}: {'none' if mark is None else _until(mark.until)}")
    if not found.quiet_between:
        say("Quiet hours: none")
    else:
        now = "hold now" if found.quiet else "don't hold now"
        say(f"Quiet hours: {found.quiet_between}, {now}")
    playing = found.playing
    if playing is None:
        say("Plays now: nothing")
    else:
        say(f"Plays now: {playing.what}, by {playing.by}, since {times.near(playing.at)}")
    return codes.OK
