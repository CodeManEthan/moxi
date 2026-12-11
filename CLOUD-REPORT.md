# Cloud report: switches where the operator looks (second and last slice)

## Start

- Branch `claude/cloud-so-b3-switched-on-landing` from `origin/claude/cloud-so-b3-switched-on-landing` at 550ccc0c3 (slice 1).
- Merged `origin/ci/main` at 459cdaa39a3ddaa7995ddb368cf69d1190374a45 with no conflicts. That is merge commit 8bbee9150, whose message ends `[skip ci]`. No generated file needed a rebuild.
- Build commit 9118514ba on top of the merge, then this report as its own commit.

## What was built, file by file

- **index.py**: new item kind `SWITCH = "switch"` in `ITEMS` (`_switches`). It holds each open switch, due or not, as `{key, what, how, needs, stage, answer, step, due, by, at}`, read from the log alone (`switches.open_of`, `switches.is_due`). `DERIVED` goes from 34 to 35, so rows made before are made again. `SWITCH` is added to `__all__`.
- **listing.py**:
  - `switch_asks(body, core=None)` decides whether a switch is the operator's:
    - `step` for a due step that is the operator's to do (`needs = "operator"`, or a turn-on step of a key `switches.is_fenced` names).
    - Otherwise `answer` while no answer is on record, due or not.
    - Otherwise None, which covers the lead's steps (an `on` on a `needs = "lead"` switch, and turn-off steps).
  - The fence is asked only for a due turn-on step of a lead key. A key's value is never read.
  - `SwitchRow` carries `round`, `id`, `body` and `asks`, with `once_done` (`rule_line` or `mark_line`) and `data()`.
  - A `switches` Kind in `WAITING`, a line under `YOURS` (`switches: your on or off, and steps only you can do`), and a `switches` row in `COUNTED`. `_project_of` handles it. Docstrings updated.
- **api.py**: `waiting()` carries `switches` with no code change, since it comes through `Waiting.data`; the docstring says so. `operator_items()` gains `switches`, each `{"project", "round", "id", "text", "at"}` plus `key, what, how, needs, stage, answer, step, due, by, asks, once_done`. `text` is the key or what, then `: how`. Module and call docstrings updated. No new call and no new interface number.
- **connector.py**:
  - The section's head counts switches when there are any (`1 question, no decisions and 2 switches wait on you.`), and its newest-items lines include them.
  - `open_questions` lists kind `switch`:
    - the `_ITEM` enum gains it, plus an optional `asks`;
    - `TOOL_OUTPUT` counts and the counts `_open_questions` makes gain `switches`;
    - `_sort_key` ranks switches 4, after jobs;
    - `_summary` counts them;
    - the rendered text adds `your answer: on or off` or `yours to do; marked done once it is on`;
    - `ctx.log` records `switches`.
  - Redaction and cutting are the same as for every item.
  - `DESCRIPTION` names switches.
  - `ANSWER_INPUT` gains the kinds `on` and `off`, and `ANSWER_DESCRIPTION` names them. Both are recorded through `pageacts` as connector kinds with the `page:connector/` pointer.
  - The module docstring is updated, and `_counted` takes a plural.
- **pageacts.py**:
  - New kinds `ON` and `OFF`, in `PAGE_KINDS` and `CONNECTOR_KINDS` (so also in `KINDS` and `RECORDED_BY_PAGE`) and in `__all__`.
  - `_record` records them as `ruling.rule(holder, item=f"{item}={kind}", ...)`, the same path as accept and reject.
  - `_fits_switch` refuses `on` or `off` on an item that is not `switches.ID`, and `accept` or `reject` on a switch, each with a reason and a fix.
  - A second answer is refused by the ruling's own gate (`N1 is already answered, on, by R…`, with the `--supersedes` fix).
  - The message line, and the docstrings of the module and `Draft`, are updated.
- **pagehandlers.py**: `_empty` and `_waiting` carry `waiting.switches`. `_item` and `Board.record` resolve `what=switch` by round and id.
- **board.py**:
  - `Items.switches` is counted in `count`, so a round with switch items groups `yours`, and `items_of` takes them.
  - `still_off(state, stage)`: a finished stage's finish cell word is `still off` while a switch of that stage is open. The state stays `done`, not failed. Its record's facts carry `still off: N1, N2`. It reads `landed` again after the last mark.
  - `close_cell`: the operator's jobs plus switches make it `yours` with their count. Otherwise a due open step not among the operator's switch items (`switch_steps_owed`) makes it `owed`, word `switch`, by the lead. Otherwise it behaves as before.
  - The close record's items include the switch ids.
  - `SWITCH = "switch"` joins `WHATS`. `answer_line(SWITCH, …)` gives the mark line for `asks = step` and the rule line otherwise.
  - The phrase gains `N switch(es) for you` with code `<n>N`.
  - The module docstring (cells) is updated.
- **page.py**: outside the named files; see the decisions below. It adds a `SWITCH` shape, `WAITING.switches`, and the switch fields in the record's `item`, plus the record query's doc line.
- **README.md**: these sections are updated:
  - Switches: the board's still off, who owes a step, the Landed, Still off and On lines and who gets them, and where the operator sees them (lists, API, page, connector, the stall clock's switch cause).
  - What waits on the operator: switches in the list, the summary example, "four kinds".
  - The merge queue: the Landed line's switch form, and the stall exemption.
  - Acting from the page: the on and off kinds, and the board's data; the page draws no switch item.
  - The read API: the `switches` fields.
  - In the Claude apps: the section count, `open_questions` kind `switch`, and `answer` on and off.
- **CHANGELOG.md** (Unreleased): five entries covering both slices: the lines, the stall cause, the lists and API, the connector, and the page and board. The version stays 0.1.6; the repo's changelog tests ask nothing of it.
- **packages/moxi-dev/renames.tsv**: outside the named files; see the decisions below. It gets 19 `keep … round round` rows for the new lines that use `round` as a key.

## Tests added, and what each proves

New file `packages/rounds/tests/test_switch_surfaces.py` has 14 tests. All of them pin `switches.CORE` to a fake through an autouse fixture.

- `test_the_list_holds_what_waits_on_the_operator_and_nothing_the_lead_owes`: listed are an open switch with no answer that is not due (answer) and a due `needs = "operator"` step (step). Not listed: a due lead switch answered on, a turn-off step, and done, ruled-off, not-a-switch and left switches. Closed ones are not in the index at all.
- `test_a_due_step_the_operator_answered_on_is_listed_once_as_the_operator_s_step`: each switch appears once.
- `test_a_lead_key_the_core_fences_is_the_operator_s_step_once_due`: a `needs = "lead"` key the fake fence names is the operator's.
- `test_the_list_reads_no_key_and_asks_the_fence_only_for_a_due_lead_turn_on`: no key read happens, and the fence is asked only where it is needed.
- `test_recording_answering_and_marking_each_update_the_switch_row`: record, rule and mark each update the stored index row through the write path. The switch is listed, then not the operator's once answered on, then gone once marked.
- `test_a_row_made_before_switches_were_kept_is_made_again`: a row under the old `DERIVED` is made again.
- `test_the_api_carries_the_operator_s_switches_with_their_fields`: checks `waiting()` and the exact `operator_items()` fields, plus `listing.summary` counts, by-project counts and text.
- `test_list_waiting_shows_switches_under_the_operator_s_section`: `moxi rounds list --waiting` (text and `--json`).
- `test_the_section_counts_switches_and_lists_them_within_its_lines`: the head count, staying within `SECTION_MAX_LINES`, and the newest switch shown.
- `test_open_questions_lists_switches_with_their_count_and_filters`: kind `switch`, its count, `asks`, the text, and the project and round filters. It is checked against the output schema through `connector_kit.call`.
- `test_the_tools_name_switches_and_take_on_and_off`: the enums, descriptions and required counts.
- `test_items_of_takes_the_round_s_switches_and_makes_it_the_operator_s`: covers `Items.switches` and `count`, and `answer_line` for both `asks`.
- `test_a_finished_stage_with_an_open_switch_reads_still_off_until_the_mark`: the finish cell reads `done`/`still off`, the record fact lists `N1`, and the cell reads `landed` after the mark.
- `test_the_close_is_the_operator_s_with_switches_else_owed_for_a_lead_step`: the close is `yours` with count 2 and the group is `yours`, with phrase `2N`. It becomes `owed`/`switch`/lead once both are answered on.

Added to existing files:

- `test_page_answers.py`:
  - `on` and `off` are recorded as `N1=on|off` rulings with a `page:rounds/` pointer, the page's actor and a message line.
  - An `on` posted twice runs once, both from the store and after a restart via the log.
  - Four refusals with reason and fix: on on a decision, off on a question, accept or reject on a switch.
  - A second answer is refused as the ruling refuses it.
  - `drafts_of` takes `on` and `off`.
  - `EVERY_LEADLESS_DRAFT` covers the new kinds.
- `test_connector_answer.py`:
  - `on` and `off` on a switch are recorded with a `page:connector/` pointer, the receipt and the rendered line, and the user's words go to the lead.
  - `on` on a decision, `accept` on a switch, and a second answer are refused with reasons, and nothing is written.
  - The kind enum test is updated.
- `test_page.py`:
  - The board value carries `waiting.switches`, and the empty value has the key.
  - A record with `what=switch` resolves with the rule command.
  - The round groups `yours`.
  - `test_every_record_fits_its_shape` now records a switch, so `whats == set(board.WHATS)` still holds with `switch`.

Pinned sets updated:

- `test_list.py`: the text sections (two), the data keys, and the summary counts (two, one of which builds a `Waiting` by hand).
- `test_connector_open_questions.py`: two counts dicts.
- `test_connector.py`: the `operator_items()` key set, and its fake waiting gains `switches`.
- `test_references.py`: `DERIVED == 35`.

No test here waits on time, a process or a socket. The page tests drive the ASGI app in process, and the connector tests use `asyncio.run` with no wait. So no five-times runs were needed.

## Suites run

All runs used Python 3.12 as user `builder`, and all wall times include uv's re-sync.

| Suite | Result | Wall |
|---|---|---|
| rounds, whole, `-n 4`, final tree | 6834 passed, **68 failed**, 5 skipped | 674 s |
| rounds, the 15 touched or new test files, `-n 4` | 641 passed, 0 failed | 54 s |
| moxi-dev, whole, `-n 4` (renames table touched) | 2671 passed, 16 skipped, 0 failed | 125 s |
| rounds web, `npm test` (node 22) | 117 passed, 0 failed | under 1 s |
| `moxi-dev check --only` refs, names, ruff, renames, pronouns, machine, times | all clean | — |

The 68 rounds failures are all in `tests/test_rule.py`, and they are not caused by this change:

- The baseline run, before any edit reached those code paths, fails the identical 68 (`diff` of the two sorted lists is empty). That baseline also had one `test_stages.py` setup ERROR that did not recur.
- The cause is this sandbox's Python 3.12.3 argparse. It refuses a positional given after options (`moxi rounds: error: unrecognized arguments: withdraw:Q1`), which the tests' `run()` helper does (`rule TARGET --text … --record … ITEM`). Later 3.12 and 3.13 releases accept intermixed positionals there.
- `cli.py` and `ruling.py` are untouched by this change.
- I judge this a sandbox failure. The lead's local run on its own Python should not see it.

No failure is attributable to this change.

## Decisions (all minor; none forecloses anything)

This slice's:

1. **One source for every surface.** Switch items come from `listing.waiting()`, built from a new index item kind, exactly as waiting items do. The API, connector, page, board and `list --waiting` all read that one source. index.py and listing.py are touched only that far.
2. **No core reads in the lists.** The lists read the log and only the in-process fence (`switches.is_fenced`, which calls `moxi.units.switched_timers` and loads the module's declarations in process). They never call `owed_by` or `read_key`, which run a child process. As a result, a `needs = "lead"` key with no answer on record is listed as waiting on the operator's answer even if the keyboard install answered it, until a mark records that answer. This is said in `switch_asks`, the api docstrings and the README. The fence is asked only for a due turn-on step of a lead key with a key.
3. **Which of the two when both fit.** A due step that is the operator's is listed once, as `step` (with the mark command), even when no answer stands. The operator's turn-off step on a `needs = "operator"` switch is listed too, since `owner()` says it is the operator's. A lead's turn-off step is not listed.
4. **page.py is touched (not in the file list).** The board route projects strictly: the shapes in `page.py` must declare every key, or `/api/rounds` and `/api/record` fail. So `page.py` gains a `SWITCH` shape, `WAITING.switches` and the switch fields of a record's `item`. Nothing else changes there. The page's TypeScript and built JS are untouched, so the page draws no switch item and no on or off button; the README says so. Drawing them is left for a later change.
5. **renames.tsv in moxi-dev is touched (not in the file list).** The repo's `renames` static step flags any new line using `round` as a key, a leftover of the old `api.round` rename. As earlier rounds feature commits do (for example ae56b376d), 19 `keep` rows for exactly the new lines are appended at the table's end. If you'd rather keep them out of this commit, drop that hunk and add the rows in a separate `moxi-dev: keep …` commit; the rows are in the build commit's diff.
6. **The board's phrase** gains `N switches for you` (code `<n>N`). Without it a round grouped `yours` only by switches would show no part saying why.
7. **The close cell's owed-by-lead test** uses the waiting list's items: a due open step that is not one of the operator's switch items is the lead's.
8. **The close record's `items`** lists the operator's switch ids after the jobs. No new record key was added.
9. **The connector section's head** mentions switches only when there are any. With none, the old wording stays, so the shape of existing chat output is unchanged. The section has no `Switches:` by-round line, which keeps it within six lines.
10. **`operator_items()` switch `text`** is the key or what, then `: how`, which mirrors the Landed line's `N2 what: how`.
11. **`open_questions` items gain an optional `asks`**, null for non-switch items, so a chat can tell an on or off question from a step to do.

Carried from the first slice:

12. An off ruling that closes a landed stage's last step sends no On line; only the mark sends it.
13. The Still off line reads `Still off: R B1. <groups>` with the Landed line's groups.
14. A Landed line that names only ruled-off or not-a-switch rows still goes to every name.
15. A verdict row that adds a switch to a finished stage sends no Still off line.

## Deploy steps for the lead

- No config key, setting or store migration. The index rebuilds its rows itself: `DERIVED` 35 makes every older row stale, and the next list or refresh makes it again.
- No interface number change.

## Before the local checks

- The `test_rule.py` failures above come from this sandbox's Python 3.12.3. Expect them green on the usual interpreter.
- The renames `keep` rows (decision 5) are needed for `moxi-dev check --only renames` to pass. They are inside the build commit.
- Browser tests that need the page drawing switches don't exist; the page's TS was left alone as asked.

## Scan

`moxi publishing scan --ci --rev HEAD --from 459cdaa39a3ddaa7995ddb368cf69d1190374a45 .`:

- The first run exited 3 with one hit: the build commit's message carried a `Claude-Session:` session link (`message line 28, session-link`). That line was dropped from the message, which made the build commit 9118514ba.
- The run over the final two commits exited 0 with no hit.
- My own read of `git diff 459cdaa39..HEAD` found no home path, machine name, user name, token or key.
