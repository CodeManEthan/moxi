# B1 build: four small fixes of loadout

Round moxi/fixes-loadout-1, stage B1, role build. This file stands in for `b1-build.md`
of the round folder: the build ran in a cloud session, which writes nothing to the notes.

- Branch `claude/cloud-build-fxl1-b1`, from the base `a9fd9aa19d87db055505f0c1fcf971290074dc2d`.
- Tip of the work: `55a29ac7` (the report's own commit comes after it).
- All four fixes are made. None is left out, none is half made.

## Slice 1: B1, every fix of small-fixes.md

### The fixes, one line each

| Fix | Result | Commit |
|---|---|---|
| loadout-ok-row-hidden-by-groks-switch | made | `3c1632a3`, with a correction in `55a29ac7` |
| loadout-project-off-row-misses-the-users-copy | made | `cacfa294` |
| loadout-ok-row-hidden-by-a-projects-raw-file | made | `f26cc8f6` |
| loadout-shelf-only-and-not-for-the-same-tool | made, and it changes one more note than the one the fix shows (see the decisions) | `677dad2d` |

### What each commit built

**`3c1632a3` loadout: say on an ok row which line of Grok's hides the item.**
`install.py` gets a pass over the rows, `_hidden_ok`, run after `_borrowed_off` in both
`status` and `install`. A skill or agent row for Grok in state `ok` keeps its state and
gets a reason when Grok's `config.toml` holds the item's name in `disabled` under
`[skills]`, or `false` for it under `[subagents.toggle]`. The reason names the line and
says to remove it. It holds for the user's rows and a project's. Nothing is said while
the file can't be read. Loadout only reads the file.

**`cacfa294` loadout: name the user's shared copy on a project's off skill row.**
`borrowed.file_reasons` asks, for a project's row of Codex, OpenCode or Pi, the project's
locations and then the user's locations of the same table cell. Each file found is named
once, with the same sentence and the same switch hint as before. "In a trusted project"
stays on Pi's project files only. For Codex the project's `.codex/config.toml` can still
switch the user's file off by its path.

**`f26cc8f6` loadout: name the project whose raw file Grok takes before the user's.**
`borrowed.py` gets one public function, `grok_project_reason`. `install.py` calls it for
each user's `ok` skill or agent row for Grok, once per project of the loadout whose
section resolved. When the first file Grok takes in that project stands in a folder Grok
borrows (`.claude/agents`, `.claude/skills`, `.agents/skills`), the row names the project
and the file. For an agent it adds the existing warning on lost tool limits. A file in
the project's own `.grok` folder says nothing, nor does the same file reached through a
link, nor an item Grok's own switch already hides.

**`677dad2d` loadout: name a harness once in the shelf's note.**
`limitNote` in `shelf-model.ts` builds the three other halves first and leaves out of the
`only` half each harness they name. With none left, the `only` half is dropped. The
guard-server row reads `Not for Codex`. The built `page.js` and `build-stamp.txt` are
`npm run build`'s output.

**`55a29ac7` loadout: test the Grok row's harness and state one by one.**
The first fix compared `(r.harness, r.state)` with a tuple. `test_takes.py` refuses a
harness name in any tuple outside the table, and the whole-suite run found it. The pair
is now two plain comparisons. The first fix was already pushed, so this is a commit of
its own and not an amend.

### Files changed outside the ones the fixes name, and why

- `packages/loadout/CHANGELOG.md`, in each fix's commit: CONTRIBUTING.md asks for an
  entry with every change to a package.
- `packages/loadout/src/moxi_loadout/web/page.js` and `build-stamp.txt`: the committed
  build of the fourth fix's source. `npm run check` fails without them.
- `packages/loadout/web/test/shelf-model.test.mjs`: one assertion there pinned the old
  words `Claude Code and Codex only · Off for Codex`, and had to change. A new test of
  the rule sits beside it, because the browser test skips on Windows and macOS and this
  one runs there.

### Changed test files, for the runs on Windows and macOS

- `packages/loadout/tests/test_borrowed.py`
- `packages/loadout/tests/test_browser_shelf.py` (skips off Linux by its own mark)
- `packages/loadout/web/test/shelf-model.test.mjs`

### Tests

Every new test was run against the code without its fix and failed there.

| Test | Without the fix |
|---|---|
| `test_grok_ok_row_names_the_line_of_groks_that_hides_it` (4 cases) | 4 failed |
| `test_project_off_row_names_the_users_shared_copy` (3 cases) | 3 failed |
| `test_users_ok_agent_row_names_the_projects_raw_file_grok_runs`, `test_users_ok_skill_row_names_the_projects_copy_grok_reads` (2 cases) | 3 failed |
| `test_users_ok_skill_row_is_silent_when_the_project_holds_the_same_skill` | passes: it guards the silent case |
| `test_note_names_the_harness_an_item_is_not_for_once` (browser) | failed, with `Codex only · not for Codex` on the row |

Runs at the tip, all on Linux, at `-n 2`:

| Run | Result |
|---|---|
| `uv run --locked python -m pytest packages/loadout/tests -n 2 -q -p no:cacheprovider` | 2198 passed, 3 skipped, 134 s |
| the same with `-m browser` (Chromium, all five browser files, render tests among them) | 67 passed, 391 s |
| the new browser test alone, five times | 5 of 5 passed (11 to 20 s each) |
| `npm test --workspace packages/loadout/web` | 212 passed |
| `npm test --workspaces --if-present` (all 13 pages) | 3613 passed, 0 failed |
| `npm run check` | types and built files match |
| `moxi-dev check --only names packages/loadout`, before each commit | exit 0 |
| `ruff check` on each touched Python file, before each commit | passed |
| `moxi-dev check --static` | exit 0, every step passes, 324 s |
| `moxi-dev check --only lint packages/loadout` | lint pass, exit 0 |

- The three skips are the suite's own: no `pwsh` here, and two tests of Windows' long
  path form.
- The first whole run of the default tier had one red test, `test_takes.py::
  test_no_other_list_names_a_harness`. It was mine, not red at the base, and `55a29ac7`
  mends it. The default tier was run again after that commit because the code changed;
  the browser tier ran with the same change already in the tree.
- The browser tier ran before `55a29ac7` was committed but after its edit was in the
  tree, so it was not run again.
- No timed test failed on its bound.

### Owed: Windows and macOS

No run could be made there from this session. Each is owed, with its command from the
checkout's root:

- macOS: `moxi remote run --system-temp --env UV_PYTHON=3.12 mac-1 -- uv run --locked python -m pytest packages/loadout/tests/test_borrowed.py packages/loadout/tests/test_takes.py -n 2 -q -p no:cacheprovider`
- Windows: `moxi remote run mini-2 -- uv run --locked python -m pytest packages/loadout/tests/test_borrowed.py packages/loadout/tests/test_takes.py -n 2 -q -p no:cacheprovider`
- Both, for the note's rule: `npm ci` and then `npm test --workspace packages/loadout/web`

What could act otherwise there:

- On Windows loadout places skills as copies. Then the user's `ok` row does speak when a
  project holds the same skill for Claude, because the project's file is another file.
  `test_users_ok_skill_row_is_silent_when_the_project_holds_the_same_skill` allows both.
- The new tests compare paths as text inside reasons, as the older tests of that file do.

### The check

The whole check is the queue's. Nothing of it ran here beyond the lines above.

### What the next slice must know

There is no next slice. A later change to the rows should know that an `ok` skill or
agent row for Grok can now carry a reason.

## Decisions the fixes left open

1. **Where an `ok` row's reason shows.** Weight: medium. The first and third fix put
   their sentence in the row's reason, as their texts ask. That shows in
   `status --json`, in the row's own line, and, as the code reads (`itemfacts.py` and
   the lane in `page.ts`; no run here showed it), in the item pane's harness lane. Plain `moxi loadout status` lists no `ok` row, the opened item's
   table gives an `ok` row no "why" (`opened-model.ts`), and the doctor lists only off
   rows. Showing it there is a change of behaviour in files the fixes don't name, so it
   is left out. It forecloses nothing: the reason is on the row for any of them to read.
2. **Which switches the first fix reads.** Weight: small. Only the two lines the fix
   names. `[subagents] enabled = false`, `GROK_SUBAGENTS` and `[skills] ignore` also
   hide an item, and the `ok` row still says nothing of them. Forecloses nothing.
3. **What "raw file" means in the third fix.** Weight: small. A file in a folder Grok
   borrows in the project. A file by hand in the project's `.grok` folder also wins over
   the user's, and the row is silent on it, as the fix's text speaks of raw files only.
   Only projects of the loadout whose section resolved are asked. Forecloses nothing.
4. **The fourth fix changes a second note.** Weight: small. Its text says to leave the
   `only` half out "for tools the other halves already name". So an item listed for
   Claude Code and Codex and switched off for Codex now reads
   `Claude Code only · Off for Codex`, where it read
   `Claude Code and Codex only · Off for Codex`. A unit test pinned the old words and
   was changed to the new ones. If only the `not for` half was meant, `limitNote` takes
   one line to narrow.
5. **The second fix names both copies.** Weight: small. When the project and the user
   each hold a copy, the row names each, as a user's row already does for two folders.
6. **README.** Not changed: no fix names it and what it says stays true.
7. **Without the skills.** The commit skill and `moxi repo rules` are not here, so the
   commits carry no Commit-Check line and no trailer; each ends with `[skip ci]` as this
   session was told. The module-shaping skill is not here either. The one new public
   name, `borrowed.grok_project_reason`, follows CONTRIBUTING.md: its name says it
   reads, it is in `__all__` at its sorted place, and it is not added to `api.py`.

No switch was added. There is no deploy step.

## The cloud session

**The notes copy.**
- It was at `/home/user/moxi-notes`, beside the moxi checkout: 713M with `.git`, 570M
  without, 34,056 files without `.git` (its own export file says 34,055 and 2,726 left
  out).
- Its files are stamped 00:41 to 00:42 UTC and the task fired at 00:41:42, so the clone
  took under about 20 s. I can't tell more exactly.
- Read: in `notes/designs/fixes-loadout-1/`, `brief-b1-build-1.md`, `base-b1-1.md`,
  `lead-notes.md`, `round-note.md`, `slices-b1.txt`, `small-fixes.md` (the same text as
  the base holds) and the first 150 lines of `queue-fxl1-b1-vb1.md`. Also
  `moxi-notes-export.json`. In `notes/designs/loadout-every-harness/`, `b11-live-1.md`
  whole, the first 60 lines of `b11-live-2.md`, the first 45 of `b11-live-3.md`, and
  lines 860 to 875 and 920 to 932 of `lead-notes.md`.
- `notes/small-fixes.md` was searched for the four names and holds none of them; the
  round folder's own `small-fixes.md` is where they are.
- Not there: the round's `design.md` (or `versions/design-v*.md`), which the brief's
  line "then the frozen design" names. The lead note says `small-fixes.md` is the scope,
  so I went on without it.
- Not there: `b1-build.md` of this round. No slice was committed before, so nothing was
  missed.

**What this session could not do.**
- The rounds commands (claim, next, check, merge-target, finish, switch): none run.
- The test machines: no Windows or macOS run; both are owed above.
- The commit step: no `moxi repo rules`, no Commit-Check line.
- Skills: neither the commit skill nor module-shaping; CONTRIBUTING.md stood in.

**Installed or worked around.**
- uv's `native-tls` setting, the `checker` user, the certificate copy, tini: 8 s.
- `npm ci` for the web build and the Node tests: 2 s.
- Chromium: the lock's Playwright wants revision 1248 and this place has 1243. Links
  under `/home/checker/pw` named the older build as 1248, and
  `PLAYWRIGHT_BROWSERS_PATH` pointed there. Nothing was downloaded. About 1 minute. The
  browser results above are from Chromium 1243.
- The whole-suite runs went detached with their output in logs under `/home/checker`,
  and I waited on the logs. Nothing of mine is still running.
- Every `moxi-dev` run had HOME, MOXI_HOME, the XDG folders and MOXI_ANCHOR_HOME under
  `/home/checker/scratch/home`.

**Times (UTC, 2026-12-29).**
- First command: 00:42:03. Last push of the work: 01:14:25; the report's push follows.
- Test and check runs took about 24 of those 32 minutes.

**Tokens**, taken at 01:20:42 UTC from this session's transcript, each message id once:
- input_tokens 124
- cache_read_input_tokens 9,300,750
- cache_creation_input_tokens 172,140
- output_tokens 49,631
- requests 65

## Hand-in

state: done
left: none
owed: the Windows and macOS runs of the changed test files, with the commands above; the whole check; this report copied to the round folder as b1-build.md

All four fixes are built and pushed on `claude/cloud-build-fxl1-b1`, in the commits
`3c1632a3`, `cacfa294`, `f26cc8f6`, `677dad2d` and the correction `55a29ac7`. Nothing is
in the tree uncommitted. The commission says the builder finishes; I hand in all the
same, and the lead queues the finish. The first decision above is the one to read: the
new sentences on `ok` rows don't show in plain `status` text.
