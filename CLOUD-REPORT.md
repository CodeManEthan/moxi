# B1 build report: free disk in `moxi doctor`

Branch `claude/cloud-build-sas-b1`, from base `a1b34f74b9e9cf30c4f59bcb3f5304510d113dbb`.
One slice, one commit. Built in a cloud session; the brief's branch name is
`core-free-disk`.

## Slice 1: B1, the whole stage

**Commit:** `5570ac1d` "moxi: show free disk in doctor, with a limit you can set".

**What it built**

- `packages/moxi/src/moxi/doctor/_run.py`: a check `_check_disk` and a public row maker
  `disk_row()`, run after the memory rows and before the modules' own rows. The row is
  module `moxi`, name `disk`. It reads the home folder, then the core's data, state,
  cache and config roots, groups them by disk (`os.stat`'s `st_dev`), reads each disk once
  (`shutil.disk_usage`) and names the one with the least free room. The runner's
  docstring lists it as check 17 and the later checks moved up one.
  - no limit: `81.0 GiB of 641 GiB free on the disk of your home folder; no limit is set (disk.min_free_gib)`, ok
  - a limit under what is free: `...; the limit is 60 GiB`, ok
  - a limit above what is free: `52.3 GiB of 641 GiB free on the disk of your home folder, under your limit of 60 GiB`, fail,
    with the design's problem and fix texts
  - a disk that can't be read: warn (see the decisions)
  - a figure below 0, or a config file that can't be read: fail, as the memory cap row does
- `packages/moxi/src/moxi/settings.toml`: `disk.min_free_gib`, a float, default 0.0,
  right after `memory_gate.reserve_mib`, with the design's page fields (`group` Disk,
  `label` Disk kept free, the design's `line`, `unit` GiB), not `common`. Setup asks
  nothing about it: no question was added.
- `packages/moxi/README.md`, `packages/moxi/CHANGELOG.md`: the line, the setting, and that
  the line can't see a filesystem's own area for file records.
- Tests: new `packages/moxi/tests/test_doctor_disk.py` (18 tests); the two lists of the
  core's keys in `test_config_page.py` and `test_config_set.py`; and in
  `packages/ui/tests/test_browser_settings.py` the three lists of the core's sections
  behind More, the More line's count and words, and two new asserts for the Disk row.

**Tests added, by name** (`packages/moxi/tests/test_doctor_disk.py`; every figure is a
stand-in's, none reads how full the machine is, except the last-but-two, which only
asserts that a figure comes):

- `test_the_setting_ships_as_no_limit_with_its_page_fields`
- `test_no_limit_is_ok_and_says_none_is_set`
- `test_no_limit_never_fails_however_little_is_free`
- `test_a_limit_below_what_is_free_is_ok_and_names_it`
- `test_a_limit_above_what_is_free_fails_with_its_fix`
- `test_free_space_level_with_the_limit_is_ok`
- `test_a_limit_with_a_fraction_is_shown_as_set`
- `test_of_two_disks_the_line_names_the_one_with_less_room`
- `test_places_on_one_disk_are_named_by_the_home`
- `test_the_runtime_root_is_not_read`
- `test_a_place_not_made_yet_is_read_at_its_parent`
- `test_a_disk_that_cant_be_read_warns_and_keeps_the_others_figure`
- `test_no_disk_readable_warns_and_never_fails`
- `test_a_limit_below_zero_fails_as_a_setting`
- `test_a_config_file_that_cant_be_read_fails_the_line`
- `test_the_real_reads_give_a_figure_on_this_system`
- `test_moxi_doctor_shows_the_disk_row_after_the_memory_rows`
- `test_moxi_doctor_fails_on_a_disk_under_the_limit`

None of them waits on time, a process or a socket, so none was repeated five times.

**Runs** (all on the cloud sandbox: Linux, 4 cores, Python 3.12, as a non-root user,
detached so no harness process is above them; each bounded with `timeout -s INT -k 30`)

| Run | Result |
|---|---|
| `pytest packages/moxi/tests -n 2` (whole core suite, plain) | 8085 passed, 205 skipped, 12 failed in 278 s. The 12 are in `test_install_person.py` (10) and `test_terminal_walk.py` (2); none touches the disk line. |
| the same two files at the base commit (work stashed) | the same 12 failed, 461 passed: **red at the base as well** |
| `test_doctor_disk.py`, `test_config_page.py`, `test_config_set.py`, `test_keep_sorted.py` again after the last renames in the new test file | 240 passed |
| `pytest packages/ui/tests -n 2` (whole ui suite, plain) | 2187 passed, 16 skipped in 205 s |
| ui, Chromium: `test_browser_settings.py test_browser_settings_timed.py -m browser -n 2` | 78 passed, 1 failed in 350 s: `test_the_list_holds_the_core_ui_and_the_rest_and_settings_opens_the_core` pinned "13 settings: memory caps, memory gate, ..."; the page now says "14 settings: memory caps, memory gate, disk, ...". The pin was updated. |
| ui, Chromium: that test and every Settings test with "more" in its name, after the fix (run again because the test changed) | 8 passed |
| ui, Chromium: the other browser files, part 1 (`borders` to `panels`, 13 files) | 267 passed, 2 skipped in 325 s |
| ui, Chromium: part 2 (`pins` to `toggle`, 12 files) | 193 passed, 7 skipped in 182 s |
| `moxi-dev check --only names` (also `refs`, `pronouns`, `machine`, `times`, `starts`) on `packages/moxi packages/ui` | each passes; names first found `folder` bindings in the new test file, fixed before the commit |
| `ruff check` on the touched files | passes |
| `moxi-dev check --static` | exit 0 (tags, refs, names, ruff, release, pronouns, machine, times, reads, starts pass). Run before the commit, on the dirty tree; `--static` takes no `--base`, and `main` here is GitHub's old main |
| `moxi-dev check --only lint packages/moxi packages/ui` | sync pass, lint pass, exit 0 |

The core has no browser tests of its own. No web source changed (the Settings page draws
the section from the settings file), so no Node test ran and no built web file was
rebuilt. The render test that shows this page with data already exists
(`test_browser_settings.py`, the test that calls `ui_render(page, module="ui",
route="settings/moxi/more")`); it ran green in Chromium and now expects the Disk
section. Its picture was written and not looked at.

**A live proof in a scratch home** (HOME, MOXI_HOME, the XDG folders and
MOXI_ANCHOR_HOME under `/home/checker/scratch/live`, the null keyring):

- `moxi doctor moxi`: `ok    moxi  disk  58.1 GiB of 252 GiB free on the disk of your home folder; no limit is set (disk.min_free_gib)`
- after `moxi config set moxi disk.min_free_gib 100000`: `fail  moxi  disk  The disk is running out of room. When it is full, Moxi can't save messages, records or work  58.1 GiB of 252 GiB free on the disk of your home folder, under your limit of 100000 GiB  fix: Free some space on it, or lower disk.min_free_gib`
- after `moxi config set moxi disk.min_free_gib 0.5`: `ok ... ; the limit is 0.5 GiB`

So two of the three parts of "done when" are shown live; the third (the page) by the
Chromium tests above.

**What a next slice must know:** there is none; the stage is one slice.

## Decisions the design left open

1. **The runtime root is not read.** The design says "the disks that hold your home
   folder and Moxi's own folders". The core has five roots; the runtime one is a small
   disk in memory on most Linux systems (a few GiB), so it would always be "the one with
   the least room" and would fail any real limit for good. The line reads home, data,
   state, cache and config. Weight: medium. Forecloses nothing: a root is one name in
   `DISK_ROOTS`.
2. **Only the core's own roots, not each module's.** A module moved by its own
   `MOXI_<M>_HOME` to another disk is not read. The design names no modules, and the core
   would have to resolve every installed module's layout. Weight: low. Forecloses
   nothing.
3. **A disk that can't be read is a warning**, not a failure and not silence, whether or
   not a limit is set: `...; can't read the disk of Moxi's cache folder (<error>)`, with
   the problem "Moxi could not read how much room a disk has, so it can't tell when that
   disk runs low". The design lists the case among the tests and gives no state. A
   readable disk under the limit still fails the line. With no disk readable the line
   warns and never fails. Weight: medium, since where services' alerts are on only a
   failing line is sent, so an unreadable disk is never sent. Forecloses nothing.
4. **How a second disk is named.** The design words only the home folder's disk. Another
   is `the disk of Moxi's data folder` (or state, cache, config), with no path. When
   several places share a disk it is named by the first of home, data, state, cache,
   config. Weight: low.
5. **The line names one disk only**, the one with the least free room, and compares only
   that one with the limit (any other has more room). Other disks are not listed. Weight:
   low.
6. **A figure below 0 fails the line** ("is -1, below 0", fix "set it to 0 or more GiB"),
   as the memory cap's figures do; the schema has no lower bound to refuse it at `config
   set`. Weight: low.
7. **The texts lose their last full stop.** A row's `problem` and `fix_words` carry no
   full stop at the end by the Row's own rule, so the problem ends "...records or work"
   and the fix "...or lower disk.min_free_gib". The words are the design's. No
   `fix_command` is given: lowering the limit needs a figure the person fills in. Weight:
   low.
8. **Free is what the system gives an ordinary user** (`shutil.disk_usage`'s free), not
   the blocks only root may use. The same call on Windows, macOS and Linux. A folder
   that does not exist yet is read at its nearest existing parent. Weight: low.
9. **One file of a second package changed: `packages/ui/tests/test_browser_settings.py`.**
   The note says "the core package alone", but ui's Settings tests read the core's real
   settings file and pin its sections behind More in four places; without the change they
   are red (seen here: 1 failed before the fix, and three more lists would have). Only
   test expectations changed, no ui source. Weight: medium, because the stage's entry
   names one package; the lead may want the check to cover ui as a touched package.
   Forecloses nothing.
10. **The row is made in the doctor's runner**, as `time_row` is, not in a new public
    module, so no public surface was added beyond `disk_row`, `DISK_KEY` and
    `DISK_ROOTS` in `moxi.doctor._run`. Decided without the module-shaping skill, which
    is not here, from CONTRIBUTING.md's naming rules: the key carries its unit
    (`_gib`), its `doc` names the unit, and no new verb, script or environment variable
    was added.

No new restriction and no lost capability ships: with nothing set the line is `ok`.

**Switches to record** (the brief's `moxi rounds switch`, not run here):

- `--key moxi:disk.min_free_gib --how "moxi config set moxi disk.min_free_gib 60" --needs lead --stage B1`:
  the setting ships as 0, no limit; the design's section 7 row 9 sets it on the
  operator's machine once this is installed. That is a deploy step for the lead, not done
  here.

**The check result:** not run; the lead or the queue sends the tip to the check. The
commit carries no Commit-Check trailer: `moxi repo rules` is not here.

## The cloud session

**The notes copy.** At `/home/user/moxi-notes`, beside the moxi checkout: 729M, 35,005
files (the same count by `git ls-files` and by a walk outside `.git`). How long its clone
took can't be told from here: the files in its `.git` are dated 11:12:35 to 11:12:38 UTC,
a few seconds before the first command. Read from `notes/designs/scratch-age-sweep`:

- `cloud-prompt-b1.md`, whole
- `brief-b1-build-1.md`, whole
- `base-b1-1.md`, whole
- `note-b1.md`, whole
- `design.md`, whole
- `slices-b1.txt`, whole
- `b1-commission.txt`, its start and end only (it is the block the brief and the base carry)
- `lead-notes.md`, the lines that name B1

Sent to and not there:

- the module-shaping skill (named by the brief's checklist line and by the repo's lines):
  no skill is in this session. Went on without it, by CONTRIBUTING.md (decision 10).
- the commit skill (the repo's lines): not here. Went on by the prompt's commit step.
- earlier stages' build reports and `b1-build.md` in the round folder: none exists; B1 is
  the first build and nothing was committed on the branch before.

**What this session could not do that a builder on the lead's computer does**

- the rounds commands (`claim`, `next`, `check`, `merge-target`, `finish`, `switch`): no round store; the switch is written above.
- the test machines: no mini-2, no mac-1, no `moxi remote run`; the Windows and macOS runs are owed below.
- the commit step: no `moxi repo rules`, so no Commit-Check trailer; the message follows the repo's style and ends `[skip ci]`.
- skills: none here (module-shaping, commit).
- Firefox, WebKit, a render set and a look at the render test's picture: owed below.
- the worktree and scratch paths of the commission: the checkout is `/home/user/moxi`, scratch `/home/checker/scratch`.

**Installed or worked around**

- uv told to trust the system certificates (`/etc/uv/uv.toml`), a non-root user `checker`, uv and the CA bundle copied for it, the checkout handed to it: under 10 s.
- `apt-get install tini`: 6 s.
- Chromium: Playwright asks for revision 1248; the preinstalled 1243 (`/opt/pw-browsers`) was linked under `chromium-1248`, `chromium_headless_shell-1248` and `ffmpeg-1013` in `/home/checker/.cache/ms-playwright`: under 1 minute. Every browser test ran on it.
- The test fence already keeps HOME at `tmp_path/home`, which the new tests' first fixture collided with: one rerun, about 1 minute.
- `moxi-dev check --static --base ...` is refused (`--static` takes no `--base`): one wasted start, about 2 minutes with the wait.
- A foreground command here moves to the background at 2 minutes, not 10; long runs went detached with their logs under `/home/checker`, as the prompt says.

**Times (UTC, 2026-12-29).** First command 11:12:40. The build commit was pushed at about
11:39. Test and check runs took about 32 minutes of the wall time up to the report: the
core suite 4.6, the two files at the base 1.4, ui plain 3.4, ui's browser tests 6.4 +
0.6 + 5.4 + 3.0, the static check 3.1, lint about 1.5, the names and text checks about 3.
The last push is the report's own; its time is in the final message's branch tip.

**Token count,** taken at 11:48:44 UTC from this session's transcript (the newest
`.jsonl` under `/root/.claude/projects`), each assistant message id counted once:

- input_tokens: 94
- cache_read_input_tokens: 6,548,200
- cache_creation_input_tokens: 145,108
- output_tokens: 30,694
- requests: 50

## Hand-in

state: done
left: none
owed: Windows run of the core's changed tests, on mini-2 from the checkout: `uv run --locked python -m pytest packages/moxi/tests/test_doctor_disk.py packages/moxi/tests/test_config_page.py packages/moxi/tests/test_config_set.py packages/moxi/tests/test_doctor_run.py -q`
owed: macOS run of the same, on mac-1: `uv run --locked python -m pytest packages/moxi/tests/test_doctor_disk.py packages/moxi/tests/test_config_page.py packages/moxi/tests/test_config_set.py packages/moxi/tests/test_doctor_run.py -q`
owed: Firefox run of the Settings page's tests: `uv run --locked python -m pytest packages/ui/tests/test_browser_settings.py packages/ui/tests/test_browser_settings_timed.py -m browser --ui-browser firefox -n 2`
owed: WebKit run of the same: `uv run --locked python -m pytest packages/ui/tests/test_browser_settings.py packages/ui/tests/test_browser_settings_timed.py -m browser --ui-browser webkit -n 2`
owed: the render set for the Settings page and its judge (`moxi rounds render` at the tip; in ui's folder `pytest -m render --ui-shots DIR`), with a look at the picture of `settings/moxi/more`, which now has the section Disk
owed: the font run of the Settings page, on the lead's computer
owed: the check of the tip (`moxi rounds check moxi/scratch-age-sweep B1 --wait`), with ui counted as a touched package (decision 9)
owed: record the switch: `moxi rounds switch moxi/scratch-age-sweep --key moxi:disk.min_free_gib --how "moxi config set moxi disk.min_free_gib 60" --needs lead --stage B1`
owed: after landing and install, the deploy step of the design's section 7 row 9: `moxi config set moxi disk.min_free_gib 60`

The stage is built in one commit, `5570ac1d`, on `claude/cloud-build-sas-b1` (the brief's
branch `core-free-disk` was not made here; the lead carries the commit over). Nothing is
uncommitted but this report, which is the branch's last commit. The builder does not
finish: the lead queues the check and the finish. The 12 red tests of the core's suite are
red at the base too and were left alone. Nothing was written to the notes copy, and no
process of this session is left running.
