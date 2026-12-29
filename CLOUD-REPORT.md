# Build B1 of moxi/fixes-loadout-2 (cloud session)

Branch `claude/cloud-build-fxl2-b1`, base 793369dd1c802ffcb6672ac7ac750dce69ff4c7e. This report is the
brief's `b1-build.md`, written here because the notes copy is read-only.

## Slice B1: the three small fixes of small-fixes.md

Commits, oldest first:

- `e065a4097` loadout: read Muse's project skill before Codex's copy is placed (fix 1)
- `fd453b1f7` loadout: choose the lens's harness in the shelf's Show select (fix 2)
- `1d34bea33` loadout: test Muse's missing row without a list of harness names (fix 1, follow-up)
- `a1dd3219d` loadout: show an ok row's reason in plain status and the opened table (fix 3)

### loadout-muse-row-missing-before-install-with-codex: made otherwise

- **Cause, read and run:** `_route_project_skills` sends Muse to the first folder in its
  discovery order (`.codex/skills`, then `.claude/skills`) that holds a copy **or** that
  another harness's want will place into. Before the first install, Codex's `.codex/skills/<name>`
  is planned but not there yet, so Muse's row named that missing folder. I first tried
  routing Muse past a planned copy that doesn't exist yet. That fixed status but broke the
  install's own output: the install's rows come from the plan made before the writes, so the
  first install then named `.claude/skills` and not `.codex/skills`. I put that version back.
- **Made:** a row-level read in `planner.read_project_skill`, which status and install
  both already apply to their rows. A Muse skill row that is `missing` is read as Muse
  reads it now. If a folder Muse goes through (other than the row's own target) holds the
  project's own copy (`_project_copy`, needing a description), the row is `ok` at that copy
  with `muse reads this project skill at <path>`. If Muse's own switch hides it, the row is
  `off` with that switch's reason. The plan, the routing and the writes are unchanged. Codex
  stays `missing`. From the first install on, the row names `.codex/skills` as before.
- **Follow-up commit `1d34bea33`:** the first commit's condition compared a tuple that held
  `"muse"`. `test_takes.py::test_no_other_list_names_a_harness` refuses that outside the
  table, and the whole-suite run found it after fix 1 was pushed. The follow-up compares the
  fields one by one, with the same logic. This means fix 1 is two commits, not one; I don't
  amend pushed commits.
- **Test:** `test_harness_muse.py::test_project_held_skill_survives_disable_remove_and_uninstall`,
  case `(".claude", ("codex", "muse"), ())`. Before the install it now wants Muse `ok` at
  `.claude/skills/review` with its reason, and Codex `missing` at `.codex/skills/review`. It
  checks state, target and reason together. It fails without the fix (Muse read `missing`).
- **Other file:** `packages/loadout/CHANGELOG.md`, one line. The repo puts a line under
  Unreleased for each change a user can see.

### loadout-show-select-reads-all-under-a-harness-lens: made

- **Cause, run:** in Chromium, opening `show/codex` gave `select.value == ""`, and the aria
  snapshot read `Show: all [selected]`. Lit's `.value` on the `<select>` is set before the
  nested option template is drawn, and later renders skip the same value.
- **Made:** each `<option>` now carries `?selected` (`Show: all` when no lens is set, the
  lens's harness otherwise). I kept `.value` for later changes inside the page. The page is
  rebuilt with `npm run build` (`page.js`, `build-stamp.txt`). Only loadout's outputs changed,
  and `npm run check` passes.
- **Test:** `test_browser_shelf.py::test_a_lens_route_opens_with_its_harness_chosen_in_show`
  opens `show/codex`, `show/codex/only/claude` and the shelf with no lens. For each it reads
  the select's value and its selected option's text. It fails without the fix (value `""`).
- **Other files:** the built `page.js` and `build-stamp.txt` (the stamp check requires them),
  and `CHANGELOG.md`.

### loadout-ok-row-reason-not-shown-in-plain-status-or-the-opened-table: made

- **Made, plain status:** the lines are made in `install.Outcome.text`, not in `cli.py`.
  `text` gets a keyword `ok_reasons`, and `cli._status` passes it through `_emit`. With it, an
  `ok` row that has a reason is listed with its reason (`Row.line`). Plain `install`
  (including `--dry-run`) prints as before. The doctor reads rows and not `text`, so it is
  unchanged. The `cli.py` docstring says the new rule.
- **Made, opened table:** `rowWords` in `opened-model.ts` gives an `ok` row
  `why: row.reason || null`, where it gave null. The page is rebuilt.
- **Tests:**
  - `test_convert_and_cli.py::test_plain_status_lists_an_ok_row_with_its_reason_and_install_does_not`
    stubs `install.status` and `install.install` with an outcome holding an `ok` row with a
    reason and one without. It checks the plain lines of `status` and of `install`, and fails
    without the fix.
  - `web/test/opened-model.test.mjs` "every row of the opened item's table" gets an `ok` row
    with a reason. It fails without the fix.
- **Other files:**
  - `install.py`: the filter of the plain lines is there.
  - `test_convert_and_cli.py` and `opened-model.test.mjs`: the fix's text names no test.
  - The built page and `CHANGELOG.md`.
- **What the next slice must know:** every `ok` row with a reason now shows in plain status.
  That includes rows such as `codex reads this project skill at ...` and fix 1's Muse row.
  The text asks for this ("an ok row that has a reason"). If it is too much, the place to
  narrow it is `Outcome.text`.

### Tests and checks (Linux, this sandbox, 4 cores)

- `packages/loadout` whole, not browser, `-n 2`: 2650 passed, 4 skipped, at `1d34bea33`'s
  planner with fix 3 in the tree (the tree of `a1dd3219d`). The run before the follow-up
  had 1 failure, `test_takes.py::test_no_other_list_names_a_harness`, which is green at the
  base and was fixed by `1d34bea33`.
- Browser (Chromium, `-m browser`, `-n 2`), each file at the tree of `a1dd3219d` (planner as in
  `e065a4097`; the follow-up changes no behaviour):
  - `test_browser_shelf.py`: 37 passed (also 37 earlier at the fix-2 tree)
  - `test_browser_small.py`: 8 passed
  - `test_browser_drift.py`: 6 passed
  - `test_browser_project_facts.py`: 4 passed
  - `test_browser_use.py`: 14 passed
- `node --test "test/*.test.mjs"` in `packages/loadout/web`: 212 passed.
- `moxi-dev check --static`: exit 0 (names, ruff, refs, tags, pronouns, machine, times,
  reads, starts all pass).
- `moxi-dev check --only names`: pass before each commit.
- `moxi-dev stamp --staged`: pass for both page commits.
- `ruff` on the touched files: pass.
- `moxi-dev check --only lint`: loadout passes (import contracts kept, deptry clean). The run
  exits 1 on `packages/moxi-dev/tests/test_kit.py:960` (`_wmi`, a Windows-only module, DEP001).
  The branch doesn't touch `packages/moxi-dev`, so this is red at the base too.
- No test of mine waits on time, a process or a socket, so the five repeats don't apply.
- Changed test files for the lead's runs on Windows and macOS:
  - `packages/loadout/tests/test_harness_muse.py`
  - `packages/loadout/tests/test_convert_and_cli.py`
  - `packages/loadout/tests/test_browser_shelf.py` (Linux-only by its own skip)
  - `packages/loadout/web/test/opened-model.test.mjs`

## Decisions

- **Fix 1 is made in the row and not in the plan** (minor). Routing Muse past a planned
  copy changed what the first install's output names. Reading the row as Muse reads it
  keeps the writes and the install's output as they were. It forecloses nothing; a later
  change can still route in the plan if the install's output is re-read after writes.
- **Fix 3's filter is in `install.py`** (minor): `Outcome.text` makes the plain lines, so
  `cli.py` alone can't change them. Only `status` passes `ok_reasons`; `install` and
  `install --dry-run` print as before. The fix's text names only status. It forecloses
  nothing.
- **Every `ok` row with a reason shows in plain status** (minor). The text asks for exactly
  this. It also brings in rows whose reason is information, such as "reads this project
  skill at". This is not narrowed.
- No setting was added and there is no switch to record. There is no deploy step.

## The cloud session

- **The notes copy:** `/home/user/moxi-notes`, beside the checkout. 743M, 35,728 files. Its
  folder dates from 20:30:02Z, the start of this session; the clone time isn't known. I read
  these files of it:
  - In `notes/designs/fixes-loadout-2`: `cloud-prompt-b1.md`, `brief-b1-build-1.md`,
    `base-b1-1.md`, `small-fixes.md`, `lead-notes.md`, `round-note.md`, `slices-b1.txt`
  - In `notes/designs/loadout-every-harness`: `lead-notes.md` (the `b4-live-2` section),
    `b4-live-2.md` (row 2 and its table), `render-b4.md` (around L130; the note itself
    wasn't found in the lines read, and the fix's text was enough)
- **Missing from the copy:**
  - `comms:4611686018427467923`, named by fix 3: a comms message, not a file. I went on from
    the fix's text.
  - `lead-notes.md#b4-live-2` is not in this round's `lead-notes.md`. It is in
    `loadout-every-harness/lead-notes.md`, which I read.
  - No other file was missing.
- **Not done here that a builder on the lead's computer does:**
  - The rounds commands (claim, next, check, merge-target, finish, switch).
  - Windows (mini-2) and macOS (mac-1) runs, and `moxi remote run`.
  - The commit step with `moxi repo rules` and its Commit-Check trailer: these commits carry
    `[skip ci]` and no trailers.
  - The commit skill and the module-shaping skill: none was here. I followed CONTRIBUTING.md
    and the repo's history for the commit form (subject `loadout: ...`, plain body). No
    public surface was added: `Outcome.text` gets one keyword-only bool, as the naming rules
    want.
  - Firefox and WebKit runs, the render set, and a look at render pictures.
- **Installed or worked around:**
  - The `checker` user, uv and the CA bundle, `/etc/uv/uv.toml`, and tini: about 2 minutes.
  - `npm ci` at the root so the page could be built: about 1 minute.
  - Chromium 1243 linked under the revision Playwright asks for (1248), in
    `/home/checker/.cache/ms-playwright`: about 1 minute. It works.
  - Long runs started detached with a log, per the prompt.
- **Times (UTC):** first command 20:30:07, last push about 21:01 (this report). About 13
  minutes of the wall time were test and check runs: loadout unit ×2 about 3.5 minutes,
  browser about 4.5 minutes, static and lint about 4.5 minutes, small runs about 1 minute.
- **Tokens** (transcript `/root/.claude/projects/-home-user/7fba4b85-….jsonl`, by message
  id, taken at 20:58:58Z): input 146, cache read 8,596,006, cache creation 123,744,
  output 30,385, requests 77.

## Hand-in

state: done
left: Windows: `uv run --locked python -m pytest packages/loadout/tests/test_harness_muse.py packages/loadout/tests/test_convert_and_cli.py -n 2` on mini-2 (and `node --test "test/*.test.mjs"` in `packages/loadout/web`)
left: macOS: the same two commands on mac-1
owed: Firefox and WebKit: `uv run --locked python -m pytest packages/loadout/tests/test_browser_shelf.py -m browser -n 2` with each browser, on the lead's computer
owed: the render set for loadout (`test_browser_shelf.py` render tests) and a look at its pictures, at the tip
owed: `moxi rounds check moxi/fixes-loadout-2 B1 --wait` by the lead or the queue; the finish is the lead's to queue

All three fixes are made, each with a test that fails without it. Fix 1 is two commits,
`e065a4097` and its follow-up `1d34bea33`. Fix 2 is `fd453b1f7` and fix 3 is `a1dd3219d`. No
fix goes back to wait. Nothing is uncommitted but this report, and nothing of mine still runs.
