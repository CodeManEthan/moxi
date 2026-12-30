# Build report: stage B5, the usage package

Stage B5 of the design `design.md` (sections 2, 4, 5, 6, 8 and 9, and the stage's entry
in its data block), built in a cloud sandbox on branch `claude/cloud-build-buu-b5` from
the base commit 4deba3e786c73e6bd26651a0b2cd5288feddd501, four slices in the brief's
order, each committed and pushed with its tests green before the next. The package
touched is `usage` alone.

All runs below: the cloud sandbox, Linux, 4 cores, Python 3.12, as a non-root user under
tini, `-n 2`, one pytest run at a time. Baseline at the base commit: the usage suite
3320 passed, 5 skipped (73 s).

## Slice 1: the saved guess and the saved result of an opening

Commit 42321a0f8 `usage: save a guess and a result for each opening of a group`.

### What it built

- `readings.py`: store step 12 adds columns to `usage_group_openings`, B1's table (no
  second table): `repo`; the guess `guessed_at`, `guess_part`, `guess_low`,
  `guess_high`, `guess_builds`, `guess_part_low`, `guess_part_high`,
  `guess_part_builds`, `guess_landed`; the result `result_at`, `result_total`,
  `result_parts` (JSON, part to size), `result_counted`, `result_uncounted`,
  `result_cloud_checks`, `result_complete`, `result_accounts` (JSON); and an index on
  `(repo, closed_at)`. Old rows keep NULL and read with no repo, guess or result.
- New `moxi_usage/usual.py`: `UsualRange`, `GroupGuess`, `GroupResult`, `GroupRecord`;
  `save_guess(group, opened_at, *, repo, guess)` and `save_result(group, *,
  opened_at=None, repo=None, cloud_checks=0, now=None)`, each saved once (a second save
  returns the record on record, unchanged); `group_records`, `repo_records`,
  `records_of`. The result is read from B1's `points.group_sums` in the same
  transaction. Sizes are never in an `as_dict`.
- `api.py`, `module.py`: interface 24, with the names above.
- Tests pinning the store's step and the interface numbers updated:
  `test_unscheduled_resets.py` (step 11 → 12), `test_page.py` and `test_room.py`
  (interfaces 1 to 24).

### Tests

New `tests/test_usual.py`: `test_an_opening_from_before_the_guesses_reads_with_none`,
`test_a_guess_is_saved_once_and_never_changed`,
`test_a_guess_with_no_range_is_saved_with_its_count`,
`test_a_guess_needs_its_opening_and_keeps_its_repo`,
`test_a_result_is_saved_once_after_the_close`,
`test_an_incomplete_result_is_saved_as_a_lower_bound_with_its_repo`,
`test_a_result_needs_an_opening_and_a_count_of_cloud_checks`,
`test_a_record_outlives_its_runs_and_its_json_holds_no_size`,
`test_interface_24_exports_the_guesses_and_results`.

Runs: the usage suite 3329 passed, 5 skipped (after the pinned tests and the
keep-sorted list were mended; a first run had 5 red, all of them this slice's own
pins). `moxi-dev check --only names packages/usage`: clean. `ruff check
packages/usage`: clean.

### What the next slice must know

The guess is built by the caller; slice 2 adds the function that makes it from the
repo's results.

## Slice 2: a repo's two ranges

Commit 60299a05a `usage: give a repo its usual ranges from its newest complete openings`.

### What it built

- `usual.py`: `NEWEST = 40`, `NEEDED = 20`, `CUTS = 10`, the same numbers as rounds'
  `usual_time.py`, with a module-doc line saying the two are kept the same.
  `usual_ranges(repo, *, part)` and `ranges_of(records, *, repo, part)` give
  `UsualRanges`: the whole and the part's range, each the first to the last cut of
  `statistics.quantiles(sizes, n=10)` over the newest 40 openings of the repo that
  closed as finished with a complete saved result, both ends None under 20; with
  `landed` (finished openings from the oldest used on), `incomplete` (of those, left
  out), `cloud_checked` (used ones whose caller named a cloud check) and the accounts
  they ran on. `guess_group(group, repo, *, opened_at, part, now=None)` opens the
  group and saves the ranges as they stand as its guess.
- `api.py`, `module.py`: `usual_ranges`, `guess_group`, `UsualRanges` on interface 24.

### Tests

`test_a_repo_with_under_20_complete_openings_has_no_range`,
`test_a_repos_ranges_run_from_the_10th_to_the_90th_percentile`,
`test_the_ranges_take_the_newest_40_and_count_the_landed_from_the_oldest_used`,
`test_a_group_opened_with_its_guess_keeps_the_ranges_as_they_stood`.

Runs: the usage suite 3333 passed, 5 skipped. Names and ruff clean.

### What the next slice must know

Ranges stay in the size; rounding outward is done where they are shown in points.

## Slice 3: held or not, and the steady-rate rule

Commit 2bdd85d82 `usage: say whether a saved result held, and show no figure on a rate
not steady`.

### What it built

- `usual.py`: `held(record)` → `Held(state, is_judged)`, states `inside`, `above`,
  `below` (judged: a complete result against a known range, both ends inside),
  `not known` and `above` for an incomplete one (its total a lower bound), `no guess`,
  `no range`, `dropped`, `no result` (`HELD_STATES`). `WeekFigure`, `week_figures`
  (a record) and `range_figures` (a repo's range): points of each account's week, as
  if all ran there, at the typical rate, the range's ends rounded outward to a tenth.
- `points.py`: `STEADY_SPREAD = 3.0`, `NOT_STEADY = "rate not steady yet"`,
  `is_steady`, `steady_frames` (a window whose conservative rate is over three times
  its optimistic one gets no rate and the reason), applied in `_shown_group`, the
  caller of `_window_costs` for `points group` (the lead's call); `WeekRate` and
  `week_rates`: each account's weekly window rate, none where not steady.
- `cli.py`: the doc of `points group` names the rule.

### Tests

`test_only_a_complete_result_with_a_range_is_judged` (13 cases),
`test_figures_are_points_of_each_accounts_week_with_the_range_rounded_outward`,
`test_a_weekly_rate_is_given_where_it_is_steady`,
`test_a_weekly_rate_that_is_not_steady_gives_no_figure`,
`test_an_account_with_no_weekly_window_has_no_weekly_rate`,
`test_points_group_shows_no_figure_on_a_window_whose_rate_is_not_steady`.

Runs: the usage suite 3351 passed, 5 skipped. B1's `test_groups.py` stays green under
the rule (its accounts' rates are steady). Names and ruff clean.

## Slice 4: the record command

Commit dc73f0e7a `usage: add points record, the record of guesses against results`.

### What it built

- `usual.py`: `usage_record(repo, *, now=None)` → `UsageRecord` with `RecordEntry`s
  (record, held, figures) for every closed opening of the repo, oldest first; `judged`
  and `inside` over the newest 40 judged, `share`; `incomplete`, `incomplete_above`
  and `no_guess` over the landed openings from the oldest of those judged on.
- `cli.py`: `moxi usage points record REPO [--json]`, exit 1 for a repo with no closed
  build. Text: `<repo>: inside its usual range N of the last M judged (P%); left out: X
  incomplete (Y of them already above), Z with no guess`, then a line per build: when
  it closed, how it held, `<Account>'s week: 0.3 (usual under 0.1 to 0.6) of 100` per
  account with a weekly rate, `at least` for a lower bound, `<Account>: rate not steady
  yet`, and `cloud checks not counted` where the caller named one.
- `access.py`: `("points", "record"): None`, so it is refused to an agent at
  `usage_cli = own` and `off`, as `points group` is.
- README (a section "Usual ranges, guesses and the record" under Usage points, the
  command list, the interface 24 example and paragraph) and CHANGELOG.

### Tests

`test_the_record_gives_the_share_that_held_and_what_was_left_out`,
`test_the_share_is_over_the_newest_40_judged`,
`test_points_record_prints_the_share_and_each_build_in_points_of_a_week`,
`test_points_record_shows_no_figure_on_a_rate_not_steady`,
`test_points_record_exits_1_for_a_repo_with_no_closed_build`; and in
`test_cli_access.py` the form `points record example` added to `NEVER_FORMS`.

Runs: the usage suite 3361 passed, 5 skipped (64 s). Names and ruff clean.
The touched package's browser tests in Chromium: `pytest packages/usage -m browser -n 2`,
234 passed in 595 s, in one part (under the 25-minute bound). No page file changed in
this stage, so no render test was added.

## Hand-in checks

- The whole usage suite at the tip: 3361 passed, 5 skipped (64 s); browser, 234 passed.
- `moxi-dev check --static`: passes (tags, refs, names, ruff, release, pronouns,
  machine, times, reads, starts).
- `moxi-dev check --only lint`: usage's import rules and deptry pass; the run as a
  whole exits 1 on one finding outside this stage, `packages/moxi-dev/tests/test_kit.py:960`
  `DEP001 '_wmi' imported but missing` (a Windows-only module seen from Linux). That
  file is unchanged since the base, so it reads the same at the base; it was not run
  there and is not mended here.
- No test added here waits on time, a process or a socket, so no fivefold repeat is
  owed.

## The done-when line, against the tests

- "gives a repo's two ranges from its newest 40 complete landed groups or says it has
  under 20": `test_a_repo_with_under_20_complete_openings_has_no_range`,
  `test_a_repos_ranges_run_from_the_10th_to_the_90th_percentile`,
  `test_the_ranges_take_the_newest_40_and_count_the_landed_from_the_oldest_used`.
- "saves a guess and a result once for each opening of a group":
  `test_a_guess_is_saved_once_and_never_changed`,
  `test_a_result_is_saved_once_after_the_close`,
  `test_a_group_opened_with_its_guess_keeps_the_ranges_as_they_stood`.
- "says for a complete build with a guess whether its result fell inside and for an
  incomplete one above or not known": `test_only_a_complete_result_with_a_range_is_judged`.
- "the record command lists them with the share that held over the last 40 judged and
  how many were left out": the four `test_points_record_*` / `test_the_*` record tests.

## Decisions the design left open

Each with its weight and whether it forecloses anything. None forecloses a later stage.

1. **Names** (the design's were working names), by CONTRIBUTING.md. Weight: low.
   - Module `moxi_usage.usual`; the columns above, `guess_` and `result_` prefixed in
     the one table; JSON text for the parts and accounts.
   - `save_guess`, `save_result` (verbs that write), `guess_group`, `group_records`,
     `repo_records`, `usual_ranges`, `held`, `week_rates`, `week_figures`,
     `range_figures`, `usage_record`; types `GroupGuess`, `GroupResult`,
     `GroupRecord`, `UsualRange`, `UsualRanges`, `Held`, `WeekRate`, `WeekFigure`,
     `RecordEntry`, `UsageRecord`; bools `is_known`, `is_judged`, `is_complete`.
   - States `inside`, `above`, `below`, `not known`, `no guess`, `no range`, `dropped`,
     `no result`.
   - Command `moxi usage points record REPO`, a child of `points` beside `points
     group`: the design calls it "the record", and it shows points.
2. **The second range is of a part the caller names** (`part=`), not a fixed
   `builder`: usage reads no meaning into labels (B1's rule). Weight: medium. B3 passes
   its building part's name to `guess_group`; the part's name is saved with the guess.
3. **The repo is saved on the opening**, given with the guess or with the result (the
   one pass over 90 days has results and no guesses), and a second, different repo is
   refused. Weight: medium.
4. **The result is a separate call after `close_group`** (`save_result`), not part of
   B1's `close_group`. Both are safe to repeat, so "a close that failed is made again"
   holds for both. Weight: medium; B3 calls `close_group` and then `save_result` with
   the count of cloud checks.
5. **A guess made while the repo has under 20 is still saved, with no range**; it
   reads `no range`, is not judged, and is counted with "no guess" in the record's left
   out. Weight: low.
6. **Ranges are kept unrounded in the size**, low end never under 0; rounding outward
   is done where they are shown, to a tenth of a point (low down, high up), and a low
   end under a tenth reads `under 0.1`. Weight: low.
7. **A complete opening with no run of the part** counts 0 in the part's range. Weight:
   low.
8. **Inside includes both ends** of the saved range, compared in size. Weight: low.
9. **What the ranges and the record rest on**: `landed` counts the finished openings
   from the oldest one used on, so "from 40 of the last 93 landed"; the record's left
   out counts the landed openings from the oldest of the 40 judged on, a landed one
   with no result saved counted as incomplete, a dropped one in neither. Weight: low.
10. **The steady-rate rule** is conservative rate > 3 × optimistic rate of the window
    (an optimistic rate of 0 is never steady). In `points group` it is applied in
    `_shown_group`, the caller of `_window_costs`, as the lead asked; `points jobs` and
    `points` itself are not changed. Weight: medium.
11. **Which accounts get a figure**: those the opening's counted runs ran on (saved
    with the result), or for a range those the used openings ran on, that have a rate
    on a weekly window; an account with no weekly rate gets no line. Figures use today's
    typical rate for the guess and the result alike (section 7.1). Weight: low.
12. **The record lists every closed opening of the repo**, dropped ones included,
    oldest first. Weight: low.
13. **No setting and no switch** was added. Nothing to record as a switch.

A new restriction or lost capability the design did not ask for: none shipped.

**Without the module-shaping skill** (not here), the public surface was shaped by
CONTRIBUTING.md and by B1's way: new names on a new interface number (24), keyword-only
options, result types with `as_dict()` that name what is unknown and hold no size, one
new module beside `groups.py`, the steady rule next to the rates in `points.py`.

## For the lead

- **rounds' line.** `moxi_rounds/usual_time.py` needs one comment line beside `NEWEST`,
  `NEEDED` and `CUTS` (not mine to change): "usage's usual ranges use the same numbers
  (`moxi_usage.usual`: `NEWEST`, `NEEDED`, `CUTS`); keep the two the same."
- **Deploy step.** The readings store (`STATE/usage/readings.db`) moves to step 12 the
  first time the new usage opens it; an older usage then refuses that store as too new.
  Like step 11: the install needs the restart list.
- **For B3.** `guess_group(group, repo, opened_at=..., part=<building part>)` at
  commission; at landing `close_group(...)` then `save_result(group, repo=repo,
  cloud_checks=N)`; at a drop `close_group(..., outcome=GROUP_DROPPED)` (a result may be
  saved too; it enters no range). Load usage with `interface=24`.
- **For B4 and B6.** `usual_ranges` + `week_rates` + `range_figures` for a stage not
  yet commissioned; `group_records` + `held` + `week_figures` for a commissioned or
  landed build; `WeekFigure.reason` is `rate not steady yet` where no figure is shown.

## The cloud session

**The notes copy.** At `/home/user/moxi-notes`, beside the checkout at `/home/user/moxi`:
746M (`du -sh`), 35,919 files outside `.git`. How long its clone took can't be told from
here: its files were written between 00:06:07 and 00:06:08 UTC, before my first command
(00:06:14). Nothing in it was changed.

Read, all in `notes/designs/build-usual-usage`: `cloud-prompt-b5.md`,
`brief-b5-build-1.md`, `base-b5-1.md` (it holds the commission block only),
`note-b5.md`, `slices-b5.txt`, `design.md` (sections 1 to 10 and the data block),
`b1-build.md` (its decisions), `lead-notes.md` (the lines for B5), and the "What to
check" part of `queue-buu-b5-vb1.md`.

Sent to and not there:
- the module-shaping skill (the commission's checklist): not in this place; I went on
  without it (see the decisions).
- the commit skill and `moxi repo rules`: not here; commits follow the repo's own
  style with `[skip ci]` as the last line, as the cloud prompt says.
- `reports/2026-12-29-usage-store-step-11.md` (named in `lead-notes.md`): not needed
  for this stage; not looked for.
- No picture was named.

**What this session could not do** that a builder on the lead's computer does:
- the rounds commands (claim, next, check, merge-target, finish, switch): no round
  store here; no switch was needed.
- Windows (mini-2) and macOS (mac-1) runs: none made, owed below.
- Firefox and WebKit browser runs, the render set, a look at a render picture.
- the commit step with `moxi repo rules` and its Commit-Check trailer.
- the module-shaping and commit skills.

**What I had to install or work around.**
- uv's `native-tls` in `/etc/uv/uv.toml`, the `checker` user, uv and the CA bundle
  copied, tini from apt: about 1 minute together.
- Chromium: Playwright asks for revision 1248; the preinstalled one is 1243, linked
  under `/home/checker/.cache/ms-playwright/chromium-1248` (and the headless shell):
  under a minute; the browser suite ran with it.
- The harness moved several foreground test runs past 2 minutes to the background by
  itself; each was waited on to its end before the next.
- The ref `ci/queue-4deba3e786c7-1119` was gone; the commit fetch by its id worked.

**Times (UTC, 2026-12-30).** First command 00:06:14; last push the report's, about 00:55. Test and check
runs took about 27 minutes of the wall time (the browser suite 10, the static and lint
checks 4, the usage suites and the names checks the rest).

**Tokens** (this session's transcript, `/root/.claude/projects/-home-user/<session>.jsonl`,
each assistant message counted once by its id, taken at 00:53:51 UTC, before the report's
commit): input 222, cache read 18,818,503, cache write 213,888, output 78,587, over 116
requests.

## Hand-in

state: done
left: none
owed: Windows run of the usage suite on mini-2: `uv run --locked python -m pytest packages/usage -n 2` (in a job folder under `$HOME\moxi-work\<job id>`)
owed: macOS run of the usage suite on mac-1: `uv run --locked python -m pytest packages/usage -n 2`
owed: Firefox and WebKit runs of usage's browser tests: `uv run --locked python -m pytest packages/usage -m browser -n 2 --browser firefox` and `--browser webkit`
owed: the scoped check in the cloud by the lead or the queue: `moxi rounds check moxi/build-usual-usage B5 --wait`
owed: rounds' comment line in `packages/rounds/src/moxi_rounds/usual_time.py` that names usage's copy of the numbers (see For the lead)

All four slices are built, in commits 42321a0f8 (S1), 60299a05a (S2), 2bdd85d82 (S3)
and dc73f0e7a (S4) on `claude/cloud-build-buu-b5`, each pushed with the usage suite
green. Nothing of the stage is in the tree uncommitted. The brief has the builder
finish; I hand in instead, and the lead queues the finish. The deploy step (store step
12) is under For the lead.
