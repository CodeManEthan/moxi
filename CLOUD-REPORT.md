effort: high

# Report: percent warn-at marks (packages/usage)

Start commit: b61d8436b2f2576c421b2834a49bcc87244ddc7f (present after the fetch; `mark.py` has
`is_reminder`, `estimates.py` has `def line_of`). Branch: `claude/cloud-hr-b3-warn-at-percent`.
Build commit: one commit, 14 files, all under packages/usage.

## What was built, file by file

- `src/moxi_usage/thresholds.py`: `window_percent(mark)` (n for `<n>%`, ASCII digits, no
  leading zero, 1 to 90, else None, never raises) and `is_mark(value)` (a named mark or a
  percent mark; false for anything else). New constants `PERCENT_MIN`, `PERCENT_MAX`.
  `Threshold` gains a `words` slot (None unless a percent was worked out from a borrowed or
  assumed window; not in `as_dict`). `Point` gains `model_id`, the newest call's full model
  id (bracket suffix and date kept; not in `as_dict`). `point` gives a percent an
  unavailable `Threshold` whose reason is `30% is a share of the context window, not of the
  restart point` (`NO_CONTEXT` with no call folded), also on the path where the table can't
  be read. `floor_of` takes the lower of halfway and the threshold for a percent; named marks
  unchanged. `MARKS`, `MARK_MULTIPLES`, `multiple`, `cost_multiple`, `mark_exact` and the
  retired `threshold()` unchanged. Module docstring: percent marks and `model_id`.
- `src/moxi_usage/mark.py`: `_stamped` takes `MARKS` first and imports `thresholds` (for
  `is_mark`) only for a text ending in `%`. `_load` keeps a fired percent (same test).
  `AGENT_PERCENT_MARK = "2x"`, with its own comment, applied in `observe` to `wanted` for an
  agent only; `marks`, which `_persist` writes, keeps the launch's `30%`. `bound_thresholds`
  works out every percent first (`_bound_percents`, `_percent_window`, `_window_size`, all
  new), returns None for a point that asks for percents alone (no `estimates.apply`), and
  skips percents in the 90% cap loop; signature unchanged. `estimate_words(point, mark=None)`:
  for a percent the words on its own `Threshold`, else as before; `_step` passes the mark for
  the notice that is due. Docstrings: "Readers and purposes", the off-path import note,
  "Firing", "Delivery", "The estimate's line", "The floor", the `MARKS` comment, `_stamped`,
  `selected`, `_load`, `bound_thresholds`, `estimate_words`. `AGENT_PERCENT_MARK` added to
  `__all__` at its sorted place.
- `src/moxi_usage/estimates.py`: `percent_window(model, *, table, provider=None, env=None)`:
  the previous version's row window with `words(model, row)`, else
  `ASSUMED_WINDOW_TOKENS` with `estimated from an assumed 200,000-token window; <remedy>`.
  `apply` unchanged (it already skips what is no multiple). Docstring: the window and the
  words for a percent. Added to `__all__` in sorted place.
- `src/moxi_usage/marks.py`: `_in_force` tests a recorded mark with `thresholds.is_mark`;
  `mark` asks `estimate_words(point, wanted)` per purpose. First docstring item updated.
- `src/moxi_usage/api.py`: first line names 1 to 15 and 18 to 20; a note for interface 20;
  a bullet for `is_mark` under the warn-at mark; `is_mark` homed in `thresholds`
  (`("cost_multiple", "is_mark")`). `api.MARKS` is still the three names.
- `src/moxi_usage/module.py`: a note for 20; `INTERFACES` gains 20. 16 and 17 still not offered.
- `README.md`: "Context and the restart point" (the free-model sentence holds for the three
  marks only), "The warn-at mark" (values, what a percent is measured against, main session
  only and `2x` for an agent, borrowed or assumed window and its words, no early line),
  "From Python" (an interface 20 example, the list of interfaces).
- `CHANGELOG.md`: one bullet first under "## Unreleased". No version or floor changed.
- Tests: see below.

## Readings (decisions)

- a (minor): implemented exactly: `str.endswith("%")`, `isascii() and isdigit()`, first
  digit not `0`, 1..90. `"30%\n"` fails because it does not end with `%`; Arabic-Indic and
  full-width digits fail `isascii`. No regex, so `thresholds` still imports only `math`/`os`.
- b (minor): `-(-window * n // 100)` in whole numbers, `exact = window * n / 100`, no 90% cap
  on a percent (skipped in the cap loop and in `estimates.apply`). Confirmed
  `math.ceil(200_000 * 0.07) == 14_001` (one high).
- c (minor, with a divergence to know): the percent's window is looked up by `point.model_id`
  (= `Fold.model`, the full id) through `models.context_window` (reported, else table row by
  provider), or in `point.estimate.table` for an unpriced model. `<model>[1m]` gets the
  1,000,000-token variant window. Named marks keep the base id (`point.model`): see
  "Where a named mark and `moxi usage context` use different windows" below. Not changed.
- d (minor): neither harness nor own row: previous version's row window, else 200,000; also
  for a priced row without a window and for a call that names no model. A point with no call
  keeps the percent unavailable.
- e (minor): borrowed: `estimates.words(model, row)`; assumed:
  `estimated from an assumed 200,000-token window; ` + `remedy`. Never `standing ratios`.
  Shown in the notice's brackets and in `moxi usage marks` (`estimated` in JSON).
- f (minor): percents alone: `estimates.apply` is not called, so `point.estimate.words` stays
  None: no `_tell` line, no `told` entry, `session_estimates` empty. A named mark beside it
  brings the early line as today; an agent's `2x` on such a model brings it too (its point
  asks for `2x`, so `apply` runs).
- g (minor): the percent is worked out before and regardless of the point's reason, so it
  fires on an input price of 0 and on calls with no cache read; `2x` stays unavailable there
  (tested).
- h (minor): no ranking added; `_step` and `marks.mark` still sort as text. Page lists and
  `restart-point` still use `thresholds.MARKS` (three).
- i (minor): nothing beyond place 2 was needed: a `Crossing` carries `mark` `30%`, reminders
  copy `at` and threshold; re-arm below the fired threshold works (tested).
- j (minor): `floor_of` returns `min(halfway, threshold)` for a percent only.
- k (minor): stop.py untouched; no guard, no test.

Other decisions (all minor, none forecloses anything):
- The percent's words live on a new `Threshold.words` slot. `Threshold.__eq__` compares all
  slots, so two thresholds now also differ by `words`; it is None everywhere but a percent.
- `bound_thresholds` returns None for a point that asks for percents alone (no caller reads
  the return value then; stop.py and ceiling.py never pass a percent).
- `estimate_words` recognises a percent by `mark.endswith("%")` (a percent in `point.marks`
  is already validated) to stay import-free.
- `AGENT_PERCENT_MARK` is in `mark.__all__`, not in `api`.
- The window of a priced model is read from the model table under the event's `env` (the
  session's environment), as the named marks' cap already is. In the tests a stamps-only
  `env` therefore misses the test's config rows; the percent tests pass `{**os.environ,
  **stamps}`. Behaviour in a real session, whose `env` is its whole environment, is as
  intended.

## Every existing function changed

thresholds.py: `Threshold.__init__` (slot `words`), `Point` (slot `model_id`), `point`,
`floor_of`. mark.py: `_stamped`, `selected` (docstring), `_load`, `bound_thresholds`,
`estimate_words`, `observe`, `_step` (one call). marks.py: `_in_force`, `mark`.
api.py: `_HOMES`. module.py: `INTERFACES`. estimates.py: none changed (one added).
New: `thresholds.window_percent`, `thresholds.is_mark`, `thresholds._percent_reason`,
`mark._window_size`, `mark._percent_window`, `mark._bound_percents`,
`estimates.percent_window`.

## Where a named mark and `moxi usage context` use different windows (reading c)

- Listener, named marks: capped at 90% of `context_window(point.model, reported)`, the BASE
  id. On `claude-x[1m]` whose base row has 200,000, `1x`/`1.5x`/`2x` are capped at 180,000,
  while `moxi usage context` (and now a percent) use 1,000,000. Tested: `2x` on
  `claude-narrow-4-1[1m]` equals `2x` on `claude-narrow-4-1`.
- `moxi usage marks` (`marks.mark`) passes `ctx.window` (the full id's window, so 1,000,000
  on such an id) to `bound_thresholds` as if reported, so for named marks it caps at 900,000
  where the listener caps at 180,000: an existing divergence between `moxi usage marks` and
  the listener on `[1m]` ids with a smaller base row. Not changed.

## Sessions where a percent stays silent or fires at an unexpected count

- Intended: a subagent never fires a percent (it fires `2x`); a stamp of `95%`, `030%` etc.
  is silent; a session with no call has no mark; a catch-up read fires nothing until the next
  call (as for named marks).
- A model with no window known fires at an assumed 200,000-token window, so `30%` fires at
  60,000 even when the real window is 1,000,000; the line says it is an estimate.
- Claude Code may record the API model id without the `[1m]` suffix; then the percent (like
  `moxi usage context`) goes by the base row's window, not the 1M one. Consistent with
  `context`, but early or late against the real window. Not verified against a live session
  here: owed by the lead in the live look.
- `moxi usage context` rounds its percent, so it can read 30% slightly before the mark (b).
- No session found where a percent fires at a wrong count against its window.

## Tests added (and how each kind failed first)

The new tests were run against the start code's `src` (stashed) with the new tests in place:
51 failed, 23 passed. Kinds of failure: `AttributeError` (no `window_percent`, `is_mark`,
`percent_window`, `model_id`), listener silent where it must fire (a percent named no mark),
interface 20 refused, the interface-set tests' sets. The new tests that passed on the start
code pin unchanged behaviour: `3x` imports nothing, the whole-number arithmetic, and an agent
with only a percent crossing hearing nothing.

tests/test_thresholds.py:
- `test_a_percent_mark_is_n_percent_from_1_to_90` [1%, 30%, 90%]: `window_percent`,
  `is_mark`; `multiple`/`cost_multiple` None.
- `test_anything_else_is_no_percent_and_no_mark`: every text of reading a, plus full-width
  digits, `100%`, `-5%`, `%`, `off`, `""`, `3x`, None, 30, 0.3, a list: none a mark, none raises.
- `test_the_named_marks_are_marks_and_no_percent`: `MARKS` still three; `api.is_mark`.
- `test_the_point_leaves_a_percent_to_the_window`: reason, `NO_CONTEXT`, `model_id`, not in
  `as_dict`.
- `test_a_percent_threshold_is_the_least_whole_count_at_or_above_its_share`: 300,000 /
  14,000 / 60,001 / 900,000 (and 2,000 for 1% of 200,000).
- `test_a_percent_is_worked_out_in_whole_numbers`, `test_a_percent_has_no_mark_before_a_call`,
  `test_a_percents_floor_is_the_lower_of_halfway_and_its_threshold` (reading j numbers; 2x
  unchanged).

tests/test_mark.py (helpers `Session`, `Codex`, `notice`, `told`, `spawned`, `on_disk`,
`Handler`, `crossing_handler`, `reader_of`, `told_line`, `standing_at`, `_at`, `_floor`):
- `test_a_percent_stamp_is_a_mark_and_other_spellings_are_not`.
- `test_a_percent_fires_once_at_its_share_of_the_window`: nothing at 299,999, the whole line at
  300,000 once; `api.mark(..., live=False)` `30%`, 300,000, `fired`, no `estimated`; the text
  of `moxi usage marks`.
- `test_api_context_reads_30_percent_at_the_mark`: `api.context` percent 30.0 at the mark.
- `test_a_percent_goes_by_the_window_a_codex_record_reports`: 30% of a reported 500,000.
- `test_a_1m_id_fires_at_its_own_window_and_a_named_mark_keeps_the_base_window`: 300,000 not
  60,000; `api.mark` the same; `2x` unchanged.
- `test_an_unpriced_model_with_a_known_window_fires_exactly_and_says_nothing` [own row,
  reported]: no words, no early line, `session_estimates` empty.
- `test_a_borrowed_or_assumed_window_fires_and_says_it_is_an_estimate` [borrowed 300,000,
  assumed 60,000, priced-without-window 60,000]: notice words, no early line, marks text and
  JSON, `session_estimates` empty, no `told` key.
- `test_a_percent_beside_a_crossing_at_1x_keeps_the_early_line_and_its_own_words`.
- `test_a_percent_needs_no_price_and_no_cache_read_where_2x_does` [free, no reads].
- `test_an_agent_with_a_percent_stamped_is_warned_at_2x_and_the_file_keeps_30`: 200,000
  window; nothing at 30%, the `2x` line and the parent's; file `marks.notice` `30%`, agent's
  record `2x`; `api.mark` `30%`.
- `test_an_agent_with_only_a_percent_crossing_hears_nothing`.
- `test_a_percent_crossing_fires_rearms_and_fires_again`: `mark` `30%`.
- `test_a_percent_crossing_outlives_a_replaced_endpoint_and_is_reminded`: nothing twice;
  reminder with the same `mark`, `at`, threshold.
- `test_a_percent_crossings_owed_line_outlives_a_replaced_endpoint`.
- `test_a_percent_below_s_is_not_skipped_by_the_floor` (S 310,000, back to 290,000, fires at
  300,000), `test_a_percent_above_s_has_the_floor_halfway_and_2x_keeps_its_own`.
- `test_3x_imports_nothing_beyond_the_mark_module` (the two existing import tests unchanged).

tests/test_estimates.py:
- `test_a_percent_on_a_priced_model_with_a_window_does_not_import_estimates` (subprocess).
- `test_a_percent_on_an_unpriced_model_looks_in_the_points_own_table`: own-row window (no
  words, `estimate.words` stays None), borrowed with `2x` beside it, assumed words; per-mark
  `estimate_words`.

tests/test_contract.py: `test_interface_20_exports_the_test_of_a_warning_mark` (16 and 17
refused). tests/test_page.py: renamed to
`test_usage_offers_interfaces_1_to_15_and_18_to_20_and_no_other`, set and loop gain 20,
refused numbers 16, 17, 21. tests/test_room.py `test_room_is_on_usage_interface_6`: set
gains 20, loads 20.

No existing test was changed except the two that pin the interface list.

## Suites run (Linux, Python 3.12, as an unprivileged user, umask 022)

- Synced: `uv sync --locked --all-packages --all-extras --all-groups`; tests with
  `uv run --no-sync` in packages/usage.
- Whole usage suite without browser tests (53 files, four runs, `-n 4`):
  478 passed + 3 skipped (13 s); 429 passed (5 s); 854 passed (15 s); 678 passed (7 s).
  Total 2,439 passed, 3 skipped, 0 failed. Browser tests (`test_browser_*`) not run.
- Touched files after the last edit: 927 passed (test_mark, test_thresholds, test_estimates,
  test_contract, test_page, test_room, test_stop, test_ceiling, test_keep_sorted).
- Five runs under `-n 2` of the new tests that use threads (crossing handlers) or a
  subprocess (`-k "percent or 3x or imports"` over test_mark.py and test_estimates.py):
  22 passed, 22 passed, 22 passed, 22 passed, 22 passed (1.4 to 2.3 s each).
- `uv run --locked moxi-dev check --static` on the build commit: exit 0 (tags, refs, names,
  ruff, renames, release, pronouns, machine, times, reads all pass), 443 s.
- `uv run --locked moxi-dev check --only lint`: exit 1, only the known deptry `_wmi`
  finding in packages/moxi-dev/tests/test_kit.py (not mine); usage's lint steps pass. Run
  before a docstring-only reflow in mark.py; static was re-run after it.

## Failures and causes

None in packages/usage. Lint's `_wmi` finding is the known one from this sandbox.

## Owed by the lead

- Windows and macOS runs of each changed test file: tests/test_thresholds.py,
  tests/test_mark.py, tests/test_estimates.py, tests/test_contract.py, tests/test_page.py,
  tests/test_room.py. Nothing in them depends on Linux (no paths, no POSIX calls added).
- One live look at a real session stamped with a low percent (for example `MOXI_USAGE_WARN_AT=5%`),
  including whether Claude Code's recorded model id carries `[1m]`.
- The browser tests were not run here.

## Deploy steps

None: no config, setting, store or file schema change. The marks file may now hold `30%` as a
mark, which an older usage reads as off (it re-fires nothing; it just forgets the fired
percent). The launcher still refuses a percent `warn_at` until its own change lands.

## Scan

See the final message (run after this report's commit).
