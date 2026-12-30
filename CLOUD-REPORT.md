## Fix pass (oc2-b3-f1)

Fix pass of B3 in a cloud session, on branch `claude/cloud-build-oc2-b3-f1` from `6926b48087888bddec545b47731ea9811200a181` (the first builder's tip; it holds the same files as `dec24d3a82`). It covers findings L20, L23, L24 and L25 of `lead-finding-b3-l23.md`, plus the `-wal`/`-shm` sentence. All four are fixed, each with tests, in one code commit.

- **The merge:** none. The prompt says to never merge or fetch main.
- **The fix:** `1df5353d685c19242816ec218e611ac149aae602`, `sessions: copied OpenCode 1 sessions read whole and count once`.
- **CHANGELOG:** `b0db25828b5aaa5e4f926a54295d5c8392779f57`, a docs-only commit. It moves the new CHANGELOG bullet to the top of `## Unreleased`, where CONTRIBUTING.md puts it.
- **The new tip:** `b0db25828b5aaa5e4f926a54295d5c8392779f57` (before this report's commit).
- **Packages:** sessions, in code, kit, tests, README and CHANGELOG. usage, in tests only. cache: nothing needed changing (see L23).
- **Citations moved:** none.

### L20: the forward cursor after a fork

**The look at a real 2.7.0 store was not made.** This sandbox may start no harness, OpenCode included, in a test or a probe. So it is still unsettled which `time_created` and `time_updated` a fork's copies carry, after a first and after a second fork. The tests cover both cases instead: copies stamped with the source's times, and copies stamped with the time of the fork. The look is listed under `left:` below.

**What changed** (`moxi_sessions/opencode.py`, `_read_store`, `_ids_2`, `_plain_2`, `_fork_group`, `Mark.forks`, `_changed`):
- On 2.x, `m` and its `count` look only at ordinary message ids: `msg_` and then no other underscore (`_PLAIN_ID_2`). This works as on 1.x.
- Every other id is counted apart in `Mark.forks`, by group:
  - a copy `msg_<id>_<seq>` is grouped under its `msg_<id>`;
  - a notice `msg_fork_notice_<session id>` is a group by itself.
- A group that is new, or whose count changed, is read again whole, whatever stamps its rows carry.
- When a group's count falls, the rows it lost are added to `gone`.
- On 2.x, the `id > m` arm of the SQL is dropped. `_read_store` picks the new ordinary ids itself.
- The authorizer allows no `GLOB` or `LIKE`. So the split is made in Python, from one scan of the store's message ids (scoped to the session on a session read), on each read that reads. The docstring names this cost.
- A mark written by the first build may hold a fork id as `m`. Such a mark starts `m` over (one more read of the ordinary rows), so `m` can't stay stuck.
- A mark without `forks` reads every fork row once, with no `gone`.

**The case that stays, named in the module docstring:** within one fork's group, rows deleted and as many added between two reads. OpenCode writes a fork's copies once, so only a revert of one copy together with the same number of new copies under the same `msg_<id>` would do it.

**Tests** (sessions `tests/test_opencode_2.py`, in the real id shapes):
- (a) `test_after_a_fork_a_delete_and_a_new_message_read_as_gone`
- (b) `test_after_a_fork_a_new_message_stamped_behind_the_cursor_is_read`
- (c) `test_a_second_forks_copies_are_each_read_once_whatever_their_stamps`
- (d) `test_after_a_fork_a_message_written_further_never_reads_as_gone`
- (e) `test_the_1x_cursor_has_no_fork_marks_and_reads_as_before`, plus the unchanged 1.x suite
- also `test_a_deleted_fork_reads_as_gone`
- also `test_the_marks_of_a_fork_round_trip_and_a_mark_without_them_reads_forks_once` (it covers the stuck `m` of an older mark too)

At the base reader, (a), (b), (c), the deleted fork and the round trip fail. (d) and (e) pass there, as guards should.

**Point 5, for the report.**
- **The id shape tells them apart.** `msg_<id>_<seq>` (an ordinary id with `_<digits>` after it) and `msg_fork_notice_` are the shapes the reader now groups by. This holds only if 2.7.0 really writes those shapes. The live look is owed (above).
- **A copied assistant row is counted twice.** It is a request that is already counted under the source. Its `request_id` is the copy's own message id, so usage files it under a new key. Nothing marks it yet.
- **Not built here:** marking copies as carried, as Pi's `is_carried` does. That is the listed fix over sessions and usage.

### L23: a 1.x session that OpenCode 2 copied

**What changed** (`_pieces_2`, `message_records_2`). This is decided per message:
- When a message has any parts, the `session_part` rows are read, and only they.
- Without parts, the items of `data.content` are read: text, reasoning, and a tool call with its result.
- Each item becomes the same records a part would, with a stable `at`: `{"table": "session_message.content", "id": "<message id>:<index>"}`.
- An item's time is its own `time.created`, else the message's.
- An item that is not an object is `malformed`.

**Why this `at` table** (a decision, minor). cache's `_Session.messages` takes every non-`other` record whose `at` table is `session_message` as a message. With that table, an item's tool call would make the clock `unknown`. `session_part` would be untrue, since the items are not part rows. With the table used here, cache leaves the items out, as it does parts. That is why cache needed no change, and cache's suite passes.

**The shapes.**
- The tool and text items are the rows the brief quotes.
- No copied row with reasoning was seen. The reasoning item's shape is taken from `/openapi.json` (`Session.Message.Assistant.Reasoning`: `type`, `text`, `native`, `time.created`, `time.completed`).

**Tests:**
- `test_a_session_2x_copied_from_1x_reads_its_answers_and_tool_calls`: the brief's 1.19.6 and 2.7.0 rows, kept in their order. It also checks that the copy reads exactly as the 1.x rows do once the 2.x tables are dropped.
- `test_a_2x_message_reads_its_parts_when_it_has_any_else_its_content`: reasoning, text, a failed tool and a bad item, and parts winning over content.
- Both fail at the base reader.

### L24: copied requests counted twice

**What changed** (`since`, `_read_store(copies=...)`):
- (a) In a read of the whole database that holds both stores, a 2.x message whose id the 1.x `message` table also holds gives no records. It is still stamped and counted in the cursor. It comes once, from the 1.x store, which holds the real steps.
- (b) A read of one session, find and the list stay as decided: the 2.x row wins there.
- (c) Once the 1.x rows are deleted, the 1.x `gone` makes usage read the whole database again, and the copies count then. If a store the cursor holds marks for is no longer in the database (its tables dropped), its rows count as `gone` too. Before this, such a store was skipped silently.

**Tests:**
- sessions: `test_a_whole_read_gives_a_copied_message_once_from_the_1x_store` and `test_a_dropped_1x_store_reads_as_gone`.
- (d) usage, `tests/test_index.py::test_an_opencode_1x_history_opencode_2_copied_is_counted_once`, through usage's index. The same database before and after the copy gives the same won requests and sums (requests, input, output, cache read, cost) in three cases: from the cursor written before the copy, on a rebuild with no cursor, and with the old cursor put back. Then a new 2.x turn adds exactly its own request and tokens.
- (e) At the base reader the usage test fails. The copy adds a third request (output 52), and the won input sums to 600 against 300. So usage did not tell the copies apart, and the fix is in sessions.
- `OpenCode2Db.copy_of` (the test kit) writes the copy as 2.7.0 does: same ids, `seq` from 0, the 1.x times, content inline, no parts.

**In words:** after this fix, a 1.x history that OpenCode 2 copied is counted once by usage's index.

### L25: a compaction's time

**What usage did with it:** `store.request_row` files `ts` from the request's `time`. A completed compaction's `time` was `UNKNOWN`, so it landed with a NULL `ts`. Every dated report (`r.ts >= ?`, `strftime(... r.ts ...)`) left it out, while it still counted in the undated sums.

**The fix** is in sessions, `_request_2`: a compaction that ended with no `time.completed` takes its row's own `time_updated` as its `time`. Nothing in usage changed but tests.

**Tests:**
- sessions: `test_a_completed_compaction_ends_at_its_rows_own_time`
- usage: `tests/test_index.py::test_an_opencode_2_compaction_is_dated_by_its_row` (`ts` equals `time_updated / 1000`)
- Both fail at the base reader.

### `-wal` and `-shm`

The sessions README's opening says it "writes nothing in any harness's folder". Its OpenCode roots bullet now adds the one sentence: since the database is in WAL mode, SQLite may leave its `-wal` and `-shm` files beside it after a read. The same bullet says how a copied session reads and counts.

### Runs (this sandbox, Linux, 4 cores, -n 2, as user `checker`)

All runs are at the fix commit, except that the last 2.x patch (the stuck-`m` start) came before the targeted reruns marked "after".
- **sessions, whole plain suite:** 3318 passed, 13 skipped (68 s). The base had 3306, and this pass adds 12 tests. The last patch came after this run; the OpenCode files were rerun after it (next line).
- **sessions, after the last patch:** `test_opencode_2.py`, `test_opencode.py`, `test_read.py` and `test_contract.py`: 200 passed, 1 skipped.
- **sessions, browser tests in Chromium:** part A (the first 15 `test_browser_*.py` files) 306 passed, 2 skipped (492 s). Part B (the other 14 files): 171 passed, 22 skipped (308 s). Both parts match the base's counts.
- **usage, whole plain suite:** 3378 passed, 5 skipped (68 s). After the last patch: `test_index.py -k opencode` 9 passed, and `test_contract.py` 11 passed.
- **usage, browser tests in Chromium:** all 21 `test_browser_*.py` files, 234 passed (582 s).
- **cache, whole plain suite:** 1024 passed, 8 skipped.
- **Other packages' test files that read sessions' OpenCode reader, one package per run:**
  - connector `test_join_read_tools.py`: 6 passed
  - launcher `test_page_resume.py`: 70 passed
  - memory `test_ingest.py`, `test_old_sessions.py`, `test_row_writer.py`: 556 passed
  - rounds `test_settler.py`: 21 passed
- **Red at the base:** with the base `opencode.py` (the new kit kept), 10 of the 12 new sessions tests and both new usage tests fail. No test is red at the fix.
- **Checks on sessions and usage:** `moxi-dev check --only` names, refs, pronouns, machine, times and starts each exit 0. `--only lint` exits 0. ruff passes on every touched file.
- **`moxi-dev check --static`** at `b0db25828b5a`, with this report moved out of the tree: exit 0. Tags, refs, names, ruff, release, pronouns, machine, times, reads and starts all pass. It counted "packages: none" against the local `main`.
- **The same check with this report in the tree:** it fails tags and machine on the report alone. The report cites the finding ids, as the brief asks, and the paths of the test user's home. This is for the lead, since the report sits at the tip.
- **Timed tests:** none was added or changed, so the five repeats don't apply.

### Decisions

1. The `at` table of a content item is `session_message.content` (above). Weight: minor.
2. An ordinary 2.x id is `msg_` plus letters and digits with no other underscore. Anything else counts in a fork group. Weight: minor. If a later OpenCode mints ordinary ids with an underscore, they would be counted as fork groups: always found, at the cost of a re-read.
3. The ordinary ids are split in Python, from one id scan per read that reads, since the authorizer allows no `GLOB`, `LIKE` or `length`. Its cost is of the order of the 1.x `count(*)` over the id index. Weight: minor.
4. A store the cursor read that is gone counts its rows as `gone`. Weight: minor. It forecloses nothing: a caller reads the whole database again.
5. Without the skills the brief names (module-shaping, commit): `Mark.forks` is a new field with a default, and `Cursor`'s JSON keeps its keys. It is optional in `Mark.from_dict`, and a bad value makes the cursor untrusted. No public name was added to an api. The kit gained the method `copy_of`. The commit has no Commit-Check trailer: the prompt asks for none here.

No new restriction or lost capability was shipped. 1.x reads as before.

## The cloud session

**The notes copy.**
- Where: `/home/user/moxi-notes`, beside the checkout. 767M, 36,918 files. How long its clone took can't be told here.
- Read whole, in `notes/designs/opencode-2-host`: `cloud-prompt-oc2-b3-f1-fix.md`, `cloud-brief-oc2-b3-f1-fix.md`, `lead-finding-b3-l23.md`, `b3-build.md`, `live-b3-oc2-b3-live.md` and `verify-b3-oc2-b3-vb1.md`.
- Read in part: `openapi-2.7.0.json`, five schemas of the assistant content, picked out with a script.
- Not read, though the finding cites it: `lead-notes.md`. The brief's text was enough.
- **Not in the copy:** the helper scripts under the lead's tmp folder (`vm-suite.sh`, `vm-static.sh`, `mini2-turn.sh`), the comms messages and logs the brief cites, and the commit and module-shaping skills. The prompt says the scripts are absent here, and the brief's text was enough for the rest. CONTRIBUTING.md was read in place of the skills.

**What this session could not do that a builder on the lead's computer does.**
- The rounds commands (claim, next, check, merge-target, finish, switch): there is no round store here.
- Runs on mini-2 (Windows), mac-1 (macOS), mini-1 and mac1-vm, and `moxi remote run`.
- The commit step (`moxi repo rules` and its Commit-Check trailer).
- The skills named.
- Starting OpenCode, for the L20 look at a real fork's rows.
- Firefox and WebKit runs, a render set, and a look at a render test's picture.

**What was installed or worked around, with its cost.**
- uv's native-tls, the `checker` user, uv and the CA bundle copied, safe.directory and tini through apt: about 1 min.
- `uv sync --locked --all-packages --all-extras` as `checker`: about 2 min, in the background.
- Chromium: Playwright asked for revision 1248. The preinstalled 1243 (and its headless shell and ffmpeg) were symlinked under the test user's `~/.cache/ms-playwright`: about 1 min.
- Runs past 10 min went to the background, with logs in the test user's home.
- A cleanup `rm -rf` of a test temp root, named through a command substitution, was refused by a safety check. It was run again with the literal path.

**Times (UTC).** First command 13:11:17. Last push: the report commit, about 14:15. About 45 min of the wall time were test and check runs.

**Tokens** (this session's transcript, the newest `.jsonl` under `/root/.claude/projects/-home-user/`, each assistant message id once, taken 14:12:57 UTC):
- input_tokens 185
- cache_read_input_tokens 16,211,927
- cache_creation_input_tokens 199,111
- output_tokens 74,119
- 98 requests

## Hand-in

state: done
left: the look at a real OpenCode 2.7.0 store of the columns `time_created` and `time_updated` a fork's copies carry, after a first and a second fork, and the copies' real id shape (L20, step 1). It needs OpenCode started on a scratch home: `opencode serve`, `POST /api/session/{id}/fork` twice, then `SELECT id, seq, time_created, time_updated FROM session_message WHERE session_id IN (<the forks>)`.
owed: Windows run, on mini-2: `moxi remote run mini-2 -- uv run --locked python -m pytest packages/sessions/tests/test_opencode_2.py packages/sessions/tests/test_opencode.py packages/sessions/tests/test_read.py -n 2`, then `moxi remote run mini-2 -- uv run --locked python -m pytest packages/usage/tests/test_index.py -n 2`
owed: macOS run, on mac-1: the same two commands with `mac-1` in place of `mini-2`
owed: sessions' and usage's browser tests in Firefox and WebKit: `uv run --locked python -m pytest packages/sessions -m browser --browser firefox --browser webkit -n 2`, and the same for `packages/usage`
owed: the render set at the tip (no page changed in this pass)
owed: `moxi rounds check moxi/opencode-2-host B3 --wait` at the tip, by the lead or the queue

Changed test files for the Windows and macOS runs:
- sessions: `tests/test_opencode_2.py`
- usage: `tests/test_index.py`

All four findings are fixed on `claude/cloud-build-oc2-b3-f1`. The re-check reads the diff against `6926b48087` (the same files as `dec24d3a82`).
