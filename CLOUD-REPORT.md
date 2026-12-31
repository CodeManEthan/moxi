# b5-build: the pull queues a cloud build's command

Build of stage B5 of moxi/starter-cloud-first, run in a cloud session, on
`claude/cloud-build-scf-b5` from base `4db7792e7dbda5ace32c9393eccf83f7b7f78dd2`.
The launcher alone; nothing of rounds changed.

## S1: the pull queues a build placed in the cloud as its command

Commit `41182208b` (launcher: the pull queues a build placed in the cloud as its command).

What it built, in `packages/launcher/src/moxi_launcher/round_pull.py`:
- `CLOUD`, the `place` of a build row placed in the cloud. A row with `command` and
  `place == "cloud"` is a command row even though it has a brief (`_is_cloud_build`,
  `_is_command`). Before, the brief made the pull take it for an agent's row.
- `step_key` of such a row is `(round, stage, step, brief_sha256, "cloud")`: the placing
  is the fifth part, as the tip is for a landing. A placing that goes back here gives the
  four-part key, so `_remove` takes the waiting command out (or a re-queued one, since
  another row of the step is then listed) and the agent's job is added; going to the
  cloud again does the reverse. `_taking` still stops any add while a job of the step
  launches, runs or goes on, so a running build job is left alone.
- `_unread`: a cloud build row with an empty command adds nothing and removes no job of
  its step; a landing row still needs both its tip and its command.
- The job is added through the same `queue.Asked(command=True, ...)` branch as a landing:
  argv the row's command, run in the step's folder (the build's worktree), carrying the
  round step (`found_step`) and the key, notify name the round's lead. The brief is not
  given to the job (a command job takes none).
- Rows with no `place` (a build placed here, or an older rounds) are agents' jobs as
  before. Landing rows work exactly as before: their tests pass unchanged.

Tests added to `packages/launcher/tests/test_round_step.py`:
- `test_a_build_placed_in_the_cloud_is_one_command_job_with_its_step_and_no_agent_job`
- `test_a_build_placed_here_or_by_an_older_rounds_is_an_agents_job_as_today`
- `test_a_mark_taken_off_takes_the_waiting_command_out`
- `test_a_placing_that_goes_back_takes_the_waiting_job_out_for_the_other`
- `test_a_cloud_build_that_runs_is_left_alone_when_its_placing_goes_back`
- `test_a_cloud_row_with_an_empty_command_adds_and_removes_nothing`
- `test_a_waiting_cloud_build_leaves_the_command_count_for_the_next_job` (with
  `commands_max` 1 and `run_waits_max` 1 the pulled job's run fills the count; after
  `counting.leave_count` from its run's process the count holds 0 and is no longer full)

Runs (Linux cloud sandbox, 4 cores, Python 3.12, `-n 2`):
- `tests/test_round_step.py`: 53 passed, five runs (7.49, 4.86, 33.70, 5.28, 5.29 s).
- `moxi-dev check --only names` / `--only refs` on launcher: exit 0; ruff on the touched
  files: all checks passed.

What the next slice must know: the end of the pulled command job goes through the paths
that already exist for any command job carrying a round step (`settle`, `requeue`,
`round_drive`, `queued_check`); the shut-cloud notice is the only gap.

## S2: the ends through the driver, and the shut cloud told

Commit `efb2c6cff` (launcher: a cloud build's notify name hears that its cloud was shut).

What it built:
- `round_pull.cloud_shut(job, lines)`: for a command job carrying a `build` step, the
  lines of the run log's tail that hold the word `--cloud-open` (`CLOUD_OPEN`), as
  printed; nothing for any other job. That is the line rounds' `cloud_build._shut`
  prints: the reason and `moxi rounds place PROJECT --cloud-open --record PTR`. The
  launcher selects the line and does not word it again.
- `tick.settle`: at a `done` or `failed` end (not a re-queue), where `cloud_shut` finds
  lines, a notice of its own, `queue: CHAIN: JOB: <the printed line>`, to the job's
  notify name, class `lead` with `KEEPS_CLASS`, once per run
  (`cloud-shut:SEQ:REQUEST_ID`). It is held with the end's notices until the drive and
  released keeping its class, so it is told even where rounds' `next_line` needs nobody
  for the `done` end (which then tells nobody of the end itself).
- `tick._log_tail`, the one read of a run log's tail, now shared by
  `background_stopped` and the shut notice.
- The module docstring of `round_pull` says how the ends of a build job go.
- README (the pull, and a paragraph after the drive) and CHANGELOG entry.

Tests added to `packages/launcher/tests/test_round_drive.py` (the command is a stand-in:
the pick's `_start_command` is replaced, the run's launch row is made by the test and its
end written with `end_row`; nothing is started or sent):
- `test_a_cloud_builds_end_0_is_handed_in_through_the_driver_and_queues_the_check`
- `test_a_cloud_builds_end_75_is_queued_again_telling_nobody`
- `test_a_cloud_builds_end_1_is_a_failed_build_driven_and_told_once`
- `test_a_cloud_shut_by_the_build_is_told_to_the_notify_name_as_printed[0]` and `[1]`:
  with `next_line` needing nobody, a `done` end tells the lead the shut line alone, in
  exactly the words printed; a failed end tells it beside the failure
- `test_only_a_command_carrying_a_build_step_is_read_for_a_shut_cloud`

Runs (same sandbox, `-n 2`):
- `tests/test_round_drive.py`: 47 passed; its six new tests five times (1.90 to 2.49 s).
- `test_round_step.py test_round_drive.py test_queued_check.py test_requeue.py
  test_command_queue.py test_notice_needs.py test_keep_sorted.py`: 374 passed, 6 skipped
  in 53.40 s.
- `moxi-dev check --only` names, refs, pronouns, machine, times, starts on launcher:
  exit 0 each; ruff on the touched files: all checks passed.

## Whole runs at the tip (`efb2c6cff`)

- The launcher's plain suite, whole, `-n 2`: 15,687 passed, 14 skipped, 1 warning in
  1,304 s. Nothing red. (The baseline at `4db7792e7d` ran to 84% with no failure before I
  stopped it to keep to one pytest run at a time.)
- The launcher's browser tests in Chromium, `-m browser -n 2`, in four parts by file
  (sorted file list cut in four): 185 passed (919 s), 171 passed (746 s), 141 passed
  (764 s), 110 passed (422 s); 607 in all, none red. No page changed, so no render test
  was added.
- `moxi-dev check --only lint packages/launcher`: exit 0 (sync pass, lint pass).
- `moxi-dev check --static` (local `main` pointed at the base, so the change is counted
  from it): every step passes but `tags`, which fails on `CLOUD-REPORT.md` alone (a stage
  name in this report); nothing in code, tests or docs.

## Decisions the design left open

1. **The fifth part of a cloud build's key is the word `cloud`**, not the command's words
   or a tip. The placing is what decides between the agent's job and the command's.
   Light; forecloses nothing (a new command at the same placing would need a new key).
2. **The digest of a cloud build's brief is still checked** (`brief-changed`), though the
   job does not carry the brief: the brief is the cloud session's, and the key holds its
   digest. Light.
3. **A cloud command re-queued at 75 whose mark is taken off stays**, by the rule that
   exists for any pulled job that has run: it goes only when another row of its step is
   listed (a placing that goes back is such a row, so there it goes). The note says only
   a job that still waits is taken out; a re-queued one waits after a run, and I kept the
   existing rule rather than make a cloud-only exception. Medium; forecloses nothing. If
   the lead wants it gone, `_remove` can treat a `CLOUD` key's re-queued job as unrun.
4. **The shut cloud is read from the run log's tail, by the word `--cloud-open`**, the
   flag of the command rounds prints, and told as printed. Reading rounds' record of it
   would need a new read in rounds' API, which this stage does not change. Medium: the
   launcher depends on the printed form of that one line (a line that names the flag); a
   later rounds read can replace it.
5. **The shut is told in a notice of its own, class lead, keeping its class**, not added
   to the end's notice: a `done` end rounds needs nobody for is told to nobody, which is
   the case the lead named. Light.
6. **It is told at a `done` and at a `failed` end, not at a re-queue**, so 75 still tells
   nobody. Light.
7. **No module-shaping skill here.** Following CONTRIBUTING.md: the public surface added
   is `round_pull.CLOUD`, `round_pull.CLOUD_OPEN` and `round_pull.cloud_shut`, in its
   sorted `__all__`; nothing moved to the core, no version or floor changed, no switch,
   no setting.
8. **S1's commit message** has its subject and first paragraph run together (the blank
   line after the subject was lost). It was pushed before I saw it, and pushed commits
   are not amended.

No switch is added and no deploy step is needed.

## The cloud session

- The notes copy: `/home/user/moxi-notes`, beside the checkout; 835M, 39,677 files. Its
  clone time can't be told from here (it was there at the first command). Read:
  `notes/designs/starter-cloud-first/cloud-prompt-b5.md`, `brief-b5-build-1.md`,
  `base-b5-1.md`, `note-b5.md`, `slices-b5.txt`, `design.md` (sections 2, 7, 8, 13 for
  B5 and its data block), `lead-notes.md` ("B4 handed in", "B4 landed"), `b4-build.md`
  (decision 11, the Hand-in and the fix pass). No file I was sent to was missing; the
  brief's own paths on the lead's computer (worktree, scratch, round folder) are not
  here, as the prompt says.
- Not done here that a builder on the lead's computer does, each a line:
  - the rounds commands (claim, next, check, merge-target, finish, switch): no round store;
  - Windows (mini-2) and macOS (mac-1) runs: no such machines;
  - Firefox and WebKit runs of the browser tests, and a render set;
  - the commit step's `moxi repo rules` and its Commit-Check trailer: commits carry no
    trailers and end with `[skip ci]`;
  - the module-shaping and commit skills: CONTRIBUTING.md instead.
- Installed or worked around: uv's `native-tls` in `/etc/uv/uv.toml`, the `checker` user,
  uv and the CA bundle copied, tini from apt (together under a minute); Chromium 1243
  linked as the 1248 Playwright asks for (a minute); local `main` pointed at the base for
  `--static` (none); the first browser part stopped and split in four once it showed it
  would pass 25 minutes (about 8 minutes lost).
- Times (UTC): first command 13:31:59; last push at the report commit, about 15:33.
  Test and check runs took about 110 of the about 121 minutes: the baseline 19, the whole
  suite 22, the browser parts 48 (and 8 stopped), static and lint 8, focused runs 5.
- Tokens, summed once per message id over this session's transcript at 15:31:55 UTC:
  input 249, cache read 20,003,234, cache creation 185,812, output 51,458; 131 requests.
- Logs of the runs were under /home/checker in this container and are lost with it.

## Hand-in

state: done
left: none
owed: Windows run of the touched tests on mini-2, `uv run --locked python -m pytest packages/launcher/tests/test_round_step.py packages/launcher/tests/test_round_drive.py -n 2`
owed: macOS run of the same command on mac-1
owed: the launcher's browser tests in Firefox, `uv run --locked python -m pytest packages/launcher -m browser --ui-browser firefox -n 2`, and in WebKit where CI runs it, `--ui-browser webkit` (Chromium ran here, 607 passed)
owed: the scoped check at the tip, `moxi rounds check moxi/starter-cloud-first B5 --wait`, sent by the lead or the queue

Both slices are built and pushed, S1 in `41182208b` and S2 in `efb2c6cff`. The
launcher's whole plain suite and its Chromium browser tests pass at the tip. Nothing of
rounds changed. The builder's commission says the builder finishes; per the brief I hand
in instead, and the lead queues the finish.
