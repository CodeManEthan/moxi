# B1 build: 4 small fixes of usage and sessions

Base 851d409d89e80ad4654453c5e8d890c29f4e9995, branch claude/cloud-build-fxu4-b1. Built in a
cloud session, not on the lead's computer: see "The cloud session" below.

One slice: the 4 fixes of small-fixes.md, taken in its order, one commit a fix.

| Fix | Result | Commit |
| --- | --- | --- |
| usage-first-pass-bench-near-its-limit-on-windows | left out: nothing in the code shows a cause | none |
| sessions-doctor-checks-only-the-default-accounts-sign-in | made | d2ea3ef53 |
| usage-and-sessions-pages-read-windows-folders-by-slash-alone | made | afad12abc, bcfc7ed61 |
| sessions-workflow-agent-upload-test-red-on-windows | left out: the cause is the test's path, not uploads.py | none |

## Slice B1

### usage-first-pass-bench-near-its-limit-on-windows: left out

What the first pass after the upgrade does beyond a rebuild (`index.pass_`): it runs
`store.migrate` from version 1 over a store that holds the whole corpus (the schema
steps add the tables, columns, indexes and views version 1 lacks, over about 280,000
request rows), and since the step leaves version 1 it then runs as a rebuild and writes
the marks. The ratio is a rebuild plus a migration over a full store, divided by a
rebuild: it sits close under 1.2 because of what it measures, not because of one
change.

Between 7ec2729be9 and 415d8ce31c, no file `index.pass_` runs through for the pass
changed: `index.py` and `store.py` are the same at both, and the usage files that did
change (allowlist, claude_limits, doctor, limits, readings, reports, stop, the page)
are not on the pass's path. sessions' readers changed only by the older-sessions store
(a new store and walk, which this corpus does not configure) and the page.

Figures, here (4 cores, Linux, `pytest -m slow -s packages/usage/tests/test_bench.py -k
first_pass`, one run at a time, each in its own checkout with its own venv):

| Commit | Runs (ratio upgrade / rebuild) | Mean |
| --- | --- | --- |
| 7ec2729be9 (last pass on mini-2) | 1.14, 1.10, 1.12, 1.08 | 1.11 |
| 415d8ce31c (the red) | 1.08, 1.05, 1.14, 1.18 | 1.11 |
| 851d409d8 (base) | 1.08, 1.17, 1.03, 1.07, 1.14 | 1.10 |

The first base run and the first two rounds overlapped with a short pytest run of
sessions' doctor tests and an `npm ci` (see "The cloud session"); the later rounds ran
alone. Both sides read the same: no shift between the two commits, and the spread of
one commit (1.03 to 1.18) is wider than the step the red showed. With the lead's
readings (Windows 1.190, Linux 1.150 and 1.125, each quiet) this says the test sits
close under its 1.2 on every machine by what it measures. Nothing in test_bench.py
measures unfairly: both passes run with the configured workers over the same files,
the rebuild first, so the page cache favours neither. The only mends within the named
file would measure less than the test names (the migration apart) or raise the bound,
and the brief forbids the second. Left out, to go back with these figures:

    moxi rounds fix back moxi usage-first-pass-bench-near-its-limit-on-windows --reason "no cause in code: index.py and store.py unchanged 7ec2729be9..415d8ce31c; ratio 1.11 mean at both (4 runs each, Linux); the test measures a migration over a full store plus a rebuild"

### sessions-doctor-checks-only-the-default-accounts-sign-in: made, d2ea3ef53

`doctor.cloud_row` now takes `cloudpull.account_envs` (the environments a pull asks,
the default account's first) in place of `pull_env`. With one Claude Code row or none
the row is as it was. With several, `_accounts_signed_in` runs `claude auth status
--json` under each account's environment and gives a fault for each one not signed in
with claude.ai, its line naming the account's id and config folder (`under the default
account usual, with the config folder ...: ...`). Its fix, `ACCOUNTS_SIGN_IN_FIX`,
says to sign in in each folder the detail names and that a signed-out default account
stops pulls for all accounts, since a pull asks the next account only when one answers
that it has no such session. The problem sentence says which: the default account
(pulls stop for all accounts) or another (a pull can't copy its sessions). A `claude`
that can't be run is named once. The ok detail names each account's folder. README and
CHANGELOG say the same. The pull itself is left as built, as the fix's text says.

Tests: `packages/sessions/tests/test_cloud_doctor.py`, 4 new (both signed in; default
signed out; the other signed out; both signed in another way); its fake `claude` now
answers from the `auth.json` in its `CLAUDE_CONFIG_DIR` where there is one. The 4 fail
without the change in doctor.py (run: 4 failed, 30 passed) and pass with it (34
passed; with test_cloud_accounts.py, 51 passed). names check on sessions: clean; ruff
on both files: clean.

Commit form: the message's subject and body were written with no blank line between
them, so git reads the whole first paragraph as the subject. It was pushed before this
was seen, and a pushed commit is never amended here; the lead may reword it at the
landing.

### usage-and-sessions-pages-read-windows-folders-by-slash-alone: made, afad12abc and bcfc7ed61

Following cache's `words.ts`: usage's `filter-model.ts` gains `windowsPath` and
`slashed` (exported, for `sessions-model.ts`), and `tilde` writes a Windows folder (a
drive or a UNC share) with `/` for each separator and with `~` under its home, matched
without case. A POSIX path takes the old code path unchanged, so nothing on the page
changes for a Linux or macOS folder. usage's `lastSegment` (`sessions-model.ts`) and
sessions' `lastSegment` and `folderWords` (`list.ts`) read a Windows folder the same
way; sessions' `folderWords` takes cache's body, which gives the same as before for
every POSIX path.

The other uses, looked at: in usage `tilde` is called by overview-model, projects-model,
sections-model and sessions-tab-model, and `lastSegment` by session-tab-model and
sessions-tab-model: all display, all mended by the change at the source. In sessions
`lastSegment` is called by thread.ts and transcript.ts, and `folderWords` by
transcript.ts: mended the same way. Found and left: sessions' `address.ts` takes a
`folder=` value from the address only when it starts with `/`, so an address naming a
Windows folder drops that filter. It is not a file the fix names and it changes what an
address reads, not how a folder is written; left for its own fix.

Tests: `packages/usage/web/test/filter-model.test.mjs` (a test of `tilde` on `C:\`,
`C:/`, UNC, another drive, mixed Windows and POSIX homes, and a POSIX path with a
backslash), `packages/usage/web/test/sessions-model.test.mjs` (`lastSegment` on
Windows folders) and `packages/sessions/web/test/list.test.mjs` (`lastSegment`,
`rowName` on a `C:\` folder, and `folderWords` on Windows folders). Without the source
change 2 fail in each package; with it usage 488 passed and sessions 426 passed.
`npm run build` rebuilt both pages (only usage's and sessions' built files changed);
`npm run check`: 14 packages, types and built files match. Chromium: usage's browser
suite 234 passed (600 s, -n 2); sessions' in two parts by file, 297 passed and 2
skipped (469 s), then 182 passed and 22 skipped (365 s), the skips by the tests' own
marks (a module the test's Moxi lacks, or the Linux-only lanes' conditions); whether
the same tests skip at the base was not run. names check on both packages: clean; `moxi-dev
stamp`: pass.

`moxi-dev check --static` then refused the example home `C:\Users\alice` in the new
comment of `tilde` (machine text, MX6); bcfc7ed61 names the example user instead and
builds the page again (its stamp alone changes), and `moxi-dev check --only machine`
passes. A second commit for one fix, since a pushed commit is not amended here.

No render test is added: usage's (test_browser_sessions.py, test_browser_overview.py,
test_browser_projects.py and others) and sessions' (test_browser_typed.py,
test_browser_pin.py, test_browser_thread_activity.py) already show these pages with
data, and the change shows only on a Windows folder.

## Before hand-in

- sessions' whole suite (not browser, not slow): 3336 passed, 13 skipped (63 s, -n 2), at
  afad12abc.
- usage's whole suite: 3424 passed, 5 skipped (66 s, -n 2), at afad12abc. bcfc7ed61
  changes a comment and a stamp only; the usage model tests ran again: 488 passed.
- `moxi-dev check --static` at afad12abc: every step passes but machine (above); after
  bcfc7ed61 `--only machine` passes. `moxi-dev check --only lint`: every package's
  import rules and deptry, sync pass, lint pass.
- Tests whose files changed, for the lead's runs on Windows and macOS:
  packages/sessions/tests/test_cloud_doctor.py, packages/usage/web/test/filter-model.test.mjs,
  packages/usage/web/test/sessions-model.test.mjs, packages/sessions/web/test/list.test.mjs.
- No setting, switch or deploy step.

## Decisions

- The doctor's fix text with several accounts is a new constant beside `SIGN_IN_FIX`
  rather than a change of it; one account keeps today's words. Light; forecloses
  nothing.
- A signed-out default is said to stop pulls "for all accounts", as the fix's text asks.
  A session whose list entry already names another account is still asked under that
  account alone, so the words are exact for every session not yet found. Light.
- sessions' `address.ts` reads a `folder=` only when it starts with `/`; left as it is
  (above). Light; a later fix can take it.

### sessions-workflow-agent-upload-test-red-on-windows: left out

Followed from the staging folder to the store. `_store_one` copies each file into
`<uploads>/.staging/.<16 hex>.part` (`_copy_in`; a short name in a short folder, not
the problem), makes each folder down to the target private (`_private_parents`, which
on Windows calls `CreateDirectoryW` through `moxi._win.private_dir`), then
`files.replace` (`os.replace`, `MoveFileExW`) puts the staged file at the target. No
other temporary name is made. A workflow agent's target is
`claude/sessions/<session>/subagents/workflows/<wf>/agent-<id>.jsonl` (`_target`), one
`workflows/<wf>` deeper than an ordinary subagent's.

Where the store is in this test on Windows: `uploads_dir()` is
`Layout("sessions").data_dir() / "uploads"`, the data dir is `$MOXI_SESSIONS_HOME/data/
sessions`, and the test fence puts `MOXI_SESSIONS_HOME` on Windows (and only there) at
`tmp_path/home/AppData/Local/moxi/sessions`, inside the test's profile
(`moxi_dev.testing._module_home`). On Linux it is in the short directory (seen here:
`/var/tmp/mx-z8gswj/i/q/sessions/data/sessions/uploads/...`), and on macOS paths have no
such limit: hence green on both. From the root the lead gave,
`C:\Users\NAME\moxi-work\r8a438291\tmp\pytest-of-NAME\pytest-0\popen-gw0\test_a_workflow_agent_is_store0\`
(103 characters with a 4-letter NAME), the paths are, with n the letters of NAME:

| Path | Characters |
| --- | --- |
| the export's workflow file (source of the copy) | 206 + 2(n-4) |
| the staged file, `...\uploads\.staging\.<16 hex>.part` | 190 + 2(n-4) |
| an ordinary subagent's folder, `...\<session>\subagents` | 221 + 2(n-4) |
| an ordinary subagent's file (`agent-abc123.jsonl`, the test that passes) | 240 + 2(n-4) |
| the workflow folder to make, `...\subagents\workflows\wf_run1` | 239 + 2(n-4) |
| the workflow file, `...\wf_run1\agent-wfa1.jsonl` | 256 + 2(n-4) |

With long paths off, as Windows ships, a file path holds at most 259 characters and a
folder to be made at most 247. For any NAME of 6 to 8 letters the workflow folder (243
to 247) is still made, and the workflow file (260 to 264) is past the limit, so
`MoveFileExW` fails with error 3, "The system cannot find the path specified": the
words of the red, and `WHY_NOT_STORED` ("couldn't be copied in or put in place") is
the prefix `_not_stored` gives an OSError there. The ordinary subagent's file (240 to
248) stays under it, which is why the test before passes. With NAME of 9 or more the
folder too would be refused, with error 206 and other words. So the "far under 260"
measure fits the folder or the export, not the target file.

What this rules out: a fault of uploads.py with a workflow agent's record. The same
session in a real profile, `C:\Users\NAME\AppData\Local\moxi\sessions\data\sessions\
uploads\claude\sessions\<session>\subagents\workflows\wf_run1\agent-wfa1.jsonl`, is
161 characters for a 4-letter NAME, and a workflow name and agent id would need about 100 more
characters long to reach the limit. The cause is the test fence's Windows module home
under a long pytest root. Mending uploads.py would not store such a session there
readably: an extended-length (`\\?\`) name for the replace would put the file in place,
but sessions' readers, and the test's own `is_file()`, open it by its plain name and
would not find it. As the lead's note says, the test is left as it is.

The remedy, for its own fix: the test (or test_uploads.py's `places` fixture) moves
`MOXI_SESSIONS_HOME` into the fence's short directory, as the cloud tests' `short_base_dir`
fixture in sessions' conftest already does for the same reason; or the fence's Windows
module home is made shorter. To see the arithmetic on mini-2, the lead's run of the file
with the full path printed, as owed below. Left out, to go back:

    moxi rounds fix back moxi sessions-workflow-agent-upload-test-red-on-windows --reason "the store path of the workflow agent passes Windows' 260 characters under the fence's profile home in the test's pytest root (256 + 2(len(NAME)-4) characters); not a fault of uploads.py; the test wants its sessions home in the short directory"


## The cloud session

- The notes copy: /home/user/moxi-notes, beside the checkout; 789M, 38,111 files. Its
  clone's time can't be told from here. Read: notes/designs/fixes-usage-4/cloud-prompt-b1.md,
  brief-b1-build-1.md, base-b1-1.md, small-fixes.md, lead-notes.md, round-note.md,
  note-b1.md and slices-b1.txt. Not read: queue-fxu4-b1-rjudge.md and queue-fxu4-b1-vb1.md
  (a checker's briefs). Nothing it sent me to was missing; the comms messages the fixes
  cite (`comms:...`), the timed show's history and the logs of the lead's computer are
  not here, and the lead's note gave what they hold.
- Not done here that a builder on the lead's computer does: the rounds commands (claim,
  next, check, merge-target, finish, switch); runs on mini-2 (Windows) and mac-1 (macOS);
  the commit skill's step (moxi repo rules and its Commit-Check trailer); the skills the
  brief names (CONTRIBUTING.md read in their place: commit form taken from git log, names
  from its naming rules); Firefox and WebKit runs; a render set and a look at what a
  render test draws; the timed show's records.
- Installed or worked around: uv's native-tls in /etc/uv/uv.toml, a checker user, uv in
  /usr/local/bin, the CA bundle, safe.directory (2 min together); tini by apt (1 min, in
  the background); `uv sync` (about 1 min); `npm ci` for the page build (about 1 min);
  Playwright asks for chromium-1248 and the machine has 1243: linked
  /opt/pw-browsers/chromium-1243 and its headless shell under
  /home/checker/.cache/ms-playwright as 1248 (2 min); two worktrees at 7ec2729be9 and
  415d8ce31c, each with its own venv, for the bench's two sides (removed after).
- One pytest at a time was broken once early on: a 2 s run of test_cloud_doctor.py (and
  its check without the fix, and test_cloud_accounts.py) ran while the bench's first
  rounds ran; `npm ci` ran then too. The bench figures say which rounds overlapped.
- The first commit's message has no blank line after its subject, so its subject is
  the whole first paragraph; it was pushed before this was seen.
- Times (UTC, 2026-12-31): first command 00:45:53; last push 01:42 (this report's). Test and check
  runs took about 50 minutes of the wall time, mostly in the background while I read
  code: the bench (12 runs, about 16 min), Chromium (usage 10 min, sessions 14 min), the
  whole suites (2 min), the static and lint checks (5 min).
- My token count, taken 01:42 UTC from this session's transcript
  (/root/.claude/projects/-home-user/<session>.jsonl, once per message id): input 223,
  cache read 16,335,152, cache creation 170,822, output 52,096, over 118 requests.


## Hand-in

state: done
left: the Windows proof of the doctor and page fixes, and of the upload test's arithmetic: on mini-2, `uv run --locked python -m pytest packages/sessions/tests/test_cloud_doctor.py packages/sessions/tests/test_uploads.py` and `npm test` in packages/usage/web and packages/sessions/web
left: the macOS run of the same: on mac-1, `uv run --locked python -m pytest packages/sessions/tests/test_cloud_doctor.py packages/sessions/tests/test_uploads.py` and `npm test` in packages/usage/web and packages/sessions/web
owed: Firefox and WebKit runs of both pages' browser suites: `uv run --locked python -m pytest -m browser packages/usage/tests` and `... packages/sessions/tests` with each browser
owed: the render set for usage and sessions, and a look at what their render tests draw
owed: `moxi rounds fix back` for the two fixes left out, with the commands above
owed: the timed run of test_bench.py on mini-2, should the lead want a Windows figure at the tip: `uv run --locked moxi-dev timed packages/usage`

Two fixes made: the doctor's cloud row (d2ea3ef53) and the pages' Windows folders
(afad12abc, with bcfc7ed61 for its comment). Two left out with their causes written
down: the bench, which no code change moved, and the upload test, whose path passes
Windows' limit by the test fence's profile home rather than by uploads.py. Nothing of
mine runs and nothing is left uncommitted but this report, which is its own last
commit. The build is the builder's to finish: the lead queues the check and the finish.

