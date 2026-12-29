# B1 build report: handoff before expiry (cloud builder)

Slice 1 of three is built, committed and pushed. Slices 2 and 3 are not started: the
session's context reached its mark (about 248k tokens) after slice 1, and the brief lets a
next slice start only under 150k. Nothing of slice 2 or 3 is in the tree.

Branch `claude/cloud-build-hbe-b1`, base `aba58624cd45cb9a9cee25f786883cfb487236b3`.

## Slice 1: the row and which launches take it

**Commit** `c02fb53a816f56938fbbc30a4faccf3d859bfa7e` (10 files of the launcher).

**What it built**

- `catalog/launcher.toml`: the row `handoff_before_expiry`, `off` or `on`, default `off`,
  group `lifecycle`, sub `Cache`, with section 8's label and line, `requires` turns and
  cache, condition `cache-timer`, `fork = "drop"`.
- `settings.toml`: `handoff_before_expiry.minutes`, int, default 5, section 8's doc line,
  in the Settings group "Keep warm" (the group `asks.quiet_lines` is in), unit `minutes`.
- `handoff_prompt.py` (new): for now only `minutes(settings)`, which reads the setting as
  3 to 6 (a number outside as the nearest, a value that is no whole number as 5), and the
  names `ROW`, `MINUTES_KEY`, `MINUTES_DEFAULT`, `MINUTES_MIN`, `MINUTES_MAX`.
- `presets.py`: `_settle_handoff_prompt`, beside `_settle_recycle` and in its shape,
  called in `resolve` after `_headless_rows` and before `_settle_cache_rows`; and
  `handoff_prompt_problem`, the rule itself. It uses `_quiet_default(request)` for a
  queue run or a child session and writes no second test of its own.
- `compose/common.py`: `cache_rows_set` names the row, so `_settle_cache_rows` leaves a
  `[defaults]` value out of a Codex or OpenCode window and of an ACP launch with the
  composer's line, and the composers refuse one chosen, as they do `keep_warm`.
- `api.py`: the row joins `_OPTION_ROWS`, so a replay sets it back where the install no
  longer offers it.

**What each launch does with the row on** (section 7's two tables):

| Launch | Result |
|---|---|
| Claude, terminal or slot, handoff folder, comms name or seat, `bypassPermissions` or `auto` | takes it |
| the same, `acceptEdits` | takes it when the handoff folder lies in the working folder or an `add_dir` folder (a relative one read from the working folder); else left out, "asks before it writes a file" |
| the same, `default`, `manual`, `plan` | left out, "asks before it writes a file" |
| the same, `dontAsk` or any tool limit | left out, "refuses a file write no rule allows" |
| no handoff folder (notes gives none), or a scratch launch | left out, "has no handoff folder" |
| neither comms name nor seat, or a name that can be no file name | left out, "has no name of its own" |
| headless, any harness | left out, one line (decision 1) |
| Codex or OpenCode in a window, any ACP launch | from `[defaults]`: left out with the composer's line; typed or in a preset: refused `not-carried` |
| a harness cache doesn't time | not offered; typed, refused; from `[defaults]`, dropped silently (the catalog's own rule) |
| a queue run or a child session | from `[defaults]`: left out, nothing said; set by its own preset: follows the rows above |
| a fork | `catalog.forked` unsets it |

A launch that fails several rows says the first of: headless, no handoff folder, no name,
the mode. A row left out holds `off`, source `left-out`, whoever set it.

**Tests** (Linux, Python 3.12, `-n 2`)

- New `tests/test_handoff_prompt.py`: 80 tests, every row above through `presets.resolve`,
  and through `api.preview` for the four lines, the headless line, a launch that takes
  it, a queue run's silence and the Codex window refusal; the minutes for 1, 2, 3, 4, 5,
  6, 7, 30, 0 and -4.
- Pins updated: `test_catalog.py` (the launcher's rows, the rows a fork drops),
  `test_catalog_panel.py` (the Cache sub-group, the labels), `test_settings.py` (the
  defaults, the "Keep warm" group, and the unit test, which now takes a key named only
  `minutes`). `test_listeners.py` is untouched: slice 1 adds no listener.
- At the base, before any edit: `test_presets.py`, `test_catalog.py`,
  `test_catalog_panel.py`, `test_settings.py`, `test_listeners.py`, `test_keepwarm.py`,
  `test_recycle.py`: 1407 passed.
- The launcher's whole suite less the browser tests (`-m 'not browser'`), once, before
  the commit: 14610 passed, 68 skipped, 3 failed in 772.68 s. The three:
  - `test_settings.py::test_show_json_gives_each_wait_and_count_its_unit`: mine (the
    new key's unit); mended in the commit.
  - `test_launch_settings.py::test_a_launch_judges_the_file_in_its_own_cwd[preset-home-known]`
    and `::test_a_replay_reads_the_file_from_the_launchs_cwd[preset-absolute-known-relaunch]`:
    "moxi is not found on PATH". My own doing, not the code's: I ran `uv run ruff` while
    the suite ran, and uv rebuilt the environment's packages under it. Both pass run
    again. Not run at the base separately.
- Run again after the mend, because a test changed: `test_settings.py`,
  `test_launch_settings.py`, `test_handoff_prompt.py`, `test_catalog.py`,
  `test_catalog_panel.py`, `test_presets.py`, `test_setting_keys.py`: 1288 passed in
  32.81 s. The whole suite was not run a second time.
- Not run: the browser suite (Chromium), and no timed test was added, so no five repeats.

**Checks**: `uv run --locked moxi-dev check --only names packages/launcher`: exit 0.
`ruff check` on the ten files: passed. `uv run --locked moxi-dev check --only lint
packages/launcher`: `sync pass | lint pass | exit 0`. `moxi-dev check --static` was not
run (it is the hand-in's, and this is not one).

**What the next slice must know**

- Nothing acts on the row yet. `recycle._expiry` still ends `off` before it reads it.
- `handoff_prompt.py` exists and holds only the minutes; slice 2 adds the step, the mark
  and the text to it. `presets.HANDOFF_BEFORE_EXPIRY` and `handoff_prompt.ROW` both hold
  the row's name; fold them into one when the step lands.
- The ask's answers of today are **not yet pinned** by a test. The lead note wants that
  before the step is added: it is slice 2's first act.
- The resolver trusts the launch's row afterwards: a launch that keeps `on` passed every
  test at resolve time, so the step need not test the mode or the name again, only read
  `row.values["handoff_before_expiry"] == "on"`. It does need the folder and the key at
  send time, through `handoffs.handoff_dir_of_row` and `handoffs.own_key_of_row`.
- Read for slice 2 and not yet used (found by their words at the base):
  - The step goes in `recycle._expiry` after the `traits(...).cache` test and before
    `command not in EXPIRY`. `ask_expiry` needs a keyword (say `timer=True` from
    `job.main`, absent from `clear_expired`) so the verb never runs it.
  - `compact_due` is the window test to copy with its own opening (`minutes * 60`), the
    shut at `COMPACT_SHUT_S`, `response_s` added to the age, and the lifetime over
    `keepwarm.SHUT_S`. `_compact` shows the order: window read, `target.find`, stuck read,
    `_quiet_read` and `_held`, `store.insert_run` with `gone`, the final read, the act.
  - `keepwarm._nudge` and `keepwarm.delivered` show the send: facts again, clock again,
    `advance_run`, the event before `session.deliver(text, only_if_idle=True,
    if_turn_number=number, refuse_draft=True, ref=...)` with no `by`.
  - The run: kind `keep-warm`, mode `handoff`, outcome `prompted` (facts F6). `prompted`
    must join `job.ACT_OUTCOMES` and `job.DONE`. Readers of keep-warm runs that must then
    test the mode: `keepwarm.run_of_nudges` (reads `outcome == "nudged"` only, but must
    keep a run across the handoff turn while the mark stands), `keepwarm._ended_since`,
    `state._keep_warm` (its `warm` list and `last`).
  - A stale open run is ended `error`, `job-gone` by the next `insert_run(gone=...)`, its
    events kept: a `prompt` event on it is the mark for a job killed after the send.

## Slice 2: the step, the mark and the text

Not started. Nothing in the tree.

## Slice 3: the lifting of the mark

Not started. Nothing in the tree. The launcher's CHANGELOG entry and the README's
`clear-expired` sentence (L15) are this slice's and are not written; slice 1's commit
adds no CHANGELOG bullet for that reason.

## Decisions the design left open

1. **The headless line.** Section 7 gives four lines and says a headless launch is left
   out with "one line", without writing it. I wrote a fifth from the table's own words:
   `handoff_before_expiry on is left out: a headless session ends by its own exit rule,
   and a headless start shows no handoff`. Weight: small, words only. Forecloses nothing.
2. **A headless launch leaves it out whoever set it, any harness, before the composer
   sees it.** So a Codex or OpenCode headless launch says the headless line and is never
   refused, also outside turns' host, where `keep_warm` typed is refused. The table's
   headless row comes above the Codex row, so I read it as winning. Weight: small.
   Forecloses nothing.
3. **Rows 2 to 4 leave the row out whoever set it** (typed, preset or `[defaults]`), as
   `_headless_rows` does for `recycle_on_expiry`; only the Codex, OpenCode and ACP row
   tells a default from a chosen value. That is how I read the table. Weight: small.
4. **The order of reasons** when a launch fails several: headless, folder, name, mode
   (the table's order). Weight: small.
5. **A comms or seat name that can't be part of a file name** (`handoffs.check_key`)
   counts as no name of its own, as `own_key_of_row` reads it. Weight: small.
6. **A value of the minutes setting that is no whole number reads 5.** `moxi.config`
   already refuses a wrong type in the file, so this is only for a caller's own mapping.
7. **The setting's unit.** The key is `handoff_before_expiry.minutes`, as the design
   names it; CONTRIBUTING lets a name be only its unit. `test_settings.py` held that only
   a key ending `_minutes` carries the unit `minutes`; it now takes `.minutes` too.
   Weight: small, a test's rule widened by one spelling.
8. **The Settings group.** The design names none for the minutes; I put it under "Keep
   warm", before `asks.quiet_lines`. Weight: small, B2 may move it.
9. **Without the module-shaping skill** I kept the public surface to what the slice
   needs: one new module with one function and five constants in its `__all__`; the
   resolver's rule public as `presets.handoff_prompt_problem` so the step or the page can
   ask it; nothing added to `api.py`'s exports. **Without the commit skill** the commit
   carries no Commit-Check line: `moxi repo rules` was not run.

L14 (claiming the file name) and L13 (a resume's brief) are slice 2's and 3's; no
decision on them was reached here.

## Switches

- Turning `handoff_before_expiry` on in a person's own presets is a switch, off as
  shipped: `handoff_before_expiry = "on"` in `[defaults]` or a preset. Needs: operator.
  Stage B1. It does nothing until slices 2 and 3 land, and on the shipped permission
  mode (`default`) a launch leaves it out with a line.

## Owed on Windows and macOS

Not run here. The changed test files, from the repository's root:

    uv run --locked python -m pytest -n 2 packages/launcher/tests/test_handoff_prompt.py packages/launcher/tests/test_catalog.py packages/launcher/tests/test_catalog_panel.py packages/launcher/tests/test_settings.py

One thing to watch there: `_in_reach` compares resolved paths
(`Path.resolve`, `is_relative_to`), and the three `acceptEdits` tests use `tmp_path`.

Also owed: the launcher's browser suite (at least 1,200 s at `-n 2`), and
`moxi-dev check --static`.

## The cloud session

**The notes copy.** `/home/user/moxi-notes`, beside the moxi checkout. 713M on disk
(`du -sh`; its `.git` is 144M), 34,056 files outside `.git` (its own
`moxi-notes-export.json` says 34,055 files, 2,726 left out, made 2026-12-29T00:39:35Z).
The clone's time can't be told exactly: its folder was made at 2026-12-28 06:00:07Z and
its files written by 2026-12-29 00:39:50Z, 15 s after the export was made. Files read:
`moxi-notes-export.json`; in `notes/designs/handoff-before-expiry/`:
`brief-b1-build-1.md`, `base-b1-1.md` (which holds `design-cut-b1.md`), `facts.md`,
`lead-notes.md`, whole; of `versions/design-v2.md` and `design-cut-b1.md` only the
headings and section 7, compared (the same). Not read, though the brief's lines send a
builder to them: the whole frozen design beyond the cut, `b3-build.md` (the earlier
stage's report), `design-verify-2.md` (the brief carries its L13 to L15). Sent to and not
there: `b1-build.md` (no earlier slice, so none was due); the module-shaping skill and
the commit skill (decision 9); `b1-slices.txt` and `b1-note.md` under the lead's own
`~/tmp`, named in `lead-notes.md` (the brief holds both). I could go on without each.

**What this session could not do that a builder on the lead's computer does**

- The rounds commands (claim, next, check, merge-target, finish, switch): none run; the
  switch is in this report.
- The test machines: no Windows or macOS run; owed above with the command.
- The commit step: no `moxi repo rules`, no Commit-Check line; a plain message, last
  line `[skip ci]`, under this place's own identity.
- Skills: module-shaping and commit were not here; CONTRIBUTING.md was read instead.
- The report goes here and not into the round folder; nothing was written to moxi-notes.

**Installed or worked around**

- uv on the system certificates (`native-tls = true` in `/etc/uv/uv.toml`), the user
  `checker`, uv and the CA bundle copied, the checkout given to `checker`: under 1 s.
- `tini` by apt: 7 s. `uv sync --locked`: about 20 s.
- The posture rule: my tests first failed on `OffPosture` for a non-default permission
  mode; they pass `off_posture=True`. About 1 minute.
- `uv run` rebuilt the workspace packages when I ran ruff beside the suite, which failed
  two tests of the suite (above). Cost: one rerun of 33 s. A next session should run
  nothing through `uv run` while a suite runs.

**Times (UTC, 2026-12-29).** First command 00:39:52. Slice 1's push about 00:58:40; the
report's push follows this file. Of about 20 minutes of wall time, about 15 were test
and check runs: the suite 776 s, the base run 24 s, the later runs and checks about 100 s.

**Tokens.** From the one transcript under `/root/.claude/projects`, each assistant
message counted once, taken at 2026-12-29T00:59:18Z, before this report was written:
52 requests; input_tokens 98; cache_read_input_tokens 8,634,967;
cache_creation_input_tokens 217,208; output_tokens 41,109.

## Hand-in

state: left
left: slice 2 (the step, the mark, the text, keep-warm's cap, state, clear-expired by hand, section 9's tests) and slice 3 (the listener that lifts the mark, a resume's brief, the no-helper test, the listeners test, the CHANGELOG, the README sentence)
owed: the changed test files on Windows and macOS; the launcher's browser suite; `moxi-dev check --static`; the commit's Commit-Check line; the switch recorded with rounds

Slice 1 is built in `c02fb53a816f56938fbbc30a4faccf3d859bfa7e` on
`claude/cloud-build-hbe-b1`, pushed. Slices 2 and 3 are left, both in
`packages/launcher`: slice 2 in `handoff_prompt.py`, `recycle.py`, `keepwarm.py`,
`job.py`, `state.py` and `tests/test_handoff_prompt.py`; slice 3 in `handoff_prompt.py`,
`listeners.py`, `tests/test_listeners.py`, `CHANGELOG.md` and `README.md`. Nothing of
either is in the tree, committed or not. The stop was the context mark, not a blocker:
no question for the operator came up. A fresh builder starts at slice 2 by pinning the
expiry ask's answers of today, then reads "What the next slice must know" above.
