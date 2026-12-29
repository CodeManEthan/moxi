# Codex seat instructions, B4 build (cloud session)

Branch `claude/cloud-build-flp-b4`, base `d19ec98dafc193edccc01f9bc73f50f4f78b837a`.
This is the report the brief names `b4-build.md`. The slice is built except its live
check, which this place cannot make: the hand-in is `state: left`.

## Slice 1. The whole of B4, without its live check

Commit `2082fa1039f9f3cd304e9291e326f02ee643c874`.

### What it built

comms:

- `adapters/codex_wrapper.py`: `moxi comms codex --name N` takes `--instructions-file F`.
  The wrapper reads F when it plans the launch, through turns' own parser, so a file that
  can't be read refuses the launch with exit 2 before anything starts. After the bind it
  writes its one 0600 file in the session's runtime directory: layer one, a blank line,
  then F's text (`instructions_text`). The host's line names that one file; F never goes
  among the host's flags. A launch that goes without comms' start text hands the host F
  as it is, by its absolute path (the shared `HostedLaunch` already did this for the
  wrappers that took a file). A roster launch refuses the flag. The dry run prints an
  `instructions` line, as the OpenCode wrapper does. The Windows path (`spawn_and_wait`)
  calls the same write step, and the adapter's spec carries the caller's path.
- `api/__init__.py`: `CODEX_INSTRUCTIONS_FILE = True`, beside `CODEX_RESUME`, in the
  docstring and in `__all__`. No interface number is raised, as for `CODEX_RESUME`.
- `README.md`, `docs/adapters.md`, `CHANGELOG.md`.

launcher:

- `compose/codex.py`: in `host` mode the composer puts the seat's instructions (already
  joined with fleet's text for a lead) in `Composition.instructions_file`, the run file
  `<runs>/<request id>.codex.md`, and passes `--instructions-file` on the host's line,
  or on comms' wrapper's line for a launch with a comms name. A named launch does so
  only where `Context.comms_codex_instructions` is true. The launch then records
  `instructions_hosted = true` in its values. Every compose first takes the key out of
  the values it was given and sets it again only when it passes the file (L31).
  `carries_instructions(values, ctx)` answers the same question for the join.
- `compose/__init__.py`: the context's `comms_codex_instructions`, read from comms;
  B3's join and stamp now cover a Codex launch that carries its instructions this way,
  so a Codex lead gets fleet's text first in the file and the `instructions` stamp. A
  Codex host launch's file does not count as a file that carries the writing rules.
- `compose/common.py`: `Context.comms_codex_instructions`, `INSTRUCTIONS_HOSTED`,
  `CODEX_INSTRUCTIONS_SUFFIX`, `codex_instructions_path`.
- `listen_codex.py`: `held_text` leaves the instructions out of the start row for a
  launch whose values hold `instructions_hosted` true. A launch without the key, stored
  before the change or composed onto an older comms, gets them from the row as before.
- `presets.py`: `comms_codex_instructions()`; the check's warning at 4,500 characters is
  given only where the instructions stay in the start row.
- `start_preview.py`: the start count shows the instructions as a part of their own on
  the `launch` route (never cut), note `its instructions`, and the start row's part as
  `its name`. A launch on the old way keeps the one part `its name and instructions`.
- `targets.py`: the `.codex.md` suffix joins `RUN_FILES`, so the sweep removes the file
  with the launch's other run files.
- `module.py` (the words of the turns link), `README.md`, `CHANGELOG.md`.

### Tests

New: `packages/launcher/tests/test_codex_instructions.py` (32 cases). Changed:
`packages/launcher/tests/test_lead_fleet.py`, `packages/launcher/tests/test_start_preview.py`,
`packages/comms/tests/test_codex_wrapper.py`, `packages/comms/tests/test_start_text_off.py`,
`packages/comms/tests/test_api.py`.

What they hold, against the design's list:

- A named and an unnamed Codex launch under the host, made through the launcher's own
  resolve, carry the seat's instructions whole in the host's instructions file (a
  31,000-character text, its last line included) and not in the start row, at startup,
  resume, clear and compaction; the row still holds the identity block and the launch
  lines and is under 600 characters.
- comms' own text comes first in the wrapper's file: by the write step alone (which the
  Windows path calls), by a real launch over a stand-in host, and read back with turns'
  own parser.
- A Codex lead, named or not, has fleet's whole text first in the file and the
  `instructions` stamp; with 30 made-up modules every line arrives and the start count
  holds the text once, uncut.
- With a comms that lacks the flag a named launch is as before: no file, no flag, no
  key, the argv, values and stamps otherwise equal, the instructions in the start row,
  a lead's stamp `1` and fleet never asked for its text.
- A launch stored before the change (no key in its values) gets its instructions from
  the start row, read again at each start.
- L31: a launch stored with the key, relaunched or resumed where comms lacks the flag,
  passes no file, has the key taken out, and has its instructions in the start row.
  The other way round, a launch stored without the key and replayed now takes the file.
- The run file is written 0600 by the launch, not by a preview, and is swept.
- The preset check: no ceiling warning where the host takes the instructions; the
  warning stays for a named seat on an older comms and where the host can't start.

Five existing tests pinned the instructions in the start row and were changed to the
new way. One of them, `test_codex_preserves_the_childs_kept_text_and_the_seats_share`,
needed its made-up child text 242 characters longer to keep its squeeze, since the
seat's 240 characters and their blank line are no longer in the row.

Runs, all in this sandbox (4 cores, `-n 2`, one run at a time), all on the committed
tree unless said:

| run | result |
|---|---|
| comms, whole suite | 8,905 passed, 76 skipped, 772 s |
| launcher, whole suite | 14,711 passed, 14 skipped, 593 s, one warning (pytest's return-value warning in `test_relaunch.py::test_env`, which B3's report names too) |
| `test_codex_instructions.py` after the last edit to it | 32 passed |
| the three wrapper tests that wait on a process, five times | 3 passed, five times of five |
| comms, `-m browser`, Chromium | 135 passed, 453 s |
| launcher, `-m browser`, Chromium, part 1 of 2 | 311 passed, 977 s (the first 18 `test_browser_*.py` files by name) |
| launcher, `-m browser`, Chromium, part 2 of 2 | 235 passed, 716 s (the other 18) |

The whole suites ran before one edit: a launcher test imported `moxi_comms` directly,
which the lint step refuses, and now reads `presets.comms_api()`. Only that test file
was run again after it (32 passed); no source changed.

No test is red here, so nothing is red at the base that I know of. The base's suites
were not run apart.

### Checks

- `moxi-dev check --static`: exit 0 (refs, names, ruff, release, pronouns, machine,
  times, reads, starts pass).
- `moxi-dev check --only lint packages/comms packages/launcher`: first run failed on the
  import above; pass after the fix.
- `moxi-dev check --only names packages/comms packages/launcher` and `ruff check` on both
  packages before the commit: pass. `git diff --check`: clean.
- The scoped check in the cloud (`moxi rounds check`) was not run: it is the queue's.

### Test files for the queue

Changed or new: `packages/launcher/tests/test_codex_instructions.py`,
`packages/launcher/tests/test_lead_fleet.py`, `packages/launcher/tests/test_start_preview.py`,
`packages/comms/tests/test_codex_wrapper.py`, `packages/comms/tests/test_start_text_off.py`,
`packages/comms/tests/test_api.py`.

No test outside comms and the launcher names `CODEX_RESUME`, `CODEX_INSTRUCTIONS_FILE`,
`comms_codex_resume` or `instructions_hosted`:

```sh
rg -n 'CODEX_RESUME|CODEX_INSTRUCTIONS_FILE|comms_codex_|instructions_hosted|its name and instructions' packages/*/tests -g '*.py' -g '!packages/comms/**' -g '!packages/launcher/**'
```

### What the next builder must know

- The live check is not done. Nothing in the READMEs states as a fact what only it can
  show; those lines are under "Not established" (listed in the Hand-in).
- No length limit is known, so no launch warns of one and nothing is shortened. If the
  live check finds that Codex cuts or refuses the text, the stage stops, as the note
  says.
- The key is `instructions_hosted` in the launch's stored values
  (`compose.common.INSTRUCTIONS_HOSTED`). It is not on `_NOT_REPLAYED`: a replay copies
  it and the composer sets or removes it, which the replay tests hold.
- The run file holds the seat's instructions alone (fleet's text first for a lead),
  ending in one newline. The identity block and launch lines are not in it.

## Decisions the design left open

Each with its weight and whether it forecloses anything.

1. **The seat's own instructions file is now read once per compose.** Minor to major,
   depending on use: this is the one that changes behaviour a person may notice. The
   start row read `instructions_file` again at every start and clear, so an edit showed
   at the next clear. The host is given the text once, so an edit now shows at the next
   launch, relaunch or resume. The design says this of fleet's list ("refreshed at every
   clear; that is given up") and not of the seat's own file, but it follows from the
   channel: the host reads its file once. It forecloses nothing; a refresh at a clear
   would need the host to read the file again. It is the second point of "For the
   operator" below, in its wider form. The README and the changelog say it.
2. **The key's name and place**: `instructions_hosted`, in the stored values, set or
   removed by the composer and not dropped by the replay. Minor. Forecloses nothing.
3. **The run file**: `<runs>/<request id>.codex.md`, the instructions alone. Minor.
4. **`targets.py` joins the stage** (one more file than the lists name): without it the
   new run file, which holds a seat's text, was never swept. Minor. While there I saw
   that OpenCode's `.opencode.md` and `.opencode.json` run files are not on `RUN_FILES`
   either; I left that as it is and report it.
5. **`start_preview.py` joins the stage**: the start count's `about` column now reads
   `its instructions` and `its name` for a Codex launch on the new way. Two parts with
   one note could not stand (the parts are told apart by their note). Minor, visible in
   `preview` and on the page. Forecloses nothing.
6. **The writing skill's rules stay in the start row.** The design names only the
   seat's instructions. With the instructions out of the row the seat is smaller, so
   the main writing page fits there more often than before. Minor.
7. **The preset check** drops the 4,500 warning only where it can tell the launch takes
   the new way: turns installed, the host able to start, and no comms name or a comms
   with the flag. It does not work out a headless launch on a system with no Unix
   sockets, which runs as `codex exec` and carries no instructions at all (the composer
   warns of that at the launch). Minor.
8. **comms**: an unreadable F refuses the launch at the plan (exit 2); a roster launch
   refuses the flag; `--headless` takes it. `docs/adapters.md` was updated too. Minor.
9. **No interface number raised in comms**: the launcher asks the constant, as it does
   `CODEX_RESUME`. Minor. Forecloses nothing.
10. **No warning past a length and no shortening**: built as told. If a limit is found
    that still lets the whole text through, the warning and both READMEs' lines are
    still to write.

Not decisions of mine, but to be known:

- **fleet's README is now untrue for Codex.** Under "Where the text arrives" it says:
  "Codex under turns' host currently gets its lead text in fleet's start row. A later
  launcher and comms release will carry the full text in the thread's developer
  instructions. Older versions use the start row." After this change a Codex lead under
  the host gets the text in the developer instructions, unless it has a comms name and
  comms' wrapper takes no file. I did not touch fleet, as the note says.
- The launcher's README says the host gives the developer instructions "when it starts,
  resumes or forks a thread". That is read from turns' code
  (`codex_protocol.start_thread_params`, `resume_params`, `fork_params`), not seen live.
  A clear is a new thread's start there. What Codex does with them is the live check's.
- No switch was added: nothing is off by default and nothing needs a step after
  landing. No deploy step, no config, preset or database change.
- What I decided without the skills the brief names: the commit follows
  `CONTRIBUTING.md` and the repo's log (a `package: subject` line and a plain body), with
  no trailers and no Commit-Check line, since `moxi repo rules` is not here; and the
  public names were chosen by `CONTRIBUTING.md`'s naming rules without the
  module-shaping skill (`CODEX_INSTRUCTIONS_FILE` beside `CODEX_RESUME`, the flag spelt
  as the host's and the OpenCode wrapper's, a bool that reads as a state).

## The cloud session

The notes copy:

- It was at `/home/user/moxi-notes`, beside the checkout `/home/user/moxi`. `du -sh`:
  726M. Files: 34,821 (`git ls-files`, and the same count on disk outside `.git`).
- How long its clone took can't be told from here: its `.git` folder was made at
  05:12:17Z and its last fetch and checkout are stamped 09:27:20Z to 09:27:22Z, five
  seconds before my first command.
- Files of it I read, all in `notes/designs/fleet-lead-public`: `cloud-prompt-b4.md`,
  `brief-b4-build-1.md`, `base-b4-1.md`, `note-b4.md`, `lead-notes.md` (whole);
  `design.md` (section 10 whole, "Not built", and the block's B4, E3, R10 entries);
  `b3-build.md` (its first 70 lines and its headings); `brief-b4-live-pass.md` (its
  section "The live pass" only, for the shape of what is left); `slices-b4.txt`.
- Files I was sent to that were not there: none. `facts-agent-file.md`, which the design
  cites, is there; I did not open it, and read turns' and comms' code in its place.

What this session could not do that a builder on the lead's computer does:

- The rounds commands (claim, next, check, merge-target, finish, switch): no round
  store. No switch was needed, so none is written here in place of the command.
- The live check: no Codex, no sign-in, and no harness may be started.
- The test machines: no mini-2, no mac-1, no `moxi remote run`. Windows and macOS runs
  are owed.
- Firefox and WebKit, a render set, and a look at a render test's picture.
- The commit step: no `moxi repo rules`, so no Commit-Check line.
- Skills: neither the commit skill nor module-shaping is here.

What I had to install or work around:

- The sandbox steps of the prompt (uv's `native-tls`, the `checker` user, uv and the CA
  bundle copied, `tini`): 6 s.
- Chromium: Playwright asks for revision 1248 and this place has 1243. I linked
  `chromium-1248`, `chromium_headless_shell-1248` and `ffmpeg-1013` under
  `/home/checker/.cache/ms-playwright` to the installed ones: under a minute. The
  browser tests passed on it.
- uv rebuilt the workspace's packages at the start of most runs (the checkout changes
  owner between an edit and a run): about 5 to 25 s a run.
- A foreground command here was moved to the background after 120 s, not 600 s, so the
  whole suites, the static check, the lint and the browser runs went detached with a
  log under `/home/checker`, one at a time.

Times (UTC):

- First command: 2026-12-29 09:27:25.
- Push of the build's commit: 10:16:48.
- Last push: the push of this report, which follows the commit made right after 10:55:02; this file can't hold its own push time, and the final message of the session gives the tip.
- Test and check runs took about 72 of the 89 minutes of wall time up to this line: the two whole suites 23 minutes, the three Chromium browser runs 36, the static check and the two lint runs 7, the smaller runs about 6.

Token count:

Taken at 10:55:02 UTC from this session's transcript, the one `.jsonl` under
`/root/.claude/projects`, summing the usage of each assistant record once per message id:

- input_tokens: 188
- cache_read_input_tokens: 21,374,714
- cache_creation_input_tokens: 277,545
- output_tokens: 78,585
- requests: 99

The requests made after that minute (this report's commit and push, and the final
message) are not in the figures.

## For the operator

The lead's note asks for these two points by name. Both are built as written.

1. **Every Codex seat now gets its seat file another way, not only the lead.** Under
   turns' Codex host a Codex seat's instructions are given to Codex as the thread's
   developer instructions, and are no longer part of the start text. The start text
   keeps the identity block and the launch lines. This holds with or without a comms
   name.
2. **The package list is made at launch, relaunch or resume, no longer at every
   clear.** A Codex lead's list of installed modules is the one read when the launch
   was composed; `moxi fleet show` prints the current one. The same holds for the seat
   file itself: an edit to it shows at the next launch, relaunch or resume.

## Hand-in

state: left
left: the live check with its one compaction. Not tried here. Steps, as the design (section 10, B4) and the note give them: on a machine where turns' Codex host starts, on this branch, make a throwaway home with every module installed and a throwaway CODEX_HOME; launch one named Codex lead there (a made-up seat with `lead_fleet` on and a comms name, so the launch goes through `moxi comms codex --name N ... --instructions-file <runs>/<request id>.codex.md`); have the seat read back the role, the five paths and one line for every installed module; say how many characters the wrapper's instructions file held and have the seat repeat a line from its end; then make one real compaction and ask again (L34: does Codex keep developer instructions over a compaction); and on an unnamed launch look once whether the host's developerInstructions replaces `developer_instructions` in the user's own Codex config (L35). THE STOP: if Codex cuts or refuses the text, stop, shorten nothing, report how many characters arrived and where it was cut or what it answered, and end with `state: blocked: Codex takes N characters of developer instructions`.
left: a limit, if the live check finds one that still lets the whole text through: state it in both READMEs and make the launch warn past it. No warning is built.
left: `packages/launcher/README.md`, heading "Presets", paragraph "A Codex seat's instructions", list "Not established", line 1: how long a text Codex takes as developer instructions.
left: `packages/launcher/README.md`, heading "Presets", paragraph "A Codex seat's instructions", list "Not established", line 2: whether Codex keeps developer instructions over a compaction.
left: `packages/launcher/README.md`, heading "Presets", paragraph "A Codex seat's instructions", list "Not established", line 3: whether the host's developer instructions replace a `developer_instructions` in the user's own Codex config on a launch without a comms name.
left: `packages/launcher/README.md`, heading "Optional links", the paragraph on fleet and Codex: "Whether Codex keeps developer instructions over a compaction is not established."
left: `packages/comms/README.md`, heading "Other agents (experimental)", the Codex item: "Not established: how long a text Codex takes as developer instructions (the wrapper checks no limit), and whether Codex keeps them over a compaction."
left: `packages/fleet/README.md`, heading "Where the text arrives": its Codex paragraph is untrue after this change. Not touched here (the stage is comms and the launcher); it needs the lead's word.
owed: Windows (mini-2, PowerShell), the changed test files: `uv run --locked python -m pytest packages/launcher/tests/test_codex_instructions.py packages/launcher/tests/test_lead_fleet.py packages/launcher/tests/test_start_preview.py -q -n 2` and, as a run of its own, `uv run --locked python -m pytest packages/comms/tests/test_codex_wrapper.py packages/comms/tests/test_start_text_off.py packages/comms/tests/test_api.py -q -n 2`
owed: macOS (mac-1), the same two commands: `uv run --locked python -m pytest packages/launcher/tests/test_codex_instructions.py packages/launcher/tests/test_lead_fleet.py packages/launcher/tests/test_start_preview.py -q -n 2` and `uv run --locked python -m pytest packages/comms/tests/test_codex_wrapper.py packages/comms/tests/test_start_text_off.py packages/comms/tests/test_api.py -q -n 2`
owed: Firefox and WebKit runs of the touched packages' browser tests: `uv run --locked python -m pytest packages/launcher/tests -m browser --ui-browser firefox -q -n 2`, `uv run --locked python -m pytest packages/comms/tests -m browser --ui-browser firefox -q -n 2`, and the same two with `--ui-browser webkit`
owed: the render set at the tip (the round's own step, `moxi rounds render`, run as the lead's computer runs it) and a look at the pictures the render tests write. The render tests themselves ran here in Chromium with the browser tests; no page file (`web/`, `page.py`, `pagehandlers.py`) changed in this stage, so no render test was added.
owed: the scoped check in the cloud: `moxi rounds check moxi/fleet-lead-public B4 --wait`, by the lead or the queue.
owed: the commit's Commit-Check line: `moxi repo rules` was not here, and the commit carries no trailer.

The stage's code, tests, READMEs and changelogs are in one commit,
`2082fa1039f9f3cd304e9291e326f02ee643c874`, on `claude/cloud-build-flp-b4`. Nothing of
the slice is in the tree uncommitted. What is left is the live check and what follows
from it; a builder on the lead's computer runs it on this branch. I did not run
`moxi rounds finish` or any rounds command.
