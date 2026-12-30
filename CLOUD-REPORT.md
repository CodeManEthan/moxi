# Build report, second builder of the stage (cloud session)

Branch `claude/cloud-build-lcc-b2-build-2`, started at 17ab9d51ee17d7799d6fdbc243ceff6d36b69b88, the first builder's tip on GitHub. The first builder's report stands before this one; this is my part alone. This session has no round store, so no `moxi rounds` command was run and no switch was recorded (none was added).

## The read by commit id

Commit 56b2fcc20 `rounds: a result's branch is read by the commit ls-remote names`.

Built:
- `cloud_check.read_branch` takes the head of the branch from the one line `git ls-remote --exit-code REMOTE refs/heads/BRANCH` prints, which it ran already and threw away. It fetches only when the repo lacks that commit, with `git fetch --no-tags --quiet --no-write-fetch-head REMOTE REF`, and then reads that id alone. If the commit is still missing after the fetch, or ls-remote names other than one full id, the read raises `ReadFailed`. It is never unusable. If the branch moved between the two calls, the fetch still brings the listed commit as an ancestor of the new head, so that read is pending and the next one sees the result. No ref of rounds' own is written, and no `FETCH_HEAD` either. The ordinary check reads the same way, through `read_result`.
- The docstrings that named `FETCH_HEAD` were changed with it: the module's step 3, `read_result` and `read_branch`.

Tests, in `test_cloud_split.py`. All three are red at the code as it stands at 17ab9d51ee: I ran them with the source change stashed, and all three failed.
- `test_two_readers_of_different_parts_in_one_worktree_each_read_their_own_part`: the second reader's fetch comes between the first reader's fetch and its read, and each reader gets its own part's commit.
- `test_a_branch_that_moves_between_its_listing_and_its_fetch_reads_pending_then_its_result`: the result is pushed between ls-remote and fetch. The first read is pending at the seed, and the second read is the result.
- `test_a_head_the_fetch_did_not_bring_is_a_failed_read_never_unusable`.

Runs (Linux, this sandbox, 4 cores, `-n 2`):
- `test_cloud_split.py`: 53 passed.
- `test_cloud_split`, `test_check_in_cloud`, `test_check_in_cloud_send`, `test_cloud_send_kinds`, `test_check_cloud_choice`, `test_check_cloud_moves_on`, `test_check_cloud_flags` and `test_system_check` together: 775 passed in 219 s.
- ruff on the two touched files: clean. `moxi-dev check --only names packages/rounds`: exit 0.

For the next slice: nothing more. The read is per commit id, so parts and whole checks can share one worktree.

## The places of a pair

Commit 0e72dda10 `rounds: a check in two parts takes two free places and is sent part by part`, and 802b391bc `rounds: a split request that can't be recorded gives back both places`.

The whole-suite run below found one fault of 0e72dda10's: `test_unfenced.py::test_nothing_in_rounds_places_a_file_past_the_choke_points`. The handler that gave back the two places when the split request couldn't be recorded was a broad `except BaseException`, which rounds' source scan refuses. 802b391bc gives them back in a `finally` once nothing was written, and adds `test_a_split_request_that_can_t_be_recorded_gives_back_both_places`.

Built:
- `cloud_send.Sessions.add_pair` books both part branches in one `files.update`. It books both only when the rows that count, plus two, fit `at_once`; otherwise nothing changes. Each row names its request and its `part`. `_named_request` and `_stored_request` keep a valid `part`, and an older Moxi drops the key as it drops any it doesn't know. `Sessions.rebook` names a new request in rows that still count. `Sessions.holds` says whether a branch's row still counts and names a given request.
- `Checked._as_pair` runs at the turn, under the request's lock, inside `send_once`. It takes an unsent ordinary request when all of these hold:
  - the project's `split` takes the pick (`cloud_split.takes`: every package of `with` is in the pick);
  - the request was never sent;
  - the request before it at the tip is not a pair that ended unfinished (`cloud_split.after_a_cut_pair`).

  It then books two places, and records a `check.split-requested` over the ordinary request under the next number at the tip. The record carries `format` 1, the pick, `deadline` (`wait_s` from now), the two parts (the request's own branch with `-p1` and `-p2`, from `cloud_split.part_branches`) and the person's `again` mark if the ordinary request had one. The record is guarded under the round's lock: the ordinary request must still be the newest, unsent, needed (`_needs_none`), and the branch name must still be the next one. The rows are then renamed for the split request. With fewer than two places free, any of those conditions false, or no setting, it returns None and the ordinary path runs unchanged.
- `Checked._send_parts` and `_send_part`: each part is sent as a request is, by its own branch (`cloud_split.as_part`). Each part gets its own `check.sending` and `check.sent`, push, last look before the start, and a start of `split.start`. The start's text adds `request: N` and `part: K/2` before `branch:`. Both parts are fired one after the other with no wait for a result. A part that is refused gives back its own row only, and the first part's start is returned to the turn. A split request skips the wait for room in `_try_in_turn`, because its places are booked already.
- `Checked.stand` sends a split request to `_stand_pair`. Its states:
  - `done`: the outcome is on record.
  - `answered`: `cloud_split.read_pair` has decided the pair, and `_record` then records it through the intake that stands.
  - `unsent`: a part is unsent and its row still counts for this request. This is the restart case: only that part is sent.
  - `running`: a part's session may be going, or neither part is sendable and the deadline has not passed. It is `dead` only when it has no deadline that can be read, `wait_s` after it was recorded.

  A part whose branch holds a result, usable or not, gives back its own row as soon as it is read.
- `cloud_place`:
  - `SendKind.also` names the other request types of a kind, and `CHECK` takes `check.split-requested`, so `request_numbered` finds a split request for a booking.
  - `idle_under_lock` judges a part's row by that part's branch alone. The row is idle once the pair is on record, the part is unsent, or the part's branch holds a result. A split request's row that names no part stays.
  - `sends` of a split request, asked without a part, returns its parts' sends, 1/2 then 2/2. So `sent_unended`, `refused_since`, `wait_on`, `_used_up` and `check_places.by_request`'s "paid" read the parts.
- `_record` removes both part rows once the pair's outcome is recorded.
- `cloud_check._refuse_kept` returns the packages the pick printed, and `begin` keeps them. The project's places path reads `Checked.pick` instead.
- `cloud_split`: `part_branches`, `as_part`, `takes`, `after_a_cut_pair`.
- README: a part of "The check in a cloud session" called *A check in two parts*. It has the setting's example and its keys, and says to turn the setting on only once the part task and the tips carry it. It also says what is booked and sent, how the pair is judged and recorded, and gives a part's task prompt (seven payload lines, `CLOUD-CHECK-PART.json`).
- CHANGELOG under Unreleased: one entry for the whole stage.

Tests (new file `packages/rounds/tests/test_cloud_split_send.py`, 16 tests), by the names the lead's note asks for:
- Two free places, both parts fired, one outcome: `test_two_free_places_send_both_parts_and_the_pair_is_recorded_once`. It covers the kinds in order, two fires of `check-part`, the parts' branches, the request's pick, format and number, one `check.ran` with `parts`, rows given back, and a second run that joins and fires nothing.
- Exactly `at_once = 1`, no setting, and an ineligible pick: `test_where_no_pair_can_be_had_the_whole_check_goes_as_it_does_today` (three cases). Each run's records are exactly the ordinary `check.requested`, `check.sending`, `check.sent` and `check.ran`, with one fire of `check`.
- One free place takes the whole check with no wait: `test_one_free_place_takes_the_whole_check_with_no_wait_for_a_second`.
- Single and pair bookings that compete: `test_single_and_pair_bookings_that_compete_never_pass_at_once`, in which two threads race 20 times against one count with `at_once = 2`. Also `test_a_pair_is_booked_whole_or_not_at_all_and_each_row_names_its_part`.
- Restart with one part sent: `test_a_restart_with_one_part_sent_sends_its_peer_once_and_records_one_outcome`. The process is killed after part 1's start. The rerun sends part 2 alone, each part is fired once, and there is one outcome and one split request. While the pair is unended, the split request's sends are part 1's.
- An uncertain fire is read back and not fired again: `test_an_uncertain_fire_is_read_back_and_never_fired_again`.
- A refused fire gives back its own place only: `test_a_refused_part_gives_back_its_own_place_only_and_the_pair_ends_unfinished`. The pair then ends unfinished at its deadline, with `parts` read and missing.
- Each ended part's place given back by itself: `test_a_part_with_a_result_frees_its_own_place_and_its_running_peer_keeps_its_own` and `test_a_booking_of_a_part_is_idle_by_its_own_branch`.
- `test_a_split_request_is_the_request_a_booking_names`, `test_a_part_is_its_request_by_its_own_branch` and `test_after_a_pair_that_ended_unfinished_the_next_request_goes_whole`.
- What the first builder's tests already prove stands: intake of a good pair, an older rounds, red with the peer missing, the deadline, retry, and a receipt that differs.
- Nothing changes without the setting: every standing test of the sender, the places and the cloud check passes unchanged (below).

Runs (Linux, this sandbox, `-n 2`):
- `test_cloud_split_send.py` five times with the final code: 15 passed each time (6.3, 6.3, 18.0, 6.2 and 6.3 s). It also passed five times, 15 each, on the code before the last change. Its tests wait on events (the fixture's fake clock and sleeps, thread joins), never on a time.
- `test_cloud_split`, `test_cloud_split_send`, `test_check_in_cloud`, `test_check_in_cloud_send`, `test_cloud_send_kinds`, `test_check_cloud_choice`, `_moves_on`, `_flags`, `test_system_check`, `test_check_places`, `_cloud`, `_ends`, `_left`, `_moves_on`, `test_quiet_places`, `test_events`, `test_board` and `test_state` at the commit: 1573 passed in 314 s.
- ruff on `packages/rounds/src/moxi_rounds` and the two test files: clean. `moxi-dev check --only names packages/rounds`: exit 0.

- After 802b391bc: `test_cloud_split_send.py` five more times, 16 passed each time (131.8, 10.3, 8.4, 7.3 and 6.8 s; the first run had a cold start). `test_unfenced`, `test_cloud_split_send` and `test_cloud_split` together: 132 passed. `test_check_in_cloud_send`, `test_check_places_cloud`, `test_cloud_send_kinds`, `test_check_cloud_choice` and `test_check_in_cloud` together: 580 passed in 165 s. ruff clean, names exit 0.

## Decisions the design left open

- **The request's type at the turn (medium; an open question for the lead).** The first builder asked whether to record the request at the turn or to record a split request over an unsent ordinary one. I took the second: `ask` records an ordinary request as today, so nothing changes without the setting. At the turn, with two places free and an eligible pick, a `check.split-requested` is recorded over that request under the next `-r<n>`. The ordinary request it replaces was never sent, but it counts among the three requests a check makes by itself at one tip. So a pair that ends unfinished leaves one more automatic request, the whole check, and past that `--again`. This forecloses nothing: recording at the turn could replace it later, with the same events.
- **A tip whose check can't run a part (medium; an open question for the lead).** I built no test of whether a tip's check takes `--part`. Rounds can't know a project's check command's flags without running code at the tip, and it works on any project. As built, the setting is turned on only once the tips carry it, as the README says. If a tip's part fails anyway, the pair is unfinished and the next request at that tip goes whole (`after_a_cut_pair`), so one cloud attempt is lost and nothing loops. `--full` runs no pick, so it never splits; `--local` doesn't reach the sender.
- **The deadline and the lease (minor).** The split request's `deadline` is `wait_s` from its record. The intake ends a pair at its deadline, so the sender passes no `cut` for a pair. A pair with nothing running and nothing sendable stays `running` until the deadline. It is `dead` only when the deadline can't be read, and that is never so for a request this sender records.
- **A refused part is not sent again (minor).** Its row is given back, as the design says, and nothing books it again, since the design sends an unsent part only while its reservation stands. Unless its peer is red, the pair then ends unfinished at the deadline, and the next request goes whole.
- **The rows during the record (minor).** Both rows are booked naming the ordinary request, the split request is recorded, and then the rows are renamed for it. A process that dies between leaves rows that name the ordinary request, and `give_away` frees them as idle, since that request is unsent.
- **The parts' branches (minor):** the request's own branch with `-p1` and `-p2`, as the first builder's tests already wrote them. A part's start text adds `request:` and `part:` lines before `branch:`, so a reader that takes the last `branch:` line still works.
- **`check_places.py` is not changed (minor).** `cloud_place.sends` reads a split request's sends from its parts, and every reader there, `by_request` included, gets them through it. The design names that file, and I found nothing in it that needs to change.
- **Faults in the first builder's slices:** none mended beyond the read by commit id. `_refuse_kept` now also returns the pick's packages for `begin` to keep; that adds to it and mends nothing.

## The check

`moxi rounds check` was not run; the brief leaves it to the lead or the queue.

Whole-suite runs (Linux, this sandbox, `-n 2`):
- `uv run --locked python -m pytest packages/rounds -n 2` at 0e72dda10: 13114 passed, 69 failed, 7 skipped in 1639 s.
  - 68 of the failures are in `test_rule.py` (`moxi rounds: error: unrecognized arguments: Q1`). They are red at the base as well, as the first builder's runs found (68 at the base and at its tip). They are not mine and not mended.
  - The 69th is `test_unfenced.py::test_nothing_in_rounds_places_a_file_past_the_choke_points`. It was mine, it was fixed in 802b391bc, and the file then passed. I did not run the whole suite again after that six-line fix: I ran the file and the sender's files (above).
- `uv run --locked python -m pytest packages/rounds -m browser -n 2` in Chromium (the preinstalled 1243 build, linked as the 1248 that Playwright asks for): 228 passed in 655 s. No page file changed.
- `moxi-dev check --static` at 0e72dda10: every step passes but `machine`. Its only find was a home path in the first builder's CLOUD-REPORT.md, which this report replaces. At 802b391bc, with this report in place: every step passes, exit 0 (187 s).
- `moxi-dev check --only lint`: sync pass, lint pass, exit 0.

## Deploy steps for the lead

None. The setting is turned on by nobody, and no real cloud session was sent. To use it, the operator sets up a cloud task with the README's part prompt, names it in `split.start`, and turns the setting on only once the tips checked carry `moxi-dev check --part`.

## The cloud session

- **The notes copy** was at `/home/user/moxi-notes`, beside the checkout: 769M and 37060 files. It was already cloned when my first command ran (its folder is dated 4 s before), so I can't tell how long the clone took.
  - Read in the round's folder `notes/designs/long-cloud-check-in-two`: `cloud-prompt-lcc-b2-build-2.md`, `cloud-brief-lcc-b2-build-2.md`, `b2-build.md`, `design.md`, `lead-notes.md`, `note-b2.md` and `slices-b2.txt`, all whole; and `round-note.md` through a search for its stage lines.
  - Named but not read, and not needed: `design-records.md#fold-v3`, `verify-v1.md#the-five-questions` and `../../small-fixes.md:632`. All three are in the copy or beside it.
  - Named and not there: the module-shaping skill and the commit skill, which are skills, not notes. I read CONTRIBUTING.md and `git log` in their place. Without the module-shaping skill I added the new public names of `cloud_split` to its `__all__` in sorted order, and the new methods of `Sessions` and `Checked`, beside the ones they extend. Without the commit skill, each commit has a short subject and a plain body ending in `[skip ci]`, with no trailers. The comms messages and logs the brief cites, on the lead's computer, weren't needed: the brief's own text sufficed.
- **What this session could not do that a builder on the lead's computer does:**
  - The rounds commands (claim, next, check, merge-target, finish, switch): there is no round store here, and no switch was added.
  - mini-2 (Windows) and mac-1 (macOS) runs: owed below.
  - `moxi repo rules` and its Commit-Check trailer: the commits carry none, as the cloud prompt says.
  - The module-shaping and commit skills: CONTRIBUTING.md stood in.
  - Firefox and WebKit browser runs, a render set, and a look at any render picture.
- **What I had to install or work around:**
  - uv `native-tls`, the `checker` user, uv and the CA bundle copied, and the safe.directory entry: about 1 min.
  - tini via apt: under 1 min.
  - The first `uv run` as checker rebuilt the workspace's editable installs: under 1 min. `uv run` rebuilt them again after each `chown` of the checkout, a few seconds each time.
  - The Playwright links, chromium-1243 as chromium-1248 and its headless shell likewise, in the checker user's `~/.cache/ms-playwright`: about 1 min.
  - Commands past the tool's 2 min foreground limit went to the background, and I waited on their logs: no cost beyond the waits.
- **Times (UTC):**
  - First command 2026-12-30 15:11:10. The first push (the read by commit id) was at 15:18:56, the slice 3 code at 15:41:32 and its fix at 16:39:54. The last push, this report, follows at about 16:43.
  - Test and check runs took about 70 of the roughly 100 minutes of wall time: the whole suite (27.3), the browser suite (10.9), the focused runs (about 20), the static and lint checks (about 4), and the runs after the fix (about 7).
- **Token count** (this session's transcript, `/root/.claude/projects/-home-user/<session>.jsonl`, each assistant record counted once per message id, taken at 16:40 UTC): input_tokens 199, cache_read_input_tokens 19,309,803, cache_creation_input_tokens 248,555, output_tokens 80,551, requests 104. These cover the session up to that moment; the few requests that wrote this section and pushed it are not in them.

## Hand-in

state: done
left: none
owed: Windows run on mini-2 of the changed test files: `uv run --locked python -m pytest packages/rounds/tests/test_cloud_split.py packages/rounds/tests/test_cloud_split_send.py packages/rounds/tests/test_events.py packages/rounds/tests/test_check_in_cloud.py packages/rounds/tests/test_check_in_cloud_send.py packages/rounds/tests/test_cloud_send_kinds.py packages/rounds/tests/test_check_places_cloud.py packages/rounds/tests/test_unfenced.py -n 2`
owed: macOS run on mac-1 of the same files: `uv run --locked python -m pytest packages/rounds/tests/test_cloud_split.py packages/rounds/tests/test_cloud_split_send.py packages/rounds/tests/test_events.py packages/rounds/tests/test_check_in_cloud.py packages/rounds/tests/test_check_in_cloud_send.py packages/rounds/tests/test_cloud_send_kinds.py packages/rounds/tests/test_check_places_cloud.py packages/rounds/tests/test_unfenced.py -n 2`
owed: Firefox and WebKit runs of rounds' browser tests, as the lead's computer runs them (`uv run --locked python -m pytest packages/rounds -m browser -n 2` under each engine). They are owed by the cloud prompt's rule, not by the change: no page file changed, and no render set is needed.

The whole stage is built on `claude/cloud-build-lcc-b2-build-2`:
- Slice 1 in 305fb07b9 and slice 2 in c8bbfe65c, both by the first builder; they stand as they were.
- The read by commit id in 56b2fcc20.
- The places of a pair, the README and the CHANGELOG in 0e72dda10 and 802b391bc.

These owed lines cover the first builder's runs too: its changed test files are in the same commands. Two questions are open for the lead (above, under the decisions): whether to record a split request over an unsent ordinary one at the turn, and the tip that can't run a part. Neither keeps the stage from being checked. The setting is turned on by nobody, and no real cloud session was sent. The queue sends the tip's check.
