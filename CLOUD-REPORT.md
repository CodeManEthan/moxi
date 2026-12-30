# b1-build: finished-rounds-told, stage B1

## Fix pass (frd-b1-f1)

Branch `claude/cloud-build-frd-b1-build-2-s3-frd-b1-f1`, from 2b47b43cf4 (the same files as 9840dd3c20 on the lead's computer). The fix is one commit, 02171dd39 (`rounds: take the first use before every act that can leave a round ready`), and touches packages/rounds alone. There was no merge: the brief says no merge of main.

**L1 (minor), fixed.** Readiness needs a landing of the round's own, so a new `finished.first_use_by_act(home, slug, by=, state=None)` takes the project's first use (`finished.first_use`) only where the round has a landing on record. Without a landing no such act can make the round ready, and the project's first use waits for a later act. Each act calls it before its write:
- the hand mark of an install step: `switches.mark`, with the log it read already. This is also the path `moxi rounds mark ROUND N<n> --done` takes;
- a round's drop: `dropping.drop`;
- a build's drop: `dropping.drop_build`;
- a stage's withdrawal: `ruling.rule` with an `unstage:B<n>` item on a round;
- one more act my reading found: a design's publishable verdict (`verdicts.record`), which applies a later version's removal of a stage and so can leave the round ready. A new `_passes_a_design` reads the report's block first. A report that can't be read is left to the verb's own refusal.

Rounds that were ready before the first use stay historical. `first_use` still never raises (`UnfencedTest` aside).

My reading of the build drop: under today's `finished.ready`, a build drop can't make a round ready by itself. A dropped current build holds its stage, and a queue landing whose build was dropped waits for the sweep, which takes the first use itself. The drop takes the first use all the same, as the brief asks. Its test shows the first use on record after the drop, with only the older round in it. A later unstage then leaves the round ready, and the round is listed.

The first try took the first use with no landing test. It made `test_drop.py` red (2 tests): they assert that a drop leaves no project log. The landing condition fixed that, and no assertion of theirs changed.

**L2 (minor), fixed.**
- One rule: `finished.typed_option(state)` gives ` --finished-line TEXT` while `typed_unmet` would refuse a first commission typed without it. Otherwise it gives nothing.
- One command line: `next_step.commission_command(name, state, settings=, stage=)`. Both `next` (`_commission`) and the ready-stage notice now print their commission through it. `notice_timer._Ready` carries the whole `command` in place of `kind_words`, and `_ready_words` prints it after `Next:`.
- Another place that prints a commission to paste: `commissioning.with_kind` adds `typed_option(state)` after the kind words. It is used by the refusals of `finish` ("has no build"), the brief ("has no open build"), `mark --level` ("has no build") and a declaring commission that names an unbuilt stage.
- Not changed: two `BadArgument` fixes in `commissioning._declaring` print a commission from an empty `State()` because the round isn't read there. If a person pastes one, the typed refusal that follows prints the working command. The CLI's own refusal already printed it.
- README: the ready-list part says the stage line is `next`'s command, and the first-use paragraph names the new acts. CHANGELOG: one new bullet at the top of Unreleased.

**Tests** (packages/rounds/tests):
- New in `test_finished_list.py`, each with a round `older` ready before the project's first use, which stays `historical`:
  - `test_a_hand_mark_of_the_last_install_step_takes_the_first_use_before_it`
  - `test_a_rounds_drop_takes_the_first_use_before_it`
  - `test_a_stage_leaving_the_plan_takes_the_first_use_before_it`
  - `test_a_builds_drop_takes_the_first_use_before_it`
  - `test_a_designs_verdict_takes_the_first_use_before_it`

  In each, the round the act leaves ready is in the ordinary list.
- New in `test_ready_list.py`: `test_a_stage_line_prints_the_commission_next_prints_and_the_finished_line_where_due`. It pins that each notice line ends with `Next: ` plus `next_step._commission`'s command for that stage, and that the option shows for a first commission, not where the line is on record, and not for a round commissioned before.
- New in `test_finished.py`: `test_a_refusal_that_prints_a_commission_names_the_option_until_a_line_is_there` (the finish refusal through `with_kind`).
- Changed: in `test_ready_list.py`, the `line()` helper adds the option for a first commission, and so does one `endswith` assertion. In `test_commission.py`, `test_declaring_while_the_repo_has_an_unbuilt_stage_names_that_stage` builds its expected fix from the round's own state, not an empty one, and asserts no option there.
- All 7 new tests fail with the source changes stashed: 6 failed in one run and 1 in another, against the same test files.

**Runs** (this cloud sandbox, Linux, 4 cores, -n 2):
- Targeted files before the commit: 997 tests over 20 files. The first try had 1 red, the test_commission expectation above, which I then changed. test_ready_list's 3 reds were the intended change, and their expectations were updated.
- The whole rounds suite, non-browser, at the fix's tree: 12881 passed, 68 failed, 6 skipped in 27:50. All 68 reds are `tests/test_rule.py` (`moxi rounds: error: unrecognized arguments: Q1`). They are red at the base too: with every change stashed, test_rule.py gave 68 failed, 102 passed.
- Rounds browser tests in Chromium (`-m browser`): 228 passed in 10:26. Chromium 1243 is linked under the 1248 name Playwright asks for.
- `moxi-dev check --only names packages/rounds`: exit 0. `ruff check` on every touched file: all checks passed.
- `moxi-dev check --static` at 02171dd39: refs, names, ruff, release, pronouns, machine, times, reads and starts pass. tags fails only on this report's finding ids (`CLOUD-REPORT.md:5: tag 'L1'`, `'L2'`), which the brief asks the report to name.
- `moxi-dev check --only lint`: rounds passes (import contracts kept, deptry clean). The run exits 1 on moxi-dev alone (`tests/test_kit.py:960:12: DEP001 '_wmi'`), a package this pass doesn't touch; an earlier builder saw the same.
- `tests/test_contract.py` of rounds ran in the whole suite and passed.

Switches: none added. Citations moved: none. New tip: 02171dd39 (code); this report follows it in its own commit.

Decisions:
- (minor, forecloses nothing) The first use is taken only for a round with a landing of its own, so a drop or an unstage of a round with nothing landed writes no project log. Such a round can't be made ready by the act.
- (minor) A design's verdict counts as an act that can leave a round ready, the one my reading added to the brief's four.
- (minor) The two empty-state fixes in `_declaring` are left as they are (see L2).
- Without the commit skill, I read CONTRIBUTING.md: new helpers go in the package that uses them (`finished`, `next_step`), a CHANGELOG bullet goes at the top of Unreleased, and new `__all__` entries sit beside their kin in the existing unsorted list.

## The cloud session

- The notes copy: /home/user/moxi-notes, beside the moxi checkout. It is 765M and has 36906 files. Its clone time can't be told: it was there at my first command.
  - Read whole: notes/designs/finished-rounds-told/cloud-prompt-frd-b1-f1-fix.md, cloud-brief-frd-b1-f1-fix.md, verify-b1-frd-b1-vb1.md.
  - Read in part (the three builders' sections, their decisions and hand-ins): b1-build.md.
  - Not here, and not needed to go on: the brief's lead and fleet comms messages, the helper scripts under the lead's tmp folder (vm-suite.sh, vm-static.sh, mini2-turn.sh), and the module-shaping and commit skills.
- What this session could not do that a builder on the lead's computer does:
  - the moxi rounds commands (merge-target, check, finish, switch) and the round store;
  - runs on mini-2, mac-1, mini-1 and mac1-vm;
  - the commit skill's `moxi repo rules` and its Commit-Check trailer: commits end in `[skip ci]` instead;
  - the skills the brief names.
- Installed or worked around, about 3 minutes in all: uv native-tls in /etc/uv/uv.toml, the checker user, the CA bundle, tini, and Chromium 1243 linked under 1248.
- The notes commit 1d676f5ba has the subject `cloud notes` with `[skip ci]` as its last line, not the one-line `cloud notes [skip ci]` the prompt gives.
- Times (UTC): first command 12:34:32. The fix was pushed 13:20; the last push is this report's, just after 13:37. Test and check runs took about 50 minutes of the wall time: the whole suite 28, browser 10.5, static 3, targeted runs about 6, and lint and names about 2.
- Token count, taken at 13:36:20 UTC from this session's transcript (/root/.claude/projects/-home-user/<session>.jsonl), each assistant message once: input_tokens 240, cache_read_input_tokens 19,431,600, cache_creation_input_tokens 187,963, output_tokens 55,654, over 127 requests.

## Hand-in

state: done
left: none
owed: Windows run of the changed tests on mini-2: `uv run --locked python -m pytest packages/rounds/tests/test_finished_list.py packages/rounds/tests/test_finished.py packages/rounds/tests/test_ready_list.py packages/rounds/tests/test_commission.py packages/rounds/tests/test_drop.py packages/rounds/tests/test_verdict.py packages/rounds/tests/test_switches.py packages/rounds/tests/test_next.py packages/rounds/tests/test_notice_timer.py -n 2`
owed: macOS run of the same command on mac-1
owed: Firefox and WebKit runs of the rounds browser tests: `uv run --locked python -m pytest packages/rounds -m browser -n 2 --browser firefox --browser webkit`
owed: tests/test_rule.py is red at the base here (68 tests, `unrecognized arguments: Q1`); the lead's computer should show whether it is red there too
owed: the lead's `moxi rounds check moxi/finished-rounds-told B1 --wait` at the new tip, and the re-check of this diff against 9840dd3c20

Both findings are fixed in 02171dd39, with tests that fail without the fix. Nothing is uncommitted.
