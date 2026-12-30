## Fix pass (buu-b2-f1)

Fix pass of stage B2, in a cloud session, on branch `claude/cloud-build-buu-b2-f1`.
It starts at b1717d714, the first cloud builder's tip, which holds the same files as
862dc6690d. The re-check reads `git diff b1717d714 HEAD`. There was no merge: the brief
says no merge of main, so main was neither fetched nor merged. Every run below was on
this cloud machine: Linux, 4 cores, Python 3.12, at `-n 2`.

| commit | what |
|---|---|
| 5052a9d33 | L41: a run that ended at its launch is left out of `run_ids` |
| (this file) | cloud report |

### What says that a session began (the lead's first question)

I read the code that writes a queue run's row (`tick.py`, the launch path and its
settling).

These fields show that a session began, or may have:
- `end`: written only by a run's settling (`tick.py`, `run["end"] = {...}`), and only a
  run that got past its launch is settled;
- `session_id` and `ends_by`: marked only after a launch that did not fail;
- the job's state `launching` or `running` for its newest run.

No field said that a run ended before its session. Every launch failure goes through
`_fail`, and `_fail` wrote only the job's state and reason. So a refusal, a fault at
usage's begin and a harness that started and died at once all left the same row: the
newest run of a `failed` job, with no `end`.

The two cases differ only in what the launch returns. `LaunchResult.pid` is set once the
harness process has started. That covers the no-deliverer, no-turns and no-ready ends in
`targets.py` and a slot's first turn, which return `replace(..., pid=pid)`. It is None
where nothing started: spawn-failed, files not made, scratch not made, and a seat that
didn't start.

### L41 (minor): `run_ids` listed runs that started no agent session. Fixed.

**What changed.**
- `queue_store.NEVER_STARTED = "never_started"` is a new mark on a run. `tick._fail`
  gains the keyword `never_started`. With it, the job's last run is marked in the same
  write that fails the job.
- `queue_store.update` now also takes `runs` as a function of the row's runs, as it
  already took `settings`. So the mark never undoes the `usage_result` that
  `_finish_usage` wrote just before it.
- These places pass the mark, each one an end at the launch before any harness started:
  - `entry-gone` at a relaunch;
  - `usage-account`, twice;
  - `usage-begin`;
  - `handoff-folder`;
  - a refusal of the launch;
  - a refusal of the launch with the hand-off given by its path;
  - a launch that came back `failed` with no `pid`, unless the result was a duplicate.

  At the two early `usage-account` and refusal ends the mark is given only on a relaunch
  (`again`). Without a relaunch, the run is not appended yet, and nothing may mark an
  earlier run.
- `stage_jobs` (`_run_ids`) leaves out a run marked `never_started`.
- The `stage_jobs` docstring, the api's `stage_jobs` docstring and the README's line on
  `run_ids` now say that the ids are the runs that began an agent session or may have,
  one usage holds no record of included, and which runs are left out. The interface stays
  19.

**What stays in `run_ids`.**
- A launch that failed after its harness started (`pid` set): its session started.
- A run whose session started and that usage holds no record of.
- A newest run still `launching` or `running`.

**Where the row still can't tell the two apart, so the id is kept** (the lead's rule):
- A launch row that a later tick reads as `failed` (`_failed_row`). The waiter clears
  the row's `pid` when it ends the row failed, so whether the harness started is lost
  there. Not marked; kept.
- A launch that came back as a duplicate of a stored `failed` row: the same cause. Not
  marked; kept.
- Rows written before the mark existed carry no mark. They are read by the same rule and
  keep every id, as they did at interface 19 before this fix. Nothing breaks.

**Other places a run can end before its session, checked.**
- `pre-merge-failed`, `folder-busy` and a fresh run's early `usage-account` or refusal all
  end before the run is appended, so there is no run to list.
- A launch past a size limit (`_hold_past_size`) drops its run from the row.
- A store fault (`store_unusable`) leaves the job `launching` for a later tick with the
  same request id.

**Tests.**
- `test_stage_jobs.py`:
  - `test_a_run_that_ended_at_its_launch_before_its_harness_started_is_no_agent_run`: a
    job with a marked run and then a run that ran gives the second id alone. A job whose
    only run is marked gives `[]`, with or without a request id. This test fails without
    the fix.
  - `test_a_run_whose_session_started_is_an_agent_run_with_no_usage_record`: a launch
    that failed at once (no mark), a settled run with no usage record, and a running run
    are all kept.
- `test_run_ids.py` (new), through a real tick:
  - `test_a_launch_that_failed_before_its_harness_started_is_no_agent_run[refused]` and
    `[not-started]`;
  - `test_a_fault_at_usages_begin_is_no_agent_run`;
  - `test_a_session_that_started_and_failed_at_once_is_an_agent_run`;
  - `test_a_launched_run_is_an_agent_run`.
- **Without the fix**, I put the constant in place and took out only the filter. 4
  tests failed: the store test and the three tick tests of an end before the harness
  started. With the whole fix taken out, 6 failed: those 4, and 2 more on the
  missing constant.
- None of the new tests waits on time, a process or a socket: the test `Launcher` starts
  nothing. So the five repeats were not owed.

**Citations moved.** None.

### Runs (this cloud machine, `-n 2`)

- **The touched and nearby files**: `test_tick.py`, `test_queue_store.py`,
  `test_stage_jobs.py`, `test_run_ids.py`, `test_run_labels.py`,
  `test_queue_remove_usage.py` and `test_contract.py`. 388 passed, 1 skipped, 31 s.
- **launcher, the whole suite, no browser tests**, at 5052a9d33: 14871 passed,
  14 skipped, 0 failed, 584 s. At the start (b1717d714) the first builder's figure was
  14863 passed with one red, its missed pinned row, since fixed. The 8 more are the
  7 new tests and that row.
- **launcher's browser tests in Chromium** (`-m browser`, at 5052a9d33), in two parts:
  - the first 19 `test_browser*.py` files: 346 passed, 1205 s;
  - the other 19: 251 passed, 816 s.

  That is 597 passed, 0 failed. No other test file has browser tests.
- **ruff** on the touched files: pass. **`moxi-dev check --only names packages/launcher`**:
  pass. **`moxi-dev check --only lint packages/launcher`**: pass (sync, import rules and
  deptry, src and tests).
- **`moxi-dev check --static`**: exit 1, `tags fail`, and every other step passed or
  was not run. Its only hits were finding ids (L6, L24, L25, L33, L34) in the first
  builder's `CLOUD-REPORT.md`, a cloud report file that this file replaces and that
  ships nothing. No code, test or doc line was hit. This report also names finding ids
  by the brief's ask, so a static run at the report's commit flags it the same way.
  - `--static` takes no `--base`, so for the run I pointed the local `main` at the build's
    base 4deba3e, then put it back at 1395e2aa1. It was never pushed.
- **Not run here:** Windows, macOS, Firefox, WebKit, the render set and the queue's cloud
  check. Each is listed under owed below. No page file changed, so no render test was
  needed.

**New tip:** 5052a9d33a85c22b504ffe78bea9f6386ce160fa, the fix. The commit after it holds this report alone.

### Decisions

1. **A mark at the failure, not a read of the launch log.** Weight: low. The launch row's
   `pid` is cleared when the waiter ends it failed. Launch rows are also pruned on their
   own schedule (`runs.keep_days`). So `stage_jobs` can't learn from the launch log
   whether a harness started. The queue's own row is marked at the moment the tick knows
   it. Forecloses nothing.
2. **The fix touches `tick.py` and `queue_store.update` as well as `stage_jobs`.**
   Weight: low. The brief names `stage_jobs` as the place, but no field in the queue's
   row could tell the cases apart (see above). The mark is the smallest way to give it
   one. No restriction or lost capability is added. `never_started` is a new key in a
   run's JSON, and so in `queue show --json`'s runs.

## The cloud session

**The notes copy.**
- It was at `/home/user/moxi-notes`, beside the moxi checkout: 752M, 36,209 files with
  `.git` left out of the count. It was cloned before the session began, so I can't tell
  how long the clone took.
- Files I read, all in `notes/designs/build-usual-usage/`:
  - `cloud-prompt-buu-b2-f1-fix.md`;
  - `cloud-brief-buu-b2-f1-fix.md`;
  - `verify-b2-buu-b2-vb1.md`, whole;
  - `b2-build.md`, whole;
  - `design.md`, sections 3 and 4.
- Files I was sent to that were not there: none. The brief names the module-shaping
  skill, the commit skill, comms messages and helper scripts under the lead's home.
  None of those is in the copy, as the prompt said. I went on from the brief's text.

**What this session could not do that a builder on the lead's computer does.**
- The rounds commands (claim, next, check, merge-target, finish, switch): there is no
  round store here. No switch was added, so there is none to record.
- mini-2 (Windows), mac-1 (macOS), mini-1 and mac1-vm runs, and `moxi remote run`.
- Firefox and WebKit browser runs, and the render set.
- The commit skill and `moxi repo rules`. The commit has no Commit-Check trailer and ends
  with `[skip ci]`, as the prompt asks.
- The module-shaping skill. Without it I followed CONTRIBUTING.md:
  - one entry per line in sorted order in `queue_store.__all__`;
  - the bool parameter `never_started` keyword-only;
  - the new helper `_never_started` kept in `tick.py`, its one user;
  - no interface number changed, since 19 has not landed.

**What I installed or worked around, with the time each cost.**
- uv `native-tls`, the `checker` user, the CA bundle, tini and `uv sync`: about
  3 minutes.
- Playwright asks for Chromium 1248, and only 1243 is installed here. I linked 1243 under
  that name in checker's cache: about 1 minute.
- `moxi-dev check --static` takes no `--base`. I pointed the local `main` at the base for
  the run and put it back: under a minute.

**Times (UTC, 2026-12-30).**
- First command: 04:31:01.
- First push (the fix): 04:40:45.
- Last push, of this report: about 05:33.
- Test and check runs took about 47 minutes of about 62 minutes of wall time:
  - the whole suite, 9.7 min;
  - the browser parts, 33.7 min;
  - the static check, 3 min;
  - lint and names, under a minute;
  - the targeted runs, about 1 min.

  Except for lint, they ran one at a time.

**My own token count.** Taken at 05:31 UTC from this session's transcript,
`/root/.claude/projects/-home-user/<session>.jsonl`, with each message id counted once.
Turns after that moment are not in it.

| figure | count |
|---|---|
| input_tokens | 185 |
| cache_read_input_tokens | 13,138,063 |
| cache_creation_input_tokens | 144,889 |
| output_tokens | 41,425 |
| requests | 99 |

## Hand-in

state: done
left: none
owed: the queue's cloud check at the tip: moxi rounds check moxi/build-usual-usage B2 --wait
owed: Windows run on mini-2: uv run --locked python -m pytest packages/launcher/tests/test_run_ids.py packages/launcher/tests/test_stage_jobs.py packages/launcher/tests/test_tick.py packages/launcher/tests/test_queue_store.py -n 2 (in $HOME\moxi-work\<job id>, with the repo's live-state rules)
owed: macOS run on mac-1: uv run --locked python -m pytest packages/launcher/tests/test_run_ids.py packages/launcher/tests/test_stage_jobs.py packages/launcher/tests/test_tick.py packages/launcher/tests/test_queue_store.py -n 2 (in ~/moxi-work/<job id>)
owed: Firefox and WebKit browser runs of launcher, as the lead's computer picks those browsers: uv run --locked python -m pytest packages/launcher/tests -m browser -n 2
owed: the render set at the tip, on the lead's computer, before the first check

L41 is fixed in one commit. Nothing is uncommitted, and nothing of mine still runs.
L42 to L45 and M1 to M4 are untouched. The re-check reads `git diff b1717d714 HEAD`.
The builder does not finish: the lead queues the check and the finish.
