effort: high

# The page server asks memory's typed-prompt search

Start commit: 662333420c1005c6138b2b6857a04fcc8fba3b01 (`git log -1`: "Merge branch
'typed-prompts'", 2026-12-26). Branch: claude/cloud-spf-b2-find-typed.

Nothing of this was there at the start commit: memory's entry point and `find_typed`
existed; sessions asked nothing and had no `typed` key, group or route key. All of it is
built here. No point of the design was left as the code had it.

## What was built, file by file (all in packages/sessions)

- `src/moxi_sessions/typedfind.py` (new): the asking. `GROUP` (`moxi.sessions.typed`),
  `Asker` (the rule), `Found` (what a request gets: `matches`, `is_late`,
  `finds_typed`), `NOTHING`, `Line` (`at`, `text`), `typed_line` (the line), `shared()`
  and `reset(**times)`. No knowledge of the page; a test hands it a stand-in entry
  through `moxi.modules.extensions` and shorter times (and a clock).
- `src/moxi_sessions/lists.py`: `typed=None` keyword on `list_sessions`, `more_sessions`,
  `list_work_dirs`, `list_projects`; `_Filters.typed`; `_sift` (the pool plus the keys
  that passed `find` by a prompt alone; `_pool` wraps it); `_split_typed`; `_typed` and
  the row's `typed`; group key `TYPED`; `_counted` also returns the prompt-only keys.
  Docstrings: the module's "Prompt matches", the groups, and each changed function.
- `src/moxi_sessions/pagehandlers.py`: `_ask_typed`; `listing`, `more`, `work_dirs` ask
  with `typed=1` and add `finds_typed`/`typed_late`; the module text gains "The prompts a
  person typed".
- `src/moxi_sessions/page.py`: `TYPED` (the row's `{at, text}`, `text` marked `redact`,
  `at` no mark), `TYPED_ASKED` (`"1"`), `LIST_ROW` = the row plus `typed` (`/api/session`
  keeps `_ROW` without it), `finds_typed`/`typed_late` in `LIST`, `typed_late` in `MORE`
  and `WORK_DIRS`, the query key `typed` (enum `1`) in `_FILTERS` (so in all three
  routes' queries); the module text on the filters, the row, `/api/list`, `/api/more`,
  `/api/folders` and the marks. `SHAPE` stays 1; no route goes to the gateway.
- `README.md`: the list section says what `typed=1` gives, that memory answers it when
  installed, and that the page doesn't draw it yet; "Find over typed prompts" is out of
  "Left out".
- `CHANGELOG.md`: one bullet under Unreleased.
- Tests: `tests/test_typedfind.py` (new), `tests/test_lists.py`, `tests/test_page_list.py`.

Source files the design didn't name: none beyond the new module. `formats.py` was not
touched: the group's constant lives in the new module as `typedfind.GROUP` (minor
choice, below).

## The seven points: function and test

1. One ask per text on a daemon thread, `timeout_s` 10, joined by the same text, other
   texts side by side: `Asker._join_or_start`, `Asker._run`, `Asker._call`
   (`ASK_TIMEOUT_S`). Tests: `test_an_answer_in_time_is_the_requests_and_the_entry_gets_ten_seconds`,
   `test_two_requests_for_one_text_side_by_side_share_one_ask`,
   `test_two_texts_side_by_side_each_get_their_own_answer`;
   route: `test_typed_1_adds_a_group_of_the_sessions_found_by_a_prompt_alone` (text
   stripped, case kept), `test_the_list_without_find_asks_the_empty_text_and_more_and_work_dirs_ask_nothing`.
2. A request waits 0.5 s at most from its own start, entry load included; one ask per
   request: `Asker.find` (`wait_s - (clock() - started)`; the load runs on the ask's
   thread, `Asker._load`), `pagehandlers.listing/more/work_dirs` take `started` at entry.
   Tests: `test_an_answer_that_lands_after_the_wait_is_there_at_the_next_read`,
   `test_the_work_dirs_count_prompt_matches_in_from_one_ask_for_both_passes`.
3. Kept when it lands, newest eight: `Asker._run` (`_kept`, `KEPT_TEXTS`). Tests:
   `test_an_answer_that_lands_after_the_wait_is_there_at_the_next_read`,
   `test_a_memory_slow_every_time_has_its_answer_at_the_next_read`,
   `test_the_ninth_text_drops_the_oldest_kept_one`;
   route: `test_a_late_answer_says_so_and_is_there_at_the_next_read`.
4. In-time answer, else kept, else late: `Asker.find`. Tests:
   `test_a_kept_answer_serves_while_a_new_ask_for_its_text_is_late`,
   `test_timeout_error_is_late_and_keeps_the_answers_and_what_finds_typed_says`.
5. None / error / won't load drop every kept answer, no matches, not late, logged once;
   `TimeoutError` late and changes nothing: `Asker._run`, `Asker._call`, `Asker._load`,
   `Asker._log_error`. Tests: `test_none_drops_every_kept_answer_and_says_prompts_cant_be_searched`,
   `test_an_error_is_as_none_and_is_logged_once_for_two_asks`,
   `test_an_entry_that_wont_load_is_an_error`, `test_the_first_entry_that_loads_is_asked`,
   `test_timeout_error_is_late_and_keeps_the_answers_and_what_finds_typed_says`.
6. `finds_typed` = the ask that returned last; late changes nothing; false at first:
   `Asker._run` (`_finds`), `Found.finds_typed`. Tests:
   `test_finds_typed_follows_the_ask_that_returned_last_whatever_its_text`,
   `test_with_no_entry_nothing_is_asked_and_nothing_is_late`,
   `test_no_entry_answers_the_empty_group_and_finds_typed_false`.
7. At most four out; a fifth text starts none and is late; past 10 s logged once by name,
   looked at by the next request and when the ask returns: `Asker._join_or_start`
   (`ASKS_MAX`, the "full" line), `Asker._look_past`. Tests:
   `test_an_entry_that_never_returns_costs_four_asks_and_two_log_lines`,
   `test_an_entry_that_never_returns_leaves_find_by_name_going`.

Logging (no words, no prompt, type only): `Asker._log_error`, `_log_once`; test
`test_no_log_record_holds_the_words_or_a_prompt`.

## Tests added, and what each proves

`tests/test_typedfind.py` (23): the seven points above; the line —
`test_the_line_of_a_word_at_the_start_in_the_middle_and_at_the_end`,
`test_runs_of_blanks_and_line_breaks_read_as_one_space`,
`test_of_several_words_the_earliest_place_counts`,
`test_a_word_is_placed_in_any_case_with_accents_and_folds_that_change_length` (`É`, `ß`
both ways, an unplaceable word gives the start),
`test_text_that_looks_like_markup_goes_through_unchanged`,
`test_a_prompt_of_a_megabyte_keeps_no_more_than_its_line`,
`test_an_item_of_an_answer_that_isnt_a_session_and_a_prompt_is_passed_over`.

`tests/test_lists.py` (5): both groups and the counts (`total` = sum, harness counts,
a session matched by folder and prompt stays in `found` with its line, a key no root
holds passed over); "not asked" vs "asked, nothing found" (and no `find`: today's groups,
rows carry `typed`); every filter (harness, since, until, folder, project) and the
folders' and projects' counts; paging `typed` past 30 rows through `more_sessions`;
`typed` refused without `find`, and as an unknown group without matches.

`tests/test_page_list.py` (12 new): `test_without_typed_each_route_answers_as_before_and_asks_nothing`
(six reads over the three routes, compared as whole values, `now` aside, with and without
a stand-in entry, no new key, no call); both groups with lines; the empty text and no
ask for `/api/more`/`/api/folders` without `find`; no entry; paging `typed` through
`/api/more`; the filters and counts; `/api/folders` one ask for both passes and the
projects' counts; late then kept; an entry that never returns (find by name goes on,
four calls); refusals (`group=typed` without `find`, `typed=2` a 400 on all three, a
short `find` asks nothing); `moxi_sessions.api` asks nothing and answers as before; the
marks of `typed.text`/`typed.at` and the bool keys.

Tests whose claim changed (none taken out, loosened or skipped):
- `test_page_list.py::test_the_list_routes_are_reads_and_none_is_the_gateways`: the query
  sets of `/api/list`, `/api/more`, `/api/folders` now include `typed` (enum `1`, not
  required); `/api/session`'s is unchanged.
- `test_page_list.py::test_what_a_person_or_a_model_wrote_is_redact_and_every_work_dir_and_path_is_path`:
  the redact set gains `typed.text` in the three list-row places (not `/api/session`).
- `test_page_list.py` fixture `fresh_catalog` also calls `typedfind.reset()`.

## Runs (Linux sandbox, Python 3.12, as an ordinary user, umask 022)

- New and changed files: `test_typedfind.py test_page_list.py test_lists.py`: 128 passed
  (3.7 s); with `test_page.py test_page_projects.py test_api.py`: 266 passed (3.5 s).
- Whole package without its 26 browser files, 88 files in four parts, `-n 4`:
  898 passed, 11 skipped (30.6 s); 610 passed (7.9 s); 1081 passed, 2 skipped (17.1 s);
  596 passed (16.5 s). Total 3185 passed, 13 skipped, 0 failed. Browser files not run
  (no web file changes).
- Five runs under `-n 2` of `test_typedfind.py test_page_list.py` (they wait on threads):
  69 passed each time (2.5, 2.6, 2.7, 2.8, 2.6 s).
- `moxi-dev check --static`: exit 0 after renaming two of my test names the names step
  refused (MX3, "folders"). `moxi-dev check --only lint`: exit 1 only for the known
  `_wmi` DEP001 in packages/moxi-dev/tests/test_kit.py; sessions' lint passes.

## Choices

- (minor) The group's constant is `typedfind.GROUP`, not a new one in `formats.py`:
  that keeps `formats.__all__` and its tests as they are. Forecloses nothing.
- (minor) The line places a word even where case folding changes length, by mapping each
  folded character back to the prompt's own (so `STRASSE` is placed in `Straße`); the
  prompt's start is taken only where no word is found. About 160 characters: 160 of the
  normalised prompt, 50 before the word, shifted left near the end, `…` at a cut end.
- (minor) The empty text with no entry: nothing is asked; with `typed=1` the reply still
  carries `finds_typed` false, `typed_late` false and, with `find`, an empty `typed`
  group, so the shape doesn't depend on memory being installed.
- (minor) An entry that won't load is tried again at the next ask (logged once per
  name and kind); a loaded entry is kept for the asker's life. The entry list is read
  once per asker.
- (minor) A malformed answer (not a mapping) is an error; a malformed item is passed over.
- (minor) The two kinds of log line for an entry that never returns are the ask past
  10 s and the four-asks-out line, each once per entry name, at warning.
- (minor) `/api/more` with `typed=1` refuses `group=typed` without `find` with "found and
  typed are the groups of a list with `find`"; without `typed=1`, `group=typed` keeps
  today's "group is …" refusal.
- (minor) "Compared as whole values with what the handler gave before": the test compares
  each read with a stand-in entry installed to the same read with no entry, and checks no
  new key appears; it doesn't load the start commit's code.
- (minor) If a thread can't start, the ask is dropped and the request is late (logged
  once).

## Owed

- The changed test files on Windows and macOS: `tests/test_typedfind.py`,
  `tests/test_lists.py`, `tests/test_page_list.py` (open). Nothing in them depends on
  Linux.

## For the lead

No deploy step: no config, setting or store migration. memory is unchanged; the page
doesn't draw the group yet. The scan's result is in the final message of the session.
