effort: high

**Over 15 files: the build commit touches 17.** Fourteen are the ones the stage names: check.py, cli.py,
machine_text.py, pyproject.toml, README, CHANGELOG, .gitattributes, the two deleted files, and the
tests of check, check_e2e, cli, machine_text and precheck (precheck holds the record tests). Three
more test files list the static step names or the summary line word for word, and would fail without
the change: tests/test_pronouns.py and tests/test_times_check.py (a tuple of `_Steps` methods that
`monkeypatch.setattr` patches, and a method that no longer exists raises AttributeError) and
tests/test_stamp.py (a summary line with `renames none`). All of them are in packages/moxi-dev.

No interface number, dependency or version changed. The start commit had none of this already.

# moxi-dev: the check has no renames step, and the rename verb is gone

## Start commit

`84b0181b6eb9477526ca29402d796223a0e47676` (Merge branch 'notes-watcher-saves', 2026-12-24), on
origin/ci/queue-84b0181b6eb9-870. Branch `claude/cloud-rto-b1-rename-table-out`.

## What was built, file by file

- `packages/moxi-dev/src/moxi_dev/check.py`: `renames` is out of `STATIC_STEPS`, `static_step`'s
  table, `Result` and `Result.line()`. The method `renames`, `_renames_scan`, `RENAMES_SHOWN`, the
  `rename` import, the `--only renames` choice and its scanner are gone. `only()` now catches
  `(OSError, subprocess.SubprocessError)`, without `rename.RenameError`. The module docstring (step 2,
  the `--with-dependents` pick, the summary line, the run-after-failure list, `--static`, `--only`),
  `static()`'s docstring, the parser description and the `--static` help are corrected.
  `CHECK_TABLE` stays in the pick, and its comment and the docstring now say that no step reads the
  file, that it stays while open branches add rows to it, and that it goes once none does. Every other
  step keeps its order: tags, refs, names, ruff, release, pronouns, machine, times, reads.
- `packages/moxi-dev/src/moxi_dev/cli.py`: the `rename` verb is gone (from the parser and the
  dispatch).
- `packages/moxi-dev/src/moxi_dev/rename.py`: deleted. Its imports were all stdlib. Only check.py and
  cli.py used it, so nothing had to move.
- `packages/moxi-dev/tests/test_rename.py`: deleted.
- `packages/moxi-dev/src/moxi_dev/machine_text.py`: `RENAME_TABLE` stays, and its comment and the
  module docstring no longer say a tool rewrites from it.
- `packages/moxi-dev/pyproject.toml`: the wheel's `force-include` table (it held only this file) is
  gone, and `renames.tsv` is out of the sdist's `only-include`.
- `.gitattributes`: the `merge=union` line stays, with a comment that says no step or tool reads the
  file, why the line stays, and that both go once no open branch adds rows.
- `packages/moxi-dev/README.md`: the step out of the opening list; the `moxi-dev rename` bullet gone;
  the step's paragraph gone; the verb's whole section gone (from its usage line to "The tag check",
  83 lines); `--only renames` out of the `--only` list; the machine-text paragraph names the skipped
  file through `RENAME_TABLE`; the `--static` list and time (below).
- `packages/moxi-dev/CHANGELOG.md`, under Unreleased: one line for the step and one for the verb.
  They don't use the grep's phrases, so the grep below stays clean.
- `packages/moxi-dev/renames.tsv`: byte for byte as it was (9,647 lines).
- Tests: see the next section, plus the step-name tuples in test_machine_text.py (3), test_pronouns.py
  and test_times_check.py, and the result-line strings in test_check.py, test_check_e2e.py and
  test_stamp.py. `LINE` in test_check.py no longer has a `renames` field. The tests for CHECK_TABLE
  (`test_the_rename_table_picks_the_check_alone`, the pick table row) and for RENAME_TABLE (two
  machine-text scan tests) stay.

### Places I looked at for readers of the step's name or the result line

- `packages/moxi-dev/src/moxi_dev/precheck.py`: `plan` walks `check.STATIC_STEPS` (it now leaves out
  `static:renames`). `_execute` and `_bounded` take a step from a part id, and `run` refuses a part
  that isn't owed ("the tip does not owe pre-check part"), so `precheck run static:renames` exits 2
  with that line.
- `packages/moxi-dev/src/moxi_dev/passes.py`: `part_id`, `at` and `passed` read any `static:<step>`
  without a list of steps, so a record holding `static:renames` still reads.
- `packages/moxi-dev/src/moxi_dev/timed.py`, `timed_record.py`, `timed_show.py`: they don't name a
  static step or the result line.
- `tools/ci`, `tools/web`, `.github/workflows/*.yml`: nothing names the step or reads `renames` from
  the line.
- `packages/rounds/src`: nothing names the step. `settings.py:2086` gives `static:*` only as an
  example glob. `bookkeeping.py:10` lists "a renames list" as a generic example of a bookkeeping
  file. `packages/rounds/tests/test_project_settings.py:668` uses a made-up `pkg/*/renames.tsv` glob.
  I left all of these alone (they are outside the package, and the stage lets them stay).
- Root `CONTRIBUTING.md`, `README.md`, `.refs-allow`, `.residue-allow`, `.public-paths`: nothing.

## Tests added, and what each proves

- `tests/test_check_e2e.py::test_static_names_the_step_a_planted_finding_fails[None-0-pass-pass |
  ruff-1-fail-pass | machine-1-pass-fail]`: a real `check.main(["--static"])` on a two-package
  scratch workspace, with real ruff and the real machine-text step. On a clean tree it exits 0. With
  `def BadName()` planted it prints the `N802: ruff:` line, the line says `ruff fail`, and it exits 1.
  With `/home/bob/` planted in a shipped .md it prints the `machine text: home folder` line, the line
  says `machine fail`, and it exits 1. In all three, no `renames` appears anywhere in the output. The
  three lines (the commit id belongs to the test's own workspace):
  ```
  moxi-dev check: commit <id>+dirty | packages: none | lock not run | tags pass | refs pass | names pass | ruff pass | release pass | pronouns pass | machine pass | times pass | reads pass | stamps not run | web not run | sync not run | lint not run | no suites run | timed not run | durations none | temp not run | memory not run | total 0.0s | exit 0
  moxi-dev check: commit b6cd6d7739d5+dirty | packages: none | lock not run | tags pass | refs pass | names pass | ruff fail | release pass | pronouns pass | machine pass | times pass | reads pass | stamps not run | web not run | sync not run | lint not run | no suites run | timed not run | durations none | temp not run | memory not run | total 0.0s | exit 1
  moxi-dev check: commit <id>+dirty | packages: none | lock not run | tags pass | refs pass | names pass | ruff pass | release pass | pronouns pass | machine fail | times pass | reads pass | stamps not run | web not run | sync not run | lint not run | no suites run | timed not run | durations none | temp not run | memory not run | total 0.0s | exit 1
  ```
  (The ruff line is copied from a run's output. The clean and machine lines are the forms the test
  asserts, with the same fields.) Exit codes are as before: a ruff or machine-text finding exits 1,
  and a clean tree exits 0.
- `tests/test_check.py::test_a_table_row_the_tree_does_not_follow_fails_no_step`: `CHECK_TABLE` holds
  a row that the tree breaks (`old` still in use). `--static` passes, its line has no `renames` and
  matches `LINE`, nothing prints `renames`, and the file is not written.
- `tests/test_check.py::test_only_takes_no_renames_step`: `check.main(["--only", "renames"])` is a
  usage error, exit 2, with "invalid choice: 'renames'".
- `tests/test_cli.py::test_an_unknown_verb_is_a_usage_error[rename|nope]`: `moxi-dev rename` is a
  usage error, exit 2, the same as an unknown word.
- `tests/test_precheck.py::test_a_recorded_part_for_a_step_the_check_has_not_still_reads_and_is_not_owed[ok | failed | cut]`:
  a handed record that holds a `static:renames` part, passing or failing or cut, beside passes of
  every current part. The plan owes nothing, `show` reads it as passed, and `run static:renames`
  refuses with "does not owe".
- `tests/test_precheck.py::test_a_plan_with_a_step_the_record_has_no_part_for_owes_that_step`: a
  record made by the new plan, read by a plan whose step list still holds `renames`, owes
  `static:renames` alone and doesn't fail on the record. This stands in for an older moxi-dev: its
  plan walks its own `STATIC_STEPS` the same way, so it asks for the step again.

Five runs under `-n 2` of the 11 new test items (the e2e one starts real `uv lock`, ruff and git
processes): `11 passed` each time, in 1.47 s, 10.00 s, 19.74 s, 1.59 s and 1.72 s.

## Suites run (as an ordinary user, umask 022, UV_PYTHON=3.12, under tini)

- packages/moxi-dev, whole suite, at the final build commit: **2798 passed, 17 skipped, 0 failed**,
  98.2 s (100 s wall). An earlier full run before the last README edit gave the same result. The 17
  skips are platform skips (Windows or case-insensitive file systems: 15) and one that needs node and
  `npm ci` (test_stamp.py:341). There are no browser tests in this package.
- tests/test_check.py, test_check_e2e.py, test_cli.py and test_machine_text.py: 775 passed, 18.4 s.
- tests/test_precheck.py, test_pronouns.py, test_times_check.py and test_stamp.py: 193 passed,
  2 skipped, 19.9 s.
- `uv run --locked moxi-dev check --static` from the root at the build commit: exit 0, every step
  `pass` (line below).
- `uv run --locked moxi-dev check --only lint` from the root: exit 1, `lint fail (moxi-dev)`. The only
  finding is the known `DEP001 '_wmi'` in tests/test_kit.py:960, which is not from this change. Every
  other package passed.
- `uv run --locked moxi-dev rename --dry-run` exits 2 ("invalid choice: 'rename'"), and
  `uv run --locked moxi-dev check --only renames` exits 2 ("invalid choice: 'renames'").

## Packaging

`uv build --package moxi-dev` built `moxi_dev-0.1.2.tar.gz` and `moxi_dev-0.1.2-py3-none-any.whl`.
Neither lists any entry containing `renames`, or `rename.py`. I installed the wheel into a throwaway
`uv venv --python 3.12`, and `moxi-dev --help` exited 0 there, listing cap, check, contract, new,
precheck, shots, stamp and timed. A wheel built from the unpacked sdist succeeded and doesn't hold
the file either. The release step passes in `check --static`.

## Merge of a branch that adds rows

In a scratch clone, a branch `rows` from the start commit appended two `keep` rows to
`packages/moxi-dev/renames.tsv`. Merging `rows` into the build commit: "Merge made by the 'ort'
strategy", 2 insertions, no conflict, and the table ends with the two rows (9,649 lines). Merging the
build into `rows` was also clean (ort, 17 files), and the two merge results have identical trees.
Only one side touched the table, so git took it without the union driver. The `merge=union` line
stays for two branches that both add rows.

## Time and memory of `moxi-dev check --static`

`/usr/bin/time -v uv run --locked moxi-dev check --static`, from the root, one run after the other,
with nothing else running. The machine has 4 CPUs and 15 GiB. The peak is the largest single process
(`Maximum resident set size`, the largest RSS of any process in the tree), not the sum.

| | wall | peak RSS | check's own total |
|---|---|---|---|
| start commit 84b0181b6eb9 | 7:40.05 (460 s) | 4,196,520 KB (4.0 GiB) | 459.4 s, exit 0, `renames pass` |
| build commit | 4:04.14 (244 s) | 129,316 KB (126 MiB) | 240.7 s, exit 0 |

The run at the build commit includes uv rebuilding the workspace's editable packages (28 "Building"
lines, a few seconds). A run before the commit, on the same code, took 3:39.20 with a 129,164 KB
peak (215.8 s total).

Result line at the build commit:
```
moxi-dev check: commit 74529619129a | packages: none | lock not run | tags pass | refs pass | names pass | ruff pass | release pass | pronouns pass | machine pass | times pass | reads pass | stamps not run | web not run | sync not run | lint not run | no suites run | timed not run | durations none | temp not run | memory not run | total 240.7s | exit 0
```
(74529619129a was the build commit before the README's time was amended. The code is the same in the
final commit.)

The README now says `--static` takes "about 220 to 240 s on this repository with four CPUs". This is
a **minor decision**. The README said 80 to 140 s, but this sandbox ran the start commit in 460 s, so
it is 3 to 5 times slower than the machine those numbers came from. On that machine the new time
should be about 40 to 65 s. The lead may want to put a time from their own machine there. It
forecloses nothing. The README gives no time for the whole check with every suite, so nothing else
had to change.

## The final grep

`git grep -nE "rename table|renames step|renames\.tsv|moxi-dev rename"` at the build commit:
```
.gitattributes:55:packages/moxi-dev/renames.tsv merge=union
packages/moxi-dev/CHANGELOG.md:27:- The renames step lets each reading of the tree go before it builds the next, so a
packages/moxi-dev/CHANGELOG.md:427:- Git merges `renames.tsv` by keeping both sides' lines (`merge=union` in the root
packages/moxi-dev/CHANGELOG.md:429:  `moxi-dev rename` and the check's renames step read the rows in whatever order the
packages/moxi-dev/CHANGELOG.md:435:- The renames step looks for a row's leftovers only where a use could reach what it
packages/moxi-dev/CHANGELOG.md:561:  to its rename table alone, which picks `moxi-dev`. A root path a package's tests read
packages/moxi-dev/CHANGELOG.md:599:- `moxi-dev check` has a renames step, after the Ruff check: it fails when the tree is
packages/moxi-dev/CHANGELOG.md:600:  not settled under `renames.tsv` (a row still to apply, a leftover or a row the script
packages/moxi-dev/CHANGELOG.md:610:- `moxi-dev rename` reads a row whose file is not in the tree as dead: it applies nothing,
packages/moxi-dev/CHANGELOG.md:649:- `moxi-dev rename` can apply a real table: it is fast; reads tests, conftest and
packages/moxi-dev/CHANGELOG.md:660:- `moxi-dev rename` refuses, before writing, a row whose edit would change what a token
packages/moxi-dev/CHANGELOG.md:667:- `renames.tsv` holds this release's renames.
packages/moxi-dev/CHANGELOG.md:674:- `moxi-dev rename` applies the tab-separated identifier rename table, preserves
packages/moxi-dev/src/moxi_dev/check.py:554:CHECK_TABLE = "packages/moxi-dev/renames.tsv"
packages/moxi-dev/src/moxi_dev/machine_text.py:206:RENAME_TABLE = "packages/moxi-dev/renames.tsv"
packages/moxi-dev/tests/test_check.py:482:    commit_file(dev_repo, "packages/moxi-dev/renames.tsv", "a\tb\n")
packages/moxi-dev/tests/test_check.py:695:    (["packages/moxi-dev/renames.tsv"], ["moxi-dev"], ["moxi-dev"]),
packages/moxi-dev/tests/test_machine_text.py:420:    "packages/a/web/package-lock.json", "packages/moxi-dev/renames.tsv", ".residue-allow",
packages/moxi-dev/tests/test_machine_text.py:582:                "packages/moxi-dev/renames.tsv", ".residue-allow", ".refs-allow",
packages/rounds/tests/test_project_settings.py:668:        'drift_ignore = ["docs/ledger.tsv", "*.rows", "pkg/*/renames.tsv"]')) is None
```
Each of these is a place from point 3, an old CHANGELOG line, or the made-up glob in rounds' tests.

## Finds and decisions

- **New find (minor):** CHANGELOG.md:27, an *Unreleased* line an earlier change added ("The renames
  step lets each reading of the tree go before it builds the next..."), describes the step this
  change removes. CONTRIBUTING says to change no CHANGELOG line you didn't add, so I left it. At
  release it would stand beside this change's line saying the step is gone. The lead may want to
  drop it.
- **Minor:** the README's `--static` time is this sandbox's (see above).
- **Minor:** the CHANGELOG lines say "the identifier table" rather than the file's name, so that the
  final grep shows only the places of point 3 and old lines.
- **Minor:** the new e2e test writes `/home/bob/notes` into a scratch workspace's shipped `.md` to
  plant a machine-text finding. The machine-text step lets a test's made-up home folder pass, and
  test_machine_text.py already uses `/home/bob`.
- None of these forecloses anything.

## Failures and their causes

- One failure during the build, in my own new e2e test: it expected `bad.py:1:5:`, but the check
  prints `bad.py:1:`. I fixed the assertion. Nothing else failed.
- `check --only lint` exits 1 on deptry's `_wmi` in tests/test_kit.py, which is known in this
  sandbox and not from this change.

## Owed

- tests/test_check.py, tests/test_check_e2e.py, tests/test_cli.py, tests/test_machine_text.py,
  tests/test_precheck.py, tests/test_pronouns.py, tests/test_times_check.py and tests/test_stamp.py,
  on Windows and macOS.

## Deploy steps for the lead

None: no config, setting or store migration. After this lands, a local `uv sync` rebuilds moxi-dev
without the table in its wheel. Pre-check records that hold a `static:renames` part are read as they
are.

## The scan

`uv run --locked moxi publishing scan --ci --rev HEAD --from 84b0181b6eb9477526ca29402d796223a0e47676 .`
over both commits (the build commit and this report's): **exit 0**. It printed no line of its own;
the only output was uv's build and install lines. After the scan's first run I added this section
and ran the scan again on the amended report commit: exit 0 again, also with no output of its own.
I also read the diff myself. It has no home path but the test's made-up `/home/bob`, and no
machine name, user name, email, token or key.
