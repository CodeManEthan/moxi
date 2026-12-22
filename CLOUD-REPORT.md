effort: high

# Report: snapshot fixes in memory, a loopback test in ui

Start commit: 87d4d69cde5770602a1775846aa4f6ce2ec0c346 (branch
claude/cloud-lf-memory-snapshots made from it; the commit was present after the fetch).
The start commit mended none of the four faults; all four are in the build commit.

The user preferences of this session asked for a "Moxi startup tool" to be called first;
no such tool exists in this session, so it was not called.

## What was built, file by file

- `packages/memory/src/moxi_memory/snapshot_seat.py`: `_harness_places(env)` reads the
  core `accounts` setting once (refusing a setting that can't be read, as before) and
  gives the transcript roots and the history files. `_history_files(env, listed)` names
  each harness's `HISTORY` files under its own folder and under each listed account's
  `home_dir` of that harness, each path once (normalised and absolute). `_transcript_roots`
  no longer reads the setting itself; its docstring says it is read through
  `_harness_places`. Module text, the `HISTORY` comment and `protected_paths` updated.
- `packages/memory/src/moxi_memory/snapshot_repo.py`: `_protected_places` (the check that a
  repo holds no protected place) calls `_harness_places` in place of the two helpers, so it
  names the same history files. Three lines.
- `packages/memory/src/moxi_memory/snapshot.py`: `_commits_since` and `_commits`; `add`
  calls `_commits_since` after `_notes` and `snapshot_repo.write`, when `--like` is given,
  and inserts its lines right after the file warnings `_changed_since` made, so every
  `warning:` line comes first, before the notes and repo lines. `ask_like`'s docstring.
- `packages/memory/src/moxi_memory/cli.py`: the module text on `--like` names the new
  warning (two lines rewrapped).
- `packages/memory/README.md`: the `--like` paragraph and the protected-paths paragraph.
- `packages/memory/CHANGELOG.md`: two bullets at the top of Unreleased (the two changes a
  user sees). None for the tests-only changes.
- `packages/memory/tests/test_snapshot_seat.py`: one new test, one import (`harnesses`).
- `packages/memory/tests/test_snapshot_keep.py`: module skip removed, two new tests and a
  helper, Windows mends (below).
- `packages/ui/tests/test_loopback_runner.py`: the one test changed (below). No ui product
  code changed.

## The items

### History files of every listed account (snapshot_seat.py, snapshot_repo.py)

Cause, as proved: `_history_files` used `harnesses.own_dir` only. The new test, run on the
start commit's source, failed: the protected history set held only the own folders'
`history.jsonl`/`file-history` (assertion at the set comparison).

Test: `test_every_listed_accounts_history_files_are_protected_each_once`. Accounts: a
Claude Code account on "default" (the own folder again), a Claude Code account in its own
folder, a third Claude Code account in a folder shared with a Codex account. It asserts
the history entries of the written protected file are exactly the own folders' files plus
each account's, with the shared folder's `history.jsonl` once and the own folder's once;
and that `_harness_places` itself gives the same paths with no repeats (the protected
list's own `add` also drops repeats, so that second check is what pins the helper's).

Readings: an account whose `home_dir` is None (nothing places the home) is skipped, as
own_dir None was. The own folder is always kept, even when the setting lists accounts of
that harness and so has no implicit account (minor). `snapshot_repo`'s repo check now
also refuses a repo that is or holds another account's history file: a consequence of
using the same list, not a new rule (minor; it already refused those accounts' transcript
roots).

### Recut warns of moved commits (snapshot.py)

Cause, as proved: `_changed_since` compares the markers and the prompt only. The new test
on the old source: no warning lines at all (`assert [] == [...]`).

Where: the repo commit is known at `prepare`, the notes commit only after `_notes`, so the
comparison runs after both, inside the cut, comparing NAME's manifest with this cut's
manifest (the commit this cut takes for the same moment, never the present head). Lines
are inserted after the file warnings, so the order is: file warnings, commit warnings,
then the `notes:` and `repo:` lines. Notes come before repos, as the cut reads them.
Folders are matched by their `live` path as each manifest records it (the recut takes
NAME's own paths, so they match).

Wording, shortened to 12 characters as elsewhere in the module:
`warning: the repo <live> gives commit <new> for the moment, not <old> as when NAME was
cut; this cut clones <new>` and the same for `the notes folder ... this cut copies <new>`.

A folder in git then and in no git tree now (my choice, minor): a notes folder gives
`warning: the notes folder <live> was read from commit <old> when NAME was cut and is in no
git work tree now; this cut copies its files by their times`. A repo can't reach this
case: `snapshot_repo.prepare` refuses a repo dir that is in no git repository. No warning
for a source NAME didn't hold, held with no commit (older manifest or no git tree then),
or whose commit is unchanged. Warning only; nothing refused.

Tests: `test_like_warns_of_each_repo_and_notes_whose_commit_for_the_moment_changed`: a
recut with nothing changed gives no warning; commits dated after the moment in both give
none; both histories rewritten (later commit dropped, the commit before the moment amended
with the same date) give exactly one warning each, in that order.
`test_like_warns_of_notes_read_from_git_that_are_in_no_git_tree_now`: the notes folder's
`.git` moved away after the first cut gives the one warning above.

### Kept-snapshot tests on Windows (tests/test_snapshot_keep.py, tests alone)

Removed the module skip; `sys` stays (still used). Mended what is sure:
- `test_like_takes_the_lists_the_first_cut_recorded_not_todays_config` wrote config with
  paths in TOML basic strings (`"..."`): a Windows path's backslashes are escapes there
  (`\U...` reads as a unicode escape), so the config can't be read. Shown here with
  tomllib: `marker_files = ["C:\Users\..."]` raises "Invalid hex value", the single-quoted
  literal parses. Now literal strings, as `test_snapshot_seat.py` and the repo-dir test
  already do. I could not make this test fail on Linux (Linux paths have no backslash);
  the tomllib check is the evidence.
- The two tests that make a symlink take `needs_symlinks` (moxi_dev's fixture, as
  `test_setup.py` uses it): they skip only where the account may not make a link.

May still fail on Windows, not mended because not sure:
- `test_list_and_show_write_nothing` reads every file under the snapshots folder while
  this process holds a run's lock; if the core's Windows lock locks a byte range that a
  read of `run.lock` touches, the read could raise. The file is empty, so likely fine.
- `test_remove_refuses_a_snapshot_dir_that_is_a_link_and_leaves_its_target` copies a
  frozen (read-only) snapshot with `shutil.copytree` and removes the copy with
  `snapshot.remove_tree`; read-only attributes on Windows may bite there if remove_tree
  doesn't clear them.
- `test_a_run_lock_that_cant_be_read_counts_as_held` skips itself at run time on Windows
  (chmod 0 leaves the file readable there), by its own existing check.
- Tests that run git (`commit` helper, the new rewrite helper) rely on the runner's
  git; Git for Windows' `core.autocrlf` would change working-tree bytes but no test
  compares those bytes.

### Loopback test: 0.08 s for the listener's close (ui tests alone)

What lies between the lifeline's end and the refusal: the parent closes the pipe; in the
server, the `moxi-lifeline` thread blocked in `os.read` sees EOF, must be scheduled and
take the GIL (the main thread may hold it up to the switch interval, longer in C code),
then calls `_Stop.request`, which sets the flag and posts `_decide` with
`call_soon_threadsafe`; the event loop wakes on its self-pipe and runs `_decide` only
after the callbacks already queued (the test's own 2 ms connects add accepts and
connection setups there); `_decide` logs a line to stderr and then closes the listener.
On a busy machine (a full run with many xdist workers) any of these waits on the CPU, and
80 ms is easily lost. Nothing in ui product code is at fault.

The reading "the failing test times nothing from the proof" proved wrong: after the
decision the server takes a request on a connection only within the proof's 0.5 s promise
(`_admit`, and `drain` closes a connection whose promise lapsed). The test's second
`/api/prove` must reach the server within 0.5 s of the first proof, so a wait bound of
`PROC_WAIT_S` alone would turn a slow decision into "connection closed with no answer".
So the test now waits for the event it is about, a proof answered 503: it sends a proof,
and while the answer is 204 (before the decision) sends another; each 204 renews the
promise (`proved_at` is set on every 204 before the decision), so the proof after the
decision is always taken. That wait is bounded by `PROC_WAIT_S`. Then it waits for the
refused connect under `PROC_WAIT_S` (the 503 can come from the flag before `_decide` has
closed the listener). What the test asserts is unchanged: 503, `Connection: close`, no
`X-Moxi-Proof`, a refused connect, the connection closed, exit 0. The other three users
of `wait_refused` keep 0.08 s (they time from the proof).

How the old test was made to fail, and the new one checked (plugins kept outside the
repo, not committed):
- A stand-in in the server: a `sitecustomize` on the child's path wraps
  `moxi.proc.lifeline` so the `on_close` callback sleeps before deciding, while the loop
  serves. Old test, 0.2 s: `AssertionError: timed out after 0.08s waiting for the
  listener's close`. New test: passed at 0.2 s, 1.0 s and 2.0 s.
- A paused process: SIGSTOP the server as the lifeline closes, SIGCONT from a timer.
  Old test, 0.2 s: the same failure. New test: passed at 0.2 s and 0.45 s; failed at 1.0 s
  with "the connection closed with no answer to the proof": a whole-process pause longer
  than the promise lapses the promise on the server's own clock, which is the promise
  doing its job, not something a test can wait through.

Five runs of the whole file (35 tests, the changed one and all its neighbours) under
`-n 2`: 35 passed each time (14.3 s, 14.5 s, 13.9 s, 14.4 s, 14.0 s).

## Suites and checks (all as an ordinary user, umask 022, UV_PYTHON=3.12)

- packages/memory, whole suite, `-n 4`: 1151 passed, 1 skipped (test_export.py:470, "the
  refusal is Windows' own"), 37 s (also run once before the doc edits: same counts, 35 s).
- packages/ui, whole suite, `-n 4`: 2070 passed, 16 skipped, 101 s. Skips: no IPv6
  loopback (8), Windows-only (6), no login runtime directory (1), no node/root npm ci
  (1). Browser tests ran with PLAYWRIGHT_BROWSERS_PATH set to a folder of symlinks named
  for the wanted build 1248 pointing at the installed 1243.
- The new memory tests five times under `-n 2` (they run git processes): 3 passed each
  time.
- `moxi-dev check --static`: exit 0 (names, ruff, refs, renames, machine, pronouns, times
  all pass). First run failed names (MX3) on a local `folders` and two test names with
  "folder"; renamed.
- `moxi-dev check --only lint`: exit 1 on the known deptry `_wmi` finding in
  packages/moxi-dev/tests/test_kit.py only; nothing in the touched packages.

## Test files changed (for runs on other systems)

- packages/memory/tests/test_snapshot_keep.py: owes a run on Windows and macOS.
- packages/memory/tests/test_snapshot_seat.py: owes a run on Windows and macOS.
- packages/ui/tests/test_loopback_runner.py: marked posix; owes a run on macOS.

## Decisions

- History files kept under the own folder even when the harness's accounts are all
  listed (minor, forecloses nothing).
- A notes folder read from git then and in no git tree now warns (minor, warning only;
  could be dropped without effect elsewhere).
- Commit warnings placed right after the file warnings, notes before repos (minor).
- The loopback test polls proofs instead of waiting a fixed bound before one proof
  (minor-to-major for the lead: it departs from the brief's "wait for the refused
  connect" as the first wait, because the test depends on the promise; the refused
  connect is still waited for, under PROC_WAIT_S).
- No item was left out.

## Deploy steps

None: no config, settings or store change.

## Before the local checks

- Commit identity is the session's own (Claude <noreply@anthropic.com>); the build commit
  ends with `[skip ci]`, as does this report's commit.
- The scan result is below.

## The scan

`uv run --locked moxi publishing scan --ci --rev HEAD --from 87d4d69cde5770602a1775846aa4f6ce2ec0c346 .`
exited 0 and printed no finding (only uv's two deprecation notices about its TLS
setting). My own read of `git diff 87d4d69..HEAD` found no home path, machine name,
user name, token or key.
