effort: high

# Cloud report: memory's and notes' answers to turns' start count

## First: what is not as the task describes

1. **The sessions' lines are left out of memory's preview.** The task said to check that
   listing.py's read of the lines leaves sessions' folders as they were, and to leave the
   lines out if it doesn't. It doesn't: `listing.read_descriptions` reaches sessions'
   `descriptions`, which opens `descriptions.db` by `moxi.store.connect_read_only`
   (`mode=ro`). With nobody holding that store open, SQLite makes a `-wal` and a `-shm`
   file beside it on that read-only open and leaves them there after the close (measured
   here: `['x.db']` before, `['x.db', 'x.db-shm', 'x.db-wal']` after). So the preview
   reads no lines: its list is the start's list as it is without lines, and `most_chars`
   counts the lines. As a result the "preview equals the start" case *with lines* is
   tested as "the preview equals the start without its lines, and its `most_chars` holds
   the start with them". Fixing it would mean an immutable open in sessions, outside this
   stage.
2. **A write site was added to memory's `tests/write-sites.txt`.** The immutable open
   (`?mode=ro&immutable=1`) is SQLite's own `sqlite3.connect`, since `moxi.store` has no
   immutable opener (comms' `archive.py` does the same and lists it the same way). The
   file's header speaks of sites "this module had before"; contract check 8 asks for the
   line, so it is listed, with a comment. An opener in `moxi.store` would remove it, but
   that is the core, outside this stage.
3. **turns' separator is held in memory** (`start_preview.START_JOIN = "\n\n"`). The lint
   step lets memory reach turns only through `moxi_turns`, which exports no `JOIN`; a test
   proves the value through turns' public `start_cost` (the used characters of memory's
   two parts are the two texts plus this separator). Likewise sessions' `LINE_MAX_CHARS`
   isn't in sessions' API, so memory holds 120, and the comparing test goes through the
   API (a line of 120 characters is kept whole, one of 121 is cut).

Nothing else was already built at the start commit: no package answered the group but
turns, and the prompt gave the reminder with memory's text off.

## Start commit

`7917f8d0c5d9c477fab8d39115ae8f22e058adee` (Merge branch 'listed-fixes-lander-idle',
2026-12-26), checked out as `claude/cloud-cost-b4-memory-notes`.

## What was built, file by file

memory:
- `src/moxi_memory/start_preview.py` (new): `preview(request)`, the start line as one
  `text` part and the list as a second (route `start-list`, not kept, the same for every
  harness); `full_name` (the name with `@<scope>` where a scope other than `global` is set
  and the name has none, only while comms' announcement offers `links.COMMS_INTERFACE`,
  read by `moxi.modules.announced`); `most_list_chars` (five rows of whole 36-character
  ids, the widest time and lines of `LINE_MAX_CHARS`, formatted by
  `listener.format_lists`); note and `if_off` texts. `StartPart` is imported inside
  `preview` from `moxi_turns`.
- `src/moxi_memory/listener.py`: `listed(conn, identity, label, clock, *, me, read_lines)`
  is steps 4 and 5 of `lists` (the queries and the lines), raising `state.Late` or the
  store's error; `lists` calls it and keeps the row, identity and its thread, the late
  name and the seat's ledger. `label_of(path)` is the label step for both. `text_off`
  reads `moxi_turns.start_text_off` (False without it or without turns), and `prompt`
  gives None wherever the reminder would come when memory is in the stamp, the note with
  `opens_with_reminder=False`. `START_ENTRY = "memory"`. Module text updated.
- `src/moxi_memory/state.py`: `read_quietly(read, env, *, timeout_s)`: no store, no
  `sessions` table, or a `user_version` past `len(SCHEMA)` gives None; immutable read-only
  open where no `-wal` stands; afterwards a `-wal`, or another size or mtime of the store,
  throws the answer away and reads again by `connect_read_only`, also used where a `-wal`
  stood from the start; locked or unreadable raises. Never migrates.
- `src/moxi_memory/weigh.py`: `note(weighing, *, opens_with_reminder=True)`;
  `HEADING_ALONE`; the shared tail `(sessions, last time; a count, not a decision):` is
  written once (`_COUNTS`). Called without the keyword it answers as before.
- `src/moxi_memory/listeners.py`: module text (the prompt row with the text off; the
  preview).
- `pyproject.toml`: the `moxi.turns.start_previews` entry with a comment; the turns
  dependency's comment says no released turns has the group. No floor or version changed.
- `README.md` ("What each session gets"), `CHANGELOG.md` (one bullet under Unreleased).
- `tests/write-sites.txt`: the immutable open (above).

notes:
- `src/moxi_notes/listener.py`: `start` is `start_line(session_path(event), env)`;
  `preview(request)` calls `start_line` with `request.cwd` as given and `request.env`
  (empty, relative or `~` cwd: None); one `text` part, no `most_chars`, note and `if_off`
  as given. Module text updated.
- `pyproject.toml`, `README.md`, `CHANGELOG.md` as for memory.

Source files the task's list didn't foresee: `tests/write-sites.txt` (contract check 8,
for the immutable open). memory's `api.py` was left as it is: `note` keeps its signature
for a caller that gives no keyword.

## Tests added or changed

Added `packages/memory/tests/test_start_preview.py` (57 tests):
- the preview equals `start`+`lists` joined, for an agent with five (six stored), two and
  no past sessions; with lines (as in point 1); with a scope, a scoped name, `global` and
  an empty scope; a session without a name in a project with sessions; no comms
  installed; a comms without memory's interface; each of the three refusals and each
  pair, named and nameless; a folder not there yet against the start after it was made;
  an empty or relative cwd (no label, `PWD` and the process's folder not read); a
  start-text stamp in the request is not read; the same for every harness.
- `most_chars`: equals the length of a real start's text with five sessions of whole ids,
  12-hour UTC times at two-digit hours and lines of 120 characters (stored and read back
  through sessions' API), both for an agent before any session and with the five; it is
  never less than a part's text; the line's own length when `moxi sessions read` is
  refused; none for a session without a name. `LINE_MAX_CHARS` and `START_JOIN` checked
  through sessions' and turns' public APIs.
- the store: an older store at every earlier schema version (1 to 6) is read by today's
  queries and keeps its version; no store, a store with no table, a newer store give the
  line alone; the store is the one `request.env` names; a store held locked past the wait
  raises and `start_parts` shows memory's row unknown inside its time; a store that isn't
  a database raises and shows unknown; no store is opened where no list can show; the
  preview never asks sessions for the lines.
- through turns: the installed entry; `start_parts` answers memory and notes;
  `start_cost(parts, off=("memory",))` shows memory's row off with its `if_off`.
- nothing changes (each through `start_parts`, so memory's, notes' and turns' previews,
  with an audit hook for process starts and `caplog` at DEBUG for logs): a closed store
  with no side files (and a kept line in sessions' store), a store another connection
  holds open, an older and a newer store, no store at all (memory's state folder isn't
  made), a snapshot seat's environment (no ledger); a writer that writes between the open
  and the look afterwards, closing or staying open: the answer is the new one and nothing
  but the store's own files changed.
- the modules import with `moxi_turns` missing (subprocess).

Changed `packages/memory/tests/test_prompt_notes.py` (10 test functions added, none changed): with
memory in the stamp, nothing for a plain prompt, unreadable settings, a missing index, an
error, a late weighing (partial with no parts, and no time left), and a session started
before the note was switched on (record `none`/`unbound`); the note opens with the new
first line, the rest is the same, records `note`; a session refused search gets nothing;
another name, a stamp that's a string, not JSON or an object, and a turns without
`start_text_off` (or no turns) keep the reminder; with the stamp the start still writes
the row and identity and `fire` still starts the ingest.

Changed `packages/memory/tests/test_weigh.py` (1 test added): the note's first line
without the reminder, the same lines under it, None for nothing to weigh.

Changed `packages/notes/tests/test_listener.py` (13 test functions added, none changed): the
installed entry; the preview equals the start for a computed project, a project with its
own notes root, a folder in no project, the override in the request's environment against
another in the process's own (and the process's alone not read), the projects warning, a
folder not there yet (one and three levels, and outside any repository) against the start
after it was made; empty, relative and `~` cwd give None; an unreadable config raises
`ConfigError`; the preview changes nothing under home, starts no process, logs nothing;
`start_cost(off=("notes",))` shows notes' row off with its words; the module imports
without turns.

No existing test's claim changed; none was removed, loosened or skipped. The tests that
hold today's texts pass unchanged.

## Suites run (as an unprivileged user, umask 022, UV_PYTHON=3.12, `-n 4`, groups of 4 files)

- memory, whole suite: **1518 passed, 4 skipped, 0 failed**; wall 103 s.
- notes, whole suite: **1026 passed, 8 skipped, 1 failed**; about 150 s of test time.
  The failure is `test_the_start_line_costs_under_its_budget_at_the_95th_percentile`, a
  `timed` test (0.056 s against 0.050 s): it fails the same way at the start commit
  (checked with the changes stashed); this sandbox is slow, and `moxi-dev check` holds
  timed tests back.
- Total: 2544 passed, 12 skipped, 1 failed (sandbox timing, red at the start too).

Five runs under `-n 2` of the tests that wait on a lock, a thread or a process
(memory: locked store, not-a-database, import without turns, both writer cases,
separator, entry, turns' count = 8; notes: import without turns, turns' count, changes
nothing = 3): memory 8 passed ×5 (1.62–1.83 s), notes 3 passed ×5 (1.27–1.58 s).

Static: `moxi-dev check --static` exit 0 (refs, names, ruff, pronouns, machine, times,
reads, starts pass). `moxi-dev check --only lint`: only moxi-dev's known `_wmi` deptry
finding in `packages/moxi-dev/tests/test_kit.py`; memory and notes pass.

## Choices

- Where the preview runs out of its own time before the query, it raises rather than
  giving the line alone, so the row is unknown and never a guessed text (minor; the start
  still skips the step, as it does today).
- `full_name` treats a `global` scope as bare, as comms' `qualify` writes it (minor).
- `text_off` catches any failure of reading the stamp and keeps today's reminder (minor).
- A `~`-cwd is relative for both previews (no expansion), as the start never takes one
  (minor).
- The "held open" snapshot case has the holder read after its writes. A read-only reader
  can set a read mark in a held store's `-shm` when no mark fits (measured here); that is
  SQLite's `mode=ro` open, which the task names for this case (minor; noted, not
  foreclosing).
- The time in `most_chars` is the widest that `clock.show` gives for the 24 hours from
  now, so a 12-hour clock's two-digit hours count.

## Deploy steps

None: no config, setting or store migration. After the change,
`uv sync --locked --reinstall-package moxi-memory --reinstall-package moxi-notes` makes
the new entries visible.

## For the lead before the local checks

- The sessions' lines are out of memory's preview (point 1).
- `tests/write-sites.txt` gained one line (point 2).
- Windows and macOS runs of the changed tests were not done here.

## The scan

`uv run --locked moxi publishing scan --ci --rev HEAD --from 7917f8d0c5d9c477fab8d39115ae8f22e058adee .`
exited **0**, printing nothing beyond uv's build lines. My own read of
`git diff 7917f8d0c5d9..HEAD` found no home path, machine name, user name, token or key.
