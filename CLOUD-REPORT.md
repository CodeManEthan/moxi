# Build report: moxi/build-usual-usage, stage B3 (cloud session)

Branch `claude/cloud-build-buu-b3`, from the build's base 153a3d1e58d1d8fc637a56e5dfe0f7ca42f00225
(the `ci/queue-153a3d1e58d1-1136` ref was gone; the commit was fetched by its id). All
four slices are built, each committed and pushed with its tests green. Machine for every
run: this cloud sandbox, Linux, 4 cores, Python 3.12.3, runs as the user `checker`, `-n 2`.

**Baseline at the base:** the whole rounds suite at 153a3d1e5: 68 failed, 12,829
passed, 7 skipped in 1,631 s. All 68 are in `tests/test_rule.py` (argparse answers
`unrecognized arguments: Q1` to `moxi rounds rule ROUND Q1 ...`): red at the base, not
touched by this build.

## S1: the link to usage, the part names, the guess at a commission

Commit a99e3209f.

- New `packages/rounds/src/moxi_rounds/build_usage.py`: usage reached only through
  `moxi.modules.load("usage", interface=24)` after `modules.available("usage")`
  (`usage_api`); the group `<round>:<stage>` (`group`); the part names in one place,
  `BUILDING = ("builder/build", "build")`, used for the guess and for every range read
  here; `spans`, each build of a log with its commission time, its events and its end,
  read as `builds.builds` reads them (a new commission after a drop is a new build).
- `after_write(name, appended, history)`: at a `build.commissioned`, the stage's ended
  builds are closed first (S1: a dropped one as dropped, so the group opens again), then
  `guess_group(group, repo, opened_at=<commission at>, parts=BUILDING)`. Never raises but
  the test fence's refusal.
- `commissioning.commission` calls it once `write.record` returned, so no round or
  project lock is held; its docstring says so.
- `pyproject.toml`: the `usage` extra, `moxi-usage>=0.2.3,<0.3` (a new extra, no floor
  raised); `uv.lock` relocked. `module.py` OPTIONAL gains `usage`; `tests/test_module.py`
  pins it.
- `usual_time.py`: one comment line above `NEWEST`, `NEEDED`, `CUTS`: usage's usual ranges
  use the same numbers (`moxi_usage.usual`) and the two are kept the same.
- Tests, `tests/test_build_usage.py`: the group's name; the building names hold no fix;
  spans with a drop and a new commission; a commission with no time or repo is no span;
  the guess with the building names; events that neither commission nor end ask nothing;
  a guess that fails raises nothing; a stage commissioned again closes its dropped opening
  first; without usage and with an older usage nothing is asked; in usage's own fenced
  store, the guess saved and the group opened again with the dropped opening closed; a
  commission tells usage once its write is done; a commission goes through with usage
  failing.
- Run: test_build_usage, test_module, test_commission, test_usual_time: 182 passed,
  2 skipped (existing skips). ruff and `moxi-dev check --only names packages/rounds`: clean.

## S2: the close at a landing and at a drop

Commit 609722cb7.

- `build_usage.close(name, span, steps, usage=, launcher=)`: a dropped build's opening is
  closed as dropped (`close_dropped`), with nothing gathered and no result. A landed one:
  `gather` labels each agent run made for it that has no label (`label_run`), then
  `close_group(group, <finish at>, opened_at=<commission at>, outcome=GROUP_FINISHED,
  missing_runs=N)`, then `save_result(group, opened_at=..., repo=..., cloud_checks=K)`.
  Each call is made only where usage has none on record, so the close and the result are
  two calls and each is made again when it failed.
- The runs: the `launch` of every `build.claimed`, `verdict.recorded` and `drive.ended`
  of the build in the round's log; and the `run_ids` of every queue job `stage_jobs`
  (launcher interface 19, from the commission's time) ties to the build by its round step
  (`round`, `stage`) or by rounds' brief line alone (`brief_round`, `brief_stage`). A
  run's part: `<role>/<step>` from the flow, as the launcher labels a round step's run; a
  claim in the builder's role is the `build` step's (`builder/build`); a brief-line job
  whose run no log record names is `other`.
- Incomplete (`missing_runs`): +1 per claim with no launch id (a session that was no
  queue run), +1 per run usage has no record of (`label_run` answers None), +1 once when
  the queue can't be read for the build: no launcher at interface 19, or a commission
  older than the queue keeps ended jobs (the launcher's `queue.keep_days`, read through
  its config, 90 where it can't be read). A command job has no run ids and adds nothing.
  A `stage_jobs` read that raises (a busy store) makes no close: it is made again later.
- Cloud checks sent: each `check.sent` of the build whose outcome is `started` or
  `unclear`.
- Where the close runs, and no lock held: `finishing.finish` calls `after_write` after
  `finish_lock.release`; `dropping.drop_build` and `dropping.drop` after `write.record`
  returned; the merge queue's lander calls `after_landing(name, stage)` after it lets go
  of the finish lock, both after a batch lands (each member) and in
  `retry_owed_finishes`. `after_landing` reads the round's log without a lock. Cost in
  the lander, per landed member: one read and fold of the round's log, one `stage_jobs`
  read (read-only, no lock a queue writer waits for), one `group_records` read, one
  `label_run` per run, one `close_group` and one `save_result`, each a short write to
  usage's store. A failure costs nothing but a retry later.
- Tests, `tests/test_build_usage_close.py`: the log's launches and the queue jobs' runs
  labelled with their parts, other rounds' and stages' jobs left out, the result with two
  cloud checks of three sends; a run both name labelled once; a builder from a round step
  and one from a brief line both count as building (with the launcher's own
  `round_step.run_label`); a command job makes nothing incomplete; a claim with no
  launch, a run usage has no record of, no launcher and a build older than the queue
  keeps its jobs each make it incomplete; a build open more than 90 days reads incomplete
  with the shipped keep; a failed close made again with its result; a failed result
  saved again with no second close; a queue that can't be read makes no close; a drop
  closes as dropped and gathers nothing; a round's drop closes each build it ended; the
  new build's close reads the queue from its own commission; a drop with usage failing
  goes through; in usage's fenced store, a finish closes its group once the finish lock
  is let go (incomplete, with its guess) and a drop closes its group as dropped.
  `tests/test_build_usage_lander.py`: a landing by the lander closes its group with the
  finish lock let go.
- Runs: test_build_usage_close, test_build_usage, test_finish, test_build_drop,
  test_drop: 175 passed; with test_build_usage_lander, test_queue_batch and test_lander:
  238 passed. ruff and names: clean.

## S3: the one pass over the builds landed in the last 90 days

Commit 8ab72645f.

- `build_usage.first_pass(settings=...)`: every project's rounds (`folders.homes`,
  `folders.slugs`), every build that landed in the 90 days before it runs, closed by the
  same `close` (so with a result and no guess, and incomplete where the queue no longer
  keeps its jobs). It writes its mark (`<rounds state>/usage-first-pass`) only once every
  build it read is closed and every log was read; from then on it reads nothing. A build
  already closed is left as it is, so a pass stopped or failing part way is taken up
  again by the next one and closes nothing twice.
- **What starts it:** the notice timer's pass (`moxi-rounds-notices`), a new guarded step
  `usage pass` after the lander look, while `notices.tell_stalls` is true (the default).
  No step after the landing is needed where the notice timer is installed, so no switch
  is recorded. With `tell_stalls` false the pass reads no round, as that key's doc says,
  and the one pass waits.
- Tests, `tests/test_build_usage_pass.py`: the builds landed in the last 90 days closed
  with no guess, the older, dropped and open ones left; the mark ends it; a pass failed
  part way taken up again without a second close; a build landed before runs were
  labelled closed with its queue jobs' runs, a command job making nothing incomplete; one
  older than the queue keeps saved incomplete; nothing without usage; the notice timer's
  pass runs it.
- Run: with test_notice_timer, test_self_start, test_stall_scan, test_small_fixes and
  test_drive_failed: 281 passed. ruff and names: clean.

## S4: the line in `moxi rounds show`; README and CHANGELOG

Commit 4fa94b447. It also carries three fixes the whole suite found in S2 and S3's code: the close reads the launcher's jobs through `queue_read.stage_jobs_of` (the queue's one reader, pinned by `test_queue_read`), the pass writes its mark through `moxi.files.atomic_write` (contract check 8), and `tests/test_unfenced.py`'s ALLOWED names `build_usage.keep_days`' read of the launcher's config; `tests/test_show.py`'s last-line test reads past the new line.

- `build_usage.show_lines(name, history)`: one line per open build, `usual usage B<n>: `
  then the words of 7.1 from the guess saved for it: per account the repo's builds ran
  on (usage's `usual_ranges(...).accounts`, with the guess's range put in), "usually X to
  Y of the 100 points of <account>'s week, if it all ran there", a value under 0.1 as
  "under 0.1", "<account>: rate not steady yet", then "cloud checks not counted"; "usual
  usage not known yet" for a guess on too few builds; "no guess was saved". Reading the
  lines also makes again any close of the round's builds landed in the last 90 days that
  has no result.
- Only to a person: `is_person` is true only with neither usage's `CLI_ENV` stamp (any
  value, empty included) nor the launcher's request id (`acts.launch_id`). The cli's
  `show` writes the lines after `as_text` and never with `--json`; `showing.data`, the
  read API, the connector, briefs, commission blocks, start texts and queue messages are
  untouched, so the figure reaches none of them.
- README: a section "A build's usage"; CHANGELOG: one bullet under Unreleased; `show`'s
  help names the line.
- Tests, `tests/test_build_usage_show.py`: the words with figures, under 0.1 and a rate
  not steady; not known yet and no guess; a person is only a reader with no stamp (no
  stamp, `all`, `off`, empty); the launcher's request id is no person; the lines from
  usage's fenced store and none for a launched agent; `moxi rounds show` prints the line
  to a person and not in `--json`; prints none to a launched agent; without usage prints
  nothing and fails nothing.
- Run: test_build_usage_show and test_build_usage: 24 passed. ruff and names: clean.

## Decisions the design left open

1. **The part of a claim and of an old job** (light; forecloses nothing): a claim in the
   flow's builder role is labelled `<builder role>/build`, which is `builder/build` in
   every shipped flow; another role takes its first step in the flow; a brief-line job
   whose run no log record names is `other`. A flow whose builder role is not `builder`
   labels building runs `<role>/build`, outside the lead's two names.
2. **Incomplete for a queue that can't be seen** (light): no launcher, a launcher older
   than interface 19, and a commission older than `queue.keep_days` each add one
   `missing_runs`; a read that raises makes no close, to be made again later. Leans to
   "incomplete", never to a short complete build.
3. **Cloud checks sent** (light): a `check.sent` whose outcome is `started` or `unclear`
   counts; `refused` does not.
4. **A launched agent** (medium; forecloses nothing): any value of usage's `CLI_ENV`,
   or the launcher's request id, makes the reader a launched agent; rounds keeps no rule
   of its own beyond reading the two stamps.
5. **What starts the one pass** (medium): the notice timer's pass, only while
   `notices.tell_stalls` is true, so that a pass with stalls off still reads no round.
   With it false the pass waits; no new setting.
6. **The retry of a failed close** happens at the stage's next commission, at the next
   landing the lander records for that stage, in the one pass until its mark is written,
   and whenever a person's `moxi rounds show` reads the round (builds landed in the last
   90 days). A launched agent's `show` makes no retry.
7. **`moxi rounds show` writes to usage**: its help keeps "Nothing is recorded" for the
   round; the only write is usage's close made again (light).

## Whole suite and checks

- The whole rounds suite, after S4's code and before its fixes: 72 failed, 12,875 passed,
  7 skipped in 1,690 s: the 68 red at the base (`test_rule.py`) and 4 new
  (`test_contract`, `test_queue_read`, `test_show`, `test_unfenced`), each fixed in S4's
  commit and run green again with every new test file: 184 passed. The whole suite was
  not run a second time after those fixes (context mark).
- `moxi-dev check --static`: exit 0 (tags, refs, names, ruff, release, pronouns, machine,
  times, reads, starts pass). `moxi-dev check --only lint packages/rounds`: pass (tests
  may not import the launcher: the one test that did was rewritten). `--only names`: pass.
- Browser tests: none run; the stage changes no page file. Timed tests: none added.

## Deploy step for the lead

None needed beyond installing rounds with its new `usage` extra beside usage 0.2.3 or
later. The one pass runs on the notice timer's next pass where `moxi-rounds-notices` is
installed and `notices.tell_stalls` is on (the default); no switch is recorded.

## The cloud session

- The notes copy: /home/user/moxi-notes, 757M, 36,492 files; its clone time can't be told
  here. Read: notes/designs/build-usual-usage/cloud-prompt-b3.md, brief-b3-build-1.md,
  base-b3-1.md (its commission and data block; the rest repeats design.md), note-b3.md,
  note-b3-lead.md, slices-b3.txt, lead-notes.md, design.md. Sent to and not there: none
  needed (the earlier stages' build reports b1/b2/b5-build.md are there and were not read;
  the code on the base was read instead).
- Not possible here: the rounds commands (claim, next, check, merge-target, finish,
  switch: no round store; no switch to record); the test machines mini-2 and mac-1 and
  `moxi remote run`; the commit step's `moxi repo rules` Commit-Check line; the commit and
  module-shaping skills (CONTRIBUTING.md read instead: names, keep-sorted lists, CHANGELOG
  rules, no raised floor).
- Installed or worked around: uv's native-tls, the `checker` user, uv and the CA bundle
  copied, tini from apt (about 2 minutes together); the base commit fetched by its id
  after the ref was gone (under a minute); Playwright's Chromium 1243 linked under the
  revision 1248 it asks for (not used in the end).
- Times (UTC): first command 07:49:44; last push about 09:22. Test and check runs: about
  75 of the 93 minutes ran a suite or a check (the base suite 27 min, the whole suite
  28 min, the rest short runs and three static checks of about 3 min).
- Tokens, taken 09:21 UTC from /root/.claude/projects/-home-user/<session>.jsonl, each
  message id once: input 282, cache read 30,024,104, cache creation 269,457, output
  96,203, requests 149.

## Hand-in

state: done
left: the whole rounds suite once more after S4's fixes (`uv run --locked python -m pytest packages/rounds -n 2`), run here only in part
owed: Windows: `uv run --locked python -m pytest packages/rounds/tests/test_build_usage.py packages/rounds/tests/test_build_usage_close.py packages/rounds/tests/test_build_usage_lander.py packages/rounds/tests/test_build_usage_pass.py packages/rounds/tests/test_build_usage_show.py packages/rounds/tests/test_show.py packages/rounds/tests/test_unfenced.py packages/rounds/tests/test_module.py -n 2`
owed: macOS: the same command
owed: the rounds browser suite in Chromium, Firefox and WebKit (`uv run --locked python -m pytest packages/rounds -m browser -n 2`), not run here; no page file changed

All four slices are built and pushed: S1 a99e3209f, S2 609722cb7, S3 8ab72645f, S4
4fa94b447. The usage line is printed only by `moxi rounds show` in text, to a reader with
no launch stamp. Nothing is left uncommitted. The lead queues the check and the finish.
