## Fix pass (scf-b3-f1)

Fix pass of stage B3 on `claude/cloud-build-scf-b3-f1`, in a cloud session, from the first
builder's branch at 903a38118 (on the lead's computer the same files are d55d39baab).
The fix is two commits: 045ddd3e3 (`rounds: preview a build's place without refreshing
usage`) holds all three findings, and ad4195728 (`rounds: reach usage in the place test
only where it is installed`) changes how one test reaches usage, because the lint step
refused the first form. Read the fix with `git diff 903a38118 ad4195728`. Every run below
was on this cloud session's Linux sandbox (4 cores, Python 3.12, a non-root user under
tini).

**The merge.** None. The brief's note says no merge of main, and this session's prompt
forbids fetching main. `moxi rounds merge-target` was not run (no round store here).

### Each finding

- **L1 (major), fixed.** Following the lead's ruling (rounds only, no new interface in
  usage): `build_place.week_of(table, *, pull, now)` and `where_now(..., pull, ...)` now
  take `pull` as a keyword the caller must give, and pass it to usage's `room(...,
  pull=pull)`. `of_stage`, which is the preview, passes `pull=False`. With that, usage runs
  no command reader, no Codex pull and no Claude reader, so no account is refreshed and no
  harness is started. A missing reading gives `here` with reason `unread`, and one too old
  gives `here` with `stale`. One docstring line in `week_of` says that a preview passes
  false and only a caller that places a build passes true. The module docstring says the
  same.
  The words: the preview's last line is now "Nothing is written to the round." Where the
  week was read, it adds "usage's own store of readings is opened as at any read of it."
  "Nothing was recorded" / "Nothing is recorded" / "records nothing" is gone from the
  output, the verb's help, the docstrings, README and CHANGELOG. The JSON's `recorded`
  field stays false, and the README now says it means nothing is written to the round.
  No change in packages/usage, and uv.lock is unchanged.
  Tests: `test_place_with_real_usage_reads_no_account_and_writes_nothing_to_the_round[none-unread]`
  and `[old-stale]` go through `moxi rounds place` with the real usage module, loaded at
  interface 12 as rounds loads it. The state is synthetic: a Claude account `backup` in
  usage's test-fenced config, and either no readings store or one holding a 7-day reading
  an hour old. Only cloud is stood in for. Usage's `_maybe_pull`, `_run_command_readers`
  and `_puller`, and `subprocess.Popen`, are replaced by functions that record the call
  and fail. The test asserts that none was called, that the round's log is the same byte
  for byte, and that the reason (`unread` or `stale`) is in the answer. Also new:
  `test_the_week_is_read_with_the_pull_its_caller_gives[False]` and `[True]`, which use
  the stand-in usage. The existing CLI test now asserts the preview passes `pull=False`
  and prints both new lines.
  Shown to fail without the fix: with `of_stage` passing `pull=True`, both real-usage
  cases and the existing CLI test fail.
- **L2 (minor), fixed.** The README's section "Where a build would be built" now opens
  by saying that this release previews placing and routes no build. Every build is still
  built here, and filling in `cloud_build` changes only what `moxi rounds place` says. Its
  lines read "would be built here". Line 5 says no command sets the mark yet, so the line
  holds for no build in this release. The Commands row calls the verb a preview that
  places no build. The CHANGELOG bullet says the same and that the mark to build here
  can't be set yet. The `usage` entry in module.py's optional modules now describes the
  preview and says nothing routes a build by it yet. No test is needed (docs only).
- **L3 (minor), fixed.** `cloud_build.wait_s` now takes only a finite positive number:
  `math.isfinite` is checked, and the refusal names the key ("is nan, not a finite number
  of seconds above 0"). Tests: three new cases of
  `test_a_bad_cloud_build_is_refused_naming_its_key` for `wait_s = nan`, `inf` and `-inf`.
  The nan and inf cases fail without the fix, and -inf was already refused as not above 0.
  The other number keys of the table: `week_stop` already refuses nan, inf and -inf (its
  `0 <= x <= 100` test is false for each), and three new cases pin that. `at_once` and
  `slices_max` take whole numbers only, and TOML has no non-finite integer, so they need
  no change. Outside this table, and so not changed: `cloud_check.wait_s` and
  `cloud_check.full_wait_s` (settings.py, the cloud_check checker) take any number above
  0, which looks like the same gap. That is for the lead to decide, not this pass.
- Decision M9 ends with the L1 fix. M1 to M8 stand as built.

No Citations rows moved (none in this tree). No switch was added, and there is no deploy
step.

### Decisions of this pass

1. `pull` is a required keyword on `week_of` and `where_now`, not one with a default, so
   every caller says which it wants. The tests' calls give `pull=False`.
2. The real-usage test reaches usage through `pytest.importorskip("moxi_usage.limits")`
   and `("moxi_usage.readings")`, and it skips where usage can't load at interface 12. A
   plain import failed `moxi-dev check --only lint` (deptry: undeclared dependency in
   tests/), and declaring usage in rounds' dev group would change uv.lock, which the note
   forbids. Cloud's tests reach turns the same way.
3. With no store there, the preview leaves usage's `readings.db` made: usage's own read
   path makes it. That is "opened as at any read of it", in line with the lead's ruling.

### Runs (all on this cloud sandbox, Linux)

- Changed and related files at the fix (`test_build_place.py`, `test_project_settings.py`,
  `test_module.py`, `test_unfenced.py`, `test_contract.py`, `test_keep_sorted.py`, -n 2):
  422 passed, 1 skipped. After the second commit, `test_build_place.py`,
  `test_contract.py` and `test_unfenced.py`: 122 passed.
- Rounds' whole suite at 045ddd3e3 (-n 2): 12,859 passed, 68 failed, 6 skipped in 26 min
  24 s. All 68 failures are in `tests/test_rule.py` (`unrecognized arguments: Q1`), the
  same set the first builder found red at the base 3508609f1 as well. None is this
  pass's.
- Rounds' browser tests (`-m browser`, Chromium, -n 2), at ad4195728:
  `test_browser_page.py` 128 passed in 5 min 53 s; the other seven browser files (acts,
  answers, home_feed, home_pins, home_questions, round, rounds) 100 passed in 4 min 22 s.
- `moxi-dev check --only lint packages/rounds`: pass (import rules, deptry), after the
  second commit. `--only names`: pass. ruff on the touched files: pass.
- `moxi-dev check --static` at 045ddd3e3: exit 1. refs, names, ruff, release, pronouns,
  times, reads and starts pass. tags and machine fail only on CLOUD-REPORT.md: the first
  builder's text at that commit (a home path and round pointers), and this report too,
  since it must name the findings by id. No code, test or doc file has a hit. The
  lead's process takes the report out of the tree.
- No test of this pass waits on time, a process or a socket, so no five repeats are owed.

## The cloud session

- The notes copy: /home/user/moxi-notes, beside the moxi checkout. It is 757 MB with its
  git folder and has 36,510 files (`find -type f`, `.git` included). How long its clone
  took can't be told from here: it was cloned before the first command.
- Read of it: notes/designs/starter-cloud-first/cloud-prompt-scf-b3-f1-fix.md,
  cloud-brief-scf-b3-f1-fix.md, verify-b3-scf-b3-vb1.md (whole) and b3-build.md (whole).
  Sent to but not there: the comms messages and logs the lead's note cites, and the
  helper scripts (vm-suite.sh, vm-static.sh, mini2-turn.sh), as the prompt says. I went on
  from the brief's text without them.
- Not done here that a builder on the lead's computer does, each in a line:
  - the rounds commands (claim, next, check, merge-target, finish, switch);
  - Windows (mini-2), macOS (mac-1), mini-1 and mac1-vm runs;
  - the commit step's `moxi repo rules` and its Commit-Check line (commits carry no
    trailers);
  - the module-shaping and commit skills (CONTRIBUTING.md was read in their place: a
    bool keyword-only parameter, units in names, the CHANGELOG at the top of Unreleased,
    no lock change);
  - Firefox and WebKit runs, and a render set.
- Installed or worked around: uv native-tls, a `checker` user, uv and the CA bundle
  copied, tini from apt (about 1 min); Playwright asks for Chromium revision 1248 and the
  sandbox has 1243, so it is linked under the 1248 names (under 1 min). Each `uv run` as
  checker rebuilt the workspace once after a chown (seconds). Long commands were moved to
  the background by the harness. A `sleep` that overran 120 s was too, which cost
  nothing.
- Times (UTC, 2026-12-30): first command 07:31:22; last push about 08:26 (this report's commit). Test and check
  runs took about 42 minutes of the wall time: the whole suite 26 min, browser
  about 10 min, the static check 3 min, short runs about 2 min. The static check ran
  beside the suite, not a pytest run.
- Tokens, taken at 2026-12-30 08:24:19 UTC from this session's transcript (each assistant
  message counted once): input_tokens 183, cache_read_input_tokens 12,432,739,
  cache_creation_input_tokens 143,263, output_tokens 40,492, in 96 requests.

## Hand-in

state: done
left: none
owed: rounds' browser tests in Firefox and WebKit: `uv run --locked python -m pytest packages/rounds -m browser --ui-browser firefox -n 2` and the same with `--ui-browser webkit`
owed: Windows run on mini-2 of the changed test file: `uv run --locked python -m pytest packages/rounds/tests/test_build_place.py packages/rounds/tests/test_project_settings.py packages/rounds/tests/test_module.py -n 2`
owed: macOS run on mac-1 of the same: `uv run --locked python -m pytest packages/rounds/tests/test_build_place.py packages/rounds/tests/test_project_settings.py packages/rounds/tests/test_module.py -n 2`
owed: the check at the tip: `moxi rounds check moxi/starter-cloud-first B3 --wait`

All three findings are fixed at ad4195728 on claude/cloud-build-scf-b3-f1. The 68 red
tests of test_rule.py are red at the base as well. No page's files changed, so no render
test is owed.
