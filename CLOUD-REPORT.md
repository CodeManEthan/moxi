# B1 build report: memory-search-fast (cloud session)

Stage B1 of the Memory page design (v3, frozen): section 3, B1's parts of sections 10
and 11, and B1 in section 12. Package: memory alone. Built in a cloud sandbox on branch
`claude/cloud-build-mpg-b1`, which starts at the build's base 4db7792e7. All three slices
are committed and pushed, in the brief's order. No slice had been committed on the branch
before this session.

Every test run below ran on Linux (this sandbox, 4 cores, Python 3.12.3, SQLite 3.45.1),
as user `checker`, with `-n 2` at most and one pytest run at a time.

Baseline at the base commit: `packages/memory` whole, 2238 passed, 6 skipped in 377 s.
That run overlapped my first edits to `search.py`, so it is only nearly a clean baseline.
Nothing in it failed, and no test has been red in this build, so no base comparison of a
red test was needed.

## S1: the filters as sets, the project rule, ranking inside the sets

Commit da3cd0122 `memory: a search answers its filters from the indexes, then ranks
inside them`. Files: `search.py`, `tests/test_search.py`.

What it built (section 3, points 1 to 4 and 7):
- `_Sets` turns each filter into a set of row ids, each answered from an index or the
  session table without reading a row:
  - project: `_project`, the table's sessions with that label joined over
    `<table>_by_session`, plus the rows with that label of their own in sessions the
    table gives no label;
  - harness: `_harness`, from `_by_session`;
  - since: `_since`, from `_by_time`;
  - subagents left out: `_agents`, from `rows_by_agent`;
  - kinds left out: `_kinds`, the session table's sessions of those kinds joined over
    `_by_session`.
  The sets are common table expressions inside the statement, since the reader refuses
  temporary tables. Every join from a session to its rows is a `CROSS JOIN` with
  `INDEXED BY`, and every set is `MATERIALIZED`, as the checker's L17 note asks.
- The sessions the table doesn't know, and those it holds without a label, come from
  stepping: from one harness to the next (`_harnesses`), then from one session to the next
  inside it (`_steps`), each step a `min()` over `_by_session`. Those the table labels
  are taken away (`_no_label`). The stepping runs only with a project filter, and only
  inside the one harness when that filter is set too.
- Ranking (`_ranked`): one statement on the full-text table takes the matches inside the
  sets by score alone (`+rowid IN (...)`, so the match drives), up to
  `max(TAKE=200, 2 × limit)`. Only those rows are read by id (`_read`), each with its
  session's label and kind. A last look (`_Sets.admits`) checks every filter again by
  the same project rule. They are then ordered exactly as today: score, newer, rows
  before tails, lower id, no time last. The take doubles while the last row taken scores
  the same as the last hit kept, or while the last look leaves fewer than the limit, and
  stops when none is left. Snippets are read afterwards, for the kept hits only, one
  `rowid = ?` match each, with the same text as today's statement gives.
- Project rule: `Hit.project` is `coalesce(session table label, row label)`, with or
  without a filter.
- Today's statement (`_hits`, unchanged in its SQL) still runs when the index lacks
  `rows_by_agent` (`sets_usable`) or the session table. There the project is the row's
  own label, as today.
- The search opens with `open_read(read_only=True)`. All its statements run in one
  read transaction (`BEGIN` after the state store is attached, `ROLLBACK` at the end).
- `_Filters` and `_count` are unchanged, so `weigh` and the connector are untouched.

Tests (new, in `tests/test_search.py`). They use `made_index`, an index written row by row
with its session table: three projects, one of them a session the table doesn't know;
three harnesses; ties; a row per session without a time; subagent rows; tails; and
scratch, fork and child sessions.
- `test_the_sets_give_todays_hits_in_todays_order`: 26 filter sets (none, each filter
  alone, every pair that doesn't repeat a key) × messages and tool results. Each one
  checks 5 queries × 4 limits and holds hits (whole `Hit`s, snippets included), order
  and `widened` equal to today's statement.
- `test_ties_at_the_edge_of_the_rows_taken_keep_todays_order` (TAKE set to 1, so that
  ties cross the edge of the rows taken).
- `test_the_last_look_takes_more_when_it_drops_a_row`.
- `test_a_relabelled_session_is_found_whole_under_its_new_project`.
- `test_a_session_the_table_gives_no_label_is_found_by_its_rows_own_label[unknown]` and
  `[no label]`.
- `test_an_index_without_the_agent_index_runs_todays_statement`.
- `test_an_index_of_an_older_schema_is_searched[1]`, `[2]`, `[3]`.
- `test_the_ranking_reads_no_row_of_the_big_table`, 4 filter sets × rows/tails. It reads
  `EXPLAIN QUERY PLAN` on an empty index that carries a large index's planner statistics
  (1.44M rows, 957k tails), beside a session table without statistics as memory keeps
  it. It fails on any `SCAN` of the table. I checked that it catches the trap: with a
  plain `JOIN` in place of `CROSS JOIN`, 4 of its 8 cases fail
  (`SCAN r USING COVERING INDEX rows_by_session`). On the same tiny index without those
  statistics the planner doesn't flip, so a test without them would prove nothing.

Runs: `test_search.py` 168 passed (24 s). Then `test_search`, `test_cli`, `test_weigh`,
`test_connector` and `test_typed` together: 449 passed (40 s). `moxi-dev check --only
names packages/memory`: exit 0. Ruff on the touched files: passed.

For S2: the count had to come from the same `_Sets` (`ranks` in `search()`), not from
`_count`.

## S2: the row count from the same sets, only on request

Commit 280a84fac `memory: a search counts its rows from the same sets, and only when
asked`. Files: `search.py`, `cli.py`, `tests/test_search.py`, `tests/test_cli.py`.

What it built (section 3, point 5):
- `_Sets.counting()`: `count(*)` over the first set the row must be in, or over the table
  itself (a covering index scan) when there is none. Rows must also be in each other
  set, and in none of the sets left out. `_counted` uses it where the search has sets,
  else today's `_count`.
- `search(..., counted=True)`: `counted=False` skips the count, and `Result.rows` is then
  None (`rows: int | None`).
- `cli.py` `_search`: the plain text asks with `counted=False`. Only when nothing matched
  does it search again with `counted=True`, for `no match in N rows`. `--json` always
  counts. The change sits in `_search` alone, kept small because of the open
  reindex-says-what-goes build.

Tests:
- `test_the_sets_give_todays_hits_in_todays_order` now holds `rows` equal to today's
  count too, in every case.
- `test_a_relabelled_session_is_found_whole_under_its_new_project`: count (11) and page
  size under the new label, and the old label's count less by the same 11.
- `test_a_search_not_asked_to_count_gives_the_same_hits_and_no_count`.
- `test_an_index_of_an_older_schema_is_searched`: `counted=False` gives None on the old
  statement too.
- `test_the_count_reads_no_row_of_the_big_table`: 5 filter sets × rows/tails, with
  covering index scans only.
- `test_cli.py::test_the_plain_text_counts_the_rows_only_on_a_miss`: a hit asks
  `[False]`, a miss asks `[False, True]`, `--json` asks `[True]`.
- Changed: `test_a_search_that_opened_the_old_generation_reads_it_to_the_end` now hooks
  its rebuild on `_counted`, which every search calls, in place of `_count`, which the
  new way doesn't call.

Runs: `test_search` + `test_cli`: 239 passed (22 s). Ruff passed. The names check for
S2's files ran with S3's (exit 0, below).

For S3: the count is the last step, so a partial result's `rows` is None naturally.

## S3: the time limit and the stop

Commit ebdf95503 `memory: a search can be limited in time and stopped`. Files:
`search.py`, `api.py`, `module.py`, `README.md`, `CHANGELOG.md`, `tests/test_search.py`,
`tests/test_contract.py`.

What it built (section 3, point 6; section 10):
- `search(..., timeout_s=None, should_stop=None)`, with `_Clock` holding the deadline
  (`time.monotonic()`) and a sticky `stopped` flag.
  - `look()` before every statement: the connection is wrapped (`_Watched`), so the
    state store's and roots' reads look too. With a deadline it also sets SQLite's busy
    wait to what is left.
  - SQLite's progress handler (`state.PROGRESS_STEPS` steps, as `find_typed`) interrupts
    a statement once stopped or out of time. The handler is taken off before the
    `ROLLBACK`.
  - `open_read` gets `deadline=`, so each lock wait lasts at most what is left.
- Order of reading: tokens, the running rebuild and the old sessions' scope before the
  opening; then filling and unread; then the passes (every word over rows, then tails;
  any word over rows, then tails), each recorded only once ranked and read; the count
  last.
- `_TimeUp` produces `Result(partial=True)`. Each field matches the design's table:
  - `hits` holds the finished passes; `widened` is False unless such a pass added one;
  - `rows` is None;
  - `generation` is None before the opening;
  - `filling` is None and `unread` is `()` before they are read;
  - `tokens`, `rebuilding` and `old_sessions` are always set.
- The three error boundaries of L17 look at the stop and the deadline first. They are
  `open_read`'s `IndexUnreadable`, the `attach_state`/`_has_sessions` `DatabaseError`
  (else `StateUnreadable`), and the query `DatabaseError`. So an interrupt never surfaces
  as `IndexUnreadable` or `StateUnreadable`.
- `SearchStopped(Exception)`, which is no `IndexUnreadable`. A stop wins over the time
  up. A stop during the opening is seen when it ends (the reader is closed again).
- Interface 6: `module.INTERFACES = {2, 3, 4, 5, 6}`, and `api` exports `SearchStopped`.
  The api docstring, README (Library, `--project`) and CHANGELOG (one bullet at the top
  of Unreleased) say what changed. Interfaces 2 to 5 are kept.

Tests (new, in `test_search.py`, with `Up`, which runs the clock out at a named step and
has no real-time waits):
- `test_a_search_without_a_time_limit_is_never_partial`
- `test_time_up_before_the_opening_answers_with_the_facts_alone` (every field)
- `test_time_up_at_the_opening_is_not_an_unreadable_index`
- `test_time_up_between_two_passes_keeps_the_finished_ones` (every field)
- `test_time_up_in_the_any_word_pass_keeps_every_word_hits`
- `test_time_up_in_the_count_keeps_every_hit` (every field)
- `test_time_up_before_the_facts_leaves_them_unread`
- `test_time_up_inside_a_statement_interrupts_it_and_is_no_unreadable_index` (real
  progress-handler interrupt)
- `test_time_up_at_the_session_table_is_no_unreadable_state` (and `StateUnreadable` with
  time left)
- `test_an_unreadable_index_with_time_left_is_still_unreadable`
- `test_a_stop_raises_and_gives_no_answer`
- `test_a_stop_wins_over_the_time_up`
- `test_a_stop_inside_a_statement_or_at_an_error_is_a_stop`
- `test_a_stop_during_the_opening_is_seen_when_it_ends`
- `test_contract.py::test_interface_6_holds_a_search_bounded_in_time_and_stopped`, and
  `test_interface_4_holds_prompt_weighing`'s pinned set updated to `{2, …, 6}`.

Runs:
- `test_search` + `test_cli` + `test_weigh` + `test_connector`: 396 passed (31 s).
- The time and stop tests, with the rebuild test of S2: 5 repeats under `-n 2`, 15
  passed each time (1.7 to 16 s).
- `packages/memory` whole: 2338 passed, 6 skipped in 441 s.
- `moxi-dev check --only names packages/memory`: exit 0.
- `moxi-dev check --only lint packages/memory`: import contracts 5 kept, 0 broken;
  deptry clean; exit 0.
- `moxi-dev check --static`: names, refs, ruff, release, pronouns, machine, times, reads
  and starts pass; exit 0 (410 s). It ran at 280a84fac with S3 in the tree, which is the
  same content as ebdf95503.

## Section 11 for B1, case by case

| Case | Test |
|---|---|
| new way equal to today's, each filter alone and in pairs, messages and tool results | `test_the_sets_give_todays_hits_in_todays_order` (52 cases) |
| ties at the edge of the rows taken | `test_ties_at_the_edge_of_the_rows_taken_keep_todays_order` |
| relabelled session: whole under the new label, same hits, count, page size, not under the old | `test_a_relabelled_session_is_found_whole_under_its_new_project` |
| a session the table doesn't know; one it holds without a label | `test_a_session_the_table_gives_no_label_is_found_by_its_rows_own_label[unknown]`, `[no label]` |
| index schemas 1 to 3 | `test_an_index_of_an_older_schema_is_searched[1-3]`; also `test_an_index_without_the_agent_index_runs_todays_statement` |
| a missing session table | `test_with_no_session_table_nothing_is_left_out` (existing; runs today's statement) |
| time up before the opening, between two passes, in the count, every field | `test_time_up_before_the_opening_…`, `test_time_up_between_two_passes_…`, `test_time_up_in_the_count_…` |
| the stop, also with the time up | `test_a_stop_raises_and_gives_no_answer`, `test_a_stop_wins_over_the_time_up` |
| an unreadable index still `IndexUnreadable` | `test_an_unreadable_index_with_time_left_is_still_unreadable`; existing `test_a_missing_index_raises_and_an_unreadable_one_too` |
| the plan (lead's note) | `test_the_ranking_reads_no_row_of_the_big_table`, `test_the_count_reads_no_row_of_the_big_table` |
| on the real index, read only: rare word, common word, three words, rare project, under 3 s | owed to the build checker (below) |

## Decisions the design left open

1. **A ninth file, `tests/test_contract.py`.** Section 12 names 8 files. That test pins
   `INTERFACES == {2, 3, 4, 5}`, and the repo's lines say to update every test that
   pins a set the code keeps. Weight minor; forecloses nothing.
2. **The CLI's count on a miss is a second search with `counted=True`.** I chose that
   over a separate count call, so `cli.py` changes in one place. A miss costs one more
   ranking, which is quick when nothing matches. Weight minor; forecloses nothing.
3. **The ranking filters by `+rowid IN (set)`**, so the full-text match drives and no
   per-id match lookups are planned. Snippets are read only for the hits kept, one
   `rowid = ?` match each. Weight minor; the hits, snippets included, are held equal.
4. **One `_no_label` set**: the stepped sessions less those the table labels. It covers
   unknown and unlabelled sessions in one set, where the design describes two sources.
   Same rows. Weight minor.
5. **`MATERIALIZED` is written only on SQLite 3.35 and later**, because older builds
   refuse the word; those run the same statement without it. Weight minor; Windows and
   macOS Pythons ship newer SQLite.
6. **The plan test uses written planner statistics.** The trap shows only with a large
   index's statistics beside an unanalysed session table, so the test writes those into
   an empty index. Weight minor.
7. **`IndexMissing` during the opening stays `IndexMissing`, also once the time is up.**
   The design turns errors after the time is up into time up. A missing index is no
   read error, and the CLI's words for it differ. Weight minor; the lead may decide
   otherwise.
8. **`should_stop` is called inside statements**, every `PROGRESS_STEPS` (1000) SQLite
   steps, once per step check while unstopped, so it must be cheap. The docstring says
   it is "looked at before each statement and inside one". Weight minor.
9. **No CLI flag for a time limit or a stop.** The design names none, and the plain CLI
   never returns partial results. Weight none.

No switch was added. There is no deploy step: no index is added, the stored form doesn't
change, and nobody's index is rebuilt.

## The cloud session

- **The notes copy**: `/home/user/moxi-notes`, beside the checkout, 835M, 39,675 files.
  How long its clone took can't be told (it was cloned before this session began).
  - Read: `notes/designs/memory-page/cloud-prompt-b1.md`, `brief-b1-build-1.md`,
    `base-b1-1.md`, `note-b1.md`, `lead-notes.md`, `slices-b1.txt`, `design.md` (sections
    1 to 3 and 10 to 12), `design-records.md`.
  - Named but not there, all paths on the lead's computer, and I could go on without
    each:
    - the commission's worktree and scratch folders (replaced as the cloud prompt says);
    - the prototype folder `~/notes/home/moxi/memory/prototypes/a-search/`, named in the
      design's opening (not needed for B1);
    - the measuring scripts in `/home/jpluto/.cache/moxi/rounds/step-scratch/...`, named
      in `design-records.md` (not needed);
    - `b1-build.md`, the report the brief names (written here instead).
  - `recheck-v2.md` is in the copy; I relied on the note's word-for-word quotes of it.
- **What this session could not do that a builder on the lead's computer does**:
  - the rounds commands (`moxi rounds claim`, `next`, `check`, `merge-target`, `finish`,
    `switch`);
  - the Windows and macOS runs on mini-2 and mac-1;
  - the commit step's `moxi repo rules` and its Commit-Check trailer (commits here carry
    no trailers and end in `[skip ci]`);
  - the module-shaping and commit skills. I followed CONTRIBUTING.md instead: the
    keyword-only bool, the `_s` unit on `timeout_s`, the `## Unreleased` bullet at the
    top, and no version change;
  - the real index for timing.
- **Installed or worked around**, about 1 min in all:
  - `native-tls` in `/etc/uv/uv.toml`, the `checker` user, uv and the CA bundle copied,
    and `tini` installed (6 s);
  - `uv sync --all-packages` (7 s), though each `uv run --locked` resynced 29 packages in
    under 1 s;
  - finding that the plan trap needs a large index's statistics beside an unanalysed
    session table (about 8 min of probing).
  - Memory has no browser tests, so no Chromium link was needed.
- **Times (UTC)**: first command 13:20:40; last push (this report) at about 14:10. Of
  about 50 min of wall time, about 29 min went to test and check runs: baseline 6.3 min,
  whole suite 7.3 min, `--static` 6.8 min, names checks 2 × 2.5 min, the rest short runs.
- **Tokens**, taken at 14:08:29 UTC from
  `/root/.claude/projects/-home-user/0663126a-91be-58ce-89fe-173702118bfc.jsonl`, each
  message id counted once:
  - input 197;
  - cache read 15,331,891;
  - cache creation 198,374;
  - output 85,674;
  - 104 requests.

## Hand-in

state: done
left: none
owed:
- Windows (mini-2), from the repo root: `uv run --locked python -m pytest packages/memory -n 2 -q`
- macOS (mac-1), from the repo root: `uv run --locked python -m pytest packages/memory -n 2 -q`
- the build checker, read only, on the real index, each timed (goal under 3 s on a loaded machine): `moxi memory search <rare word>`, `moxi memory search the`, `moxi memory search <three words>`, `moxi memory search <word> --project <rare project>`, and each again with `--results` and with `--json` (which counts the rows)
- the cloud check of the tip: `moxi rounds check moxi/memory-page B1 --wait`

All three slices are built and pushed on `claude/cloud-build-mpg-b1`: S1 da3cd0122, S2
280a84fac and S3 ebdf95503, above the early-notes commit ce5f5bc8c and below this
report's commit. Nothing is left uncommitted. The finish is the lead's to queue.
