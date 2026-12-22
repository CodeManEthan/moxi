effort: high

# Report: unknown-model line, packages/usage

Start commit: 28bfe4fa1e451fe4e1a09ac9a663bc8c1e49071f (taken as given, not the tip of its
ci/ branch). Branch: claude/cloud-umw-b3-unknown-model-line. One build commit, then this
report as a second commit.

None of this was in the start commit. Everything below is new in this build.

## What was built, file by file

- `src/moxi_usage/thresholds.py`: `Estimate` gets two slots, `window` (the window, in
  tokens, the estimated marks are capped to) and `assumed` (whether it is
  `ASSUMED_WINDOW_TOKENS`). They are None and False until `estimates.apply` sets them.
  `Point.as_dict` still leaves the estimate out.
- `src/moxi_usage/estimates.py`:
  - `apply` now keeps the window and `assumed` it already works out.
  - `_remedy` is now public as `remedy(table, *, env=None, now=None, count=1)`. With
    `count > 1` it gives the words for several models.
  - `names_config(said)` tells whether those words name the config row.
  - `line(model, said, *, window, assumed)` and `line_of(point)` make the one line from
    `words`.
  - `SessionEstimate` (with `as_dict`) and `session_estimates(session_id, *, harness=None,
    env=None)` are new.
  - Docstring and `__all__` updated.
- `src/moxi_usage/mark.py`:
  - `_Session.told` holds the models told, keyed by base id in insertion order.
  - `TOLD_KEY = "told"` names the marks file's key, and `told_record(rec)` checks one of
    its entries.
  - `_load` reads that key before the early return on `readers`.
  - `_persist` writes the key from memory and leaves it out when nothing was told.
  - `_tell` checks and records under the session's lock and adds the line with
    `session.wait`. `_step` calls it once the read is no catch-up and
    `estimate_words(found)` is set, and reports `changed`.
  - Docstring: a new "The estimate's line" part, and State updated.
- `src/moxi_usage/doctor.py`: `unpriced_row` now takes `env`. It adds `no cache-read
  price`, leaves out a model with an input price of 0, gives each listed model the basis
  its marks would use (`estimates.choice` with the request's provider and last-seen time),
  says what each kind of missing fact does to a cost, and gives the remedy once for the
  row. The row's `fix` is `moxi config usage` when the remedy names the config. The `ok`
  text and the docstring are updated.
- `src/moxi_usage/api.py`, `src/moxi_usage/module.py`: interface 18 (the lines are listed
  below).
- `README.md`: "The warn-at mark" (the line, plus the OpenCode correction), "Stores and the
  doctor" (marks files, `models.unpriced`), "From Python" (an interface 18 example and the
  interfaces paragraph). `CHANGELOG.md`: one bullet, first under "## Unreleased".
- Tests: `test_mark.py`, `test_estimates.py`, `test_doctor.py`, `test_contract.py`,
  `test_page.py`, `test_room.py`.

That is 14 files, all in packages/usage. No other package changed.

## The line, exactly

Borrowed estimate:

    context marks for claude-opus-5-6 are estimated from claude-opus-5-5; for the real numbers run moxi usage prices update. They are capped at 90% of its 1,000,000-token window.

Standing estimate:

    context marks for claude-nobody-9 are estimated from standing ratios; for the real numbers run moxi usage prices update. They are capped at 90% of an assumed 200,000-token window, the stop mark aside.

When the snapshot is from today or yesterday, the middle part is the existing words:
`the price table of <date> lacks it too: add a [[model]] row to <config> with id, input,
output, cache_read and window`.

## One whole doctor row (from test_doctor.py, own table)

    models.unpriced  warn
    4 of the models seen in the last 30 days lack a fact: acme-coder-2 (no price, no window; marks estimated from acme-coder-1), acme-nobody-9 (no price, no window; marks estimated from standing ratios), acme-nocache-1 (no cache-read price; marks estimated from standing ratios), acme-nowindow-1 (no window). Those with no price have an unknown cost: their tokens are counted as unpriced. Those with no cache-read price at all are counted as unpriced in any cost that holds their cache reads. For the real numbers run moxi usage prices update.
    fix: moxi usage prices update

With a snapshot from today and two models, the remedy reads: `The price table of
2026-10-30 lacks them too: add a [[model]] row for each to <config> with id, input,
output, cache_read and window.`, and the fix is `moxi config usage`. A model whose
cache-read price comes from its provider's default instead gets: `Those whose cache-read
price is their provider's default have their cache reads priced at it.`

## A marks file with the new key (a test session told of two models, nothing fired)

```json
{
 "harness": "claude",
 "marks": {
  "crossing": "off",
  "notice": "1x"
 },
 "readers": {},
 "schema": 1,
 "session_id": "0190b000-0000-7000-8000-0000000004b1",
 "told": [
  {
   "at": 1797929724.0180547,
   "from": "claude-quill-3-1",
   "model": "claude-quill-3-2"
  },
  {
   "at": 1797929724.02077,
   "from": null,
   "model": "claude-nobody-9"
  }
 ],
 "updated_at": 1797929724.02077
}
```

`provider` appears in an entry only when it is known, as `estimates.record` gives it.

## A `session_estimates` answer, as JSON

```json
[
 {"model": "claude-quill-3-2", "row": "claude-quill-3-1", "provider": null,
  "at": 1797929724.0180547,
  "words": "estimated from claude-quill-3-1; for the real numbers run moxi usage prices update"},
 {"model": "claude-nobody-9", "row": null, "provider": null, "at": 1797929724.02077,
  "words": "estimated from standing ratios; for the real numbers run moxi usage prices update"}
]
```

## Every line that pins or names the interface number (at the build commit)

- `src/moxi_usage/module.py` 27 (`This version doesn't offer interfaces 16 and 17.`),
  28-29 (`Interface 18 is 15 plus ...`), 47 (`18,` in `INTERFACES`, after `15,` at 46).
- `src/moxi_usage/api.py` 1 (the docstring's first line: `interfaces 1 to 15 and 18`), 44
  (`This version doesn't offer interfaces 16 and 17.`), 45-47 (Interface 18), 229-237 (the
  "Estimated marks ... under interface 18" part, placed before "The stop's hand-in"), 379
  (`_HOMES`: `**dict.fromkeys(("session_estimates", "SessionEstimate"), "estimates"),`,
  after the sign-in line).
- `README.md` 1766-1768 (the `# interface 18` example in "From Python"), 1771 (`usage
  offers interfaces 1 to 15 and 18.`), 1800 (`This version doesn't offer interfaces 16 and
  17.`), 1801-1803 (Interface 18).
- `tests/test_page.py` 377 (the test's name), 380 (the set), 381 (the loop), 385-387 (16,
  17 and 19 must not load).
- `tests/test_room.py` 523 (the set).
- `tests/test_contract.py` 65-76 (`test_interface_18_exports_the_models_a_session_was_told_of`,
  right after the test for 15; it checks that 16, 17 and 19 don't load).
- `CHANGELOG.md` 9 (names interface 18).

In every one of these, the words on 18 are their own sentences, right after those on 15.
In module.py, api.py and the README, the neutral sentence about 16 and 17 sits between
the two, so a merge can replace it.

## Tests added, and what each proves

test_mark.py (new section at the end, "the line for a model whose marks are estimated"):
- `test_the_first_call_holds_the_line_and_no_later_call_does[borrowed|standing]`: the
  catch-up says nothing and the next call holds the line. It is not repeated on later
  calls, when the notice fires, or across a compaction and a new rise.
- `test_a_notice_on_the_first_call_comes_first_and_the_line_after_it`: reading c.
- `test_a_second_model_gets_its_own_line_and_the_first_is_not_said_again`: a second model
  gets its own line. Going back to the first model says nothing, and neither do a date
  suffix (both forms) or a `[1m]` suffix.
- `test_an_agents_model_is_told_at_the_main_sessions_next_call_once`: the agent's own
  answers don't hold the line, the floor reads 0, and the main session's next call holds
  it once.
- `test_two_agents_on_one_model_give_one_line`,
  `test_an_agent_on_the_main_sessions_model_gives_no_second_line`.
- `test_a_waiting_line_comes_at_a_prompt_before_any_tool_call`.
- `test_a_call_past_its_deadline_leaves_the_line_waiting_once`: two late calls leave it
  waiting, in the file, once. A timely call sends it once.
- `test_an_endpoint_that_starts_again_says_nothing_again`: after `mark.reset()` with the
  file still there, the catch-up and later calls (a notice included) say nothing new, and
  the told entries stay the same.
- `test_a_line_still_waiting_when_the_endpoint_stopped_is_sent_once`.
- `test_a_session_resumed_after_its_endpoint_ended_is_told_once_more`: after `mark.gone`
  the session is told once, then never again.
- `test_two_readers_at_once_on_one_model_give_one_line`: the main reader and an agent
  reader on two threads, both held at a barrier inside `estimates.line_of` so that both
  have looked before either records. Exactly one line comes out.
- `test_with_only_a_stop_or_a_crossing_stamped_the_main_session_is_told[stop|crossing]`:
  the main session is told, and an agent's model is not (agents aren't read).
- `test_no_stamp_or_calls_that_state_no_cache_read_tell_nothing`: no line and no file.
- `test_a_model_priced_only_under_its_provider_or_at_an_input_price_of_0_tells_nothing`:
  no line and no file.
- `test_a_priced_model_writes_and_answers_as_before`: the file's keys are exactly the
  start commit's, and `told` is empty.
- `test_a_priced_session_imports_no_estimate_at_the_listener`: in a subprocess, two
  listener calls on a priced session give the notice, and `moxi_usage.estimates` is never
  imported.
- `test_a_row_for_the_model_added_tells_nothing_more_nor_does_its_removal`: adding a
  `[[model]]` row gives no further line and `session_estimates` drops the model. Removing
  the row gives no second line (reading f).
- `test_a_file_that_holds_only_the_models_told_reads_as_one_with_nothing_fired`: `moxi
  usage marks` prints nothing. `marks.fired`, `api.mark`, `fired_purposes` and
  `marks.sweep` read the file as one with nothing fired.
- `test_a_file_with_malformed_entries_keeps_what_can_be_read[dict|list|text]`: `readers`
  as a dict, a list or text, with bad entries. The good entry and the waiting lines are
  kept, nothing raises, and a model whose only entry is bad is told.
- `test_a_file_with_no_list_of_models_told_reads_as_none_told[missing|text|dict]`.

test_estimates.py:
- `test_the_line_names_the_window_reported_own_borrowed_or_assumed`: also checks that
  `Point.as_dict` leaves the estimate out.
- `test_a_point_with_no_estimate_or_an_exact_mark_has_no_line`.
- `test_the_line_with_a_snapshot_of_today_or_of_three_days_ago[...]`: the config path is
  `Layout("usage").config_file()`, as the system writes it.
- `test_the_remedy_for_several_models_asks_a_row_for_each`.
- `test_session_estimates_reads_the_models_a_session_was_told`: with and without
  `harness`, `harness="codex"` (empty), and `as_dict()`.
- `test_session_estimates_of_a_session_with_no_file_is_empty_and_creates_nothing`: the
  marks directory is still absent afterwards.
- `test_session_estimates_keeps_the_order_told_and_skips_what_it_cannot_read`: bad
  entries, a model the table prices now, `told` not a list, and an unreadable file. The
  file is unchanged.

test_doctor.py (an `own_table` fixture: a shipped table of the test's own):
- `test_each_missing_fact_is_named_with_the_basis_its_marks_would_go_by`: no price,
  no cache-read price only, no window only, a borrowed basis and a standing basis.
- `test_a_model_lacking_only_its_cache_read_price_or_window_is_not_said_unpriced`: one
  window-only model and one whose cache-read price is its provider's default. Neither
  text says "counted as unpriced".
- `test_a_model_with_an_input_price_of_0_or_priced_under_its_provider_is_left_out`:
  input price 0 with no window, a model priced under its provider, and the `ok` text.
- `test_a_model_priced_only_under_another_provider_is_named`.
- `test_how_the_real_numbers_get_in_is_said_once_for_several_models[today|old]`: the
  remedy appears once, and the `fix` matches.
- `test_one_model_with_a_fresh_snapshot_is_told_the_row_for_it`.

test_contract.py: `test_interface_18_exports_the_models_a_session_was_told_of` (18 loads;
16, 17 and 19 don't).

## Existing tests changed, and why

The only change in each is what the new line or the new pin requires.
- test_estimates.py:
  - `test_which_files_import_estimates`: doctor.py joins the list. It also asserts that
    the pattern finds no import in api.py, which names `"estimates"` only as a home in
    `_HOMES`.
  - `listened`: the second call now answers the line. It returns the line as a third
    value.
  - The two listener tests unpack the line and assert its exact text.
- test_mark.py:
  - `Session.settle` takes `told=` (what the call after the catch-up answers).
  - New module-level helpers `told()`, `TOLD_NEWER` and `TOLD_NOBODY`.
  - `test_a_model_the_table_does_not_know_fires_at_an_estimate`: the line now follows
    the stop text.
  - `test_an_estimate_fires_the_notice_the_crossing_and_the_stop_at_its_mark`,
    `test_a_standing_estimate_caps_...` and
    `test_a_row_for_the_model_added_while_the_session_runs_...`: `settle(..., told=...)`.
  - `test_one_mark_for_the_notice_and_the_stop_...`: the second settling call answers
    the line.
  - `test_an_agent_on_an_estimate_is_warned_and_its_parent_hears_the_same`: the main
    session's call answers the line, then the subagent line.
- test_doctor.py:
  - `test_models_seen_lately_with_no_price_or_no_window_are_named`: the priced rows get
    a `cache_read`, since a row without one is now listed, and the expected text gains
    the basis.
  - `test_every_model_seen_known_is_ok`: a `cache_read`, and the new `ok` text.
- test_page.py, test_room.py: the interface pins.
- test_stop.py and test_ceiling.py needed no change.

## Suites run (as user `builder`, umask 022, UV_PYTHON=3.12)

- packages/usage, whole default suite (`-n 4`): 2197 passed, 3 skipped, 0 failed. Wall
  32 s.
- packages/usage, `-m browser` (Chromium 1243 symlinked as the pinned 1248 through
  PLAYWRIGHT_BROWSERS_PATH): 188 passed. Wall 340 s.
- packages/usage, `-m slow` (`-n 4`): 21 passed, 11 failed, 1 skipped, 1 xfailed. Wall
  135 s. All 11 failures are `test_bench.py` timing benches under parallel load (see
  next).
- `test_bench.py -m "slow and timed"`, alone and without `-n`:
  - Start commit (my changes stashed): 12 failed, 11 passed, 1 skipped, 1 xfailed. Wall
    170 s. Listener per call: 1.15 ms when marked, 2.02 ms after a large tool result
    (limit 1 ms).
  - Tip: 9 failed, 14 passed, 1 skipped, 1 xfailed. Wall 164 s. Listener per call: 1.29
    ms when marked, 1.20 ms after a large tool result.
  - The same benches fail at both commits: the pass, daily, terms, requests, sessions and
    listener timings, and `test_the_first_pass_after_the_upgrade_...` with a dict
    mismatch. Three import-time benches failed at the start commit only. This machine is
    slower and noisier than the one the limits were set on. The listener benches use a
    priced model, which this build does not touch.
- packages/launcher `tests/test_queue_marks.py`, `test_recycle.py`, `test_wrapup.py`
  (unchanged): 441 passed. Wall 13 s.
- Five runs under `-n 2` of the added tests that wait on threads, deadlines or a
  subprocess (`two_readers_at_once`, `past_its_deadline_leaves_the_line`,
  `still_waiting_when_the_endpoint`, `imports_no_estimate_at_the_listener`): 4 passed each
  time (1.34 s, 1.04 s, 1.92 s, 1.14 s, 0.88 s).
- `uv run --locked moxi-dev check --static`: exit 0. Every step passes (refs, names, ruff,
  renames, pronouns, machine, times, reads). No `renames.tsv` row was needed.
- `uv run --locked moxi-dev check --only lint`: exit 1. The only finding is the known
  deptry `_wmi` DEP001 in packages/moxi-dev/tests/test_kit.py:868. Lint for usage
  passes.

Failures judged to be this sandbox's: the timing benches above, for the reasons given.

## Decisions (the readings a to i, and others)

- a (minor): one line per base id (`found.model`), whatever provider or agent it came
  with. The first row told is the one kept (`session.told.setdefault` and the
  check-then-record). Confirmed by the second-model and two-agents tests.
- b (minor): a restart is silent because `_load` reads `told`. A resume after `gone` tells
  once more because the file is gone. Each has its own test.
- c (minor): the line comes through the waiting lines, so in one answer it comes after
  the notice (and after any handler lines and stop text). Tested.
- d (minor): "told" is recorded when the line starts to wait. A line the cap drops is not
  said again; the cut line covers it. No new test for the cap, since the existing cap
  tests cover `wait`.
- e (minor): the listener can't tell whether the text reaches the model, so it records the
  model as told either way.
- f (minor): a model whose row is added and then removed is not told again. Tested.
- g (minor): `session_estimates` and `SessionEstimate` both arrive with interface 18. The
  type is documented with the call in api.py.
- h (minor): doctor.py joins ceiling.py, mark.py and stop.py. The test also asserts the
  pattern finds nothing in api.py.
- i (minor): the stop's and the crossing's behaviour, thresholds and texts are unchanged.
  Only the extra waiting line appears in answers.
- (minor) The doctor's old "A [[model]] row in usage's config gives one" is replaced by
  the remedy builder's words, so there is one text for how the real numbers get in. With
  a stale snapshot the row now names only the update command; it no longer also mentions
  the `[[model]]` route.
- (minor) For a model lacking its own cache-read price, the doctor checks whether a
  provider default fills it. cost.py prices cache reads at the default when there is
  one. With no price at all, any group that holds cache reads is unpriced. The row says
  whichever applies. Both cases are shown as `no cache-read price`.
- (minor) The line says "its N-token window" for a reported, own or borrowed window
  alike. It doesn't say whose window a borrowed one is; `Estimate` keeps only `window` and
  `assumed`, as asked.
- (minor) `SessionEstimate.as_dict()` gives `{model, row, provider, at, words}` with
  nulls kept. `words` is `estimates.words` (basis plus remedy) worked out now. It is not
  the whole line, since the window is not kept in the file.
- (minor) `TOLD_KEY` and `told_record` are public in mark.py, so that `_load` and
  `session_estimates` check entries the same way without mark.py importing estimates.py.
- (minor) The README's OpenCode correction: turns' plugin appends the after-tool text only
  in host mode (`MOXI_TURNS_OPENCODE_HOST`) and only on OpenCode 1's
  `tool.execute.after`. On OpenCode 2, `setup` registers only the before hook. The README
  says it reaches "OpenCode 1 runs of turns' OpenCode host", and that on OpenCode 2 no
  after-tool text reaches the model.

Nothing here forecloses the later launcher stages. They read `session_estimates` and
nothing else.

## What in the design didn't fit the code

- The design calls `_remedy` "the builder estimates.py has for it". It is now `remedy`,
  with keyword-only `env`/`now` and `count`. `names_config` was added for the doctor's
  `fix`, because the words are the only place that choice is made.
- api.py's first line is now 94 characters. No lint limits line length here.
- The doctor's existing wording "1 of the models ... lack a fact" (number agreement) is
  left as it was.

## For the lead

- No deploy step, setting, migration or schema change. `SCHEMA` stays 1. An older usage
  ignores the `told` key, and a file without it reads as nothing told.
- Owed on Windows and macOS: the lead should run these test files there, all changed or
  added here: tests/test_mark.py, tests/test_estimates.py, tests/test_doctor.py,
  tests/test_contract.py, tests/test_page.py, tests/test_room.py. Nothing in them depends
  on path separators, file locks or clock steps. The subprocess test passes `sys.executable`
  and paths as arguments.
- Merging with the builds that add interfaces 16 and 17: replace the "doesn't offer 16 and
  17" sentence at each place listed above, and add 16 and 17 to the sets and loops in
  test_page.py:380-381 and test_room.py:523. Also drop `16` and `17` from
  test_page.py:385-386 and test_contract.py:75.

## The scan

Its result is given in the final message. The scan runs after this report is committed.
