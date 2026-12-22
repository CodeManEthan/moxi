effort: high

# Reminders while the crossing stands: cloud report

Start commit: `2436889d4939500d3d5d8ed8fbf2d74ae0501a2d` (sessions' interface 19; its
`api.py` has `ended_tasks`). Branch: `claude/cloud-hr-b1-handoff-reminders`. One build
commit, then this report's commit.

## What was built, file by file

- `packages/usage/src/moxi_usage/mark.py`
  - `Crossing` gains keyword-only `is_reminder` (default False). `as_dict` writes it only
    when it is true; `Crossing(**record)` reads both shapes.
  - `_Reader` gains `whole` (its newest read reached the end of what was written), set in
    `_read`.
  - `_Session` gains `told_at` and `signs` (memory only), `told(now)` and
    `shows_new_request()`. `forget_crossing` clears both, on a re-arm and on a new firing.
    `take(now, *, fresh=False)` marks the crossing's own waiting line as gone out.
    `is_current`, `_held`, `sendable` and `take` take `fresh`: a replaced endpoint's first
    read, made at this prompt and complete, counts for a crossing already fired when it
    shows the context still at or above the fired threshold.
  - `observe`: a main-session after-tool call with a crossing mark is noted as a sign
    first. After the step, an end on an `Agent`/`Task` call opens a reminder
    (`_remind_at_tool`); `_due` is then asked also when the reader's lock was held. A
    handed line in time marks the crossing told.
  - `on_prompt`: a prompt that opens a turn is a sign. A prompt whose text tells an
    ended task (`ended_tasks`) takes the main reader's step for the crossing mark alone
    (`_prompt_end`), without waiting for the lock; a crossing fired there is asked there
    as `observe` does. If the crossing was already fired, the listing is read and, if an
    end counts, a reminder opens (`_remind`). `_due` is called with `fresh`.
  - New `on_turn` (the `turn` row): it looks the session up without making one and notes a
    sign. It answers None.
  - New helpers: `_prompt_end`, `_remind_at_tool`, `_fired`, `_stands`, `_counts`,
    `_plugins`, `_remind`; the constant `AGENT_TOOLS = ("Agent", "Task")`; `on_turn` in
    `__all__` at its sorted place.
  - Docstrings: the module docstring (first paragraph, a new "Reminders" paragraph, and
    the floor paragraph); `on_prompt`'s ("reads no record and fires nothing" now holds
    only for a prompt that tells no end); `Crossing`, `_Session`, `_Reader`, `_due`, `take`,
    `is_current` and `forget_crossing`.
- `packages/usage/src/moxi_usage/listeners.py`: the after-tool row is now
  `{"floor": ..., "tools": ["Agent", "Task"]}`, and a new row
  `(("turn",), "moxi_usage.mark:on_turn")` follows the prompt row. The docstring says what
  the `tools` option makes turns send.
- `packages/usage/src/moxi_usage/api.py`: the crossing's words name the reminder.
- `packages/usage/README.md`, "The warn-at mark": the `Crossing` signature with
  `is_reminder`, and a new paragraph covering what a reminder is, when it is asked and
  when not, the handler's contract, the marks file, and the `tools` option (every
  `Agent`/`Task` call's input and result, up to 4 MiB, in every Claude Code session; no
  mark and no stop changes).
- `packages/usage/CHANGELOG.md`: one bullet, first under `## Unreleased`.
- `packages/usage/src/moxi_usage/doctor.py` and `tests/test_doctor.py`: outside the seven
  files. See decision D3.
- Tests: `tests/test_mark.py` (new section at the end), `tests/test_listeners.py`.

No version or requirement floor was changed.

## For whoever writes a handler: the exact shape of `Crossing`

```python
class Crossing:
    __slots__ = ("harness", "session_id", "mark", "tokens", "threshold", "model", "at",
                 "is_reminder")
    def __init__(self, harness: str, session_id: str, mark: str, tokens: int,
                 threshold: int, model: str | None, at: float, *,
                 is_reminder: bool = False): ...
    def as_dict(self) -> dict  # the seven fields; "is_reminder": True only when true
```

A reminder has `is_reminder=True`. Every other field (`mark`, `at`, `tokens`,
`threshold`, `model`) is the fired crossing's own, taken from the main reader's fired
purpose, also after a restart. A handler keyed on `(session_id, mark, at)` sees a
crossing it already answered: the launcher's `on_crossing` answers None to it
("already told"), so no session sees anything new yet. Equality includes `is_reminder`.

## The eleven orders, and the test that plays each (`tests/test_mark.py`)

| Order | Sign since the last line | Lines | Test |
|---|---|---|---|
| Two ends join one step mid-turn | none | one | `test_two_ends_in_one_step_mid_turn_give_one_line`, `test_two_ends_in_one_prompt_give_one_line` |
| A's notice; the next request runs a tool; B's notice, the record one request behind | the tool call | one each | `test_an_end_after_a_tool_call_gets_its_line_with_the_record_a_request_behind` |
| The last end, after a quick call whose reading failed or found the lock held | the tool call | it gets its line | `test_the_last_end_after_a_call_that_read_nothing_gets_its_line[reading failed, lock held]` (the lock-held case also has a foreground end on such a call: reading d) |
| A's notice; text only; B's notice | the turn's end | one each | `test_an_end_after_a_turn_answered_with_text_only_gets_its_line[answer-*]` (B opens a turn, or not, so the `turn` row alone is tested) |
| The same, interrupted or failed | the turn's end | one each | same test, `[aborted-*]` and `[error-*]` |
| Two ends queued before one turn | none after the first | two (reading f) | `test_two_ends_that_each_open_a_turn_each_get_a_line[queued]`, and `[late turn row]` for the late-end order |
| Two idle ends that make two turns | the first turn's end | one each | `test_two_idle_ends_that_make_two_turns_each_get_a_line`, `test_two_ends_that_each_open_a_turn_each_get_a_line[turn between]` |
| A's notice; a request whose calls are all refused; B's notice | the request's stamp | one each | `test_an_end_after_a_request_whose_calls_were_all_refused_gets_its_line` |
| Parallel foreground ends in one request | each later call | up to one each | `test_parallel_foreground_ends_get_a_line_each` |
| The first line on a tool call, then an end in the same step | none, or a parallel call | none, or one too many | `test_an_end_in_the_step_of_the_first_line_gets_none_and_after_a_parallel_call_one` |
| The endpoint is replaced after a line | not known | the next end gets one | `test_an_end_after_the_endpoint_was_replaced_gets_a_line` |

## The other tests added, and what each proves

1. A reminder, with `is_reminder` and the crossing's own fields:
   `test_a_background_end_mid_turn_asks_again_with_the_crossings_own_mark_and_time`
   checks mark, at, tokens, threshold and model.
   `test_a_background_end_while_idle_asks_again`.
   `test_a_foreground_end_asks_again[{finished,failed,dropped}-{Agent,Task}]` covers a
   finished result, `is_error`, and `tool_io_dropped`.
2. No reminder: `test_no_reminder_under_the_limit`,
   `..._after_a_compaction_brought_the_context_under_the_mark`,
   `..._for_a_subagents_own_event[ONLY_CROSSING, BOTH]`, `..._with_no_crossing_mark`,
   `..._for_a_background_shell[with and without subagents]`,
   `..._for_a_background_start_or_a_call_with_no_result` (reading e),
   `..._for_a_plugins_fork_or_fresh_helper[fork call, plugin call]` (sidecar
   `pluginSteered` true, starting call `toolu_plugin_e3db16098bc14c429422deec8488290b`).
   One each: `test_a_subagent_the_main_session_started_asks_again[steered later, no field,
   plugin id named twice]` (`toolu_plugin_toolu_...` counts, per the negative lookahead),
   and `test_a_listing_that_cannot_be_read_asks_again[unreadable, raises, part
   unreadable, no source]`.
3. The table above.
4. `test_an_end_on_the_call_that_crosses_adds_nothing`,
   `test_an_end_while_the_first_line_is_owed_adds_nothing`, and
   `test_a_crossing_passed_by_the_turns_last_request_gives_its_first_line_at_the_end`
   (first line at the prompt, `is_reminder` false; a prompt that tells no end still reads
   nothing).
5. `test_a_reminder_whose_handler_raised_is_given_once`,
   `test_a_reminder_answered_late_is_given_once`.
6. `test_an_endpoint_replaced_with_a_reminder_open_gives_it_once` (the file holds
   `is_reminder: true` while owed), `..._after_a_reminder_gives_none_until_the_next_end`,
   `..._while_idle_gives_the_reminder_at_the_ends_prompt` (the fresh first read), and
   `..._while_idle_gives_a_waiting_reminder_at_the_ends_prompt` (decision D2).
   `test_a_first_read_from_before_a_compaction_does_not_count`.
7. `test_after_a_compaction_a_reminder_waits_for_a_reading[past, fallen]`.
8. `test_a_marks_file_without_a_reminder_is_as_it_was` (no `is_reminder` anywhere in the
   file text; the owed crossing has exactly the seven old keys).
   `test_a_crossing_names_a_reminder_only_when_it_is_one` (as_dict, round trip,
   keyword-only).
9. `test_listeners.py`: `LISTENERS` pinned whole. The row walk now takes `tools` apart and
   checks it as tool names on an after-tool row. `test_the_turn_row_answers_none_and_makes_no_session`.
   The import test is unchanged and passes. In `test_mark.py`,
   `test_a_turns_end_makes_no_session_and_answers_none` covers the same.
   `test_a_fault_in_a_reminder_costs_only_the_reminder` covers reading g.

All tests call the real `on_prompt`, `on_tool` and `on_turn`, with the stand-in `Handler`.
Orders are held with events the test owns (`Handler.go`, the reader's own lock held by the
test); there are no sleeps.

**How they were seen to fail first.** The tests were written before the code. On the
start commit, 48 of the new tests failed: `AttributeError: module 'moxi_usage.mark' has
no attribute 'on_turn'`, `'Crossing' object has no attribute 'is_reminder'`, a
`TypeError` on the `is_reminder` keyword, or `None` where `"remind"` was due. The rest are
"none" tests, which the old code passes trivially. They were made to bite by mutation
checks on the finished code, each of which broke the tests named:
- the fresh rule in `take`: 1 failed;
- the fresh rule in `_due`: 1 failed;
- `on_turn` noting nothing: 4 failed;
- the `opens` sign removed: 2 failed;
- the record-stamp sign removed: 1 failed;
- the plugin check without its `(?!toolu_)` part: 1 failed;
- `shows_new_request` always true: 3 failed;
- the open-account check removed: 1 failed.

Two tests were wrong in my first draft and were fixed. In the "answered late" test I had
put a sign before its last end. The before-a-compaction test used a helper that read a
field `LastRequest` lacks.

## Suites run (as an ordinary user, umask 022, `UV_PYTHON=3.12`, after `uv sync --locked --all-packages --all-extras --all-groups`)

| Run | Result | Wall |
|---|---|---|
| Baseline, `test_mark.py` + `test_listeners.py` at the start commit | 203 passed | 3.9 s |
| `test_mark.py` + `test_listeners.py`, five times under `-n 2` (committed tree) | 265 passed each run | 7.7, 8.1, 4.9, 4.5, 4.6 s |
| The same, five times under `-n 2`, before the doctor and noqa edits | 265 passed each run | 4.6 to 5.8 s |
| Whole `packages/usage` suite, `-n 4`, default markers (no browser, slow, build or live) | 2216 passed, 3 skipped, 0 failed | 24.0 s (22.9 s again with `-rs`) |
| Courtesy: launcher `test_listeners.py` + `test_recycle.py` (they drive usage's mark) | 382 passed | 7.1 s |

The 3 skips are the package's own skips for other systems: `test_allowlist.py` for
macOS' `/var` alias, Windows path spellings, and Git Bash's `/c/...` form. The package's
`addopts` deselects 224 browser, slow, build and live tests; none were run, so no
Playwright was needed.

`uv run --locked moxi-dev check --static`: exit 0. Tags, refs, names, ruff, renames,
release, pronouns, machine, times and reads pass. The first run found one FBT003 in my
test (the deliberate positional `True` that checks `is_reminder` is keyword-only). It now
carries `# noqa: FBT003 -- is_reminder must refuse a position`. No `renames.tsv` row was
needed.

`uv run --locked moxi-dev check --only lint`: exit 1, from moxi-dev's deptry finding
`tests/test_kit.py:868:12: DEP001 '_wmi'` alone, which is known from earlier runs in this
sandbox. usage's lint steps (import contracts, deptry inside and outside tests) pass.

Failures: none of mine.

## Readings a to h

- **a (minor), as given.** A line goes out when the listener returns it: handed in
  time (`observe`'s in-time path, `on_prompt`), or taken by `take` when the crossing's
  own waiting line is among the lines sent. A line put back to wait is not counted. A
  handler that answers None sends nothing, so `told_at` stays and the next end asks
  again.
- **b (minor), as given.** The prompt's step runs whenever `ended_tasks` names any task,
  a shell's too. The listing is read after the step, and only if the crossing is then
  fired.
- **c (minor), as given.** `tokens`, `threshold` and `model` come from the main reader's
  fired `_Purpose`, which `_load` restores after a restart.
- **d (minor), as given.** When `observe` finds the lock held, an end still opens the
  account, and `_due(session, None)` asks at once when `is_current()`; otherwise the next
  event asks. Tested in the lock-held case.
- **e (minor), as given.** A `tool_response` of None, with neither `is_error` nor
  `tool_io_dropped`, is no end.
- **f (major), it became two lines.** Nothing in the events parts the two orders. A
  `prompt` event carries no `turn_id`, and `recent_turns` arrives only for a row that asks
  for it. So `opens` is taken as a sign, and two prompts queued before one turn give two
  lines. A late `turn` row after the second line is also a sign, so a third end gets one
  more line (doubled, harmless). Both orders are tested, including the late `turn` row.
  `on_turn` looks the session up, never makes one and never reads its file; with no
  crossing mark, or a session not held, it does nothing.
- **g (minor), reconciled with section 1.** An exception from `subagents()`, no source, an
  `unreadable` listing (and `unsupported`) or `unreadable_parts` makes an unshown id
  count, as section 1 asks. Any other fault in reading an end (`ended_tasks`,
  `ended_subagent`, `_counts`, the step at the prompt, a sign) is caught, logged once
  ("reminder"), and costs only the reminder: waiting lines still go out (tested).
- **h (minor), as given.** The prompt's step passes `wanted={CROSSING: mark}`, so
  `reader.floors` holds that mark alone, and a notice or stop of another mark reads 0
  until the next tool call. The floor is never higher than today.

## Other decisions

- **D1 (minor).** The fresh first read after a restart counts only when the fold shows the
  context at or above the fired crossing's threshold (`_stands`; an unknown threshold
  counts). A catch-up re-arms nothing, so without this check a crossing the record shows
  fallen would be reminded. A reading from before a compaction still doesn't count: the
  `cycle_at`/`unsettled` checks are kept.
- **D2 (minor).** The same fresh rule lets the crossing's waiting lines go out at that
  prompt (`sendable`/`take` take `fresh`), not only the ask. Without it, a reminder that
  answered late and was saved before a restart would wait for a later reading.
- **D3 (minor), outside the seven files.** The doctor's turns row names each registered
  event from `doctor.TURNS_EVENTS`, and `test_doctor.py` pins that sentence. The `turn` row
  broke it, so `TURNS_EVENTS` gains `"turn": "a turn's end, for the crossing's
  reminder"`, and the test is updated. This is the smallest change that keeps the suite
  green and the doctor's words readable.
- **D4 (minor).** The `turn` row sits right after the `prompt` row in `LISTENERS` (an
  unmarked list, added as it is written).
- **D5 (minor).** `AGENT_TOOLS` is a module constant, not added to `__all__`.
- **D6 (minor).** A prompt's `opens` sign is noted before that prompt's own line goes out,
  as the after-tool sign is. A prompt that opens a turn and gives a line therefore uses up
  its own sign.
- **D7 (note for the release).** mark.py now calls sessions' interface 19 names
  (`ended_tasks`, `ended_subagent`, `Subagent.plugin_steered`) through
  `moxi_sessions.api`. The requirement floor was left alone, as asked. With an older
  sessions these raise; the fault is caught and logged once, and costs only reminders.
  The release should raise usage's floor on sessions.

Nothing is foreclosed: the launcher's handler can start answering reminders by reading
`is_reminder`.

## Every existing function or constant changed

`Crossing` (`__slots__`, `__init__`, `as_dict`), `_Reader` (`__slots__`, `__init__`),
`_Session` (`__slots__`, `__init__`, `is_current`, `_held`, `sendable`, `take`,
`forget_crossing`), `_read`, `observe`, `on_prompt`, `_due`, `__all__` (mark.py);
`LISTENERS` (listeners.py); `TURNS_EVENTS` (doctor.py). `_step`, `_load`, `_persist` and
`_owed_of` are unchanged. Another open build changes `_Session` too, so the
`_Session.__slots__` line may meet that build's change.

## Orders in which an end can still be lost

- **The existing after-tool gap.** If turns lets go of an after-tool answer in the
  instant after usage judged it in time, the line is lost. It is now also counted as
  gone out, and since that call's own sign was spent, a later end needs a new sign
  before it gets a line.
- **A prompt answer past turns' prompt bound** (`listen.wait_ms`, 2,000 ms by default).
  Prompt events carry no `deadline`, so `on_prompt` can't tell. turns drops a late
  answer while usage counts the line as out. The step at a prompt (up to 8 MiB read), the
  listing and each handler's wait (200 ms) all add to that time. The first line asked
  at a prompt has the same exposure.
- **Delayed, not lost.** After a compaction, a reminder waits for a reading. If the main
  session makes no tool call and no further end comes, it waits until one does.

No order was found in which a counted end is lost while the answer reaches turns.

## Owed by the lead

- Windows and macOS runs of `packages/usage/tests/test_mark.py`, `tests/test_listeners.py`
  and `tests/test_doctor.py`. Nothing in them depends on Linux, but they were run here on
  Linux only.
- A real Claude Code session was not run.
- No deploy step: no new config key, setting, file, table or store migration. The marks
  file's `owed` entry may now hold `"is_reminder": true` inside its crossing. An older
  usage that reads such a file refuses that key in `Crossing(**...)`; its `_load` has
  already taken the fired marks and waiting lines, so only that account is dropped
  ("load" logged once). Once turns reloads usage's rows, it sends `Agent`/`Task` call
  results to usage.

## The scan

`uv run --locked moxi publishing scan --ci --rev HEAD --from
2436889d4939500d3d5d8ed8fbf2d74ae0501a2d .` after both commits: exit 0, no findings
printed. Its only output was uv's two deprecation warnings about `native-tls`, from this
sandbox's `/etc/uv/uv.toml`. It ran again after this section was amended in, with the
same result. My own read of `git diff 2436889d4..HEAD` found no home path, machine name,
user name, token or key. Neither commit message carries a session link.
