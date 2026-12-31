## Fix pass (wic-b5-f1)

A fix pass over the eight open findings of verify-b5-wic-b5-vb1.md (L1 to L8), made in a
cloud session from 7b7b152488 (the same files as c22fe11fe1). **No merge.** The cloud
prompt says never to merge or fetch main, and the lead's note says no merge of main
either. So the merge brought nothing, and it touched no finding's code.

L9 to L12 are no-action and were left alone. No new rule about who may read what was
added.

**The fix:** commit 7c0353683, `rounds: the CI look counts what it can't be sure of as
waited for`. It touches packages/rounds alone, in the build's own files: ci_workflows.py,
ci_look.py, ci_github.py, their three test files, README.md and CHANGELOG.md. It still
writes nothing on GitHub, and no test makes a gh call.

### Each finding

- **L1, fixed.** Path filters are now checked whole before the "no changed files given"
  return (`_check`). The checks are: a list of `!` patterns alone, a `!` in a
  `paths-ignore`, and every pattern compiled. So `['!docs/**']`, `['src/[']` and
  `['a??']` are `not known` with or without files, and the look tells such a workflow as
  case 3 ("Moxi can't tell which tests ... requires"). It no longer says "not waited for
  where ...". `_ignores` used to stop at its first match, so it never read a bad pattern
  after one that matched (a sixth case, for `branches-ignore` as well). It now checks the
  whole list first.
  Tests: `test_a_path_filter_that_can_t_be_read_is_not_known_without_the_files` (8 cases,
  `paths` and `paths-ignore`), `test_a_path_filter_of_bangs_alone_or_a_bang_in_ignore_is_not_known_without_files`,
  `test_a_branch_ignore_pattern_after_one_that_matches_is_still_read`, and in the look
  `test_a_path_filter_that_can_t_be_read_leaves_the_tests_unknown` (3 cases).
- **L2, fixed.** `**/` at the start of a pattern or after a `/` matches no folder too:
  `(?:.*/)?`. `**/README.md` takes in `README.md`, and `src/**/*.py` takes in
  `src/main.py`. A `**/` right after other text (`a**/b`) keeps GitHub's plain reading,
  `.*` then `/`, so it doesn't take in `ab`. Widening it there would make
  `paths-ignore` and `branches-ignore` leave out more than GitHub does. The same
  `pattern()` serves `paths`, `paths-ignore`, `branches` and `branches-ignore`.
  Tests: `test_paths_read_as_github_s_table_of_patterns` has each row of GitHub's table
  of path patterns (15 rows, plus `src/**/*.py` and `a**/b`), through `takes_in` and
  through `for_push` with changed files. `test_branches_read_as_github_s_table_of_patterns`
  has each row of the branch table plus `**/fix`, under `branches` and
  `branches-ignore` both. `test_paths_ignore_with_two_stars_and_a_slash_takes_in_names_at_the_top_too`
  covers the top level. Only the new `**/` rows are red before the fix: the other rows
  already passed.
- **L3, fixed.** `needs` is matched in any case, and so is the job name after it. A name
  stands for each job in `needs` that is the same with case ignored. If no job matches,
  the reading is None, as before. `needs` whole in any case (`toJSON(NEEDS)`) reads
  every job it needs. The event readings of L5 are case-blind too (`GitHub.Event_Name`,
  `GITHUB.HEAD_REF`, `'PUSH'`).
  Tests: `test_needs_and_the_job_it_names_are_read_in_any_case` (4 spellings, each also
  shown unlike when the job it reads changes) and
  `test_needs_whole_in_another_case_reads_every_job_it_needs`.
- **L4, fixed by the simpler of the two ways.** `decides` is None for a job with `uses:`
  and for every job of a workflow whose `on` has `workflow_call`, even alongside other
  events. So none of these is ever `alike`. The docstring says this is what B1 can rely
  on: such a job is never excused by its own condition. `skippable` follows: it now
  lists only jobs `decides` can tie to their lines, so the look no longer lists a
  `uses:` job as "not waited for". It says instead that the job is waited for even when
  its condition skips it, and that such a skip holds a build.
  Tests: `test_a_job_that_calls_a_workflow_is_never_alike_whatever_its_with_says`,
  `test_the_jobs_of_a_workflow_a_call_starts_are_never_alike` (2 cases),
  `test_a_skippable_job_is_one_that_may_be_excused_and_a_call_is_not`, and in the look
  `test_a_job_that_calls_a_workflow_is_waited_for_whatever_its_condition`.
- **L5, fixed.** `speaks_of_pull_request` treats any `if:` that reads the run's event as
  meant for a pull request. That covers `github.event_name` in either spelling,
  `github.event` whole, the `github` context whole (`toJSON(github)`), and an index of
  `github` that isn't a literal. Only one form counts as shown otherwise: a condition,
  bare or in one `${{ }}`, that is `github.event_name == 'push'` (either order, either
  spelling, any case), joined by `&&` alone at its top level to parts that read no
  event. Any `||` at the top level, `!`, `!=`, `contains(...)`, `fromJSON(...)` or
  brackets around the comparison count as meant for the pull request. `refs/pull/` and
  `github.event.number` count as naming pull requests (a sixth case of the kind).
  Tests: `test_any_read_of_the_event_but_a_push_alone_is_meant_for_the_pull_request`
  (20 cases; 12 of the 15 expected True are red before the fix, and the
  other 3 were True already) and in the look `test_a_job_for_any_event_but_a_push_is_said_to_be_held`.
- **L6, fixed.** A new function, `ci_workflows.skipped_with(flow)`, gives each job with no
  `if:` of its own whose `needs` reach a skippable job, all the way down. The look adds a
  line for them: "Not waited for when a job it needs is skipped by its condition: smoke,
  in test.yml; report, in test.yml." A workflow with such jobs is no longer said to be
  waited for "every job".
  Tests: `test_the_jobs_that_need_a_skippable_one_are_skipped_with_it_all_the_way_down`,
  and in the look `test_a_job_that_needs_a_skippable_one_is_named_all_the_way_down`.
- **L7, fixed.** In case 1 the look reads and tells the state of each workflow that runs
  for a build's branch or for a pull request into the target. One that is off reads:
  "test.yml is switched off on GitHub, so a check GitHub requires that comes from it
  would never come, and a build would be held for ever. Switch it on there, or take the
  file out." A failed read of the states is said as in case 2.
  Test: `test_a_workflow_switched_off_is_named_where_github_names_the_checks`.
- **L8, fixed.** If a rule's `parameters` isn't a table, the answer is not known: "a
  ruleset asks for checks with parameters that can't be read". If the plain branch
  read's `protection` isn't a table, the free-account case reads as not known. That
  reason now says "says it is protected, names a check for it or can't be read". The one
  existing test that held the old wording was updated.
  Tests: `test_a_rule_whose_parameters_are_not_a_table_is_not_known` (3 shapes) and
  `test_a_free_refusal_with_a_branch_whose_protection_is_not_a_table_is_not_known`
  (3 shapes).

**Red before the fix.** With the fix's source stashed and the new tests kept, the three
files gave 55 failed, 167 passed. Every finding has a red there. The two tests added
after that run (`test_a_skippable_job_is_one_that_may_be_excused_and_a_call_is_not` and
the look's `test_a_job_that_calls_a_workflow_is_waited_for_whatever_its_condition`)
were run the same way at the end: both red (2 failed).

### The sixth case: readings gone through

The rule I worked to: what the reader can't be sure about is owed, never excused.

- **Changed:**
  - `_ignores` stopped at its first match, so a bad pattern later in a `-ignore` list
    went unread. It now checks the whole list first (L1).
  - A `uses:` job with an `if:` of its own was listed by the look as "not waited for"
    (L4).
  - `refs/pull/`, `github.event.number`, `toJSON(github)` and `toJSON(github.event)`
    speak of pull requests, and so does an index of `github` by an expression (L5).
  - `**/` after other text keeps its plain reading, so an `-ignore` list doesn't leave
    out more than GitHub does (L2).
- **Read, no change needed:**
  - `for_pull_request` takes RUNS before NOT_KNOWN across `pull_request` and
    `pull_request_target`. It runs either way.
  - An unknown key under an event, `types` that isn't a list of words, both a filter
    and its `-ignore` form, and more than 300 files are already not known.
  - `needs[...]` indexed by an expression is already counted as `needs` whole.
  - An `if:` naming a job it doesn't need is already None.
  - `_closure` with a job it can't tie is already None.
  - `filters_alike` compares `on` whole.
  - The rule reads are unchanged beyond L8. Every other odd shape there already returned
    a reason.
- **Left as the design's (L11, no-action):** an `if:` on `github.event.head_commit.message`
  or `vars.*`. Counting `github.event.*` in general as meant for a pull request would
  have made every `[skip ...]` job say "held for ever". That is a new rule, not mine to
  take.

### Runs (all on the cloud container, Linux, 4 cores, `-n 2`)

| run | result |
|---|---|
| test_ci_look.py, test_ci_github.py, test_ci_workflows.py at the base 7b7b152 | 143 passed |
| the same three with the new tests, fix stashed | 55 failed, 167 passed |
| the same three at 7c0353683 | 224 passed |
| packages/rounds whole at 7c0353683 | 68 failed, 13,684 passed, 7 skipped, 46:36 |
| packages/rounds `-m browser`, Chromium: test_browser_page.py | 144 passed, 8:39 |
| packages/rounds `-m browser`, Chromium: the other browser files | 102 passed, 6:02 |
| the three ci files, five times | 224 passed each time, 9.1 to 9.5 s |
| test_contract, test_changelog, test_keep_sorted, test_module, test_references | 49 passed, 2 skipped |
| `moxi-dev check --only names packages/rounds` | clean |
| ruff on the touched files and packages/rounds/tests | All checks passed |
| `moxi-dev check --static` | exit 1, from this report alone: `machine fail` on two home paths in the first builder's CLOUD-REPORT.md at the root (lines 247 and 261), none in code; every other part passes. Run with local `main` pointed at the base f621d79 for that run and set back, as the first builder did; my report names no home path |
| `moxi-dev check --only lint` | exit 0 (sync pass, lint pass) |

The 68 reds of the whole run are all in test_rule.py. They are the base's: the first
builder saw the same 68 at f621d79 and at its tip, and the lead's note names them. The
whole run had 81 more passes than the first builder's run at its tip (13,603), which is
the count of new test cases.

**Decisions without the skills.** No commit skill or module-shaping skill is here. I
followed CONTRIBUTING.md:
- a new public function (`skipped_with`) has a docstring that says what it gives;
- names follow its naming lines, and the names check made me rename one test that said
  "folder";
- the Unreleased CHANGELOG entry and the README's section say the new readings;
- the commit uses the repo's own style, with no trailers and `[skip ci]` last.

No switch was added. No Citations rows moved, since the build has none.

**New tip:** 7c0353683 for the fix. This report's commit follows it.

## The cloud session

- **The notes copy** is the moxi-notes folder beside the moxi checkout. It is 835M
  with 39,738 files (`du -sh`, `find -type f`). It was there before my first command (its
  folder is dated 14:06:36 and my first command ran at 14:06:44). How long its clone
  took can't be told from here.
- **Files of it I read:**
  - notes/designs/way-in-for-ci/cloud-prompt-wic-b5-f1-fix.md
  - cloud-brief-wic-b5-f1-fix.md
  - verify-b5-wic-b5-vb1.md
  - design.md, section 4 only
  - b5-build.md, through the CLOUD-REPORT.md in the start, which is its cloud copy
- **Files I was sent to that are not there:**
  - The lead's helper scripts (vm-suite.sh, vm-static.sh, mini2-turn.sh) and the
    machine-load gate file, named in the brief.
    The prompt says to run here in their place, so I could go on.
  - The comms messages the brief cites. I went on from the brief's text.
- **What this session could not do that a builder on the lead's computer does:**
  - no `moxi rounds` claim, next, check, merge-target, finish or switch: there is no
    round store here;
  - no runs on mini-2, mac-1, mini-1 or mac1-vm;
  - no `moxi repo rules` commit step, and no Commit-Check trailer;
  - no commit, module-shaping or moxi-rounds skill;
  - no Firefox or WebKit browser runs, and no render set.
- **What I had to install or work around, with the time each cost:**
  - uv's native-tls, the checker user, uv and the CA bundle copied, the chown and
    safe.directory: about a minute;
  - tini from apt: under a minute;
  - Playwright asks for Chromium 1248, and the container has 1243, so I linked
    the preinstalled chromium-1243 and chromium_headless_shell-1243 under those names in
    the checker user's ~/.cache/ms-playwright: a minute;
  - a foreground command ends at 10 minutes, so the whole suite, the browser tier, the
    repeats, the contract files and the static checks ran one after another in one
    detached script, and I waited on its log.
- **Times (UTC):**
  - first command 14:06:44;
  - first push 14:22:51;
  - last push: this report's commit, pushed at about 15:42;
  - test and check runs took about 80 minutes of the wall time (14:23 to 15:33 in one
    chain, then the static check again and the late reds). Most of it was the whole
    suite (46:36) and the browser tier (14:41).
- **Tokens** (this session's transcript, counted once per message id, at 15:41): input 113,
  cache read 7,102,102, cache creation 135,410, output 45,730, over 60 requests.

## Hand-in

state: done
left: none
owed:
owed: Windows: `uv run --locked python -m pytest packages/rounds/tests/test_ci_look.py packages/rounds/tests/test_ci_github.py packages/rounds/tests/test_ci_workflows.py -n 2` on mini-2 (then the package whole)
owed: macOS: `uv run --locked python -m pytest packages/rounds/tests/test_ci_look.py packages/rounds/tests/test_ci_github.py packages/rounds/tests/test_ci_workflows.py -n 2` on mac-1 (then the package whole)
owed: Firefox: `uv run --locked python -m pytest packages/rounds/tests -m browser --browser firefox -n 2`
owed: WebKit: `uv run --locked python -m pytest packages/rounds/tests -m browser --browser webkit -n 2`
owed: the scoped check: `moxi rounds check moxi/way-in-for-ci B5 --wait`
owed: the commit step's Commit-Check: `moxi repo rules` at the tip

The fix is one commit, 7c0353683, on claude/cloud-build-wic-b5-f1. All eight findings
are fixed, each with tests that were red before the fix. L9 to L12 were left as
no-action. The brief's commission says the builder finishes. I hand in all the same, so
the lead queues the re-check and the finish.
