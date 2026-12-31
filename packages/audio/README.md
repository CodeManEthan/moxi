# Moxi Audio

Audio lets an agent play a sound file, muted when you say and quiet in the hours you set.
It runs with the Moxi core and needs nothing else: no model, account, key or graphics
card. Its sound library, `miniaudio`, is about 1 MB to download and has ready files for
Linux, macOS and Windows.

```
moxi install audio
```

## Playing

```
$ moxi audio play done.wav
Played done.wav, 1.8 s, on Headphones.
```

`play` reads WAV, MP3, FLAC and Ogg Vorbis and plays on the system's default output. One
sound plays at a time on your account: a second one waits up to `--wait-s` seconds (30)
for its turn. An agent's sound lasts at most `play.longest_s` seconds (60); a longer file
is not played.

Whenever nothing is heard, `play` says why and exits with a code that tells it apart:

| what | exit |
|---|---|
| played | 0 |
| muted, quiet hours, or another sound still plays after the wait | 75 |
| no sound device, no such file, a file it can't read, too long, playing turned off | 1 |

So an agent never takes a sound for heard. On a computer with no sound device `play`
says "No sound device on this computer." and never "Played": audio always uses the
system's own sound (WASAPI on Windows, Core Audio on macOS, PulseAudio and then ALSA on
Linux), never the library's silent stand-in, and it leaves out PulseAudio's own stand-in
output (`auto_null`, shown as Dummy Output) as it leaves out monitors. Installing works
anywhere all the same.

## Muting

`moxi audio mute [--for-minutes N]` silences what audio plays, until you unmute or for N
minutes. Anyone may mute. Only you, at your own terminal, may unmute: an agent's
`moxi audio unmute` is refused (exit 3) and shown the command for you to run.

Your mute and an agent's are two marks, each with its own end. Sound is silent while
either holds, and an agent's mute never changes yours: an agent's
`mute --for-minutes 1` over your mute without an end leaves audio muted after the minute.
An agent's later mute keeps the later end, so it can't shorten one that holds. A sound
that plays when a mute begins stops there, and `play` says how much of it played.

## Status and devices

`moxi audio status` shows both mutes with their ends, the quiet hours and whether they
hold now, and what plays now and by whom. `moxi audio devices list` lists the outputs and
the microphones, each with its id; a monitor (what the computer plays, which PulseAudio
and PipeWire list among the inputs) is no microphone and is left out. With no sound
device it says "No sound device on this computer."

## Settings

`moxi config set audio KEY VALUE`. An agent's change that lets more sound through is
asked of you first:

| setting | first value | an agent's change is asked |
|---|---|---|
| `play.enabled` | on | to turn it on |
| `play.longest_s` | 60 | to raise it |
| `play.quiet_between` | empty | any change |

`play.quiet_between` holds quiet hours such as `22:00-08:00`, in the time zone Moxi
shows times in; an end before the beginning runs past midnight. Nothing plays in them.

## For other packages

`moxi_audio.api` gives `devices()`, `open_output(device_id=None, *, by, rate_hz=24000)`
and `status()`. A stream takes 16-bit mono sound through `write(data)`, says how much
played with `played_ms()`, drops what waits with `stop_now()`, waits for the rest with
`finish()` and lets the device go with `close()`. The errors are `AudioUnavailable`,
`NoSuchDevice`, `Muted`, `Busy(by)` and `DeviceLost` (nothing played for 2 seconds while
sound waited: the stream is over and never moves to another device). The sound library
is loaded at the first call that needs it, never at import.

Tests use `moxi_audio.testing`: `fake_devices()` gives a fake speaker that keeps what was
played, a clock the test moves and a library that can raise each error; `null_backend()`
gives the library's own silent backend, named on purpose. Inside a test run a call that
would reach the real library without either fails, so no test reaches a sound device.
