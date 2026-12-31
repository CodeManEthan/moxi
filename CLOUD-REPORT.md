## Fix pass (wic-b5-f2)

The fix of L13 to L17 of recheck-b5-wic-b5-f1.md, made in a cloud session from
e969565e0e, the second builder's report commit on top of c4011ac8f (the same files as
73e42e42ea on the lead's computer). **No merge** of main, and no fetch of it, as the
cloud prompt says: the merge is owed (below), and nothing of main's is in this pass.

**The commit:** e71357c94, `rounds: the CI look owes what it can't read whole, through
calls and quotes`. It touches packages/rounds alone, and only files the build already
touches: ci_workflows.py, ci_look.py, ci_github.py, their three test files and the
changelog's Unreleased section (one new bullet at its top). It writes nothing on GitHub,
and no test makes a gh call. **A fault of its message:** I left out the blank line after
the subject, so git reads the subject and the first paragraph as one subject line. The
prompt forbids amending a pushed commit, so it stands; the lead may reword it when the
build lands.

### Each finding

- **L13 (fixed).** `_closure` returns None where any job it takes in calls a workflow
  (`uses:`), the jobs the `if:` reads and every job they need, all the way down. So
  `decides` is None, the job is never `alike`, never `skippable`, and the look says it is
  waited for even when its condition skips it. `held_by` stays None for it, as for every
  job `decides` can't tie (it is waited for already). The docstrings of `decides`,
  `_closure` and the module say so. Tests:
  `test_a_job_whose_condition_reads_a_call_directly_or_through_a_job_is_never_alike`
  (6 cases: `outputs` and `result` of the call directly, in bracket and upper-case
  spelling, `toJSON(needs)`, and `outputs` and `result` of a second job that needs the
  call; each not alike, not held, not skippable, nothing skipped with it),
  `test_a_call_that_passes_what_a_build_writes_leaves_the_job_waited_for` (2 cases: the
  call's `with:` passes the commit message, directly and through the second job), and
  `test_a_job_whose_condition_reads_no_call_stays_alike_beside_one` (the guard: a job
  beside a call that doesn't read it stays excused).
- **L14 (fixed).** `ci_workflows.skipped_with(flow, start=None)` names and walks through
  only jobs with no `if:` of their own (and no problem), from `start`, or from
  `skippable` where it isn't given. The look has one helper, `_excused`, that splits a
  workflow's skippable jobs into the excused and the meant-for-a-pull-request ones, and it
  starts `skipped_with` from the excused alone, both for the "skipped with" line and for
  the "every job" word in the wait line. So a job that needs only a job meant for a pull
  request is no longer called "Not waited for", and the wait line says "every job" for
  such a workflow. Tests: `test_a_job_with_an_if_of_its_own_is_neither_skipped_with_nor_walked_through`
  (a held job, a `uses:` job with `if: always()`, a job with an ordinary `if:` of its
  own and the jobs after each), and in test_ci_look.py
  `test_no_job_stands_in_two_lines_of_the_look_that_contradict` (one workflow with a
  skippable job, a job skipped with it, a held job, a call with its own `if:`, a job
  meant for the pull request, a job whose `if:` reads a call's output, and a job after
  each: the names in the two "Not waited for" lines and those in the held, meant and
  waited-for lines are read out of the look's lines and must not meet) and
  `test_a_job_that_needs_one_meant_for_a_pull_request_is_waited_for`.
- **L15 (fixed).** `_judged` reads `github.*` and `github[*]` as the whole of `github`:
  held, with "which Moxi can't tell apart from what a build writes". `_EVENT_READ` takes
  `github.*` and a `*` under `github.event` or `github['event']` as reads of the event
  (`github[*]` was one already). Tests: `test_a_star_on_github_itself_holds_the_job`
  (4 cases, with a space and `github.*.message`) and
  `test_a_star_on_github_or_its_event_reads_the_event` (4 cases).
- **L16 (fixed).** One reader, `ci_workflows.expressions_in(text)`, cuts each `${{ }}`
  out of a value: a `}}` in single quotes (with `''` in them) doesn't end it, and one not
  closed runs to the end of the text. `_expressions` (top-level `env` and every value of
  a needed job) and `_push_only` use it; `_EXPRESSION` is gone. `event_fields` and
  `_top_level_and` read quotes as before. Tests:
  `test_a_close_in_quotes_does_not_end_the_expression` (4 cases, in the top-level `env`
  and in a needed job's step; `''` alone is the guard) and
  `test_the_expressions_of_a_value_are_cut_by_one_reader` (the cut, and `_push_only`
  with a `}}` in quotes and with two expressions).
- **L17 (fixed).** `pattern()` turns Python's `re.error` into `Unknown` ("the pattern
  '[z-a]' can't be read: ..."), so `for_push` and the look say not known. In
  `ci_github._plain_names_none` only a missing or null `protection` or
  `required_status_checks` counts as none; and `contexts` and `checks` count as none only
  missing, null or an empty list (before, `""`, `0` or `{}` there read as none too: the
  same rule, one level down). Tests: `test_a_pattern_python_can_t_compile_is_not_known`
  (2 cases, in branch and path filters),
  `test_a_free_refusal_with_a_protection_that_is_empty_but_not_null_is_not_known`
  (10 cases) and the guard
  `test_a_free_refusal_with_a_protection_missing_or_null_names_none` (5 cases).
- **The ordinary conditions stay excused:** `test_an_ordinary_condition_stays_excused`
  (8 cases: a branch by name, `github.event.repository.*` twice, `sender`,
  `pusher.name`, `deleted`, the pull request's `head.sha`, `vars.*`): not held, alike,
  skippable.

**Red before:** with the three source files put back to e969565e0e and the new tests
kept, test_ci_workflows.py, test_ci_look.py and test_ci_github.py gave **34 failed, 310
passed**. Every new test but the guards has a red case there; the guards (the null
protection, the job beside a call, the ordinary conditions, `''` alone and `github[*]`
as an event read) pass at both. At the tip the three give 344 passed (294 at the base).

**Changed test files, for Windows and macOS:** packages/rounds/tests/test_ci_workflows.py,
packages/rounds/tests/test_ci_look.py, packages/rounds/tests/test_ci_github.py.

**Citations moved:** none.

### Every place that answers alike, skippable, skipped with it or not held

What each can't see, at the new tip. "Owed" means the answer goes to the waited side.

ci_workflows.py:
1. `decides(flow, key)`: the text two files are compared by. None (owed) for a file with
   a problem, a workflow `workflow_call` starts, a job not tied to its lines, a job that
   calls a workflow, an `if:` reading a job it doesn't need, and now any call in what the
   `if:` reads, all the way down. It can't see: a called file, a script or filter file,
   what a step's action or `run:` reads by itself, a `vars` value, and the needed jobs'
   results that the status functions (`success()`, `failure()`, `always()`) read
   without naming `needs`. The last is no hole as I read it: the skip is judged at the
   tip's own run, whose results are what they are, and a run that failed holds the
   build anyway. The rest are in `NOT_COMPARED`.
2. `alike(tip, target, key)`: false where the target has no file, `held_by` holds it or
   `decides` is None or differs. It sees no more than `decides`.
3. `filters_alike`: compares `on` whole; a filter whose changed files decide it is told by
   `for_push`/`for_pull_request`, which say `BY_PATHS` or `NOT_KNOWN` where unsure.
4. `held_by(flow, key)`: the job's `if:`, the closure of what it reads (every `if:`
   whole, every other value by its `${{ }}`, now cut with quotes kept) and the
   top-level `env`. It can't see: a `run:` script reading the event file, an action's own
   reads, `vars`, a called file (now owed through `decides`). It returns None for a job
   `decides` can't tie, which is owed already.
5. `skippable(flow)`: a job with an `if:`, tied, not held. Sees what 1 and 4 see.
6. `skipped_with(flow, start)`: now only jobs with no `if:`, walked only through such
   jobs. It can't see why the `start` job is skipped; the look gives it only excused
   jobs.
7. `speaks_of_pull_request(job)`: reads the job's own `if:` text alone. **It can't see a
   pull request meant through another place:** an `if:` on `needs.gate.outputs.is_pr`
   where `gate` computes it from `github.event_name`, or on a top-level `env` that reads
   the event. Such a job reads as excused, not meant. This is outside L13 to L17 and I
   left it: it is a candidate finding for the re-check, by the same rule (read the
   closure and the top-level `env` for event reads, as `held_by` does).
8. `for_push`/`for_pull_request` (`NOT_RUN` is a workflow not waited for): sure where the
   filters can be read, `NOT_KNOWN` elsewhere (now also a pattern Python can't compile).

ci_look.py:
9. `_excused` (new): skippable jobs, less those meant for a pull request in a workflow
   that also runs for one. In a workflow that runs only for pull requests every skippable
   job is listed as excused, beside the line that says the workflow holds the build for
   ever; that is as the base had it, and says nothing false of a build, which is held by
   the workflow.
10. The wait line's "every job": now from `_excused` and `skipped_with` of the excused.
11. `_say_skippable`: the two "Not waited for" lines from 9 and 6; the meant, held and
    waited-for lines from the rest. The new look test holds them against each other.
12. `_say_by_files`' "not waited for where a build changes no file its path filter takes
    in": the look has no changed files, so it says it as a condition; a filter it can't
    read is `NOT_KNOWN` and the look says it can't tell.
13. The branch filters are judged by the sample `BUILD_BRANCH`: a filter that tells the
    sample from a real build branch (`branches-ignore: [moxi/build-*]`) is read wrong.
    That was the first build's decision, and B1 judges the real branch; not reopened.
14. `_say_named_pull_only`: L9, no-action.

### Runs

All runs were on the cloud container (Linux, 4 cores, Python 3.12, Chromium 1243 under
Playwright's 1248 name), `-n 2`, one at a time, as a user other than root under tini.

| run | result |
|---|---|
| test_ci_workflows, test_ci_look, test_ci_github at the base e969565e0e | 294 passed, 7.6 s |
| the same three with the new tests, source at the base | 34 failed, 310 passed |
| the same three at e71357c94 | 344 passed, 8.2 s |
| packages/rounds whole at e71357c94 | 68 failed, 13,804 passed, 7 skipped, 29:12 |
| packages/rounds `-m browser`, Chromium: test_browser_page.py | 1 failed, 143 passed, 6:29 |
| packages/rounds `-m browser`, Chromium: the seven other browser files | 102 passed, 4:41 |
| the one browser red again alone, at the tip and at the base | 2 failed each (both clock cases) |
| test_ci_workflows, test_ci_look, test_ci_github, five times | 344 passed each time, 7.3 to 7.5 s |
| test_contract, test_changelog, test_keep_sorted, test_module, test_references | 49 passed, 2 skipped |
| `moxi-dev check --only names packages/rounds` | exit 0 |
| ruff check on the six touched .py files | All checks passed |
| `moxi-dev check --static` at e71357c94 | exit 0 (tags, refs, names, ruff, release, pronouns, machine, times, reads, starts pass) |
| `moxi-dev check --only lint` | exit 0 (sync pass, lint pass) |
| `moxi-dev check --static` with this report in the tree | exit 1, only `tags fail` for the finding ids in CLOUD-REPORT.md, which the brief asks for; every other part passes |

All 68 reds of the whole run are in test_rule.py (`moxi rounds: error: unrecognized
arguments`): the base's, as the lead's note says. The whole run has 50 more passes than
the second slice's 13,754, the count of new cases. **The browser red**,
`test_browser_page.py::test_a_ruling_of_a_round_with_no_docket_opens_from_both_addresses`,
is red at the base too and touches nothing of this pass: it records a ruling at
2026-01-02 and expects "Ruled Jan 2 5:30 AM." (or 05:30); this container's date is
2026-12-31, and the [12-hour] case passed in the chain's run and failed alone minutes
later, so it reads as tied to the date and time of the run. It passed for the second
slice's builder on 2026-12-31 earlier in the day. Not mended: it is not this slice's.

No new test waits on time or a socket; the look tests start the gh stand-in, a
process, so the three ci files ran five times all the same.

### Decisions

- **L17 one level down:** `contexts` and `checks` that are neither missing, null nor an
  empty list now read as not known, by the same rule as `protection`. It narrows nothing
  GitHub gives (it always gives lists there).
- **L14's "every job":** the wait line now says "every job" for a workflow whose only
  skippable jobs are meant for a pull request, since a build waits for all of them.
- **What I found and did not fix:** item 7 above. A cause beyond the slice; written for
  the re-check.
- **Without the skills:** I followed CONTRIBUTING.md: one new bullet at the top of
  Unreleased, no line of another changed, docstrings say what the code does now, the
  names check is clean, no round, ruling or finding tags in code, tests or the commit.
- No switch was added, and no restriction beyond the design.

## The cloud session

- **The notes copy** is the moxi-notes folder beside the moxi checkout, /home/user/moxi-notes.
  It is 839M with 39,900 files (`du -sh`, `find -type f`). How long its clone took can't
  be told from here.
- **Files of it I read**, all in notes/designs/way-in-for-ci:
  - cloud-prompt-wic-b5-f2-fix.md
  - cloud-brief-wic-b5-f2-fix.md
  - recheck-b5-wic-b5-f1.md, whole
  - b5-build.md, its first lines and its "Second slice (wic-b5-f1-s2)" section through
    its end
- **Files I was sent to that are not there:**
  - the lead's helper scripts (vm-suite.sh, vm-static.sh, mini2-turn.sh) and the
    machine-load gate file, named in the brief's lead note. The prompt says to run here in
    their place, so I could go on;
  - the comms messages the brief cites. I went on from the brief's text.
- **What this session could not do that a builder on the lead's computer does:**
  - no `moxi rounds` claim, next, check, merge-target, finish or switch: no round store here;
  - no runs on mini-2, mac-1, mini-1 or mac1-vm;
  - no `moxi repo rules` commit step, and no Commit-Check trailer;
  - no commit, module-shaping or moxi-rounds skill;
  - no Firefox or WebKit runs, and no render set.
- **What I installed or worked around, with the time each cost:**
  - uv's native-tls, the checker user, uv and the CA bundle copied, the chown and
    safe.directory, tini from apt: about a minute;
  - the first baseline run broke because the mktemp root was root's; chowning it to
    checker fixed it: about a minute;
  - Playwright asks for Chromium 1248 and the container has 1243: linked the 1243 builds
    under the 1248 names in checker's Playwright folder, under a minute;
  - a foreground command ends at 10 minutes, so the whole suite, the browser tier, the
    repeats and the static and lint checks ran in one detached chain, and I waited on
    its log.
- **Times (UTC):** first command 17:47:15; code commit pushed 17:55:07; last push: this
  report's commit, at about 18:47. Test and check runs took about 50 of the 60 minutes:
  the chain from 17:55 to 18:41, and about 4 minutes of single runs.
- **Tokens** (this session's transcript, counted once per message id, at 18:45): input
  109, cache read 6,862,999, cache creation 138,166, output 37,748, over 58 requests.

## Hand-in

state: done
left: none
owed:
owed: Windows: `uv run --locked python -m pytest packages/rounds/tests/test_ci_workflows.py packages/rounds/tests/test_ci_look.py packages/rounds/tests/test_ci_github.py -n 2` on mini-2 (then the package whole)
owed: macOS: `uv run --locked python -m pytest packages/rounds/tests/test_ci_workflows.py packages/rounds/tests/test_ci_look.py packages/rounds/tests/test_ci_github.py -n 2` on mac-1 (then the package whole)
owed: Firefox: `uv run --locked python -m pytest packages/rounds/tests -m browser --browser firefox -n 2`
owed: WebKit: `uv run --locked python -m pytest packages/rounds/tests -m browser --browser webkit -n 2`
owed: the browser red at the base, on a machine whose clock is not at a year's end: `uv run --locked python -m pytest "packages/rounds/tests/test_browser_page.py::test_a_ruling_of_a_round_with_no_docket_opens_from_both_addresses" -m browser`
owed: the merge of main, which this pass did not make: `moxi rounds merge-target` in the worktree
owed: the static check once this report is moved into b5-build.md and out of the repo (its finding ids are its only fault): `moxi-dev check --static`
owed: the scoped check: `moxi rounds check moxi/way-in-for-ci B5 --wait`
owed: the commit step's Commit-Check: `moxi repo rules` at the tip

The fix is one commit, e71357c94, on claude/cloud-build-wic-b5-f1-s2-wic-b5-f2, on top of
e969565e0e; this report is the commit after it. Each finding has a test that is red
without its fix. The brief's commission says the builder finishes; I hand in all the
same, so the lead queues the re-check and the finish. One thing found and left for the
re-check: `speaks_of_pull_request` reads only the job's own `if:` (item 7 above).
