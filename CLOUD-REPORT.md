# B15 build report: guide-command (cloud session)

Branch `claude/cloud-build-slp-b15`, base `f98e33c3c61ab2a45130863492833b8c5ff4bf83`. All four
slices are built and pushed, one commit each. Every commit ends `[skip ci]`.

| Slice | Commit | Subject |
|---|---|---|
| S1 | `790772544` | moxi: read guides from module announcements |
| S2 | `4eae48c86` | moxi: add moxi guide |
| S3 | `a1f58da2a` | moxi-dev: hold a module's guide to 12 lines and 1,200 characters |
| S4 | `cb7a086c6` | moxi, moxi-dev: document moxi guide and GUIDE |

Machine for every run: this cloud sandbox (Linux, 4 cores), as user `checker`, under tini, with
`uv run --locked`. Runs that needed a person-at-a-terminal check were started detached, with no claude
process above them.

## S1: GUIDE in the announcement (`790772544`)

What changed:
- `packages/moxi/src/moxi/modules.py`: `GUIDE` goes into `KNOWN` right after `START_LINE`, with
  default `""`. `Found` gets a `guide` field. The new `_guide` check refuses only a value that isn't a
  `str` or that is only whitespace (`has GUIDE = …; it must be text with something in it`). It sets
  no line or character limit. The module docstring names `GUIDE`, and says an older core ignores it.
- `packages/moxi/src/moxi/cli.py`: the `describe` docstring adds `guide` to the text fields that
  `moxi modules --json` carries. The field itself comes through `_found_json` unchanged.

Tests (in `packages/moxi/tests/`):
- `test_announcement.py`
  - `test_known_holds_every_name_once_in_order` now expects 34 names, with GUIDE at index 7.
  - `test_today_s_ten_names_load_with_every_new_field_empty` now includes `guide == ""`.
  - `EVERY_NEW_NAME` gains a GUIDE.
  - new `test_guide_is_read_unchanged_without_loading_the_api`, 4 cases. One of them has 30 lines
    and one has 5,000 characters, and both still load. The API and CLI modules raise if imported,
    and they are not imported.
  - six new GUIDE rows in `test_a_new_name_of_the_wrong_shape_is_broken`: `''`, whitespace only,
    `3`, `None`, a list, and bytes.
- `test_cli.py`
  - `test_modules_json_describes_each_module` gains `"guide": ""`.
  - `test_modules_json_gives_each_module_s_text_fields` checks a declared guide and an empty one.

Runs: `test_announcement.py` and `test_cli.py`: 298 passed, 2 skipped. Names check and ruff: pass.

The next slice needed to know that `modules.announced(name).guide` is the reader, and it imports
no API.

## S2: `moxi guide` (`4eae48c86`)

What changed:
- `packages/moxi/src/moxi/cli.py`: the new verb `guide` (`_guide`, `_guides_listed`) goes into
  `_VERBS`, `USAGE` (the command list `moxi help` prints) and the module docstring. `guide` also
  joins `_NO_STRAY_CHECK`, so the console script skips the stray check and the terminal record
  for it, as it does for `help`.
  - The argparse parser gives `moxi guide --help` and `moxi help guide`.
  - It reads `modules.announced` only: the announcement and nothing else of the package.
- `packages/moxi/src/moxi/names.py`: `guide` joins `VERBS`. So a module named `guide` loads as
  broken ("one of the umbrella's own verbs"), and both `moxi install` and `moxi uninstall` refuse
  the name.
- `packages/moxi/tests/test_choices.py`: the made-up module `guide` is renamed `atlas`, in both
  tests that used it.

The five answers as built:

| Asked | Printed | Stream | Exit |
|---|---|---|---|
| with a guide | the text, with a line break added if it has none at its end | stdout | 0 |
| no guide | the SUMMARY line (left out when empty), then `NAME has no guide; moxi help NAME lists its commands.`; with no CLI: `NAME has no guide and no command of its own; other packages call it.` | stdout | 0 |
| not installed / announcement unreadable | `moxi: <reason>`, `install it: …`, and for an absent module the stray note `moxi NAME` gives | stderr | 2 |
| a core command (any of `names.VERBS`) | `install is a command of moxi's, not a package; moxi help install shows it.` | stderr | 2 |
| `moxi guide` alone | `Packages with a guide:`, one row each (SHORT_SUMMARY, else SUMMARY), `Print one: moxi guide NAME`; with none: `No installed package has a guide. moxi modules lists the installed ones.` | stdout | 0 |

A name that isn't spelled as a module name (`Not-A-Name`) gets
`moxi: 'Not-A-Name' is neither a moxi command nor a module name` on stderr, exit 2.

Tests:
- new `packages/moxi/tests/test_guide.py`, 30 tests with their cases:
  - each row of the table, with its exact words, stream and exit code:
    - `test_a_module_with_a_guide_prints_it_on_stdout`
    - `test_a_module_with_no_guide_gives_its_summary_and_names_its_help`
    - `test_a_module_with_no_guide_and_no_command_says_other_packages_call_it`
    - `test_a_module_that_isn_t_installed_gives_the_reason_and_install_line`
    - `test_a_module_whose_announcement_can_t_be_read_answers_as_moxi_name`
    - `test_a_command_of_the_core_says_so_on_stderr`, over every verb
    - `test_guide_alone_lists_each_module_with_a_guide`
    - `test_guide_alone_with_no_guide_installed_names_moxi_modules`
  - `test_a_guide_prints_while_the_module_s_own_code_can_t_be_imported`
  - `test_a_longer_guide_than_the_contract_check_takes_still_prints`
  - `test_guide_has_help` (`moxi help guide`, `moxi guide --help`, `-h`)
  - `test_the_list_of_commands_names_guide`
  - `test_guide_is_a_name_no_module_may_take`
  - `test_guide_writes_nothing_and_skips_the_stray_check_and_terminal_record`. It runs the console
    script for four argument sets with `strays.tell` and `terminal.step` made to fail if called. It
    compares every file and mtime under HOME and the `XDG_*`/`MOXI_*` home folders before and after.
- `test_names.py`: VERBS now includes `guide`.
- `test_strays.py`: `test_help_version_and_run_do_not_check` gains `guide` and `guide cache`.
- `test_terminal_step.py`: `test_the_words_the_stray_check_skips_record_nothing` gains `guide`
  and `guide comms`.
- `test_uninstall.py`: `test_a_bad_name_or_a_verb_is_refused` now checks that `guide` is refused.

Runs: test_guide, test_names, test_strays, test_terminal_step, test_uninstall, test_choices,
test_cli and test_install: 523 passed, 6 skipped. Names check and ruff: pass.

Probe: the real `moxi` from the workspace venv, with HOME, MOXI_HOME, the XDG folders and
MOXI_ANCHOR_HOME pointed into scratch.
- `moxi guide` gives the "none" line, exit 0.
- `moxi guide comms` gives its summary and the help line, exit 0.
- `moxi guide secrets` gives its summary and the "other packages call it" line, exit 0.
- `moxi guide install` exits 2, and so does `moxi guide nothere`.
- The scratch home held no file afterwards.

Shell completion: the core has none (no completion code in `packages/moxi`), so there was nothing
to add.

## S3: the contract check (`a1f58da2a`)

What changed:
- `packages/moxi-dev/src/moxi_dev/contract.py`, check 7, after `_check`'s own findings:
  - a GUIDE of more than `GUIDE_MAX_LINES = 12` lines (`str.splitlines`) is a finding;
  - a GUIDE of more than `GUIDE_MAX_CHARS = 1200` characters is a finding;
  - a non-empty START_LINE, fixed or `row`, with no `GUIDE` in the announcement is a finding:
    `the announcement has a START_LINE but no GUIDE; a package with a start line writes the guide
    moxi guide prints for it`.
  - The docstring for check 7 says this.

Tests (in `packages/moxi-dev/tests/test_contract_rows.py`):
- The existing START_LINE tests now declare a GUIDE, so they test what they tested before.
- new tests:
  - `test_a_guide_is_at_most_twelve_lines_and_1200_characters`, 7 cases: 12 lines pass; 13 fail;
    1,200 `é` pass; 1,201 fail; 12 lines of 100 characters pass; empty and whitespace-only fail with
    the core's words.
  - `test_a_guide_past_both_limits_has_both_findings`
  - `test_a_guide_that_isn_t_text_fails`
  - `test_a_start_line_with_no_guide_fails`, for a fixed line and for `row`, each passing once a
    GUIDE is added
  - `test_a_guide_with_no_start_line_passes`

Runs: test_contract_rows and test_contract_rules: 230 passed. Names check and ruff: pass.

No announcement in the tree has a `START_LINE`. The only match is a comment in turns' `module.py`,
so the new check turns nothing red.

## S4: docs (`cb7a086c6`)

What changed:
- `packages/moxi/README.md`: `GUIDE` in the list of the announcement's text names; `moxi guide` in
  the list of the core's commands; `guide` in the `moxi modules --json` sentence.
- `packages/moxi-dev/README.md`: what the contract check asks of a guide.
- `packages/moxi/CHANGELOG.md`, under Unreleased: the command and the name, and a second entry on
  the reserved name. A module of one's own named `guide` stops loading, and `moxi uninstall guide`
  refuses it: rename it, or remove it with the tool that installed it.
- `packages/moxi-dev/CHANGELOG.md`, under Unreleased: the check.

No other README lists the core's commands or the announcement's names. turns' README names
`START_LINE` for turns' own reading, and that belongs to B16.

## Whole suites and checks before the hand-in

| Run | Result |
|---|---|
| core, `pytest -n 2 packages/moxi/tests`, detached | 8193 passed, 205 skipped, 12 failed (268 s) |
| the same 12 at the base `f98e33c`, detached | the same 12 fail (12 failed, 471 passed, in the two files) |
| moxi-dev, `pytest -n 2 packages/moxi-dev/tests`, detached | 3389 passed, 18 skipped (235 s) |
| moxi-dev, `-m browser`, Chromium | 2 passed |
| core, `-m browser` | the core has no browser tests |
| `moxi-dev check --static` | exit 0: names, ruff, release, pronouns, machine, times, reads and starts pass |
| `moxi-dev check --only lint packages/moxi packages/moxi-dev` | exit 0: sync and lint pass |

The 12 that fail at the base as well, so the sandbox causes them and not this build:
- `test_install_person.py`: 10 tests (`test_a_shell_line_never_leaves_a_person_s_yes_on_a_timer` ×7,
  `test_units_only_asks_before_a_changed_timer_runs_and_keeps_the_yes`,
  `test_replace_and_units_only_ask_nobody_under_an_agent`,
  `test_an_install_whose_python_goes_while_it_runs_asks_its_person[removed]`)
- `test_terminal_walk.py`: `test_live_a_run_whose_starter_ended_is_not_a_persons[shared|own]`

When run under a claude process, those tests skip, and the two files then give 433 passed and 50
skipped. They read the process tree and the terminal. Here, under tini and runuser, there is none
that looks like a person's.

None of the tests added or changed waits on time, a process or a socket, so no test needs the five
repeats.

## Decisions the design left open

1. **The summary line of the no-guide answer is the bare SUMMARY, and it is left out when the
   module has none.**
   - What it covers: the design says "its `SUMMARY`, then …", without a form. `moxi NAME` for a
     module with no command prints `NAME: summary` on stderr. Here the SUMMARY stands alone on
     stdout.
   - Weight: light (words only). It forecloses nothing.
2. **An absent module also gets the stray note, as `moxi NAME` gives it.**
   - What it covers: the table says "the reason and the install line, as `moxi NAME` gives them".
     `moxi NAME` adds a line when a stray copy of the module sits elsewhere. `strays.copy_of` writes
     nothing, so the command still only reads.
   - Weight: light. It forecloses nothing: remove the line if the lead wants exactly two.
3. **The no-command words.** The design gives no exact text. The build uses `NAME has no guide and
   no command of its own; other packages call it.`, close to the words `moxi NAME` already uses.
   - Weight: light.
4. **The words of `moxi guide` alone.** The design gives no exact text.
   - With guides, it prints `Packages with a guide:`, two-space-indented rows of name and words,
     then `Print one: moxi guide NAME`.
   - With none, it prints `No installed package has a guide. moxi modules lists the installed
     ones.`
   - Broken modules are left out of the list.
   - Weight: light. turns' note (B16) names `moxi guide NAME`, not this list.
5. **A name that isn't spelled as a module name** is refused on stderr with exit 2, in the words
   `moxi NAME` uses, without the whole usage text.
   - What it covers: the design's table has no row for it, and this is the nearest to row 3.
   - Weight: light.
6. **A guide with no line break at its end gets one**, so the shell prompt doesn't run on.
   Otherwise the text prints as written. Weight: light.
7. **Where `GUIDE` sits in `KNOWN`**: right after `START_LINE`. The order pins in
   `test_known_holds_every_name_once_in_order` changed to match. Weight: light.

Skills: no skill is present here. I followed CONTRIBUTING.md and the repo's existing patterns,
following the earlier `START_LINE` commit `65dee87e3`. There was no module-shaping skill, so the
public surface follows the design's words. Switches: none was added. No deploy step.

## The cloud session

- **The notes copy**
  - Where: `/home/user/moxi-notes`, beside the moxi checkout. It holds 785M in 38,012 files. Its
    clone time can't be told from here: it was there before the first command.
  - Files read, all in `notes/designs/start-line-per-package/`:
    - `cloud-prompt-b15.md`
    - `brief-b15-build-1.md`
    - the head of `base-b15-1.md` (the same commission block as the brief)
    - `note-b15.md`
    - `slices-b15.txt`
    - `design.md`: sections 1 and 2, the guide in section 3 (with "the note over the lines"),
      "The lines and the guides" in section 4, sections 8 and 9, and R10 and R11 of its data
      block
  - Missing files: none that this build needed. The brief names `b15-build.md` as the report and
    `lead-notes.md` and the earlier stages' build reports as reading. The design names
    `code-facts.md`, `rulings-read.md` and `guide-trial.md`. These exist (except `b15-build.md`,
    which this file stands in for), and the scope needed none of them.
- **What this session could not do that a builder on the lead's computer does**
  - It ran no `moxi rounds` commands (claim, next, check, merge-target, finish, switch).
  - It had no mini-2 or mac-1, and no `moxi remote run`.
  - The commit step ran without `moxi repo rules` and with no Commit-Check trailer, as the cloud
    prompt says.
  - No skills were available (commit, module-shaping).
  - It could not do Firefox and WebKit runs, the render set, or a look at a render's picture.
- **Installs and workarounds**
  - `/etc/uv/uv.toml` with native-tls, the `checker` user, uv, the CA bundle and tini: about 1
    minute.
  - `uv sync`: about 2 minutes, in the background.
  - The Playwright Chromium symlink: revision 1248 asked for, 1243 installed, linked under
    `/home/checker/.cache/ms-playwright`. Under a minute.
  - Each `uv run` rebuilt the workspace's packages, a few seconds per run.
  - Rerunning the person-at-a-terminal tests detached at the base, to show they fail there too:
    about 2 minutes.
- **Times (UTC)**
  - First command: 2026-12-30 23:58:01.
  - Last code push: 2026-12-31 00:27:55. The push of this report follows it.
  - Test and check runs took about 15 of the roughly 32 minutes of wall time.
- **Tokens**, from this session's transcript
  (`/root/.claude/projects/-home-user/<session>.jsonl`), taken at 2026-12-31 00:28:08:
  - input_tokens 154
  - cache_read_input_tokens 11,101,150
  - cache_creation_input_tokens 162,320
  - output_tokens 34,788
  - requests: 81

## Hand-in

state: done
left: none
owed: Windows run of the core and moxi-dev suites on mini-2: `uv run --locked python -m pytest -n 2 packages/moxi/tests` then `uv run --locked python -m pytest -n 2 packages/moxi-dev/tests`
owed: macOS run of the same two on mac-1: `uv run --locked python -m pytest -n 2 packages/moxi/tests` then `uv run --locked python -m pytest -n 2 packages/moxi-dev/tests`
owed: moxi-dev's browser tests in Firefox and WebKit: `uv run --locked python -m pytest -m browser packages/moxi-dev/tests` with each browser
owed: the 12 person-at-a-terminal tests of packages/moxi/tests/test_install_person.py and test_terminal_walk.py on a machine with a real terminal: `uv run --locked python -m pytest -n 2 packages/moxi/tests/test_install_person.py packages/moxi/tests/test_terminal_walk.py` (they fail here at the base as well)
owed: `moxi rounds check moxi/start-line-per-package B15 --wait` at the tip

All four slices are built and committed on `claude/cloud-build-slp-b15`, in four commits. No render
set is owed: neither package has a page. The changelog lines are under Unreleased, and none is in a
dated section.
