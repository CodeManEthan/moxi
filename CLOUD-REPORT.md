effort: high

# Cloud report: how long building usually takes (rounds)

Start commit: `d05cf9a394e7a947038ee76564112c51f2439f61` (one below the tip of
`origin/ci/queue-d05cf9a394e7-758`), checked out as `claude/cloud-but-b1-build-usual-time`.
Nothing of this stage was in the start commit: no `usual_time` module, no `usual` or
`building` key, no `--no-session`. All of it is built here, in one commit.

No Moxi startup tool was among this session's tools, so the user preference that asks
for one could not be followed; nothing else depended on it.

## What was built, file by file (packages/rounds)

- `src/moxi_rounds/usual_time.py` (new): the rule and the range. `builder_role(entries)`
  (the `by` of the flow's `build` entry via `flows.entry_of`, else `builder`);
  `spans(state)` (one pass over the history, then one `Span` per `builds.builds` build,
  with `repo`, `stage`, `n`, `started_at`, `handed_over_at`); `building(state)` (the
  span of each stage's open build, by stage); `items` / `from_item` (the index item);
  `usual(spans)` (each repo's `{low_s, high_s, builds, needed}`, one pass and a sort per
  repo); `round_down` / `round_up`; `seconds` (an `at` as epoch seconds, None when it
  doesn't read). Constants `NEWEST = 40`, `NEEDED = 20`, `CUTS = 10`, `BUILDER`. It
  imports only `builds`, `flows` and `state` (no claiming, board or write) and reads no
  file, git or clock.
- `index.py`: new kind `SPAN = "span"` in `ITEMS` (`usual_time.items`), item id the
  commission's line; `DERIVED` 39 -> 41; docstring (the `items` table and "A later kind
  of record"); `"SPAN"` in `__all__`. No table or `STEPS` change.
- `board.py`: `lines` works out `usual_time.building(part_.state)` once a round and
  `staff` adds `building` to every line (null with no stage, no build or an ended one);
  docstring "Lines" and `lines`' docstring.
- `pagehandlers.py`: the gather adds `usual` (`_usual(given)`: the span items of every
  round of the listing, any status, sorted by project and slug, line order within a
  round); `_empty` carries `"usual": {}` (so the `error` value and `_failed` have it);
  docstring "One gather".
- `page.py`: `LINE` declares `building` (nullable table of two nullable strings);
  `USUAL` and `BOARD["usual"]` (`lb.Out("table", items=USUAL)`, keys are data); the
  `GET /api/rounds` line of the docstring.
- `claiming.py`: `claim(..., no_session=False)`; with it `_claim_for_elsewhere` records
  `build.claimed` in `usual_time.builder_role(view.state.steps)`, harness/session None,
  `sole` false, no `launch`, without calling `acts.caller`, `acts.launch_id` or
  `acts.start_settler`; gate `build_role` refuses another role naming the build step's;
  the open-build gate is shared (`_open_build`); `Claimed` gains `no_session` and its
  `line` reads `claimed B<n> of ROUND as ROLE, with no session; act <id>`. Docstring.
- `cli.py`: only the claim line of the docstring, `_declare_claim` (`--no-session`, the
  verb's help) and `_claim` (`--no-session` with `--step` is a usage refusal before any
  log is read; with the flag the no-session line of `acts.no_session_line` is not
  printed).
- `README.md`: the claim row of Commands; "A claim for a builder elsewhere" under "Who
  works on a build"; "How long building takes" right after "What shows it".
- `CHANGELOG.md`: one bullet, first under `## Unreleased`.
- Tests: `tests/test_usual_time.py` (new), `tests/test_claim.py`,
  `tests/test_page_gather.py` (a section of its own at the end; `verified` untouched),
  `tests/test_references.py` (41), `tests/test_page.py` (`conforms`, and one new test of
  it, see decisions).

No other file or package changed. No deploy step: no config, no setting, no store
migration (the index's schema is unchanged; rows are made again under the new
`DERIVED`).

## Tests added, and what each proves

tests/test_usual_time.py (52 cases):

| Done-when line | Test |
|---|---|
| builder restarted / fresh builder: first claim stays | `test_a_builder_restarted_or_a_fresh_builder_keeps_the_first_claim_as_the_start` |
| fix passes, re-checks, merges change neither time | `test_fix_passes_re_checks_and_merges_after_the_hand_over_change_neither_time` |
| dropped and commissioned again: a new build; the dropped counts only if handed over | `test_a_build_dropped_and_commissioned_again_is_a_new_build_with_its_own_start`, `test_a_build_dropped_after_its_hand_over_keeps_its_time`, `test_a_round_dropped_ends_its_builds_and_is_no_hand_over` |
| the wait before the builder is not building | `test_the_wait_before_the_builder_claims_is_not_building` |
| cloud session: the starter's claim is the start; without one, none | `test_a_claim_its_starter_makes_with_no_session_is_the_start`, `test_a_build_with_no_builder_s_claim_has_no_start` |
| first builder's claim after the hand-over: no start | `test_a_builder_s_first_claim_after_the_hand_over_is_no_start` |
| same second / unreadable time: no start | `test_a_hand_over_at_the_same_second_as_the_start_gives_no_start`, `test_a_time_that_can_t_be_read_gives_no_start[start,hand-over]` |
| a start and no hand-over | `test_a_build_with_a_start_and_no_hand_over_is_still_being_built` |
| a claim that names another build's id | `test_a_claim_that_names_another_build_s_id_counts_for_nothing`, also `test_an_event_counts_only_for_the_build_of_its_own_stage` |
| the four hand-overs, a flow with no verification among them | `test_a_claim_in_another_role_hands_the_build_over`, `test_a_verdict_of_kind_build_hands_the_build_over`, `test_in_a_flow_with_no_verification_a_join_or_a_finish_hands_it_over[queue.join,finish.done]` |
| a verdict of another kind (design, step) is none | `test_a_verdict_of_another_kind_is_no_hand_over[design,step]` |
| build step of another role's name; one naming none; `builder` claim then a hand-over | `test_a_build_step_with_another_role_s_name_has_that_role_build`, `test_a_build_step_that_names_no_role_is_the_builder_s`, `test_a_claim_as_builder_where_the_build_step_is_another_role_s_hands_it_over`, `test_the_role_is_the_flow_s_the_round_follows_now` |
| hand-over earlier by the clock though later in the log | `test_a_hand_over_earlier_by_the_clock_though_later_in_the_log_gives_no_start` |
| 19 give no range, 20 do | `test_nineteen_builds_give_no_range_and_twenty_do` |
| newest 40 by hand-over, not commission; a tie at the edge | `test_only_the_newest_forty_by_hand_over_count_not_by_commission`, `test_two_hand_overs_of_one_second_at_the_edge_keep_the_order_given` |
| a repo with no build time has its entry | `test_a_repo_with_no_build_time_yet_has_its_entry_and_one_with_no_repo_none` |
| two projects never mix, another project's round included | `test_two_projects_never_mix_a_build_counting_where_its_repo_is` |
| rounding below/at/above each boundary, low and high | `test_each_end_rounds_outward_by_the_step_of_its_own_value` (12 cases, incl. 4m30s, 59m10s, 9h50m) |
| a low end under a minute; 20 equal times | `test_a_low_end_under_a_minute_is_a_minute`, `test_twenty_equal_times_give_a_range_round_that_time` |
| a stage commissioned twice keeps both spans in the index | `test_a_stage_commissioned_twice_keeps_both_spans_in_the_index` |
| index spans equal log spans: open, closed, dropped round | `test_spans_from_the_index_are_the_spans_from_the_log[None,round.closed,round.dropped]` |
| a row of the older `DERIVED` is read from its log | `test_a_row_made_under_an_older_count_is_read_from_its_log` |
| one pass over the spans, counted | `test_every_project_s_range_is_worked_out_in_one_pass_over_the_spans` (an iterable that can be gone over once and counts what is taken) |
| (the basic rule) | `test_a_build_runs_from_its_builder_s_first_claim_to_its_verdict` |

tests/test_claim.py (9 new; the existing claim tests are unchanged and pass):

| Done-when line | Test |
|---|---|
| in a session, with a launch id set: the event holds none, `sole` false, `acts.caller`/`acts.launch_id` never asked (they raise if called), no settler; the whole output is the one line; the actor is there | `test_a_claim_with_no_session_records_none_of_the_session_and_starts_no_settler` |
| a build step with another role's name: the event carries it, `--role` with it is taken | `test_a_claim_with_no_session_takes_the_build_step_s_role_of_the_flow` |
| refusal with `--step`: exit 2, words, nothing written | `test_a_claim_with_no_session_and_a_step_is_refused_as_usage` |
| refusal of another role: exit 3, words naming the build step's role, nothing written | `test_a_claim_with_no_session_in_another_role_is_refused_naming_the_builder_s` |
| no open build refused as today | `test_a_claim_with_no_session_of_a_stage_with_no_open_build_is_refused` |
| a start through `usual_time.spans`; a builder's later claim keeps it and supersedes the claim | `test_a_build_claimed_with_no_session_gets_a_start_its_builder_s_claim_keeps` |
| `workers.read` never ends it `moved` (its starter claims another round's build) nor `yielded` (an earlier agent's builder record open) | `test_a_claim_with_no_session_is_never_moved_or_yielded` |
| reading M: ROUND and STAGE left out in the worktree | `test_a_claim_with_no_session_in_the_build_s_worktree_names_its_round_and_stage` |

tests/test_page_gather.py (6 new, in "how long building usually takes"):

| Done-when line | Test |
|---|---|
| `usual` served; `building` on every line: being built, handed over, no claim, an ended build (null), lines with no stage (null) | `test_every_line_serves_its_open_build_s_building` |
| closed and dropped rounds count | `test_closed_and_dropped_rounds_count_in_the_usual_time` |
| an unreadable round doesn't stop it (and 20 builds give the range) | `test_twenty_builds_give_the_range_and_an_unreadable_round_holds_up_nothing` |
| `error` value has `usual` as `{}` | `test_the_value_in_state_error_has_no_usual_time` |
| a hand-over in one round changes `usual`, leaves another round's `rev` | `test_a_hand_over_in_one_round_changes_the_usual_time_and_no_other_round_s_rev` |
| with fresh rows a gather derives no row (counted calls of `index._derive`: 0) | `test_a_gather_folds_no_log_for_the_usual_time_when_the_rows_are_fresh` |

tests/test_page.py: `conforms` reads a table whose items are one `Out` (keys are data);
the existing tests pass with the new keys (`set(value) == {"now", *page.BOARD}` and each
line's keys equal `page.LINE`'s); `test_a_table_whose_keys_are_data_conforms_only_with_values_of_its_shape`
shows such a table with a wrong value, an extra key, a null value or a list fails it.
tests/test_page_name.py borrows `conforms` and passes unchanged.

tests/test_references.py: `test_the_index_body_lists_them_and_rows_are_derived_again`
pins 41.

## Suites run (as an ordinary user, umask 022, UV_PYTHON=3.12)

- packages/rounds, whole suite (default markers), `-n 4`: **8645 passed, 68 failed,
  5 skipped, 671 s wall**. All 68 failures are in tests/test_rule.py (`moxi rounds:
  error: unrecognized arguments: narrow:Q1=...`, argparse refusing a positional after
  options in this sandbox). The same file run at the start commit (my work stashed):
  68 failed, 99 passed, and the sorted list of failing test ids is identical (`diff`
  empty). Not caused by this change.
- After the whole run I moved `"usual": {}` in `_empty` to a line of its own (see
  decisions) and re-ran the touched files: test_page, test_page_name, test_page_gather,
  test_usual_time, test_claim, test_references, test_index: 244 passed (16.6 s); then
  test_claim.py with the worktree test added: 43 passed.
- Browser tests, `pytest -m browser -n 2`, with `PLAYWRIGHT_BROWSERS_PATH` a folder of
  symlinks naming build 1248 for the installed 1243: **141 passed, 0 failed, 0 skipped,
  374 s**.
- Five runs under `-n 2` of the new tests (`-k` selecting them in test_usual_time,
  test_claim and test_page_gather): 73 passed each time (4.6, 5.3, 4.4, 3.8, 4.5 s). None
  of them waits on time, a process or a socket: every time is written out, the gather
  uses the tests' fake clock, and no settler starts.
- `uv run --locked moxi-dev check --static`: **exit 0** (tags, refs, names, ruff,
  renames, release, pronouns, machine, times, reads all pass). Its first run failed one
  step, renames: `pagehandlers.py:597: string lookup still names 'closed'`, because I
  had edited the line `"recent": [], "rounds": [], "closed": [], "unreadable": []}`,
  which a `keep` row of packages/moxi-dev/renames.tsv covers by its exact text. I left
  that line as it was and put `"usual": {},` on a line above it, so no row outside the
  package was needed.
- `uv run --locked moxi-dev check --only lint`: exit 1 only for the known deptry
  finding `tests/test_kit.py:868:12: DEP001 '_wmi'` in packages/moxi-dev; rounds' lint
  (import contracts, deptry in and outside tests) passes.

Failures judged to be the sandbox's: the 68 of test_rule.py (above) and the `_wmi`
finding. No test needed a system bus or a newer git in the rounds suite run here.

Owed by the lead on Windows and macOS (not runnable here): tests/test_usual_time.py,
tests/test_claim.py, tests/test_page_gather.py, tests/test_page.py,
tests/test_references.py. Nothing in them uses a path separator, a line ending or a file
permission; times are written out in UTC.

## Readings A to N, as found in the code

- **A (minor)** One function, `usual_time.builder_role(entries)`, the `by` of
  `flows.entry_of(entries, "build")`, else `builder`. `claiming` (with the flag) and
  `spans` both call it with `state.steps`, the flow the round follows now; a claim made
  before a flow change is read under the new flow
  (`test_the_role_is_the_flow_s_the_round_follows_now`). Fits the code as given.
- **B (minor)** "First" is log order: `spans` takes the first event of each kind as the
  log gives them. The clocks are compared only at the end: a hand-over at or before the
  start, or either time unreadable, sets `started_at` None and keeps `handed_over_at`.
- **C (minor)** `spans` opens and ends builds as `builds._builds` does (a commission
  opens its stage's build, `build.dropped`/`finish.done` end it at that line,
  `round.dropped` ends all); an event counts for the stage's open build only, a claim
  only when its `build` equals the commission's `build`. `finish.done` counts before it
  ends the build; drops are no hand-over.
- **D (minor)** Every build has a span and an item, Nones where unknown. The body is
  `{repo, stage, started_at, handed_over_at}`; the id is the commission's line. A
  commission with no repo gives `repo` "" and no range counts it.
- **E (minor)** `usual` has an entry for every repo any build names, `builds` 0 and both
  ends null before any time; `builds` is the count the range is made from (at most 40),
  `needed` 20, ends whole seconds (`math.floor`/`math.ceil` of the step multiple).
- **F (minor)** The gather sorts the rounds by (project, slug) and keeps each round's
  items in line order; `usual` stable-sorts by hand-over second, so ties keep that order.
- **G (minor)** Each end's step is read from its own unrounded value (`_step_s`).
- **H (minor)** Repo keys are used as the log writes them.
- **I (minor)** `lines` calls `usual_time.building` once a round; every line takes its
  stage's entry or null. The strip, records, card and `show` are unchanged.
- **J (minor)** The gather reads the span items of every summary the listing gives,
  every status; an unreadable round's summary holds no items. `_empty` carries
  `"usual": {}`, so the `error` value (both paths) has it.
- **K (minor)** One keyword, `no_session=False`. With it `claim` returns through
  `_claim_for_elsewhere` before `acts.caller`, `acts.launch_id` or
  `acts.start_settler` could be called (the test makes the first two raise). Without
  it the old code path runs unchanged; the only edit inside it is that the open-build
  gate is now made by a shared helper with the same words. All existing claim tests
  pass unchanged.
- **L (minor)** `--no-session` with `--step` raises `BadArgument` in `_claim` before any
  read (exit 2). Another `--role` is refused by the gate `build_role` (exit 3, nothing
  written), naming the build step's role; the same role given is taken.
- **M (minor)** ROUND and STAGE may be left out in the worktree (tested). Nothing
  refuses a second such claim or one after the hand-over.
- **N (minor)** With the flag only the act line is printed (the test compares the whole
  output).

## Decisions and what didn't fit

- **test_page.py got one new test besides `conforms`** (minor). The done-when asks to
  "see that such a table with a wrong value still fails it", which needs a test; it is
  added after the board tests and changes no existing test. Forecloses nothing.
- **`"usual": {}` on its own line in `_empty`** (minor), to leave the line a renames
  `keep` row covers byte for byte; the empty value's key order puts `usual` after
  `waiting` (JSON key order carries no meaning here).
- **`SPAN` sits before `HOLD` in `ITEMS`** (minor): `HOLD`'s line closes the dict, so the
  new entry is a line of its own before it. Item positions within a row follow; nothing
  reads them by position across kinds. `"SPAN"` is a line of its own in `__all__`.
- **`Claimed` gains a field `no_session`** (minor) so its `line` can say "with no
  session"; the event's fields are unchanged.
- **The high end has no one-minute floor** (minor): the design gives it only to the low
  end; a time is at least one second, so the high end rounds up to at least a minute.
- **The refusal's fix line** for another role is `moxi rounds claim ROUND B<n>
  --no-session --role <build step's role>` (minor).
- Nothing in the design contradicted the code. The facts given were all confirmed:
  `DERIVED` was 39; `builds.Build` has `repo`, `stage`, `n`, `ended` and no build id (the
  id is read from the commission event); `acts.start_settler` returns at once for no
  session; `rev` hashes the whole round value, so a line's `building` does change its
  own round's `rev` (only that round's, since `usual` is outside the rounds);
  `workers.read` never makes an unknown agent's claim `moved` or `yielded`; verdicts.py
  compares with the commission's builder (`step_workers.build_worker`), and batching.py
  answers `queued build: builder claim has no session` for a queued build.

## Examples

`usual` (from the fixture script below, a project with 20 past builds):

```json
{"heron": {"builds": 20, "high_s": 4500, "low_s": 300, "needed": 20}}
```

A repo with too few times: `{"kestrel": {"low_s": null, "high_s": null, "builds": 2, "needed": 20}}`.

`building` of a line whose build is being built, and of one handed over:

```json
{"started_at": "2026-12-01T09:30:00Z", "handed_over_at": null}
{"started_at": "2026-11-27T10:11:00Z", "handed_over_at": "2026-11-27T10:40:00Z"}
```

The index's item (table `items`, from the scratch home below): `kind` `span`, `id` `3`
(the line of the commission), `body`:

```json
{"handed_over_at": null, "repo": "heron", "stage": "B1", "started_at": "2026-12-22T07:56:52Z"}
```

## After the upgrade, until each index row is made again

Every row made by older code carries `derived` 39 (or 40) and is stale to this code
(`_fresh` wants 41). Nothing is wrong on screen: every read of a stale row (`list`,
`show`, the page's gather, which reads with `refresh=False`) folds that log itself and
answers with its spans, so `usual` and `building` are right from the first page load.
The cost is that each gather folds every stale log, open, closed or dropped, until a row
is made again: any write to a round's log remakes its row, and any command that
refreshes (`moxi rounds list` without the page, `show`, `rebuild`) remakes the rows it
reads. Until then the doctor's index check names each stale row ("has a log that
changed since the index last read it"). A process still running the older code sees
rows made under 41 as stale in turn and folds the log; if it writes, it remakes that row
under 39 with no span items, and this code folds that log again until its next refresh.
Shown below with the start commit's code.

## The real command, in a scratch home

HOME, MOXI_HOME and every XDG folder in a fresh temporary folder; a made-up project `heron` with a one-commit git repo; a round in the `fix` flow with B1 commissioned (`commission ROUND --repo --branch --builder`). The script:

```bash
#!/bin/bash
# The real command in a scratch home: a made-up project `heron`, a round in the fix flow
# with B1 commissioned, then claim --no-session, both refusals, show, the log line, --help.
set -u
S=$1   # the scratch folder, made by the caller
export HOME=$S/home MOXI_HOME=$S/moxi-home XDG_CONFIG_HOME=$S/xdg/config \
  XDG_DATA_HOME=$S/xdg/data XDG_STATE_HOME=$S/xdg/state XDG_CACHE_HOME=$S/xdg/cache \
  XDG_RUNTIME_DIR=$S/xdg/runtime
mkdir -p "$HOME" "$MOXI_HOME" "$XDG_CONFIG_HOME" "$XDG_DATA_HOME" "$XDG_STATE_HOME" \
  "$XDG_CACHE_HOME" "$XDG_RUNTIME_DIR"
chmod 700 "$XDG_RUNTIME_DIR"
unset MOXI_LAUNCHER_REQUEST
MOXI=${MOXI:-<checkout>/.venv/bin/moxi}
R=$S/heron-repo
git init -q -b main "$R"
git -C "$R" -c user.name=dev -c user.email=dev@example.invalid commit -q --allow-empty -m start
run() { echo "\$ moxi $*"; "$MOXI" "$@"; echo "[exit $?]"; }
run projects add heron --root "$R"
run projects set heron --notes-root "$S/notes"
run rounds open heron/first-fix --description "a made-up fix" --flow fix --as lead
run rounds commission heron/first-fix --repo heron --branch fix-one --builder cloud-builder --as lead
run rounds claim heron/first-fix B1 --no-session --as starter
run rounds claim heron/first-fix --step retro --no-session --as starter
run rounds claim heron/first-fix B1 --no-session --role checker --as starter
run rounds show heron/first-fix
echo "--- the claim's line in the log"
grep '"build.claimed"' "$S/notes/rounds/first-fix/"*.jsonl
echo "--- claim --help"
"$MOXI" rounds claim --help
```

Its output from the claim on (the project, round and commission steps before it all exited 0). On the first line of `show`'s output the round's name, `heron/first-fix`, is written `<ROUND>`: the publishing scan reads `round` followed by a project and slug as a pointer to a real round.

```
$ moxi rounds claim heron/first-fix B1 --no-session --as starter
claimed B1 of heron/first-fix as builder, with no session; act 1331b401ca4dd13c
[exit 0]
$ moxi rounds claim heron/first-fix --step retro --no-session --as starter
moxi rounds claim: --no-session claims a build for its builder, not a round's own step
  fix: moxi rounds claim [ROUND B<n>] --no-session
[exit 2]
$ moxi rounds claim heron/first-fix B1 --no-session --role checker --as starter
moxi rounds claim: refused, with nothing written:
  - a claim with no session is the builder's, and heron/first-fix's flow gives its build step to 'builder', not 'checker'
    run: moxi rounds claim heron/first-fix B1 --no-session --role builder
[exit 3]
$ moxi rounds show heron/first-fix
round <ROUND>   open   flow fix (build, verify-build, finish)
description: a made-up fix
lead: none
folder: <scratch>/notes/rounds/first-fix
step: build of B1, ready
close waits for: step build of B1, ready; step verify-build of B1, waiting; step finish of B1, waiting; stage B1, not finished; build of B1, open
stage B1: heron on fix-one

builds: 1
  B1: heron on fix-one, base bfac26d, target main, builder cloud-builder; empty
    worktree: <scratch>/moxi-home/data/rounds/worktrees/heron/fix-one
    scratch: <scratch>/moxi-home/cache/rounds/scratch/heron/fix-one/aec7cab26bae99bd
    worker builder: no session, claimed at 2026-12-22 07:56
    slices: one slice not sized
    why: all of fix-one was on main at its commission
    the lead drops it: moxi rounds drop heron/first-fix B1 --by lead --record PTR

waiting items: none

switches: none

decisions: none

questions: none

rulings: none

verdicts: none

repairs: none

history: 4 events
  1  2026-12-22 07:56:51  lead  round.opened
  2  2026-12-22 07:56:51  lead  stage.declared  B1
  3  2026-12-22 07:56:51  lead  build.commissioned  B1
  4  2026-12-22 07:56:52  starter  build.claimed  B1
[exit 0]
--- the claim's line in the log
{"v":1,"n":4,"at":"2026-12-22T07:56:52Z","actor":"starter","type":"build.claimed","stage":"B1","build":"aec7cab26bae99bd","role":"builder","harness":null,"session":null,"act":"1331b401ca4dd13c","sole":false}
--- claim --help
usage: moxi rounds claim [-h] [--step STEP] [--role ROLE] [--no-session]
                         [--as NAME]
                         [ROUND] [STAGE]

Record yourself as working on a build (or a round's own step with --step) in a
role its flow gives: the session turns serves above this command, the launcher
request id when stamped, and the act's id printed last; with no session found
it still records the claim. A step claim also makes the step's scratch folder
and prints its line before the act line. With --no-session it records, for a
builder working elsewhere, that the building began, with no session and
nothing that looks for one.

positional arguments:
  ROUND         the round, <project>/<slug>; left out in a build's worktree,
                the round of the open build on the branch checked out there
  STAGE         the stage whose open build you work on, B<n>; given with ROUND
                for a build claim, and left out with --step

options:
  -h, --help    show this help message and exit
  --step STEP   a round's own step to claim (design, verify-design, retro,
                ...), with ROUND and no STAGE
  --role ROLE   the role you work in, one the round's flow gives a stage's
                step from build on (default: builder) or the round step's role
                with --step
  --no-session  for a builder working where this machine can't see it (a cloud
                session): record the build's start in the flow's build-step
                role, with no session, launch id or settler; run once, by
                whoever starts that builder, when its session starts. Not with
                --step, and --role may name only the build step's role
  --as NAME     who is doing this, kept with what is recorded (default: the
                user the command runs as)
```

## `usual` and `building` on the test fixtures, beside a hand count

A one-off test file using the rounds conftest fixtures, put in tests/, run once and removed by its full name (it is not in the commit). Twenty closed rounds of `heron`, each with one build handed to its checker after the given minutes, and one open round whose B1 is being built:

```python
"""A one-off script on the test fixtures, removed after it runs: the board's `usual` and
one `building` for a project with 20 past builds, beside the range counted by hand from
the log lines."""

from __future__ import annotations

import json
import math

import pytest

from moxi_rounds import log, opening

ph = pytest.importorskip("moxi_rounds.pagehandlers")


def test_print_usual_beside_a_hand_count(tmp_path, add_project, write_config, capsys):
    add_project("heron", notes_root=tmp_path / "notes")
    write_config("")
    rounds_dir = tmp_path / "notes" / "rounds"
    took = [7, 9, 12, 14, 15, 18, 21, 22, 25, 26, 28, 31, 33, 35, 38, 42, 47, 55, 64, 80]
    for k, minutes in enumerate(took):
        name = f"heron/past-{k:02d}"
        opening.open_round(name, description="a placeholder round", by="planner", flow="fix")
        path = log.round_log(rounds_dir / f"past-{k:02d}")
        build = f"{k:016x}"
        day = f"2026-11-{k + 1:02d}"
        log.append(path, "stage.declared", {"id": "B1", "repo": "heron",
                                             "branch": "b1", "after": []},
                   by="lead", at=f"{day}T09:00:00Z")
        log.append(path, "build.commissioned", {"stage": "B1", "repo": "heron",
                                                "branch": "b1", "build": build},
                   by="lead", at=f"{day}T09:01:00Z")
        claim = {"stage": "B1", "build": build, "harness": None, "session": None,
                 "act": "a" * 16, "sole": False}
        log.append(path, "build.claimed", {**claim, "role": "builder"}, by="starter",
                   at=f"{day}T10:00:00Z")
        hours, mins = divmod(minutes, 60)
        log.append(path, "build.claimed", {**claim, "role": "checker"}, by="checker",
                   at=f"{day}T{10 + hours:02d}:{mins:02d}:00Z")
        log.append(path, "finish.done", {"stage": "B1", "tip": "1" * 40}, by="lead",
                   at=f"{day}T12:00:00Z")
        log.append(path, "round.closed", {}, by="lead", at=f"{day}T12:30:00Z")
    opening.open_round("heron/now", description="a placeholder round", by="planner",
                       flow="fix")
    path = log.round_log(rounds_dir / "now")
    log.append(path, "stage.declared", {"id": "B1", "repo": "heron", "branch": "b1-now",
                                         "after": []}, by="lead", at="2026-12-01T09:00:00Z")
    log.append(path, "build.commissioned", {"stage": "B1", "repo": "heron",
                                            "branch": "b1-now", "build": "f" * 16},
               by="lead", at="2026-12-01T09:01:00Z")
    log.append(path, "build.claimed", {"stage": "B1", "build": "f" * 16, "role": "builder",
                                        "harness": None, "session": None,
                                        "act": "b" * 16, "sole": False},
               by="starter", at="2026-12-01T09:30:00Z")
    capsys.readouterr()

    value = ph.Board().current()
    [line] = [one for one in value["rounds"] if one["name"] == "heron/now"][0]["lines"]

    # By hand, from the log lines: each round's builder claim and checker claim.
    times = []
    for k in range(20):
        events = log.read(log.round_log(rounds_dir / f"past-{k:02d}"))
        start = next(one["at"] for one in events if one["type"] == "build.claimed"
                     and one["role"] == "builder")
        handed = next(one["at"] for one in events if one["type"] == "build.claimed"
                      and one["role"] == "checker")
        h1, m1 = int(start[11:13]), int(start[14:16])
        h2, m2 = int(handed[11:13]), int(handed[14:16])
        times.append(((h2 * 60 + m2) - (h1 * 60 + m1)) * 60)
    data = sorted(times)
    # The 'exclusive' cuts: position i*(n+1)/10, read between the two values around it.
    n = len(data)
    low_pos, high_pos = 1 * (n + 1) / 10, 9 * (n + 1) / 10
    low = data[int(low_pos) - 1] + (low_pos - int(low_pos)) * (
        data[int(low_pos)] - data[int(low_pos) - 1])
    high = data[int(high_pos) - 1] + (high_pos - int(high_pos)) * (
        data[int(high_pos)] - data[int(high_pos) - 1])
    # The low cut is under an hour: a five-minute step, down. The high one is over an
    # hour and under ten: a fifteen-minute step, up.
    assert low < 3600 <= high < 36000
    by_hand = {"low_s": math.floor(low / 300) * 300, "high_s": math.ceil(high / 900) * 900}
    with capsys.disabled():
        print("\nbuild times (s), sorted:", data)
        print("cut 10th:", low, "cut 90th:", high, "rounded by hand:", by_hand)
        print("usual:", json.dumps(value["usual"], sort_keys=True))
        print("building of heron/now B1:", json.dumps(line["building"], sort_keys=True))
    assert value["usual"]["heron"] == {**by_hand, "builds": 20, "needed": 20}
```

Output:

```
build times (s), sorted: [420, 540, 720, 840, 900, 1080, 1260, 1320, 1500, 1560, 1680, 1860, 1980, 2100, 2280, 2520, 2820, 3300, 3840, 4800]
cut 10th: 558.0 cut 90th: 3785.999999999999 rounded by hand: {'low_s': 300, 'high_s': 4500}
usual: {"heron": {"builds": 20, "high_s": 4500, "low_s": 300, "needed": 20}}
building of heron/now B1: {"handed_over_at": null, "started_at": "2026-12-01T09:30:00Z"}
```

By hand: the 20 times sorted; the exclusive cuts sit at positions 2.1 and 18.9, so the 10th is 540 + 0.1 x 180 = 558 s and the 90th 3300 + 0.9 x 540 = 3786 s. 558 s is under an hour: down to 5 minutes, 300 s. 3786 s is over an hour and under ten: up to 15 minutes, 4500 s. `usual` says the same.

## The start commit's code reading the home this code wrote

A `git worktree` of the start commit in a temporary folder of its own (`git worktree add --detach <old>/tree d05cf9a3...`), its packages' `src` folders put first on `PYTHONPATH`, removed afterwards with `git worktree remove <old>/tree` and `rmdir <old>`. The script:

```bash
#!/bin/bash
# Let the code of the start commit read a home the new code wrote, its index included.
# older.sh <scratch home folder> <worktree of the start commit>
set -u
S=$1 W=$2
export HOME=$S/home MOXI_HOME=$S/moxi-home XDG_CONFIG_HOME=$S/xdg/config \
  XDG_DATA_HOME=$S/xdg/data XDG_STATE_HOME=$S/xdg/state XDG_CACHE_HOME=$S/xdg/cache \
  XDG_RUNTIME_DIR=$S/xdg/runtime
PY=<checkout>/.venv/bin/python
OLD=$(ls -d "$W"/packages/*/src | paste -sd:)
DB=$(find "$MOXI_HOME" -name index.db | head -1)
rows() {
  "$PY" -I -c 'import sqlite3,sys; c=sqlite3.connect(sys.argv[1]); print("logs (slug, derived):", c.execute("SELECT slug, derived FROM logs ORDER BY slug").fetchall()); print("span items:", c.execute("SELECT slug, id, body FROM items WHERE kind = ? ORDER BY slug", ("span",)).fetchall())' "$DB"
}
echo "--- the index as the new code left it ($DB relative to MOXI_HOME: ${DB#$MOXI_HOME/})"
rows
echo "--- the older code: which index module and DERIVED"
PYTHONPATH=$OLD "$PY" -c 'import sys; from moxi_rounds import index; print("from the worktree:", index.__file__.startswith(sys.argv[1]), "DERIVED", index.DERIVED, "SPAN kind:", hasattr(index, "SPAN"))' "$W"
echo "--- older: moxi rounds list"
PYTHONPATH=$OLD "$PY" -m moxi rounds list; echo "[exit $?]"
echo "--- older: moxi rounds show heron/first-fix"
PYTHONPATH=$OLD "$PY" -m moxi rounds show heron/first-fix; echo "[exit $?]"
echo "--- the index after the older code"
rows
echo "--- the new code: moxi rounds list, then the index"
<checkout>/.venv/bin/moxi rounds list; echo "[exit $?]"
rows
```

Output (on `show`'s first line the round's name is written `<ROUND>`, as above):

```
--- the index as the new code left it (<scratch>/moxi-home/data/rounds/index.db relative to MOXI_HOME: data/rounds/index.db)
logs (slug, derived): [('first-fix', 41)]
span items: [('first-fix', '3', '{"handed_over_at": null, "repo": "heron", "stage": "B1", "started_at": "2026-12-22T07:56:52Z"}')]
--- the older code: which index module and DERIVED
from the worktree: True DERIVED 39 SPAN kind: False
--- older: moxi rounds list
heron/first-fix   open   flow fix   step build of B1, ready   open questions: 0   parked: 0
[exit 0]
--- older: moxi rounds show heron/first-fix
round <ROUND>   open   flow fix (build, verify-build, finish)
description: a made-up fix
lead: none
folder: <scratch>/notes/rounds/first-fix
step: build of B1, ready
close waits for: step build of B1, ready; step verify-build of B1, waiting; step finish of B1, waiting; stage B1, not finished; build of B1, open
stage B1: heron on fix-one

builds: 1
  B1: heron on fix-one, base bfac26d, target main, builder cloud-builder; empty
    worktree: <scratch>/moxi-home/data/rounds/worktrees/heron/fix-one
    scratch: <scratch>/moxi-home/cache/rounds/scratch/heron/fix-one/aec7cab26bae99bd
    worker builder: no session, claimed at 2026-12-22 07:56
    slices: one slice not sized
    why: all of fix-one was on main at its commission
    the lead drops it: moxi rounds drop heron/first-fix B1 --by lead --record PTR

waiting items: none

switches: none

decisions: none

questions: none

rulings: none

verdicts: none

repairs: none

history: 4 events
  1  2026-12-22 07:56:51  lead  round.opened
  2  2026-12-22 07:56:51  lead  stage.declared  B1
  3  2026-12-22 07:56:51  lead  build.commissioned  B1
  4  2026-12-22 07:56:52  starter  build.claimed  B1
[exit 0]
--- the index after the older code
logs (slug, derived): [('first-fix', 39)]
span items: []
--- the new code: moxi rounds list, then the index
heron/first-fix   open   flow fix   step build of B1, ready   open questions: 0   parked: 0
[exit 0]
logs (slug, derived): [('first-fix', 41)]
span items: [('first-fix', '3', '{"handed_over_at": null, "repo": "heron", "stage": "B1", "started_at": "2026-12-22T07:56:52Z"}')]
```

## The publishing scan

`timeout -s INT -k 30 600 uv run --locked moxi publishing scan --ci --rev HEAD --from d05cf9a394e7a947038ee76564112c51f2439f61 .`,
from the repo root, run on the build commit and again with this report's commit on top:
**exit 0** on the build commit. With the report on top it first exited 3 on two lines
of this report, both `round-pointer` hits on the first line of `show`'s output, quoted
twice, where the word round comes before the round's project and slug; with the name written `<ROUND>` there it exits
**0**. Its output on a clean run was nothing but uv's lines building and installing the
workspace's editable packages (no finding). My own read of `git diff d05cf9a39..HEAD`
found no home path, machine name, user name, token or key; this report names the
sandbox's folders only as `<checkout>`, `<scratch>`, `<old>` and `<tools>`.

## For the lead before the local checks

- `DERIVED` is 41 here; the build that takes 40 lands separately, and whoever lands
  second sees to the merge of that number and of `ITEMS` (each adds a line of its own).
- The renames `keep` row for `_empty`'s last line still matches: that line is unchanged.
- test_rule.py's 68 failures are this sandbox's argparse, identical at the start commit.
