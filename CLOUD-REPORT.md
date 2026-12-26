effort: high

# Fix pass: slow steps out of a typed-prompt request's wait

Branch `claude/cloud-spf-b2-f1`, from b306fb3ea5b32725079e74db0e2b8c185aebbe0f (the
build). Fix commit 87d90ea9509c5cd73ea31b86b56fce4c7a21ace0. Everything changed is in
packages/sessions. All three points are fixed, and nothing outside them changed.

## What changed, file by file

- `src/moxi_sessions/typedfind.py`
  - `Asker.find` takes its deadline as `started + wait_s`. It waits for its ask until that
    deadline. Then it takes the ask's own outcome only when `ask.landed <= deadline`;
    otherwise it takes the kept answer for its text, or it is late. An ask that found no
    entry, landed in time, gives `NOTHING`.
  - `Asker._join_or_start(text)` no longer reads the group. Under `_lock` it reads and
    writes the asker's fields only. If the group was read and holds no entry, it gives
    `_NO_ENTRY` and starts no thread. It settles the "four out" line and the "past" lines
    there, then hands them to `_hand_over` after the lock is let go. It starts the ask's
    thread outside the lock, as before.
  - `Asker._load` now also reads the group, on the ask's thread under `_load_lock`,
    which no request takes. The read runs once per asker, and only a read that ended
    without raising is remembered (`_entries`). A read that raises is logged once under
    the name `moxi.sessions.typed`, with "couldn't be found" and the exception's type.
    That ask is `none`, and the next ask reads again. A read that finds no entry gives the
    outcome `nothing`, which keeps, drops and logs nothing. Each field write goes under
    `_lock` (`ask.name`, `_name`, `_entries`).
  - `Asker._run` notes `ask.landed = self.clock()` under the lock, in the same step that
    publishes `outcome` and `lines` and sets `done`. Its own lines (errors, "past") are
    written with `_write` after `done` is set.
  - The log: `_once` gives the line for a key the first time and nothing after.
    `_error` and `_look_past` give lines and no longer write them. `_write` writes them.
    `_hand_over` writes a request's lines on a daemon thread named
    `moxi-sessions-typed-log`, and writes nothing when no thread can start. The line for
    four asks out names `_name`: the group's name until the read, then the first
    entry's name, then the loaded entry's name.
  - `__all__` has one name per line, sorted (the same order as before).
  - The module's text: the read of the entries (rule 2 and "The entry"), rule 4 (landed
    by the deadline; an ask with no entry), and "The log" (where lines are written).
    The `Asker` and `_load` docstrings say what each lock covers.
- `src/moxi_sessions/page.py`: in `__all__`, `"TYPED"` and `"TYPED_ASKED"` each stand on
  a line of their own. The line break this needed also puts `"TURNS_MAX"` and
  `"UNREADABLE_PART"` on lines of their own. No other line changed.
- `tests/test_typedfind.py`: new tests and helpers (below). The existing tests wait for
  log lines that now come from another thread.
- `tests/test_page_list.py`: `test_no_entry_answers_the_empty_group_and_finds_typed_false`
  gives the asker a long wait (`typedfind.reset(wait_s=LIMIT_S)`), because the group is
  now read on the ask's thread.
- README.md, CHANGELOG.md, pagehandlers.py and lists.py are unchanged. Each sentence in
  them is still true. The CHANGELOG bullet has no word that is untrue now.

## The three points: function and test

1. The slow steps in the request's own path.
   - Functions: `Asker._join_or_start` and `Asker.find` (no read of the group, no log
     line on the request's thread); `Asker._load` (the read, on the ask's thread, once,
     under `_load_lock`); `Asker._run` (`done` before its own lines are written);
     `Asker._hand_over`, `_write`, `_once`, `_error`, `_look_past`.
   - Tests:
     - `test_a_read_of_the_group_that_blocks_holds_up_no_request_and_runs_once`: a read
       that blocks, then an entry that answers at once. The first request returns by
       its deadline and is late, and so does a second text asked while the read waits
       (two asks out). After the read, both texts get their answers, and the group was
       read once.
     - `test_with_no_entry_the_group_is_read_once_and_then_no_thread_starts`: no entry.
       The first request gets `NOTHING`. The read runs on the one ask thread, and from
       the second request on no thread starts.
     - `test_with_no_entry_and_a_slow_read_the_first_request_is_late_and_the_next_gets_nothing`:
       a slow read. The first request is late, the next ones get `NOTHING`, no thread
       starts, and nothing is logged.
     - `test_a_read_of_the_group_that_raises_is_logged_once_and_read_again`: the error
       is logged once (type only), and the next ask reads the group again and finds the
       entry.
     - `test_with_four_asks_out_a_handler_that_blocks_holds_up_no_request`: a request
       for a kept text gets its answer while the handler holds the "four out" line.
       Another text's request is late by its deadline. The line is written once.
     - `test_a_handler_that_blocks_while_an_ask_lands_holds_up_no_waiter`: the ask's
       error line is held, and its waiter has already returned.
     - `test_the_state_lock_is_free_while_a_read_a_load_a_call_or_a_handler_blocks`:
       a read, a load, a call, and a handler holding the "past" line written as an ask
       lands. Each blocks in turn while a request for a kept text gets the kept answer
       by its deadline and `_lock` can be taken.
2. A late answer passing as one in time.
   - Functions: `Asker.find` (`ask.landed <= deadline`); `Asker._run` (`landed`, noted
     under the lock that publishes).
   - Tests:
     - `test_an_answer_that_lands_past_the_deadline_is_late_when_another_text_dropped_it`:
       the case found, step by step, on a stand-in clock that holds the request between
       its ask's start and its wait. The deadline passes, aa's answer lands, bb's None
       drops every kept answer, and then the request goes on. It is late, with no
       matches.
     - `test_an_answer_that_lands_by_the_deadline_is_the_requests_whatever_another_text_did`:
       the mirror. aa's answer lands in time, then bb's None. The request gets aa's
       answer, not late, and `finds_typed` is false, as bb's ask (the last to return)
       said.
     - `test_a_none_that_lands_past_the_deadline_is_late`: the request is late, and the
       next read gets no matches, not late, `finds_typed` false.
3. Shared lists: typedfind.py's `__all__`, and page.py's `__all__`. No test pins these
   layouts. `moxi-dev check --static` (names and ruff) passes.

### Each new test against the build's code

I put b306fb3's `typedfind.py` back in place and ran the new tests against it. Nine of
the ten fail there:
- the read that blocks;
- no entry;
- no entry with a slow read;
- the read that raises (the exception comes out of `find`);
- four asks out with a held handler;
- a handler held as an ask lands;
- the state lock (its read step and its handler step);
- the late answer;
- the late None.

The mirror passes there. The build already gave a request an answer that landed in time,
and this test guards that side of the fix. In the state-lock test, the load and call
steps alone would also pass on the build, which already ran those outside `_lock`.

## The steps between a request's start and its answer

I looked at each of these.
- `pagehandlers.listing`, `more` and `work_dirs` take `started` first. Before they ask,
  they run `_recent_s()` (reads the setting), `_filters()` (with `project`,
  `_for_paths()` loads projects through `modules.load`), and `_ask_typed`. These steps
  run before the ask and only shorten its wait, which is counted from `started`. They
  were left as they are.
- `typedfind.shared()` holds `_shared_lock` only while it makes an `Asker`, which reads
  nothing.
- `Asker.find`, `_join_or_start`: `self.clock()` (two reads); `_lock`, now over field
  reads and writes alone; making an `_Ask`; and `threading.Thread.start()` for a new
  ask, outside the lock. That call waits only until the thread is running. A
  `RuntimeError` there drops the ask, and the request is late.
- `_hand_over`: a thread start for a request's lines, outside the lock, at most once per
  key.
- `ask.done.wait(...)`, bounded by the deadline.
- The final read under `_lock` and building `Found`.
- These steps are off the request's path: the read of the group, the load and the call
  (the ask's thread); log handlers (the ask's thread after `done`, or a log thread).

## Runs

All runs were from packages/sessions, as an ordinary user, with umask 022, Python 3.12,
`uv run --locked --all-packages pytest`.
- `tests/test_typedfind.py`, five times under `-n 2`: 33 passed each time (1.81 s,
  1.83 s, 1.78 s, 1.67 s, 1.68 s).
- `tests/test_page_list.py tests/test_lists.py`, `-n 4`: 105 passed (2.8 s).
- The package's other 85 test files, without `test_browser_*`, in four parts with
  `-n 4`: 897 passed, 11 skipped (23.8 s); 523 passed (15.0 s); 1064 passed, 2 skipped
  (21.2 s); 573 passed (14.8 s). In total 3057 passed, 13 skipped, 0 failed.
- Against the build's `typedfind.py` (above): 9 failed, 24 passed (32.9 s).
- `uv run --locked moxi-dev check --static`: exit 0. Every step that ran passed (tags,
  refs, names, ruff, release, pronouns, machine, times, reads, starts).
- `uv run --locked moxi-dev check --only lint`: exit 1, only for the known `_wmi`
  DEP001 in packages/moxi-dev/tests/test_kit.py. Sessions' lint passes.
- The publishing scan's result is in the session's final message.

## Choices

- (minor) The group is read once per `Asker`. `shared()` is the process's one asker, so
  that is once per process. `reset()` makes a new asker for tests, which reads again.
- (minor) The log line for a failed read of the group names `moxi.sessions.typed` (no
  entry has a name yet), with "couldn't be found" and the exception's type. The "four
  out" line names the group until the first read, and an entry's name after it.
- (minor) An ask that found no entry has the outcome `nothing`. It changes no kept
  answer and not `finds_typed`, and it logs nothing.
- (minor) A request's log lines go to a new daemon thread for each batch. Each line
  comes once per key, so there are at most a few of these threads in a process's life.
  When no thread can start, the lines are dropped.
- (minor) `landed` is read from the asker's clock under the lock, in the same step as
  the publish.
- (minor) Test seams: a stand-in clock that holds one named thread at its second read,
  for the point 2 tests. The state-lock test writes a kept answer under the asker's own
  lock, because a kept answer can't exist before the first read and load.
- (minor) Existing tests whose wording changed, with what each proves unchanged:
  - `test_with_no_entry_nothing_is_asked_and_nothing_is_late` waits `LIMIT_S` instead
    of 50 ms, since the read now runs on the ask's thread. "Nothing is asked" now
    means no entry is called; one thread still starts for the read.
  - The log-line tests in test_typedfind.py wait, with a limit, for the asker's threads
    to end before they count lines: the error, won't-load, never-returns and no-words
    tests. In the never-returns test, the fifth text is asked after the four calls have
    started.
  - The no-entry route test in test_page_list.py (above).
  None was taken out, loosened or skipped.

## Owed

- The changed test files on Windows and macOS, open:
  - `packages/sessions/tests/test_typedfind.py`
  - `packages/sessions/tests/test_page_list.py`

  Nothing in them depends on Linux.

## For the lead

No deploy step.
