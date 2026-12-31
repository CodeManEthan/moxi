# Changelog

## Unreleased

- Added the Audio module and the `moxi audio` command.
- `moxi audio play FILE` plays a WAV, MP3, FLAC or Ogg Vorbis file, one sound at a time,
  and exits 75 when muted, in quiet hours or still busy after `--wait-s`. With no sound
  device it exits 1 and never says "Played".
- `moxi audio mute`, `unmute`, `status` and `devices list`. The person's mute and an
  agent's are kept apart, and only the person may unmute.
- The settings `play.enabled`, `play.longest_s` and `play.quiet_between`; an agent's
  change that lets more sound through is asked of the person.
- `moxi_audio.api` for other packages, and `moxi_audio.testing` with a fake speaker, a
  test clock and the null backend.
