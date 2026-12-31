# B4 build: the send, the wait and the take-in (moxi/starter-cloud-first)

Branch `claude/cloud-build-scf-b4`, from `44b802c27eddc3c2feee22366991c4d87519f145`.
The `ci/queue-44b802c27edd-1169` ref was gone, so the commit was fetched by its id.
All four slices are built, all in `packages/rounds`. The one new module is
`cloud_build.py`, and the one new test file is `tests/test_cloud_build.py` (44 tests).

Every test run below ran on this cloud sandbox (Linux, 4 cores) as the `checker` user,
with `-n 2` unless it says otherwise.

## S1: the send

Commit `edcc9ac38` (rounds: send a build placed in the cloud to a cloud session).

Built:
- `cloud_build.py`:
  - `look`: the gates of section 6, step 1:
    - the build is open in an open round, and its newest placing (`build_place.placed_of`) is `cloud`;
    - the build step is queued with a brief, and that brief with its base brief is within `BRIEF_CHARS_MAX` now;
    - the worktree is clean and at `build.base`;
    - no claim holds the build (`driving.holds`) other than its own cloud claim (`own_claim`);
    - cloud loads at interface 3.
  - A stage not placed in the cloud raises `NotPlaced` (exit 3). It names `place ... --cloud --record PTR` and records nothing.
  - `Sender.send_once`, one try, holding the build's own request lock (`cloud_build.request_lock`, under `locks/cloud-builds/`, never the check's file) and a quiet-gate ticket of the build's kind:
    1. it reads the state again;
    2. it makes the start commit (`git commit-tree <base>^{tree} -p <base>`, message `cloud build of <round> <stage> [skip ci]`). A send made before keeps its first commit;
    3. it builds `fire_text`: five lines, a blank line, the base brief, then the brief. A text over `FIRE_CHARS_MAX` (65,536) is a failed gate, before any push;
    4. it records `build.sending` while the sends on record are the ones read, and gives the build's row in the count its end (`wait_s`);
    5. it pushes with `cloud_send.push`, never forced, to the build's branch alone, with `cloud_build.push_env`;
    6. it reads the log once more;
    7. it fires, judges the answer (`cloud_place.judge`) and records `build.sent`.
  - The state comes from `cloud_place.standing` with the build's kind (`kind()`). The request is the cloud placing, and its sends are `build.sending`/`build.sent`.
  - A started or unclear send records the build's claim (`claiming.claim(..., no_session=True, cloud=LINK)`), carrying `acts.launch_id()` where one is stamped.
  - The ends of S1:
    - a refusal that may pass, a held round lock or request lock, an unreadable remote and an install pending exit 75, with nothing recorded as an end;
    - a failed gate, or a refusal a person must mend, places the build here (`place_here`: a `build.placed` `here` with the reason, the row removed) and exits 3.
- `events.py`: `build.sending` and `build.sent`, and `cloud` added to `build.claimed`. `state._HANDLERS`, `board.EVENT_STEPS` (build), the board's words and `test_events`' pinned list each gained them.
- `claiming.claim` takes `cloud`. With it, a claim with no session names the link and carries the launch id. Without it, nothing changes.
- `cli.py`: `moxi rounds build ROUND B<n> --cloud [--as NAME]`. Without `--cloud` it is refused with exit 2.

Tests (new, `test_cloud_build.py`, 20 in this slice):
- one send from its start commit: parent, tree, message, the text, the records, the claim and the timed row;
- a second run joins and fires nothing;
- not placed in the cloud;
- `build` without `--cloud`;
- gates: a dirty worktree, a brief grown past 60,000 characters, a fire text over the limit, someone else's claim, and cloud missing. Each is placed here with no push and no fire;
- a refusal that may pass (75, run again sends from the same start commit);
- a refusal a person must mend;
- an unclear start that is never fired again;
- the process ended after `build.sending`, after the push, after the fire and after `build.sent`. Each is run again, and there are never two fires;
- the launch id on the claim;
- the build's lock is not the check's;
- the text's shape;
- with `start` empty nothing is sent.

Runs:
- `test_cloud_build.py`: 20 passed.
- `test_board.py test_claim.py test_contract.py test_events.py test_state.py test_build_placing.py test_build_place.py test_check_in_cloud_send.py`: 944 passed in 1 min 57 s.
- `moxi-dev check --only names|refs|pronouns|machine|times|starts packages/rounds` and ruff on the touched files: clean.

For the next slice: `Sender.run` is the loop, and `stand` reads the state anew.

## S2: the wait

Commit `f3c69fc46` (rounds: wait for a build's cloud session and end it as a builder's job).

Built:
- `--wait`: `Sender.run(wait=True)` reads the log under the round's lock, then the branch with no lock held, every `POLL_S` (90 s). It holds no lock and no quiet ticket while it sleeps, and looks at the quiet gate after each sleep. At its first wait it leaves the launcher's command count (`queue_count.found(...).leave(cloud_send.WAITS_ON)`).
- `read_branch`:
  - `pending` with no branch, at the start commit, or above it with no report at its tip;
  - `result` where the tip changes `CLOUD-REPORT.md` and holds a `## Hand-in` section;
  - `unusable` where the branch does not sit on the start commit.
- The ends:
  - `dead` (`wait_s` passed since the send) and `unusable` raise `BuildFailed` (exit 1), after `place_here`. The branch stays on the remote;
  - an install pending during the wait gives 75;
  - a run again after 75 joins with its own claim standing.
- `build_place.count_kind` is now `cloud_build.kind()`, the real reader and ends (`_no_result` and `_no_read` are gone).

Tests (8 more, 28 in all):
- `wait_s` passed: exit 1, placed here, place freed, branch kept;
- a branch that holds something else, read anew at the next poll;
- an end placed here is never sent again when marked again;
- a run after 75 joins its session with its own claim, with one fire and one claim;
- an update of the install during the wait: 75, with the row kept;
- a queued run leaves the command count at its first wait;
- without `--wait` nothing waits;
- the count's kind is the send's.

Every waiting test hands in a fake clock and sleep. None waits for real time.

Runs:
- `test_build_placing.py test_build_place.py test_cloud_send_untimed.py test_step_workers.py test_cloud_build.py`: 128 passed.
- The names check and ruff: clean.

For the next slice: `Sender.answered` is where a report at the tip goes.

## S3: the take-in

Commit `2eb27380f` (rounds: take a cloud build's commits in with an equal tree).

Built:
- `prove(cwd, start=, tip=)`, the proof of the branch before anything is applied:
  - the tip has one parent and changes `CLOUD-REPORT.md` alone;
  - the start commit is an ancestor;
  - the first-parent chain down to the start holds no merge;
  - a commit that changes the report alone below the tip is a note and is skipped;
  - a code commit that also changes the report is refused.
- `Sender.take_in`, run with the build's request lock held and the gates read again (so the worktree is clean at its base):
  1. Each code commit is applied by `git cherry-pick --no-commit`, then `git commit -F -` with hooks on, `--author` and `--date` of the original, and the message less `[skip ci]` with `rebuilding.commit_line`'s line added by `rebuilding.with_line`.
  2. The tree must equal the session's, the report aside. A refused commit or a differing tree means `git cherry-pick --quit` and `git reset --hard <base>`, and then exit 1, placed here.
  3. The report is written to `<round folder>/b<n>-build.md` (`briefing.report_name`), the file the driver's hand-in reads.
  4. `build.taken_in` is recorded (stage, branch, start, tip, commits, report, state), and the place is freed.
  5. A hand-in that is not `done` places the build here.
  6. With no launch id (by hand), it runs `hand_in.hand_in` on the report and frees its own claim.
- `result_of` reads `build.taken_in`. A run after a take-in says so and exits 0, with no gate read (`Found.taken`).
- `events.py`: `build.taken_in`, with its state, board and `test_events` rows.

Tests (10 more, 38 in all):
- one build sent, reported and taken in, with these checks:
  - the tree equals the session's last code commit;
  - author and date are kept, the message has no `[skip ci]` and ends with the repo's line;
  - the report is in the round's folder and the place is freed;
  - the hand-in keeps both owed lines and the claim is cleared;
  - run again, it says taken in;
- run by the queue (launch id stamped): no hand-in by the command, and the claim carries the launch;
- the session's notes below the tip are not taken in;
- a partial report (`state: left`) is taken in and placed here after;
- a merge commit, a tip that is not the report alone, and a base that is not the start commit, as three cases;
- a tree that differs;
- a commit a hook refuses (a `commit-msg` hook);
- each commit passes the repo's hooks (the hook ran twice).

Each refusal leaves the worktree clean at its base, places the build here, and writes no report.

Runs:
- `test_cloud_build.py`: 38 passed.
- `test_events.py test_state.py test_board.py test_hand_in.py test_build_placing.py test_claim.py test_rebuild.py`: 821 passed.
- ruff and the names check: clean.

What was wrong in this commit and mended in S4's: the report was written with `Path.write_text`, which `test_contract.py` refuses (check 8, write sites), and a commit of the proof was named `at`, which the shown-time step reads as a time. I ran neither of those two on this commit. Both are clean at S4's commit, so the tip is clean.

## S4: connectors, a late report, output, README and CHANGELOG

Commit `d2688c5ce` (rounds: a connector named in a cloud build's report shuts the cloud).

Built:
- `connectors_of(text)` reads the report's first `connectors:` line (under a list mark or in bold too): `none` gives empty, and no line gives None. The take-in records `connectors` on `build.taken_in`. Where any are named, it calls `build_place.shut(repo, why)` and prints why and the way to open the cloud again.
- `build_place.shut`, `shut_of`, `shut_file` and `open_cloud`:
  - the note is `STATE/rounds/cloud-builds/<project>.shut.json`, with no end time;
  - `_taken` reads it before its add and places the build here with `no cloud place free: the cloud takes nothing now (<why>)`.
- `moxi rounds place PROJECT --cloud-open --record PTR` checks the pointer's shape, removes the note and says what it was. The stage of `place` is optional now, for this form only.
- `moxi rounds build ROUND B<n> --cloud --take-in` (`cloud_build.take_in`, `Sender.take_in_late`):
  - it reads the newest cloud placing that was sent (`sent_placing`), standing or not, and only the worktree's gate;
  - with no report at the tip it refuses with exit 3, writing nothing;
  - a worktree that is not clean at the base is refused;
  - it cannot be given with `--wait`.
- The command's output: each step prints a line (sent, with the link and branch; taken in, with the count of commits and the report's path; handed in, with the state; the connectors' note). The ends print through the CLI's error lines with their fix.
- README:
  - "Where a build is built" no longer says the send is missing;
  - a new "Sending a build to the cloud" covers the gates, the send, the wait, the take-in, a late report, connectors, the build task and what its prompt must do, and what a build spends. It says the branch is never deleted by rounds;
  - two new rows in the command table.
- CHANGELOG: one entry.
- The two faults of S3's commit, mended.

Tests (6 more, 44 in all):
- a report naming connectors: taken in, the next placing here with no cloud place free, then `--cloud-open` opens it;
- `--cloud-open` needs a record and a project;
- the connectors line's shapes;
- a late report taken in with `--take-in` (refused before it is pushed, handed in after, and a second run says taken in);
- a late take-in refused on a dirty worktree;
- `--take-in` with `--wait` refused.

Runs:
- `test_cloud_build.py test_contract.py test_board.py test_state.py test_claim.py test_hand_in.py`: 608 passed.
- `test_cloud_build.py test_contract.py` again after the rename: 45 passed.
- `moxi-dev check --only names|refs|pronouns|machine|times|starts packages/rounds`: each exit 0. ruff on `src/moxi_rounds` and the test file: clean.

## The whole suite, the browser tests and the checks (at the tip)

These ran on the tree of S4's commit, and the keep-sorted fix below followed.
- **rounds' whole suite** (not browser), `uv run --locked python -m pytest packages/rounds -n 2 -q`: 69 failed, 13,268 passed, 7 skipped in 27 min 24 s.
  - 68 of the failures are in `tests/test_rule.py` ("unrecognized arguments"). They are red at the base as well: `packages/rounds` checked out at `44b802c27` gives 68 failed and 102 passed for that file. So they are not this build's.
  - 1 failure was this build's: `tests/test_keep_sorted.py` (`cloud_build.__all__` out of order). It is mended in commit `e39f0ae34` (rounds: keep cloud_build's exported names in sorted order). After that, `test_keep_sorted.py` gave 3 passed and the new test file 44 passed.
- **rounds' browser tests in Chromium**, `uv run --locked python -m pytest packages/rounds -m browser -n 2 -q`: 246 passed in 10 min 57 s. No page file changed, so no render test was added.
- **Repeats**: `tests/test_cloud_build.py`, which starts git processes and hooks, ran five times under `-n 2`. It gave 44 passed each time, in 13 to 15 s. Its waits use a fake clock and sleep.
- **`moxi-dev check --static`** at `e39f0ae34`: exit 0. Tags, refs, names, ruff, release, pronouns, machine, times, reads and starts all passed.
- **`moxi-dev check --only lint`**: exit 0. rounds kept its 3 contracts, and deptry found no issues.

## Decisions the design left open

1. **The remote is `cloud_check.remote`.** `cloud_build` has no `remote` key, and the design names none. Weight light; it forecloses a build remote of its own only until a key is added.
2. **The build's lock.** `request_lock` is a file of the build's own (`locks/cloud-builds/<project>/requests/<round>/<stage>.lock`), held for each try and for the take-in. It stands for the "build's worktree lock" the take-in names, which the code does not have. Light.
3. **The row's end.** The send gives its own untimed row an end by a timed add with no limit, since the place was taken at the placing (rule 4). A refusal keeps the row with that end, not dropped, so the place is held until `wait_s` after the send (rule 5). Light.
4. **What reads as a report at the tip.** The tip changes `CLOUD-REPORT.md` and that file holds a `## Hand-in` section. A notes commit with no Hand-in reads as a session still at work. Below the tip, commits that change the report alone are notes and are skipped. A code commit that also changes the report is refused. The equal tree is read with `CLOUD-REPORT.md` aside. Weight medium. The design says "one commit that changes CLOUD-REPORT.md alone, on top of code commits", but cloud sessions push notes commits partway, as this one did. Forecloses nothing.
5. **The claim's link** goes in a new `cloud` field of `build.claimed`. The build's own claim is a cloud claim made after its placing; any other claim that holds refuses the send. Light.
6. **Clearing its own claim by hand** is the freeing mark the driver already reads: a `step.worker` of the build step with no worker and not queued, written after the hand-in. That also ends the placing (`placed_of`), which is what a build handed in needs. Weight medium: the CLI refuses that mark on a build step (`needs-builder`), and here the command writes it itself. Forecloses nothing.
7. **The report's file** is `b<n>-build.md` in the round's folder, overwritten where one is there, since that is the one the driver's hand-in reads. Light.
8. **The connectors note is a file of its own** (`cloud-builds/<project>.shut.json`), not the count file's "takes nothing" key. That key is bounded by `wait_s` at every read and written back so, so it has no form with no end time. The placing reads the file just before its add, outside the count file's lock, so a placing in the same moment as the take-in may still get the place. A report with no `connectors:` line shuts nothing. Weight medium; a later change can move the note into the count. `--cloud-open --record PTR` checks the pointer's shape but records it nowhere, since the note is this machine's state and belongs to no round. Light.
9. **The ends as errors.** `GateFailed` and `NotPlaced` (Refused, exit 3), `BuildFailed` (exit 1) and `TryAgain` (exit 75). An unreadable remote or a held round lock exits 75 at once, with no grace time as the check's wait has, since the queue runs the job again and it joins. An install pending during the wait exits 75 rather than waiting it out. Light.
10. **A command ended between applying the commits and recording the take-in** leaves the commits in the worktree. A run again then finds the worktree not at its base and ends as a failed gate, placed here. This is a known cost, like the check's start killed after its push, which leaves no session (and the build waits `wait_s`, then ends 1). Light.
11. **Telling the build's notify name** why the cloud was shut is not built (see left: below). The command prints why and how to open it. A lead must decide whether rounds tells the notify name or the launcher does at B5.
12. **No module-shaping skill.** Without the skill I used CONTRIBUTING.md's rules (sorted `__all__`, keyword-only bools, units in names). The public surface added: `cloud_build` and its `__all__`, the `shut`, `shut_of`, `shut_file` and `open_cloud` functions of `build_place`, `claiming.claim`'s `cloud`, the events `build.sending`, `build.sent` and `build.taken_in`, `build.claimed`'s `cloud`, and the verbs `build ... --cloud [--wait|--take-in]` and `place PROJECT --cloud-open`. Nothing moved to the core or another package, and no version or floor changed.

No new restriction or lost capability. With `cloud_build.start` empty, as it ships, every build is placed here, and `moxi rounds build` refuses it with how to place it. Nothing else changes. No switch was added (`cloud_build.start` is B3's), and there is no deploy step.

## The cloud session

- **The notes copy**:
  - It sat at `/home/user/moxi-notes`, beside the checkout: 786M, 38,045 files. I can't tell how long the clone took, because it was there before my first command.
  - Read whole: `notes/designs/starter-cloud-first/cloud-prompt-b4.md`, `brief-b4-build-1.md`, `base-b4-1.md` (which holds the design's text, sections 1 to 14 and the data block, read there and not in `design.md` itself), `note-b4.md`, `slices-b4.txt` and `b6-build.md`.
  - Read in part: `b2-build.md` (from "What the next stage must know" to its session section), `b1-build.md` (from "What a next stage must know" through its decisions) and `lead-notes.md` (the B4 lines and everything from the Q1 entry on).
  - Every file I was sent to was there. The design also names `cloud-check-switch/design.md` and `reports/d96-ten-cloud-builds.md`. Both are in the copy, and I did not need to open them: the code of the check's state was read instead.
- **What this session could not do that a builder on the lead's computer does**:
  - The rounds commands (claim, next, check, merge-target, finish, switch): there is no round store here. No switch was added.
  - The test machines: no mini-2, no mac-1, no `moxi remote run`.
  - The commit step: there is no `moxi repo rules` and no Commit-Check trailer. Each commit ends in `[skip ci]` and was made under this place's own identity.
  - The skills (commit, module-shaping): I read CONTRIBUTING.md instead. Decision 12 says what I did without module-shaping.
  - `b4-build.md` in the round folder: this file stands in for it.
- **What had to be installed or worked around**:
  - uv's `native-tls` in `/etc/uv/uv.toml`: under 1 min.
  - A `checker` user, with uv and the CA bundle copied in and `safe.directory` set; tini from apt, in the background: about 2 min.
  - Playwright's revision 1248, linked to the preinstalled Chromium 1243 under the `checker` user's `~/.cache/ms-playwright`: about 1 min.
  - Runs longer than 10 min went to the background with logs under `/home/checker`. A check's output piped through grep hid its exit code until I set `pipefail`, so the shown-time finding of S3 was found only at S4. That cost about 5 min.
- **Times (UTC, 2026-12-31)**: first command 00:13:36; last push about 01:47 (this report's commit). About 55 of the 94 min of wall time went to test and check runs: the whole suite 27 min, the browser tests 11 min, static and lint 6 min, the base run of `test_rule.py` 1 min, the repeats 1 min, and targeted runs and checks about 9 min.
- **Tokens**: summed once per message id from this session's transcript under `/root/.claude/projects`, taken at 01:46 UTC. input_tokens 309, cache_read_input_tokens 39,982,421, cache_creation_input_tokens 321,907, output_tokens 117,190, over 163 requests.


## Hand-in

state: done
left: the build's notify name is not told why a connector shut the project's cloud (design section 6, step 6); the command prints why and how to open it, and a lead must say whether rounds or the launcher tells it
owed: Windows run of the new test file and the files it reads, `uv run --locked python -m pytest packages/rounds/tests/test_cloud_build.py packages/rounds/tests/test_build_placing.py packages/rounds/tests/test_build_place.py packages/rounds/tests/test_claim.py packages/rounds/tests/test_events.py -n 2` on mini-2
owed: macOS run of the same command on mac-1
owed: rounds' browser tests in Firefox, `uv run --locked python -m pytest packages/rounds -m browser --ui-browser firefox -n 2`, and in WebKit where CI runs it, `--ui-browser webkit` (Chromium ran here, 246 passed)
owed: the scoped check at the tip, `moxi rounds check moxi/starter-cloud-first B4 --wait`, sent by the lead or the queue
owed: the stage's done-when by hand on the lead's computer, `moxi rounds build ROUND B<n> --cloud --wait` against a test remote and a stand-in task; here the same path ran in `test_a_build_sent_reported_and_taken_in_has_an_equal_tree_and_is_handed_in`, with a local bare remote and a stand-in fire

All four slices are built and pushed in `edcc9ac38`, `f3c69fc46`, `2eb27380f` and
`d2688c5ce`, with the keep-sorted fix in `e39f0ae34`. The 68 failures of
`tests/test_rule.py` are red at the base as well. Nothing of the launcher changed.
