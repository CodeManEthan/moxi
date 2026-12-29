# Build report: stage B3, the two read-only pieces `/previous` will call

Branch `claude/cloud-build-rap-b3`. It started at
`28d2b10647c3db8e23ae259121f6f2938d23d3fe` (the base the scheduled prompt gave in place of
`b67bffa3c1`; it differs from `b67bffa3c1` only in `.github/workflows/ci.yml` and
`packages/moxi-dev/tests/test_workflows.py`). Both slices are built, committed and pushed.

## Slice 1: `moxi launcher previous [--json]`

Commit `24d97422` ("launcher: previous prints the session this one replaced").

**What it built.**

- `packages/launcher/src/moxi_launcher/previous.py` (new): `replaced(conn, row, session_id)`
  reads the answer from the launch log, and `of_caller()` is the verb's body. It finds the
  caller with `target.caller`, the function `relaunch --self` uses, so a session the
  launcher does not know is refused in the same words (`not-launched`, exit 3, same hint).
  It writes nothing.
- The rule, in order: (1) the launch has an earlier session id and the caller's current id
  is the launch's newest: the id first seen just before it (`store.session_ids`); (2) else
  the launch's row names a launch in `relaunch_of`: the newest id of that launch, or that
  row's own `session_id` when it has no `session_ids` rows; (3) else none. No run is read,
  so the answer is the same while the relaunch's run is open and after runs are pruned.
- None is exit 0 with one line that starts `no previous session:`. `--json` prints
  `outcome` (`found` or `none`), `session_id` (null for none), `how` (`earlier-id` or
  `relaunch`), `request_id` (the launch that held the answer), `reason` (`resumed` or null)
  and `current_session_id`.
- `target.caller` gained a keyword `slot` (default true, as before); `previous` passes
  false, so slots is not asked and a busy slots can't refuse a read.
- `cli.py`: the verb, its parser, its line in the usage block and the docstring; `VERBS`
  entry at its sorted place.
- README: a **Previous** part under "Acting on launched sessions" and a row in the
  Commands table. CHANGELOG: one bullet under Unreleased.

**Tests** (new file `packages/launcher/tests/test_previous.py`, 17 tests; one line added
to the verb set in `tests/test_cli.py`): a fresh launch; a relaunched launch (the old
launch's last id, after a clear of its own); a cleared launch; a relaunched launch that was
then cleared (answers what was cleared); two clears; the run that made the launch still
open; old runs pruned (`store.prune`, then `made_by` is None); a replaced launch known by
no id; a session resumed back to an older id; an id the launch never recorded; a launch
made by a resume, before and after a clear; slots not asked; the refusal compared with
`relaunch --self`'s, in the library and through the command; the command's text and JSON;
none as exit 0. Every library case also asserts the connection made no write.

**Runs** (all as the sandbox user, `-n 2`):

- `uv run --locked python -m pytest packages/launcher/tests -q -n 2`: 14686 passed, 14
  skipped, 780.78 s.
- Chromium, `-m browser`, in three parts by file (files 1 to 11, 12 to 23, 24 to 35 of
  `tests/test_browser_*.py` in name order): 169 passed (842.50 s), 212 passed (880.72 s),
  157 passed (535.00 s). No browser test is outside those files (a fourth run that left
  them out collected none).
- `moxi-dev check --only names|refs|pronouns|machine|starts packages/launcher`: each exit
  0. `ruff check` on the five touched Python files: passes.

**What the next slice must know.** Nothing of slice 1 is used by slice 2.

## Slice 2: `moxi sessions read --before-position POSITION`

Commit `931e83e0` ("sessions: read pages back from a position").

**What it built.**

- `view.last(source, turns, redact, *, outputs, before=None)` hands `before` to
  `read.window`. `view.Shown` gained two fields: `before` (the position asked for) and
  `position` (`Window.before`: where the rows start, the value to hand back; None when no
  turn is earlier). A read from a position has `later` true.
- `cli.py`: `--before-position POSITION`, in the same exclusive group as `--around` and
  `--all`. The text form prints `position: POSITION` on its own line right after the
  `showing:` line whenever the read left earlier turns out (also for a plain read of the
  last turns), and no such line when the read reached the start. `--json` has `position`
  and `before_position`. The `showing:` line of a paged read says `up to N turns before
  position P`.
- The position is passed as printed: a whole number (byte offset) for a session file, a
  message id for OpenCode. One that does not parse, or an OpenCode id that names no
  message of the session, is refused with exit 2 and a line that starts `moxi sessions
  read: --before-position`. `--turns` keeps its default, its meaning and its 1 to 50
  bound.
- README (the command's entry and the `--json` paragraph), the CLI docstring, CHANGELOG.

**Tests** (`packages/sessions/tests/test_sessions_read.py`, 19 new cases with their
parameters): text paging and JSON paging through every turn once for Claude, Codex and
OpenCode, each read given the position the one before printed; no position on a
whole-session read or with `--all`; position `0`; `--turns` bounds with a position; seven
refusals; the flag with `--all` and with `--around`; `view.last` taking its own position
back.

**Runs:**

- `uv run --locked python -m pytest packages/sessions/tests -q -n 2`: 3255 passed, 13
  skipped, 87.75 s.
- Chromium, `-m browser`, two parts by file (files 1 to 14, 15 to 29): 275 passed, 2
  skipped (641.83 s); 182 passed, 22 skipped (504.77 s). The runs were quiet (`-q`), so
  the skips' reasons were not printed; I did not run them again to read them. No browser
  test is outside those files.
- `moxi-dev check --only names|refs|pronouns|machine|times|starts packages/sessions`: each
  exit 0. `ruff check` on the three touched files: passes.

## Before hand-in, at the tip `931e83e0`

- `uv run --locked moxi-dev check --static`: exit 0 (`tags pass | refs pass | names pass |
  ruff pass | release pass | pronouns pass | machine pass | times pass | reads pass |
  starts pass`), 250.9 s. It can't take `--base`, so it compared with this clone's `main`.
- `uv run --locked moxi-dev check --only lint packages/launcher packages/sessions`:
  `sync pass | lint pass | exit 0`.
- No test I added waits on time, a process or a socket, so there were no five repeats.
- No red test, at the tip or before; nothing was compared with the base.
- No suite was run twice.
- One thing out of order: I wrote slice 2's source edits (`view.py`, `cli.py` of sessions)
  while slice 1's launcher unit suite was running, before slice 1 was committed. They were
  not staged into slice 1's commit, and no sessions test ran until slice 1 was pushed. The
  launcher unit run therefore had those two uncommitted sessions files in the tree for
  part of its time; the launcher browser parts ran after, with them complete.

## Decisions the design left open

1. **What a resumed launch gets (the lead's question).** The store cannot tell which id
   was current just before a resume. `session_ids` holds each id of a launch once, with
   the time it was first seen; a return to an id already there writes nothing, and no
   event records a change of id. So:
   - The caller's current id is its launch's newest first-seen id: the answer is the id
     first seen just before it. This is every clear.
   - The current id is an older id of its launch (a `/resume` inside the session), or an
     id the launch never recorded: **none**, `reason` `resumed`. Step 2 is not asked,
     because the launch before this one is not what that session replaced.
   - A launch made by `moxi launcher resume` or restore (`resume_of`, no `relaunch_of`)
     holds the resumed id alone: **none**, until it is cleared; then the resumed id.
   - **One case still answers by first-seen order though it may be wrong:** a resume back
     to an older id and then a `/clear`. The new id is the newest, so the verb answers the
     id first seen before it, which is the one left by the resume and not the one cleared.
     The log has nothing that tells this from a plain clear. The same holds in step 2 when
     the replaced launch had been resumed back to an older id before its relaunch: the
     answer is its newest first-seen id. Refusing these would mean answering none for
     every launch with three or more ids, so I left them and say so in the README.
   - What it would take: one stored fact per change of id (the id left and the id taken,
     with the time), written where the ready recorder learns an id
     (`listen_ready._record`); for step 2 alone, the relaunch run's own `session_id` says
     it while the run is on record. I added no column, table or event.
   - Weight: minor (the design check's L23). Forecloses nothing: the JSON keys stay as
     they are if the store later learns the order.
2. **`--json` for none.** The lead's note says "an empty answer". I print the object with
   `"outcome": "none"` and `"session_id": null`, not `{}`, since every launcher verb's
   JSON carries its outcome word. Weight: small. B4 must test `session_id`, not emptiness.
3. **Names** (decided from CONTRIBUTING.md, with no skill): the module and function
   `previous.of_caller` and `previous.replaced` (reads, named as reads); JSON keys
   `session_id`, `how`, `request_id`, `reason`, `current_session_id`; the flag
   `--before-position POSITION` and JSON keys `position` and `before_position`. I did not
   name the flag `--before`, though the reader and the page call the argument `before`:
   the launcher's `--before` takes a time, and the rules say a name means one thing and a
   position is `position`. Weight: small, but public; renaming after B4 uses it costs a
   plugin change.
4. **The `position:` line is printed by every read of the last turns that leaves earlier
   ones out**, not only by a read given a position: the first page needs it. This adds one
   line to the default text output of `moxi sessions read`. No code in the repository
   parses that output (searched for `showing: `).
5. **`mode` stays `last`** for a paged read, with `later` true and `before_position` set.
   No new mode word, so a reader of the JSON that switches on `mode` is not broken.
6. **`target.caller(slot=False)`** is new surface inside the launcher (one keyword). Without
   it `previous` could be refused `slots-busy` for a read that needs no slot.
7. **No sessions interface number was added.** The change is a CLI flag and two fields of
   `view.Shown`; `view` is not in sessions' API module.
8. **No render test was added**: neither slice changes a page's files.

No setting, limit, default or stored data was added, so there is no switch to record and
no question for the operator.

## Deploy steps for the lead

None: no config, preset or database change.

## The cloud session

**The notes copy.** At `/home/user/moxi-notes`, beside `/home/user/moxi`. 718M (`du -sh`,
`.git` 145M of it), 34259 files. The clone was in the session's image from 2026-12-28
06:00:07 to 06:00:13 UTC (about 6 s by its files' times) and was brought up to date at
session start, 2026-12-29 03:41:00 to 03:41:08 UTC (about 8 s). Read from
`notes/designs/relaunch-and-previous/`: `cloud-prompt-b3.md`, `brief-b3-build-1.md` and
`base-b3-1.md` whole; `lead-notes.md` whole; from `facts.md`, `design-verify-1.md`,
`design-verify-2.md`, `design-verify-3.md` and `round-note.md` the lines on F56, F57, F64,
L4, L15, L23, L24 and B3. No file I was sent to was missing. The brief names a build
report `b3-build.md` of earlier slices; there was none and none was due (no slice was
committed before mine).

**The base.** `refs/heads/ci/queue-b67bffa3c1a2-1091` was gone ("couldn't find remote
ref"). `refs/heads/ci/queue-28d2b10647c3-1092` was fetched (its tip is `885ed1f6`); it
holds `28d2b10647`, and the branch was made at `28d2b10647` itself.

**What this session could not do that a builder on the lead's computer does.**

- The rounds commands (claim, next, check, merge-target, finish, switch): not run; there
  was no switch to record.
- The test machines: no Windows run, no macOS run (owed below).
- The commit step: no `moxi repo rules`, no Commit-Check trailer; plain messages ending in
  `[skip ci]`, under this place's own git identity.
- Skills: none here. The names were decided from CONTRIBUTING.md (decision 3); the
  module-shaping skill was not read.
- Firefox and WebKit runs, a render set and a look at a render picture: not made.

**What I had to install or work around.**

- `native-tls = true` in `/etc/uv/uv.toml`, the user `checker`, uv and the CA bundle
  copied, `apt-get install tini`: about 1 minute together.
- Playwright wants Chromium revision 1248; the image has 1243. Symlinked
  `chromium-1248`, `chromium_headless_shell-1248` and `ffmpeg-1013` under
  `/home/checker/.cache/ms-playwright` to the 1243 and 1011 folders: about 1 minute. Every
  browser test ran on that older Chromium.
- `moxi-dev check --static --base REV` is refused (the two can't be combined): 20 s lost,
  run again without `--base`.
- Runs longer than 10 minutes were started detached with their logs under
  `/home/checker/logs` and waited on. Nothing of mine was running when I ended (checked
  with `ps -u checker`).

**Times (UTC, 2026-12-29).** First command 03:41:11. Slice 1 pushed 04:04:09, slice 2
pushed 04:24:37; the last push is this report's (see the final message). Test and check
runs took about 79 minutes of the wall time: launcher unit 13:00, launcher Chromium
37:37, sessions unit 1:28, sessions Chromium 19:05, the static check 4:11, the small runs
and step checks about 4.

**Tokens.** From `/root/.claude/projects/-home-user/5aac32da-db03-58c5-ac60-a9d04411fdf6.jsonl`,
summed once per message id, taken at 05:12:57 UTC (before this report was written, so the
last few requests are not in it): input 153; cache read 14,408,018; cache creation
214,065; output 52,842; 81 requests.

## Hand-in

state: done
left: none
owed: Windows, the changed test files: `uv run --locked python -m pytest packages/launcher/tests/test_previous.py packages/launcher/tests/test_cli.py -q -n 2`
owed: Windows, the changed test file of sessions, in a run of its own: `uv run --locked python -m pytest packages/sessions/tests/test_sessions_read.py -q -n 2`
owed: macOS, the changed test files: `uv run --locked python -m pytest packages/launcher/tests/test_previous.py packages/launcher/tests/test_cli.py -q -n 2`
owed: macOS, the changed test file of sessions, in a run of its own: `uv run --locked python -m pytest packages/sessions/tests/test_sessions_read.py -q -n 2`
owed: Firefox and WebKit, launcher's browser tests: `uv run --locked python -m pytest packages/launcher/tests -m browser -q -n 2 --browser firefox --browser webkit`
owed: Firefox and WebKit, sessions' browser tests: `uv run --locked python -m pytest packages/sessions/tests -m browser -q -n 2 --browser firefox --browser webkit`
owed: the render set at the tip, and a look at its pictures (no page file changed; the render step is the round's own)
owed: the scoped check of the tip in the cloud (`moxi rounds check moxi/relaunch-and-previous B3 --wait`), sent by the lead or the queue
owed: the lead's read of decision 1 (what a resumed launch gets) and of the names in decision 3 before B4 uses them

Both slices are built in the brief's order: slice 1 in `24d97422`, slice 2 in `931e83e0`,
on `claude/cloud-build-rap-b3`, which started at `28d2b10647`. The tree holds nothing
uncommitted but this report. The two Firefox and WebKit commands are written from the
brief's wording; I could not check the `--browser` option's spelling against this repo's
browser kit, so read the ui package's README before running them. The commits carry no
Commit-Check trailer and end in `[skip ci]`; the finish is the lead's to queue.
