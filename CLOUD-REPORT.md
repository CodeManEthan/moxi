## Fix pass (lcc-b2-f1)

Fix job lcc-b2-f1-fix of long-cloud-check-in-two B2, in a cloud session. Started from
`claude/cloud-build-lcc-b2-build-2` at 30717a06b (the brief's ee713e4269, same files), on
`claude/cloud-build-lcc-b2-build-2-lcc-b2-f1`. Two slices, a commit each, as the lead's note
orders them:

- slice 1, the judge (L1 to L4, the mark of a part whose command refused the flags, L8):
  ce4de3d18;
- slice 2, the sender and the places (L5, L6, L7's road, L9): 1083b385d.

**The merge.** None: the note says no merge of main, and the cloud prompt forbids one.

**L1's stop is not met.** B1's receipt (moxi-dev `check.py`, `Receipt` and `_Steps.suites`)
lists the whole plan before the first session runs, `order = [*chosen, *readers]`: every
package of its `packages` gets exactly one session of role `suite`, always, and readers'
sessions follow. So a package of the pick with no `suite` session is one the receipt left
out, and the receipt never says of a package that it has none. The judge requires that
from the receipt's format; no format change was needed, and no list of Moxi's own step or
package names is held: what must be there comes from the request's pick, the receipt's
`packages` and its format's roles.

### Each finding

- **L1 (blocker), fixed.** `cloud_split.coverage` and the new `_plan_faults`: each receipt
  must list a session or more, run each picked package's `suite` session once and no suite
  of a package it did not pick; both parts must have run the same common steps (and an
  empty table of steps was and stays never green); each part's result must name an outcome
  for every picked package; a session that ended with failed tests (exit 1) must be answered
  in the part's result by a failed, flaky or environment-failure test, so an exit-0
  envelope over a session's exit 1 is unfinished while an evidenced rerun stays green. A
  receipt whose `packages`, `steps`, `sessions` or a session's `selector` is not of its
  format's shape is unusable (`receipt_faults`) and never raises. Genuinely empty strides
  (exit 5 with its empty half proved) stay green. Tests:
  `test_a_pair_that_does_not_hold_its_plan_is_never_green` (5 cases: no sessions, no suite of
  a picked package, no outcome of it, a session ended 1 with nothing named, a suite not
  picked), `test_parts_that_ran_other_common_steps_are_unfinished`,
  `test_a_receipt_of_another_shape_is_unusable_and_never_raises` (8 cases),
  `test_an_empty_list_of_common_steps_is_never_green` and
  `test_a_session_that_ended_one_with_a_rerun_named_stays_green` (both guards: they pass at
  the base too).
- **L2 (blocker), fixed.** `cloud_check.read_branch` takes `seeds`, the commits sent to the
  branch; with them the result's one parent must be one of them, beside the tree rule. The
  commit-ID fetch and the ordinary check's parent rule are unchanged (an ordinary read passes
  no seeds). `cloud_split.seeds_of` reads them from each `check.sending` of that part
  (`cloud_place.sends` of `as_part`); `read_part` now requires them, and every caller
  (`read_pair` from the intake and the sender, the sweep's `idle_under_lock`) passes them. A
  result with no send on record for its part is unusable. Tests:
  `test_a_result_on_a_same_tree_commit_that_was_not_sent_is_never_green` (real Git, through
  the intake), `test_a_result_with_no_send_on_record_is_unusable`.
- **L3 (major), fixed.** `cloud_split.part_faults` (the file's format, request and part, then
  `receipt_faults`: the receipt's format, part, tip, base and shape) runs in `read_part` and
  again in `judge` before anything else is weighed; a part that fails it is unusable, so its
  red decides nothing. A failed common step still decides red before any collection (sessions
  null passes the shape rule). Test:
  `test_red_of_a_receipt_that_is_not_the_part_s_decides_nothing` (tip, base, part, format,
  the file's part, the file's request).
- **L4 (major), fixed.** In `judge` a part with no result is waited for until the deadline
  even beside a cut or unusable peer; red still decides at once, and at the deadline every
  reason is named. Beside L9, a part that can bring nothing no longer holds the pair (below).
  Tests: `test_a_cut_part_waits_for_its_missing_peer_whose_red_decides_the_pair`,
  `test_an_unusable_part_waits_for_its_missing_peer_too`.
- **The mark of a part whose command refused the flags, done.** A part's file may hold, in
  place of a receipt and evidence, `"unsupported": "<the command's own words>"` beside
  `format`, `request` and `part`. Its status is `unsupported`, the pair ends unfinished at once
  with that reason in `parts` (red of a peer still wins), and a mark of another request is
  unusable. The README's part prompt (step 3) says when and how to write it. Tests:
  `test_a_part_whose_command_takes_no_parts_ends_the_pair_at_once_and_says_so`,
  `test_a_mark_of_another_request_is_unusable_and_waits`,
  `test_a_red_peer_is_red_beside_a_part_that_takes_no_parts`.
- **L8 (minor), fixed.** `cloud_split.result_place` names, for an outcome with `parts`, the
  part's file and branch whose result commit it records. The CLI's read line says
  `read: CLOUD-CHECK-PART.json of part 1/2 on <part branch> at <commit>`, and `show`'s source
  says `result <commit> on <part branch> (part 1/2 of <request branch>)`. The outcome keeps
  the request's own branch for lookup. Tests:
  `test_the_read_line_and_show_name_the_part_s_file_and_branch`,
  `test_an_ordinary_outcome_is_still_read_on_its_own_branch`.
- **L5 (major), fixed.** `Checked._record` no longer removes both rows after an outcome. A
  part's place is given back by its own end alone: its branch holding a result, usable or
  not (`_stand_pair` now does that before it returns `answered`), a refused start
  (`_send_part`), or the row's lease; and only while the row still names that part
  (`Sessions.release`, by round, stage, line and part). The sweep (`cloud_place._part_idle`)
  judges a part by its own branch whatever the pair came to: a part whose session may be
  going is never idle; an unsent one is idle only once nothing will send it (its pair on
  record, a newer request, or its deadline passed). Tests:
  `test_a_red_pair_keeps_the_place_of_its_running_peer_and_the_sweep_does_too`,
  `test_a_place_is_given_back_only_while_its_row_names_that_part`.
- **L6 (major), fixed.** `CloudPlace.has_room` is true for a split request (its parts were
  booked together; the sender sends a part only while its place is its own), so a restart
  among listed places at capacity reaches the split-aware resume. The sweep keeps an unsent
  part of an open, newest pair for the resume. The window between the split's append and the
  rebook: a row naming a part under the ordinary request's line is read as the split's
  (`cloud_split.replaced`, `pair_over`; `Checked._booked`, `_holds`, which then rebooks it),
  by the sender and by the sweep; and a record that wrote the split and then raised keeps
  and rebooks both places (`_unbook_unless_split`) instead of giving them back. Tests:
  `test_among_places_a_restart_at_capacity_sends_the_reserved_peer`,
  `test_a_sweep_keeps_the_place_of_a_reserved_peer_for_the_resume`,
  `test_a_split_recorded_before_its_places_were_named_its_own_is_sent_after_a_restart` (the
  append-to-rebook window, its own test as the lead asked),
  `test_a_split_whose_record_raised_after_it_was_written_keeps_its_places`.
- **L7 (major), fixed by the lead's road.** Rounds still tests nothing beforehand.
  `cloud_split.goes_whole` replaces the one-request predicate at the send turn: where any
  outcome at the tip names an `unsupported` part (`unsupported_at`, read from the record at
  the tip), every request there goes whole, automatic or `--again`; else, after a pair that
  ended unfinished, the next automatic request goes whole and a person's `--again` may split
  again. For that, `--again` now marks its request (`again`) also in a project that is not
  among listed places when it has a split table. A pair that ended for an unsupported part,
  or a gone one, is no cut of the cloud among places (`counts_as_cut` in
  `check_places.cuts_at`), so the whole retry goes the ordinary road there. Tests, through
  the sender and the listed places:
  `test_after_a_part_takes_no_parts_every_request_at_the_tip_goes_whole` (two `--again` go
  whole), `test_after_a_pair_ended_unfinished_otherwise_again_may_split_and_the_next_goes_whole`,
  `test_among_places_a_tip_that_takes_no_parts_goes_whole_to_the_cloud_at_once` (pair ended
  at once, then the automatic whole check in the cloud, green, no machine),
  `test_a_pair_that_ended_for_a_part_that_takes_no_parts_or_is_gone_is_no_cut_of_a_place`.
- **L9 (minor), fixed.** `judge` takes `gone`, by part, why a part with no result can bring
  none; `read_pair` asks a callback of each pending part. The sender's (`_part_gone`): its
  start was refused, or it was never sent and its booked place is no longer its own (also
  under the ordinary request's line, L6). The intake without a sender counts a refused start
  on record. A part that may have started is not gone. While a peer may still bring a
  result the pair waits; once none can, it ends unfinished at once, status `gone` and the
  reason in `parts`, cause `unfinished`. Tests, one per rule of the lead's: one refused and
  the peer green (`test_a_refused_part_gives_back_its_own_place_only_and_the_pair_ends_unfinished`,
  changed: it ended at its deadline before), both refused
  (`test_a_pair_with_both_parts_refused_ends_unfinished_at_once`), one refused and the peer
  red (`test_a_refused_part_beside_a_red_peer_makes_the_pair_red`), one uncertain, waits for
  the deadline (`test_an_uncertain_part_is_waited_for_until_the_deadline`, a guard that passes
  at the slice-1 tip too); and `test_gone_parts_end_the_pair_at_once_unless_a_peer_may_still_bring_a_red`
  on the judge. Only the uncertain case needs the deadline to pass.

Changed existing tests: `part_push` in `test_cloud_split.py` now records the seed's
`check.sending` (L2 needs one) and takes the round's log; the three direct `read_part` tests
pass `seeds`; the refused-part sender test now expects L9's end at once.

**Fails without the fix.** With slice 1's source reverted and its tests kept, 32 of the 84
tests of `test_cloud_split.py` fail (all new or `read_part`-signature ones; the two named
guards pass). With slice 2's source reverted to the slice-1 tip, all 14 new slice 2 tests
fail and the uncertain-start guard passes.

### Decisions

- **D1 (major):** a pair that ended because a part could bring nothing (`gone`) counts, like
  the unsupported one, as no cut of the cloud among places. The lead's word names only the
  unsupported pair; leaving the gone pair as a non-chance `unfinished` cut would use the
  cloud up at that tip after one refused start, where an ordinary refused start uses up
  nothing. fleet-lead decides.
- **D2 (minor):** `--again` marks its request also for a project not among listed places
  when it has `cloud_check.split`, so a person's request may split again; with no split
  table nothing changes.
- **D3 (minor):** the unsupported mark is the field `unsupported` (a non-empty string, the
  command's words) in `CLOUD-CHECK-PART.json`, with `format`, `request` and `part` and no
  receipt.
- **D4 (minor):** a gone pair is recorded with cause `unfinished`, not `dead`; the intake run
  by a plain `moxi rounds check` counts a part gone only by a refused start on record, the
  sender also by a never-sent part whose place is gone.
- **D5 (minor):** a part's result with no `check.sending` of its part on record is unusable.
- M1 stands accepted as major; M2 and M5 change as the lead's word says; the others stand.
  No switch was added; the split setting stays off, and no real cloud session was sent.

### Runs (Linux, this cloud sandbox, 4 cores, -n 2)

- Baseline at 30717a06b, the eight named files: 811 passed.
- Slice 1, before its commit: `test_cloud_split.py` 84 passed; the eight named files with
  `test_contract.py`, `test_step_launch.py`, `test_board.py`, `test_check_cloud_moves_on.py`:
  1210 passed.
- Slice 2, before its commit: the same twelve with `test_check_cloud_choice.py`: 1312 passed;
  `test_cloud_split_send.py` five times (it holds the new lock, restart and sweep tests):
  28 passed each time.
- ruff on every touched file and `moxi-dev check --only names`: clean, before each commit.
- The whole rounds suite at 1083b385d, plain (`uv run --locked python -m pytest -n 2
  packages/rounds`): 13161 passed, 68 failed, 7 skipped in 1634 s. All 68 are in
  `test_rule.py` (`moxi rounds: error: unrecognized arguments: Q1`), red at the base too:
  `test_rule.py` with `packages/rounds` checked out at 30717a06b gave the same 68 failed and
  102 passed, as the first builder found. Not mine, not mended.
- rounds' browser tests in Chromium (`-m browser`, the preinstalled build), in two parts by
  file: the four files `test_browser_acts.py`, `test_browser_answers.py`,
  `test_browser_home_feed.py`, `test_browser_home_pins.py`: 34 passed in 114 s; the four
  `test_browser_home_questions.py`, `test_browser_page.py`, `test_browser_round.py`,
  `test_browser_rounds.py`: 194 passed in 517 s. That is all 228 the package marks.
- `moxi-dev check --only lint`: exit 0 (sync pass, lint pass). `moxi-dev check --static`, run
  with HOME, MOXI_HOME, the XDG folders and MOXI_ANCHOR_HOME in a scratch home: exit 1 with
  the notes `CLOUD-REPORT.md` in the tree, only for `tags` on the finding ids in this report,
  which the cloud prompt asks it to name; run again with the report moved aside: exit 0,
  every step passed (tags, refs, names, ruff, release, pronouns, machine, times, reads,
  starts). No shipped file holds a tag.

New tip: 1083b385d (code); the report commit follows it.

## The cloud session

- The notes copy was at `/home/user/moxi-notes`, beside the checkout: 771M, 37162 files. Its
  clone was made before my first command, so I can't tell how long it took. Read from it:
  `notes/designs/long-cloud-check-in-two/cloud-prompt-lcc-b2-f1-fix.md`,
  `cloud-brief-lcc-b2-f1-fix.md`, `lead-finding-b2-l9.md`, `verify-b2-lcc-b2-vb1.md`, and
  `b2-build.md` (its runs and hand-in in part). Files named and not there: none that I
  needed. The brief's helper scripts (`vm-suite.sh`, `vm-static.sh`, `mini2-turn.sh`), its
  gate file and the comms messages it cites are on the lead's computer, as the prompt says;
  I went on from the brief's text, which quotes the lead's word in full.
- Not done here that a builder on the lead's computer does: no `moxi rounds` command (claim,
  next, check, merge-target, finish, switch; no round store); no run on mini-2, mac-1,
  mini-1 or mac1-vm, no `moxi remote run`; the commit step without `moxi repo rules` and
  its Commit-Check trailer (messages in the repo's style, last line `[skip ci]`); no skill
  (the commit and module-shaping skills): I read CONTRIBUTING.md, kept new helpers in rounds,
  added `__all__` entries in sorted order and no tags in shipped files.
- Installed or worked around: uv's `native-tls` in `/etc/uv/uv.toml`, the `checker` user,
  uv and the CA bundle copied for it, `safe.directory` (about a minute together); tini from
  apt (about half a minute); Chromium linked as revision 1248 under
  `/home/checker/.cache/ms-playwright` from the preinstalled 1243 (a minute). uv rebuilds the
  workspace's 29 packages at each run here (a few seconds a run). A `cd`-free wrapper ran
  every test as `checker` under tini and timeout with its own `PYTEST_DEBUG_TEMPROOT`, removed
  after each run.
- Times (UTC): first command 17:11:45; last push at the report commit, about 18:30. Of the
  wall time about 55 minutes went to test and check runs (the whole suite 27 min, browser
  11 min, static and lint about 8 min, targeted runs about 10 min); the whole suite ran beside
  the static and lint checks, never beside another pytest run.
- Token count at 18:28 UTC, from this session's transcript
  (`/root/.claude/projects/-home-user/<session>.jsonl`), each assistant message counted once
  by its id: input_tokens 292, cache_read_input_tokens 31702576,
  cache_creation_input_tokens 275434, output_tokens 106918, requests 155.

## Hand-in

state: done
left: none
owed: Windows run on mini-2 of the changed rounds files: `uv run --locked python -m pytest packages/rounds/tests/test_cloud_split.py packages/rounds/tests/test_cloud_split_send.py packages/rounds/tests/test_check_in_cloud.py packages/rounds/tests/test_check_in_cloud_send.py packages/rounds/tests/test_cloud_send_kinds.py packages/rounds/tests/test_check_places_cloud.py packages/rounds/tests/test_check_cloud_moves_on.py packages/rounds/tests/test_check_cloud_choice.py packages/rounds/tests/test_events.py packages/rounds/tests/test_unfenced.py packages/rounds/tests/test_contract.py -n 2`
owed: macOS run on mac-1 of the same files: `uv run --locked python -m pytest packages/rounds/tests/test_cloud_split.py packages/rounds/tests/test_cloud_split_send.py packages/rounds/tests/test_check_in_cloud.py packages/rounds/tests/test_check_in_cloud_send.py packages/rounds/tests/test_cloud_send_kinds.py packages/rounds/tests/test_check_places_cloud.py packages/rounds/tests/test_check_cloud_moves_on.py packages/rounds/tests/test_check_cloud_choice.py packages/rounds/tests/test_events.py packages/rounds/tests/test_unfenced.py packages/rounds/tests/test_contract.py -n 2`
owed: Firefox and WebKit runs of rounds' browser tests, as the lead's computer runs them (`uv run --locked python -m pytest packages/rounds -m browser -n 2` under each engine); owed by the cloud prompt's rule, not by the change: no page file changed, and no render set is needed.
owed: the scoped check in the cloud, `moxi rounds check moxi/long-cloud-check-in-two B2 --wait`, queued by the lead; and fleet-lead's word on D1.

Both slices are built and committed: the judge in ce4de3d18, the sender and the places in
1083b385d. The receipt of B1 said enough for L1, so nothing is blocked. The split setting
stays off, no switch was added, and no real cloud session was sent. Nothing of mine is
still running.
