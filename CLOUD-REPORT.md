# Build report: long-cloud-check-in-two, stage B2 (cloud session)

Branch `claude/cloud-build-lcc-b2`, from the base 5b73bf884bcb37b57626645848003ace0e4d18aa. Three slices were briefed; slices 1 and 2 are built, committed and pushed, and slice 3 is left (see Hand-in). This session holds no round store, so no `moxi rounds` command was run and no switch was recorded (none was added: see slice 1).

## Slice 1: the setting, the split request, every question about requests

Commit 305fb07b9 `rounds: a check in the cloud may be asked for in two parts`.

Built:
- `settings.py`: `cloud_check.split = { parts = 2, with = [...], start = "..." }`, read by `settings.cloud_split(settings, repo)` (None with no table or an empty one). The config check refuses a part count other than 2 (`3`, `1`, `true`, `"2"` and `2.0` included), a key that is not one of `parts`, `with` and `start`, a missing key, an empty or malformed `with`, and an empty or non-text `start`. Each refusal names the key and the reason. `split` is kept out of `CLOUD_CHECK_KEYS` (its own `CLOUD_SPLIT`), so `cloud_check(settings, repo)` and its defaults read exactly as before when there is no split table. The list of keys in an unknown-key refusal now ends with `split`.
- `events.py`: `check.split-requested` holds what `check.requested` holds, its `branch` included, plus `format`, `pick`, `deadline` and `parts` (two tables of `part` and `branch`). The required fields are stage, commit, merge_base, branch, format and parts.
- `state.py` `_HANDLERS`, `board.py` (label and `EVENT_STEPS`), `builds.py` `READINGS`: one row each.
- `cloud_check.py`: `SPLIT_REQUESTED`, `REQUEST_TYPES`, `is_split`. `requests()` returns both types, oldest first. Through it, `asked_at`, `unfinished`, `open_request`, `is_spent` and the count that names the next `-r<n>` branch (in `cloud_check._once` and `cloud_send.Checked._at_tip`) read a split request as any other, and so does `check_places`' read of the requests at the tip. `open_requests` adds `parts` for a split request only, so an ordinary listing is unchanged.
- Nothing records the new type in this slice.

Tests (new file `packages/rounds/tests/test_cloud_split.py`; `test_events.py` pins the new type):
- `test_the_split_reads_as_given_and_as_none_without_it`
- `test_the_config_check_refuses_a_split_it_can_t_take_with_the_reason` (15 cases)
- `test_an_unknown_key_of_cloud_check_names_split_among_those_it_takes`
- `test_the_split_request_is_a_type_every_table_of_types_knows`
- `test_an_older_rounds_keeps_the_split_request_and_takes_it_for_no_request`: an older rounds reads the new event
- `test_a_split_request_is_a_request_to_every_question_about_requests`
- `test_an_ordinary_request_is_listed_with_no_parts`
- `test_a_second_waiter_joins_the_split_request_and_asks_for_nothing`
- `test_an_unfinished_pair_ends_its_request_and_again_asks_under_the_next_number`: an unfinished pair, then `--again`
- `test_a_split_request_after_an_ordinary_one_takes_the_next_number`
- The standing tests pass unchanged, which shows that nothing changes without the setting. Among them: `test_check_by_cloud_reads_with_the_cloud_check_defaults`, which pins the whole defaults table, every `test_check_in_cloud*.py`, `test_check_places*.py` and `test_check_cloud_*.py`, and `test_cloud_send_kinds.py`.

Runs (Linux, this cloud sandbox, 4 cores, `-n 2`):
- `test_cloud_split.py` plus `test_events`, `test_check_in_cloud`, `test_check_in_cloud_send`, `test_cloud_send_kinds`, `test_board`, `test_builds`, `test_state`, `test_settings` and `test_check_places_cloud`: 1236 passed and 1 failed (`parts = 2.0` was read as 2). That was fixed, and the file then ran 24 passed.
- `test_check_places`, `_ends`, `_left`, `_moves_on`, `test_check_cloud_choice`, `_flags`, `_moves_on`, `test_setting_keys`, `test_project_settings` and `test_quiet_places`: 691 passed.
- ruff on `packages/rounds/src/moxi_rounds` and the touched tests: clean. `moxi-dev check --only names packages/rounds`: exit 0, as were `refs`, `pronouns`, `machine`, `times` and `starts`.

For the next slice: `requests()` already hands the sender a split request. Until slice 3, though, `cloud_send.Checked.stand()` reads a split request's own `branch` (pending, since nothing is pushed there), and `cloud_place.request_numbered` matches `kind.requested` alone. Both are slice 3's to teach.

## Slice 2: the intake of a pair and one ordinary outcome

Commit c8bbfe65c `rounds: a check asked in two parts is read as a pair and recorded once`.

Built:
- New `cloud_split.py`:
  - `PART_FILE = "CLOUD-CHECK-PART.json"`.
  - `read_part` reads a part's branch through `cloud_check.read_branch`, the read that whole results and parts now share: one parent holding the tip's tree, the file alone changed, `[skip ci]`, a JSON object. It then checks the file's own `format` 1, `request` (the request's line in the log), `part` and `receipt`.
  - `read_pair` reads both branches before anything is decided; a git failure on either raises, and nothing is decided.
  - `judge`, in this order:
    1. A part that is red by itself makes the pair red, even with its peer missing or cut. Red by itself means the ordinary rules find a failed test or a package not passed (and do not find the part unfinished), or a common step of its receipt reads `fail`, which can happen before any collection.
    2. Else a missing part is waited for until the request's `deadline`, and nothing is decided.
    3. At the deadline the pair is unfinished with cause `dead`. A part that is unusable, or whose result says it was cut, makes the pair unfinished.
    4. `coverage` checks parts 1/2 and 2/2, the tip, base and pick of the request, equal package lists, and the same sessions in order. Each session must agree on package, role, files, selector apart from its part, browser omission, collection count, digest and omitted tests. Each part's selected count must equal its stride over the collection, each ran count must equal selected, and the two ran counts must sum to the collection. Every session must have ended (0, 1, or 5 with a proven empty half), every worker must agree, and every common step must be `pass`, `none` or `skipped`. `complete` is never read. Any difference makes the pair unfinished and names what differs.
    5. Only then is `aggregate`, both parts' evidence as one result, judged by the ordinary `not_green` and `is_unfinished`.
  - `outcome_parts` gives the `parts` field: request, part, branch, result commit or null, status and reason.
- `cloud_check.py`: `read_result` is now `read_branch` plus the tip and base check, and behaves as before. `_once` reads a split request through `read_pair`, records nothing while the pair is pending, and then calls `_pair_entry` under the round's lock. `_pair_entry` checks again that the request is still the newest at the tip and that no outcome is on record for its branch, then appends one `check.ran` (green exit 0, red exit 1) or one `check.unfinished`. The outcome carries the ordinary fields, `branch` set to the request's canonical branch, `result_commit` set to a part's result that is there, and `parts`. A second waiter, or a read after a restart, finds the outcome by `result_of` and appends nothing.
- `events.py`: `parts` is declared on `check.ran` and `check.unfinished`, and documented.

Tests (in `test_cloud_split.py`), by the names the lead's note asks for:
- Intake of a good pair: `test_intake_of_a_good_pair_records_one_green_check_ran_for_two_waiters` (git-backed, two waiters, exactly one outcome) and `test_a_good_pair_is_green_and_names_both_parts`.
- An older rounds that reads the new event and the new field: `test_an_older_rounds_keeps_the_split_request_and_takes_it_for_no_request` (slice 1) and `test_an_older_rounds_reads_the_outcome_with_parts_as_an_ordinary_check`, which runs with `parts` taken out of the schema and the new type out of the handlers: the gate reads a green whole check.
- Red with the peer missing: `test_red_with_the_peer_missing_is_red_before_the_deadline` and `test_red_with_the_peer_missing_is_recorded_once_as_the_check`.
- Complete and red: `test_a_part_that_is_complete_and_red_makes_the_pair_red`.
- A static failure before collection: `test_a_failed_common_step_is_red_before_any_test_was_collected`.
- The deadline: `test_a_missing_part_is_waited_for_until_the_deadline_then_unfinished` and `test_a_pair_with_a_part_missing_records_nothing_until_its_deadline` (git-backed).
- Retry: `test_a_read_git_can_t_make_records_nothing_and_the_retry_records_once`.
- A receipt that differs in tip, base, packages, sessions, count or digest: `test_a_receipt_that_differs_makes_the_pair_unfinished_and_names_how`. Its cases are `tip`, `base`, `packages`, `sessions`, `count`, `digest`, `ran`, `browser`, `selector`, `empty`, `agree` and `step`. Also `test_a_pair_whose_packages_are_not_the_request_s_pick_is_unfinished`.
- Cut or unusable: `test_a_part_cut_or_unusable_makes_the_pair_unfinished`. Browser omission: `test_an_equal_browser_omission_is_allowed`. Ordinary rules after coverage: `test_the_ordinary_rules_apply_after_the_coverage_rule`.
- Not built here (slice 3): restart with one part sent; single and pair bookings that compete; `at_once = 1`.

Runs (Linux, this sandbox, `-n 2`):
- `test_cloud_split.py`: 50 passed. On the way, 10 failures (an inner name clash) and then 2 (a red peer's evidence, and a read looked up at definition time) were found and fixed.
- `test_events`, `test_check_in_cloud`, `test_check_in_cloud_send`, `test_cloud_send_kinds`, `test_check_places*`, `test_check_cloud_*`, `test_quiet_places`, `test_board` and `test_state`: 1442 passed.
- ruff: clean. names and refs: exit 0.
- No test I added waits on a clock, a process or a socket: the deadline is passed as a time value and git runs as a child process with no timing in the test. So the five repeats were not run.

For the next slice: `cloud_check._once` takes a `cut` from the sender, and it is not yet used for a split request. The sender's own reading of a dead part, by its lease, is slice 3's to give. A request with no readable `deadline` stays pending in the intake.

## Decisions the design left open

- `split` takes all three keys as required: `start` must name the part's task, and there is no fallback to `cloud_check.start`. Minor; forecloses nothing.
- `split` is a key beside `CLOUD_CHECK_KEYS` rather than in it, so the defaults table and its test stand unchanged. Minor.
- `open_requests` adds `parts` only to a split request's entry. Minor.
- Each part's branch is fetched into `FETCH_HEAD` and its commit id read right after, and every later read uses that id. The design says "fetch each branch into its own ref"; no ref of rounds' own is written into the build's repo. Medium, and an open question for the lead: whether a ref of its own is wanted.
- A part that is unusable or cut makes the pair unfinished at once, unless the peer read now is red. The pair does not wait for the peer until the deadline. Minor; forecloses nothing.
- A request with no readable `deadline` stays pending in the intake. The sender (slice 3) ends it by its lease. Minor.
- Common steps: `pass`, `none` and `skipped` count as passed, `fail…` is red, and `not run` or anything else is unfinished. Minor.
- The pair's evidence: a package is passed only where both parts say so; the failed, flaky and environment-failure lists are joined; the exit is 0 if both are 0, 1 if both are 0 or 1, else the first other. A red pair with a missing peer carries the red part's evidence alone. Minor.
- A session's exit 1 alone does not make a part red. The part file's own `exit`, `failed_ids`, `flaky` and `environment_failures` decide, by the ordinary rules, so a flaky test passed on rerun stays green. Minor.

## The check

`moxi rounds check` was not run; the brief leaves it to the lead or the queue.

Whole-suite and static runs at the tip c8bbfe65c (Linux, this sandbox, `-n 2`):
- `uv run --locked python -m pytest packages/rounds -n 2`: 13097 passed, 68 failed, 7 skipped in 1648 s. All 68 failures are in `test_rule.py` (the CLI refuses the question's `Q1` argument: `moxi rounds: error: unrecognized arguments: Q1`). They are red at the base as well: the baseline run of the whole package gave the same 68 (13043 passed), and `test_rule.py` alone with my changes stashed gave 68 failed and 102 passed. Not mine, and not mended. The baseline whole-package run shared the checkout with my first edits while it ran, so I reran `test_rule.py` alone with the changes stashed to be sure.
- `uv run --locked python -m pytest packages/rounds -m browser -n 2` in Chromium (the preinstalled 1243 build, linked as the 1248 that Playwright asks for): 228 passed in 626 s.
- `moxi-dev check --static`: every step passes but `tags`. Its only finds were slice tags in this uncommitted report, which now says "slice N"; the code and the commits carry none.
- `moxi-dev check --only lint`: sync pass, lint pass, exit 0.

## Deploy steps for the lead

None. The setting is turned on by nobody, and it is not to be turned on before slice 3 (the sender), the README's task prompt and a part task that writes `CLOUD-CHECK-PART.json` exist. No real cloud session was sent.

## The cloud session

- **The notes copy** was at `/home/user/moxi-notes`, beside the checkout: 767M, 36968 files. It was already cloned when the session began, so I can't tell how long the clone took.
  - Read: `notes/designs/long-cloud-check-in-two/cloud-prompt-b2.md`, `brief-b2-build-1.md`, `base-b2-1.md`, `note-b2.md`, `slices-b2.txt`, `design.md` (whole) and `lead-notes.md` (whole).
  - Named but not read: `design-records.md#fold-v3`, `verify-v1.md#the-five-questions` and `../../small-fixes.md:632`. All three are in the copy or beside it, and none was needed for slices 1 and 2.
  - Named and missing: the module-shaping skill and the commit skill. They are skills, not notes. CONTRIBUTING.md was read in their place, and the commits follow `git log`'s style.
- **What this session could not do that a builder on the lead's computer does:**
  - The rounds commands (claim, next, check, merge-target, finish, switch): there is no round store here.
  - mini-2 (Windows) and mac-1 (macOS) runs: owed below.
  - `moxi repo rules` and its Commit-Check trailer: commits carry no trailers and end in `[skip ci]`, as the cloud prompt says.
  - The module-shaping and commit skills: CONTRIBUTING.md stood in. I decided the new module's public names and its `__all__` by the repo's own lists.
  - Firefox and WebKit browser runs, a render set, and a look at any render picture.
- **What I had to install or work around:**
  - uv `native-tls`, the `checker` user, uv and the CA bundle copied, the safe.directory entry: about 1 min.
  - tini via apt: about 1 min.
  - The Playwright symlink, chromium-1243 linked as chromium-1248 under `/home/checker/.cache/ms-playwright`: about 1 min.
  - The first `uv run` as checker rebuilt the workspace's editable installs: under 1 min.
  - The "one pytest run at a time" rule held my slice 1 tests behind the 30-minute baseline run: about 25 min of waiting, used for reading and writing code.
- **Times (UTC):** first command 2026-12-30 13:27:43; last push recorded at the end of this report's commit (see the Hand-in). Test and check runs took about 85 minutes of the wall time: the baseline (30), the tip suite (27.5), the browser suite (10.5), the focused runs (about 12) and the static checks (about 4). The first two and the browser run were in the background.
- **Token count** (this session's transcript, `/root/.claude/projects/-home-user/<session>.jsonl`, each assistant record counted once per message id, taken at 15:00 UTC): input_tokens 175, cache_read_input_tokens 18,235,510, cache_creation_input_tokens 245,873, output_tokens 78,179, requests 94. These cover the session up to that moment; the last few requests, which wrote this section and pushed, are not in them.

## Hand-in

state: left
left: slice 3, the places in cloud_send.py, cloud_place.py and check_places.py: two free places booked in one locked step or an ordinary whole check with one, both parts fired, joined after a restart and never fired twice, each ended part's place given back by itself, and its tests (restart with one part sent; single and pair bookings that compete; exactly `at_once = 1`); README with a part's task prompt and the setting's example; CHANGELOG
owed: Windows run on mini-2 of the changed test files: `uv run --locked python -m pytest packages/rounds/tests/test_cloud_split.py packages/rounds/tests/test_events.py packages/rounds/tests/test_check_in_cloud.py packages/rounds/tests/test_check_in_cloud_send.py packages/rounds/tests/test_cloud_send_kinds.py -n 2`
owed: macOS run on mac-1 of the same files: `uv run --locked python -m pytest packages/rounds/tests/test_cloud_split.py packages/rounds/tests/test_events.py packages/rounds/tests/test_check_in_cloud.py packages/rounds/tests/test_check_in_cloud_send.py packages/rounds/tests/test_cloud_send_kinds.py -n 2`
owed: Firefox and WebKit runs of rounds' browser tests, as the lead's computer runs them (`uv run --locked python -m pytest packages/rounds -m browser -n 2` under each engine; I found no engine switch in the repo to name). These are owed by the cloud prompt's rule, not by the change: no page file changed.
owed: none of the rest: no deploy step, and no render set is needed (no page's files changed)

Built and pushed on `claude/cloud-build-lcc-b2`:
- Slice 1 in 305fb07b9: the setting, the split request type and `requests()` returning both types.
- Slice 2 in c8bbfe65c: `cloud_split.py`, the pair's intake and one ordinary outcome with `parts`.

Nothing of slice 3 is in the tree, committed or not. I stopped before slice 3 because my context had passed about 200k tokens after slice 2. Slice 3 is the sender's most intricate part, and it would not have fit under the 250k mark and still been tested.

A fresh builder starts slice 3 from c8bbfe65c, with this open question for the lead. Today `Checked.ask` records an ordinary request before the send turn, and the send books its place at the turn (`send_once`, `Sessions.add`). The design has the turn decide between a pair (two free places) and a whole check (one), but a request's type is fixed once it is recorded. Two ways out:
- Record the request at the turn, under the booking.
- When two places are free at the turn, record a split request over an unsent ordinary one. That takes the next `-r<n>`.

The design names neither, and the lead should choose. The slice 3 builder also has to:
- Teach `cloud_place.request_numbered` (through `SendKind`) to find `SPLIT_REQUESTED`.
- Teach `Checked.stand()`, `give_away` and `_idle_under_lock` to judge a split request by the part's own branch, and `cloud_place.sends` to read sends by part branch.
- Pass a `cut` for a dead part into `cloud_check._once`.
- Decide which settings mark a pick eligible: every package of `with` in the pick, after `packages_max` and `not_packages`, and a tip whose moxi-dev has `--part`.
