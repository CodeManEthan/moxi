# B1 build: moxi/one-whole-check-per-build (cloud session)

Branch `claude/cloud-build-owc-b1`, base `b8650e4a5a021d4241892e0263335eafbc06b83a`. Scope
`the-fix.md`, read whole; the brief, its base, `note-b1.md` and `lead-notes.md` read too. Both
slices are built, in the brief's order. All runs below were on this cloud sandbox (Linux, 4
cores, 15 GiB, Python 3.12), as user `checker` under `tini`, each pytest run bounded by
`timeout -s INT -k 30`, one at a time, `-n 2`.

## S1: a check that already runs or waits elsewhere makes the check not due

Commit `cc8437a41` (rounds, launcher: queue no check while one runs or waits elsewhere).

What it built:

- rounds, `step_launch.check_due` (and `api.check_due`'s docstring): three new reasons, read
  after `check-in-line` and before `check-step-owned`, with `DUE_REASONS` in that order and
  `ELSEWHERE_REASONS` naming the four that say a check runs or waits somewhere:
  - `check-on-lane`: an away record of the machine's check line (a coordinated ticket
    placed on a lane) of the round, stage and step `check`, while its waiter lives;
    `check-in-line` itself now reads waiting tickets apart from away ones.
  - `check-in-cloud`: the stage's open cloud request (`cloud_check.open_request`) is at the
    tip, and less than the project's `cloud_check.wait_s` has passed since it was asked or
    since its newest send that was not refused (asked, being sent, or sent with no recorded
    end). Where rounds starts the project's sessions itself (`cloud_check.start`), a request
    asked and never sent is no reason: only a check that waits sends it, and that check shows
    in the line or the build's lock.
  - `check-driven`: another check holds the build's lock (`check_driver.build_lock`, read with
    `files.lock_held`, which creates and takes nothing): it chooses the build's place, or
    runs or waits at one, here, on a lane or in the cloud.
- launcher, `queued_check`: `_checking` also finds a job not ended whose argv runs
  `moxi rounds check ROUND B<n>` without `--early`, round step or not (`runs_check`, by
  `jobcap.short_verb`): reason `job-runs-check`. While rounds answers one of its four
  elsewhere reasons, or a job carries the check step (`job-checks-stage`) or runs the check
  (`job-runs-check`), the reading is held (`HOLDS`): `queue_store.check_decision` takes a
  decision event of the new kind `check-held` (`queue_store.CHECK_HELD`) as "keep the mark,
  count no try, stamp the try's time", writes the event once per job and reason (once key
  `check-held:<seq>:<reason>`), and the tick says `JOB: the check of R B<n> waits: REASON:
  DETAIL; read again in 60 s`.
- CHANGELOG bullets in both packages; launcher README's account of the tick's reading.

**What wakes the check that isn't queued.** The ended job keeps its `check_owed` mark while
held, so the tick reads it again every `READ_EVERY_S` (60 s), with no limit on tries. When
the other check ends with no result (its ticket or lane waiter gone, its build lock let go,
a `check.unfinished` recorded for its cloud request or the request past `wait_s`, its job
ended or removed) rounds answers due and that reading queues the check job then. When it ends
with a result, rounds answers `check-passed-at-tip` or `check-failed-at-tip` and the mark is
dropped with that reason, as before.

Tests (new or changed):

- rounds `tests/test_step_launch.py`: `test_check_due_names_its_reasons_in_their_order`
  (changed), `test_check_due_reads_on_lane_for_a_check_placed_on_a_lane_while_its_waiter_lives`,
  `test_check_due_reads_in_cloud_for_a_request_asked_at_the_tip`,
  `test_check_due_reads_in_cloud_for_a_request_being_sent_or_sent_with_no_end` (3 cases),
  `test_a_cloud_request_that_ends_with_no_result_leaves_the_check_due`,
  `test_a_cloud_request_is_waited_for_no_longer_than_the_projects_wait`,
  `test_check_due_reads_driven_while_another_check_holds_the_builds_lock`.
- launcher `tests/test_queued_check.py`: new
  `test_a_check_that_runs_or_waits_elsewhere_holds_the_reading_until_it_ends` (4 reasons x
  ends with no result / with one), `test_a_job_that_runs_the_check_by_its_command_holds_the_reading_until_it_ends`
  (removed, failed, done with a pass), `test_a_job_that_runs_only_the_early_parts_by_its_command_holds_nothing`,
  `test_runs_check_reads_a_whole_check_of_the_stage_by_its_argv` (10 cases); changed to the
  held behaviour: `test_none_is_queued_when_rounds_reads_the_check_not_due` (check-in-line now
  holds, left out of its cases), `test_a_job_that_arranges_the_check_already_stands_the_tick_aside`,
  `test_order_verification_ends_while_the_early_job_waits_then_its_end_queues_the_check`,
  `test_order_both_ends_read_in_one_tick_queue_one_check`, `test_order_a_job_removed_or_dead`,
  `test_a_project_that_does_not_wait_for_a_verdict_queues_the_check_at_the_builds_end`,
  `test_a_check_step_job_queued_by_hand_or_a_chain_stands_aside_open_and_is_read_ended`,
  `test_a_check_step_job_that_ran_the_check_ends_with_none_queued`. Where a held
  verification's reading is read again first it, not the job that ended, queues the check;
  the tests now say so. Every outcome (one check per tip) is unchanged.

Runs at the S1 tree:

- rounds whole suite: 12807 passed, 69 failed, 6 skipped (1579 s). 68 failures are
  `tests/test_rule.py`, red at the base as well (68 failed, 102 passed at `b8650e4`, run
  alone). The 69th, `test_check_cloud_moves_on.py::test_a_fresh_session_asked_for_at_a_used_up_tip_is_a_place_left`,
  was mine (an `--again` request nobody sends held the check); fixed before the commit by the
  `cloud_check.start` rule above; `test_check_cloud_moves_on.py` and `test_step_launch.py`
  then 145 passed.
- launcher whole suite: 14940 passed, 14 skipped (685 s).
- `moxi-dev check --only names|ruff|refs` on both packages: pass.

What S2 had to know: the hold only covers the tick's reading; it changes nothing in how a
check takes a place here.

## S2: a whole check Moxi started by itself waits beside another whole check here

Commit `96b76c4fb` (rounds: a check Moxi started waits beside no other whole check).

How the check knows Moxi started it: `--if-due`, which only the tick's check job (and its
early job, which runs no whole check) passes. `checking.check` with `if_due`, no `--step` and
no `--early` puts `self_started: true` (`check_line.SELF_STARTED`) on its tickets' standing,
so the ticket and the holder record carry it. No new setting, command or flag.

What it built, in `check_line`:

- `Held.is_whole_check`: a held place whose record is of the step `check` and no lander's.
  `whole_checks_held(lock_path)` reads them, an orphan's run too, taking no lock.
- `decide(..., beside_checks=True)`: with `beside_checks` false and a whole check among the
  held places it waits with the new reason `checks`, before every other limit. `_decide_for`
  passes `beside_checks=not is_self_started(record)`, so it holds the ticket's own poll,
  `front` and a passer's decision for it alike.
- Its turn: while a whole check holds a place, a self-started ticket stands ahead of nobody
  (`_remove_dead` with an `own`, and `front`), so every other ticket goes on as without it; it
  keeps its file, number and `line_n`, and is first again once no whole check holds a place.
- Its words: `checks_words`, in the waiting line and in a `--no-wait` refusal: `check lock 2
  is free; waiting: proj-a/x B1 holds a place, and a check Moxi started by itself runs
  beside no other whole check on this machine; it keeps its turn`. The ticket's
  `waiting_on` reads `checks`.
- Docstrings of the module (a paragraph of its own), `decide` and `Decision`; rounds README
  (the check command's waits, The machine's check lock, interface 4's reasons for S1 too);
  launcher README (the check job is such a check); CHANGELOG bullets in both packages.

Tests: new rounds `tests/test_check_by_itself.py` (10):
`test_a_check_started_by_itself_waits_beside_a_whole_check_and_one_asked_for_does_not`,
`test_what_is_no_whole_check_holds_no_check_started_by_itself` (pre-check part, held command,
picture set, lander), `test_a_check_started_by_itself_waits_for_one_that_moxi_started_too`,
`test_a_ticket_is_started_by_itself_only_as_a_whole_check_with_the_field`,
`test_while_it_waits_it_stands_ahead_of_nobody_and_keeps_its_turn`,
`test_two_checks_started_by_itself_in_one_minute_the_second_waits_and_runs_after` (memory
for two: the second waits and says why, one asked for by hand starts beside the first, the
second takes place 1 once the first ends), `test_no_check_started_by_itself_waits_for_itself`;
and in `tests/test_step_launch.py`
`test_only_a_check_run_with_if_due_takes_its_place_as_one_moxi_started` (2).

Runs at the S2 tree:

- the new and changed timed and process tests five times under `-n 2`
  (`test_check_by_itself.py` and the lane, cloud, driven and if-due tests of
  `test_step_launch.py`): 20 passed each time.
- rounds whole suite: 12820 passed, 68 failed (all `tests/test_rule.py`, red at the base),
  6 skipped (1587 s).
- launcher whole suite: not run again; no launcher code or test changed after its green
  run at S1 (only its README and CHANGELOG).
- `moxi-dev check --only names|ruff|refs|pronouns|machine|times|starts` on both packages:
  pass; `--only lint` (import rules, deptry) on both: pass; `moxi-dev check --static`: exit 0,
  every step pass.
- browser tests in Chromium at the S2 tip, `-m browser -n 2`: rounds 228 passed (678 s);
  launcher in two parts, its `test_browser_home_*.py` files 436 passed (1450 s) and the
  rest 162 passed (422 s). Run once, at the S2 tip, which holds S1's code too.

## Decisions the fix left open

- **Moxi-started means `--if-due`.** A person who runs `moxi rounds check ROUND B<n> --if-due`
  by hand is held to the same wait. Light: the flag is the tick's; nothing else reads it so.
  Forecloses nothing; a flag of its own would need a ruling (no new flag in this fix).
- **Which reasons hold the reading.** The four elsewhere reasons plus `job-checks-stage` and
  `job-runs-check`. `check-step-owned` (a worker record on the step) still drops the reading
  as before: a stale record would hold it forever, and the fix's list names no worker record.
  Light; forecloses nothing.
- **`job-checks-stage` now holds instead of dropping.** The early job carries the check step,
  so a verification's reading waits while it runs, then is read again. Outcomes are as
  before (one check job per tip); the check is queued by whichever held reading is read
  first. Light.
- **A held reading has no limit of tries.** It is read once a minute until the other check
  ends; a cloud request counts for `cloud_check.wait_s` at most, so it never holds past that.
  A lane or line ticket counts only while its process lives. Light.
- **A request asked and never sent** holds only where someone else runs the project's cloud
  sessions (`cloud_check.start` unset): where rounds starts them, only a check that waits
  sends one, and it shows in the line or the build's lock. Medium: it keeps `--again` at a
  used-up tip working as before (`test_check_cloud_moves_on.py`).
- **A check sent with `--lane NAME` by hand** leaves no trace this machine reads (no ticket,
  no build lock), so only its queue job, if it has one, holds the tick. Light; reading it
  would need a record on the lane send.
- **A job's command is read by its first word** (`moxi` or `moxi.exe`, as `jobcap.short_verb`
  reads it); a job that wraps it (`uv run moxi ...`) is not seen. Light.
- **The tick's own check job removed at a tip** is still not queued again there
  (`check-queued-at-tip`, as before); a held reading of a by-hand job or another place is.
  Light; forecloses nothing.
- **Interface number.** `check_due` gives new reasons but no interface was added: an older
  launcher reads them as any not-due reason and drops the reading, as today. Light.
- **Which places hold a self-started check.** Only whole checks (step `check`, not a
  lander's); a lander run, a pre-check part, a held command and a picture set (`render`)
  neither hold it nor wait for it. Light.
- The cloud files `cloud_send.py`, `cloud_place.py`, `cloud_check.py` and `checking.py`
  are touched as little as the fix allows: `checking.py` gains the four lines that mark the
  ticket; the cloud files are only read (`open_request`, `sends`, `starts`).

No switch was added; no deploy step.

## Owed runs

- Windows (mini-2), both packages' changed tests:
  `uv run --locked python -m pytest packages/rounds/tests/test_step_launch.py packages/rounds/tests/test_check_by_itself.py packages/rounds/tests/test_check_cloud_moves_on.py -n 2`
  and, in a run of its own,
  `uv run --locked python -m pytest packages/launcher/tests/test_queued_check.py -n 2`.
- macOS (mac-1): the same two commands.
- Firefox and WebKit browser runs of both packages, and the render set; none of the
  stage's changes touches a page (`web/`, `page.py`, `pagehandlers.py`), so no render
  test was added.

## The cloud session

- The notes copy: `/home/user/moxi-notes`, beside the moxi checkout; 753M, 36343 files
  (`du -sh`, `find -type f | wc -l`). It was there at my first command (05:36:24Z); how long
  its clone took can't be told from here. Read: `notes/designs/one-whole-check-per-build/`
  `cloud-prompt-b1.md`, `brief-b1-build-1.md`, `base-b1-1.md`, `note-b1.md`, `the-fix.md`,
  `lead-notes.md`, `round-note.md`, `slices-b1.txt` (each whole). Not read: `queue-owc-b1-vb1.md`
  (a verification brief, not this build's). No file I was sent to was missing; the brief
  names no earlier build report (`b1-build.md` had none to read: no slice was on the branch).
- Not done here that a builder on the lead's computer does: `moxi rounds claim`, `next`,
  `check`, `merge-target`, `finish` and `switch` (no round store; no switch was needed);
  Windows (mini-2) and macOS (mac-1) runs, owed above; the commit step's `moxi repo rules`
  and its Commit-Check trailer (commits carry `[skip ci]` and no trailer instead); the
  skills (commit, module-shaping): CONTRIBUTING.md read in their place, and I kept to it
  (CHANGELOG bullets at the top of Unreleased, sorted `__all__` entries, units in names,
  no new public surface beyond the reasons and the ticket field); Firefox, WebKit and the
  render set.
- Installed or worked around: `native-tls = true` in `/etc/uv/uv.toml`, user `checker`, uv
  and the CA bundle copied, `tini` from apt, `uv sync` (about 2 min, in the background
  while I read code); Chromium 1243 symlinked as Playwright's 1248 under
  `/home/checker/.cache/ms-playwright` (1 min); `UV_CACHE_DIR` kept at checker's cache for
  the scratch-home runs, else every `moxi-dev` call rebuilt the workspace (a few minutes
  lost); the 120 s foreground limit, so suites ran detached with logs under `/home/checker`.
- Times (UTC, 2026-12-30): first command 05:36:24; last push the push of this report, just after 07:52:14Z. Test and check runs
  took about 135 min of the wall time (rounds whole suite twice, 26 min each; launcher
  whole suite 11 min; rounds browser 11 min; launcher browser 32 min; static checks and the
  targeted runs about 15 min), most of it while I wrote code or the report.
- Tokens, summed once per message id from this session's transcript
  (`/root/.claude/projects/-home-user/<session>.jsonl`) at 07:52:14Z 2026-12-30: input 365,
  cache read 42,728,029, cache creation 277,577, output 90,568, over 193 requests. I stopped
  at about the 250k mark of context: both slices were committed by then; only the report
  and the launcher browser run were left.

## Hand-in

state: done
left: none
owed: Windows (mini-2) and macOS (mac-1) runs, each package in a run of its own: `uv run --locked python -m pytest packages/rounds/tests/test_step_launch.py packages/rounds/tests/test_check_by_itself.py packages/rounds/tests/test_check_cloud_moves_on.py -n 2` and `uv run --locked python -m pytest packages/launcher/tests/test_queued_check.py -n 2`
owed: Firefox and WebKit browser runs of rounds and launcher, and the render set: `uv run --locked python -m pytest packages/rounds -m browser -n 2` and `uv run --locked python -m pytest packages/launcher -m browser -n 2` in each browser
owed: the scoped check at the tip (`moxi rounds check moxi/one-whole-check-per-build B1 --wait`), queued by the lead

Both slices are built, in order: S1 in `cc8437a41`, S2 in `96b76c4fb`, on
`claude/cloud-build-owc-b1`. Nothing is left in the tree uncommitted. `tests/test_rule.py`
of rounds is red at the base (68 failures) and stays so; it is no part of this build. The
finish is not mine to run: the lead queues it once the check and the verification count.
