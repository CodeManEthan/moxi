# b1-build: finished-rounds-told, stage B1 (cloud build)

Branch `claude/cloud-build-frd-b1`, from f9af1df168cffae91e08ba07e9eef1799573a113. One slice of the three is built: S1. S2 and S3 are left (see Hand-in). Nothing was committed on this branch since the base before this build.

## S1: the sentence and its three sources

Commit: a0d1cc2d7 (`rounds: take a round's finished line at its first commission`).

What it built:
- New `packages/rounds/src/moxi_rounds/finished.py`: the sentence rule (one line, at most 320 characters, or `quiet`), the `finished.line` event and its readers (`recorded`, `missing_recorded`, `designed`, `first_commission`), the typed refusal (`typed_unmet`), what a commission records (`at_commission`), and `write_line` for `moxi rounds finished ROUND --line TEXT`.
- `events.py`, `state.py`, `board.py`: the `finished.line` event type (line, by, source, version, record, missing, self_start), its `_kept` handler and its board rows.
- `commissioning.commission(..., finished_line=None)`: the option is checked and recorded with the build, in the same append. At a round's first commission with no option it records the design's field (author: who froze the version, with `version`), or `missing` (with `self_start` from the self-start). A later commission without the option records nothing. `commission` itself refuses no one for want of a sentence.
- `cli.py`: `--finished-line TEXT` on `commission`. The typed command runs `_refuse_commission_without_line` before it calls `commissioning.commission`, so the refusal is in the typed command only. It refuses a round's first commission when none of the three sources is there, writes nothing, and prints the same command with `--finished-line TEXT` added. The new verb `moxi rounds finished ROUND --line TEXT` works from the round's opening, also on a closed or dropped round. `fold` prints a note on stderr when the block gives no `finished_line`, and refuses nothing.
- `design_block.py`, `freezing.py`: an optional top-level `finished_line` key, checked by the same rule (left empty, as the empty block gives it, it counts as none). The freeze stores it in `declared`.
- `small_fixes.py`: the small-fix maker commissions with `finished_line="quiet"`.
- `next_step.py`: `next`'s commission line adds `--finished-line TEXT` while the typed command would refuse. Without this, the command `next` prints would be refused (decision D3).

Tests (all in packages/rounds):
- New `tests/test_finished.py`, 18 tests: `test_a_typed_first_commission_under_a_design_frozen_without_the_field_is_refused`, `test_a_typed_first_commission_in_a_flow_with_no_design_is_refused` (each checks that nothing is written, then runs the printed command with TEXT filled in), `test_the_designs_field_counts_and_is_recorded_with_its_author`, `test_a_line_recorded_ahead_counts_and_the_commission_records_nothing_more` (written by the queue keeper), `test_a_sentence_given_later_replaces_the_one_recorded`, `test_a_sentence_that_is_not_one_is_refused_in_each_way_of_giving_it` (3 cases), `test_a_designs_field_that_is_not_a_sentence_is_refused_at_the_fold`, `test_fold_notes_a_missing_field_and_refuses_nothing`, `test_a_program_calling_commission_without_a_sentence_goes_ahead_and_records_it`, `test_the_self_start_commissions_without_a_sentence_and_records_that` (fix flow), `test_the_self_start_commissions_a_designed_round_without_a_sentence`, `test_a_round_whose_first_commission_is_on_record_is_refused_nowhere` (a build on record with no line, dropped, then a new typed commission), `test_a_line_is_recorded_on_a_dropped_round`, `test_checked_refuses_with_the_fix_given`, `test_next_names_the_option_until_a_line_is_there`.
- `tests/test_small_fixes.py`: the grouped round the maker opens records `quiet` (in the existing grouping test), and an event-list test now expects the `finished.line` entry.
- Existing tests of the typed commission given `--finished-line quiet` (a mechanical change, no behaviour change): test_briefing, test_claim, test_commission, test_commission_block, test_driving, test_fix_step, test_hand_in, test_next, test_small_fixes. test_commission_kind and test_next instead record the line ahead in a fixture, so their printed-command assertions stand unchanged. test_scripted_round fills the new TEXT placeholder `next` names. test_events lists the new type. test_design_block fills the new key. test_render_rule and test_board read past the new trailing event or the new option.

Runs (this cloud sandbox, Linux, 4 cores, -n 2):
- Whole rounds suite, non-browser: 12834 passed, 71 failed, 6 skipped in 25:52. Three of the failures were mine (test_board, test_design_block, test_render_rule, fixed above and re-run green: 511 passed over those files with test_finished and test_small_fixes). The other 68 are all in `tests/test_rule.py` (`moxi rounds: error: unrecognized arguments: Q1`). They fail the same way at the base: with my changes stashed, the same four files gave 68 failed, 470 passed.
- Rounds browser tests in Chromium: 228 passed in 10:15 (`-m browser`, after Chromium was linked under the revision Playwright asks for).
- `uv run --locked moxi-dev check --only names packages/rounds`: exit 0. `ruff check packages/rounds`: all checks passed.

What the next slice must know:
- `finished.line` events hold the sentence; `finished.recorded(state)` reads the newest one, and `missing_recorded` says a first commission went ahead without one. S3's request for a missing sentence and its description fallback read these.
- Nothing is told yet (B3), so "until it is told" never stops a write here.

## Decisions the design left open

- D1 (minor, forecloses nothing): anyone who may run `finished --line` writes the sentence. The design says the lead and the queue keeper "may both write it". I added no refusal for others, because a new restriction the design didn't ask for is not mine to ship. The author is recorded.
- D2 (minor, forecloses nothing): the typed refusal reads the round's log before the commission, not under its lock. A race only lets a typed commission through without a sentence, which then records `missing` as a program's does.
- D3 (minor, forecloses nothing): `next_step.py` is outside the design's file list. Without it, the commission `next` prints is refused for a new round, and the scripted-round tests fail.
- D4 (minor): a sentence is stored stripped; `quiet` is the exact word.
- D5 (minor): a self-start or program first commission records a `finished.line` with `missing: true` and no line. The request for a sentence (S3) reads that.

## The cloud session

- Notes copy: /home/user/moxi-notes (beside the moxi checkout). 757M, 36456 files (its export manifest counts 36455 files plus itself). Its clone time could not be told: it was there at my first command. Read whole: notes/designs/finished-rounds-told/cloud-prompt-b1.md, brief-b1-build-1.md, note-b1.md, lead-notes.md, design.md, design-records.md, slices-b1.txt. Read in part: round-note.md (its head), moxi-notes-export.json. No file the brief or design named was missing. The skill the brief names (module-shaping) and the earlier stages' build reports don't exist here: this is the round's first build stage, so there are none.
- Not possible here: the moxi rounds commands (claim, next, check, merge-target, finish, switch) and the round store; mini-2 and mac-1; the commit skill's `moxi repo rules` and its Commit-Check trailer (commits carry `[skip ci]` instead); the module-shaping skill (I read CONTRIBUTING.md instead and followed its naming and the brief's sorted-list rule; no public surface moved between modules, and the new module holds the new surface).
- Installed or worked around: uv native-tls (/etc/uv/uv.toml), the checker user, the CA bundle and tini, about 3 minutes. Playwright wanted Chromium revision 1248 and the sandbox has 1243: I linked 1243 under both 1248 names in /home/checker/.cache/ms-playwright. It cost one lost browser run of about 25 s and 2 minutes. I stopped the first baseline run: it had read my edits mid-run, so it was no baseline.
- Times (UTC): first command 07:16:59; last push the push of this report, just after 08:13. Test and check runs took about 35 minutes of the wall time (the whole suite 26 minutes, the rest targeted runs, the browser run and checks).
- Token count, taken at 08:12:46 UTC from this session's transcript (/root/.claude/projects/-home-user/<session>.jsonl), each assistant message once: input_tokens 275, cache_read_input_tokens 25,744,542, cache_creation_input_tokens 251,513, output_tokens 78,072, over 146 requests (the last request's context was about 281k tokens).

## Hand-in

state: left
left: S2 (landings and installs: the owed install row before finish.done under the same lock for ordinary and batched landings, retry and crash; projects.<key>.manual_install; the installed sweep over open, dropped and closed rounds, queue.landed in a dropped round included; an install receipt on an ended round, with their tests)
left: S3 (readiness and the terminal list: the reader over ended rounds too, moxi rounds finished with project filtering and its preview, the round's description where no sentence came, the one request for a missing sentence, historical rounds at first use and --backfill, the pointer from list --waiting; README and CHANGELOG, with their tests)
left: README and CHANGELOG lines for S1's option, verb and design field (planned with S3's README part)
owed: Windows run of the changed tests: `uv run --locked python -m pytest packages/rounds/tests/test_finished.py packages/rounds/tests/test_commission.py packages/rounds/tests/test_commission_kind.py packages/rounds/tests/test_commission_block.py packages/rounds/tests/test_small_fixes.py packages/rounds/tests/test_next.py packages/rounds/tests/test_scripted_round.py packages/rounds/tests/test_board.py packages/rounds/tests/test_design_block.py packages/rounds/tests/test_render_rule.py packages/rounds/tests/test_events.py packages/rounds/tests/test_briefing.py packages/rounds/tests/test_claim.py packages/rounds/tests/test_driving.py packages/rounds/tests/test_fix_step.py packages/rounds/tests/test_hand_in.py -n 2` on mini-2
owed: macOS run of the same command on mac-1
owed: Firefox and WebKit runs of the rounds browser tests: `uv run --locked python -m pytest packages/rounds -m browser -n 2 --browser firefox --browser webkit`
owed: tests/test_rule.py fails at the base here as well (68 tests, `unrecognized arguments: Q1`); it is not from this build, and the lead's machine should show whether it fails there too
owed: `uv run --locked moxi-dev check --static` and `uv run --locked moxi-dev check --only lint`, not run here for want of context

S1 is built and committed in a0d1cc2d7. Nothing of S2 or S3 is in the tree. This session drafted S2 as a patch and its tests in a scratch folder outside the repo; they are not carried. The plan: move `switches.install_entry` ahead of `finish.done` in `finishing._record_done`, the one write both ordinary and member finishes use; add `manual_install` as a project key and a `manual` field on the install row; a new `install.checked` event with an index item kind `unchecked` for queue landings of dropped rounds; let the `installed` sweep take ended rounds from `index.rounds`; and change `switches.mark`'s gate so an install step is marked on an ended round. The session stopped after S1 because its context passed the 250k mark.
