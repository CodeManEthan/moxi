# Voice, stage B1: build report (cloud)

Built in a cloud session, on branch `claude/cloud-build-voi-b1` from the base commit
f621d796121235551e8f5f9aa79fc283b11cc64b. The brief's report, `b1-build.md` in the
round folder, is this file. All three slices are built, each tested and committed on its
own and pushed before the next began. Every run below was on the cloud machine: Linux
x86_64, 4 cores, Python 3.12.3, no sound device and no graphics card.

## S1: the package, its module, settings and the empty command

Commit c9578a160 `voice: register the package with Moxi`.

What it built:
- The package `packages/voice` (distribution `moxi-voice`, import `moxi_voice`, command
  `moxi voice`): `pyproject.toml` (requires the core and `moxi-turns`), `README.md`,
  `CHANGELOG.md`, `src/moxi_voice/module.py`, `cli.py` (the empty command, which prints
  its help), `settings.py`, and `settings.toml` with the one setting `speech_model` (an
  enum, `parakeet`, default `parakeet`). I left out every other setting from section 10
  because a later stage reads it. The skeleton: `conftest.py`, `LICENSE`, `.gitignore`,
  `src/moxi_voice/__init__.py`, `tests/test_contract.py`.
- The nine shared lists, one entry each:
  - `packages/moxi/src/moxi/catalogue.toml`: the row `voice`, `unreleased = true`,
    `requires = ["turns"]`, and the catalogue's version goes from 17 to 18.
  - `packages/moxi/tests/test_catalogue.py`: version 18 and `voice` in the list.
  - `packages/moxi/CHANGELOG.md`.
  - `packages/moxi-dev/pyproject.toml`: `moxi-voice` in the dev group.
  - `packages/moxi-dev/tests/test_ci_pick.py` and `tools/ci/pick.py`: voice in group-3,
    and in Windows' group-5.
  - At the root, `README.md` (the package's row), `pyproject.toml` (workspace member,
    uv source, `not-ready`) and `uv.lock`.

Tests and checks, all on this machine:
- `packages/voice/tests`: 3 passed (`test_the_package_keeps_the_module_contract`,
  `test_the_repository_readme_lists_this_package`, `test_voice_is_found_and_needs_turns`).
- `packages/moxi/tests/test_catalogue.py`: 57 passed. `packages/moxi-dev/tests/test_ci_pick.py`:
  26 passed.
- `moxi-dev check --static`: exit 0 (tags, refs, names, ruff, release, pronouns, machine,
  times, reads, starts pass). `moxi-dev check --only names`: exit 0. `--only lint` on
  voice, moxi and moxi-dev: pass. ruff on the touched files: pass.

What the next slice must know: the settings schema is in place, and `settings.current()`
reads it.

## S2: the models

Commit b60da83cb `voice: get and remove speech models`.

What it built:
- `src/moxi_voice/models.py`: the models table `MODELS`. Each row gives the model's
  purpose, languages, download size, licence and licence link, maker and maker link,
  what it runs on, its source for the question, and its one file pinned by address and
  SHA-256. The archive's top folder and the files the model needs are in the row too.
  The one row is `parakeet`: NVIDIA Parakeet TDT 0.6B v3, 8-bit, 25 European languages,
  CC-BY-4.0. No `whisper` row: a new row is one entry in `MODELS` and one value in the
  setting's enum.
- The question before a download, built from the row: `question(model)` gives section
  4's words exactly, "Download the speech model? 488 MB, once, from GitHub. Your voice is
  turned into text on this computer. The words then go to your agent, as if you had
  typed them." The size and the source come from the row. A row of 1,617,884,929 bytes
  reads "1,618 MB", and a test holds that.
- `ensure` (used by install, and by `hear` in S3) asks only when
  `moxi.terminal.person()` holds. With nobody there it asks nothing, downloads nothing,
  exits 3 and names `moxi voice models install` for the person to run in their own
  terminal. Only `y` or `yes` counts as a yes. Anything else, or no answer, downloads
  nothing and exits 1.
- The download. It goes to `.<name>.download` beside the models, with its size and
  SHA-256 checked as it arrives. It is unpacked into `.<name>.unpack` (`tarfile`'s `data`
  filter), and the files the model needs are checked there. Only then is it moved to
  `models/<name>` in one step. Leftovers are cleared at the end of every try and at the
  start of the next one, so a broken download never counts as a model. The two failures
  have different words: "The download from URL broke off after N of M bytes. Nothing was
  kept…", or "The publisher's file at URL has changed: it is not the file this version
  of voice pins (SHA-256 …). Nothing was kept. A version of voice that pins the new file
  is needed." That covers the case model-files.md warns about. A lock
  (`moxi.files.lock`) refuses a second download of the same model while one runs (exit
  75).
- `moxi voice models list | install [NAME] | remove [NAME]`. `list` prints each row with
  its maker's link and licence link (CC-BY-4.0 asks for the name and a link), the
  default, whether it is installed, and the line "Speech in another language has no
  model here."
- The purge. `module.py` declares the store `models` (data root, `models`, a directory,
  rebuildable), so `moxi uninstall voice --purge` removes it without asking, by the
  core's step 7.
- `tests/write-sites.txt`: the one write site that is not `moxi.files`. The download is
  streamed and hashed as it arrives, so it can't be one `atomic_write`.
- The address and SHA-256 come from `model-files.md` in the round folder. queue-keeper
  read them from GitHub's own release data for the publisher's release `asr-models` of
  k2-fsa/sherpa-onnx (`gh api repos/k2-fsa/sherpa-onnx/releases/tags/asr-models`, the
  `digest` field). I didn't read the publisher's page myself. The file I downloaded here
  had exactly that SHA-256 (45894326…9f9d) and size (488,140,948 bytes).

Tests (`packages/voice/tests/test_models.py`, against a stand-in HTTP server on
127.0.0.1 that keeps every request):
`test_the_question_is_the_designed_one_with_the_row_s_size_and_source`,
`test_the_parakeet_row_is_pinned_to_the_publisher_s_file`,
`test_nobody_at_the_keyboard_refuses_names_the_command_and_sends_nothing` (the server
sees no request), `test_anything_but_a_yes_downloads_nothing` (4 answers; no request),
`test_a_yes_downloads_checks_and_unpacks_the_model_once`,
`test_a_changed_file_at_the_address_is_named_as_such_and_nothing_is_kept`,
`test_a_download_that_breaks_off_leaves_nothing_and_the_next_one_installs`,
`test_what_a_killed_run_left_is_no_model_and_the_next_install_clears_it`,
`test_remove_takes_the_model_away`,
`test_the_list_names_each_model_its_maker_licence_and_languages`,
`test_an_uninstall_with_purge_removes_the_models_without_asking` (the store is declared
rebuildable, at the path the models use).
- The voice suite: 17 passed. names, lint, refs, machine, pronouns, times, starts and
  ruff on voice: pass (names first found three MX3 names, which I fixed before the
  commit).

What the next slice must know: `models.ensure(model)` gives the installed folder or
raises `Refused`, `Declined` or `DownloadFailed`. `cli.fetch` turns those into a line and
an exit code.

## S3: hear, the API, README and changelog

Commit 0bed1a1b5 `voice: turn a sound file into text`.

What it built:
- `src/moxi_voice/hear.py`. `read_wav` reads an uncompressed PCM WAV file (8, 16, 24 or
  32-bit, any rate, any number of channels) as one channel between -1 and 1, using only
  the standard library. `text(model, dir, sound)` runs the row's recognizer.
  `_LOADERS` maps each row to the function that makes its recognizer: Parakeet is
  sherpa-onnx's `OfflineRecognizer.from_transducer` with `model_type="nemo_transducer"`,
  `provider="cpu"` and up to 4 threads. sherpa-onnx is imported only when a recognizer is
  made. sherpa-onnx does its own resampling to 16 kHz.
- `moxi voice hear FILE`. It reads the file first, so a missing or non-WAV file exits 2
  before anything is asked. It then gets the `speech_model` row through `ensure` (the
  same question and refusal as install), and prints the words. If no words are heard it
  says so and exits 1.
- `src/moxi_voice/api.py`. `file_instructions(path)` is one line: "To turn it into text
  on this computer: moxi voice hear '<path>'", quoted for this system's shell through
  `moxi.terminal.pasted_line`. The announcement gives `API` and `INTERFACES = {1}`.
- `pyproject.toml`: `sherpa-onnx>=2.0.4,<3` (Apache-2.0). `uv.lock` adds `sherpa-onnx`
  and `sherpa-onnx-core` 2.0.4. No faster-whisper, PyAV or Piper.
- `README.md`: the commands, install with `--from`, the question in full, the refusal
  with nobody at the keyboard, the checks on a download, where the models live and the
  purge, and the models table with its maker (NVIDIA, linked) and licence (CC-BY-4.0,
  linked). `CHANGELOG.md`: a line each for S2 and S3.
- `tests/sentence.wav`: one sentence, "Please read the notes and tell me what changed
  today.", said by eSpeak NG 1.51 (a formant synthesizer, so no recording of a person).
  It is 16-bit mono at 16 kHz, 3.5 s, 112,956 bytes. I made it here with
  `espeak-ng -v en-us -s 150`, cut the silence at each end and resampled it to 16 kHz.
  Its licence: eSpeak NG is GPL-3.0, and the GPL covers the program, not the sound it
  produces, which holds nothing of the program's code. The lead should confirm that this
  is a licence that allows it (see the decisions).
- `tests/conftest.py`: the stand-in server, the stand-in model it serves and the person
  fixture, shared by test_models.py and test_hear.py.

Tests (`packages/voice/tests/test_hear.py`):
`test_the_recorded_sentence_reads_as_one_channel_at_16_khz`,
`test_two_channels_and_other_sample_widths_read_as_one`,
`test_a_file_that_is_not_a_wav_is_refused_before_anything_is_asked`,
`test_hear_without_the_model_and_nobody_at_the_keyboard_refuses_and_sends_nothing`,
`test_hear_without_the_model_and_a_no_hears_nothing_and_sends_nothing`,
`test_hear_asks_downloads_once_and_prints_the_words`, `test_a_file_with_no_words_says_so`,
`test_file_instructions_name_the_command_for_that_file`, and the slow one,
`test_the_real_model_hears_the_recorded_sentence_on_the_processor`, marked `slow` and
`live`. It downloads the real 488 MB model into the test's temp folder after a yes, runs
`moxi voice hear tests/sentence.wav`, and asserts that the question was asked once and
the words match.

Runs at the tip, on this machine:
- The voice suite, plain: 25 passed, 1 deselected (7.7 s).
- The slow test (`MOXI_TEST_LIVE=1 … pytest packages/voice/tests/test_hear.py -m "slow and
  live"`): 1 passed in 47.5 s, the download included. It printed exactly "Please read the
  notes and tell me what changed today."
- A probe of the real command in a scratch home (HOME, MOXI_HOME, XDG dirs and
  MOXI_ANCHOR_HOME in the scratch folder):
  - Run under this session, `moxi voice hear packages/voice/tests/sentence.wav` refused
    with exit 3 and named `moxi voice models install`. Nothing was downloaded.
  - With the downloaded model placed in that scratch data folder, the same command
    printed "Please read the notes and tell me what changed today." (exit 0, about 0.3 s
    to recognize).
- The tests that use a socket (test_models.py and test_hear.py), five times under -n 2:
  22 passed each time (25.2 s, then 4.5 s ×4).
- `moxi-dev check --static`: exit 0. names, lint and ruff on voice: pass.

## Whole suites before hand-in (on this machine, at the tip)

- voice: 25 passed, 1 deselected (the slow one, run on its own above).
- moxi (the core), `-n 2`: 8,196 passed, 214 skipped, 12 failed in 313 s. The same 12
  fail at the base commit (8,196 passed, 12 failed, 363 s), in a run of the base in a
  worktree of its own: 10 in `test_install_person.py` (timer and install-person cases)
  and 2 `test_live_a_run_whose_starter_ended_is_not_a_persons` in `test_terminal_walk.py`.
  They come from this sandbox, not this change.
- moxi-dev, `-n 2`: 3,380 passed, 18 skipped in 203 s (the base: the same).
- Browser tests in Chromium (`-m browser`): moxi-dev 2 passed; the core has none; voice
  has none.
- `moxi-dev check --static`: exit 0. `moxi-dev check --only lint` over every package:
  pass, exit 0.

## Decisions the design left open

1. **No Silero file in B1.** `hear` turns a whole file into text, so it needs nothing to
   find speech first. Silero comes with the talk (B3), as a row or a file next to the
   model's. Weight: small. It forecloses nothing. Once B3 adds Silero's 0.6 MB to the
   download, the question will say 489 MB, since the size is read from the table.
2. **Who may answer the question: `moxi.terminal.person()`, not only "a keyboard".** A
   command run from an agent's shell, even in a terminal, asks nothing and names the
   command for the person. There is no `--yes`. Weight: medium. An agent can never get
   the model alone; the person types `moxi voice models install` once. It forecloses
   nothing: a launcher approval can be added later.
3. **Exit codes**: refused with nobody at the keyboard 3, a no or a failed download 1,
   an unreadable file 2, another download of the same model running 75. Small.
4. **sentence.wav comes from eSpeak NG**, made here, because the plugin's 14 synthetic
   sentences can't be reached from the cloud. The lead should confirm the licence reading
   above, or swap in another synthetic sentence of the same words. Weight: small. The
   slow test only compares words.
5. **The slow test is also marked `live`.** It reaches GitHub, and the test fence refuses
   every off-machine connect in a test that is not `live`. So it runs only with
   `MOXI_TEST_LIVE=1`. Small.
6. **Two files more than fold-v4's list**: `tests/write-sites.txt` (contract check 8
   wants the streamed download's `open` listed) and `tests/conftest.py` (the shared
   stand-in server). Small; neither is shipped code.
7. **WAV only, read with the standard library.** No other format and no new decoder.
   When a file's rate is not 16 kHz, sherpa-onnx prints a line about its resampler on
   standard error. That is noise, not an error. Small.
8. **The model's folder** is `models/<row>/<the publisher's top folder>`, and the lock
   file `.<row>.lock` stays in `models/`. `remove` and the purge take both. Small.
9. **The download uses `urllib`**, so it follows the system's proxy variables. Nothing
   more is configured. Small.

No question for the operator. No switch: nothing is off by default, and nothing needs a
step after landing other than `moxi install voice --from` until the first release. No
deploy step.

## The cloud session

- The notes copy was at `/home/user/moxi-notes`, beside the moxi checkout: 832 MB,
  39,529 files outside its git folder. It was already cloned when the session started,
  so I can't tell how long the clone took. Files of it I read:
  `notes/designs/voice-package/cloud-prompt-b1.md`, `brief-b1-build-1.md`,
  `base-b1-1.md`, `note-b1.md`, `model-files.md`, `lead-notes.md`, `fold-v4.md`,
  `design.md` (sections 1 to 13 and its block) and `slices-b1.txt`. No file I was sent to
  was missing. The design names `~/notes/home/moxi/designs/audio/draft-v1.md` (audio's
  draft, section 2), but B1 doesn't need it, so I didn't look for it.
- What this session could not do that a builder on the lead's computer does:
  - The rounds commands (claim, next, check, merge-target, finish, switch): there is no
    round store here.
  - The test machines: no mini-2 (Windows), no mac-1 (macOS), no `moxi remote run`.
  - The commit step: no `moxi repo rules` and no Commit-Check trailer. I committed under
    this place's identity, with `[skip ci]` as the last line.
  - Skills: no module-shaping skill. I read CONTRIBUTING.md and followed tracker's way of
    adding a package (c87d47af7a, b978117f0b): an announcement with the core's known
    names, a declared store, an API module with `INTERFACES = {1}`, a settings schema,
    and the contract test.
  - Firefox and WebKit runs, and a render set (no page changed).
- What I installed or worked around, and what each cost:
  - uv's `native-tls` in `/etc/uv/uv.toml`, the user `checker`, uv and the CA bundle
    copied over, and `safe.directory`: about 1 min.
  - tini from apt: about 1 min, in the background.
  - espeak-ng from apt, to make sentence.wav: about 1 min.
  - The Playwright folder: links from `/home/checker/.cache/ms-playwright/chromium-1248`
    and `chromium_headless_shell-1248` to the preinstalled revision 1243: under 1 min.
  - A local `main` at the base commit, so that `moxi-dev check --static` (which compares
    with `main`) could run: under 1 min.
  - The base suite in a worktree of its own (removed afterwards): about 10 min, in the
    background.
  - Downloading the real model to the scratch folder and unpacking it: about 1 min.
  - One rule break: in S1, while the base suite ran in the background, I ran one short
    voice pytest (3 tests, 0.2 s) beside it. After that, every run was one at a time.
- Times (UTC): first command 11:47:02, last push 12:31 (this report's commit). Of the
  roughly 45 minutes of wall time, about 25 went to test and check runs (the base suite
  about 10, the hand-in suites about 10, the static checks about 4 each, the rest short).
- My own token count, from this session's transcript
  (`/root/.claude/projects/-home-user/<session>.jsonl`, counted once per message id, at
  12:30:44 UTC): input_tokens 209, cache_read_input_tokens 17,599,107,
  cache_creation_input_tokens 198,727, output_tokens 62,645, requests 111.

## Hand-in

state: done
left: none
owed: Windows, the voice suite: `uv run --locked python -m pytest packages/voice/tests -n 2`
owed: Windows, the slow test with the real model: `$env:MOXI_TEST_LIVE = "1"; uv run --locked python -m pytest packages/voice/tests/test_hear.py -m "slow and live"`
owed: macOS, the voice suite: `uv run --locked python -m pytest packages/voice/tests -n 2`
owed: macOS, the slow test with the real model: `MOXI_TEST_LIVE=1 uv run --locked python -m pytest packages/voice/tests/test_hear.py -m "slow and live"`
owed: Linux, Windows and macOS, by a person in a terminal of their own, the done-when as a person sees it: `moxi voice hear packages/voice/tests/sentence.wav` with no model installed, answered yes; it prints "Please read the notes and tell me what changed today."
owed: Firefox, moxi-dev's browser tests: `uv run --locked python -m pytest packages/moxi-dev/tests -m browser --ui-browser firefox`
owed: the scoped check in the cloud, by the lead or the queue: `moxi rounds check moxi/voice-package B1 --wait`
owed: the lead confirms that sentence.wav's licence holds (eSpeak NG output; see decision 4)

All three slices are in: S1 c9578a160, S2 b60da83cb, S3 0bed1a1b5, on
`claude/cloud-build-voi-b1`. Nothing is left uncommitted. On Linux, the done-when's
command printed the sentence's words in the slow test and in a scratch-home probe, and
it refused before any download when nobody could answer. The finish is the lead's to
queue. The 12 core tests that fail here fail at the base too.
