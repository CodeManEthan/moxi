# B1 build: the 3 small fixes of moxi-dev

Round moxi/fixes-moxi-dev-2, stage B1, built in a cloud session on the branch
`claude/cloud-build-fxd2-b1`, from the base a06ab10f1b36e0a380e8e502ac364e7e763c373e.
The brief's report `b1-build.md` is this file. No slice was committed on the branch before
this build.

One slice: the 3 fixes of small-fixes.md, one commit each, in that file's order.

| fix | result | commit |
| --- | --- | --- |
| render-at-base-takes-another-test-than-the-tip | made | 36b101fb3 |
| ci-windows-package-groups-can-pass-the-jobs-time-limit | made otherwise: the split is on Windows only | a12ed5a21 |
| rounds-windows-rest-leg-passes-the-full-runs-two-hour-limit | made, with queue.yml's twin step as well | d169aecf3 |

## Slice B1: the 3 small fixes

### render-at-base-takes-another-test-than-the-tip (36b101fb3)

**Made.** `moxi-dev shots --at base` now shoots each named page with the test that the
tip's index names for it, where the base holds that test.

- Where the tip's index comes from: `moxi rounds render --at base` writes the base set into
  the `base` folder of the tip's set (`render_step.render`: `shots_dir = tip_dir / BASE_DIR`),
  and the tip's `index.json` sits in that tip folder. So a base run reads
  `<--out>/../index.json`. It follows that index only when the index reads as version 1 and
  `at = "tip"`, and only when this run is `--at base`.
- Which test: each page record that `ui_render` writes carries `test`, the pytest node id from
  the package's directory (`tests/test_x.py::test_y`). The record doesn't name the package,
  so the package is the first of the tip index's `runs` whose directory holds that file at
  the base, with a `def` or `class` for each name the id gives (`holds_test`).
- Shot records marked `data = "empty"` are not followed. Their test is the empty-shell test,
  which needs no following.
- Each (package, test) runs once, with `--ui-shot-pages` set to the pages it is followed for.
  A page the followed test did not shoot falls back to the named-page path, which uses the
  page's own package's render tests, as before. The same happens when there is no tip index,
  the tip test is not at the base, or the run is at the tip.
- Files: `packages/moxi-dev/src/moxi_dev/shots.py` (the named file), plus its tests
  `packages/moxi-dev/tests/test_shots.py`. I also changed `packages/moxi-dev/README.md` (the
  shots section describes the named pages; CONTRIBUTING's comments rule 2) and
  `packages/moxi-dev/CHANGELOG.md` (CONTRIBUTING's "Versions and the CHANGELOG").
- Tests: 3 new, in `test_shots.py`:
  - `test_a_test_is_held_where_its_file_has_each_name_its_node_id_gives`;
  - `test_a_base_run_shoots_a_named_page_with_the_test_the_tips_set_shot_it_with`, which covers
    the followed page, a tip test missing at the base, an `empty` record, and a tip test that
    shoots nothing at the base;
  - `test_a_tip_run_and_a_base_run_with_no_tip_index_follow_no_tip_test`.

  Against the base's `shots.py` the first two fail. The third passes there, since it pins
  behaviour the base already has. With the fix, `test_shots.py` gives 21 passed.
- What the next slice must know: none follows.

### ci-windows-package-groups-can-pass-the-jobs-time-limit (a12ed5a21)

**Made otherwise.** group-2 and group-3 are split on Windows alone. macOS runs them whole, as
before.

- Sizing, from the job logs of run 52593687155 (the slow one) and run 52549648635 (39 min
  for group-3 the same day), read through the API:

  | package | slow run, Windows (min) | fast run, Windows (min) |
  | --- | --- | --- |
  | usage | 8.5 | 6.1 |
  | moxi-dev | 11.7 | 6.2 |
  | secrets | 0.9 | 0.7 |
  | projects | 1.4 | 0.9 |
  | loadout | 7.0 | 3.2 |
  | tunnel | 2.7 | 2.0 |
  | publishing | 8.3 | 6.5 |
  | memory | 13.7 | 5.7 |
  | directories | 0.3 | 0.3 |
  | fleet | 0.8 | 0.6 |
  | cloud | cut after 14 | 2.2 |
  | machines | not reached | 0.1 |
  | remote | not reached | 0.8 |
  | browsers | not reached | 0.5 |

  group-2 in the slow run: turns 12.5, the launcher cut at its 1800 s bound, then repo,
  slots, services, ui and notes at 1.2, 2.1, 4.1, 4.7 and 7.1. The job's setup was about
  6 min.
- The new Windows legs, by the slow run's times with setup:
  - group-2: launcher, repo, slots. About 39 min. It keeps the Windows 1800 s bound, which
    is the launcher's.
  - group-4: turns, services, ui, notes. About 35 min.
  - group-3: usage through tunnel. About 38 min.
  - group-5: publishing through tracker. About 45 min.
- Why not macOS: in the slow run, macOS's group-2 and group-3 never got a runner. They
  waited 79 and 73 min and were cancelled without a log. macOS jobs waited up to 79 min,
  and Windows ones up to 23. In the fast run, macOS took 52 min for group-2 and 29 for
  group-3, both inside 75. A leg more on macOS would wait longer than it saves. On Windows,
  the run's long pole is rounds-windows, so two more legs of at most about 45 min don't
  lengthen the run. They do add about 12 runner-minutes of setup.
- How it is built: `GROUPS` is unchanged. A new table, `SPLITS`, moves named packages out of
  a group into a new group on one system. `group_legs(system)` gives each system's legs, and
  `rows` uses it.
- What follows from it:
  - the release gate's `full-jobs` in the root `pyproject.toml` gains
    `other (windows-latest, group-4)` and `other (windows-latest, group-5)`;
  - the `other` job's timeout comment in `ci.yml` and in `queue.yml` now says what the 75
    minutes are for. Both read the same rows, and the twin test holds them line for line.
- Files beyond the named `tools/ci/pick.py` and `.github/workflows/ci.yml`:
  - `.github/workflows/queue.yml`: the comment only. The pick's rows reach its `other` job too.
  - `pyproject.toml`: the release gate's job list.
  - tests in `packages/moxi-dev/tests/test_ci_pick.py` and `test_workflows.py`.
- Tests:
  - new: `test_windows_splits_group_2_and_group_3_and_macos_runs_them_whole`;
  - updated to the per-system legs: the group-order test, the end-to-end pick test (remote
    is now group-5 on Windows), the bounds tests, the one-group-per-package test and the
    release gate test.

  Against the base's `pick.py` and `pyproject.toml` these fail. With the fix,
  `test_ci_pick.py` and `test_workflows.py` give 212 passed.
- What the next slice must know: `ROUNDS_LEGS` is untouched here.

### rounds-windows-rest-leg-passes-the-full-runs-two-hour-limit (d169aecf3)

**Made.**

- The new leg: `ROUNDS_LEGS` is now one tuple per system. Windows runs `first`, `second`,
  `third` and `rest`; macOS keeps `first`, `second` and `rest` (its rest took 50 min and its
  runners are the scarce ones). `third` runs 30 of rest's files with `--test-file`, and
  `rest` leaves them out.
- Sizing: GitHub's per-file evidence was out of reach. The `rounds-windows-evidence-rest`
  artifacts exist, but their download host (`*.blob.core.windows.net`) is refused by this
  sandbox's proxy. So I timed rest's 247 files here on Linux, at `-n 2` with junit XML:
  - 2518 s of test time in all;
  - the 30 slowest files held 49.3 % of it, and they are `third`'s;
  - the spread is flat, which is why it takes 30 files. The slowest, test_check_in_cloud_send
    at 169 s, held 6.7 %.

  Linux times are a proxy for Windows ones. Windows' 107 min for rest in run 52549648635
  should split to about 55 each.
- The bound: `third` and `rest` in ci.yml stop at `MOXI_TEST_SUITE_BOUND_S: "6000"` (100 min)
  in the 120-min job. That is at least 14 min before the limit even after a 6-min setup. So
  a slow run ends itself, names its failures, fails the step, and lets the `if: failure()`
  evidence step run. Before, the bound was 6840 s, which pytest's late start pushed past the
  job's limit.
- queue.yml: its rounds-windows gets the same `third` step at its hour's bound (3240), and
  its rest the same leave-outs. The reason: the pick gives both workflows the same
  `rounds_windows` rows, and `test_queue_s_shared_jobs_are_ci_s_line_for_line` holds the
  twins alike. Without the step, queue.yml would hold a `third` leg that runs nothing.
  - This overlaps the separate fix rounds-rest-leg-passes-its-54-minute-bound-on-githubs-windows
    (queue.yml, the landing runs). Its rest is now about half as long, but a slow runner
    could still bring each of its long legs near 54 min. That fix stays its own; the lead
    should read it with this one.
- Comments updated in `ci.yml` (the rounds-windows header that counted on about 87 minutes,
  the bound comment, the rounds-macos header) and in `queue.yml` (the same headers).
  `pyproject.toml`'s release gate gains `rounds-windows (third)`.
- Tests:
  - renamed: `test_rounds_alone_runs_its_seven_legs_four_on_windows`;
  - per-system legs in the full-check count, the legs-and-names test and the partition test;
  - `test_rounds_windows_long_legs_have_room_past_the_hour_in_the_full_run_alone`, which now
    also asserts that a long leg's bound plus twice a slow runner's setup fits inside the
    job's limit. The old 6840 fails it.
  - the twin helper now puts the hour's bound back on both long legs.

  Against the base's workflows and pick, 6 tests fail. With the fix, 212 passed.

## Tests and checks

The tests ran at the tip d169aecf3, on Linux, as the user `checker`, under
`tini … timeout -s INT -k 30 N`, one run at a time, with `-n 2`.

| what | result |
| --- | --- |
| `pytest packages/moxi-dev -n 2` | 3301 passed, 19 skipped, 194 s |
| `pytest packages/moxi-dev -n 2 -m browser` (Chromium) | 2 passed |
| `moxi-dev check --only names` | exit 0, run before each commit |
| `ruff check` on the touched Python files | clean, run before each commit |
| `moxi-dev check --static` | exit 0, every step pass, 182 s |
| `moxi-dev check --only lint` | exit 1: one finding, the base's own (below) |

- An earlier whole moxi-dev run, after the first commit and before Chromium was linked, gave
  3300 passed and 1 error. The error was `empty_page/test_empty_page.py`, which could not
  launch a browser. With the browser linked it passes.
- The rounds timing run, on rounds' rest files at the base's code, gave 11847 passed and 68
  failed, all in `packages/rounds/tests/test_rule.py`. The code is untouched by this build, so
  those failures are the base's own in this sandbox. Most exit 2 or end in StopIteration. I
  did not dig into them: rounds is not a touched package.
- `--only lint`: every package's import rules and deptry pass but one finding. deptry in
  moxi-dev's tests reports `tests/test_kit.py:960:12: DEP001 '_wmi' imported but missing from
  the dependency definitions`. `_wmi` is Windows' own stdlib module, which deptry on Linux
  doesn't know. Neither that file nor moxi-dev's `pyproject.toml` differs from the base, so the
  finding is the base's as well. I left it alone: it is not in a file I touched.
- No test of mine waits on time, a process or a socket, so the five repeats don't apply.

## Decisions the fixes left open

1. **The tip's index found by place, with no new flag.** Weight: small.
   - A base run reads `index.json` one folder above `--out`. That is the layout
     `moxi rounds render` keeps.
   - A flag such as `--tip-index` would have needed the render command in the operator's
     config (`[projects.moxi.render]`) and the rounds package changed. That is a new surface
     and a deploy step, so I left it out.
   - Forecloses nothing. If the layout ever changes, a base run quietly shoots as before.
2. **The package of a followed test is the first of the tip index's runs that holds it.**
   Weight: small. The index's page records name no package. Where two packages hold a test
   with the same file and function, the first run in the tip's order wins. The tip kept the
   first run's shot too.
3. **The package groups split on Windows alone (`SPLITS`), not in `GROUPS`.** Weight: medium.
   - macOS keeps its 3 legs and its job names. Windows gains `group-4` and `group-5`.
   - Forecloses nothing. A macOS split is one more entry in `SPLITS` if its times ever need it.
4. **rounds' third leg on Windows alone, with `ROUNDS_LEGS` now keyed by system.** Weight:
   medium.
   - The rounds jobs' legs now differ by system; the tests hold each job to its own.
   - The leg reaches queue.yml through the shared pick.
5. **The third leg is sized from Linux per-file times.** Weight: small. Owed: a Windows full
   run confirms the split (Hand-in).

## Deploy steps for the lead

- If a GitHub ruleset or branch protection lists required check names, it needs:
  - `other (windows-latest, group-4)`;
  - `other (windows-latest, group-5)`;
  - `rounds-windows (third)`.

  The release gate's own list (`full-jobs`) is updated in the repo. Nothing else is to deploy.
- No switch was added.
- The rounds commands are not run here. No `moxi rounds switch` is owed.

## The cloud session

- The notes copy:
  - where: `/home/user/moxi-notes`, beside the moxi checkout;
  - size and files: 748M (`du -sh`) and 36022 files, `.git` left out;
  - clone time: not known (it was cloned before my first command);
  - read: `notes/designs/fixes-moxi-dev-2/cloud-prompt-b1.md`, `brief-b1-build-1.md`,
    `base-b1-1.md`, `small-fixes.md`, `lead-notes.md`, `round-note.md` and `slices-b1.txt`;
  - not read: `queue-fxd2-b1-vb1.md` (the checker's brief, not mine).
- Named but not here:
  - the comms messages `comms:4611686018427471364`, `…471703` and `…471801`, cited by the
    fixes. I went on from the fixes' text and the GitHub job logs.
  - "the frozen design" and earlier stages' reports, named by the repo's lines for build. This
    round's flow is fix: it has no design, and small-fixes.md is the scope.
  - the commit and module-shaping skills, named by the brief. I used CONTRIBUTING.md instead.
    - Commit form: the repo's subject-and-body style, no trailers, `[skip ci]` last.
    - Module shaping: the only new public surface is moxi-dev `shots.holds_test` and
      `shots.tip_tests`, plus tools/ci `SPLITS` and `group_legs`. Each sits in the module that
      uses it; none went to the core.
- What this session could not do that a builder on the lead's computer does:
  - the rounds commands (claim, next, check, merge-target, finish, switch);
  - test machines mini-2 (Windows) and mac-1 (macOS);
  - the commit step's `moxi repo rules` and its Commit-Check trailer;
  - the skills named above;
  - Firefox and WebKit runs, and a render set;
  - fetching GitHub's evidence artifacts (blob host refused by the proxy).
- What I installed or worked around:
  - `/etc/uv/uv.toml` with `native-tls`, the `checker` user, uv and the CA bundle copied, and
    tini from apt: about 2 min.
  - Chromium: Playwright asks for revision 1248 and this place has 1243. I symlinked
    `chromium-1243` and `chromium_headless_shell-1243` under the 1248 names in
    `/home/checker/.cache/ms-playwright`. Under 1 min.
  - The evidence artifacts were refused, so I timed rounds' rest files locally: 22 min, run
    in the background.
- Times (UTC, 2026-12-30): first command 01:45:15. Pushes of the fixes: 01:51, 02:00 and
  02:27. The report's own push comes right after 02:38 and is the last.
- Test and check runs: about 40 min of the wall time. That is the rounds timing run (22 min),
  the two moxi-dev suites (3 min each), test file runs (about 4 min), the names checks
  (about 1 min each) and the static and lint checks.
- Tokens: summed once per message id over this session's transcript at 02:38 UTC (the
  newest `.jsonl` under `/root/.claude/projects/-home-user/`):
  - input_tokens 194;
  - cache_read_input_tokens 16,040,273;
  - cache_creation_input_tokens 204,998;
  - output_tokens 77,084;
  - 104 requests.

## Hand-in

state: done
left: Windows proof of the changed moxi-dev tests: on mini-2, `uv run --locked python -m pytest packages/moxi-dev/tests/test_shots.py packages/moxi-dev/tests/test_ci_pick.py packages/moxi-dev/tests/test_workflows.py -n 2`
left: macOS proof of the same: on mac-1, `uv run --locked python -m pytest packages/moxi-dev/tests/test_shots.py packages/moxi-dev/tests/test_ci_pick.py packages/moxi-dev/tests/test_workflows.py -n 2`
left: moxi-dev's browser tests in Firefox: `uv run --locked python -m pytest packages/moxi-dev -m browser -n 2 --ui-browser firefox`
left: moxi-dev's browser tests in WebKit: `uv run --locked python -m pytest packages/moxi-dev -m browser -n 2 --ui-browser webkit`
owed: the render step at the tip: `moxi rounds render moxi/fixes-moxi-dev-2 B1`
owed: a whole GitHub run, to read the new legs' times on GitHub's Windows (`other (windows-latest, group-2…5)`, `rounds-windows (third)` and `(rest)`): the lead pushes the tip to `ci-full/fixes-moxi-dev-2`
owed: the check: `moxi rounds check moxi/fixes-moxi-dev-2 B1 --wait`
owed: any GitHub required-check list gains `other (windows-latest, group-4)`, `other (windows-latest, group-5)` and `rounds-windows (third)`

All 3 fixes are made, one commit each, and pushed: 36b101fb3, a12ed5a21 and d169aecf3. None
is left out, so no `moxi rounds fix back` is owed.

The changed test files for the lead's Windows and macOS runs:

- `packages/moxi-dev/tests/test_shots.py`
- `packages/moxi-dev/tests/test_ci_pick.py`
- `packages/moxi-dev/tests/test_workflows.py`

The builder's finish is the lead's to queue. I ran no rounds command.
