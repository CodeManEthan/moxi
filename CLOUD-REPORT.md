# Build report: stage B1, the usage package

Branch `claude/cloud-build-buu-b1`, from base `a1b34f74b9e9cf30c4f59bcb3f5304510d113dbb`.
Built in a cloud session, not on the lead's computer; what that changes is in
"The cloud session" below.

## Slice 1: B1, the whole stage

**Commit:** `02279ac3eee4745405be36dc2f4c8ab69430407a`, "usage: label a run with its group
and part, and sum a group's runs". 16 paths, all under `packages/usage`.

### What it built

- **The label columns.** `usage_jobs` gains `label_group` and `label_part`, NULL for a
  run with no label, with an index on `(label_group, started_at)`. The readings store
  goes from step 10 to step 11 (`readings.STEPS`).
- **The label at a run's start.** `begin_job(..., group=None, part=None)`: both or
  neither. A repeated call sets the label on a row that has none and is refused when
  the row holds another.
- **Labelling a run later by its id.** `groups.label_run(run_id, group, part)` sets the
  label only on a run that has none and returns the `RunLabel` the run holds
  afterwards, or None when usage has no record of the run.
- **Openings.** New table `usage_group_openings` (group, opened, closed, outcome,
  missing runs), written by `open_group` and `close_group` and read by
  `group_openings`. A group can be opened again after it closed; openings of one group
  never overlap; a close with an `opened_at` no opening has records the whole opening
  at once (the design's "closed with no opening on record"). Repeating a call with the
  same facts changes nothing.
- **Keeping a labelled run until its group closes.** `jobs.prune_store` no longer
  deletes an ended run that belongs to an opening still open, whatever
  `points.history_days` is. The setting's `doc` line says so.
- **The sums by group with the completeness rule.** `points.group_sums` (in sizes,
  internal, for the next usage stage) and `points.group_usage_points` (public, in
  points of each account window, no size in its JSON): the whole and each part with
  runs counted, not counted and that started no turn, every run read with its state,
  `is_complete` and the reasons it is not. A run counts to the opening that was open
  when it started (`opened_at <= started_at < closed_at`).
- **Command output.** `moxi usage points group GROUP [--json]` prints every opening of
  the group, oldest first. It exits 1 for a group with no opening. It is in
  `access.COMMANDS` as a command `usage_cli = own` never admits.
- **Interface 23** in `module.py`, `api.py` and the README: `label_run`, `RunLabel`,
  `open_group`, `close_group`, `group_openings`, `GroupOpening`, `GROUP_FINISHED`,
  `GROUP_DROPPED`, `group_usage_points`, `GroupUsagePoints`, `GroupPartPoints`,
  `GroupRun`.
- **Docs.** README (Usage points, Commands, the interface list and example), the
  module docs of `jobs`, `points`, `cli`, `api`, and a CHANGELOG bullet.
- **Inside `points.py`**, three pieces that existed inline were made shared so the
  profiles and the groups go by one rule: `_stored_runs` (the query), `_run_state` (a
  run's state and size) and `_window_costs`. Work profiles answer as before.

No page file and no web source changed, so no render test was added.

### The done-when line, against the tests

All in `packages/usage/tests/test_groups.py` (29 tests, new):

| Clause | Tests |
|---|---|
| job rows with a label | `test_a_run_begins_with_its_label_and_one_without_has_none`, `test_a_repeated_begin_sets_a_missing_label_and_refuses_another`, `test_a_label_is_two_texts_given_together`, `test_a_store_from_before_labels_keeps_its_runs_with_none` |
| the total by part, runs counted and not counted, whether it is complete | `test_an_opening_sums_its_runs_by_part_and_is_complete_once_closed`, `test_a_run_not_counted_makes_the_figure_a_lower_bound_and_the_opening_incomplete`, `test_an_opening_with_no_counted_run_or_a_missing_run_is_incomplete`, `test_a_groups_json_holds_no_size` |
| a run counting to the opening that was open when it started | `test_a_run_counts_to_the_opening_that_was_open_when_it_started`, `test_a_group_opens_again_after_it_closed_and_openings_never_overlap`, `test_a_close_with_no_opening_on_record_records_the_whole_opening` |
| a run can be given its label later by its id | `test_a_run_is_labelled_later_by_its_id_and_keeps_a_label_it_has` |
| a run whose group is open outlives the day count | `test_a_labelled_run_of_an_open_opening_outlives_the_retention_days`, `test_beginning_a_run_prunes_and_keeps_the_open_openings_runs` |
| command output | `test_points_group_prints_each_opening_with_its_parts`, `test_points_group_exits_1_for_a_group_with_no_opening` |
| the interface | `test_interface_23_exports_labels_groups_and_their_sums` |

Tests changed because the change moves what they pin: `test_page.py` and `test_room.py`
(interfaces 1 to 23), `test_unscheduled_resets.py` (the store ends at step 11),
`test_cli_access.py` (`points group` among the forms `own` never admits).

### Runs (all in the cloud sandbox, Linux, 4 cores, Python 3.12)

| Run | Result |
|---|---|
| `pytest packages/usage/tests -n 2`, first whole run | 3308 passed, 5 skipped, 4 failed: the four pins named above, then updated |
| `pytest packages/usage/tests -n 2`, second whole run (run again because tests changed) | **3313 passed, 5 skipped**, 60 s |
| `pytest packages/launcher/tests/test_forkbase.py packages/launcher/tests/test_tick.py -n 2` (the two files outside usage that call `begin_job`) | 497 passed, 1 skipped |
| `pytest packages/usage/tests -m browser -n 2`, Chromium, part 1 (`-k` files a, b, c, f, h, i, m) | 85 passed, 175 s |
| the same, part 2 (the other files) | 144 passed, **4 failed**, 463 s |
| `moxi-dev check --static` | pass (tags, refs, names, ruff, release, pronouns, machine, times, reads, starts) |
| `ruff check packages/usage` | pass |
| `moxi-dev check --only lint` | usage passes (3 import contracts kept, deptry clean); the run exits 1 on `moxi-dev` |

**The four red browser tests are red at the base as well** (run at
`a1b34f74` with the work stashed: 4 failed). They are in
`test_browser_windows.py`:
`test_the_heading_names_the_leading_windows_periods_and_a_bar_each` and
`test_the_inspector_gives_the_open_periods_figures_models_and_dearest_sessions`, each
for the 12-hour and 24-hour clock. The page writes a weekly window that ends in the next
year as `Dec 26 to 2027-01-01` and the tests expect `Dec 26 to Jan 1`. It shows on any
day whose window crosses the year's end. Not mended: it is page code outside this
stage.

**The lint failure is outside this build's files:** deptry on `moxi-dev`'s tests,
`tests/test_kit.py:960: DEP001 '_wmi' imported but missing from the dependency
definitions`. Not run at the base; the build changes nothing under `packages/moxi-dev`.

No test added or changed waits on time, a process or a socket, so there were no five
repeats to run.

### What the next stage must know

- B5 gets sizes from `points.group_sums(conn, opening, table=...)`: `whole.size` and
  each part's `size` are the internal sizes, `is_complete` and `reasons` carry the rule.
  Nothing public carries a size.
- A closed opening's runs are deleted at the next `begin_job` once they are past
  `points.history_days`. B5 must save the result when the group closes, before that.
- The opening row is keyed `(label_group, opened_at)`. B5's guess and result can be
  columns on it or a table with that key.
- A close on record is not changed: `close_group` with other facts raises ValueError.
  B3's "a close that failed is made again" is a repeat with the same facts and works.
  A later correction of `missing_runs` would need a new call that this stage did not
  build.
- B2 passes `group=` and `part=` to `begin_job`; a launcher that talks to an older
  usage must load interface 23 before it passes them.
- B3 states what only rounds knows through `missing_runs` at the close: an agent run
  usage has no record of (`label_run` returned None), a claim by a session that was not
  a queue run, and a build whose builder's run is not among the counted runs.

## Decisions the design left open

Each with its weight and whether it forecloses anything. None forecloses a later stage.

1. **Names** (the design's were working names), by CONTRIBUTING.md's rules. Weight: low.
   - Columns `label_group` and `label_part`, not `group` and `part`: `GROUP` is an SQL
     keyword and would need quoting in every statement.
   - Parameters `group` and `part` on `begin_job` and `label_run`, as the design names
     the two texts.
   - Table `usage_group_openings`; module `moxi_usage.groups`.
   - `label_run`, `open_group`, `close_group`, `group_openings`, `group_usage_points`
     (beside `job_usage_points`), `group_sums`.
   - Outcomes `finished` and `dropped`, not `landed`: usage does not interpret the
     label, and the design keeps the columns open to other grouped work.
   - `missing_runs`: a count, so it carries no unit.
   - Bools as questions: `is_open`, `is_complete`, `is_counted`, `is_lower_bound`.
   - Command `moxi usage points group GROUP`, a child of `points` like `points jobs`.
2. **The openings are recorded in this stage.** Weight: medium. The design places "one
   small table, a row per opening" in B5, but two clauses of B1's done-when need to
   know when a group was open. B1 builds the smallest record that answers them and
   leaves the guess, the ranges and the saved result to B5.
3. **What "open" means for keeping a run.** Weight: medium. A run is kept past the day
   count only when its group has an opening on record that is not closed and the run
   started in it. A labelled run whose group was never opened here is deleted as
   before. The other reading, keeping every labelled run until a close arrives, would
   grow the store without bound on any install where nothing closes groups (a project
   that labels runs through the queue's option and has no rounds). Consequence for B3:
   a build commissioned before B3 exists has no opening, so its runs past
   `points.history_days` (90 by default, the same span as B3's one pass) are gone when
   it is closed.
4. **Completeness, usage's share of the rule.** Weight: medium. An opening is complete
   when it closed as `finished`, at least one run is counted, none is not counted, and
   `missing_runs` is 0. "Its builder's run is a counted queue run" and "every claim came
   from a counted queue run" need a meaning for the part, which usage does not read;
   rounds states them through `missing_runs` (see above).
5. **A run that started no turn** (outcome `launch-failed` or `synthetic-error` and no
   model's tokens) is neither counted nor not counted, and does not make an opening
   incomplete. Weight: medium. It is the rule work profiles already use; the README's
   existing caution holds here too: such a run may have begun a turn, and then its
   spend is missing.
6. **A run that left a token class out** is not counted, but adds what it reported, so
   the figure stays a lower bound. Weight: low.
7. **`label_run` never changes a label a run already has**, and says which it holds.
   Weight: low. The design gives a label at the close only to "a run with no label".
8. **What the command prints.** Weight: medium, and one point for the lead. Each line
   gives the cost on every account window that has a rate, as `points jobs` does, with
   `at least` where a run is not counted, and a part's share of the whole only when no
   figure is a lower bound. The design's rule that an account whose rate is not steady
   shows no figure is in section 5, which is B5's; this command does not apply it. If
   it should hold here too, B5 can put its test in `_window_costs`' caller.
9. **`points group` is refused to an agent at `usage_cli = own` or `off`**, like every
   account-wide command. Weight: low.
10. **No setting and no switch was added.** Nothing to record as a switch.

A new restriction or lost capability the design did not ask for: none shipped.

**Without the module-shaping skill** (not in this place), the public surface was shaped
by CONTRIBUTING.md and by what usage already does: new names on a new interface number,
keyword-only additions to `begin_job`, result types with `as_dict()` that name what is
unknown, one new module for the stored records and the sums beside the code that sizes
tokens.

## Deploy steps for the lead

- None to run. The readings store (`STATE/usage/readings.db`) moves to step 11 the
  first time the new usage opens it; an older usage then refuses that store as too new.

## The cloud session

**The notes copy.** At `/home/user/moxi-notes`, beside the checkout at
`/home/user/moxi`. 728M (`du -sh`), 34,968 files outside `.git` (35,001 with it). How
long its clone took can't be told from here: its checkout was written between
10:57:41 and 10:57:44 UTC, before the first command. Nothing in it was changed.

Read, all in `notes/designs/build-usual-usage`: `cloud-prompt-b1.md`,
`brief-b1-build-1.md`, `base-b1-1.md`, `note-b1.md`, `lead-notes.md`,
`b1-commission.txt`, `slices-b1.txt`, `design.md` (whole).

Sent to and not there:
- the module-shaping skill (named in the commission block and the lead note): not in
  the copy. Went on without it; see the decisions.
- the commit skill (the repo's lines): not there. Committed as the cloud prompt says.
- `b1-build.md` and earlier stages' build reports (the brief's role section and the
  repo's lines): none in the round folder. B1 is the first stage and no slice was
  committed before this one, so nothing was missing for the work.
- `facts-verified.md`, `verify-v1.md` and `recheck-v3.md` are there; the design cites
  them and the brief does not send the builder to them. Not read.

**What this session could not do that a builder on the lead's computer does.**
- The rounds commands (claim, next, check, merge-target, finish, switch): no round
  store here. No switch was due.
- The test machines: no Windows run and no macOS run.
- The commit step: no `moxi repo rules`, so no Commit-Check trailer.
- Skills: none of the ones named are here.
- Firefox and WebKit browser runs, and render pictures.

**Installed or worked around.**
- uv set to trust the system certificates, a `checker` user, uv and the CA bundle
  copied for it, tini from apt: about 10 s in all.
- `uv sync --locked`: 3 s.
- Chromium for Playwright: Playwright asks for revision 1248 and this place has 1243;
  linked 1243 under the 1248 names in `/home/checker/.cache/ms-playwright`. About
  1 minute. The browser tests ran on it.
- Long runs started detached with a log under `/home/checker`, as the prompt allows;
  none is still running.

**Times (UTC).** First command 10:57:47. Push of the build commit 11:30:32; the push
of this report follows it. Of about 33 minutes to the build's push, about 26 were test
and check runs.

**Token count** of this session, from its transcript under `/root/.claude/projects`,
each message id once, taken at 11:32:07 UTC: input_tokens 124, cache_read_input_tokens
12,149,085, cache_creation_input_tokens 237,133, output_tokens 71,433, requests 64.

## Hand-in

state: done
left: none
owed: the usage suite on Windows, on mini-2: `uv run --locked python -m pytest packages/usage/tests -n 2`
owed: the usage suite on macOS, on mac-1: `uv run --locked python -m pytest packages/usage/tests -n 2`
owed: usage's browser tests in Firefox: `uv run --locked python -m pytest packages/usage/tests -m browser -n 2 --ui-browser firefox`
owed: usage's browser tests in WebKit: `uv run --locked python -m pytest packages/usage/tests -m browser -n 2 --ui-browser webkit`
owed: the scoped check at the tip, by the lead or the queue: `moxi rounds check moxi/build-usual-usage B1 --wait`
owed: the whole suites of the packages that depend on usage; here only launcher's `test_forkbase.py` and `test_tick.py` ran

Stage B1 is built in one commit, `02279ac3`, on `claude/cloud-build-buu-b1`, and pushed.
The usage suite passes whole on Linux, and its browser tests pass in Chromium but for
four that are red at the base too (a date that crosses the year's end in
`test_browser_windows.py`). No render set is owed for this stage: it changes no page
file. The finish is the lead's to queue. One question for the lead is in decision 8: whether the
"rate not steady" rule should already hold in `moxi usage points group`.
