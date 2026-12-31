# b2-build: step-up-count, stage B2 (rounds-broken-mark), built in a cloud session

Branch `claude/cloud-build-suc-b2`, base f621d796121235551e8f5f9aa79fc283b11cc64b.
Built in a Linux cloud sandbox (4 cores, Python 3.12.3), where every test ran as the
user `checker`. No slice was on the branch before this session.

## S1: which flows take the mark (commit 25c806f87)

**What it built.**
- `stepping.next_level(flow, settings, steps=None)` gives the next level: the first flow
  after `flow` in `tiers` that `judge_from` calls a step up. It is None for the last flow
  of `tiers`, a flow outside `tiers`, a flow the config doesn't have, and a flow that no
  later flow is a step up from.
- `small_fixes.takes_mark(flow, steps, settings)` says which flows take the mark: a flow
  with no design step, or one with a next level. It reads the project's configured flows
  and `tiers`, and never the names track, fix, small or full.
- `opening.open_round` judges the flow the round follows once it is open, after any
  step up its checklist marks make (`once_open`). It passes that flow to
  `small_fixes.opening_unmet` as `after`.
  - An opening with `--broken` whose flow has a design step tells nobody: `Opened.tells`
    is False.
  - `cli._broken_lines` then prints the `broken:` line alone.
- `opening_unmet` now treats `--broken` and `--asked` separately:
  - `--broken` on a round that takes no mark is refused. The refusal says the flow takes
    no such mark ("it has a design step and no level above it in the tiers (...)") and
    names the flow to give (`what is missing is --flow fix`).
  - When the checklist marks step the round up to a flow that takes no mark, the
    refusal says what is missing is `--checklist none`.
  - Every other refusal of `--broken` (a proof of no known shape) names the round's own
    flow.
  - `broken_options` leaves `--checklist none` out for a flow with a design step.
  - `--asked` is unchanged: it is still refused on a flow with a design step.
- `--broken`'s help: "for a round whose flow, once open, has a level above it in the tiers
  or no design step: ... recorded and shown, and, where the flow has no design step, told
  to the project's lead, since there it goes past the small fixes' list ...". It no
  longer holds the option to grouped projects.
- The docstrings of opening.py and small_fixes.py were updated to match.

**Files:** `stepping.py`, `small_fixes.py`, `opening.py`, `cli.py`, `tests/test_small_fixes.py`,
`tests/test_stepping.py`.

**Tests added.**
- test_stepping.py:
  - `test_the_next_level_is_the_next_flow_of_the_tiers_a_step_up_reaches` (track, fix,
    small, full, a flow outside the tiers, no such flow)
  - `test_the_next_level_passes_over_a_flow_that_is_no_step_up`
  - `test_a_flow_no_later_flow_is_a_step_up_from_has_no_next_level`
  - `test_the_next_level_reads_the_steps_given`
- test_small_fixes.py:
  - `test_broken_on_small_is_taken_shown_listed_and_tells_nobody` (in a project with
    `any` and one with `grouped`)
  - `test_broken_on_the_last_flow_of_the_tiers_is_refused_and_names_one_that_takes_it`
    (runs the printed command)
  - `test_broken_on_a_flow_the_tiers_do_not_list_is_refused`
  - `test_broken_on_full_is_taken_where_the_tiers_have_a_flow_above_it`
  - `test_broken_with_marks_that_step_up_to_a_flow_with_a_level_above_is_taken`
  - `test_broken_with_marks_that_step_up_to_full_is_refused` (runs the printed command)
  - `test_a_refusal_on_a_flow_with_a_design_step_names_it_and_leaves_checklist_out`
    (runs the printed command)
  - `test_the_help_of_broken_no_longer_holds_it_to_grouped_projects`

**Older assertions that changed, and why.** Each assumed that `--broken` is refused on
`small`, which is now one of the flows it is meant to be taken on.
- `test_broken_without_a_proof_or_with_a_wrong_one_is_refused`: the last case uses
  `--flow full` instead of `--flow small`, and the new words of the refusal.
- `test_a_broken_opening_that_lacks_an_option_is_given_the_whole_command`:
  - `defaults.flow` is `full` instead of `small`.
  - The case "a flow with a design" (`--flow small`) is now "a flow with no mark"
    (`--flow full`).
  - The whole command it expects is unchanged, and still runs as printed.
- `test_the_missing_flow_is_one_the_config_has_without_a_design`: it opens with
  `--flow full` instead of `fix`. Its rewritten `fix` has a design step and now has a
  level above it. It now asserts `--flow quick` directly.
- `test_asked_and_broken_with_a_design_step_are_refused_in_the_same_words` is replaced by
  `test_on_a_flow_with_a_design_step_asked_is_refused_and_broken_taken`. The two are no
  longer refused alike.

**Runs (cloud sandbox, Linux, `-n 2`).**
- test_small_fixes.py and test_stepping.py: 212 passed.
- test_open, test_checklist_marks, test_checklist_step_up, test_checklist_told,
  test_show, test_list, test_index and test_commission: 385 passed.
- `moxi-dev check --only names packages/rounds` and ruff on the touched files: pass.

**For the next slice.** `takes_mark` is the one judge, and `mark --broken` reads it with
the round's recorded flow and steps.

## S2: mark --broken, the event round.broken (commit 664216392)

**What it built.**
- `moxi rounds mark ROUND --broken use|data|landings --proof PTR`: `cli._mark_broken`
  calls `small_fixes.mark_broken`. It writes `round.broken` (`broken`, `proof`) through
  the write path, and its gates are:
  - the round has not ended (`ending.takes_new_work`), which covers both closed and
    dropped rounds;
  - the flow the round follows now takes the mark;
  - the round is no small-fix group's round, and was not opened with `--asked`;
  - the round is not marked already, at its opening or later;
  - the proof is a pointer.
- More refusals:
  - without `--proof`: "--broken and --proof go together";
  - `--proof` alone: "--proof goes with --broken";
  - a reason that is not one of the three;
  - a stage id or `--record` given with `--broken`.
- It sends no message. It prints `<round>   broken: R, proof PTR`.
- `broken_of` reads the mark from either event: the opening's first, else the first
  `round.broken`. `broken_items` gives the index item under `marked` for a later mark,
  and under `opening` as before. `show` and `list` (text and JSON) read it unchanged.
- `commission_unmet` still reads the opening alone, so a later mark lets no build past
  the small-fix list.
- `events.py` gains the type `round.broken` (both fields required).
- `state._HANDLERS` keeps it in the history (`_kept`).
- `board.py` gives it the words "marked a fix for something broken" and the step None
  (the round's card alone).
- The README has a new paragraph under Small fixes and a new row in the commands table;
  its `open` row and the small-fixes paragraph now limit only `--asked` to flows with no
  design step. The CHANGELOG has two entries.

**Files:** `small_fixes.py`, `cli.py`, `events.py`, `state.py`, `board.py`,
`tests/test_small_fixes.py`, `tests/test_events.py`, `README.md`, `CHANGELOG.md`.

The build touches the 12 files the note lists and no other.

**Tests added (case 10).**
- test_small_fixes.py:
  - `test_mark_broken_is_recorded_shown_and_listed_and_tells_nobody` (on track, fix and
    small)
  - `test_mark_broken_without_its_proof_or_with_a_wrong_one_is_refused` (4 cases; the
    printed command runs)
  - `test_mark_broken_on_a_flow_that_takes_no_mark_is_refused` (full)
  - `test_mark_broken_reads_the_flow_the_round_follows_now`
  - `test_mark_broken_is_taken_on_full_where_the_tiers_have_a_flow_above_it`
  - `test_mark_broken_on_a_group_an_asked_or_a_marked_round_is_refused`
  - `test_mark_broken_twice_is_refused_and_the_first_mark_stands`
  - `test_mark_broken_on_a_closed_round_is_refused`
  - `test_mark_broken_on_a_round_that_is_not_there_is_refused`
  - `test_a_later_mark_lets_no_build_past_the_list` (in a `grouped` project, the
    commission refusal of a marked round is the same, word for word, as that of an
    unmarked one)
  - `test_the_help_of_mark_names_broken`
- test_events.py:
  - `test_a_later_mark_of_a_fix_for_something_broken_needs_the_reason_and_the_proof`
- `test_the_types_are_the_ones_a_log_holds` gains `round.broken`.
- `test_state.py` and `test_board.py` cover the new type through their sets read from
  `events.TYPES`; neither file changed.

**What an older rounds shows for a log with the new event.**
- Readers don't check types, and `state.fold` sends an unknown type to `_kept`. So the
  log reads as before, with the event only in the history.
- The board's act reads "round broken" (the type's name in words), and the event
  belongs to the round's card alone (`EVENT_STEPS.get` gives None).
- `show` and `list` show no `broken:` line.
- An older rounds would refuse to append `round.broken` itself (`events.check`), but it
  never tries to.

**Runs (cloud sandbox, Linux).**
- test_small_fixes, test_stepping, test_events, test_state and test_board: 796 passed.
- **The whole rounds suite** (`-n 2`, not browser): 13501 passed, 68 failed, 7 skipped
  in 2451.7 s. All 68 failures are in `tests/test_rule.py`
  ("moxi rounds: error: unrecognized arguments: Q1").
  - The same file **is red at the base too**: 68 failed and 102 passed, in a worktree at
    f621d79 (removed since).
  - It comes from this sandbox's Python 3.12.3 argparse, which doesn't take the
    positional after the options `run()` passes. It is not a change of this build.
- **Rounds browser tests** in Chromium (`-m browser -n 2`): 246 passed in 817 s.
- `moxi-dev check --static`: exit 0, every gate pass. `moxi-dev check --only lint`:
  exit 0 (sync pass, lint pass). `--only names packages/rounds` and ruff: pass.
- No test added or changed waits on time, a process or a socket, so no five repeats were
  owed.

## Decisions the design left open

1. **The flow a refusal names on a flow that takes no mark** is the one the old
   refusal named, `_fix_only_flow`: `fix`, or the first flow by name with no design step
   and a build. A flow with no design step always takes the mark. Minor; it forecloses
   nothing, and `small` could be offered later.
2. **`mark --broken` on a flow that takes no mark gives `moxi rounds show ROUND`** as its
   fix line, since nothing else marks that round. Minor.
3. **`--asked` keeps its old rule** (refused on every flow with a design step). The design
   extends only `--broken`. Minor.
4. **Anyone may make the mark**, as with `mark --lead`; `--record` is refused with it
   (`--proof` is the pointer), and so is a stage id. Minor.
5. **"A closed round"** is read as any ended round, dropped rounds included, through
   `ending.takes_new_work`, which every other new-work verb uses. Minor.
6. **The index item id for a later mark is `marked`.** The opening's stays `opening`.
   `index.py`'s comment on `BROKEN` still names only `opening`: index.py isn't one of
   the 12 files, so I left it alone. The index count `DERIVED` is not raised, because no
   existing log derives differently and a marked round's row is made again on the
   append. Minor; a later build can mend the comment.
7. **`mark --broken` judges the round's recorded flow and steps** against the config's
   `tiers` now. A round moved by `mark --flow full` is refused, which a test holds.

No new restriction, no switch and no deploy step.

## The cloud session

- **The notes copy.**
  - It was at /home/user/moxi-notes, beside the checkout: 836M, 39747 files. It was
    already there at the first command, so I can't tell how long its clone took.
  - Read: notes/designs/step-up-count/cloud-prompt-b2.md, brief-b2-build-1.md,
    base-b2-1.md and note-b2.md, whole; design.md sections 2, 3 (with "Getting the mark
    made"), 7, 8 and 11. No file I was sent to was missing.
  - lead-notes.md was not read: its round's earlier build reports don't exist yet (B1
    comes after B2).
- **What this session could not do that a builder on the lead's computer does.**
  - No `moxi rounds` claim, next, check, merge-target, finish or switch: there is no
    round store here.
  - No Windows (mini-2) or macOS (mac-1) runs, and no `moxi remote run`.
  - The commit step had no `moxi repo rules` and no Commit-Check trailer. Messages end
    with `[skip ci]` instead.
  - No skill was here: no module-shaping and no commit skill. For module-shaping I read
    CONTRIBUTING.md instead. The new public surface is one verb form and one event type,
    each beside its likes: `mark --flow` and `flow.changed`.
  - No Firefox or WebKit runs, and no render set.
- **What I had to install or work around, with the time each cost.**
  - The uv config, the `checker` user, uv and the CA bundle copied, the safe.directory
    entries, and tini from apt: about 1 min, in the background while I read.
  - Chromium symlinked under the revision Playwright asks for (1248 to the installed
    1243): under 1 min.
  - The baseline run I started at the top picked up my edits as I made them. I stopped
    it after 3 min and checked the red file at the base in a separate worktree instead
    (about 3 min).
- **A slip.** S1's commit message lacks the blank line after its subject, so git reads
  the whole message as its subject. The commit was pushed, so it was not amended.
- **Times (UTC).**
  - First command: 15:18:43.
  - Last push: the push of this report, a little after 16:40.
  - About 70 of the roughly 82 minutes of wall time went to test and check runs: whole
    suite 41 min, browser 13.6 min, static check 4.3 min, the base re-run of test_rule
    2.5 min, targeted runs about 5 min, lint about 1 min, and the stopped baseline 3 min.
- **Tokens**, from /root/.claude/projects/-home-user/<session>.jsonl, summed once per
  message id at 16:28:50 UTC:
  - input_tokens: 163
  - cache_read_input_tokens: 12,288,780
  - cache_creation_input_tokens: 166,374
  - output_tokens: 52,004
  - requests: 87

## Hand-in

state: done
left: none
owed: uv run --locked python -m pytest packages/rounds -n 2 (on Windows, mini-2)
owed: uv run --locked python -m pytest packages/rounds -n 2 (on macOS, mac-1)
owed: uv run --locked python -m pytest packages/rounds -m browser -n 2 --ui-browser firefox
owed: uv run --locked python -m pytest packages/rounds -m browser -n 2 --ui-browser webkit
owed: moxi rounds check moxi/step-up-count B2 --wait (the lead or the queue sends it)

Both slices are committed and pushed: S1 in 25c806f87 and S2 in 664216392. The rounds
suite passes in this sandbox except test_rule.py, which fails the same way at the base.
That file should be green on the lead's computer, and the check will show it. No render
set is owed: no page's files changed. The lead queues the finish.
