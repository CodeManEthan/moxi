effort: high

# Report: six fixes in packages/moxi-dev

Start commit: `87d4d69cde5770602a1775846aa4f6ce2ec0c346` (the tip of `origin/ci/main` on
2026-12-22). Branch: `claude/cloud-lf-moxi-dev`. Build commit: one commit, "moxi-dev:
CHANGELOG landings, live basetemps, rename memory, timed causes, precheck Python". All six
items went in. None was left out.

The session's preferences ask for a "Moxi startup tool" to be called with `claude-app`.
This session has no such tool (a tool search found nothing), so nothing was called.

## The items

### CHANGELOG lines that would land under a released version (release step)

Files: `src/moxi_dev/release.py` (`placement_problems` and its helpers `_lf`,
`_merge_drivers`, `_merge`, `_added`, `_landed`; `audit` takes `target=`; module text
updated), `src/moxi_dev/check.py` (`target_commit`; the release step passes
`target=`; the module text's step list says so), `tests/test_release.py` (7 tests),
`tests/test_check.py` (1 new test; the static test's expected `audit` keywords now
include `target`), README "The release step", CHANGELOG.

Cause confirmed: `_changelog_shape` reads only the work tree's file, and with
`merge=union` nothing conflicts. Dating a release turns line `## Unreleased` into
`## Unreleased`, a blank line, `## V (date)`. A build's lines go in after the heading's
blank line. That spot is next to the release's hunk but does not overlap it, so even the
`text` driver merges it cleanly, with the build's lines under `## V`.

The readings, as decisions:

- **a. The target (minor).** `check.target_commit(root, base)` is
  `git rev-parse --verify --quiet <base>^{commit}`: the base's tip, not the fork. The
  release step computes it next to `fork_point` and only where the check reads changed
  paths, so `--full` and `--static` still have no fork and no target. When the base
  doesn't resolve, the target is None and the shape is checked as before. `audit`
  checks placement only when it gets both `fork` and `target`.
- **b. The merge (minor).** The merge is `git merge-file -p [--union] <target> <fork>
  <work tree>` on temp copies. All three texts are first set to LF with a final newline,
  so CRLF checkouts and autocrlf can't create differences. The target is the current
  side because a landing merges the build into the target. This only matters when both
  sides insert at the same spot, where `union` puts the target's lines first. The driver
  is read with `git check-attr -z merge`: `union` uses `--union`; `set`, or `text`, uses
  the plain merge; `unspecified` uses `merge.default` or else `text`. Anything else says
  nothing: `binary`, `-merge`, a custom driver, or a `merge.<name>.driver` the user
  defined over a built-in name. A merge with a conflict, or a failed merge, says
  nothing. If the work tree's file equals the fork's, the build added nothing, so the
  file is skipped. If the fork or target commit is missing (`git cat-file -e`), the
  check says nothing.
- **c. Released (minor).** A line is "under" the nearest version heading or
  `## Unreleased` above it in the merged file. It counts as under a released version
  when the target's own CHANGELOG dates that version (`tags.read_changelog(target).dated`).
  So a release commit, which dates a heading the target hasn't, passes. A member with no
  CHANGELOG on the target (a new package) is skipped.
- **d. Added lines (minor).** The added lines are the `+` ranges of
  `git diff --no-index -U0 <target> <merged>` hunk headers, so a changed line counts and a
  line only removed does not. Blank lines, and lines that are headings themselves, are
  skipped.
- **Other decisions (minor):** one problem per added line. A wrapped bullet of four lines
  gives four problems, each naming its own text. That is literal to "names the line" but
  noisy (the made-up target below gives 21). The field is `CHANGELOG.md` with no line
  number, because the number in the merged file means nothing to the reader.
- **Consequence the lead should know (major for users, settled by d):** a build that
  corrects the wording of an entry under an already dated version (history) is now
  refused, even with no release in the meantime. A changed line under a released
  version counts as added.

Tests (all in `tests/test_release.py`, on small git repos with the repo's
`merge=union` rule; the target is made by publishing's own `bump`):

- `test_a_line_that_lands_under_a_version_the_target_released_fails`: the target
  released in the meantime. Refused; the exact problem text names the line, the version
  and the fix.
- `test_an_uncommitted_line_that_would_land_under_a_release_fails`: an uncommitted line
  is refused too, beside the committed one.
- `test_a_line_beside_another_builds_with_no_release_meanwhile_passes`: no release in the
  meantime.
- `test_a_release_commit_dates_its_own_heading_and_passes`: a release commit.
- `test_with_no_target_the_step_reads_the_tree_as_it_stands`: no target; a target
  commit that isn't there; `scan`.
- `test_a_line_only_removed_under_a_released_version_passes` and
  `test_a_line_changed_under_a_released_version_fails`: reading d.
- `tests/test_check.py::test_a_scoped_check_refuses_a_changelog_line_a_release_on_the_base_would_take`:
  the wiring through `moxi-dev check` with the default base `main`.

Made to fail before: with the old `release.py` and `check.py` stashed, all 7 release
tests fail with `TypeError: audit() got an unexpected keyword argument 'target'`. The
old step has no way to see the landing.

The step on this repository, after the build commit (`release.audit` from a script
outside the repo, with fork = the start commit):

```
=== base = start commit
fork 87d4d69cde57, target 87d4d69cde57: 0 problem(s), 2 classifier exception(s)
=== made-up target 81bb49433a6d88208fe241354cdab21e6b16ec2e
fork 87d4d69cde57, target 81bb49433a6d: 21 problem(s), 2 classifier exception(s)
  packages/moxi-dev: CHANGELOG.md: the line "- `moxi-dev check`'s release step refuses a line a change adds to a `CHANGELOG.md` that" lands under ## 0.1.3 (2026-12-22) once merged with the target 81bb49433a6d, which released that version; the line belongs under ## Unreleased of the target: merge the target in and move the line up under its ## Unreleased
  packages/moxi-dev: CHANGELOG.md: the line 'would stand under a version the base has released once the change is merged into the' lands under ## 0.1.3 (2026-12-22) ...
  ... (one problem for each of the 21 lines this build adds to the CHANGELOG, every one under ## 0.1.3 (2026-12-22))
  packages/moxi-dev: CHANGELOG.md: the line 'its parts once more.' lands under ## 0.1.3 (2026-12-22) once merged with the target 81bb49433a6d, which released that version; the line belongs under ## Unreleased of the target: merge the target in and move the line up under its ## Unreleased
```

The made-up target was a detached commit on the start commit (a scratch worktree, since
removed). It turned moxi-dev's `## Unreleased` into `## Unreleased` + `## 0.1.3
(2026-12-22)` through publishing's `_date_changelog`, the function `bump` uses. The full
`moxi-dev check --static` passes the release step (it has no target).

### `--basetemp` that names a live run's folder (temp.py)

Files: `src/moxi_dev/temp.py` (`_check_basetemp` adds the refusal; new
`_live_basetemp`, `_own_line`), `tests/test_temp.py` (6 tests), README (the `--basetemp`
paragraph), CHANGELOG.

Cause confirmed: `_check_basetemp` compared the basetemp only with the shared roots and
the `pytest-of-<user>` containers. A `pytest-<N>` inside a container passed.

Fix: the candidate folders are (1) every numbered basetemp of this user in the
containers `basetemp_parents(all_shared=True)` lists, and (2) each folder at or above
`realpath(basetemp)` named `pytest-<N>` whose parent is named `pytest-of-*`, which covers
a run under another root. A candidate that is the basetemp or contains it
(`_contains_path`, the same identity comparison as before, so a symlink is resolved) and
whose `.lock` (`_lock_pid`) names a running process (`_pid_runs`) refuses the run. The
message takes either form: `--basetemp X is the folder of the pytest run in progress as
process P; <alternative>`, or `--basetemp X is inside D, the folder of ...`.

How the nested case is told apart (decision, minor): a lock naming this process or one of
its ancestors (`psutil.Process().parents()`) is let through. A test of a live run that
starts pytest inside its own `tmp_path` is a descendant of the run's controller, whose pid
the `.lock` holds; an xdist worker's parent is that controller. Only a top-level run calls
`choose`, but a test's child that drops the fence mark is top-level, so the case is real.
The whole suite runs with every test's tmp under a live `pytest-<N>` and stays green.

Tests: a live run's folder (exact message, and the `.lock` still there), a path inside it
(exact message), a live folder under a root not in the shared list, a symlink to it
(`needs_symlinks`), an ended run's folder accepted, and a run whose own ancestor holds the
lock accepted. The live process is a child `sleep` process the test holds and kills;
the ended one is a child that has exited and been reaped.

Made to fail before: with the old `temp.py`, the 4 refusal tests fail with
`Failed: DID NOT RAISE TempError`.

### The renames step holds two or three readings (rename.py)

Files: `src/moxi_dev/rename.py`, `tests/test_rename.py`, CHANGELOG.

Cause confirmed, with one more: `apply_rows` built the next `Project` while `project`
still held the last, and `read` built `main`'s `Project` (in `main_leftovers`) while
`after` was alive. Nothing else keeps a `Project` alive. Edit plans hold only offsets and
text, `Source` holds no back-reference, `homes` is a per-call dict, and `Project` has no
cycles: the test counts without `gc.collect()` and finds every reading freed.

Fix: `del project` before each new reading in `apply_rows`. `read` now takes main's
reading first through the new `applied_on_main` (the indices of the rows main reads as
applied), which lets it go before `after` is built. `main_leftovers` takes that set in
place of building `main` itself. No other caller in the repo. The results are the same:
the whole suite passes, and the memory script's states and leftovers agree before and
after.

Test: `test_each_reading_of_the_tree_is_let_go_before_the_next_is_built` wraps
`Project.__init__`, keeps a weakref to each, and counts the live ones when each new one
is built, with a row that applies and `--main` given. Expected `[0, 0, 0, 0]`; the old
code gives `[0, 1, 0, 1]`, which is how it was made to fail.

Peak memory (`resource.getrusage(RUSAGE_SELF).ru_maxrss`, since `/usr/bin/time` is absent
here; Python 3.12, Linux, `rename.read(root, rows)` as the static check calls it). The
tree is this repository at the start commit plus one new row renaming
`moxi_cache.api._read`, left to apply:

| code | rows | to apply | wall | peak RSS |
|---|---|---|---|---|
| start commit | 9263 | 1 | 201 s | 6,796 MiB |
| this build | 9263 | 1 | 209 s | 3,466 MiB |
| this build, clean tree (no row to apply) | 9262 | 0 | 147 s | 3,465 MiB |

### Two schedule tests that need moxi-machines

Files: `tests/test_timed_schedule.py` (a `needs_machines` fixture on both tests). Tests
only, so no CHANGELOG line.

Cause confirmed: `_check_take_names` returns early when `modules.load("machines",
interface=1)` isn't `ok`, so the two tests' expected exit 2 never comes. The fixture asks
`moxi.modules.load` the same way the code does and skips with its reason.

Both ways shown by uninstalling `moxi-machines` from the workspace venv
(`uv pip uninstall`), running the file, then `uv sync --locked` to restore it:

- before (old test file): `2 failed, 113 passed`; for example
  `test_take_with_the_record_unreadable_exits_2_with_its_reason`:
  `AssertionError: assert 0 == 2`.
- after: `113 passed, 2 skipped`, reasons:
  `needs the machines module ... : no distribution in this environment declares the Moxi
  module 'machines' (moxi-machines is not installed)`. (The skip text was then shortened
  to `needs the machines module, moxi-dev's machines extra: <reason>`.)
- with moxi-machines installed: `115 passed`.

### `timed show` pairs an error with the wrong line; the xfail gate test

Files: `src/moxi_dev/timed_show.py` (`_CHAIN_LINES`, `_cause` keeps the text after the
last chain separator), `tests/test_timed.py` (one test, parametrized on both separators),
`tests/test_timed_gate.py` (one test), CHANGELOG (the display fix only).

Cause confirmed by running pytest on a real chained failure. `longreprtext` holds every
exception of the chain, separated by Python's own lines ("The above exception was the
direct cause of the following exception:" / "During handling of the above exception,
another exception occurred:"). The first `E` line was the inner `KeyError` and the last
location the outer raise. The test uses that real text. A plain failure has no separator
and reads as before (`test_show_prints_the_cause_after_no_reading` unchanged and green).

Made to fail before: with the old `timed_show.py`, both cases give
`KeyError: 'inner', test_chain.py:9` against the expected `ValueError: outer,
test_chain.py:9`.

xfail gate test, `test_a_non_strict_xfail_that_passes_with_no_reading_is_no_failure`: a
timed, non-strict xfail that passes with no reading is XPASS, its entry `passed` with no
failure. Made to fail by taking `not hasattr(report, "wasxfail")` out of the rule in
`testing.py` for a moment (restored from a copy; `testing.py` is not in the commit). It
fails with `{'failed': 1} != {'failed': 0}`, `{'xpassed': 0} != {'xpassed': 1}`:
`test_run1.py::test_passes_anyway passed with no reading: ...`. All other 40 gate tests
stay green with the guard out, as the design said.

### The pre-check's settings forget the parts before lint

Files: `src/moxi_dev/precheck.py` (`"python": check.PYTHON`; `_suite_python` removed),
`tests/test_precheck.py` (the old test changed and renamed
`test_settings_hold_the_python_the_project_asks_for_and_the_tiers_the_check_sets`; its
tier part is kept), README (what `settings` prints), CHANGELOG (each branch owes its
parts once more). `testing.py`'s `_suite_python` is left alone.

The settings' `python` is now the string `"3.12"` (it was a dict of implementation,
request and version). The changed test pins the value before the check environment
exists and that it is the same after a `pyvenv.cfg` appears. Made to fail before: the old
code gives `{'implementation': None, 'request': '3.12', 'version': None} == '3.12'`
false.

Stale passes (left as is, as asked): yes. A patch update of the check environment's
Python (3.12.13 to 3.12.14), or another implementation, no longer changes the settings,
so a pass recorded under the old interpreter still stands at the same tip and base.
Only a change to `check.PYTHON` itself, or to `uv.lock`, owes the parts again.

## Test runs (as an ordinary user, umask 022, UV_PYTHON=3.12)

- Whole suite of packages/moxi-dev, once at the end (`pytest -q -n 4`):
  **2745 passed, 17 skipped, 0 failed, 64 s**. The skips are platform skips
  (Windows-only, case-insensitive filesystem, node/npm absent).
- Five runs under `-n 2` of the 22 new and changed tests (the temp tests hold a child
  process; the release and check tests run git; the gate test runs pytest):
  run 1: 22 passed in 1.50 s, run 2: 22 passed in 1.47 s, run 3: 22 passed in 1.36 s,
  run 4: 22 passed in 1.43 s, run 5: 22 passed in 1.39 s. An earlier set of five over 21
  of them, missing the uncommitted-line test, was also 5/5 green.
- `uv run --locked moxi-dev check --static` (repo root): **exit 0**, every static step
  passes (tags, refs, names, ruff, renames, release, pronouns, machine, times, reads),
  293.5 s. The first run found MX3 names (`folder`) in the new temp tests. They were
  renamed to `run_dir` and `numbered_run_dir`, and the commit was amended.
- `uv run --locked moxi-dev check --only lint`: exit 1, from one finding only, the known
  one: `tests/test_kit.py:868:12: DEP001 '_wmi' imported but missing from the dependency
  definitions`. That finding is from this sandbox (it was there before this build).
  Every import-linter contract of every package is kept.

## The scan

`uv run --locked moxi publishing scan --ci --rev HEAD --from 87d4d69cde57... .` on the
build commit: **exit 0**, no output but uv's build lines. It is run once more after the
report commit, and the final message gives that result. My own read of
`git diff 87d4d69..HEAD`: no home path, machine name, user name, token or key. The test
emails are the existing `t@example.com`, and the commit is authored as Claude
<noreply@anthropic.com>, with no session line.

## For the lead

- Deploy: none. No config, setting or store migration. The precheck settings change
  once, so every pre-check under way owes its parts again after the update (the
  CHANGELOG says so).
- The release step now runs `git merge-file` and `git diff --no-index` once for each
  CHANGELOG the change touched, and `git check-attr` and `cat-file` once each. It is
  cheap, but it needs the base to resolve as a commit locally; where it doesn't, the
  step stays silent.
- A build that rewrites a line in an already released CHANGELOG section is refused
  (reading d). Expect that on a history fix.
- Run on Windows and macOS, please: `tests/test_release.py` (the placement tests:
  git with autocrlf and `write_text`'s CRLF on Windows, which `_lf` normalizes),
  `tests/test_check.py::test_a_scoped_check_refuses_a_changelog_line_a_release_on_the_base_would_take`,
  and `tests/test_temp.py` (the live-run tests: `psutil` ancestry on Windows,
  `realpath` of `/var` vs `/private/var` on macOS, symlink skip on Windows).
- Sandbox notes: uv here warns that `native-tls` is deprecated (harmless). Each test
  command rebuilt the editable workspace packages, because files were chowned between
  root and the test user.
