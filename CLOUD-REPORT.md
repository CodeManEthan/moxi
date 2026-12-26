effort: high

# Cloud report: typed prompts in memory's index

Start commit: `decb3eec46c4963daf6fee25a47012092734d5fa` (on `origin/ci/queue-decb3eec46c4-957`,
below its tip), branch `claude/cloud-spf-b1-typed-prompts`. The start commit had none of
this work: no `typed` table, no `find_typed`, and `importer.py` wrote rows with
`INSERT OR REPLACE`.

Nothing in the request contradicted the code, and every point is built.

## What was built, file by file

- `packages/memory/src/moxi_memory/index.py`: a new step of `SCHEMA` (schema 5). It creates
  `typed (id INTEGER PRIMARY KEY, harness, session_id, time, text)`, keyed by the `rows`
  row's id, and fills it with one `INSERT ... SELECT` from `rows` (kind `user`, writer
  `person`, `agent_id IS NULL`). It also adds three triggers on `rows`: `typed_ai` (insert,
  only for a typed row), `typed_ad` (delete) and `typed_au` (update: drop the old entry,
  then add the new one if the row is still a typed one). So a change that makes a row start
  or stop being typed is followed too. There is no full-text index. The step runs inside
  `store.migrate`, which `Writer._open` runs under the writer lock. New constant
  `TYPED_SCHEMA = 5` (in `__all__`). The `SCHEMA` comment describes step 5.
- `packages/memory/src/moxi_memory/importer.py`: the tier 1 insert is now
  `INSERT ... ON CONFLICT (key) DO UPDATE SET <every column> = excluded.<column>`, with no
  `WHERE`, so the last line for a key wins. Before, `INSERT OR REPLACE` meant SQLite ran no
  delete trigger, which left stale `rows_fts` and `typed` entries. No statement on `rows`
  in `src` uses REPLACE any more. I searched: the other writes to `rows` are ingest's
  upserts and two `INSERT OR IGNORE`, which delete nothing.
- `packages/memory/src/moxi_memory/typed.py` (new): `find_typed(text, *, timeout_s)`, the
  `Typed(time, text)` NamedTuple, `query(words)` (the SQL, its parameters, and the words
  left for Python), `holds`, `is_left_out`, and the constants `LAUNCHER_HEADERS` (a copy of
  the launcher's `_HEADER_STARTS`), `COMMAND_TAGS`, `PI_BODIES`, `FILE_TAG`,
  `PROGRESS_STEPS` and `LIKE_MAX_CHARS`.
  - It opens the index with `index.open_read(lock_wait=<time left>, read_only=True)`
    and takes no writer lock.
  - A progress handler interrupts the query once the deadline passes.
  - ASCII words go to `LIKE ? ESCAPE '\'`, with `%`, `_` and `\` escaped. Other words, and
    any word over 1,000 characters (SQLite's limit on a pattern's length), are compared in
    Python with `casefold`.
  - Rows are read newest first (`ORDER BY time DESC, id DESC`). The first row of each
    session that matches and isn't left out is that session's answer.
  - The deadline is checked before the open, before the read, on every row, and once more
    after the reader is closed. So no path gives None or a dict once the time is up.
  - `moxi_sessions.api.opening` and `opens_with_output` are imported when the module loads
    (see Choices).
- `packages/memory/pyproject.toml`: a new entry-point group `moxi.sessions.typed`, with
  `memory = "moxi_memory.typed:find_typed"` and a comment line. It sits right after the
  `moxi.sessions.stored` group.
- `packages/memory/README.md`: a new subsection "Typed prompts" at the end of "Library".
  It covers the table and its triggers, the function and its entry point, what a dict,
  `{}`, None and `TimeoutError` mean, the speed budget, and what is left out.
- `packages/memory/CHANGELOG.md`: three bullets at the top of `## Unreleased`.
  - The table and its step: it reads `rows` once under the writer lock; it took 0.44 s
    for a million rows (a 650 MiB index) with the file in the page cache, longer from a
    cold disk; searches go on meanwhile, and no transcript is read. An older memory, and a
    process still on the old code until it restarts, refuses a schema-5 generation.
  - `find_typed`.
  - The import upsert.
- Tests: `tests/test_typed.py` (new), plus the schema pins in `tests/test_index.py`,
  `tests/test_session_lookup.py` and `tests/test_doctor.py` (4 → 5).

Source files the request didn't foresee: none. All 10 changed files are in
`packages/memory`, against the request's estimate of about 11.

## Tests added (`tests/test_typed.py`, 53 items)

- **The step** (`test_the_step_fills_typed_from_an_index_at_the_schema_before_it`): a
  generation at schema 4 holds a typed prompt, a row of every other writer and kind, and a
  subagent row. `find_typed` gives None. After the next write, the schema is 5 and `typed`
  holds exactly the typed row.
- **No full-text index** (`test_the_table_has_no_full_text_index`): only `rows_fts` and
  `tails_fts` exist.
- **Left out of the table** (`test_every_other_writer_kind_and_a_subagents_row_stay_out_of_typed`):
  each writer other than `person` (including NULL), each kind other than `user`, and a
  subagent's row.
- **Triggers** (`test_the_triggers_follow_an_insert_an_upsert_and_a_delete`), each checked
  against `rows`:
  - an insert;
  - an upsert that changes the text;
  - an upsert that changes the writer away from `person` and back;
  - a kind change, and an `agent_id` set;
  - a non-typed row becoming typed;
  - a time change;
  - a delete, and a delete of everything.
- **Ingest and rebuild** (`test_ingest_and_a_rebuild_keep_typed_in_step`): a real Claude
  transcript is ingested, then rebuilt. `typed` holds only the person's prompt in both the
  old and the new generation, and `find_typed` finds it.
- **Import** (`test_an_import_that_holds_one_key_twice_leaves_only_the_second_text`): an
  export holding one key twice leaves only the second text in `rows`, `typed` and
  `rows_fts`. With `INSERT OR REPLACE` this test fails.
- **No REPLACE in source** (`test_no_statement_on_rows_replaces`): no module in `src`
  writes `rows` with REPLACE.
- **Snapshot cut** (`test_a_snapshots_cut_keeps_typed_in_step`): `snapshot_index.trim` runs
  on a schema-4 copy. The copy is brought to schema 5, a row past the moment goes, and a
  session the cut list doesn't name goes whole; `typed` follows both.
- **None**:
  - no index;
  - the first read unfinished;
  - an index at schema 4;
  - each of these with an empty text as well.
- **`{}`**: no match, an empty text, and a text of blanks only.
- **Rebuild running** (`test_while_a_rebuild_runs_the_old_generation_answers`): while
  `rebuilding()` and `new_generation()` are held with no switch, the old generation
  answers. After the switch, the new one does.
- **Matching**:
  - every word, in either order;
  - upper and lower case alike;
  - part of a word;
  - `%` and `_` taken literally (`1%0`, `a%b`, `x_b` and `w_dget` don't match);
  - quotes, and a backslash;
  - `École` / `école` / `ÉCOLE`, with an ASCII word mixed in.
- **Newest prompt**: the newest of several prompts in one session, per harness.
- **Left-out openings** (parametrized):
  - the three launcher headers, also after leading blanks;
  - a header inside Pi's `<file name=...>` wrap, under `pi` and under `claude`;
  - `<command-name>` and `<command-message>`;
  - three output wrappers;
  - Pi's `<file name="` and `<skill name="` bodies.

  Each such prompt is stored in `typed` but not found.
- **Still found** (parametrized): the same texts further into a prompt, and
  `<file name="`/`<skill name="` openings under harnesses other than `pi`.
- **Older prompt counts** (`test_an_older_prompt_not_left_out_still_counts`).
- **Launcher copy** (`test_the_launcher_headers_are_the_launchers`): the copy equals
  `moxi_launcher.first._HEADER_STARTS`. It ran here, not skipped.
- **Entry point** (`test_the_entry_point_loads_and_is_the_function`).
- **Query plan** (`test_the_reads_plan_touches_typed_and_never_rows`, 4 word sets): the
  plan names `typed` and never `rows` or any `rows_` index.
- **`TimeoutError`**:
  - a query that runs long: it comes back between 0.3 and 1.3 s after a 0.3 s timeout,
    and the next call works;
  - a timeout of 0 or negative, for a text and for an empty text;
  - time used up while the index opens: the open succeeds, raises `IndexMissing` or
    raises `IndexUnreadable`, and the query is never reached;
  - time used up waiting for the generation's lock, held exclusively;
  - time running out in the Python comparison;
  - an answer reached only after the deadline (a slow close).
- **Speed** (`test_a_search_of_typed_prompts_stays_inside_its_budget`, `timed`, 10k/100 ms
  and 100k/500 ms): an index of N typed prompts plus N model rows, ten prompts to a
  session. The test times three queries (one, two and three words) and reports the
  slowest through `timed_reading`, against the budget times `timed_slack()`.

Mutation checks (each rule removed by hand, the tests rerun, then restored): 22 of the 24
mutations turned the matching test red. Two stayed green because another guard covers
them, so each line is defence in depth rather than the only guard:

- the deadline check before the open: the check at the start of the read covers it;
- the per-row check in the Python loop: the progress handler interrupts the cursor's next
  fetch.

## Suites run (packages/memory, as an unprivileged user, umask 022, UV_PYTHON=3.12)

- At the start commit: `pytest -n 4`: 1446 passed, 4 skipped, 51 s.
- At the build commit: `pytest -n 4`: 1499 passed, 4 skipped (bubblewrap not on PATH, in
  `test_snapshot_sandbox_run.py`), 0 failed, 57.7 s. The run includes the timed tests,
  which the package's addopts don't deselect.
- memory has no `slow`, `build`, `browser` or `live` tests: `-m "slow or build or browser"`
  selects none.
- `tests/test_typed.py` alone: 53 passed in about 12 s.
- `uv run --locked moxi-dev timed --package memory`: 15 passed, 0 failed, 35 s. The record
  (`timed show HEAD`):
  - `[10000-100]`: **22.5 ms** of 100 ms;
  - `[100000-500]`: **160.3 ms** of 500 ms.

  A hand run before the sessions import moved to module load read 64.8 / 12.5 / 12.4 ms
  (10k) and 157 / 122 / 114 ms (100k) for the three queries.
- **Five runs under `-n 2`** of the tests that wait on time (`-k "time or timeout or
  budget"`, 10 tests: the six `TimeoutError` tests, which make 8 items, and the 2 timed
  items). The set ran five times before the import move and five times after it, on the
  build commit. Before: 10 passed each time, in 9.1, 9.5, 13.6, 9.5 and 9.4 s. After: 10
  passed each time, in 9.7, 9.1, 13.7, 9.5 and 9.3 s.

## Checks from the repo root

- `uv run --locked moxi-dev check --static`, on the build commit: exit 0. Every step
  passed: tags, refs, names, ruff, release, pronouns, machine, times, reads and starts.
- `uv run --locked moxi-dev check --only lint`: exit 1. The only finding is the known
  sandbox one: deptry's `DEP001 '_wmi'` in `packages/moxi-dev/tests/test_kit.py:960`.
  memory's own lint steps all pass: import contracts 5 kept and 0 broken, and no
  undeclared dependencies in src or tests.

## Failures

None of mine. The lint failure above is the known `_wmi` finding. The 4 skips need
bubblewrap, which isn't installed here.

## Choices

- **Result type (minor):** the dict's value is a NamedTuple `Typed(time, text)`. It is a
  tuple, so a caller can read it as `(time, text)` or by name. This forecloses nothing.
- **An index that can't be read (minor):** a damaged generation, or one a newer memory
  wrote, returns None ("memory can't answer now") when time is left. When time is up it
  raises `TimeoutError`, as every path does. A lock that stays held is waited on until the
  deadline, so it gives `TimeoutError`, not None.
- **Deadline after the answer (minor):** an answer finished after the deadline still
  raises `TimeoutError` ("never None" applied to every result). The final check runs after
  the reader closes.
- **Openings (minor):** each opening is tested after sessions' `opening()`, which skips
  leading blanks and format characters, as `opens_with_output` already does. The rule for
  a launcher header inside Pi's `<file ...>` wrap applies to every harness. Under `pi`, the
  `<file name="` rule already leaves the whole message out.
- **Words (minor):** `text` is cut with `str.split()`, at Unicode whitespace. A word over
  1,000 characters is compared in Python rather than by `LIKE`, to stay under SQLite's
  pattern limit; the outcome is the same.
- **Signature (minor):** `find_typed` takes no `env` argument, as specified. It reads the
  index the process's environment names, as `open_read()` does.
- **Sessions import (minor):** `moxi_sessions.api.opening` and `opens_with_output` are
  imported when `moxi_memory.typed` loads, which is when the entry point loads. That keeps
  about 60 ms of sessions' reader imports off the first search. Nothing else imports
  `typed`.
- **Import of tails (minor):** only the import's write to `rows` became an upsert, as
  asked. Its write to `tails` still uses `INSERT OR REPLACE`, so an export holding one tail
  key twice leaves a stale `tails_fts` entry, as at the start commit. That was left alone
  because the request named only `rows`.
- **No index on `typed` (minor):** the read scans `typed` and sorts the matches, which
  meets the budget. An index on `time` can be added later if a larger history needs it.

## For the lead

- No deploy step and no setting. Each generation gains `typed` at memory's next write
  (any ingest), under the writer lock. That took 0.44 s for a million rows with the file
  in cache.
- Until it restarts, a process still running the old code refuses a schema-5 generation
  (`written by a newer version`), and so does an older moxi-memory. That includes a
  long-lived connector or a UI host that has memory loaded.
- Nothing calls `find_typed` yet; the Sessions page side is another build.
- Sandbox setup, which is not part of the work:
  - tests ran as a separate unprivileged user with uv's native TLS;
  - `uv run` in a member folder re-synced the workspace's editable installs, which is
    harmless;
  - `moxi-dev timed` needed a `--record-dir` that user can write.

## Scan

`uv run --locked moxi publishing scan --ci --rev HEAD --from decb3eec46c4963daf6fee25a47012092734d5fa .`:
the result follows this line.

Exit code **0**, and the scan printed nothing besides uv's own build lines (clean). I also read the diff from the start commit myself and found no home path, machine name, user name, token or key. The tests use made-up paths such as `/work/brief.md`.
