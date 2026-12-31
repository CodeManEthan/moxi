# moxi/audio B1: build report (cloud session)

Stage B1 of `design.md` (v5, frozen), branch `claude/cloud-build-aud-b1` from base
f621d796121235551e8f5f9aa79fc283b11cc64b. Three slices, each committed and pushed with its
tests green. Every run below was on this cloud container (Linux, 4 cores, Python 3.12,
tests as the user `checker` under tini and timeout). No sound device was opened, listed or
changed at any time: every test runs on `moxi_audio.testing`'s fakes, and one runs on the
library's null backend, named on purpose. The container has no sound device in any case.

## S1: the package, its module and its lines in the shared lists

Commit a434f7e36 ("audio: a new package, registered with Moxi"; its subject and body ran
onto one line because the message lacked the blank line after the subject, and a pushed
commit is not amended).

Built: `packages/audio` with `pyproject.toml`, `README.md`, `CHANGELOG.md`, `LICENSE`,
`.gitignore`, `conftest.py` (the test fence), `src/moxi_audio/__init__.py`, `module.py`,
`cli.py` (the empty command), `settings.py` and `settings.toml` with `play.enabled` (on),
`play.longest_s` (60) and `play.quiet_between` (empty), and `tests/test_contract.py`. The
nine shared lists, as tracker came in: the catalogue row (`unreleased = true`,
`requires = []`, version 17 to 18) and its test, the core's CHANGELOG line, moxi-dev's dev
group and `test_ci_pick.py`, and at the root `README.md`, `pyproject.toml` (member,
source, `not-ready`), `uv.lock` and `tools/ci/pick.py` (group-3, and the Windows split
group-5, each at the end in workspace order). No `voice` line was touched.

Tests: `packages/audio` 3 passed; `packages/moxi/tests/test_catalogue.py` 57 passed;
`packages/moxi-dev/tests/test_ci_pick.py` 26 passed. `moxi-dev check --static`: exit 0
(250 s). `--only lint` on audio, moxi and moxi-dev: pass.

For the next slice: the settings had no fence yet, and the package no dependency.

## S2: the devices and the speaker

Commit 84386b9db ("audio: the devices and the speaker").

Built:
- `pyproject.toml`: `miniaudio>=1.73,<1.74`, held below the next minor release as
  section 4 says; `uv.lock` with it. `catap` is not taken in.
- `api.py`: `Device`, the errors `AudioUnavailable`, `NoSuchDevice`, `DeviceLost`,
  `Muted` (with `marks` and `quiet`) and `Busy(by)`, and `devices()`, `open_output()`,
  `status()`. Nothing is imported at module level but dataclasses: the library loads at
  the first call that needs it.
- `devices.py`: `real_backends()` (WASAPI; Core Audio; PulseAudio then ALSA), the
  `Miniaudio` adapter that always passes that list (both `Devices` and `PlaybackDevice`),
  the device ids read from the binding's opaque id bytes per backend, the default flag
  read through the binding's context, monitors (an input id ending in `.monitor`) left
  out of `listed()`, and `output_for()` with `NoSuchDevice`. `library()` refuses the real
  library inside a pytest run unless the kit installed a fake or the null backend.
- `state.py`: the two mute marks in `state.json`, each with its own end; an agent's mute
  never touches the person's and never shortens an agent mark that holds; `unmute()`
  clears both. Quiet hours `HH:MM-HH:MM` read in the zone Moxi shows times in, past
  midnight when the end is earlier. One sound at a time by the lock file `playing.lock`
  held while a stream is open, with `playing.json` beside it; a record whose lock nobody
  holds is no sound (a crash leaves none). The clock is replaceable.
- `output.py`: `open_output` raises `Muted` (mute first, then quiet hours) before
  anything opens, `Busy` while another stream holds the turn; the stream re-reads mutes
  and quiet hours at every `write` and every 0.1 s while `finish` waits, drops what waits
  and raises `Muted`, and plays again once the mute ends; `DeviceLost` when `played_ms`
  stands still 2 s while sound waits, the stream then closed and no other device opened.
- `testing.py`: `fake_devices()` (fake library with two outputs, a microphone and a
  monitor; a fake speaker that keeps what was played and can be lost; a clock the test
  moves, whose moving plays what waits), and `null_backend()`.
- `module.py`: `STORES` for `state` and `playing`.

Tests (`tests/test_devices.py`, `tests/test_play.py`), 41 passed:
test_devices_lists_the_outputs_then_the_inputs_without_a_monitor,
test_a_monitor_is_no_output_to_open, test_a_microphone_is_no_output_to_open,
test_with_no_sound_device_devices_raises_audio_unavailable,
test_a_test_that_forgot_its_fake_never_reaches_the_library,
test_audio_names_the_real_backends_and_never_the_null_one (4),
test_no_call_to_the_library_leaves_the_backends_out (3 platforms, a spy of the library),
test_device_ids_are_read_as_each_backend_spells_them,
test_the_null_backend_named_on_purpose_lists_and_plays_nowhere,
test_importing_audio_loads_no_sound_library (a child Python, `-P`),
test_a_sound_plays_whole_through_the_fake_speaker, test_the_named_output_is_the_one_that_plays,
test_one_sound_at_a_time_and_the_turn_passes_on_close, test_a_record_without_its_lock_is_no_sound,
test_nothing_opens_while_muted (2), test_nothing_opens_in_quiet_hours,
test_a_mute_that_begins_midway_drops_the_rest_and_the_stream_plays_again_after,
test_an_agents_short_mute_over_the_persons_open_one_is_still_silent_after_it,
test_an_agents_mute_never_shortens_one_that_holds, test_unmute_clears_both_marks,
test_a_device_that_takes_no_sound_for_two_seconds_is_lost,
test_an_output_that_does_not_open_gives_the_turn_back, test_quiet_hours_read (3),
test_quiet_hours_refused (4), test_quiet_hours_run_past_midnight (4).
`moxi-dev check --only` names, ruff, refs, times, machine, pronouns, starts and lint on
audio: pass. `moxi-dev check --static`: exit 0 (213 s).

For the next slice: the commands decide person or agent with `moxi.terminal.person()`;
`open_output` takes `what=` for `status`.

## S3: the commands, their settings, the start line, README and changelog

Commit 912dfe9be ("audio: play, devices list, mute, unmute and status").

Built:
- `cli.py`: `play FILE [--wait-s N]` (WAV, MP3, FLAC, Ogg Vorbis decoded by the library
  to 16-bit mono at 24 kHz; waits its turn up to 30 s; exit 75 and "Not played: ..." when
  muted, in quiet hours or still busy; exit 1 for no sound device, a lost device, no file,
  a file it can't read, an agent's file over `play.longest_s`, or `play.enabled` off;
  "Played FILE, N s, on DEVICE." only after `finish`); `devices list`; `mute
  [--for-minutes N]` (the person's or an agent's mark by `terminal.person()`); `unmute`
  (the person only; an agent gets exit 3 and the command as one pasted line); `status`
  (both mutes with their ends, the quiet hours and whether they hold, what plays and by
  whom).
- `settings.py`: `person_only`, the `CONFIG_FENCE`: an agent's change is asked when it
  turns `play.enabled` on, raises `play.longest_s` or changes `play.quiet_between`; and
  `check_text`, the `CONFIG_CHECK`, which refuses quiet hours that aren't `HH:MM-HH:MM`
  or begin where they end, and `play.longest_s` under 1.
- `module.py`: `CONFIG_CHECK`, `CONFIG_FENCE`, and `START_LINE` = "Play a sound file: moxi
  audio play FILE." (turns reads it from the announcement; turns' start list asks a
  module that isn't on it after its entries, so turns doesn't change).
- `testing.py`: `FakeClock.call_after(seconds, fn)`, so a test can end another sound or
  start a mute midway.
- `README.md` and `CHANGELOG.md` written out.

Tests (`tests/test_play.py`), 29 more, 70 in all, passed:
test_play_plays_the_file_through_the_fake_output, test_play_waits_its_turn,
test_play_says_who_plays_when_the_wait_runs_out, test_play_is_silent_while_muted (2),
test_play_is_silent_in_quiet_hours, test_a_mute_midway_stops_the_sound_and_says_so,
test_with_no_sound_device_play_exits_1_and_never_says_played,
test_a_lost_device_ends_the_play_with_exit_1, test_an_agents_sound_lasts_at_most_play_longest_s,
test_play_turned_off_plays_nothing, test_play_refuses_a_missing_file_and_one_that_holds_no_sound,
test_devices_list_names_each_device_and_no_monitor, test_devices_list_with_no_sound_device,
test_an_agents_mute_over_the_persons_keeps_play_silent_after_its_minute (section 11's
test, through the commands), test_only_the_person_unmutes, test_status_says_what_plays_now,
test_the_commands_refuse_numbers_out_of_range (2),
test_an_agents_change_is_asked_where_it_lets_more_sound_through (4, through
`moxi.config.person_only`), test_turning_play_back_on_is_asked,
test_the_check_refuses_settings_that_name_no_hours_or_no_length (3),
test_the_start_line_says_how_to_play.

The test sounds are square waves the tests make (`tone`, `wav` in `test_play.py`); no
sound file is in the repository.

Runs: `packages/audio` 70 passed, then five times under `-n 2`: 70 passed each time
(0.83 to 0.99 s); `-m browser`: 70 deselected, audio has no browser tests and no page.
Tests of other packages that read what audio joins: `packages/turns/tests/test_start_block.py`
and `test_listeners.py` 120 passed; `packages/moxi/tests/test_announcement.py`,
`test_cli.py`, `test_catalogue.py` 345 passed, 2 skipped;
`packages/moxi-dev/tests/test_contract_rows.py`, `test_ci_pick.py` 105 passed.
`moxi-dev check --only` names, ruff and lint on audio: pass. `moxi-dev check --static`:
exit 0 (237 s).

## After the slices: the whole suites

- `packages/audio`, after the last commit: 71 passed.
- `packages/moxi`, whole, `-n 2`, run detached (as the cloud prompt says for a long
  run): 13 failed, 8195 passed, 214 skipped in 354 s. One was mine:
  `test_keep_sorted.py::test_marked_lists_stay_sorted` wants a package with a
  `keep-sorted` block (audio's `__all__`) to carry its own `tests/test_keep_sorted.py`;
  commit 157776e15 adds it, and the test then passed (2 passed). The other 12 are red at
  the base as well, run the same way: `test_install_person.py` (10) and
  `test_terminal_walk.py::test_live_a_run_whose_starter_ended_is_not_a_persons` (2) give
  12 failed, 471 passed at f621d79 and at the tip alike when run detached, and 433
  passed, 50 skipped at both in the foreground, where a claude process above them skips
  the person tests. They need a person at a real terminal, which a detached run here
  doesn't have.
- `packages/moxi-dev`, whole: the first run, detached, gave 3380 passed, 18 skipped and 1 error: `moxi_dev/empty_page/test_empty_page.py::test_each_named_page_on_an_empty_shell` found no Chromium at the revision Playwright asks for (1248). With the preinstalled Chromium (1243) linked under that name for `checker`, the whole suite again: 3380 passed, 19 skipped, nothing red (240 s). That test then skips ("--ui-shot-pages names no page"), as it does alone.

## Decisions the design left open

1. **An agent's later mute keeps the later end of the two.** Section 6 says an agent's
   mute never changes the person's; it doesn't say what a second agent's mute does to
   the first's. Since only the person may unmute, a shorter agent mute over a longer one
   would be an unmute by the back door, so the later end stands. The person's own mute
   is the person's new word and replaces their mark. Minor; forecloses nothing.
2. **An agent's file longer than `play.longest_s` is not played at all** (exit 1, with
   its length and the limit), rather than cut at the limit. Minor; cutting could be
   added later.
3. **`play.enabled` and `play.longest_s` hold for `moxi audio play` only, not for
   `open_output`**, and `play.enabled` off refuses everyone's `play`, the person's too,
   with exit 1. The design names both as play's settings. Whether `moxi voice say`
   (through `open_output`) should be held to them is voice's question. Minor; it can
   move into `open_output` without a break.
4. **`open_output` takes a keyword `what=`** (default "sound"), so `status` and `Busy`
   can say what plays; the design's table doesn't name it. Additive. **`while_listening`
   is left out** of `open_output` and **`Stopped` is not defined**: nothing listens and
   there is no `stop` in B1, and the note says nothing that does nothing yet. B2 adds
   them. Neither forecloses anything.
5. **The over-SSH line of section 8 ("This is HOST, not the computer you're typing at.")
   is not built.** CONTRIBUTING wants each environment variable's constant in the
   package that owns it, the core for `SSH_CONNECTION`, which is outside B1's 28 files.
   **A gap for the lead:** either a core constant in a build of its own, or audio
   declares it with a mark. Forecloses nothing.
6. **A `CONFIG_CHECK` was added** (`settings.check_text`): it refuses quiet hours that
   aren't `HH:MM-HH:MM` or that begin where they end, and `play.longest_s` under 1.
   Without it a mistyped value would silently mean no quiet hours. Minor; it takes no
   capability away (an empty value still means none).
7. **`devices list` with no sound device exits 0**, after its line; section 8 names
   exit 1 only for `play` and `record`. **`unmute` by an agent exits 3**, the core's
   refusal code. Minor.
8. **`by` for `play` is "the person" or "an agent"**, from `moxi.terminal.person()`. An
   agent's own name would need the comms stamp declared in `INTERNAL_ENV`. Minor.
9. **Quiet hours are read in the zone Moxi shows times in** (`moxi.times.zone()`), and
   a span whose end comes first runs past midnight. Minor.
10. **The mutes and quiet hours are looked at every 0.1 s** while a stream is open, and at
    every `write`: a mute that begins midway stops the sound within 0.1 s. Minor.
11. **The CI pick puts audio in group-3** and in the Windows split group-5, at the end
    in workspace order, as tracker came in. Minor; the operator's group bounds may want
    a look once the package grows.

No restriction or lost capability beyond the design was shipped. No switch was added
(every setting ships on, or empty), so none is recorded. Deploy steps: none. The design's
section 12 holds: B1 can't land before moxi/pypi-release B11.

## The cloud session

- **The notes copy:** `/home/user/moxi-notes`, beside the moxi checkout. 829 MB
  (`du -sh`), 39,379 files outside `.git`. Its files are dated 10:31:51 to 10:31:53 UTC,
  so the clone took about 2 s by that reckoning, before my first command at 10:31:58.
  Read whole: `notes/designs/audio/cloud-prompt-b1.md`, `brief-b1-build-1.md`,
  `base-b1-1.md`, `note-b1.md`, `slices-b1.txt`, `fold-v4.md`, `fold-v5.md`,
  `lead-notes.md`, and of `design.md` sections 1 to 4 and 6 to 12 (section 5 is
  listening, outside B1, and 13 was not needed). Searched, not read whole:
  `design-records.md` and `round-note.md` (for B1 and playing). Sent to and not there:
  none. The brief names "the module-shaping skill" and "the commit skill", which are not
  files of the copy; CONTRIBUTING.md was read in their place. `versions/design-v3.md`
  is named by `fold-v4.md` for a re-check, not for a build, and `versions/` is empty in
  the copy: not needed. No picture was named.
- **What this session could not do that a builder on the lead's computer does:**
  - the rounds commands (claim, next, check, merge-target, finish, switch): no round
    store here;
  - the test machines: no Windows run on mini-2, no macOS run on mac-1, no
    `moxi remote run`;
  - the commit step: no `moxi repo rules`, so no Commit-Check trailer; commits carry the
    repo's style and end with `[skip ci]`;
  - the skills: module-shaping and commit are not here; CONTRIBUTING.md, how tracker came
    in (c87d47af7a, b978117f0b) and other packages' announcements stood in;
  - Firefox and WebKit runs, a render set: audio has no page, so none are owed for it.
- **What I installed or worked around:**
  - uv's trust of the system certificates (`/etc/uv/uv.toml`), the `checker` user, uv
    and the CA bundle copied, the checkout's owner and git's safe directory: under a
    minute;
  - tini from apt: about 30 s;
  - the first `uv sync` (the whole workspace): about a minute, in the background while I
    read;
  - commands past the tool's 2-minute foreground limit went to the background by
    themselves (`moxi-dev check --static`, about 4 minutes each); I waited on each;
  - pip couldn't fetch miniaudio's wheel to read its source (its platform tag), so I read
    the installed binding in the workspace's environment after adding the dependency:
    about 2 minutes;
  - the moxi suite's person tests fail in a detached run here; telling that from a fault
    of mine took a run at the base: about 3 minutes;
  - no Chromium was set up: audio has no browser tests.
- **Times (UTC):** first command 10:31:58; last push 11:27, the push of this report. Of the wall time, about
  35 minutes of the hour (three `--static` checks of about 4 minutes each, the `--only` checks, the moxi suite of 6 minutes, two moxi-dev suites of 4 minutes each, the base comparison and the audio runs); much of it ran while I read or wrote was test and check runs.
- **Tokens:** from this session's transcript (`/root/.claude/projects/-home-user/*.jsonl`, the newest), each assistant message counted once by its id, at 11:27 UTC: input_tokens 229, cache_read_input_tokens 20548383, cache_creation_input_tokens 210442, output_tokens 87222, requests 122.

## Hand-in

state: done
left: none
owed: the Windows run on mini-2, in PowerShell from the checkout: uv run --locked python -m pytest -q -n 2 packages/audio
owed: the macOS run on mac-1, from the checkout: uv run --locked python -m pytest -q -n 2 packages/audio
owed: the cloud check of the tip: moxi rounds check moxi/audio B1 --wait
owed: landing after moxi/pypi-release B11 (design section 12); the queue's finish

All three slices are built and pushed, each in its own commit, with a fourth for the
keep-sorted test: a434f7e36 (S1), 84386b9db (S2), 912dfe9be (S3), 157776e15. Nothing is
left in the tree uncommitted. The gap of decision 5, the line over SSH, is the lead's to
place. No Firefox, WebKit or render run is owed: audio has no page and no browser test.
