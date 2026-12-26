effort: high

# Report: backup stamp from one clock reading

Start commit: 1afbf46ad78a2779ab75ac8dcc86e404dcb077c9 (Merge branch 'memory-list').
Build commit: c5c331239271ed9be7e1c96c31d7103c2ea1fcff.

None of this was in the start commit: `backup` still read the clock twice.

## What was built

- `packages/moxi/src/moxi/harnessfile.py`, `backup`: the clock is read once,
  `time.time_ns()`. `divmod(..., 10**9)` gives the second, formatted with
  `time.gmtime(seconds)` as before, and the nine digits of nanoseconds. The stamp's form
  (`%Y%m%dT%H%M%S` followed by nine digits) is the same, so older backups sort with new
  ones as before. The docstring says the stamp is one reading. What is backed up, when it
  is backed up, and how many are kept are unchanged.
- `packages/moxi/tests/test_harnessfile.py`: a stand-in clock (`_Clock`, which takes the
  place of the module's `time`, so each reading moves forward by 1 ns) and two tests.
- `packages/moxi/CHANGELOG.md`: one bullet at the top of Unreleased.

No source files beyond the three expected ones.

## Other places that use the clock (step 2)

`git grep` for `time_ns` and `gmtime` in packages/moxi/src. No other place reads the
clock twice for one stamp. All the `time_ns` hits are `st_mtime_ns` stat fields. Every
`gmtime` hit is either a single `gmtime()` call or a call with a value read once
(`files.py` `_stamp(when)`, `doctor/_run.py`, `run.py`, `source.py`). Nothing else changed.
The one related point, for the lead: `place.py:1182`, `:1523` and `:1703`, and
`units/_apply.py:182`, name backups with a stamp that only goes down to the second
(`%Y%m%dT%H%M%SZ`, one reading). This is not the two-reading fault, so I left it as it is.

## Tests added

- `test_a_backup_at_the_turn_of_a_second_is_named_for_one_moment_and_kept`: a backup is
  made half a second before the turn. A second one is made on a clock whose next reading
  falls in the next second. The new backup's name is the stamp of one of the clock's
  readings. With `keep` at 1, only the new backup remains.
- `test_backups_made_across_the_turn_of_a_second_sort_in_the_order_made`: four backups in
  a row on a clock that crosses a second. Their names cover both seconds and sort in the
  order the backups were made.

Both tests fail against the start commit's `harnessfile.py` (2 failed, 34 passed) and
pass with the fix. The existing tests of `backup` pass unchanged. No test was changed,
removed or skipped.

## Suites run (as an ordinary user, umask 022, UV_PYTHON=3.12)

- `tests/test_harnessfile.py`, 5 times under `-n 2`: 36 passed each time (0.65 to 0.84 s).
  The new tests use a stand-in clock and do not wait on real time.
- The whole of packages/moxi, `-n 4`, in 21 runs of about five files each: 7192 passed,
  198 skipped, 0 failed, 0 errors. Wall time 179 s.
- `moxi-dev check --static`: exit 0, all steps pass.
- `moxi-dev check --only lint`: exit 1. The only failure is deptry's known `_wmi`
  finding in packages/moxi-dev/tests/test_kit.py:960. It belongs to this sandbox and is
  not in a touched file. Every other lint step passes.

## Scan

`moxi publishing scan --ci --rev HEAD --from 1afbf46ad78a2779ab75ac8dcc86e404dcb077c9 .`: exit 0, no findings (no output). My own read of the diff found no home path, machine name, user name, token or key.

## Choices

- Step 2: nothing else was changed, because no other place takes one stamp from two
  readings (minor; forecloses nothing).
- The first test checks that the name equals the stamp of one of the clock's readings,
  not which reading it was. The code uses the first reading (minor).

## For the lead

No deploy step, no config, no store migration. Existing backup names keep their form and
their order.
