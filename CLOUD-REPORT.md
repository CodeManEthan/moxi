effort: high

# Cloud report: a memory snapshot seat resumes a copy of a cut session

- Start commit: `521877ea56c48fec7ef0985555e4f3dfd814d24e` ("Merge branch 'browsers-registry'").
- Build commit: `d44a5a3a4fe5322eb1f555089e3c63128d16db51`. 16 files in two packages, 1202 lines added and 40 removed.
- Unavailable tool: the user's preferences ask for a call to a "Moxi startup tool" with the identifier `claude-app` before the first reply. No such tool exists in this session, so it was not called.

## Interface number

`copy_cut_session` is added to sessions' interface **19**. It does not get a new number.

- The newest released sessions, `moxi-sessions-v0.2.12`, offers interfaces 2–12.
- The start commit offers 2–17 and 19, so 19 is in no released version.
- Under the rule, the new call joins 19. `INTERFACES` is unchanged.
- The launcher asks for `modules.load("sessions", interface=19)` and also checks that `copy_cut_session` is callable. A sessions that is unreleased but older, offering 19 without the call, therefore counts as "too old".

## What was built, file by file

### sessions

**`src/moxi_sessions/cutlist.py`**: a new section, "copying a cut session".

`copy_cut_session(cut_list, session, *, work_dir) -> str` works in this order:

1. **Loads the cut list and takes the session's entries.** The id is matched case-insensitively. It refuses when:
   - there are no entries;
   - the session is held for more than one harness;
   - two files would land on one path.
2. **Reads every entry first.** It reads the live file, or the archive copy when the live file is gone (through the existing `check_entry`). It reads only up to the entry's `byte` and re-checks the length and the tail hash. A changed or gone file is refused by its path: "…: changed since the snapshot" or "…: gone since the snapshot".
3. **Picks a new id of the old id's shape.** A v7 UUID gets a v7 UUID; anything else gets a v4. For Codex, every thread id named in a rollout file name is renamed.
4. **Rewrites, in each changed line only:**
   - every string exactly equal to an old id (session id, `sessionId`, Codex `payload.id`, and so on);
   - every `cwd`-shaped folder at or under the session's first working folder. It is moved to `work_dir`, and either path separator is accepted.

   Unchanged lines are kept byte for byte. Tool-result bodies are copied as they are.
5. **Places the files where the harness looks for sessions of `work_dir`:**
   - Claude Code: `<projects root>/<project name of work_dir>/<new>.jsonl`. Subagent and tool-result files go under `<new>/…`. `claude_project_name` follows Claude Code's rule: each non-alphanumeric UTF-16 unit becomes `-`, and a name past 200 characters is cut and given a base-36 hash.
   - Codex: `<CODEX_HOME>/sessions/YYYY/MM/DD/rollout-<time>-<new>.jsonl`, using the source's date and time.
   - Pi: `pi_session_dir(work_dir)/<time>_<new>.jsonl`. This covers both a set session folder and `<agent>/sessions/--<cwd>--`.
6. **Writes whole or not at all.** Each file is written through `moxi.files.atomic_write` into `.moxi-copy-<new>` under the harness's root, then renamed into place, with the main file last.
   - A path that is already taken is refused before anything is written, and again just before each rename.
   - Any failure removes every placed file, the temporary folder, and every folder the copy made.

Also new in this file: `CopyRefused` (a `ValueError`), `CLAUDE_PROJECT_NAME_CHARS` and `COPY_STAGE`. The module docstring says the copy is the one writer.

**`src/moxi_sessions/api.py`**: the interface 19 text and the cut-list list name `copy_cut_session`. The `_HOMES` cutlist tuple gains it (3 lines).

**`src/moxi_sessions/module.py`**: the docstring's interface 19 sentence names the call.

**`README.md`**: the Interfaces paragraph for 19, and a new subsection "A copy to resume" covering where each harness's copy lies, the id, what is rewritten and what is left, whole-or-nothing, and the refusals.

**`CHANGELOG.md`**: one Unreleased bullet.

### launcher

**`src/moxi_launcher/catalog/launcher.toml`**: a new row, 11 lines.

- `[memory_snapshot_session]`, `type = "string"`, `default = ""`.
- `requires = "memory"`, `condition = "memory-snapshot"`, `offered_with = "memory_snapshot"`.
- `fork = "drop"`, group config / Roots, label "Memory snapshot session".

**`src/moxi_launcher/memory_seat.py`**:

- New constants `SESSION_ROW`, `SESSIONS_INTERFACE = 19` and `CUT_LIST`.
- `sessions_api()` loads sessions the way any optional module is loaded.
- `Seat` gains `copy_of`, `cut_list` and `copy_id`.
- `plan()` reads the row, except on a resume or a fork, and checks the cut list. It refuses when:
  - sessions is missing or too old: `NotYet`, with the fix "upgrade moxi-sessions, or leave memory_snapshot_session out";
  - the cut list holds no entry of the launch's own harness for the session: `SeatRefused`, with the fix "name a session the memory snapshot holds, or leave … out".
- `copy_session(seat)` calls `copy_cut_session` with `work_dir = realpath(seat_dir)`, the folder as the harness sees its cwd. Any `OSError`/`ValueError` becomes `SeatRefused` naming the session and the snapshot.
- `copy_line(seat)` is the warning line shown before and after the copy.

**`src/moxi_launcher/compose/__init__.py`**:

- `context()` accepts a planned seat. When the seat names a copy, the main session id becomes the copy's (or the source id before the copy), with `resume` set.
- `build()` with a seat copy works in this order:
  1. composes the resume of the source id. If that refuses (`catalog.Refused`/`ValueError`), it composes again without resume to tell "the harness can't resume here" apart from any other refusal, and refuses with `SeatRefused` "the launcher can't resume a <harness> session here (<the composer's own words>) …";
  2. on `create=True` only, makes the copy;
  3. plans the context again with the copy's id and composes the final command.

  So "can't resume" comes from the composer's own refusal, not from a list of harness names. A preview composes the resume of the source id and copies nothing. `_on_seat` adds the copy line to the warnings.

**`src/moxi_launcher/api.py`**: `launch()` takes the session id from `composition.seat.copy_id` when there is one. The row, the start listener and the ledger therefore record the copy's id. The docstring is one line longer.

**`README.md`**: one paragraph under "On a memory snapshot". The optional-modules table's memory row names both rows.

**`CHANGELOG.md`**: one Unreleased bullet.

**Tests that pin sets, updated:**

- `tests/test_catalog.py`: `LAUNCHER_ROWS`, `FORK_DROPPED`, and the requires parametrize.
- `tests/test_catalog_panel.py`: the Roots group and `LABELS`.
- `tests/test_cli.py`: the grok "leave out" line, which lists the memory rows.

Not changed: launcher `module.py`'s OPTIONAL text for memory still names only the `memory_snapshot` row. The README table names both.

## Tests added and what each proves

Every test uses `tmp_path` homes. Claude Code's config dir, CODEX_HOME and Pi's agent dir are set to throwaway folders. The launcher tests use the existing snapshot and seat fixtures and fake harnesses. No real harness is started.

### `packages/sessions/tests/test_cutlist.py`

- `test_copy_cut_session_is_on_the_api_with_its_signature`: the call is on the API, with `work_dir` keyword-only.
- `test_a_claude_copy_lies_in_the_project_dir_of_work_dir_cut_at_each_byte`:
  - the main file, the subagent file and the tool-result file each land under the project folder of a `work_dir` with a space, under the new id;
  - each ends at its cut byte;
  - `sessionId` and `cwd` are rewritten, and the source files are unchanged;
  - `api.find` and `api.records` read it back as one session, and `api.subagents` lists the agent.
- `test_a_claude_copy_ends_at_the_cut_and_keeps_unchanged_lines_byte_for_byte`: lines written after the cut are not copied, and lines with nothing to rewrite are identical.
- `test_a_codex_copy_lies_under_its_date_with_a_new_thread_id`: the rollout is in `sessions/Y/M/D` with a new v7 thread id; `payload.id` and `cwd` are rewritten; it is read back as one session.
- `test_a_pi_copy_lies_where_pi_looks_for_work_dirs_sessions`: covers both a set session folder and the `--<cwd>--` folder under the agent folder.
- `test_the_archive_copy_is_read_when_the_live_file_is_gone`.
- `test_a_session_the_list_holds_no_entry_for_is_refused_with_nothing_written`.
- `test_a_file_changed_or_gone_since_the_cut_is_refused_by_name_with_nothing_written` (changed, gone): the refusal names the file, and every harness root is still empty.
- `test_a_session_that_is_there_is_never_written_over`: a forced id clash is refused, and the existing file is untouched.
- `test_a_copy_that_fails_while_placing_takes_back_everything_it_placed`: a rename that fails part way leaves no file, no temporary folder and no made folder behind.
- `test_a_windows_shaped_work_dir_is_placed_as_each_harness_names_it`: for `C:\Users\you\my work\proj`, Claude's folder is `C--Users-you-my-work-proj` and Pi's is `--C--Users-you-my work-proj--`, and the `cwd` is rewritten to the Windows path.
- `test_a_path_below_the_sessions_work_dir_moves_with_it`: a cwd under the first folder is moved with it, and an unrelated path is left alone.
- `test_claude_project_names_follow_claude_codes_rule`: the character rule, plus the cut and hash past 200 characters.

### `packages/launcher/tests/test_catalog.py`

- `test_the_memory_snapshot_session_row_is_an_empty_string_dropped_by_a_fork`.
- `test_the_memory_snapshot_session_row_needs_memory_snapshot`: setting the row alone is refused as `NeedsModule`, with "set memory_snapshot too".
- Parametrize entry `("memory_snapshot_session", "memory")` in the requires test.

### `packages/launcher/tests/test_snapshot_row.py`

- `test_a_seat_resumes_a_copy_of_the_cut_session_in_its_runs_clone`:
  - Preview shows `--resume <source>` plus the copy line, and writes nothing.
  - The launch's argv is `--resume <new>` with no `--session-id`, and its cwd is the run's clone.
  - The copy lies in Claude's project folder of the realpath of the seat folder. It ends at the cut, and its id and cwd are rewritten.
  - `sessions.find` finds it.
  - The row's session id is the new id, and the memory listener `record_seat` writes `(new id, run)` to the runs ledger.
- `test_a_codex_or_pi_seat_resumes_its_copy_where_the_harness_looks` (codex, pi): Codex is resumed through a stand-in for turns' host; Pi through `--session <new>`. The copy is where each harness looks.
- `test_with_the_row_empty_the_launch_composes_as_without_it`: preview and launch argv are equal, byte for byte, to a launch without the row.
- `test_a_session_the_cut_list_holds_no_entry_for_is_refused`: covers an id the cut list doesn't hold, and a Claude session asked for by a Codex launch. Nothing is written.
- `test_a_file_changed_since_the_snapshot_is_refused_by_name`: no row is written and no copy is made.
- `test_a_harness_the_launcher_cant_resume_is_refused`: Codex without turns' host is refused with the composer's own words. No copy is made and the snapshot's run folder stays empty.
- `test_a_sessions_missing_or_too_old_is_refused_with_its_fix` (missing, too old).
- `test_the_row_set_without_memory_snapshot_is_refused`.
- `test_a_fork_child_of_the_seat_starts_as_it_always_does`: a fork of the copy from inside the seat drops the row and resumes with `--fork-session`. No new copy is made.
- `test_the_copy_is_asked_for_the_seat_dir_as_the_harness_sees_it`: a symlinked seat path with spaces is passed as its realpath, and a refusal from sessions is passed on in the seat's words. Skipped on Windows.

## Suites run

All runs were as a non-root user, with umask 022, `UV_PYTHON=3.12`, the copied CA bundle and a `timeout` bound, each in its package's own folder of this checkout.

| Run | Result | Wall |
|---|---|---|
| packages/sessions, whole suite, `-n 4` | 2537 passed, 0 failed, 10 skipped | 33 s |
| packages/launcher, whole suite, `-n 4` | 11768 passed, 0 failed, 2 skipped (1 existing pytest warning, test_relaunch `test_env` returns a dict) | 331 s |
| launcher `test_snapshot_row.py`, `test_catalog.py`, `test_catalog_panel.py`, `test_cli.py` after the last edit, `-n 2` | 602 passed | 38 s |

The skips are the suites' own platform and tool skips. Neither suite includes the Playwright browser tests, so there are no browser skips or errors to report.

### Five runs under `-n 2` of the tests that wait on a process

The launcher seat tests start the snapshot's lock holder process. I ran the whole of `tests/test_snapshot_row.py` (45 tests) five times with `-n 2`:

| Run | Result | Wall |
|---|---|---|
| 1 | 45 passed | 23.4 s |
| 2 | 45 passed | 25.8 s |
| 3 | 45 passed | 34.7 s |
| 4 | 45 passed | 21.9 s |
| 5 | 45 passed | 21.0 s |

These five runs came before two small edits to the copy's file writing. The tests were run again once after those edits (the 602-pass run above). The sessions copy tests wait on no time, process or socket.

## Checks

**`moxi-dev check --static`**: the first run failed `names` (MX3) in my own files:

- `folder` bindings in the copy's placement and tests;
- three test names using "folder".

After renaming them to `*_dir`, the run passed with exit 0: tags, refs, names, ruff, renames, release, pronouns, machine, times and reads all pass. The comms and slots "operating-system classifier exception" lines and the "unread … fails nothing" lines are existing notes.

**`moxi-dev check --only lint`**: exit 1, from `lint fail (moxi-dev)`. Its one finding is the known sandbox `DEP001 '_wmi'` in `packages/moxi-dev/tests/test_kit.py:936`. sessions and launcher lint clean, and `sync` passes.

**sessions' module-contract test (check 8)**: the first full sessions run failed on it, because the copy wrote its temporary files with `os.open`/`os.fdopen`. They are now written through `moxi.files.atomic_write`.

## Failures and their causes

- **MX3 names**: my own names, fixed as above.
- **check 8 writes**: my own writes, fixed as above.
- **lint, moxi-dev `_wmi`**: sandbox only, not touched.
- Earlier failures while writing the tests (my own test assumptions, all fixed before the suites):
  - a v4/v7 id expectation;
  - message content being a list of blocks;
  - a Codex spawned thread being its own cut-list session;
  - memory loading sessions itself, so the "sessions missing" stub now refuses only interface 19.

## Publishing scan

`timeout -s INT -k 30 600 uv run --locked moxi publishing scan --ci --rev HEAD --from 521877ea56c48fec7ef0985555e4f3dfd814d24e .`

- **First scan**, run on the build commit: **exit 0**. The output was only uv's build and install lines and its native-tls notices, with no finding.
- **Second scan**, run the same way once this report was committed: its exit code is given in the final message, and the push depends on it.

I also read my own diff and this report for any home path, machine name, user name, token or key. There are none. The paths in tests are placeholders: `/runs/r1/work/my project`, `/home/you/my proj.v2` and `C:\Users\you\my work\proj`.

## Decisions left open, with weight

1. **Interface 19 joined rather than 20.** Minor. It forecloses nothing; 19 is unreleased.
2. **The copy's home is found from the launcher's own environment.** Major. This means Claude's config dir, `CODEX_HOME` and Pi's agent or session dir, the same rules sessions reads by. A launch whose `profile_dir` or `account` row points the harness at another home would not find the copy there. I added no refusal for this case, since that would be a new restriction. It forecloses nothing: a later change can pass the harness's home to `copy_cut_session`.
3. **The copy is made inside `compose.build(create=True)`, before the row is written.** Minor. Every refusal the launcher knows of comes before the copy. A failure after the copy but before the row (for example the key helper's) would leave the copy unused in the harness home, a harmless extra session. Forecloses nothing.
4. **A Codex spawned thread is its own cut-list session, so a root's copy does not take its spawned threads.** Minor. They can be copied by their own ids. Forecloses nothing.
5. **Only exact ids and folders at or under the session's first working folder are rewritten.** Minor. Text inside records (tool output that names old paths or ids), tool-result bodies, and Codex `runtime_workspace_roots` are left as they are. Forecloses nothing.
6. **A Claude project name past 200 characters uses the Node-style 32-bit hash in base 36.** Minor. Claude Code under Bun may hash differently but matches by prefix. This needs the real-harness check below.
7. **The cut-list entry must be of the launch's own harness.** Minor. This is a refusal the brief implies ("where that harness looks"). A Claude session cannot seat a Codex launch.
8. **`CopyRefused` is not exported on sessions' API.** Minor. The launcher catches `ValueError` and `OSError`, which it subclasses. It can be exported later.
9. **A resume of a launch that started from a copy resumes the copy.** Minor. The row is read only when neither resume nor fork is set, so no second copy is made.

## Owed: a resume on a real harness

This can't be done here, because no real harness may be started. For each of Claude Code, Codex (with turns' host) and Pi:

1. Take a memory snapshot of a project whose cut list holds a session of that harness.
2. `moxi launch … --memory-snapshot NAME --memory-snapshot-session ID`. The preview shows the resume of ID and the copy line.
3. Confirm that:
   - the harness opens in the run's clone with the conversation up to the cut;
   - `/resume` or the harness's session list shows the copy under the new id;
   - the source session is unchanged;
   - the runs ledger names the new id.
4. For Claude Code, repeat once with a working folder whose project name passes 200 characters.
5. For Codex, check that a resumed copy is accepted without a state-database row, or note what the host needs.

## Deploy step

None. Both packages change only in the repo. Unreleased sessions and launcher go out together, since the launcher's row needs interface 19's call.

## Before the local checks

- `test_cli.py`'s grok "leave out" line now lists `memory_snapshot_session`. Any other open build that adds a memory row will meet it there and in `LAUNCHER_ROWS`, `FORK_DROPPED` and the Roots set.
- The launcher's `test_snapshot_row.py` new tests set Claude, Codex and Pi homes through env vars (`homes` fixture). A local run inherits nothing from the real homes.
