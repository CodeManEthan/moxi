## Fix pass (aud-b1-f1)

Branch `claude/cloud-build-aud-b1-f1`, made from c7253acc2a (the first builder's tip on
GitHub; the same files as fa985cc40f on the lead's computer). Fix commit
73d36212141de44c587d0648c73fdd39324285c7, one commit for the three points, pushed. Every
run below was on this cloud container (Linux, 4 cores, Python 3.12, tests as the user
`checker` under tini and timeout, each pytest run with its own fresh `/tmp/mx-` root,
removed after). No sound device was opened or listed, and no `moxi audio` command was run
by hand: the tests use the kit's fake alone.

**The merge:** none. The cloud prompt and the lead's note both say no merge of main, so
nothing came in and nothing touched a finding's code.

**L29 (fixed).** `state.claim()` now says itself when this program holds the turn
already: it keeps the lock files its own streams hold in a set under a thread lock and
raises the new `state.TurnHeld` for a second claim from any thread of the program, before
`files.lock` is reached. `output.open_output` catches `(files.LockTimeout,
state.TurnHeld)` alone, so a refusal of the write guard (`paths.UnfencedTest`) or any
other `RuntimeError` comes through as itself. The `mkdir` of the state directory moved
inside `claim`'s block; it raised from the same place before.
Tests (`tests/test_play.py`):
- `test_a_refusal_of_the_write_guard_comes_through_as_itself`: `files.lock` made to
  raise `UnfencedTest`; `open_output` raises it and opens nothing. Red at the base (it
  read as `Busy`).
- `test_a_second_stream_of_the_same_program_is_busy_from_any_thread`: the second call in
  the same process, from the same thread and from another one, is still `Busy` by the
  first, and the turn passes on close. Green at the base as well, on purpose: it guards
  the narrowing.

**L30 (fixed).** `devices.STAND_IN_OUTPUTS = {"auto_null"}` and `is_stand_in()`: an
output with that id is left out where monitors are left out, by the id and never by the
shown name. `listed()` doesn't list it, `output_for()` doesn't take it as the default or
by its id (`NoSuchDevice`, as for a monitor's id), and when it is the only output `play`
says "Not played: No sound device on this computer." and exits 1. The module doc and the
README's line on the stand-in say so.
Tests, on the kit's fake (`fake_devices(listed=...)`), each red at the base:
- `tests/test_devices.py::test_pulseaudios_stand_in_output_is_neither_listed_nor_the_default`
  (the stand-in is marked default and shown with a translated name; the fake speakers
  open);
- `tests/test_devices.py::test_pulseaudios_stand_in_output_is_no_output_to_open`;
- `tests/test_play.py::test_with_only_pulseaudios_stand_in_play_exits_1_and_never_says_played`.

With the stand-in as the only output, `devices list` prints "Outputs: none" (and the
monitor of the stand-in is left out of the microphones as any monitor is); it doesn't
say "No sound device", which it says only when the library finds no backend. I left that
as it is: the finding and the lead's note ask for `play`'s line, and `devices list` with
no device keeps its exit 0 (decision M4).

**L31 (fixed, no test: a doc line).** `play.enabled`'s doc in `settings.toml` is now
"Whether moxi audio play plays at all, for the person and agents alike; off, it plays
nothing." The behaviour is unchanged (the builder's decision 3). I looked for the same
claim elsewhere: the README (its settings table says only who is asked to turn it on),
the CHANGELOG, `settings.py`'s doc (already "whether `moxi audio play` plays at all"),
the module's texts and the start line hold none. Nothing in the repository is generated
from audio's `settings.toml` (no file outside it holds its doc lines), so nothing was
built again.

**L32 (no change, as the lead's note says).** The over-SSH line is put off
(lead-notes.md#ssh-line-later; small fix audio-says-which-computer-plays-over-ssh). The
README holds no sentence that promises it, so nothing was taken out.

**Citations moved:** none.

**Runs (this container, Linux):**
- `packages/audio` at `-n 2`: 76 passed (71 before, 5 new), then five more times: 76
  passed each (0.86 to 0.89 s). The new thread test waits on a thread, hence the five.
- The five new tests at the base source (the fix's `src` stashed): 4 failed, 1 passed
  (the guard test above).
- `packages/audio` `-m browser`: no tests ran; audio has no browser tests.
- `tests/test_contract.py` is in the package run above, green.
- `moxi-dev check --only names packages/audio`: exit 0. `ruff check packages/audio`:
  all checks passed. `moxi-dev check --only lint packages/audio`: sync pass, lint pass,
  exit 0.
- `moxi-dev check --static` at 73d362121: exit 1, on the tag check alone, which flags
  `CLOUD-REPORT.md:258` (the first builder's report, its "(S1)" to "(S3)"); refs, names,
  ruff, release, pronouns, machine, times, reads and starts pass (226 s). This report
  replaces that file, but it names the findings by id as the re-check asks, which the
  tag check refuses in any tracked file: the report is the lead's to move into the notes,
  and the check at a tip without it is owed below.
- No other package's tests were run: the fix touches no shared list and no file of
  another package.

**New tip:** 73d36212141de44c587d0648c73fdd39324285c7 (code); this report is the commit
after it.

**Decisions:** none new. No restriction or capability was added or taken away, no
switch, no deploy step. Without the commit and module-shaping skills I followed
CONTRIBUTING.md and the repo's log: a short subject, a plain body, `[skip ci]` last; the
new constant table holds one entry per line.

## The cloud session

- **The notes copy:** `/home/user/moxi-notes`, beside the moxi checkout. 833 MB
  (`du -sh`), 39,545 files outside `.git`. Its clone ended by 12:02:46 UTC (its `.git`
  and top folder are dated then), 5 s before my first command; when it began can't be
  told. Read whole: `notes/designs/audio/cloud-prompt-aud-b1-f1-fix.md`,
  `cloud-brief-aud-b1-f1-fix.md`, `verify-b1-aud-b1-vb1.md`, `b1-build.md`,
  `lead-notes.md`. Sent to and not there: none (the brief's helper scripts under the
  lead's tmp folder, its comms messages and the gate file are the lead's machine's, not
  notes files). No picture was named.
- **What this session could not do that a builder on the lead's computer does:**
  - the rounds commands (claim, next, check, merge-target, finish, switch): no round
    store here, and no switch to record;
  - the test machines: no mac1-vm `vm-suite.sh` or `vm-static.sh`, no mini-1, no
    Windows run on mini-2, no macOS run on mac-1, no `moxi remote run`;
  - the commit step: no `moxi repo rules`, so no Commit-Check trailer;
  - the skills (commit, module-shaping): CONTRIBUTING.md and the repo's log stood in;
  - Firefox and WebKit runs, a render set: audio has no page or browser test, so none
    is owed for it.
- **What I installed or worked around:**
  - uv's trust of the system certificates (`/etc/uv/uv.toml`), the `checker` user, uv
    and the CA bundle copied, the checkout's owner and git's safe directory: under a
    minute;
  - tini from apt, in the background while I read: about 30 s;
  - the first `uv sync` of the workspace, in the background: about a minute;
  - `moxi-dev check --static` past the 2-minute foreground limit: run detached with its
    log under /home/checker and waited on, about 4 minutes;
  - no Chromium was linked: audio has no browser tests.
- **Times (UTC):** first command 12:02:51; fix pushed 12:08:43; last push 12:14, this
  report. Of the wall time about 7 minutes were test and check runs (the static check 4,
  the audio runs, the base run, names and lint the rest).
- **Tokens:** from this session's transcript
  (`/root/.claude/projects/-home-user/*.jsonl`, the newest), each assistant message
  counted once by its id, at 12:13 UTC: input_tokens 76, cache_read_input_tokens
  3673234, cache_creation_input_tokens 90538, output_tokens 15472, requests 40.

## Hand-in

state: done
left: none
owed: the Windows run on mini-2, in PowerShell from the checkout: uv run --locked python -m pytest -q -n 2 packages/audio
owed: the macOS run on mac-1, from the checkout: uv run --locked python -m pytest -q -n 2 packages/audio
owed: the static check at a tip without this report file (the tag check refuses its finding ids): uv run --locked moxi-dev check --static
owed: the cloud check of the tip: moxi rounds check moxi/audio B1 --wait
owed: landing after moxi/pypi-release B11; the queue's finish

All three findings this pass owns are fixed in one commit, 73d362121, with four tests red
at the base and one guard test; L32 is left as the lead's note says. Nothing is left in
the tree uncommitted.
