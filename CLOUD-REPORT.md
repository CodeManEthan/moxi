effort: high

# Build report

Start commit: `87d4d69cde5770602a1775846aa4f6ce2ec0c346` (checked out directly; no fetch
by id was needed). Branch: `claude/cloud-lf-core`. All five changes were built; none was
left out. Build commit: one commit with the changes below; this report is a second commit.

## What was built, file by file

### The source record: an update run keeps its own start (packages/moxi)

- `src/moxi/source.py`: `build` takes a `run` keyword and `write`'s command a `--run ID`
  option; the id is kept in the record as `run`. New `_same_update(held, state, run)`
  decides whether `since` is kept: for `--state updating` it is kept only from a held
  record that is `updating` and names the same run; another run, or a run given where
  the held record names none, starts a new `since`; no run given keeps today's rule. A
  `failed` record keeps today's rule (kept from any updating record), whatever its run.
  The module's docstring names the key and the option.
- `README.md`: the part on `python -m moxi.source write` names `--run ID` and what it does.
- `CHANGELOG.md`: one line under `## Unreleased`.
- `tests/test_source.py`: tests below.

Cause as proved: with `run` only stored (the old rule on `since`), the new tests failed for
this reason: another run's record kept the killed one's `since`, and the doctor's row read
`fail` (stalled) for a live update older than the stale limit.

Read and format: `_fault` checks only the keys it knows and `read` returns the parsed
record whole, so a record with `run` passes an older reader, and one without `run` stays
valid; the format number stays 1. A test writes a record with an unknown key and reads it.

The one line the update script in the other repository needs, on its write before the
update (one id per update run, made once at the script's start, for example from the time
and the process id):

    "$PYTHON" -m moxi.source write --root "$ROOT" --state updating --run "$RUN_ID"

(Passing the same `--run "$RUN_ID"` on its `--state failed` and done writes is harmless:
`failed` keeps today's rule and `done` ignores it.)

### The committer: paths behind a link, and adds in batches (packages/repo)

- `src/moxi_repo/committer.py`:
  - New `_link_above` reads each parent folder of a changed path with `_lstat` (a module
    stand-in for `os.lstat`), from the work tree's top down, never the top itself. A link,
    or a Windows junction (`st_reparse_tag == 0xA0000003`), makes the path "behind a link";
    a missing, unreadable or non-folder parent ends the walk with no link. Answers are kept
    per folder for the pass, so 40,000 paths cost one `lstat` per folder.
  - New `_force_remove` takes those paths out of the pass's own index with
    `git update-index --force-remove -z --stdin` (git does no `lstat` for a forced remove;
    paths are literal names on stdin). Nothing in the work tree is removed, moved, read or
    listed through the link; the link is staged as an ordinary new path.
  - New `_batches`, `_add`, `_add_batches` and `_Added`: staging in batches of at most
    `ADD_BATCH_PATHS` (1000) paths and `ADD_BATCH_BYTES` (64 MiB), each `git add` under
    `ADD_BATCH_TIMEOUT_S` (git's default, 30 s). A batch that runs out of time is left out,
    each path named `git add ran past 30 s`, and the lock a stopped git can leave beside the
    pass's own index (`<index>.lock`) is removed; git writes an index to its lock and renames
    it, so the index still holds what the earlier batches staged. A pass stages at most
    `ADD_PASS_PATHS` (10,000) paths and starts no batch after `ADD_PASS_S` (120 s); the rest
    waits for the next pass, and the result's detail says `N more paths wait for the next
    pass`.
  - `_attempt`: the second try is kept. A batch git refuses on the first try is not named;
    once status has been read again, only the refused batches' paths that are still
    candidates are tried again on the same own index (the batches that took stay staged).
    On that try a refused batch is halved until the refusing paths are found, each named
    `git add refused it: <git's last line>`, within `ADD_SPLIT_CALLS` (32) halving adds a
    pass and the pass's time bound; past them a piece is named whole. A first-try refusal
    whose paths are gone on the second read (a file deleted between status and add) is not a
    failure. When paths were tried and no batch could be staged, the pass ends `error`,
    `git add failed for every batch: <last reason>`.
  - `_drop`: the rule that holds back every deletion when prepare drops an added file is
    kept; a held-back path behind a link loses its "behind a link" mark, and the link that
    replaced its folder is held back with it (see decisions).
  - `_after_landing`: the detail joins the owed-index words and the waiting count.
  - `_Pass`: `behind` (path -> link folder) and `waiting`; `result()` adds each behind-link
    path to `left` as `removed from the index: its folder <dir> is now a link`, only when
    the commit landed.
  - `_record_part` / new `_behind_links`: the spec's state keeps `behind_link`: folder ->
    `since`, the first `NAMED` (5) paths and `count`, kept while `lstat` still finds the
    folder a link, dropped once it is a folder again, removed, or unreadable. These paths do
    not go into the state's per-path `left`, so the state stays short.
  - `listing`: each item carries `behind_link` (so `moxi repo specs --json` shows it).
  - Docstrings: the module's (the link rule, the batches, the git call table), `CommitResult`,
    `listing`.
- `src/moxi_repo/checks.py`: new row `spec ROOT NAME behind a link` (warn), shown at once,
  one per folder: `<dir> is now a link: N tracked paths under it left the index and were
  committed as removed (<first five> and K more), since <time>`, fix `make <dir> a folder
  again to commit them back, or remove the link if they were meant to go`. Module docstring
  updated.
- `README.md`, "The committer": what a pass does with a path behind a link, and the batches.
- `CHANGELOG.md`: one line under `## Unreleased`.
- `tests/test_committer.py`, `tests/test_doctor.py`: tests below. No existing test changed.

Cause as proved: on the start code the link tests failed with `git add failed twice: fatal:
pathspec ':(literal)notes/dir/a.md' is beyond a symbolic link`, nothing committed, as
seen in the snapshot repo. The batch tests, with only the constants added, failed as expected: a timed-out
add ended the pass `error`, one refused path cost the whole pass, no pass bound, no byte cut.
The 30 s overrun itself was not reproduced here: this machine stages 10,000 small files in
under 4 s, so the timeout path is proved by a stand-in for the git call.

Catch-up after landing: `catchup.pay` copies the shared index, edits the copy with
`update-index --index-info` (the removed paths leave it) and refreshes it with `update-index
--refresh`, which only `lstat`s (and, for a changed stat, reads) work-tree files and never
writes one; the removed entries are gone before the refresh, so nothing is followed through
the link. The tests and the hand run compare the disk after the pass, catch-up included.

Windows junctions: `_is_link` counts one as a link, so tracked paths under a junction leave
the index and nothing under it is staged. Whether Git for Windows itself sees a junction as
a link (and so stages it as one) was not checked here; the run there is owed.

### The placer's ledger read on Windows (packages/moxi)

- `src/moxi/place.py`: `_read_ledger` reads through a local `read()`; on a first
  `PermissionError` on Windows it reads again by `files._windows_retry(read)`, importing
  `files` only then, as `paths._read_id` does. Elsewhere every error is raised at once;
  a missing file is still `{}`. Docstring added.
- `CHANGELOG.md`: one line.
- `tests/test_place.py`: four tests (below).

Cause: read from the code; not seen failing (Windows only). Before the fix the
"refused once" and "refused throughout" tests failed: the first refusal was raised at once.

### The doctor-run bound tests (packages/moxi, tests only)

- `tests/test_doctor_run.py`: in `test_a_doctor_target_that_fails_is_one_fail_row` only the
  `slow` case sets `DOCTOR_SECONDS` to 0.2 s; the others keep the module's 10 s. The test
  above it, `test_health_runs_one_target_in_a_worker_thread`, had the same shape (all five
  cases at `HEALTH_SECONDS` 0.2 s) and is mended the same way.

How the old test was made to fail: a temporary stand-in for `_run._load` that sleeps 0.4 s
before loading the target (a slow start; the load runs inside the bound). The old tests then
failed in 7 of 9 cases with `did not finish in 0.2 s` in place of the expected error, as on
the slow CI machine. With the fix and the same slowed start, all 9 passed. The stand-in was
not kept.

### The store-claim exec test (packages/moxi, a test only)

- `tests/test_store_claim.py`: `test_execve_gets_no_answer_after_the_core_import` is now
  parametrized: `execve` (skipped where `os.name` is not `"posix"`, with the reason in its
  mark) and `execv` (every system). A helper `exec_child` runs a child that sets the answer,
  optionally imports the core, and replaces itself.

Checked in the code: `moxi/__init__.py` takes the answer out with `os.environ.pop`, which
unsets it in the process environment too, so `os.execv` (which passes the process's own
environment on) proves the same thing. Each case also runs without the core's import and
expects `1`, so the case shows it can tell. The Windows crash could not be reproduced here
(Linux); both cases were run here. The run on Windows is owed.

## Tests added, and what each proves

packages/moxi/tests/test_source.py
- `test_the_same_run_keeps_the_start_of_its_update`: same run id keeps `since`.
- `test_another_run_starts_a_new_clock`: another id starts a new `since`.
- `test_a_run_given_where_the_held_update_names_none_starts_a_new_clock`.
- `test_no_run_given_keeps_the_held_start_and_names_no_run`: today's rule without an id.
- `test_a_failed_record_keeps_the_start_of_the_update_whatever_its_run`.
- `test_a_record_with_a_run_keeps_its_format_and_a_key_unknown_to_read_passes`.
- `test_the_command_writes_the_run_and_a_new_one_starts_a_new_clock`: through `main`.
- `test_a_new_update_after_a_killed_one_runs_and_is_not_stalled`: the doctor's row is `warn`
  (running), not `fail`, past the stale limit.

packages/moxi/tests/test_place.py
- `test_a_ledger_read_refused_once_on_windows_is_read_again` (`status`, `targets`).
- `test_a_ledger_read_refused_throughout_on_windows_raises_after_the_bound`: a clock the test
  holds; raised once it reaches `REPLACE_RETRY`.
- `test_a_ledger_read_refused_elsewhere_raises_at_the_first`.
- `test_a_missing_ledger_is_still_empty_with_the_windows_retry`.

packages/moxi/tests/test_doctor_run.py, test_store_claim.py: as above (changed, not added;
the execve test now has two ids, `[execve]` and `[execv]`).

packages/repo/tests/test_committer.py
- `test_a_lone_candidate_deleted_between_status_and_add_reads_clean`: a refusal whose path
  is gone on the second read is no failure.
- `test_tracked_paths_behind_a_link_leave_the_index_and_nothing_on_disk_changes`: three
  tracked files, folder replaced by a link to a folder with files of the same names, plus an
  edit: `committed`; the edit and the link (mode 120000) in the commit; the three out of
  `HEAD` and the index, named; a listing with contents of the repo (`.git` aside) and the far
  folder is identical before and after; status is clean.
- `test_a_link_above_the_direct_parent_counts`.
- `test_a_tracked_dir_merely_missing_is_a_plain_deletion`: committed as deletions, nothing
  named.
- `test_a_parent_that_cannot_be_read_is_never_taken_for_a_link`: an `lstat` stand-in that
  raises; no path is named as behind a link; git's own refusal names them; disk unchanged.
- `test_paths_behind_a_link_stay_named_until_it_is_a_dir_again`: the state's `behind_link`
  after the pass and after a `clean` second pass; once the folder is back with its files
  they are committed again and the entry is gone.
- `test_the_state_of_many_paths_behind_a_link_names_a_few_and_counts`: 12 paths, 5 named.
- `test_a_dropped_added_file_holds_back_the_paths_behind_a_link_with_the_link`.
- `test_a_batch_that_runs_out_of_time_is_named_and_the_others_commit`: batch size 2, a
  stand-in add for the middle batch raises the timeout and leaves the index lock; the others
  commit, its paths are named; the next pass commits them.
- `test_a_path_git_refuses_costs_only_itself_not_its_batch`: one refused path named, its
  batch's other paths committed, in a bounded number of adds.
- `test_every_batch_failing_is_an_error`.
- `test_a_pass_adds_up_to_its_bound_and_the_next_takes_the_rest`.
- `test_a_batch_is_cut_by_bytes_too`.

packages/repo/tests/test_doctor.py
- `test_paths_behind_a_link_are_shown_at_once_until_it_is_a_dir_again`: 12 paths behind a
  link; after a `clean` second pass the row is shown at once (no hour), names 5 and "7 more";
  the "left out" row stays empty; gone once the folder is back.

## Suites (whole suite of each touched package, once; `-n 4`, umask 022, as a plain user)

| package | passed | failed | skipped | wall |
|---|---|---|---|---|
| packages/moxi | 6439 | 0 | 185 | 136 s |
| packages/repo | 779 | 1 | 28 | 210 s |
| packages/notes (unchanged) | 1001 | 0 | 8 | 26 s |

- repo's one failure, `tests/test_cost.py::test_the_runner_imports_only_its_own_two_modules_and_the_standard_library`,
  is this sandbox's: the system Python's `sitecustomize.py` loads Ubuntu's
  `apport_python_hook` into the child interpreter the test reads. It also failed in the
  first run, before the last changes; nothing here touches the runner's imports.
- notes: a first whole run, made while the static check ran beside it, had one failure,
  `tests/test_listener.py::test_the_start_line_costs_under_its_budget_at_the_95th_percentile`
  (a timing budget, under the CPU load of that check): 1000 passed, 1 failed, 8 skipped,
  33 s. Alone it passed (10.5 s), and the whole suite run again alone gave the counts above.

## Five runs under `-n 2`

- moxi, the doctor-run cases of both mended tests, both execve cases and the four ledger
  tests (15 tests): 15 passed in each of 5 runs (1.06 to 1.22 s).
- repo, the new committer and doctor tests and the kept second-try test (18 tests), on the
  final code: 18 passed in each of 5 runs (14.6 to 18.9 s).

## Hand run: 40,000 new files and a tracked folder replaced by a link

In a fresh temporary folder: a repo with `notes/dir/{a,b,c}.md` tracked, then `notes/dir`
replaced by a link to a folder outside the repo holding `a.md`, `b.md`, `c.md` of other
content, and 40,000 new small files under `notes/bulk/` (40 folders of 1000). One spec,
`paths=("notes",)`, run pass after pass until a pass was not `committed`:

| pass | time | status | committed | named | detail |
|---|---|---|---|---|---|
| 1 | 1.8 s | committed | 10,003 (3 removals + 10,000 new) | 3: `notes/dir/{a,b,c}.md`, "removed from the index: its folder notes/dir is now a link" | 30001 more paths wait for the next pass |
| 2 | 2.3 s | committed | 10,000 | 0 | 20001 more paths wait |
| 3 | 3.0 s | committed | 10,000 | 0 | 10001 more paths wait |
| 4 | 3.8 s | committed | 10,000 | 0 | 1 more path waits |
| 5 | 0.3 s | committed | 1 (the link `notes/dir`) | 0 | |
| 6 | 0.1 s | clean | 0 | 0 | |

Five committing passes. After them `HEAD` holds 40,002 paths, none under `notes/dir/`,
`notes/dir` as a link (mode 120000); `git status --porcelain` is empty; the state keeps
`behind_link: {"notes/dir": {"count": 3, "paths": [the three], "since": ...}}`.

Disk: a listing of every file, folder and link under the repo (`.git` aside) and the far
folder, each file with its SHA-256 and each link with its target, before the first pass and
after the last: 40,047 entries each, identical; the listing's own SHA-256 was
`ca4f0db109b32edb54e54841fb951b30232da0d31a3a72b12643052186680e4d` before and after. The far
folder's files kept their digests (`a.md` 1fa4ccc5..., `b.md` 2971b9e0..., `c.md` d36b9894...).

## Static checks

- `uv run --locked moxi-dev check --static`: first run, `names fail`: MX3 refused `folder`
  as a code name in the new code and tests. Renamed (`link_dir`, `parent_dir`, `seen_dirs`,
  `tracked_dir`, test names with `dir`). Second run: every step passes, exit 0.
- `uv run --locked moxi-dev check --only lint`: `lint fail (moxi-dev)` from deptry's known
  `DEP001 '_wmi'` in `packages/moxi-dev/tests/test_kit.py` only; every other package passes.

## Scan

`moxi publishing scan --ci --rev HEAD --from 87d4d69cde5770602a1775846aa4f6ce2ec0c346 .` on
the build commit: exit 0, no findings (its only output was uv's two deprecation warnings on
the sandbox's TLS setting). Run again after this report's commit before the push. A read of
the diff found no home path, machine name, user name, token or key.

## Decisions

1. Names: the key is `run`, the option `--run`, the keyword `run`. A failed record keeps the
   run it was given too. Minor; forecloses nothing.
2. Batch and pass bounds, as constants in `committer.py`: 1000 paths and 64 MiB a batch,
   30 s an add (git's default), 10,000 paths and 120 s a pass, 32 halving adds a pass.
   Reasons: the snapshot repo that stalled staged 40,868 files in more than 30 s, so at least about
   0.75 ms a file there; 1000 files is then about a second, far under 30 s even on a disk
   ten times slower. The byte cut is needed because `git add` hashes and compresses each
   file: at a slow 20 to 50 MB/s, 64 MiB stays a few seconds; a file larger than it is a
   batch of its own (the spec's `max_bytes`, 10 MiB by default, caps one file anyway). The
   pass bound in paths keeps what follows staging bounded too (notes' prepare reads every
   staged blob, the hooks and the commit scale with the count), and 120 s keeps a pass
   short beside its timer. Major in effect: a change of more than 10,000 paths now lands as
   several commits over several passes (with notes' interval, one per interval) where a
   single pass committed it before. Tunable; forecloses nothing.
3. Paths a pass does not reach (the pass bound) are counted in the detail, not named in
   `left`, so neither the result nor the state holds tens of thousands of entries; the
   doctor's existing "changed paths waiting" row covers them if passes stall. Minor.
4. The second try re-tries only the refused batches' paths on the same own index, rather
   than restaging everything on a new index. Minor.
5. The error when every batch fails reads `git add failed for every batch: <reason>` (was
   `git add failed twice: ...`); no test or caller pinned the old text. Minor.
6. Paths behind a link, in the state and the doctor: a separate state key, `behind_link`,
   one entry per folder with the first five paths and the count (not per path in `left`),
   kept while `lstat` still finds the folder a link; the doctor's row `behind a link` shows
   it at once, without the hour. A person makes the row go by making the folder a folder
   again (the next pass commits its files back) or by removing the link (the next
   conclusive pass drops the entry). Someone who keeps the link on purpose has no way to
   dismiss the row short of that; a dismissal would be a further change. Major in that
   respect; forecloses nothing.
7. The held-back rule in `_drop`, kept: when prepare drops an added file, the behind-link
   removals are held back with every other deletion (named `held back: an added file was
   dropped`), restored to the base in the own index; git's reset then also takes the link
   out (an index can't hold both `notes/dir` and `notes/dir/a.md`), so the committer holds
   the link back by name too, `held back: the tracked paths it replaced were held back`,
   rather than letting the hooks check misname it as dropped by a hook. That pass commits
   neither, records no `behind_link`, and the next pass meets the same as long as prepare
   keeps dropping an added file. Minor.
8. An unreadable parent goes to git as today; git refuses its paths, and the second try's
   halving names them with git's refusal while the rest commits (the old pass ended
   `error`). Here, staging the link itself took the refused paths out of the index too
   (git replaces entries under a path it adds as a file). Minor.
9. `CommitResult.left` names behind-link paths only when the commit landed. Minor.

## Deploy steps

None: no config, setting or store migration. The committer's state file gains the
`behind_link` key per spec; an older committer copies an entry it doesn't know forward
unchanged, so after a downgrade a stale entry could stay until the newer code runs again.

## Before the local checks

- Owed on Windows and macOS (changed test files): `packages/moxi/tests/test_source.py`,
  `packages/moxi/tests/test_place.py`, `packages/moxi/tests/test_doctor_run.py`,
  `packages/moxi/tests/test_store_claim.py`, `packages/repo/tests/test_committer.py`,
  `packages/repo/tests/test_doctor.py`. The two repo files are POSIX-only already
  (`pytestmark = POSIX_ONLY`), so the junction branch of the link check has no run on
  Windows yet; the execv case of the store-claim test is the one that matters there.
- The execve test's id is now parametrized (`[execve]`, `[execv]`).
- Known here and not from this change: repo's `test_cost` import test (Ubuntu's apport hook),
  deptry's `_wmi` finding, and notes' 95th-percentile start-line budget under load.
