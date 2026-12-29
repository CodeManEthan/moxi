# Build report: moxi/home-project-form, stage B10 (cloud session)

Branch `claude/cloud-build-hpf-b10`, cut at `a1b34f74b9e9cf30c4f59bcb3f5304510d113dbb`.
One slice, the whole stage. Every run below was made in the cloud sandbox (Linux, 4
cores, Python 3.12.3), as the user `checker`, never on a test machine.

## Slice 1: B10, the whole stage

**Commit** `b9d01e1c` "rounds: add the flow track, and name what ends a close's waits".
Package: rounds alone.

### What it built

- **The flow `track`** (`flows.BUILT_IN`, first of the four): `build` by the builder at
  the second tier, then `finish` by the builder. It is first in the `tiers` default
  (`settings.toml`): `["track", "fix", "small", "full"]`.
- **The key `without`** on a flow's `build` entry. It takes `render`, `ratify` or both
  (`flows.WITHOUT`). `flows.has` reads it through the new `flows.left_out(steps)`, so
  everything that already asked `flows.has` follows with no change of its own: the step
  rows and their order (`steps.order`), the finish gates, the commission block's finish
  line, the check, the board, the numbers, `decisions.not_ratified` and so the close.
  `flows.entry_of(steps, "render")` is None where it is left out. The config check
  (`flows.check`, which `moxi config rounds check` and `moxi config set` run) refuses a
  `without` that is no list, a name other than the two, a step the same flow also
  lists, and the key on any entry but `build`.
- **A round's record keeps the key**: `open` records the flow's entries as before, so
  `without` is in the round's log and a later config edit does not reach the round.
  A step up to `fix` records that flow's entries, which have no `without`, so both
  steps are back.
- **No owed question, no warning, where the flow has no render step.**
  `render_step.owed_item` gives None when the round's flow has no `render` step, so a
  build at `track` that finishes with web files in a project with no `render.command`
  opens no question on the project's list (the lead's note L18). `next`'s warning
  "changes web files and ... sets no render.command" is not given there either (my
  decision D4).
- **`next` names the command that ends each thing the close waits for.**
  `closing.ends(state, name)` gives, by the line `closing.waits` gives, the command
  for: a question (`steps.answer`), a waiting item (`waits.mark_line`), a switch
  (`switches.mark_line`, or `moxi rounds installed` for an install step), a missing
  report that declares a build's decisions (`closing.report_line`), a decision the
  operator rules (`decisions.rule_line`), a minor decision the lead settles
  (`decisions.settle_line`), and a done-when line a retro report must answer
  (`closing.retro_line`). `closing.waits` and its lines are unchanged, and `show` and
  the board read them as before. `next_step.read` gives `close = {"waits": [...],
  "ends": [...]}`, the two lists in step; for a round at no step `as_text` prints one
  `close waits for: <line>` for each, with `  fix: <command>` under it.
- **`commission` in a repo with no commit.** `Git.has_commit()` (`git rev-list
  --max-count=1 --all`) is read before the target; with none the one unmet condition is
  "the repo of KEY at ROOT has no commit, so there is nothing to cut a build's branch
  from", and its fix is `commissioning.first_commit_line(root)`: `git -C FOLDER commit
  --allow-empty -m "First commit"`, the folder quoted for the platform's shell. It is
  the same with `into` set, unset, or naming a branch that isn't there. A target branch
  missing from a repo that has commits keeps the "set into" advice.
- **README**: the flows table and the paragraph on `track` and `without` (with the
  note the lead asked for, L22: a move between flows compares listed steps only, so a
  move to a flow of one's own whose `build` leaves out `ratify` is not refused as losing
  a step); the Closing section's new `next` output with an example; the `tiers` default;
  the built-in flow names; `commission`'s words for a repo with no commit. **CHANGELOG**:
  four bullets at the top of Unreleased.

### Files

`src/moxi_rounds/`: `flows.py`, `closing.py`, `next_step.py`, `commissioning.py`,
`gitreads.py`, `render_step.py`, `settings.toml`. `README.md`, `CHANGELOG.md`.
Tests: `test_track_flow.py` (new), `test_flows.py`, `test_commission.py`,
`test_closing.py`, `test_next.py`, and one-line pins of the flow list or the tiers in
`test_open.py`, `test_stepping.py`, `test_settings.py`, `test_project_settings.py`,
`test_fix_step.py`, `test_render_owed.py`. The design's estimate was about 11 files;
`gitreads.py` and `render_step.py` are the two source files beyond its list, and the
rest of the difference is tests that pin the set of built-in flows.

### Tests, by name

The design's row for B10, and the test that covers each part:

| Owed | Test |
|---|---|
| `without` with each name it takes | `test_flows.py::test_a_build_entry_may_leave_out_render_and_ratify` (4 cases) |
| another name | `test_without_takes_no_other_step` (8 cases), `test_a_without_that_is_no_list_of_names_is_refused` (3), `test_only_the_build_entry_takes_without` (2) |
| a step the flow also lists | `test_a_step_the_flow_lists_and_leaves_out_is_refused` |
| a round at `track` from open to closed, in a project with a page judge's command | `test_track_flow.py::test_a_round_at_track_closes_at_its_finish_where_the_project_has_a_page_judge` (real git: open, commission, commit of a page, check, finish, closed; no render run, no verdict, no project question) |
| ... and in one without a test command | `test_a_round_at_track_closes_at_its_finish_where_the_project_has_no_test_command` (no check run, no question, no warning) |
| a flow of a person's own with `build`, `finish` and no `without`: `next` names the command for the report | `test_a_flow_of_ones_own_without_the_key_waits_for_the_report_and_next_names_it` |
| each other thing that can hold the close | `test_an_open_question_holds_the_close_and_next_names_its_ruling`, `test_a_waiting_item_holds_the_close_and_next_names_its_mark`, `test_a_switch_holds_the_close_and_next_names_its_mark`, `test_a_minor_decision_not_settled_holds_the_close_and_next_names_its_mark`, `test_each_thing_waited_for_is_on_a_line_of_its_own_with_its_command` |
| a step up brings both steps back | `test_a_step_up_from_track_brings_the_judge_and_the_ratifying_back`, `test_a_move_down_to_track_is_the_operators` |
| `commission` in a repo with no commit, with `into` set and not | `test_commission.py::test_a_repo_with_no_commit_is_refused_with_the_command_that_makes_one` (`into` unset, set to the unborn branch, set to a branch that isn't there; the command as written is then run and the same commission goes through), `test_a_missing_target_in_a_repo_with_commits_keeps_the_advice_to_set_into` |

Also new: `test_track_is_a_build_and_its_finish_without_the_judge_and_the_ratifying`,
`test_track_is_the_lightest_tier`, `test_a_round_records_without_at_its_opening_and_keeps_it`,
`test_an_open_build_at_track_that_changes_a_page_gets_no_warning_of_the_judge`,
`test_a_finished_round_at_track_waits_for_nothing`,
`test_a_line_of_a_step_has_no_command_of_the_close`,
`test_a_close_that_waits_for_nothing_says_so_in_one_line`,
`test_flows.py::test_a_flow_with_no_build_leaves_nothing_out`.

### Runs (all in the cloud sandbox)

| Run | Result |
|---|---|
| `uv run --locked python -m pytest packages/rounds/tests -n 2 -q` (the whole suite, once, 27 min 20 s) | 12,681 passed, 5 skipped, **70 failed** |
| of the 70: `test_rule.py`, 68 tests | **red at the base as well**: the same 68 fail with the stage's changes stashed (`68 failed, 102 passed`). Every one is `moxi rounds: error: unrecognized arguments: Q1` (or `withdraw:Q1`, `park:Q1`) from the argument parser, on this place's Python 3.12.3. Not mended, not caused by this stage. |
| of the 70: `test_fix_step.py::...in_each_built_in_flow[track]` and `test_render_owed.py::test_a_criss_cross_with_two_merge_bases_reads_from_the_builds_base` | mine: the first ran over every built-in flow and `track` has no `fix` step; the second handed `owed_item` no state. Both tests changed, then rerun green (next row). |
| the eight touched or nearest files again after those two fixes (`test_fix_step`, `test_render_owed`, `test_track_flow`, `test_flows`, `test_commission`, `test_closing`, `test_next`, `test_keep_sorted`) | 475 passed |
| `test_track_flow.py` and `test_commission.py`, five times in a row at `-n 2` (they start git and a check process) | 106 passed, five times |
| browser, Chromium, `-m browser -n 2`: `test_browser_acts`, `_answers`, `_home_feed`, `_home_pins`, `_home_questions`, `_round`, `_rounds` | 85 passed in 3 min 43 s |
| browser, Chromium, `-m browser -n 2`: `test_browser_page.py` | 128 passed in 5 min 55 s |
| `uv run --locked moxi-dev check --static` | exit 0: tags, refs, names, ruff, release, pronouns, machine, times, reads, starts pass |
| `uv run --locked moxi-dev check --only lint packages/rounds` | exit 0: 3 import contracts kept, deptry clean |
| `uv run --locked moxi-dev check --only names packages/rounds`, `ruff check packages/rounds`, before the commit | both pass |

**The whole suite was not run a second time** after the two test fixes and a re-wrap of
one import list and one docstring; the files they are in were run again instead. An
earlier whole run was started before the tests were written and stopped after 2 minutes
to keep to one pytest run at a time; it counts for nothing.

No timed test failed on its bound. No harness was started. No probe ran moxi code
outside pytest: the one probe (what `next` says for a round at `track` with no stage)
was a throwaway test in the package's own tests folder, under its fence, removed
before the commit.

### What the next stage (B8) must know

- `--flow track` works by its name today. The setting `tracked_projects`, the flow
  chosen for a new round and the question are untouched.
- In a project whose `small_fixes` is `grouped`, opening a round on `track` is refused
  as for any flow with no design step (the existing rule, `small_fixes`), unless the
  opening carries `--broken` and `--proof` or `moxi rounds fix group` makes it. `any`
  is the default. B8's "a new round in a tracked project follows track" meets that
  rule in such a project.
- A round opened on `track` whose opening marks a checklist item steps up to `full` at
  its opening, as any flow with no design step does (`stepping`, existing).
- A computer whose config sets `tiers` itself keeps its own list, without `track`.
  There `open --flow track` still works, and a move from or to `track` is the
  operator's ("not among the tiers"). See the switch below.

## Decisions the design left open

| Id | Decision | Weight | Forecloses |
|---|---|---|---|
| D1 | **How `next` prints it.** One `close waits for: <line>` for each thing, `  fix: <command>` under it, in place of one line joining them with `; `. With one thing waited for, the first line is as it was. `show` keeps its one line. `--json` gains `ends` in `close`, a list in step with `waits`. | minor | nothing; a script that read the joined line of `next` reads several lines now |
| D2 | **A switch's command is its mark** (`moxi rounds mark ROUND N<n> --done [--record PTR]`, `moxi rounds installed` for an install step), not the operator's `N<n>=on\|off` ruling. The close reads the log alone, and who owes a switch is read from the core. A due switch the lead owes has its own group in `next` already. | minor | nothing |
| D3 | **A step, a stage or an open build has no command in `ends`** (None): the group of the step that is next names it. Checked for the one case with no stage at all: a round at `track` with nothing declared gets a `commission` group with its command. | minor | nothing |
| D4 | **The warning goes with the question.** The lead's note asked only that no owed question is opened where the flow has no `render` step. I also left out `next`'s warning that no agent looks at the pages: its fix line says builds are judged once `render.command` is set, which is not so at `track`. | minor | nothing |
| D5 | **The done-when line gets a command too** (`closing.retro_line`), though 9.5 does not list it among what holds a close: the rule there is that whatever the close waits for is named with its command. | minor | nothing |
| D6 | **"No commit at all" is read as no commit any ref reaches** (`rev-list --all`). A repo whose only commits are under tags or remote branches has commits, and gets the advice to set `into`, as before. The check comes after the branch's name and the one-open-build-per-branch condition, and before the target. | minor | nothing |
| D7 | **The key on any entry but `build` is refused**, by the rule that already refuses a key a step does not take. The design says the `build` entry gets the key; it does not say what another entry with it gets. | minor | nothing |
| D8 | **A `without` of `[]` is accepted** and leaves nothing out. A name twice in the list is accepted too. | minor | nothing |
| D9 | **Without the module-shaping skill** (not in this place; CONTRIBUTING.md read whole in its stead). New public names, each beside what it serves and none in the core: `flows.WITHOUT`, `flows.left_out`, `closing.ends`, `closing.report_line`, `closing.retro_line`, `closing.INSTALLED`, `commissioning.first_commit_line`, `Git.has_commit`. New public surface a person sees: the flow `track`, the config key `without`, the `ends` list in `next --json`, two new lines of output. Nothing is removed or renamed. | minor | nothing |

None is major. Nothing was left out as a new restriction or a lost capability.

**A switch, written here since there is no round store** (`moxi rounds switch
moxi/home-project-form --what ... --needs lead --stage B10`): on a computer whose
rounds config sets `tiers` itself, add `track` at its front, so that a move up from
`track` is the lead's: `moxi config set rounds tiers --add track` puts it at the end,
so write the list whole, `track` first. Where `tiers` is not set, nothing is needed. I
could not read the operator's config from here to say which it is.

**No deploy step** beyond that: no config key added, no preset, no migration.

**Check result:** `moxi rounds check` was not run (no round store here; the queue
sends it). CI was not started: every commit ends in `[skip ci]`.

## The cloud session

**The notes copy.** At `/home/user/moxi-notes`, beside `/home/user/moxi` (and
`/home/user/loadout`, left alone). `du -sh`: 730M. Files: 35,032 outside `.git`, 35,065
with it. How long its clone took I can't tell: its `.git/HEAD` is stamped 11:27:25 UTC,
6 seconds before my first command, and nothing records when the clone began. Nothing
in it was changed.

Read from it, all under `notes/designs/home-project-form/`: `cloud-prompt-b10.md`,
`brief-b10-build-1.md`, `base-b10-1.md`, `note-b10.md` (each whole);
`b10-commission.txt`; `design.md` sections 1, 9 (9.1 to 9.5), 10, 11 and the data block
down to the B11 entry; `lead-notes.md`, its lines on B10 (L18, L22, the release and
the commission) and what stands around them; `design-records.md`, the lines that name
B10, track and the close; and the first 80 lines of `queue-hpf-b10-vb1.md`, which
turned out to be the checker's brief and gave me nothing to build from.

Sent to and not there:
- **The earlier stages' build reports in the round folder** (the brief's "repo's lines
  for build"): the folder holds no `b<n>-build.md` of any stage. I went on without
  them; B10 waits for no stage.
- **`b10-build.md`** (the brief: "their sections in b10-build.md"): not there, and no
  slice was committed before mine, so nothing was missed.
- **The module-shaping skill** (the commission's checklist line): no skill is in this
  place. CONTRIBUTING.md stood in; see D9.

**What this session could not do that a builder on the lead's computer does.**
- The rounds commands (`claim`, `next`, `check`, `merge-target`, `finish`, `switch`): none run; the switch is written above.
- The test machines: no Windows run on mini-2, no macOS run on mac-1.
- The commit step: no `moxi repo rules`, so no Commit-Check line; committed by hand in the repo's style, under the identity this place has, with `[skip ci]` last.
- Skills: none loaded (module-shaping, the commit skill).
- Firefox and WebKit, a render set, a look at a render test's picture: not tried.
- The brief's round-folder report: written here as `CLOUD-REPORT.md` in its place.

**Installed or worked around.**
- uv's trust of the system certificates, the user `checker`, uv and the CA bundle copied, `safe.directory`, tini from apt: 6 seconds in all.
- The first `uv run` built the workspace's packages: about 1 minute.
- Chromium: the preinstalled revision 1243 linked under the names Playwright asks for (`chromium-1248`, `chromium_headless_shell-1248`, `ffmpeg-1013`) in `/home/checker/.cache/ms-playwright`: under a minute. The browser tests ran on it without a complaint about the revision.
- `--static` takes no `--base`: one failed start, seconds.
- pytest has no repeat option here: the five repeats were five runs in a row.
- The harness moved one foreground run (143 s) to the background by itself; I waited for its result before going on.

**Times (UTC).** First command 11:27:31. The stage's commit was pushed at 12:20. This
report's push follows its writing at about 12:35. Of about 68 minutes of wall time,
about 50 were test and check runs: the whole suite 27 min 20 s, the stopped first run
2 min, the smaller pytest runs about 6 min, the five repeats under 1 min, the browser
parts 9 min 38 s, `--static` 3 min 11 s, lint, names and ruff about 1 min.

**Token count**, taken at 12:31:49 UTC from the newest transcript under
`/root/.claude/projects`, each assistant message id counted once: input 166; cache
read 15,156,052; cache creation 228,485; output 59,234; requests 87. What came after
that moment, this report included, is not in the figures.

## Hand-in

state: done
left: none
owed: the rounds suite on Windows (mini-2), from the repo's root: `uv run --locked python -m pytest packages/rounds/tests -n 2 -q`
owed: the rounds suite on macOS (mac-1), from the repo's root: `timeout -s INT -k 30 3600 uv run --locked python -m pytest packages/rounds/tests -n 2 -q`
owed: the rounds browser tests in Firefox: `timeout -s INT -k 30 1800 uv run --locked python -m pytest packages/rounds/tests -m browser --ui-browser firefox -n 2 -q`
owed: the rounds browser tests in WebKit: `timeout -s INT -k 30 1800 uv run --locked python -m pytest packages/rounds/tests -m browser --ui-browser webkit -n 2 -q`
owed: `test_rule.py` on the lead's computer, to learn whether its 68 failures are this sandbox's alone (they fail at the base here too): `timeout -s INT -k 30 600 uv run --locked python -m pytest packages/rounds/tests/test_rule.py -n 2 -q`
owed: the whole rounds suite once more at the tip, since two tests and two wrapped lines changed after the one whole run here: `timeout -s INT -k 30 3600 uv run --locked python -m pytest packages/rounds/tests -n 2 -q`
owed: the check at the tip, sent by the queue: `moxi rounds check moxi/home-project-form B10 --wait`
owed: where the computer's rounds config sets `tiers`, `track` written first in it (the switch above)

The stage is built in one commit, `b9d01e1c`, on `claude/cloud-build-hpf-b10`, cut at
`a1b34f74b9e9cf30c4f59bcb3f5304510d113dbb`; the lead's branch for it is
`rounds-track-flow`. Nothing is in the tree uncommitted. No render set is owed: the
stage changes no page file (no `web/` folder, `page.py` or `pagehandlers.py`), so it
adds no render test either. The builder does not finish: the lead queues the finish
after the check. The `--ui-browser` option in the two browser lines is read from
moxi-dev's CI tests, not tried here. Nothing of mine is still running.
