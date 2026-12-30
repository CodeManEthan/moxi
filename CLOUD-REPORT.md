# B2 build: run labels in the launcher

Stage B2 of the usual-usage design, launcher package only. Branch
`claude/cloud-build-buu-b2`, from the build's base 4deba3e786c73e6bd26651a0b2cd5288feddd501.
Built in a cloud session, not on the lead's computer: see "The cloud session" below.
Every run below was on this cloud machine (Linux, 4 cores, Python 3.12), at `-n 2`.

Commits since the base, in order:

| commit | what |
|---|---|
| 9aeefa44d | cloud notes only (this file's first form) |
| 7c6989e0c | S1: the label at a run's start in both places |
| 17faf70e1 | S2: `queue add --counts-for BUILD` |
| 528ecbc86 | S3: run ids and the brief line in the read of a stage's jobs (interface 19) |
| c6bf55948 | S3's follow-up: a pinned row in `test_queue_store.py` that S3 missed, and the tag fix in two test files |
| 31d8932e2 | S4: a job removed while running ends its usage record; README and CHANGELOG |

## S1: the label at a run's start in both places (7c6989e0c)

**Built.**
- `round_step.run_label(job)` and `round_step.RunLabel(group, part)`. The group is
  `<round>:<stage>`. A round's name already holds its project (`moxi/build-usual-usage`),
  so the group reads `<project>/<round>:B<n>` as the design says. The label comes from:
  - the job's round step on a stage: part `<role>/<step>` (`builder/build`), or the step
    alone where the step has no role;
  - else rounds' fixed brief line (`brief_round`): part is the line's role (`build`,
    `check`, `fix`).

  A round's own step (stage None) has no label: it is no build's (design section 2).
  A job with neither has no label.
- `usage_client.LABEL_INTERFACE = 23` and `usage_client.offers_labels(api)`. This is true
  only where `api` is the installed usage and that usage loads at interface 23.
  `usage_client.begin(..., label=...)` passes `group=` and `part=` only then. An older
  usage, or none, gets the call exactly as before.
- `tick.py`: both places a usage record begins pass `label=round_step.run_label(job)`.
  These are the selected-account begin in the launch path and the observed-account
  begin in `_begin_observation`.

**Tests** (`packages/launcher/tests/test_run_labels.py`, new):
- `test_a_round_step_on_a_stage_labels_its_run_by_role_and_step`
- `test_the_round_step_wins_over_the_brief_line`
- `test_a_rounds_brief_line_labels_its_run_by_its_role`
- `test_a_rounds_own_step_and_a_job_with_no_tie_have_no_label`
- `test_usage_without_labels_begins_the_run_as_before`
- `test_only_usage_at_the_label_interface_is_given_labels`
- `test_a_job_with_no_tie_begins_with_no_label`
- `test_a_queue_run_has_its_group_and_part_in_usages_log_from_both_places`: selected and
  observed × round step and brief line, with S2 adding `--counts-for`. It runs against
  the installed usage's real store and reads the label back with
  `group_usage_points(GROUP).runs`.

**Runs.**
- `test_tick.py`, `test_forkbase.py`, `test_round_step.py`, `test_run_labels.py`:
  554 passed, 1 skipped, 73 s.
- ruff: pass. `moxi-dev check --only names packages/launcher`: pass.

**For the next slice.** `run_label` is the one place a label is formed; S2 adds its third
source there.

## S2: `queue add --counts-for BUILD` (17faf70e1)

**Built.**
- A settings flag of `queue add` and `queue replace` (`cli.setting_flags`), field
  `Asked.counts_for`, and settings key `round_step.COUNTS_FOR = "counts_for"`.
- `run_label` reads it last, with part `round_step.COUNTS_FOR_PART = "other"`. The design
  names `other` in section 2 for a run tied to the build with no role or step.
- It sets the label and nothing else: no place in the order, no tie (`levels_read.tie_of`
  does not read it), no round step.
- `queue._counts_for` checks a given value, or one kept by an `--again` copy or a replace,
  against the job as it now stands. Refusals:
  - `bad-value` (exit 2): the value is not `ROUND:STAGE` with no space and one colon;
  - `counts-for-tied`: beside a round step, or a brief with rounds' fixed line;
  - `command-takes-no-counts-for` (exit 2): on a command job (`COMMAND_TAKES_NO`).
- A replace keeps it (settings are copied) and an `--again` copy keeps it (it is not in
  `NOT_COPIED`). Either may give another value. A replace whose new brief carries rounds'
  line is refused while the job keeps the value.

**Tests** (`test_queue_counts_for.py`, new):
- `test_counts_for_names_the_build_of_its_runs_and_nothing_else`
- `test_a_counts_for_that_names_no_build_is_refused` (6 values)
- `test_counts_for_is_refused_beside_a_rounds_brief_line`
- `test_counts_for_is_refused_beside_a_round_step`
- `test_counts_for_is_refused_for_a_command_job`
- `test_a_replace_keeps_the_build_it_names`
- `test_a_replace_refuses_counts_for_on_a_tied_job`
- `test_an_again_copy_keeps_the_build_it_names`
- `test_queue_adds_help_names_counts_for`

Also:
- `test_queue_replace.py`: the pinned `SAMPLES` table gains `--counts-for`, and its
  each-flag test uses a brief with no rounds line for it.
- `test_run_labels.py`: the end-to-end test gains the `counts for` case (part `other`)
  from both places.

**Runs.**
- `test_queue_counts_for.py`, `test_run_labels.py`, `test_queue_replace.py`,
  `test_queue.py`, `test_command_queue.py`, `test_cli.py`: 470 passed, 6 skipped.
- ruff: pass. names: pass.

**For the next slice.** None of it touches the stage read.

## S3: the read of a stage's jobs (528ecbc86, c6bf55948)

**Built.**
- `queue_store.stage_jobs`, and through it `api.stage_jobs` at launcher interface 19
  (`module.INTERFACES` gains 19), gives each row three new fields:
  - `run_ids`: the request ids of the job's agent runs, oldest first, each once. A newest
    run that records none takes the row's own `request_id`. A command job (harness
    `command` with an argv) has none: it starts no agent session (design 3.3, L33).
  - `brief_round` and `brief_stage`: the round and stage of rounds' fixed line in the
    brief of a job with no round step. A job tied by that line alone is in the read, as
    every open or lately ended job is, with these filled. Both are None for a job with a
    round step or with no such line.
- The api docstring, the api's summary list and `module.py` say so.

**What a job with no round step holds (the lead's note, finding L34).** `round`, `stage`
and `step` stay None, as they were at interface 18. Its build, if the brief line ties it,
is in `brief_round` and `brief_stage`. Its `run_ids` are there like any job's. I left the
old fields alone on purpose: rounds' readers today take `round`/`stage` to mean "has a
round step". That is a decision, listed below.

**Tests.**
- `test_stage_jobs.py`:
  - `test_each_job_gives_its_agent_run_ids_oldest_first`
  - `test_a_job_tied_by_rounds_brief_line_alone_is_read_with_its_round_and_stage`
  - `test_the_launcher_offers_run_ids_and_the_brief_line_on_interface_19`
  - the pinned rows of `test_stage_jobs_gives_plain_rows_for_open_held_and_recently_ended_jobs`
- `test_module.py` and `test_kind.py`: the pinned interface set gains 19. The two tests
  and the kind test that used 19 as "not offered" use 20.
- `test_queue_store.py::test_stage_jobs_reads_every_open_state_and_only_lately_ended_jobs`:
  its pinned row was missed in 528ecbc86. Only the whole run found it, and c6bf55948
  fixed it, so 528ecbc86 alone has that one test red.

**Runs.**
- `test_stage_jobs.py`, `test_module.py`, `test_kind.py`, `test_requeue.py`,
  `test_queue_levels.py`: 144 passed.
- rounds' readers of `stage_jobs` (`test_stall_scan.py`, `test_queue_read.py`,
  `test_start_lines.py`): 107 passed.
- After the fix: `test_queue_store.py`, `test_stage_jobs.py`, `test_run_labels.py`:
  55 passed.
- ruff: pass. names: pass.

## S4: a job removed while running ends its usage record (31d8932e2)

**Built.**
- `queue.remove(..., end=True)`: where `end_run` ended the run and the run is gone, so the
  job goes straight to `removed`, `_usage_ended` reads the job again. If its last run has
  a usage handle and no `usage_result`, it calls `usage_client.finish` with outcome
  `removed`, the run's settling's own outcome for a run ended by hand. It passes the
  session id the launch row holds. The runs are written with the `removed` update in the
  same transaction.
- A usage fault is kept as `usage_error`, and the job is removed all the same.
- Without usage nothing changes. A run whose session still runs stays `running` and is
  ended at its settling, which already ends the usage record (the path before this).
- README: the label at a run's start, the `--counts-for` row in the queue's settings
  table, the removed run's record, and interface 19's fields. CHANGELOG: one bullet at
  the top of Unreleased.

**Tests** (`test_queue_remove_usage.py`, new):
- `test_a_job_removed_while_running_ends_its_usage_record_with_its_tokens`
- `test_a_usage_fault_at_the_remove_is_kept_and_the_job_is_removed`
- `test_without_usage_the_remove_is_as_before`
- `test_a_removed_runs_record_ends_once_in_usages_log`: real usage store, a labelled run;
  the run's record has its end and a later tick changes nothing.

**Runs.**
- `test_queue_remove_usage.py`, `test_command_queue.py`, `test_step_result.py`:
  101 passed, 6 skipped.
- Five repeats of `test_queue_remove_usage.py` with `test_run_labels.py` (they start and
  end processes): 17 passed each time, 5 of 5.
- ruff: pass. names: pass.

## The whole package and the checks

- **launcher, whole suite, no browser tests.** At the S4 tree before c6bf55948:
  1 failed, 14863 passed, 14 skipped, 656 s. The one failure was S3's missed pinned row,
  since fixed; the files it touched were run again green (above).
- **The same suite at the base** (a checkout of 4deba3e): 1 failed, 14828 passed,
  14 skipped, 624 s. The one failure was `test_keep_sorted.py`: git refused the test
  user's checkout as an unsafe directory. That was this sandbox's setting, fixed before
  my runs; it is not red in the code.
- **launcher browser tests in Chromium** (`-m browser`, three parts): 
  - the first 19 `test_browser*.py` files: 346 passed, 1247 s;
  - the other 19: 251 passed, 872 s;
  - every other test file with `-m browser`: none is marked, so no tests ran.

  That is 597 passed, 0 failed.
- **usage's tests that read the launcher** (the ten files that name it, browser tests
  deselected): 846 passed, 5 skipped.
- **`moxi-dev check --static`**: exit 0 at the tip's tree. The first run failed `tags`:
  my test files wrote rounds' brief line literally, which reads as a round citation. They
  now build it from a variable, as `test_tick.py` does (fixed in c6bf55948).
- **`moxi-dev check --only lint packages/launcher`**: pass (import rules and deptry, src
  and tests).
- **Not run here:** `moxi rounds check` (the lead or the queue sends it), Windows, macOS,
  Firefox, WebKit and the render set. Each is listed under owed in the Hand-in section.
- No page file changed, so no render test was needed or added.

## Decisions the design left open

1. **The option's name: `--counts-for BUILD`, settings key `counts_for`.** Weight: low.
   - CONTRIBUTING's naming rules have nothing against it: not a verb, not a bool, not a
     unit.
   - It says what it does: the job's runs count for that build.
   - `--build` was the other choice. It reads as a command, and it clashes with work
     `build`.
   - Forecloses nothing.
2. **The part's form.** Weight: medium.
   - A round step gives `<role>/<step>` (`builder/build`, `checker/verify-build`): the
     design says "the part is the round step's role and step".
   - The brief line gives its own role (`build`, `check`, `fix`), the only role-like word
     it has.
   - `--counts-for` gives `other`.
   - So a build's parts can come in two spellings, from a round step and from a brief
     line. usage does not read parts. B3, which groups by part, must map them to
     section 2's parts (building, checks, fixes, re-checks and merges).
   - Forecloses nothing: the part is text, and `label_run` never relabels a run that
     already has a label, so a later change touches new runs only.
3. **The group is `<round>:<stage>`** from the round's full name. Weight: low. The note's
   `<project>/<round>:B<n>` is the same text, because rounds' names hold the project.
4. **A round's own step gets no label.** Weight: low. Design section 2 leaves the round's
   design work out of every build. Such a step has no stage, so it has no `:B<n>` group.
5. **`offers_labels` asks the installed usage, not the API object a caller passes.**
   Weight: low.
   - A stand-in usage, as the tests use, gets no label, so every existing fake keeps
     working.
   - The note asks the launcher to load usage at the number its api.py names. This does
     that, and keeps the queue's single usage API at interface 12 for everything else.
6. **`stage_jobs` keeps `round`/`stage` None for a job tied by the brief line alone, and
   adds `brief_round`/`brief_stage`.** Weight: medium.
   - Filling `round`/`stage` from the line would change what rounds' readers of
     interfaces 7 to 18 read, without their asking.
   - B3 reads the new fields at interface 19.
   - Forecloses nothing.
7. **`run_ids` lists every run's request id, including runs that failed before usage
   began a record.** Weight: medium, and B3 should know it.
   - Design 3.3 lets B3 decide: "an agent run usage has no record of" makes a build
     incomplete. A run that failed at launch before `begin_job` would then make it
     incomplete.
   - The launcher cannot tell from the queue's record alone whether usage holds a run.
   - If B3 finds this too strict, it can skip ids whose run records `launch-failed`
     before any usage handle. That is a launcher change of one line.
8. **`--counts-for` is refused beside a round step or brief line, and on a command job.**
   Weight: low.
   - The brief asks for "its refusals". These follow from design 3.4 ("a job that Moxi
     cannot tie") and 3.3 (a command job spends no usage).
   - No capability is lost: a tied job is labelled by its tie already.
9. **A remove whose `finish` races with the run's own settling** (the waiter settles the
   job between the remove's read and its write). Weight: low.
   - The remove's write is then refused by its state check, and `_settled_by_hand` takes
     the settled job. The settling ended the record too.
   - usage may then see two `finish_job` calls for one run. A second call that disagrees
     is kept on the run as `usage_error`.
   - The window is the same one the remove already had for its own state write.

No setting was added and no switch is needed. No deploy step: nothing to migrate. The
launcher's API gains interface 19, and usage needs nothing new. No new restriction or
lost capability the design did not ask for was shipped. No usage figure is added to any
queue message, brief, start text or listing.

## The cloud session

**The notes copy.**
- It was at `/home/user/moxi-notes`, beside the moxi checkout: 746M, 35,891 files. It was
  cloned before the session began, so I can't tell how long the clone took.
- Files I read, all in `notes/designs/build-usual-usage/`: `cloud-prompt-b2.md`,
  `brief-b2-build-1.md`, `note-b2.md`, `base-b2-1.md`, `slices-b2.txt`, `design.md`
  (sections 1 to 10 and the data block), `lead-notes.md`, `b1-build.md` (its hand-over
  and decisions), `facts-verified.md` (section 7), and the lines on L6, L24, L25, L33 and
  L34 in `verify-v1.md`, `recheck-v3.md`, `recheck-v4.md` and `recheck-v6.md`.
- Files I was sent to that were not there: none. The brief's commission names the
  module-shaping skill and the commit skill. They are not in the copy, as the prompt
  said; see below.

**What this session could not do that a builder on the lead's computer does.**
- The rounds commands (claim, next, check, merge-target, finish, switch): there is no
  round store here. No switch was added, so there is nothing to record.
- mini-2 (Windows) and mac-1 (macOS) runs.
- Firefox and WebKit browser runs, and the render set.
- The commit skill and `moxi repo rules`: commits carry no Commit-Check trailer and end
  with `[skip ci]`, as this prompt asks.
- The module-shaping skill. Without it I followed CONTRIBUTING.md:
  - one entry per line in sorted order for the `__all__` lists I added to;
  - a new interface number for the new `stage_jobs` fields, with its line in `module.py`
    and the api docstring;
  - helpers kept in the launcher package, which uses them.
- `moxi rounds check` at the tip.

**What I installed or worked around, with the time each cost.**
- uv `native-tls`, the `checker` user, the CA bundle and tini: about 2 minutes.
- Playwright's Chromium 1248 is not downloadable here. I symlinked the preinstalled 1243
  under that name in checker's cache: about 2 minutes.
- git's safe.directory for the `checker` user: one red test at the base, which cost a
  10-minute baseline run's worth of doubt and about 1 minute to fix.
- `moxi-dev check --static` takes no `--base` and compares with the local `main`, which
  was GitHub's old main. I pointed the local `main` at the base for the run, then put it
  back at 1395e2aa1a. It was never pushed. About 1 minute.
- The ref `ci/queue-4deba3e786c7-1119` was gone. I fetched the base commit by its id.

**Times (UTC).**
- First command: 2026-12-29 23:32:10.
- Last push: 2026-12-30 about 00:50, the push of this report.
- Test and check runs added up to about 75 minutes of the roughly 78 minutes of wall
  time. Most of them ran in the background while I worked, so they overlap. The parts:
  - the base suite, 10.4 min;
  - the whole suite, 10.9 min;
  - the browser parts, 35.3 min;
  - three static checks, about 3.4 min each;
  - lint, about 2 min;
  - the targeted runs, about 6 min.

**My own token count.** Taken at 2026-12-30 00:47 UTC from this session's transcript,
`/root/.claude/projects/-home-user/<session>.jsonl`, with each message id counted once:

| figure | count |
|---|---|
| input_tokens | 296 |
| cache_read_input_tokens | 30,799,412 |
| cache_creation_input_tokens | 249,110 |
| output_tokens | 79,059 |
| requests | 157 |

## Hand-in

state: done
left: none
owed: the queue's cloud check at the tip: moxi rounds check moxi/build-usual-usage B2 --wait
owed: Windows run on mini-2: uv run --locked python -m pytest packages/launcher/tests -n 2 (in $HOME\moxi-work\<job id>, with the repo's live-state rules)
owed: macOS run on mac-1: uv run --locked python -m pytest packages/launcher/tests -n 2 (in ~/moxi-work/<job id>)
owed: Firefox and WebKit browser runs of launcher, as the lead's computer selects those browsers (I found no flag for it in this repo): uv run --locked python -m pytest packages/launcher/tests -m browser -n 2
owed: the render set at the tip, on the lead's computer, before the first check

All four slices are built, each in its own commit, as listed at the top; c6bf55948 is a
small follow-up to S3. Nothing is uncommitted. The builder does not finish: the lead
queues the check and the finish. B3 should read decisions 2, 6 and 7 before it closes
groups.
