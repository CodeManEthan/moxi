## Second slice (wic-b5-f1-s2)

The rule built here: nothing the build itself writes on GitHub may excuse a job. It was
made in a cloud session from b6d2e30245, the first builder's report commit on top of the
repair pass (the same files as c26970ff6a). **No merge** of main, and no fetch of it.

**The commit:** c4011ac8f, `rounds: the CI look holds a job whose condition reads what a
build writes`. It touches packages/rounds alone: ci_workflows.py, ci_look.py, their two
test files and the changelog's Unreleased section. It still writes nothing on GitHub,
and no test makes a gh call.

### What changed

- **`ci_workflows.ALLOWED_EVENT_FIELDS`** is the one constant of allowed fields of
  `github.event`, each as its names from `event` down. It has four groups, each with a
  comment line that says why that group may stand there:
  - the repo: `repository`, `pull_request.head.repo`, `pull_request.base.repo`;
  - the branches, commits and number: `ref`, `base_ref`, `before`, `after`,
    `head_commit.id`, `number`, `pull_request.number`, and `ref` and `sha` under
    `pull_request.head` and `pull_request.base`;
  - who started it: `sender`, `pusher`, `pull_request.user`;
  - how it was started: `action`, `created`, `deleted`, `inputs`, `schedule`,
    `pull_request.merged`.

  A read is allowed where one entry begins it, so `repository.*` and the like cover
  everything under them. **`forced` is not on the list**, as the lead's notes rule over
  the design's text, and its group's comment says why: a build that rebases after its
  first push sets it.
- **`ci_workflows.event_fields(text)`** reads each use of the `github` context in an
  expression, as lower-case names. It takes the dotted spelling, `['name']` and
  `["name"]` in any letter case, and `.*` and `[*]`. An index that is not a plain name in
  quotes ends the read with "can't tell". It leaves out text in single quotes (with `''`
  inside), and any name that follows a `.`, such as `steps.github.outputs`.
- **`ci_workflows.held_by(flow, key)`** returns a `Held` (field, words, where) for the
  first read in what decides the job that is neither outside `event` nor allowed. It
  reads three places, in this order:
  - the job's `if:`, read whole;
  - each job that `if:` reads, with every job that one needs, all the way down (the same
    closure as `decides`). It reads the whole job: every `if:` in it whole, step `if:`s
    included, and every other value by what stands in its `${{ }}`;
  - the file's top-level `env`, by its `${{ }}`.

  Reads it can't tell apart hold the job too: `toJSON(github)`, `github` or
  `github.event` whole, a bad index, and `*` under `event` before an allowed entry. It
  returns None for a job `decides` can't tie to its lines, which is waited for already.
- **`alike` is False, and `skippable` leaves the job out,** whenever `held_by` holds it.
  So `skipped_with` leaves out the jobs that need it, too. B1 can rely on this: a job
  with a build-written read is never alike, so its own condition never excuses it.
- **The look** (`_say_skippable`) adds a line for each such job, beside the excused
  ones: "A build is held whenever deploy, in test.yml, is skipped, since its condition
  reads the commit message (github.event.head_commit.message)." For a job its condition
  reads: "since test, a job its condition reads, reads ...". For the env: "since the
  file's top-level env reads ...". The field always comes spelled out, with words for the
  common ones: the commit message, the commits, a label, the pull request's title,
  description, labels and draft state, and whether the push was forced.
- **`NOT_COMPARED`** now also says that what a step of such a job looks up by itself is
  not compared, and neither is a `vars` value, the project's own switch on GitHub, which
  no commit sets.
- The module docstrings of ci_workflows and ci_look say all of this. There is one new
  bullet at the top of the changelog's Unreleased section.

### New tests

All are in packages/rounds/tests. With the two source files put back to the base and
the new tests kept, the two files gave **70 failed, 185 passed**. Every new test is red
there. At the tip they give 255 passed.

test_ci_workflows.py:
- `test_a_job_whose_condition_reads_what_a_build_writes_is_held` (24 cases). It covers
  the commit message, a label, the title, body, draft, author, head label, `forced`, a
  comment and `commits`. Each is held in plain spelling, in other letter case and in
  bracket spelling, and so are eight reads Moxi can't tell apart (`toJSON(github)`,
  `toJSON(github.event)`, `github.event[format(...)]`, `github[format(...)]`,
  `['head commit']`, `github.event.*`). Each case is held "by its condition", is not
  alike to itself and is not skippable.
- `test_a_job_whose_condition_reads_only_allowed_fields_is_excused` (29 cases). It reads
  one field of each allowed entry, in more than one spelling, plus `github.event_name`,
  `github.ref`, `github.actor` and `GitHub['Event_Name']`. Each is excused: not held,
  alike, skippable.
- `test_a_job_fed_by_one_that_reads_what_a_build_writes_is_held` (3 cases: plain,
  upper case, `toJSON(github.event)`). The read is in a step's `${{ }}` of the job whose
  output the `if:` reads.
- `test_a_job_the_fed_one_needs_is_read_too_and_its_if_whole`. It covers a job further
  down the closure whose own `if:` reads the commit message, and a step `if:` that reads
  `GitHub.Event.Forced`.
- `test_a_top_level_env_that_reads_what_a_build_writes_holds_the_job` (3 cases).
- `test_what_a_job_its_condition_doesn_t_read_writes_holds_nothing`
- `test_text_in_quotes_and_a_name_after_a_dot_are_no_read_of_github`
- `test_held_says_the_field_in_words`
- `test_forced_is_not_among_the_allowed_fields`

test_ci_look.py:
- `test_a_job_held_by_what_a_build_writes_is_named_with_its_field` (4 cases: commit
  message, labels in other case, `forced`, `toJSON(github)`). Each is named with its
  field beside an excused job that reads `github.event.repository.fork`.
- `test_a_job_held_through_a_job_it_reads_or_the_top_level_env_is_named`
- `test_what_is_not_compared_names_a_step_s_own_look_up_and_vars`

### Runs

All runs were on the cloud container (Linux, 4 cores), `-n 2`, one at a time.

| run | result |
|---|---|
| test_ci_workflows.py and test_ci_look.py at the base b6d2e30245 | 185 passed, 13.2 s |
| the same two with the new tests, source at the base | 70 failed, 185 passed |
| the same two at c4011ac8f | 255 passed, 8.5 s |
| packages/rounds whole at c4011ac8f | 68 failed, 13,754 passed, 7 skipped, 39:36 |
| packages/rounds `-m browser`, Chromium: test_browser_page.py | 144 passed, 8:11 |
| packages/rounds `-m browser`, Chromium: the seven other browser files | 102 passed, 5:53 |
| test_ci_workflows, test_ci_look, test_ci_github, five times | 294 passed each time, 10.3 to 10.8 s |
| test_contract, test_changelog, test_keep_sorted, test_module, test_references | 49 passed, 2 skipped |
| `moxi-dev check --only names packages/rounds` | clean |
| ruff on the four touched .py files | All checks passed |
| `moxi-dev check --static` at c4011ac8f | exit 1, only from the first builder's CLOUD-REPORT.md (21 `tags fail` lines for its finding names); every other part passes. That report is replaced by this one, which names none |
| `moxi-dev check --only lint` | exit 0 (sync pass, lint pass) |

All 68 reds of the whole run are in test_rule.py. They are the base's: both earlier
builders saw the same 68, and the lead's note names them. The whole run has 70 more
passes than the repair pass's 13,684, which is the count of new test cases. No new test
waits on time, a process or a socket. The five repeats are of the ci files all the same.

### Decisions

- **Where the top-level `env` is read:** for every job with an `if:`, not only where
  that `if:` reads another job. The design's sentence can be read either way, and the
  lead's note lists it as a place of its own. Reading it always is the side that owes.
- **What of a job the `if:` reads is read:** the whole job, by its `${{ }}` and its
  `if:`s. Its outputs come from its steps, so a step that echoes the commit message
  feeds the condition. What a `run:` script reads from the event file by itself is not
  read. The look's not-compared line names it.
- **The job's own steps and env are not read.** A job's `if:` is decided before they
  run, and the design names only the `if:`.
- **Jobs that need a held job** are not named in a line of their own. They are left out
  of `skipped_with`, since the job they need isn't skippable, so the look doesn't call
  them excused. B1 owes them through the held job.
- **The words:** the look always spells the field, and adds words for the common
  build-written ones. For a read Moxi can't tell apart it says "which Moxi can't tell
  apart from what a build writes".
- **Without the skills:** no commit or module-shaping skill is here. I followed
  CONTRIBUTING.md: docstrings say what the code does now, names follow its lines (the
  names check is clean), and there is one bullet at the top of Unreleased. `_FIELD_WORDS`
  keeps its order on purpose (the longer entry before the shorter), so it carries no
  keep-sorted mark. The commit is in the repo's style, with no trailers and
  `[skip ci]` last.
- No switch was added, and no restriction beyond the design.

### What B1 has to call

- "A job excused in one run and run in another at the same tip is judged by the newest
  run it ran in". To apply that, B1 has to list every run at the tip's commit for the
  build's branch and its pull request, with each run's attempts and its jobs, and judge
  each job by the newest run where its conclusion is not `skipped`. The REST calls are
  `GET /repos/{owner}/{repo}/actions/runs?head_sha=...` (every page) and
  `GET /repos/{owner}/{repo}/actions/runs/{run_id}/jobs?filter=latest` for each. By the
  lead's notes, a newer run that is queued or running holds the build, and a job meant
  for the pull request is judged by pull request runs alone.
- **`[skip ci]`:** no run appears, so each workflow is missing. B1 reads that as "none
  ran", with the commit message among the reasons it names.
- **Excusing a skipped job:** B1 calls `ci_workflows.alike(tip, target, key)`. It is
  False for every job `held_by` holds. `held_by(tip, key)` gives the field for the words
  at the gate and at landing.

## The cloud session

- **The notes copy** is the moxi-notes folder beside the moxi checkout. It is 837M with
  39,776 files (`du -sh`, `git ls-files`, and `find -type f` agrees). Its folder is dated
  15:46:59, and my first command ran at 15:47:06. How long its clone took can't be told
  from here.
- **Files of it I read**, all in notes/designs/way-in-for-ci:
  - cloud-prompt-wic-b5-f1-s2-fix.md
  - cloud-brief-wic-b5-f1-s2-fix.md
  - design.md, section 4 (the section 10 case list is quoted in the brief)
  - lead-notes.md, from "v6-publishable" to its end
  - b5-build.md, its "Fix pass (wic-b5-f1)" section through its end
- **Files I was sent to that are not there:**
  - The lead's helper scripts (vm-suite.sh, vm-static.sh, mini2-turn.sh) and the
    machine-load gate file. The prompt says to run here in their place, so I could go on.
  - The comms messages the brief cites. I went on from the brief's text.
- **What this session could not do that a builder on the lead's computer does:**
  - no `moxi rounds` claim, next, check, merge-target, finish or switch, since there is
    no round store here;
  - no runs on mini-2, mac-1, mini-1 or mac1-vm;
  - no `moxi repo rules` commit step, and no Commit-Check trailer;
  - no commit, module-shaping or moxi-rounds skill;
  - no Firefox or WebKit runs, and no render set.
- **What I installed or worked around, with the time each cost:**
  - uv's native-tls, the checker user, uv and the CA bundle copied, the chown and
    safe.directory: about a minute;
  - tini from apt: under a minute;
  - Playwright asks for Chromium 1248 and the container has 1243, so I linked the
    preinstalled 1243 builds under the 1248 names in the checker user's Playwright
    folder: a minute;
  - a foreground command ends at 10 minutes, so the whole suite, the browser tier and
    the repeats ran in one detached script, and so did the static and lint checks. I
    waited on their logs;
  - a stray `cat` with no input hung one probe command until I stopped it: about two
    minutes.
- **Times (UTC):**
  - first command 15:47:06;
  - code commit pushed 15:58:59;
  - last push: this report's commit, at about 17:10;
  - test and check runs took about 70 minutes of the wall time, mostly the one chain
    from 15:59 to 16:54 (the whole suite 39:36, the browser tier 14:04) and the static
    and lint checks after it (about 7 minutes).
- **Tokens** (this session's transcript, counted once per message id, at 17:05): input 94,
  cache read 5,270,279, cache creation 116,428, output 33,528, over 49 requests.

## Hand-in

state: done
left: none
owed:
owed: Windows: `uv run --locked python -m pytest packages/rounds/tests/test_ci_workflows.py packages/rounds/tests/test_ci_look.py packages/rounds/tests/test_ci_github.py -n 2` on mini-2 (then the package whole)
owed: macOS: `uv run --locked python -m pytest packages/rounds/tests/test_ci_workflows.py packages/rounds/tests/test_ci_look.py packages/rounds/tests/test_ci_github.py -n 2` on mac-1 (then the package whole)
owed: Firefox: `uv run --locked python -m pytest packages/rounds/tests -m browser --browser firefox -n 2`
owed: WebKit: `uv run --locked python -m pytest packages/rounds/tests -m browser --browser webkit -n 2`
owed: the static check at the tip with this report in place: `moxi-dev check --static`
owed: the scoped check: `moxi rounds check moxi/way-in-for-ci B5 --wait`
owed: the commit step's Commit-Check: `moxi repo rules` at the tip

The slice is one commit, c4011ac8f, on claude/cloud-build-wic-b5-f1-s2. Each case of the
slice has a test that was red without it. The brief's commission says the builder
finishes. I hand in all the same, so the lead queues the re-check and the finish.
