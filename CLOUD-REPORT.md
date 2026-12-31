# B1 build: small fixes of rounds, on claude/cloud-build-fxr6-b1

Built in a cloud session from base 7db9cc81fb4c4a738dd86a747368b1ac381826fb, the brief's
base. This file stands in for the round folder's b1-build.md.

The cloud prompt says "the 8 small fixes of small-fixes.md". The brief's lead note says
seven: one of the eight, cloud-send-refusal-tests-stand-still-on-windows, is already on
main (7dbd6146e6, which is in the base), and nothing is to be built for it. I followed the
brief and built nothing for it.

## Slice 1 (B1): the seven fixes of the lead's note

Six made, one left out. Each made fix is one commit, pushed as soon as its tests were
green.

| fix | result | commit |
| --- | --- | --- |
| rounds-last-acted-on-state-word-stands-at-two-heights | made | 3695bb52a |
| lander-asks-for-a-red-batchs-own-jobs-and-keeps-the-answer-with-it | left out | none |
| rounds-group-commission-holds-the-projects-lock | made | 50b14b9bb |
| cloud-send-refusal-tests-stand-still-on-windows | already on main (7dbd6146e6), not built | none |
| lander-never-counts-a-gating-job-it-cancelled-as-green | made | 3bb933c2c |
| rounds-doctor-says-when-ci-status-gives-no-attempt | made, in doctor.py rather than checks.py | c3399c52b |
| check-choice-silent-lane-test-red-under-load | made | 99635a635 |
| rounds-listeners-docstring-says-start-row-is-listed-only | made | 039fc0606 |

**Order.** I took the fixes in small-fixes.md's order with one exception: the lander's
per-job asks fix (the second) went last. It is by far the largest. Done first, a context
squeeze in the middle of it could have cost the five small fixes after it. It ended left
out (below), so the order changed no code.

**CHANGELOG.** Every fix that changes behaviour adds a bullet at the top of
packages/rounds/CHANGELOG.md's `## Unreleased`, as CONTRIBUTING.md asks. That file is not
named by any of the fixes. The two fixes that change only a test, and the docstring fix,
add none.

### 1. rounds-last-acted-on-state-word-stands-at-two-heights: made (3695bb52a)

- **Cause.** The card's `.bottom` row (the small rail, then the `.on` word) had
  `flex-wrap: wrap`. A long word such as "build waits" or "check failed" did not fit
  beside the rail at 1280 to 1920 px, so it wrapped to a line under the dots, while
  "landed" stayed beside them.
- **Fix.** In packages/rounds/web/src/page.ts the row no longer wraps. The rail is
  `flex: none`, and the word takes `min-width: 0`, so a long word wraps beside the dots
  (it already had `overflow-wrap: anywhere`). This is the brief's first choice, "keep the
  word on the dots' line". The change is three CSS lines. `npm run build` remade
  `src/moxi_rounds/web/page.js` and `build-stamp.txt`.
- **Test.** `test_a_strip_cards_state_word_stands_on_its_dots_line` in
  tests/test_browser_page.py, at 1280, 1600 and 1920 px. Each card's word must start right
  of its rail and on the rail's line. At the base it is red: 'sent back' and 'check failed'
  stood under their dots. With the fix it is green.
  - The page_kit seed has no 'build waits' card. The words it does have wrap the same way.
  - Only the default theme is run. The theme changes colour, not layout.
- **Render test.** The fix changes a page's files. A render test of the rounds page with
  data already exists (`ui_render` in tests/test_browser_page.py), so none was added. No render set was made here (see Hand-in).
- **Runs.** The strip tests: 16 passed. `npm run check`: types and built files match.

### 2. lander-asks-for-a-red-batchs-own-jobs-and-keeps-the-answer-with-it: left out

I read both earlier builders' findings (fixes-rounds-3 b1-build.md section 8,
fixes-rounds-4 b1-build.md section 3) and the code they point to. The lead's terms now
settle the two questions they left open. But building the terms needs more than the
fix's two files, and more than this session could carry whole:

- **Term 1c needs a read outside the fix's files.** It says that when the last finished
  result is from an earlier attempt, "its failures come from that attempt's own log".
  rounds reads a run's jobs only at its latest attempt: `ci.JOBS` is
  `repos/{slug}/actions/runs/{run}/jobs?filter=latest`, and `queue_ci.latest_jobs`,
  `red_jobs` and `failures` all go through it. Reading an earlier attempt's jobs and log
  needs a new read in ci.py or queue_ci.py, neither of which the fix names. The lead's
  note says such a fix is left out.
- **The rest is new structure in batching.py**, with no text beyond the terms:
  - a per-job ask record at M, counted across batches and halves (1b);
  - a result recorded on the batch, and `comparison`'s second source with "not compared"
    readings (1a);
  - `holds` / `read_hold_head` no longer recording a run at M with cancelled jobs as
    main's (1f);
  - `head_state` holding back the whole rerun while `running_batches()` is non-empty, and
    reading such a head as owed and not asked rather than going (2, 2a, 2c);
  - giving up an older owed head once a newer one is pushed, but not an M a running red
    batch needs (2b);
  - bounding refused asks in `rerun_cancelled_jobs`: today a refused ask, code not 0, is
    asked again at every pass.

  That is `head_state`, `target_failures`, `red`, `record_comparison`, `holds`,
  `read_hold_head`, `no_run`, `push_head`, `needed`, `rerun_cancelled_jobs` and
  `rerun_untried_jobs`, plus six or more lander-pass tests. Half of it would be a half-made
  fix, which the note forbids.
- **A case the terms don't settle.** 1c and 1a together: a job asked for at M whose only
  finished result is an earlier attempt's, where that log *can* be read. Its failures
  then come from a log rounds can't read today. Should it read "not compared" until such
  a read exists, or does the fix wait for that read? That is a question for the lead, not
  a guess.
- **Back to wait, before the finish:**
  `moxi rounds fix back moxi lander-asks-for-a-red-batchs-own-jobs-and-keeps-the-answer-with-it --reason "its term 1c reads an earlier attempt's job log, which rounds can't read (ci.JOBS is filter=latest): a new read in ci.py/queue_ci.py, files the fix doesn't name; the rest is new per-job ask records and a batch-owned result across batching.py, too big to make whole beside the other fixes in one session"`

### 3. rounds-group-commission-holds-the-projects-lock: made (50b14b9bb)

- **Fix.** In `commissioning.commission`, a commission of a group's round passes
  `with_project=self_start or a_groups` to `write.record`, so it holds the project's lock
  as a self-start does.
  - `a_groups` (`_is_a_groups`) is read from the round's `round.opened` before the locks
    are taken. A round's opening never changes, so reading it first is safe.
  - A round that is no group's keeps today's locks.
- **New gate.** `has_a_fix_left` (`_no_fix_left`) runs under both locks. It reads the
  project's list from `view.project_events` with `small_fixes.fold`/`outcome`, which are
  public, so small_fixes.py is untouched. It refuses the commission of a dropped group's
  stage once every fix it held then is in another group ("nothing to build", fix:
  `moxi rounds drop ... --by lead --record PTR`).
- **Why the gate was needed.** At the base, nothing refused such a commission: the
  existing `_emptied` check covers only a group never commissioned. This is the fix's
  stated test "a commission left with no fix is refused". No new field and no new event.
- **Tests,** in tests/test_small_fixes.py. A test hook stands for a second process: under
  it, a write that needs a lock this process holds raises before it writes, as the other
  process would wait there (`holding_back`, with `files.lock_held`).
  - `test_a_claim_between_a_groups_commission_read_and_its_line_takes_none_of_its_fixes`:
    the claim, placed inside the commission's act, waits; then it takes nothing, and
    FIRST alone holds all three fixes.
  - `test_a_groups_commission_between_a_claims_read_and_its_line_is_refused_with_no_fix`:
    the commission, placed inside the claim's locked read, waits; the claim takes all
    three fixes for SECOND; the commission then is refused with "nothing to build", and
    FIRST has one `build.commissioned` only.
  - Both are red at the base (the other side went through in the gap) and green with the
    fix. Neither waits on time.
- **Runs.** test_small_fixes.py 150 passed. test_commission, test_self_start,
  test_commission_kind and test_locks: 241 passed.

### 4. cloud-send-refusal-tests-stand-still-on-windows: not built

It is on main as 7dbd6146e6, which is in the base (checked with `git merge-base
--is-ancestor`), as the lead's note says.

### 5. lander-never-counts-a-gating-job-it-cancelled-as-green: made (3bb933c2c)

- **Cause.** `_Pass.guard_read_cancel` left every cancelled gating job of a run the lander
  had cancelled out of the read (`queue_ci.without_cancelled`). A run whose only
  unfinished gating job the lander had cancelled therefore read green.
  - That is the Dec 30 case: a repeat by hand hit by the lander's older cancel. With no
    attempt printed, `_rerun_by_hand` can't tell the repeat, so the cancel stays the
    lander's own.
  - The guard is meant to keep a red read red beside the lander's cancel of ungated work.
    A red job still wins over a cancelled one there.
- **Fix.** In batching.py only: when `without_cancelled` gives green, the read is
  returned as it was, cancelled, a "no verdict".
  - The batch then takes its cancelled-job path: it reruns, waits, or goes red once the
    bound is spent. It never lands on that read.
  - A red reading beside the cancel is kept.
  - This covers target reads too, since every guarded read goes through it.
  - Before this change the guard was the only place where a cancelled gating job turned
    green.
- **Tests,** in tests/test_queue_batch.py:
  - `test_the_own_cancel_guard_is_per_run_and_covers_every_recorded_cancel` asserted the
    bug (own-only read: green). It now asserts cancelled, plus a new case: beside a red
    job, red.
  - New `test_a_gating_job_the_lander_cancelled_never_lands_its_batch[None|3]`: the
    lander's own done cancel of run 101, then the gating job `browser` reads cancelled,
    with no attempt and with attempt 3 on both sides. The batch doesn't land, its run is
    rerun once, and its last read is cancelled.
  - All three are red at the base and green with the fix.
- **Runs.** test_queue_batch.py 174 passed. Every other test_queue_*.py plus
  test_lander.py and test_landed.py: 868 passed.

### 6. rounds-doctor-says-when-ci-status-gives-no-attempt: made (c3399c52b), in doctor.py

- **Where the rows are made.** The fix names packages/rounds/src/moxi_rounds/checks.py,
  marked as a guess. No such file exists. rounds' doctor rows are made in
  packages/rounds/src/moxi_rounds/doctor.py: `rows()`, and the `ci <repo>` rows in
  `_ci`. The change is there.
- **Fix.** After the PATH and login checks, the `ci <repo>` row is `warn` when the repo's
  `ci.status` command names its fields with `--json FIELDS` or `--json=FIELDS` and
  `attempt` is not among them.
  - The detail names the command and the word to add ("add attempt to its --json
    fields"), with fix words to match.
  - The built-in `ci.STATUS` prints `attempt`, so it reads ok.
- **Decision.** A status command that names no `--json` fields (a script of the project's
  own) is not named. The doctor can't know its output without running it at a commit,
  and it runs no CI read. See Decisions.
- **Docs.** The module docstring's ci bullet and the README's doctor table row for
  `ci <repo>` say so too. That is a one-clause change in packages/rounds/README.md, a file
  the fix doesn't name: the README documents the row, and CONTRIBUTING asks that docs
  follow the code. It is kept small because another branch changes that README.
- **Tests,** in tests/test_ci.py:
  - `test_the_doctor_names_a_ci_status_that_prints_no_attempt_with_the_word_to_add`, for
    both `--json` spellings: red at the base, green with the fix.
  - `test_the_doctor_reads_a_ci_status_that_prints_an_attempt_or_names_no_fields_as_ok`:
    the built-in command, a `--json` list holding attempt, and a script.
- **Runs.** test_ci, test_doctor and test_check_by_ci: 399 passed.

### 7. check-choice-silent-lane-test-red-under-load: made (99635a635)

- **Cause, from the code.** The test set `sending.ANSWER_WAIT_S` so the lane's answer was
  due about 1 s after its try (`_Polling.ask`: `answer_by = now + connect_timeout_s +
  ANSWER_WAIT_S`), and wanted more than one poll in that second. On a loaded machine only
  one came.
- **Fix, test only.** The answer is given the default 60 s. At the second poll, `seen`
  moves sending's monotonic clock past the answer's time, through a `time` shim on
  `sending` (`_Ahead`). The lane then gives up after exactly two polls, whatever the load.
  It waits on the poll, not on the clock: no sleep, no loosened assertion.
- **Runs.**
  - Five runs alone at -n 2: green, 2.5 to 12.5 s.
  - Three more beside six busy-loop processes on this 4-core machine: green.
  - test_check_choice.py whole: 39 passed.

### 8. rounds-listeners-docstring-says-start-row-is-listed-only: made (039fc0606)

The module docstring of listeners.py now says the `start` row carries no `listed_only`,
so turns asks it at every start. With `rounds` on `start.order` it answers in the list's
place; otherwise, as with the shipped list, it answers after the list's entries. It gives
nothing for a session that is neither a lead's nor the queue tender's. This agrees with
moxi_turns/listeners.py's own docstring. test_listener and test_start_lines: 73 passed.

### Changed test files (for the lead's Windows and macOS runs)

- packages/rounds/tests/test_browser_page.py (browser)
- packages/rounds/tests/test_small_fixes.py
- packages/rounds/tests/test_queue_batch.py
- packages/rounds/tests/test_ci.py
- packages/rounds/tests/test_check_choice.py

### Tests and checks for the slice

Every run was here: Linux, Python 3.12, 4 cores, as a non-root user under tini, with
`timeout -s INT -k 30`, at -n 2, one pytest run at a time.

- **Each fix's own tests:** green with the fix and red at the base, as given in each
  section.
- **rounds' whole suite, without browser tests,** in two capped runs at the tip
  039fc0606:
  - first half: 7126 passed, 1 skipped (18 min 40 s);
  - second half: 68 failed, 6342 passed, 6 skipped, 1 error (18 min).
- **The 68 failures** are all in tests/test_rule.py. `moxi rounds` refuses the
  question-id argument ("unrecognized arguments: Q1"). The same 68 fail at the base
  7db9cc81f, run alone (68 failed, 112 passed). None of this build's commits touch the
  CLI or rule.py, so they predate this build. Their cause is not looked into here.
- **The 1 error** is test_rule_widens.py::test_a_pick_by_its_key_alone_is_not_checked. In
  the full run its fixture's `moxi projects set` exited 3. It passes alone at the tip,
  with test_rule.py beside it. I read it as load in the full run, not a fault of this
  build; it is not mended.
- **Browser tests of rounds in Chromium** (`-m browser`, one file per run):
  252 passed, none failed, run at the tip
  039fc0606:
  - test_browser_acts 12;
  - test_browser_answers 12;
  - test_browser_home_feed 5;
  - test_browser_home_pins 5;
  - test_browser_home_questions 13;
  - test_browser_page 150 (7 min 21 s);
  - test_browser_round 22;
  - test_browser_rounds 33.
- **`moxi-dev check --only names packages/rounds`:** pass, before each commit (for fix 5
  it ran just after its commit and passed at that tree).
- **ruff:** pass on every touched file.
- **`npm run check`:** types and built files match (fix 1).
- **`moxi-dev check --static`:** refs, names, ruff, release, pronouns, machine, times,
  reads and starts pass. tags fails on one hit only: `CLOUD-REPORT.md:11: tag '(B1)'`,
  this report, which was untracked then and is committed last. The code and tests carry
  no tag. The lead removes or ignores this file before landing (see Hand-in).
- **`moxi-dev check --only lint packages/rounds`:** sync pass, lint pass (import rules
  and deptry).
- **Timed tests.** The silent-lane test (fix 7), the one test here that waits on a
  process and a socket, ran five times at -n 2: green. The two lock tests (fix 3) wait on
  nothing.

### What the next slice must know

There is no next slice. A builder of fix 2 starts from the findings in its section: the
earlier-attempt read is the first piece it needs.

## Decisions the design left open

- **The doctor and a status command with no `--json` fields** (fix 6). It is not named.
  - Weight: small.
  - Forecloses nothing: a later change can run the command, or read the lander's recorded
    reads, to judge such a command.
- **A commission of a dropped group whose fixes all went to another group is refused**
  (fix 3). The refusal reads the list under the project's lock.
  - Weight: small. The fix's text asks for it in its tests.
  - Forecloses nothing: a group that holds one fix still commissions.
- **A lander-cancelled gating job reads "no verdict" as the read's cancelled word** (fix
  5), not as a new word. The batch takes the cancelled path the lander already has
  (rerun, bounded, then red).
  - Weight: medium. It decides what such a batch does next.
  - Forecloses nothing: fix 2's per-job reading at M can build on it.
- **Fix 2 left out** (above), with one open question for the lead: what an earlier
  attempt's failures read as before rounds can read them.

## Deploy steps for the lead

None: no config, preset or migration.

## The cloud session

### The notes copy

- **Where it was:** /home/user/moxi-notes, beside the moxi checkout.
- **Size:** 812 MB (`du -sh`), 38,927 files outside .git.
- **Clone time:** the clone was there before the first command, so its time can't be
  told here.
- **Files of it I read:**
  - notes/designs/fixes-rounds-6/cloud-prompt-b1.md, whole;
  - brief-b1-build-1.md, whole;
  - base-b1-1.md, whole;
  - small-fixes.md, whole;
  - lead-notes.md, note-b1.md, round-note.md and slices-b1.txt, all of the same folder;
  - queue-fxr6-b1-vb1.md, its first 40 lines, the commission it repeats;
  - notes/designs/fixes-rounds-3/b1-build.md, its headings and section 8;
  - notes/designs/fixes-rounds-4/b1-build.md, its headings and section 3.
- **Files named but not read:**
  - designs/fixes-rounds-4/recheck-b1-fxr4-b1-f1.md (fix 3's source);
  - designs/finished-rounds-told/live-b3-hosted.md (fix 8's sighting).

  Both are there; the fixes' own text was enough.
- **Files I was sent to that were not there:**
  - b1-build.md of this round's folder. The brief reads it for slices built before; there
    were none (`git log 7db9cc81f..HEAD` was empty), so I could go on.
  - The comms messages the fixes cite (4611686018427473939, 4611686018427473794,
    4611686018427474607, 4611686018427474721, 4611686018427475766). They are not files.
    Fix 2 quotes its two word for word, and the others weren't needed.
- **The fix count.** The cloud prompt says 8 small fixes; the brief's lead note says
  seven. I followed the brief.

### What this session could not do that a builder on the lead's computer does

- The rounds commands (claim, next, check, merge-target, finish, switch, and `fix back`
  for fix 2): there is no round store here.
- Test machines: no mini-2 (Windows), no mac-1 (macOS), no `moxi remote run`.
- The commit step: there are no `moxi repo rules` and no Commit-Check trailer. Commits
  are in the repo's own form, under this place's identity, each ending in [skip ci].
- Skills: none of the brief's skills are here. I read CONTRIBUTING.md instead. From it I
  took:
  - a CHANGELOG bullet for each behaviour change;
  - comments that say what the code does now;
  - bools passed by keyword;
  - units in names;
  - the docs changed with the code.

  No public surface was added, so the module-shaping skill wasn't needed.
- Firefox and WebKit runs, a render set, and a look at a render test's picture.

### What I installed or worked around

- uv's native TLS in /etc/uv/uv.toml, uv copied to /usr/local/bin, the CA bundle made
  readable, a `checker` user, and the checkout given to it: about 1 minute.
- tini from apt, in the background: about 1 minute.
- Playwright wants chromium revision 1248 and the preinstalled one is 1243. I linked
  /opt/pw-browsers/chromium-1243 (and the headless shell, ffmpeg) under
  /home/checker/.cache/ms-playwright as the 1248 names. Chromium ran with it: about
  1 minute.
- `npm ci` for the web build of fix 1: about 1 minute.
- A wrapper, /usr/local/bin/mxt, that runs each command as checker under tini with
  `timeout -s INT -k 30 N` and the env the cloud prompt gives.
- Long runs went into the background with logs under /home/checker, as the cloud prompt
  allows.

### Times (UTC)

- First command: 07:00:39.
- First push (fix 1): 07:09.
- Last code push: 07:37.
- Last push: this report's commit, just after 08:34.
- Test and check runs took about 75 of the session's 95 minutes. Most of it was the
  rounds suite's two halves (07:37 to 08:15), the browser files (08:17 to 08:32), and
  the static check (4 min, beside the second half).

### Tokens

Taken at 08:33 UTC from this session's transcript
(/root/.claude/projects/-home-user/<session>.jsonl, the newest), each assistant message
counted once by its id:

- input_tokens: 319
- cache_read_input_tokens: 29,906,044
- cache_creation_input_tokens: 231,152
- output_tokens: 73,223
- requests: 169


## Hand-in

state: done
left: lander-asks-for-a-red-batchs-own-jobs-and-keeps-the-answer-with-it, left out (reason under its section); before the finish: moxi rounds fix back moxi lander-asks-for-a-red-batchs-own-jobs-and-keeps-the-answer-with-it --reason "its term 1c reads an earlier attempt's job log, which rounds can't read (ci.JOBS is filter=latest), a new read in files the fix doesn't name; the rest is new per-job ask records and a batch-owned result across batching.py"
left: Windows run of the changed test files: uv run --locked python -m pytest packages/rounds/tests/test_small_fixes.py packages/rounds/tests/test_queue_batch.py packages/rounds/tests/test_ci.py packages/rounds/tests/test_check_choice.py -n 2
left: macOS run of the same: uv run --locked python -m pytest packages/rounds/tests/test_small_fixes.py packages/rounds/tests/test_queue_batch.py packages/rounds/tests/test_ci.py packages/rounds/tests/test_check_choice.py -n 2
left: Windows and macOS browser run of the changed browser test: uv run --locked python -m pytest packages/rounds/tests/test_browser_page.py -m browser -k "state_word or strip_card" -n 2
left: the silent-lane test five times on Windows and macOS: uv run --locked python -m pytest packages/rounds/tests/test_check_choice.py -k silent_lane_holds -n 2 (five runs)
owed:
- Firefox and WebKit runs of rounds' browser tests: uv run --locked python -m pytest packages/rounds/tests/test_browser_page.py -m browser --browser firefox --browser webkit -n 2
- the render set of the rounds page at the tip (fix 1 changes page.ts and the built page.js), with a look at its pictures at 1280 to 1920 in both themes
- moxi rounds check moxi/fixes-rounds-6 B1 --wait at the tip, by the lead or the queue
- this file, CLOUD-REPORT.md, left out of the landing: moxi-dev check --static's tags step refuses it (CLOUD-REPORT.md:11 tag '(B1)'); the code passes

The build is on claude/cloud-build-fxr6-b1. It has six fix commits from 3695bb52a to
039fc0606, then this report's commit. Each commit stands alone.

rounds' whole suite has 68 failures in tests/test_rule.py. They fail at the base as well,
and this build doesn't touch them.

Fix 2 needs a new read of an earlier attempt's jobs and log before its terms can be
built whole. There is one question for the lead in its section.

The builder does not finish: the lead queues the finish.
