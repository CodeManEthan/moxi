effort: high

# Own sessions show their kept line (packages/memory)

Start commit: `1afbf46ad78a2779ab75ac8dcc86e404dcb077c9` ("Merge branch 'memory-list'", on
origin/ci/queue-1afbf46ad78a-950). Branch: `claude/cloud-osl-b4-own-sessions`.

No point was left as the code had it: nothing in the start commit conflicted with the text.
Already there at the start: `listing.lines` took a `descriptions` mapping and put each line
at the end of its row (with its test `test_a_description_ends_its_own_sessions_line`), and
sessions had `save_description` and `descriptions` at interface 22. Everything else below
is new.

## What was built, file by file

- `src/moxi_memory/listing.py`: `read_descriptions(keys, *, timeout_s)`, the one reader
  all three callers use. It asks `moxi.modules.load("sessions", interface=22)`; an older
  sessions (no API at 22), any exception, an answer that isn't a mapping, no pairs and no
  time give `{}`, and with no pairs or no time nothing is asked. New constants
  `SESSIONS_INTERFACE = 22`, `DESCRIPTIONS_WAIT_S = 0.25` (the command's wait) and
  `READ_HOLD_S = 30.0`; the module text and `lines`' docstring say what a row holds.
  **How one read at a time is held:** a module lock, `_READING`, is taken (non-blocking)
  before a read and released by the read's own daemon thread when that thread ends. The
  thread calls sessions' `descriptions` with `timeout_s=READ_HOLD_S`, so the call (and
  so the thread) returns only when sessions' reader thread has ended, or after 30 s. The
  caller waits only its own `timeout_s` on an event. A second ask while the lock is held
  answers `{}` at once and starts nothing; one after the thread ended reads again.
- `src/moxi_memory/listener.py`: `START_LIST`, `START_READ` ("shows part of one."),
  `START_READ_ALONE` ("shows part of a past session."), `START_LINE` with the list
  sentence between search and read, `LIST_COMMAND`, `DESCRIPTIONS_WAIT = 0.25`, heading
  `your last sessions (<name>):`. `start_line` takes `listed`: the list sentence stands
  only when neither `moxi memory list` nor `moxi sessions read` is refused. `lists`: a
  named session gets its own five with their lines and no project list; a session with
  no name (comms answering none, or not installed) gets the project's five, unchanged;
  a late name (or no time to ask) reads the row's name (cap `QUERY_WAIT`) and, with none
  there, shows no list; an agent with an empty own list gets no list. The lines are the
  last step (cap `DESCRIPTIONS_WAIT`, cut to the time left). Module text and docstrings.
- `src/moxi_memory/cli.py`: `list` reads the lines of the rows it shows
  (`DESCRIPTIONS_WAIT_S`), for the caller, `--agent` and `--project`; `--json` sessions
  gain `description` (the line or null). Module text and the verb's description.
- `src/moxi_memory/connector/recent.py`: `yours:` rows gain `, <line>`. The lines are
  waited `DESCRIPTIONS_WAIT_S = 0.2` at most and never past `DESCRIPTIONS_END_S = 1.4`
  from the call's first line. Every row passes the redaction with its line in it; an own
  row with a line that comes back unscanned is redacted again without the line, and shown
  so when that passes, or else dropped and counted as before. Four rows at most, as
  before. Module text.
- `src/moxi_memory/listeners.py`, `src/moxi_memory/module.py`: module texts (what `lists`
  answers).
- `README.md`: the overview point, the start text (one list, the planner example, who
  gets the project's list, the late name, the refusals, "the three commands the start
  line names"), `moxi memory list` (example row with a line, where a line comes from in
  one sentence, `--json` `description`), "Recent sessions", and Dependencies (sessions
  keeps the line, interface 22).
- `pyproject.toml`: the dependency comment says memory uses interface 22's
  `descriptions`, which no released sessions carries yet, that an older sessions shows no
  line, and that the release that ships it raises the floor. No floor or version changed.
- `CHANGELOG.md`: one entry at the top of Unreleased.
- No `.refs-allow` change: the refs check passed.

No source file outside the list given was needed beyond `listeners.py` and `module.py`,
which the text named for their module texts.

## Tests

### Added (all red at the start commit, checked by running them against its sources)

`tests/test_listener.py`
- `test_a_named_agent_reads_its_start_line_and_its_last_sessions_with_their_lines`: a
  session named planner with three own sessions, two with a line saved through sessions'
  real `save_description`, reads exactly the example text (whole ids, UTC 12-hour clock),
  and no project list.
- `test_a_session_with_no_name_reads_the_start_line_and_its_projects_list`.
- `test_a_named_session_with_no_earlier_one_reads_the_start_line_alone`.
- `test_a_late_name_counts_the_one_the_row_holds`: comms answers late, the row holds
  planner from an earlier start: the own list comes; the row keeps label and name, and
  the late answer doesn't replace it.
- `test_each_refusal_takes_its_own_sentences_and_the_lists_go_with_read` [list, read,
  search, search-and-list, search-and-read]: the start line and the lists for each, and
  the row and identity written in every case. (`read` and `search-and-read` hold
  behaviour kept from the start commit, so those two cases pass there too.)
- `test_lines_that_come_late_leave_the_list_without_them` and its `timed` twin
  `..._in_time`: sessions answering after 1 s: the own list without lines, inside
  `DEADLINE`, one read asked.

`tests/test_listing.py`
- `test_lines_that_are_late_fail_or_are_none_give_nothing_within_the_wait` [slow, raises,
  nothing, not-a-mapping]: `{}` within the wait plus 0.5 s.
- `test_an_older_sessions_gives_no_lines`: sessions announcing interfaces 2 to 21 gives
  `{}` and rows without lines; with interface 22 back, the saved line is read.
- `test_no_pairs_or_no_time_asks_nothing`.
- `test_a_second_ask_while_the_first_read_runs_starts_none_and_one_after_it_does`.
- `test_the_command_ends_each_row_with_its_line_for_the_caller_an_agent_and_a_project`:
  the text and `--json`, without and then with a line saved through sessions.
- `test_the_command_lists_without_lines_that_come_late`: `description` null, the command
  waiting 0.25 s for the lines and not much more.

`tests/test_recent_sessions.py`
- `test_own_rows_end_with_their_kept_line_and_the_projects_rows_stay` (real store; a
  project row with a saved line still shows none).
- `test_a_kept_line_passes_the_chat_redaction_within_its_row`.
- `test_a_row_whose_line_comes_back_unscanned_is_shown_without_it_or_dropped`.
- `test_the_lines_are_never_waited_for_past_their_end`: after a 1.3 s start the lines'
  wait ends by 1.4 s from the call's first line.
- `test_the_section_with_every_step_slow_stays_inside_startups_wait` and its `timed` twin:
  projects lookup, project query and lines all past their caps: under 1.5 s, own rows
  without lines.

### Changed because their claim changed (none deleted, skipped or loosened)

`tests/test_listener.py`
- Text constants `LINE_WITH_LABEL`, `LINE_WITHOUT_LABEL`, `LINE_READ_ONLY` take the new
  start line; the heading in
  `test_the_same_qualified_identity_matches_from_another_project_and_no_other_does`.
- `test_with_comms_both_lists_show_five_each_and_the_second_leaves_out_the_first` →
  `test_a_named_session_gets_its_own_five_and_a_nameless_one_its_projects_five` (five own
  for a named session; five of the project for a session comms names none).
- `test_the_second_list_skips_what_the_first_shows` → `test_a_named_session_gets_no_project_list`.
- `test_an_empty_list_is_left_out_with_its_heading` →
  `test_an_agent_with_no_session_of_its_own_gets_no_list_at_all` (and the project list for
  a nameless session).
- `test_a_late_identity_keeps_the_project_list_and_is_written_when_it_comes` (+ `_in_time`)
  → `test_a_late_identity_and_none_in_the_row_show_no_list_and_it_is_written_when_it_comes`
  and `test_a_late_identity_and_none_in_the_row_show_no_list_in_time`: no list now; the
  late write is still proved.
- `test_a_claim_socket_that_never_answers_costs_only_the_agent_list` (+ `_in_time`) →
  `..._costs_the_lists` (+ `_in_time`).
- `test_a_query_past_its_bound_is_interrupted_and_leaves_its_list_out` (+ `_in_time`):
  name kept; no project list takes the cut list's place.
- `_every_step_at_its_cap` (both tests, names kept): the row's name read never ends too.
- `test_no_answer_opens_the_index`: also runs a named session's list with a saved line, so
  the lines step is covered by it.

`tests/test_listing.py`
- `test_the_commands_json`: each session holds `description` (null here).
- `test_it_opens_the_session_table_and_no_transcript_and_no_index`: also reads a saved
  line through `read_descriptions` under the same audit hook, so the new step is held to
  opening no transcript and no index.

Module docstrings of the three test files name the new parts.

## Runs

All in `packages/memory`, as an ordinary user, `UV_PYTHON=3.12`, umask 022.

- Whole suite, in groups of four files, `-n 4`: **1435 passed, 4 skipped, 0 failed**,
  about 67 s wall in all (11 groups: 215, 50, 240, 120, 144, 100, 140, 71, 156, 71 + 4
  skipped, 128). The 4 skips are `tests/test_snapshot_sandbox_run.py`: bubblewrap (bwrap)
  is not on this sandbox's PATH.
- The timed tests ran here (Linux) inside those runs and passed.
- Five-times runs, `-n 2`, of every test that waits on time or a thread (new and changed:
  20 tests): 20 passed each time (9.58 s, 9.50 s, 9.42 s, 9.40 s, 9.42 s).
- `uv run --locked moxi-dev check --static` from the root: exit 0 (tags, refs, names,
  ruff, release, pronouns, machine, times, reads, starts pass).
- `uv run --locked moxi-dev check --only lint`: memory passes every lint step; the step
  exits 1 for `packages/moxi-dev/tests/test_kit.py:960 DEP001 '_wmi'`, the known finding
  of this sandbox, not in a file of this work.

Not run here, as the text says: the changed test files on Windows and macOS, the `timed`
tests there, and a start in a real harness.

## Choices

1. **How one read at a time is held** (major in weight, forecloses nothing): memory's own
   daemon thread per read, holding a lock for its life, and sessions given 30 s
   (`READ_HOLD_S`) so that thread lives exactly as long as sessions' reader. sessions'
   API doesn't expose its reader thread, and its call returns at its `timeout_s` with the
   reader still running, so a lock around a call with the caller's own time would open
   while a late read still ran. Limits: a sessions read stuck in one step for more than
   30 s lets the next ask start a second read; and since the read isn't told to stop
   early, a late read in a short process (the command) runs to its end, which sessions'
   exit hook waits for up to its `EXIT_WAIT_S` (0.5 s) after the output is printed. The
   timed whole-process test of the command stays inside its 1 s.
2. A name that came too late and a step 2 with no time left are both "not known": the
   row's name counts, else no list (minor).
3. Search and list refused, read allowed: the start line is the read sentence alone
   ("part of a past session") and the lists still show, since only a refused read takes
   them away today (minor).
4. The read of the row's name for a late name has no constant of its own: it is a query
   and takes `QUERY_WAIT` (minor). The named path's caps add up to `DEADLINE` (row 0.25,
   identity 0.5, identity write 0.25, query 0.25, lines 0.25); the clock cuts each to the
   time left in every case.
5. The project query no longer leaves out the agent's rows, since the two lists never
   show together now (minor).
6. In the chat, a row redacted a second time without its line adds that call's
   placeholders to the redactor's count too (minor; the section doesn't log the count).
7. The README has no table of modules that names sessions; the Dependencies paragraph,
   which lists the modules memory uses, carries the sentence (minor). The handoff line
   `About this session:` isn't written anywhere in this checkout; the README names it as
   the text asked.

## For the lead

- No deploy step, no config, no store migration. memory reads sessions' existing
  `descriptions.db` read-only through its API.
- Until a released sessions offers interface 22, an installed memory against a released
  sessions shows no lines; the pyproject comment says the floor rises with that release.
- Lint's `_wmi` finding in moxi-dev is this sandbox's (see above).

## Scan

`uv run --locked moxi publishing scan --ci --rev HEAD --from 1afbf46ad78a2779ab75ac8dcc86e404dcb077c9 .`
Exit 0, with no finding printed (only uv's build lines). It was run over the report commit
too, and again after this line was written. My own read of the diff found no home path,
machine name, user name, token or key.
