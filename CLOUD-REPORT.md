# Cloud report: browser job parts

Start commit: `b1dcc6de8fe9e10c1d3bb6512f28cd26e8759555` (reachable; the checkout had it).
Branch: `claude/cloud-bjp-b1-browser-job-parts`. Nothing of this build was in the start
commit: `tools/ci/pick.py` had no parts, the `browser` job's matrix was package x engine,
and the kit's only split was `MOXI_TEST_SHARD` (power-of-two n, hashed, before `-m`).

## What was built, file by file

- `tools/ci/pick.py`: `BROWSER_PARTS` beside `BROWSER`/`BROWSER_ENGINES`, keyed
  `(package, None)` or `(package, engine)` (the form of `GROUP_BOUNDS`); one line per
  package. Table: launcher chromium 2, launcher firefox 3, ui firefox 2. `EVERY_PART =
  "browser (every part)"`. `browser_parts`, `browser_rows`: one row per package, engine
  and part, each `{"package", "engine", "name", "part", "traces"}`; `part` is `k/n` or
  empty for a package in one part; `name` is `browser (<p>, <e>)` or `browser (<p>, <e>,
  k of n)`; `traces` is `ui-traces-<p>-<e>` (today's name) or `ui-traces-<p>-<e>-k-of-n`.
  `OUTPUTS` gains `"browser": "browser"`, so `rows` gives the browser rows and the
  output `browser` now holds rows (it held the package list). `job_name("browser", row)`
  is the row's name. `picked_for` lists the browser jobs' names under `browser (*)`, with
  `browser (every part)` when there are any, `[]` when none. `whole_jobs` takes the
  browser names from `picked_for`. Docstring updated. Standard library only.
- `tools/ci/every_part.py` (new, standard library only): the program of `browser (every
  part)`. `expected(rows)`, `every_job(page)` (pages through GitHub's list, a callable
  per page, so tests pass made-up pages), `count(names, jobs)` (pure: the log lines and
  the faults), `main(env)`. It reads `ROWS`, `GITHUB_TOKEN`, `GITHUB_API_URL`,
  `GITHUB_REPOSITORY`, `GITHUB_RUN_ID`, asks
  `/repos/<repo>/actions/runs/<id>/jobs?filter=latest&per_page=100&page=N`, logs
  `counted <name>: <conclusion>` for each part, and fails on a name missing, held by two
  jobs, or concluded `skipped`. A failed, timed-out or cancelled part is counted and
  passes. Jobs it doesn't expect are passed over.
- `.github/workflows/ci.yml`, `queue.yml` (the `browser` and `browser-every-part` jobs
  line for line the same in both): `browser` takes `include: ${{
  fromJSON(needs.pick.outputs.browser) }}` and `name: ${{ matrix.name }}`; the tests'
  step gets `env: MOXI_TEST_PART: ${{ matrix.part }}` and `--durations=20`; the traces
  artifact is `name: ${{ matrix.traces }}`. `timeout-minutes: 30` unchanged. New job
  `browser-every-part`, named `browser (every part)`: `needs: [pick, browser]`, `if: ${{
  !cancelled() && !github.event.deleted && needs.pick.result == 'success' &&
  needs.pick.outputs.browser != '[]' }}`, `permissions: {actions: read, contents: read}`
  for that job alone, `timeout-minutes: 10`, checkout + setup-uv, then `uv run
  --no-project --python 3.12 python tools/ci/every_part.py` with `ROWS` and
  `GITHUB_TOKEN: ${{ github.token }}`. The six Windows and macOS jobs are unchanged
  (queue.yml: still `needs: [pick, scoped-tree, scoped, browser]`); no job needs the new
  one. Head comments of both say what the parts and the new job do.
- `packages/moxi-dev/src/moxi_dev/kit_names.py`: `PART_ENV = "MOXI_TEST_PART"`, in
  `SELECTION_ENV` (sorted) and `__all__`. `moxi-dev check` clears it through
  `SUITE_DROPPED_ENV`, which holds `SELECTION_ENV`.
- `packages/moxi-dev/src/moxi_dev/testing.py`: re-export of `PART_ENV`; `Selection.part`;
  `_part` (k/n, n >= 1, 1 <= k <= n, else `pytest.UsageError`); `_Part`, a `trylast`
  `pytest_collection_modifyitems` registered before `_TimedSplit`, so it runs after
  pytest's own `-m`/`-k`, the kit's selection and the timed split, and keeps
  `items[k-1::n]`, reporting the rest as deselected. Module docstring "Selection" names
  the sixth variable. `MOXI_TEST_SHARD`, `_shard`, the pre-check (`passes.py`,
  `precheck.py`) are untouched.
- `packages/moxi-dev/README.md`, `CHANGELOG.md`: one short paragraph, one bullet at the
  top of Unreleased.
- `pyproject.toml` (root): `full-jobs` names the five launcher parts and two ui firefox
  parts in place of the three whole names, and `browser (every part)`.
- `packages/publishing/README.md`: the sentence on Moxi's own list names the parts and
  `browser (every part)`.
- `packages/rounds/README.md`: the scoped-candidate paragraph says the pick prints the
  browser jobs' names on `picked for browser (*):`. The `ci.yml` entry it shows is the
  one recommended below and needed no change.

## Tests added or changed, and what each proves

moxi-dev `tests/test_kit.py`:
- `test_the_parts_of_a_collection_hold_each_test_once_in_collected_order[1,2,3,5,7,9,12]`:
  9 made-up tests in two files; each part's ids are exactly `every[k-1::n]`, so each test
  is in exactly one part; with n above 9 the extra parts are empty and end with exit 5.
- `test_a_part_splits_what_the_run_s_own_marks_and_keywords_leave`: the split comes after
  `-m browser` and `-k`.
- `test_a_part_with_no_test_fails_the_run[None,2]`: an empty part exits 5
  (`NO_TESTS_COLLECTED`) with and without `-n 2`; a non-empty one passes under xdist.
- `test_a_bad_part_is_a_usage_error[...]` (7 values), `test_an_empty_part_is_no_part`.
- `test_every_selection_variable_the_kit_reads_is_in_selection_env`,
  `test_selection_env_names_every_collection_choice`: now with `PART_ENV`.
moxi-dev `tests/test_check.py::test_the_suites_drop_every_selection_variable_the_kit_reads`:
asserts `PART_ENV` is dropped from every suite's environment. `tests/test_kit_names.py`:
`PART_ENV` among the moved names.

moxi-dev `tests/test_ci_pick.py`: cache's and rounds' browser names; launcher's parts
named and numbered 1..n per engine with their parts and traces names; a package in one
part keeps its name and traces name and sets no part; the table names browser packages
and engines with 2 parts or more, an engine entry winning over the package's; the whole
run's `browser` output is the rows and the log's `picked for browser (*):` line lists
their names and `browser (every part)`.

moxi-dev `tests/test_workflows.py`: both files still parse with the strict parser;
`browser` and `browser-every-part` are line for line the same in both; the pick's
outputs are `whole`, `base`, `scoped` and `OUTPUTS`; the `browser` job reads rows by
`include`, has no matrix list, `name: ${{ matrix.name }}`, `timeout-minutes: 30`; the
tests' step runs the row's part and `--durations=20`, the artifact takes the row's
traces name; the names GitHub would show for every leg equal `job_name` and
`picked_for` (with `browser (every part)`) and all keep the form `browser (...)`; a
split package's parts run 1..n without a gap and a whole one keeps its name, part and
traces; no two trace artifacts of a whole run (browser and browser-other) share a
name; the every-part job's needs, if, name, runner, limit, permissions (the only job
with any), env and command; no job needs it and no other ci.yml job needs `browser`;
the release gate's names (`whole_jobs` + web) equal `full-jobs` and the names GitHub
shows, none twice; `CI_JOBS` and queue's job set include the new job.

moxi-dev `tests/test_ci_every_part.py` (new): all there and green; one failed (passes,
counted); one missing; one skipped; one twice; the whole browser job skipped (one
`browser` job listed); an unsplit package alone among other jobs; three pages read
(230 jobs); a full last page ends at the total or an empty page; both workflows run it
with `ROWS` from the pick's browser output, and those rows give `picked_for`'s names;
`main` against a local stand-in of GitHub's list (2 per page, two pages, the bearer
token, `filter=latest`), passing and failing on a skipped part; bad `ROWS` refused.

rounds `tests/test_ci.py`: the pattern `browser (*)` matches `browser (launcher,
firefox, 1 of 3)` and `browser (every part)` and not `browser-other (...)`; a scoped
candidate reads parts by the pattern; two parts of three read green alone (the hole)
and red beside a red `browser (every part)`; a skipped part reads `skipped` and the red
count reads red; the full run's entry by pattern, with and without `pick`, reads old
names and new green, a failed one red, a cancelled one cancelled; today's by-name entry
reads new names `absent`; a skipped part of the full run reads red without `pick` and
green with it (red with the count beside it either way); a missing part reads red only
through the count; the count itself skipped reads red without `pick`, green with it;
the config check accepts both entries.

## How a part that didn't run reads

Readings with the live setting as given (queue.yml entry with `pick`; ci.yml entry by
exact names), before and after this build.

| Case | Read today | What this build adds |
|---|---|---|
| A part that collects nothing | pytest exits 5, the job fails: `red` | Shown: exit 5 plain and under `-n 2`, through the kit (tests above and a hand run). n larger than the tests gives empty parts, which fail. |
| A part concluded `skipped` | queue entry (green pick, pattern): `skipped`, counts green — the hole. | `browser (every part)` fails on a part concluded `skipped`: its own `red` stops the landing. |
| A part cancelled | `cancelled`, stops the landing | Counted by `browser (every part)` (passes); the part's own `cancelled` stops it. If the whole run is cancelled the count is skipped by `!cancelled()`, and the cancelled parts read `cancelled`. |
| A part timed out | `red`, no test id, compared by exact job name | Counted (passes): one red with no test id, not two. Under the split each part's job name is its own, so main's run must hold that same part name to excuse it. |
| A part missing from the run | queue entry: invisible while another `browser (*)` job matches — green, the hole | `browser (every part)` fails naming it: `red`. |
| The whole `browser` job skipped though the pick gave rows | GitHub lists one skipped job; with a green pick it reads `skipped`, green — a hole | The count runs (`!cancelled()`, a skipped need doesn't skip it), finds none of the rows' names and fails: `red`. |

What it doesn't close: the count itself concluded `skipped` reads `skipped` (green)
under an entry with a green `pick`. With its `if`, it is skipped only when the run is
cancelled, the event deletes the branch, the pick isn't `success` (the pick reads red
then) or the pick gave no rows (no parts then). It can't go in `jobs` by exact name:
a candidate that picks no browser package skips it, which would read `red`.

## The lander's setting

The ci.yml entry, to replace the one that lists the 28 browser names:

```toml
  { path = ".github/workflows/ci.yml", jobs = ["linux", "web (ubuntu-latest)"], matrix = ["browser (*)"] },
```

Without `pick`. With no pick in the entry, a part concluded `skipped` reads `red`, and so
does `browser (every part)` concluded skipped; a missing part reads through the count
(`red` when the count ran and failed). With `pick = "pick"` (and `"pick"` in `jobs`) a
skipped part or a skipped count reads `skipped`, green; only the count's own failure
makes a skipped or missing part red. Main's full run is whole, so nothing in it is
skipped on purpose: the stricter form costs nothing there.

When: either side of the landing. Tests in `packages/rounds/tests/test_ci.py` read
made-up job lists with the old names and with the new through this entry, green, and a
red or cancelled one as such.
- Put in before this build lands: main's runs have the old names; each is read by the
  pattern. What it loses there, until this build lands: a job missing from main's whole
  run while another browser job is present is no longer seen (the count isn't there
  yet). A skipped one still reads red.
- After: reads the parts and the count.
- This build is safe to land before the line changes: the candidate's entry
  (`queue.yml`, pattern `browser (*)`) reads the parts and the count as they are, so
  green batches land. What doesn't work in between: main's full run read by the old
  entry reads `browser (launcher, chromium)`, `browser (launcher, firefox)` and
  `browser (ui, firefox)` as `absent` once main has the split, so a red candidate can't
  be compared with main and a red main isn't read green again; until the line changes,
  batches that turn red wait.

## The parts and their times

Machine: this sandbox, 4 vCPU (Intel Xeon @ 2.30GHz), 15 GiB memory, Linux; the tests
ran as an ordinary user with umask 022, one run after another, nothing else running.
Command, from `packages/launcher`: `MOXI_TEST_PART=<k/n> uv run --locked --all-packages
--all-extras pytest -m browser --ui-browser chromium -n 2 --durations=0 --ui-traces
ui-traces` (the workflow's own, with `-n 2` and `--durations=0`), with
`MOXI_TEST_TIMED_SLACK=2` as in CI and `MOXI_TEST_DURATIONS` set to a file per run.

Firefox: `uv run --locked --all-packages --all-extras playwright install firefox` was
tried. The first try failed on a sandbox permission (`PLAYWRIGHT_BROWSERS_PATH` pointed
at a folder the test user can't write); the try with a writable folder was refused by
the network (`cdn.playwright.dev` and `playwright.download.prss.microsoft.com` not
allowed). The parts ran on Chromium (the pinned build wanted 1248; a folder of
symlinks to the installed 1243 was given as `PLAYWRIGHT_BROWSERS_PATH`). Firefox is owed
to the first real run.

| Run (Chromium) | Tests | Result | pytest's time | Summed test time (setup+call+teardown, both workers) | of it setup |
|---|---|---|---|---|---|
| part 1 of 3 | 107 | 107 passed | 390 s | 699 s | 212 s |
| part 2 of 3 | 107 | 107 passed | 376 s | 655 s | 224 s |
| part 3 of 3 | 106 | 106 passed | 376 s | 705 s | 222 s |
| part 1 of 2 | 160 | 160 passed | 579 s | 1039 s | 313 s |
| part 2 of 2 | 160 | 160 passed | 538 s | 971 s | 297 s |
| whole, for comparison | 320 | 320 passed | 1016 s | 1840 s | 508 s |

The three parts (Firefox's split, run here on Chromium) sum to 1142 s of pytest time
against 1016 s whole: about 42 s more per part, the module fixtures each part makes
again and each run's own start. The two parts (Chromium's split) sum to 1117 s, about
50 s more per part. Both are under the minute a part the reading allowed, so the split
stays every nth test rather than whole files.

This machine's whole Chromium run (1016 s) is close to GitHub's (1028 s, the newest
run), so its parts are a fair guide for Chromium: 2 parts of about 540-580 s, plus the
job's 25-35 s before pytest. For Firefox only GitHub's numbers exist: 1669 s whole, so
3 parts of about 1669/3 + 45 = 600 s, plus about a minute around it, about 11 minutes
for the slowest part (the target was about 12). ui on Firefox: 1072 s whole, 2 parts
of about 580 s, about 10-11 minutes a job. ui on Chromium stays whole: 648 s of pytest,
11.3-14.1 minutes a job, inside the limit and near the parts' length; splitting it
would add a job and save little. Launcher Chromium in 2 parts: its whole job ran
17.6-23.7 minutes; halves come to about 10-12.

The number chosen is the one proposed: launcher firefox 3, launcher chromium 2, ui
firefox 2, ui chromium 1, four jobs more in all (28 browser jobs become 32, plus
`browser (every part)`). A fourth launcher Firefox part would bring its slowest job to
about 8-9 minutes but not the run's longest job, which is then ui Chromium's or another
package's whole one.

Owed to the first real run: each part's time on Firefox. Never guessed here.

The ten slowest launcher browser tests, from the whole Chromium run (setup + call +
teardown; setup / call / teardown beside). Firefox: owed. None was changed.

| Total s | Setup / call / teardown s | File | Test |
|---|---|---|---|
| 18.3 | 0.0 / 14.2 / 4.0 | `tests/test_browser_home_beside_usage.py` | `test_a_row_that_needs_the_user_rises_above_the_row_ordered_first_usage_or_sessions[24-hour]` |
| 18.2 | 0.0 / 17.2 / 1.0 | `tests/test_browser_home_running.py` | `test_the_three_cases_read_in_their_order_and_the_uncovered_one_raises_the_row[12-hour]` |
| 18.2 | 0.0 / 17.5 / 0.7 | `tests/test_browser_home_running.py` | `test_the_three_cases_read_in_their_order_and_the_uncovered_one_raises_the_row[24-hour]` |
| 18.2 | 1.2 / 16.3 / 0.7 | `tests/test_browser_home_running.py` | `test_home_sorts_by_need_before_order_a_waiting_session_rises_above_a_row_ordered_first` |
| 18.1 | 4.1 / 13.6 / 0.4 | `tests/test_browser_home_plus.py` | `test_a_clear_covers_one_launch_and_the_next_launch_or_preset_shows_and_sends_its_handoff[12-hour]` |
| 18.0 | 4.5 / 13.0 / 0.5 | `tests/test_browser_home_plus.py` | `test_a_clear_covers_one_launch_and_the_next_launch_or_preset_shows_and_sends_its_handoff[24-hour]` |
| 17.7 | 4.8 / 12.9 / 0.0 | `tests/test_browser_home_fill.py` | `test_a_value_the_last_launch_typed_fills_its_row_and_clear_puts_the_forms_back[24-hour]` |
| 16.8 | 4.7 / 12.1 / 0.0 | `tests/test_browser_home_fill.py` | `test_a_value_the_last_launch_typed_fills_its_row_and_clear_puts_the_forms_back[12-hour]` |
| 14.8 | 4.3 / 10.0 / 0.5 | `tests/test_browser_home_recents.py` | `test_a_recent_that_cant_run_again_says_why_and_its_click_does_nothing[24-hour]` |
| 13.3 | 4.7 / 8.1 / 0.5 | `tests/test_browser_home_name.py` | `test_the_name_is_the_shipped_templates_and_a_typed_name_is_a_change_until_the_template_is_taken[12-hour]` |

Under xdist the ids carry the `@browser-<group>` suffix of the launcher's own
`browser_groups`; it is left off above.

## The pick, run by hand

`GITHUB_REF_NAME=main GITHUB_OUTPUT=<a file outside the repo> python tools/ci/pick.py`,
from the repo root; exit 0. Its log:

```
main: checks every package
picked: ["moxi", "sessions", "turns", "cache", "comms", "usage", "moxi-dev", "launcher", "repo", "secrets", "projects", "slots", "services", "ui", "notes", "loadout", "tunnel", "connector", "rounds", "publishing", "memory", "statusline", "directories", "fleet", "cloud", "machines", "remote"]
picked for browser (*): ["browser (ui, chromium)", "browser (ui, firefox, 1 of 2)", "browser (ui, firefox, 2 of 2)", "browser (cache, chromium)", "browser (cache, firefox)", "browser (comms, chromium)", "browser (comms, firefox)", "browser (launcher, chromium, 1 of 2)", "browser (launcher, chromium, 2 of 2)", "browser (launcher, firefox, 1 of 3)", "browser (launcher, firefox, 2 of 3)", "browser (launcher, firefox, 3 of 3)", "browser (usage, chromium)", "browser (usage, firefox)", "browser (loadout, chromium)", "browser (loadout, firefox)", "browser (projects, chromium)", "browser (projects, firefox)", "browser (sessions, chromium)", "browser (sessions, firefox)", "browser (turns, chromium)", "browser (turns, firefox)", "browser (services, chromium)", "browser (services, firefox)", "browser (connector, chromium)", "browser (connector, firefox)", "browser (rounds, chromium)", "browser (rounds, firefox)", "browser (repo, chromium)", "browser (repo, firefox)", "browser (statusline, chromium)", "browser (statusline, firefox)", "browser (every part)"]
picked for scoped (*): ["rounds", "comms", "repo", "turns", "launcher", "moxi", "sessions", "cache", "usage", "moxi-dev", "secrets", "projects", "slots", "services", "ui", "notes", "loadout", "tunnel", "connector", "publishing", "memory", "statusline", "directories", "fleet", "cloud", "machines", "remote"]
picked for other (*): ["other (windows-latest, group-1)", "other (windows-latest, group-2)", "other (windows-latest, group-3)", "other (macos-latest, group-1)", "other (macos-latest, group-2)", "other (macos-latest, group-3)"]
picked for rounds-windows (*): ["rounds-windows (first)", "rounds-windows (second)", "rounds-windows (rest)"]
picked for rounds-macos (*): ["rounds-macos (first)", "rounds-macos (second)", "rounds-macos (rest)"]
picked for every-os (*): ["every-os (windows-latest, moxi)", "every-os (windows-latest, cache)", "every-os (windows-latest, comms)", "every-os (macos-latest, moxi)", "every-os (macos-latest, cache)", "every-os (macos-latest, comms)"]
picked for browser-other (*): ["browser-other (ui, windows-latest, chromium)", "browser-other (ui, macos-latest, chromium)", "browser-other (ui, macos-latest, webkit)", "browser-other (cache, windows-latest, chromium)", "browser-other (cache, macos-latest, chromium)", "browser-other (cache, macos-latest, webkit)"]
picked for secrets-windows: ["secrets-windows"]
```

Its `browser` output, one row a line:

```
{"package": "ui", "engine": "chromium", "name": "browser (ui, chromium)", "part": "", "traces": "ui-traces-ui-chromium"}
{"package": "ui", "engine": "firefox", "name": "browser (ui, firefox, 1 of 2)", "part": "1/2", "traces": "ui-traces-ui-firefox-1-of-2"}
{"package": "ui", "engine": "firefox", "name": "browser (ui, firefox, 2 of 2)", "part": "2/2", "traces": "ui-traces-ui-firefox-2-of-2"}
{"package": "cache", "engine": "chromium", "name": "browser (cache, chromium)", "part": "", "traces": "ui-traces-cache-chromium"}
{"package": "cache", "engine": "firefox", "name": "browser (cache, firefox)", "part": "", "traces": "ui-traces-cache-firefox"}
{"package": "comms", "engine": "chromium", "name": "browser (comms, chromium)", "part": "", "traces": "ui-traces-comms-chromium"}
{"package": "comms", "engine": "firefox", "name": "browser (comms, firefox)", "part": "", "traces": "ui-traces-comms-firefox"}
{"package": "launcher", "engine": "chromium", "name": "browser (launcher, chromium, 1 of 2)", "part": "1/2", "traces": "ui-traces-launcher-chromium-1-of-2"}
{"package": "launcher", "engine": "chromium", "name": "browser (launcher, chromium, 2 of 2)", "part": "2/2", "traces": "ui-traces-launcher-chromium-2-of-2"}
{"package": "launcher", "engine": "firefox", "name": "browser (launcher, firefox, 1 of 3)", "part": "1/3", "traces": "ui-traces-launcher-firefox-1-of-3"}
{"package": "launcher", "engine": "firefox", "name": "browser (launcher, firefox, 2 of 3)", "part": "2/3", "traces": "ui-traces-launcher-firefox-2-of-3"}
{"package": "launcher", "engine": "firefox", "name": "browser (launcher, firefox, 3 of 3)", "part": "3/3", "traces": "ui-traces-launcher-firefox-3-of-3"}
{"package": "usage", "engine": "chromium", "name": "browser (usage, chromium)", "part": "", "traces": "ui-traces-usage-chromium"}
{"package": "usage", "engine": "firefox", "name": "browser (usage, firefox)", "part": "", "traces": "ui-traces-usage-firefox"}
{"package": "loadout", "engine": "chromium", "name": "browser (loadout, chromium)", "part": "", "traces": "ui-traces-loadout-chromium"}
{"package": "loadout", "engine": "firefox", "name": "browser (loadout, firefox)", "part": "", "traces": "ui-traces-loadout-firefox"}
{"package": "projects", "engine": "chromium", "name": "browser (projects, chromium)", "part": "", "traces": "ui-traces-projects-chromium"}
{"package": "projects", "engine": "firefox", "name": "browser (projects, firefox)", "part": "", "traces": "ui-traces-projects-firefox"}
{"package": "sessions", "engine": "chromium", "name": "browser (sessions, chromium)", "part": "", "traces": "ui-traces-sessions-chromium"}
{"package": "sessions", "engine": "firefox", "name": "browser (sessions, firefox)", "part": "", "traces": "ui-traces-sessions-firefox"}
{"package": "turns", "engine": "chromium", "name": "browser (turns, chromium)", "part": "", "traces": "ui-traces-turns-chromium"}
{"package": "turns", "engine": "firefox", "name": "browser (turns, firefox)", "part": "", "traces": "ui-traces-turns-firefox"}
{"package": "services", "engine": "chromium", "name": "browser (services, chromium)", "part": "", "traces": "ui-traces-services-chromium"}
{"package": "services", "engine": "firefox", "name": "browser (services, firefox)", "part": "", "traces": "ui-traces-services-firefox"}
{"package": "connector", "engine": "chromium", "name": "browser (connector, chromium)", "part": "", "traces": "ui-traces-connector-chromium"}
{"package": "connector", "engine": "firefox", "name": "browser (connector, firefox)", "part": "", "traces": "ui-traces-connector-firefox"}
{"package": "rounds", "engine": "chromium", "name": "browser (rounds, chromium)", "part": "", "traces": "ui-traces-rounds-chromium"}
{"package": "rounds", "engine": "firefox", "name": "browser (rounds, firefox)", "part": "", "traces": "ui-traces-rounds-firefox"}
{"package": "repo", "engine": "chromium", "name": "browser (repo, chromium)", "part": "", "traces": "ui-traces-repo-chromium"}
{"package": "repo", "engine": "firefox", "name": "browser (repo, firefox)", "part": "", "traces": "ui-traces-repo-firefox"}
{"package": "statusline", "engine": "chromium", "name": "browser (statusline, chromium)", "part": "", "traces": "ui-traces-statusline-chromium"}
{"package": "statusline", "engine": "firefox", "name": "browser (statusline, firefox)", "part": "", "traces": "ui-traces-statusline-firefox"}
```

## Collection: every id in exactly one part

For each of the 14 packages of `BROWSER`, in both engines, the browser tests were
collected unsplit with the workflow's own command plus `--collect-only -q`
(`uv run --locked --all-packages --all-extras pytest -m browser --ui-browser <engine> -n
auto --durations=20 --ui-traces ui-traces --collect-only -q`, run from the package's
folder), then once per part with `MOXI_TEST_PART=k/n`, for the table's n and, for the
launcher and ui, n = 1 to 5. 147 collections in all. For every one: each id in exactly
one part, none twice, none missing, none extra, each part's ids exactly the unsplit
list's `[k-1::n]`; every part exited 0 (none was empty). Collecting starts no browser.

Determinism: the unsplit collection of all 28, and each part of the table's splits,
were collected a second time with `PYTHONHASHSEED=4242` (the first with 0): identical
(35 such collections). Under xdist, `--collect-only` doesn't start workers, so `-n 2`
was shown by running: every part of the launcher ran under `-n 2` (above), where xdist
refuses workers that collect different tests, and the counts equal the collection's;
and the kit's own test runs a part under `-n 2`.

| Package | Engine | n | Unsplit | Per part | Sum |
|---|---|---|---|---|---|
| ui | chromium | 1 (table) | 380 | 380 | 380 |
| ui | chromium | 2 | 380 | 190 / 190 | 380 |
| ui | chromium | 3 | 380 | 127 / 127 / 126 | 380 |
| ui | chromium | 4 | 380 | 95 / 95 / 95 / 95 | 380 |
| ui | chromium | 5 | 380 | 76 / 76 / 76 / 76 / 76 | 380 |
| ui | firefox | 1 | 380 | 380 | 380 |
| ui | firefox | 2 (table) | 380 | 190 / 190 | 380 |
| ui | firefox | 3 | 380 | 127 / 127 / 126 | 380 |
| ui | firefox | 4 | 380 | 95 / 95 / 95 / 95 | 380 |
| ui | firefox | 5 | 380 | 76 / 76 / 76 / 76 / 76 | 380 |
| cache | chromium | 1 (table) | 80 | 80 | 80 |
| cache | firefox | 1 (table) | 80 | 80 | 80 |
| comms | chromium | 1 (table) | 113 | 113 | 113 |
| comms | firefox | 1 (table) | 113 | 113 | 113 |
| launcher | chromium | 1 | 320 | 320 | 320 |
| launcher | chromium | 2 (table) | 320 | 160 / 160 | 320 |
| launcher | chromium | 3 | 320 | 107 / 107 / 106 | 320 |
| launcher | chromium | 4 | 320 | 80 / 80 / 80 / 80 | 320 |
| launcher | chromium | 5 | 320 | 64 / 64 / 64 / 64 / 64 | 320 |
| launcher | firefox | 1 | 320 | 320 | 320 |
| launcher | firefox | 2 | 320 | 160 / 160 | 320 |
| launcher | firefox | 3 (table) | 320 | 107 / 107 / 106 | 320 |
| launcher | firefox | 4 | 320 | 80 / 80 / 80 / 80 | 320 |
| launcher | firefox | 5 | 320 | 64 / 64 / 64 / 64 / 64 | 320 |
| usage | chromium | 1 (table) | 188 | 188 | 188 |
| usage | firefox | 1 (table) | 188 | 188 | 188 |
| loadout | chromium | 1 (table) | 54 | 54 | 54 |
| loadout | firefox | 1 (table) | 54 | 54 | 54 |
| projects | chromium | 1 (table) | 116 | 116 | 116 |
| projects | firefox | 1 (table) | 116 | 116 | 116 |
| sessions | chromium | 1 (table) | 407 | 407 | 407 |
| sessions | firefox | 1 (table) | 407 | 407 | 407 |
| turns | chromium | 1 (table) | 72 | 72 | 72 |
| turns | firefox | 1 (table) | 72 | 72 | 72 |
| services | chromium | 1 (table) | 151 | 151 | 151 |
| services | firefox | 1 (table) | 151 | 151 | 151 |
| connector | chromium | 1 (table) | 1 | 1 | 1 |
| connector | firefox | 1 (table) | 1 | 1 | 1 |
| rounds | chromium | 1 (table) | 139 | 139 | 139 |
| rounds | firefox | 1 (table) | 139 | 139 | 139 |
| repo | chromium | 1 (table) | 79 | 79 | 79 |
| repo | firefox | 1 (table) | 79 | 79 | 79 |
| statusline | chromium | 1 (table) | 6 | 6 | 6 |
| statusline | firefox | 1 (table) | 6 | 6 | 6 |

"(table)" marks the table's number of parts for that package and engine.

## Suites run

All as an ordinary (non-root) user, umask 022, `UV_PYTHON=3.12`, in each package's own folder.

| Suite | Result | Wall |
|---|---|---|
| packages/moxi-dev, whole (`pytest -q -n 4`) | 2769 passed, 17 skipped, 0 failed | 86 s |
| packages/publishing, whole (`-n 4`) | 1321 passed, 1 skipped | 42 s |
| packages/rounds `tests/test_ci.py tests/test_ci_refs.py` (`-n 4`) | 258 passed | 11 s |
| moxi-dev `test_workflows.py test_ci_pick.py test_kit_names.py` | 199 passed | 2 s |
| Collection proof (above) | 147 collections, no fault | a few minutes |
| Launcher browser parts on Chromium (above) | 640 passed over 5 part runs + 320 whole | 54 minutes |
| `moxi-dev check --only lint` (repo root) | fail only on the known `_wmi` finding (deptry DEP001, `packages/moxi-dev/tests/test_kit.py:936`, the line the brief names, moved by the tests added above it) | 49 s |
| `moxi-dev check --static` (repo root, new files staged) | exit 0: tags, refs, names, ruff, renames, release, pronouns, machine, times, reads pass | 349 s |

Five times under `-n 2`, the tests that start processes or a socket
(`tests/test_ci_every_part.py` and `tests/test_kit.py -k part`): 33 passed each time,
in 12.2, 11.4, 12.9, 11.8 and 11.2 s.

No failures of mine. The browser tests other than the launcher's were not run (only
collected). Firefox could not be installed here (above).

## Decisions

Each reading the brief gave, and what was found:

- The split (minor; forecloses nothing). Every nth test of what `-m browser` and `-k`
  leave, in collected order, through `MOXI_TEST_PART` beside `MOXI_TEST_SHARD`,
  documented in the kit's "Selection" and the README, cleared by `moxi-dev check`.
  `MOXI_TEST_SHARD` could not serve: it takes only a power of two and hashes before
  pytest's `-m`, so it splits the whole collection, not the browser tests. Its rule and
  the pre-check are untouched. Module fixtures cost about 42-50 s a part (measured
  above), under a minute, so not whole files.
- The missing part (major in effect, minor in code; forecloses nothing). The job
  `browser (every part)`, as described, in both workflows and the pick's table
  (`EVERY_PART`, `picked_for`, `whole_jobs`). It reads
  `/actions/runs/<id>/jobs?filter=latest`, every page. No smaller way closes the hole
  with the lander as it is: a pattern reads only what it finds, and a job named
  exactly reads `red` when skipped, which a candidate that picks no browser package
  would be. A job key `browser-every-part`, its name `browser (every part)`.
- It is gating: `full-jobs` names it. No Windows or macOS job gets a new `needs`; no job
  needs it.
- `picked for browser (*):` lists the jobs' names, `browser (every part)` last, `[]`
  when none.
- The part's number is in the name only where a package has more than one part; the
  traces' artifact name likewise.

Decisions the brief left open:

- The rows carry the job's `name`, the `part` (`k/n`, or empty) and the `traces`
  artifact name, and the job is named `${{ matrix.name }}` (minor). The pick then is the
  one place names are made; the workflow has no expression to build them. If GitHub
  shows a skipped matrix with an empty name, the lander reads it by the pick's `[]`
  line, as today.
- The pick's `browser` output holds rows, not packages (minor). `check.yml` has its own
  pick and its own `browser` output; it is unchanged.
- `--durations=20` for the slowest list (minor).
- The count's limit is 10 minutes; its `permissions` are `actions: read` and
  `contents: read` (a job's `permissions` replaces the workflow's, and the checkout
  needs `contents`).
- A test held a rule this build had to change: no ci.yml job needed `browser`
  (`test_no_job_waits_for_web_and_ci_s_jobs_wait_for_no_gating_job`). It now allows the
  count alone, and asserts no job needs the count.

Found and not acted on:

- `sessions` has the most browser tests of any package (407, against the launcher's
  320) and is not split: the brief gave no GitHub time for it. Look at its job's time on
  the first real run; a split is one line of `BROWSER_PARTS`.
- `connector` has one browser test and `statusline` six; with any n above that a part
  would be empty and fail, which is as wanted.
- `tools/ci/pick.py`'s docstring cites `` `TABLE` ``, a name the file doesn't define; left
  as it was.

## What is left to see on the first real run

- The pick job writes the `browser` rows, and GitHub shows exactly the 32 names of the
  table (and `browser (every part)`), no matrix values added; the names equal
  `full-jobs`.
- Each part collects the count above (launcher 160/160 on Chromium and 107/107/106 on
  Firefox, ui 190/190 on Firefox; the job log's `collected` line).
- Each part's time on GitHub's runner, Firefox above all: the launcher's three Firefox
  parts were never run anywhere; the estimate is about 11 minutes each.
- `browser (every part)` reads the job list with its token (`actions: read`), pages it,
  counts all 32 and names each in its log; with nothing missing it passes.
- After `gh run rerun --failed`: GitHub re-runs a failed part and the jobs that need it,
  so the count runs again; whether `filter=latest` then lists the parts that passed in
  the first attempt (carried into the new attempt) has to be seen: if it does not, the
  count fails naming them as missing.
- How GitHub names the `browser` job when the pick gives no rows (`${{ matrix.name }}`
  empty): the lander reads that case by the pick's `[]` either way.
- The Windows and macOS jobs of `queue.yml` start after the last browser part ends (they
  need `browser`, the whole matrix), and are skipped when a part failed, as today.
- The ten slowest launcher tests on Firefox.

## Deploy steps for the lead

- The lander's setting: replace the `ci.yml` entry with the line under "The lander's
  setting". Nothing else changes in it: the `queue.yml` entry reads the parts and
  `browser (every part)` by its pattern `browser (*)` as it is.
- No store, config or interface number changed; no version changed.

## Owed by the lead on Windows and macOS

Each test file changed, none of which depends on Linux: `packages/moxi-dev/tests/
test_kit.py`, `test_kit_names.py`, `test_check.py`, `test_ci_pick.py`,
`test_workflows.py`, `test_ci_every_part.py` (new; a local HTTP stand-in on 127.0.0.1
and `sys.executable`), and `packages/rounds/tests/test_ci.py`.

## Before the local checks

- The commit's last line is `[skip ci]` and it carries no session link.
- The known `_wmi` deptry finding is the brief's; its line number moved to 936.

## The scan

`uv run --locked moxi publishing scan --ci --rev HEAD --from
b1dcc6de8fe9e10c1d3bb6512f28cd26e8759555 .`, from the repo root, over both commits and
the tree: exit 0, no finding printed (its output is uv's build lines alone). Run again
after this section was written: see the final message for its exit code. My own read of
`git diff b1dcc6de8..HEAD`: no home path, machine name, user name, token or key; the
only token text is the workflow's `${{ github.token }}` and a made-up `a-token` in a
test.
