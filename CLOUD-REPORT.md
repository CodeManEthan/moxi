# B1 build: 7 small fixes of rounds

Branch `claude/cloud-build-fxr1-b1`, base `a9fd9aa19d87db055505f0c1fcf971290074dc2d`.
Four of the seven fixes are made, each in a commit of its own; three are left out, each
with its reason below. Nothing is half made.

## Slice 1: every fix of the list

| Fix | Result | Commit |
|---|---|---|
| render-base-set-page-newer-than-base | left out: not started (see below) | none |
| render-finding-of-the-shot-not-the-build | left out: not started (see below) | none |
| rounds-watched-paths-text-says-install-asks | made | `eec3e5e5` |
| rounds-refusal-says-old-comms-message-is-gone | made | `4e35f215` |
| lander-split-runs-past-batches-at-once | left out: needs a decision (see below) | none |
| check-scope-memory-figures-stand-in-the-declared-words | made, with one file more than named | `78f2b6db` |
| lander-keeps-nothing-of-a-red-job-it-runs-again | made | `a0194b92` |

### rounds-watched-paths-text-says-install-asks (made, `eec3e5e5`)

Words only, in the three files named: `guards.py` (module text), `module.py` (the comment
over `QUESTIONS`), `README.md` (the settings table row and "The watched-paths guard").
Each now says the install asks nothing: it settles the switch, off by default, and lists
it. The wording follows the core's own (`moxi.modules`: "the switches `moxi install`
settles, asking nothing"). No test: the text names none.

### rounds-refusal-says-old-comms-message-is-gone (made, `4e35f215`)

`heard.py`: the fix of the refusal for a message comms doesn't hold now reads "check the
pointer; if comms' local.retain_days was set to a positive number, an older message may
have been trimmed", as comms' own refusal words it (`moxi_comms.api`). At this base comms
already keeps every message by default (`local.retain_days = 0`), so the fix it comes
after is in. Test changed: `tests/test_heard.py`
(`test_no_such_message_is_refused_naming_the_pointer_to_check`), which fails against the
old words.

### check-scope-memory-figures-stand-in-the-declared-words (made, `78f2b6db`)

A project's check table takes two new keys, `memory_high_mib` and `memory_max_mib`, each a
whole number of MiB of at least 1, the second no lower than the first. `{memory_high_mib}`
and `{memory_max_mib}` in the table's `command`, `scoped` and `precheck_run`, and in a lane
table's `command` and `scoped`, are filled with them as `{workers}` is filled. The words a
run is declared with (`as_written`, `declared_now`) keep the placeholders, so a change of
the figures leaves recorded checks counting.

- Another file than the two named: `settings.py`. The reason: the check table's keys are
  validated there (`PROJECT_CHECK_KEYS`, `_check_project_check`) and the filler the fix
  says to follow (`fill_figures`, which fills `{workers}`) lives there; `checking.py` only
  calls it. `checking.py` has the text changes, `README.md` the keys, the placeholders and
  the row of "What a green counts for".
- The keys are of the project's own check table only. `ci.local`, `ci.retest`, `render`
  and a lane table refuse them; a lane's words take the figures from the check's table.
- rounds reads the two figures for nothing but the filling; admission still goes by
  `memory_mib`.
- Tests added: `tests/test_check_counts.py` (a scoped green here outlives a change of the
  figures and not a change of a literal in the words; a lane's words take the figures) and
  `tests/test_check_lock_settings.py` (the keys are read, refused where they can't be
  read, refused in `ci.local`, and fill their placeholders). Without the fix the config
  check refuses the keys, so each fails.

### lander-keeps-nothing-of-a-red-job-it-runs-again (made, `a0194b92`)

Before the lander asks for the one rerun of a red candidate's failed jobs, it writes
`first-red/<batch>.json` in the repo's queue folder: the batch, its candidate, the runs,
and each failed job with its name, run, link (`url`), conclusion and the tests its log
names as failed, each with its error line (what follows the test on its `FAILED` line).
The batch's `rerun` record names the file as `first_red`.

- `queue_ci.py`: `QueueCi.red_jobs` reads the failed jobs and their logs within the bound
  of a failure log (`ci.status_timeout_s`), and `red_tests` reads the tests and error
  lines of one log. A job whose log gave nothing is kept with the reason (`unread`).
- `batching.py`: `keep_first_red` and `first_red_file`. When the jobs can't be read the
  lander says so and asks for the rerun all the same; a locked keyring waits as the step's
  other reads do. No file is written when no job read as failed (a cancelled run).
- `README.md`: "A red candidate" says it.
- Nothing removes the files; a count by test is a read of the JSON files. No command
  shows or counts them: the fix's text asks for the file only.
- Tests added: `tests/test_queue_batch.py` (the file is written before the rerun and
  stays after a green second attempt; no file when nothing is read or the read fails) and
  `tests/test_failures.py` (the reader, against a stand-in `gh`). Changed: the keyring
  test in `tests/test_queue_batch.py` stands the fake's `red_jobs` in beside the other
  reads it already stands in, since the test counts `gh` calls; no assertion changed.

### lander-split-runs-past-batches-at-once (left out)

I made the change in the tree (source groups, the beside batch and the stack beside a
hunt each counted against `batches_at_once` over every running batch), ran the lander's
tests, and took it out again. What I found:

- 45 existing tests failed in `test_queue_batch.py`, `test_queue_stack.py`,
  `test_queue_survivors.py` and `test_critical_hold.py`. They pin the rules the fix
  reverses, which the module's text and the README state: source groups "are built
  whatever the cap", the beside batch "does not count against `batches_at_once`", the
  beside tree's batches "count against the cap among themselves; the hunt's do not", and
  a survivors group with no place is built on the head "at once, whatever the cap".
- `batches_at_once` defaults to 1. Counted strictly, a default project's halves run one
  after the other and no batch is ever built beside a hunt: a lost capability for every
  project that keeps the default, which the fix's text does not name. The case in the
  text is at a cap of 2.
- The queue's own lines (`queue_view.py`, not among the files named) say the counts the
  old way and would need to change with it.

It needs a decision before it is built: whether a cap of 1 means one run in all (halves in
turn, no beside batch), or whether a split's two halves always run together and only what
comes on top of them (a third run: the beside batch, a nested split's second half) waits.

Go back to wait: `moxi rounds fix back moxi lander-split-runs-past-batches-at-once --reason "needs a decision on what a cap of 1 means for a split; 45 tests pin the present rule"`

### render-base-set-page-newer-than-base and render-finding-of-the-shot-not-the-build (left out)

Neither was started: the session reached its context mark after the other five. I read
only the gate both touch, `verdicts._before_unmet`, which asks for a set recorded at the
base (`render_step.is_base_set`) since the finding was raised.

- The first needs either the tip's test files laid over the base's worktree by
  `render --at base` (rounds runs the project's own render command and doesn't know which
  files are the page's tests, so this wants a new placeholder or key), or a named set the
  verdict takes: a new surface either way.
- The second needs a new mark in the report block for "the shot's fault", a comparison of
  two recorded sets of one tip in the verdict, and the README.

Go back to wait, each: `moxi rounds fix back moxi NAME --reason "not built: the build ended at its context mark"`

## Tests and checks

- Whole suite of rounds, once, `-n 2`: 12,657 passed, 68 failed, 5 skipped in 1,615 s.
  All 68 are in `tests/test_rule.py` and fail the same way at the base commit (68 failed,
  102 passed there too): `moxi rounds rule` exits 2 with "unrecognized arguments". Not
  touched.
- New tests that drive a process (`test_queue_batch.py -k red_attempt`, the keyring test,
  `test_failures.py`'s reader test) ran five times under `-n 2`: 6 passed each time. The
  two new `test_check_counts.py` tests: 2 passed, five times.
- `moxi-dev check --only names packages/rounds`: pass. `--only refs`: pass. ruff on the
  touched files: pass.
- `moxi-dev check --static` at `a0194b92`: exit 0 (tags, refs, names, ruff, release,
  pronouns, machine, times, reads pass).
- `moxi-dev check --only lint`: exit 1, from one finding outside this build:
  `packages/moxi-dev/tests/test_kit.py:960` imports `_wmi` (deptry DEP001). rounds'
  import rules and deptry pass. Not touched, so red at the base too.
- Browser tests of rounds were not run (marked `browser`, left out by the package's own
  options). No web file changed, so no render test is owed by this build.

Changed test files, for the runs on Windows and macOS, which are owed:

    uv run --locked python -m pytest packages/rounds/tests/test_heard.py packages/rounds/tests/test_check_counts.py packages/rounds/tests/test_check_lock_settings.py packages/rounds/tests/test_queue_batch.py packages/rounds/tests/test_failures.py -n 2

## Decisions

- The names `memory_high_mib` and `memory_max_mib`, and that they are keys of the
  project's check table alone. Weight: small. Forecloses nothing: a lane table could take
  them later.
- `settings.py` changed for that fix though not named. Weight: small.
- The red attempt's file is JSON, one a batch, under `first-red/`, never removed.
  Weight: small. A command that counts by test can be added over it.
- lander-split-runs-past-batches-at-once left out for a decision (above). Weight: medium;
  the operator's or the lead's call.
- No switch was added. One step after landing, for the lead, before the memory fix does
  anything: in the operator's config, write the scope's figures as `memory_high_mib` and
  `memory_max_mib` in moxi's check table and replace the literals in `check.scoped` and
  `check.command` with `{memory_high_mib}` and `{memory_max_mib}`. That edit changes the
  declared words once, so checks recorded here before it stop counting once; later
  changes of the figures don't. Recorded here in place of `moxi rounds switch`.
- Without the commit skill: messages follow `git log` (a `rounds:` subject, a plain body),
  no trailers, `[skip ci]` last. Without the module-shaping skill: the new public names
  (`settings.SCOPE_MEMORY_KEYS`, `QueueCi.red_jobs`, `queue_ci.red_tests`,
  `batching.first_red_file`, `batching.FIRST_RED_DIR`) follow CONTRIBUTING.md's naming
  rules and sit in the package that uses them.

## The cloud session

**The notes copy.** At `/home/user/moxi-notes`, 713M, 34,009 files (34,042 with `.git`).
Its clone ended at 23:16:58 UTC, three seconds before my first command; how long it took
I can't tell. Read: `brief-b1-build-1.md`, `base-b1-1.md`, `small-fixes.md`,
`lead-notes.md`, `round-note.md`, `slices-b1.txt`, all in
`notes/designs/fixes-rounds-1`. Sent to and not there:

- "the frozen design" and its builds section (the brief's repo lines): the round folder
  holds no design; `small-fixes.md` is the scope, as the lead note says. I could go on.
- The `see:` pointers of the fixes (six comms messages and one session pointer): not
  files, not in the copy. I could go on from each fix's text; the two render fixes would
  have been surer with theirs.
- Earlier stages' build reports and `b1-build.md`: none exists; B1 is the first stage.

**What this session could not do.**

- The rounds commands (claim, next, check, merge-target, finish, switch, fix back): no
  round store. The switch and the fix-back lines are written above.
- The test machines: no Windows or macOS run. Owed, command above.
- The commit step: no `moxi repo rules`, so no Commit-Check line.
- Skills: the commit and module-shaping skills are not here; CONTRIBUTING.md stood in.

**Installed or worked around.**

- uv's `native-tls`, the `checker` user, the CA bundle, `tini`: 30 s in all.
- A runner of my own (`/usr/local/bin/mx`) that points HOME, MOXI_HOME, the XDG folders
  and MOXI_ANCHOR_HOME into `/home/checker/scratch/home` for every moxi command outside
  pytest: 2 minutes.
- One slip: I first started the whole suite with `-m "not browser"`, which replaces the
  package's own marker line and would have run its `slow`, `build` and `live` tests. I
  stopped it by its process id after 18 s and started it again with the package's own
  options. Nothing of it is in the figures.
- The whole suite ran detached with its log in `/home/checker/suite.log`; I waited on it.
  Nothing of mine runs now.

**Times (UTC).** First command 23:17:01 on Dec 28. Last push of code 23:32:41; the
report's push follows this file. Of about 57 minutes of wall time, about 40 were test and
check runs (27 the whole suite).

**Tokens.** From the one transcript under `/root/.claude/projects`, summed once per
message id at 00:11:40 UTC: 72 requests; input 136; cache read 9,471,786; cache creation
165,282; output 48,002.

## Hand-in

state: left
left: render-base-set-page-newer-than-base and render-finding-of-the-shot-not-the-build are not built; lander-split-runs-past-batches-at-once is left out for a decision
owed: the Windows and macOS runs of the five changed test files; the config step for the memory figures; `moxi rounds fix back` for the three fixes left out; the check of the tip by the queue

Built, each in one commit on `claude/cloud-build-fxr1-b1`: the watched-paths words
(`eec3e5e5`), the comms refusal (`4e35f215`), the scope's memory figures (`78f2b6db`) and
the red attempt's file (`a0194b92`). Nothing is in the tree uncommitted. A fresh builder
starts the two render fixes from `verdicts._before_unmet` and
`render_step.is_base_set`; the lander fix waits on the decision above. The builder does
not finish: the lead queues the check and the finish.
