# Build B1 of fixes-moxi-dev-3: the three small fixes of moxi-dev

Branch `claude/cloud-build-fxd3-b1`, from base f98e33c3c61ab2a45130863492833b8c5ff4bf83.
No slice had been committed on the branch since the base before this build.

## Slice 1 (B1): the fixes of small-fixes.md

Commits:

- 779eae346 `moxi-dev: shots counts a merge of the target as rounds does` (fix 2)
- 79d3f0594 `ci: give the launcher and cloud 1350 seconds on macOS` (fix 3)
- 00c427e94 `ci: the pick test reads macOS group-3's bound` (fix 3, a test it broke; see below)

### Fix 1, moxi-dev-lint-flags-wmi-import-in-test-kit-off-windows: left out, already made at the base

At the base, `packages/moxi-dev/tests/test_kit.py` has no plain `import _wmi` any more.
`test_a_test_process_makes_no_wmi_query_through_platform` (now line 1177) reaches it with
`_wmi = pytest.importorskip("_wmi")`. That change came in 95e0cd660 (`moxi-dev: say what a
part's run collected before the cut`, 2026-12-30), whose message says so. The base takes the
first of the two ways the fix offers ("reach _wmi in the test without a plain import").
What I checked here, on Linux with Python 3.12.3:

- `'_wmi' in sys.stdlib_module_names` is False, so deptry can't place a plain import here.
- A probe module run through the venv's deptry, in a scratch folder: `import _wmi` gives
  `DEP001 '_wmi' imported but missing from the dependency definitions`, and
  `pytest.importorskip("_wmi2")` gives nothing.
- `uv run --locked moxi-dev check --only lint` at the base passes for every package,
  moxi-dev's tests included.

Nothing was left to build, so it has no commit. Where a builder has a round store, the
fix goes back with `moxi rounds fix back moxi moxi-dev-lint-flags-wmi-import-in-test-kit-off-windows --reason "made at the base by 95e0cd660"`,
or the lead marks it as done. That is the lead's call.

### Fix 2, picture-set-after-a-merge-of-main-takes-in-mains-own-changes: made

`packages/moxi-dev/src/moxi_dev/shots.py`: `changed_since(root, rev)` now keeps a path only
if both of these hold:

- it differs between `rev` and HEAD (the old reading);
- some commit on HEAD's first-parent line since `rev` changed it on its own.

A commit's own change is its diff against its first parent. For a merge it is only the
paths where the merge also differs from each merged parent, which is the rule of
`render_step.own_change`. The new rule is the intersection with the old one, so on a line
with no merge the result is exactly the old one. If `rev` is not an ancestor of HEAD, it
reads every path between the two, as before. That case avoids a first-parent walk that
would reach the root. The two git reads share one refusal (`_refusal`), so the old
messages hold (`git diff nosuch HEAD`). The module doc, the README and the CHANGELOG say
how a merge is now counted.

Tests, in `packages/moxi-dev/tests/test_shots.py`:

- `test_a_merge_of_the_target_brings_in_none_of_the_targets_own_changes`: the build changes
  rounds' page. It then merges a main that changed cache's page and the shared kit, and
  rounds alone is shot, with no sample. **This test fails without the fix.**
- `test_a_merge_that_resolves_a_conflict_in_a_page_file_shoots_it`: the merge's conflict
  resolution in cache's page shoots cache. It passes with and without the fix, as a guard.
- `test_a_since_that_is_no_ancestor_of_head_reads_every_path_between_them`: a guard for
  the fallback.

### Fix 3, macos-suites-of-launcher-and-cloud-have-no-room-under-900-s: made

`tools/ci/pick.py` `GROUP_BOUNDS` gains `("macos-latest", "group-2"): 1350` and
`("macos-latest", "group-3"): 1350`, with a comment that gives the 827 s and 877 s.
`test_workflows.py`'s table test now holds both, renamed
`test_the_table_bounds_group_1_everywhere_and_groups_2_and_3_on_their_systems`. It fails
without the change. `test_every_group_and_rounds_leg_bound_fits_inside_its_job_limit`
still passes: 1350 ≤ 75·60 − 360.

**Another file:** `packages/moxi-dev/tests/test_ci_pick.py::test_a_base_in_the_history_is_scoped_by_the_check_s_pick`
pins the scoped pick's macOS group-3 row, which now carries `"bound": 1350`. The full
moxi-dev run showed the break after fix 3 had been pushed. It was green at the base. A
pushed commit can't be amended, so fix 3 is two commits: 79d3f0594 and 00c427e94.

**The sum: both jobs still end inside the job's 75 minutes (4,500 s).** The figures come
from GitHub Actions runs of ci.yml, read with gh api:

- **group-3 (macOS).** Run 52656242375, job 162953466354 (2026-12-30) is the run where
  cloud took 877.52 s. The job took 2,513 s (01:59:42 to 02:41:35), with its check step at
  2,463 s. At cloud's new bound, with the rest as measured: 2,513 − 877 + 1,350 = 2,986 s,
  about 50 minutes. That leaves 25 minutes.
- **group-2 (macOS).** The latest group-2 jobs (runs 52656242375 and 52593687155) were
  cancelled and kept no log. The last successful one I found is job 159323476492 of run
  51551136776 (2026-12-24): 2,622 s, with the launcher at 579.52 s. Two ways to count:
  - From ci.yml's own figure, "the launcher's group, whole on macOS, takes about 52
    minutes" (3,120 s), with the launcher at 827 s: 3,120 − 827 + 1,350 = 3,643 s, about
    61 minutes. That leaves 14 minutes.
  - From the measured job: 2,622 − 580 + 1,350 = 3,392 s, about 57 minutes.

  Either way it ends inside 75 minutes.

The sum assumes that only the raised suite runs to its bound. If every suite of group-2
ran to its own bound (900 s for each of the other six packages), the job could not fit
75 minutes either before or after this change.

**Left stale:** ci.yml's comment on the other job ("its suite may take 7 more") and the
same line in queue.yml now undersell the room. `test_queue_s_shared_jobs_are_ci_s_line_for_line`
holds the two files line for line. To keep to the fix's files I left both comments as
they are.

### Tests and checks (this sandbox, Linux, Python 3.12.3, as the user checker)

- `uv run --locked python -m pytest packages/moxi-dev -q -n 2`, the whole suite. At
  79d3f0594 it gave 2 failed and 3,378 passed: the test_ci_pick pin above, which is not red
  at the base. At 00c427e94: **3,380 passed, 19 skipped in 201.67 s**.
- `-m browser` over packages/moxi-dev in Chromium: **2 passed in 19.95 s**.
- The new and changed tests of test_shots.py, run five times at -n 2: 3 passed each time.
  The 18 s of one run was the venv's sync. test_shots.py whole: 24 passed.
  test_workflows.py: 186 passed. test_ci_pick.py: 26 passed.
- Tests run without the fix: the new merge test fails, and the renamed table test fails.
- `uv run --locked moxi-dev check --only names`: pass before each commit.
- `ruff check` on the touched files: pass.
- `uv run --locked moxi-dev check --only lint packages/moxi-dev`: pass.
- `uv run --locked moxi-dev check --static` at 00c427e94: exit 0 (tags, refs, names, ruff,
  release, pronouns, machine, times, reads and starts all pass).

### What the next slice must know

There is no next slice. The lead's Windows and macOS runs of the changed test files are
listed under owed below.

## Decisions the fixes left open

1. **Shots have no target to test a merged parent against** (light; forecloses nothing).
   `render_step.own_change` intersects only for a merged parent that is an ancestor of the
   build's target. `moxi-dev shots` is given only `--since` and HEAD, so it treats every
   merged parent as the other side. If a build merged a branch other than its target, that
   branch's own changes would not count as the build's here. A `--target` option could
   make the rule exact later, but it is a new surface, so I left it out.
2. **The new reading is the old diff narrowed, not a union of commit diffs** (light). With
   no merge on the line the result is the same as before, and a change that was later
   reverted is still not shot.
3. **Fix 1 is not rebuilt** (light). The base already took its first way (importorskip).
   Adding a deptry config entry as well would have been a second answer to the same
   finding.
4. **The pick test is a file outside fix 3's list** (light). It pins the bound fix 3 adds
   to the row.
5. **ci.yml and queue.yml comments were left stale** (light). See fix 3.

No switch, setting or deploy step was added.

## The cloud session

- **The notes copy:** `/home/user/moxi-notes`, beside the moxi checkout at `/home/user/moxi`.
  It is 784M (du -sh) and holds 37,949 files outside .git. It was cloned before my first
  command, so I can't tell how long that took.
- **Files of the copy I read:**
  - `notes/designs/fixes-moxi-dev-3/cloud-prompt-b1.md`
  - `brief-b1-build-1.md`
  - `base-b1-1.md`
  - `small-fixes.md`
  - `lead-notes.md`
  - `round-note.md`
  - `slices-b1.txt`
  - the first 3 KB of `queue-fxd3-b1-vb1.md` (the checker's brief, not mine)
- **Files I was sent to that were not there:** none. b1-build.md does not exist yet, and
  this report stands in for it. The comms messages (comms:4611686018427468202 and
  comms:4611686018427474551) are not in the copy, and I went on from the fixes' text.
- **What this session could not do** that a builder on the lead's computer does:
  - the rounds commands (claim, next, check, merge-target, finish, switch, fix back);
  - the test machines mini-2 (Windows), mac-1 (macOS) and moxi remote run;
  - the commit step (moxi repo rules and its Commit-Check trailer);
  - the skills (commit and module-shaping). I used CONTRIBUTING.md and the repo's git
    log for the commit form, and added no public surface;
  - Firefox and WebKit runs, and a render set.
- **What I installed or worked around:**
  - uv native-tls config, the user checker, uv and the CA bundle copied, safe.directory,
    tini from apt: about 1 minute.
  - Playwright's Chromium: symlinks from chromium-1248 and chromium_headless_shell-1248
    under /home/checker/.cache/ms-playwright to the preinstalled 1243 builds. Under 1
    minute.
  - gh api reads of CI job timings and logs for fix 3's sum. Some gh calls answered HTTP
    502 and one loop ran past 2 minutes. About 6 minutes.
- **Times (UTC):**
  - first command 2026-12-30 23:43:10;
  - first push 23:51:52;
  - last code push 2026-12-31 00:02:58;
  - the report's push is the last push, after 00:12.
  - Test and check runs took about 12 minutes of the roughly 30 minutes of wall time:
    lint 1 minute, two whole suites of 3.5 minutes each, check --static 3 minutes, and
    the rest in short runs.
- **Token count**, taken at 00:11:44 UTC from
  `/root/.claude/projects/-home-user/0898d5a2-9ff1-5bf5-bd66-3fc5b68f6426.jsonl`, summed
  once per message id:

  | | |
  |---|---|
  | input_tokens | 138 |
  | cache_read_input_tokens | 7,147,878 |
  | cache_creation_input_tokens | 105,465 |
  | output_tokens | 25,285 |
  | requests | 72 |

## Hand-in

state: done
left: Windows run of the changed moxi-dev test files, which needs a Windows machine: `uv run --locked python -m pytest packages/moxi-dev/tests/test_shots.py packages/moxi-dev/tests/test_workflows.py packages/moxi-dev/tests/test_ci_pick.py -n 2` on mini-2
left: the same macOS run: `uv run --locked python -m pytest packages/moxi-dev/tests/test_shots.py packages/moxi-dev/tests/test_workflows.py packages/moxi-dev/tests/test_ci_pick.py -n 2` on mac-1
left: fix 1's outcome in the round store (made at the base by 95e0cd660), for example `moxi rounds fix back moxi moxi-dev-lint-flags-wmi-import-in-test-kit-off-windows --reason "made at the base by 95e0cd660"`, or whatever the lead prefers
owed: `moxi rounds check moxi/fixes-moxi-dev-3 B1 --wait` at the tip, by the lead or the queue
owed: Firefox and WebKit browser runs of moxi-dev (`uv run --locked python -m pytest packages/moxi-dev -m browser -n 2` under each engine), which can't run here
owed: the render step at the tip, which can't run here (no page file changed, so no render test was added)

Fixes 2 and 3 are built and pushed. Fix 1 was already made at the base. The finish is the
lead's to queue.
