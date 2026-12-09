# Cloud report: install source record (moxi.source)

## Start commit
`7b8491c9dd51f0e08a6d0833e2d9593ba053274f` (present after fetching the ci/ branches), branch
`claude/cloud-fic-b1-install-source`. Build commit: `7176ebe6f` (one commit, packages/moxi only).

## What was built
- `packages/moxi/src/moxi/source.py` (new, stdlib only): `FILE_NAME`, `FORMAT`, the states
  (`DONE`, `FAILED`, `UPDATING`), `GIT_TIMEOUT_S = 10.0`, `UPDATE_STALE_S = 600.0`,
  `SourceError`, `GitError`, `Behind(source, count, oldest_at)`; `record_path`, `read`,
  `carries(repo, commit, *, prefix=None)`, `behind_of(source)`, `behind(prefix=None)`,
  `workspace_paths(root)`, `source_of(root, *, repo, branch, paths)`, `default_update`,
  `build(...)`, `write(record, prefix=None)` (mkstemp beside the file, then `os.replace`) and
  `main` for `python -m moxi.source write --root ... [--repo] [--branch] [--paths ...]
  [--update] [--state]`. Git runs as `["git", "-C", repo, ...]`, no shell, with the timeout;
  paths compared after `resolve()` + `normcase`.
- `packages/moxi/src/moxi/doctor/_run.py`: `_check_source` after `_check_setup` in the run
  order; `source_row(now=None)` builds the `install source` row on module `moxi`; module
  docstring renumbered (install source is item 9; records 10 ... costs 18) and the section
  comments renumbered to match.
- `packages/moxi/src/moxi/cli.py`: `moxi version` prints `_source_lines()` after the modules.
- `packages/moxi/README.md`: the doctor bullet describes the row; `moxi version` bullet
  names the source line; a paragraph on writing the record and the API.
- `packages/moxi/CHANGELOG.md`: three Unreleased entries.

## Tests added (`packages/moxi/tests/test_source.py`, 30 tests, throwaway repos under tmp_path, git config isolated)
- read: no file -> None (and `behind()` empty); six malformed records each raise `SourceError` naming the file and the fault (bad JSON, not an object, unknown format, unknown state, updating without `since`, a source with no root).
- write: the record names the clone, its local origin as repo, `main`, HEAD, not dirty, and the workspace paths (globs expanded, `exclude` honoured, a dir with no pyproject skipped, plus pyproject.toml and uv.lock); no temp file left.
- dirty counts only changes under the paths; a URL origin makes repo the tree itself with branch `origin/main`; given repo/branch/paths are kept; a tree with no workspace records `.`; a root below the checkout top is refused; a non-checkout fails with exit 1 and writes nothing; `--repo/--branch/--paths` with two roots exit 2.
- updating/failed keep the last done sources and `at`, add `since`, and failed keeps the updating `since`; `write` refuses a malformed record.
- end to end: `python -m moxi.source write` run by a fresh venv's Python writes into that venv (`sys.prefix`).
- carries: true for the installed commit, false for a later upstream commit, false for another repo path, false while updating, false with no record; an unknown commit raises `GitError`.
- behind counts only commits touching the paths and gives the oldest commit time; a gone repo raises `GitError`.
- doctor row and version line: none with no record; ok/level text and `source main <sha9> (level)`; behind warn with the update line as fix and `(behind by 2)`; dirty warn; updating warn under 10 min, fail at 10 min and when failed; unreadable record fails; a git-unreadable repo is the worst source (warn); `_run.run(["moxi"])` holds one ok `install source` row on module moxi.

## Suites run (as an ordinary user, `-n 4`)
- packages/moxi full suite: 5577 passed, 163 skipped, 2 failed, 66 s (68 s wall).
  The 2 failures are `test_units_systemd.py::test_systemd_analyze_verifies_every_generated_file` and
  `::test_systemd_analyze_reads_the_path_line`: `systemd-analyze` prints "Failed to connect to
  system bus" because this container runs no systemd. Sandbox, not this change (untouched code).
- After a final whitespace fix: test_source + test_doctor_run + test_cli: 238 passed, 2 skipped.
- Five runs of test_source.py under `-n 2` (it starts git and a venv Python): 30 passed each time,
  1.80 s, 1.79 s, 8.22 s, 1.89 s, 1.77 s (the slow one is venv creation).
- Static: `moxi-dev check --only` refs, names, ruff, renames, pronouns, machine, times, lint: all clean
  (names first flagged two test names with "folder"/"environment", and renames a backticked
  `record` in a docstring; both reworded).

## Scan
First run (build commit then `f3aba3a99`): exit 3, one hit:
rule `session-link`, on line 30 of the build commit's message (the session trailer's URL)
("1 hit(s) a public repo can't hold"). The session-link trailer the cloud harness asks for is
refused by the repo's provenance rules, so the build commit was re-made without that line (now
`7176ebe6f`; `Co-Authored-By` kept, `[skip ci]` still last) and the report commit re-applied.
The second run's exit code is in the final message.

## Decisions the design left open
- Shown times go through `moxi.times` (repo rule 7), so the row reads "updated 2026-12-09 03:09"
  in the configured zone and the age as `times.duration` ("3h", not "3 h"). Minor.
- The dirty warning names the source root ("built from uncommitted changes in <root>"): the record
  holds `dirty` as a bool, so it can't name the package. Minor; adding dirty paths later is additive.
- `branch` when the origin is a URL is the remote-tracking name in the tree (`origin/main`), so
  `behind` reads it there (it is as fresh as the tree's last fetch). Local origin: the branch name
  there (`main`). No upstream: the current branch. Detached HEAD: refused unless `--branch`. Minor.
- `behind_of` uses one `git log --format=%ct <commit>..<branch> -- <paths>` call for both the count
  and the oldest time, not `rev-list --count` plus a second call. Minor.
- `root` must be the top of its checkout (paths are relative to it and used as pathspecs in the
  repo). Minor.
- Worst source order: git can't read > behind > dirty > level; one row only. `carries` counts only a
  `done` record (an updating one may hold mixed code). Updating/failed with no earlier record keep
  empty sources. `moxi version` shows "(an update is running)" / "(an update didn't finish)" and
  the git or record error when there is one. Minor.
- `--update` is not carried over from the previous record when omitted; the default line is used.
  Minor.
- No version bump: the repo bumps when another package needs the new API (e.g. 0.1.14 for archives).

## For the lead
- No config key, no setting, no deploy step in this stage. Nothing writes the record yet: the
  updater (a later stage) must call `python -m moxi.source write --state updating` before and
  `--state done`/`failed` after.
- `moxi-dev`'s `contract.CORE_MODULES` does not list `source` (changing moxi-dev was out of
  scope). A later stage whose package imports `moxi.source` must add it there, and to the
  moxi-dev test that lists the set (`tests/test_contract_rules.py`).
