## Fix pass (opq-b7-f1)

Base: the first builder's tip c114ef30e8 on `claude/cloud-build-opq-b7` (the same files
as 182ca10d66 on chat-delivery-record). **No merge**: the lead's note says not to merge
main, so none was made; nothing of main came in. Fix commit: a147fcf8b, on
`claude/cloud-build-opq-b7-f1`. Files: `packages/comms/src/moxi_comms/chat_activity.py`,
`packages/comms/src/moxi_comms/api/__init__.py` (docstrings and one field),
`packages/comms/README.md` (one sentence), `packages/comms/tests/test_question_delivery.py`.
None of main's four moved files (README.md aside, asks.py, sending.py, tests/test_asks.py)
was touched but the README, where one sentence of the chat's record paragraph changed.

- **L67** (fixed). The record keeps a new field, `last_started`: each identity's completed
  call with the highest `start_seq`, in `completed`'s form, dead calls included. A call's
  end, and the clearing of a dead call, update `completed` when its `seq` is later and
  `last_started` when its `start_seq` is later. `Snapshot.last_started` and
  `ChatActivity.last_started` give it (the last field of each, so positional use is
  unchanged); interface 16 stays. A record without the field reads it from `completed`
  (the best known), and its next write stores it. Its bound is the same as `completed`'s:
  one row per identity. Docstrings of the module, `Snapshot`, `call_ended`,
  `ChatActivity`, `chat_activity` and the api list say it; the README sentence too.
  Tests: `test_a_call_that_started_after_a_receipt_stays_seen_when_an_older_one_ends_later`
  (the report's probe: X starts, a receipt, Y starts and ends, X ends; the proof is Y,
  through `activity.read` and `api.chat_activity`),
  `test_a_record_written_before_last_started_reads_it_from_completed`,
  `test_a_dead_call_that_started_last_is_the_last_started_one`. The record's key-set pin,
  `test_the_record_holds_ids_names_and_times_never_text`, gains `last_started`.
- **L68** (fixed). Chosen: a later write removes the files of generations that no longer
  run and have no call in the record, rather than a removal at the process's normal end,
  because an end-of-process removal never runs for a process that is killed or crashes,
  so the folder would still grow with those; the sweep covers both, and the old dead-call
  removal is folded into it. Each write, after the record's lock is let go, lists
  `generations/` and, for each file that no call in the record names and that is not this
  process's own, takes its lock at once (`timeout_s=0`) and removes it while holding it; a
  held lock (a live process) is skipped, so no live process's file goes and no live call
  reads as dead. A process that starts at that moment is safe: `generation` takes its lock
  and then checks its file still exists; a name whose file was removed before the lock
  was taken, or whose lock is held at that instant (a sweep), is given up for a new random
  name, at most `GENERATION_TRIES` (5) names. On Windows, where a held file can't be
  removed, the removal is tried again once the sweep's hold is let go, and fails while
  anyone has the file open, the new process included. A removal that fails is no error and
  is left for a later write.
  Tests: `test_processes_that_end_normally_leave_no_file_behind_them` (six child processes
  one after another: only the last one's file is left, and none after the next write),
  `test_a_running_process_keeps_its_file_and_its_calls_stay_live` (an idle child and one in
  a call keep their files and the call stays live through three writes; both files go once
  they end), `test_a_generation_taken_by_another_or_removed_before_its_lock_takes_a_new_name`.
- **L69** (fixed). `_load` reads `activity.json` through `files.windows_retry`, so on Windows
  a `PermissionError` during another process's replace is waited out for `REPLACE_RETRY`;
  one that lasts is raised as before, and elsewhere one read is made. Tests (with
  `files._WINDOWS` set, so they run on every system):
  `test_a_read_refused_once_by_another_process_replace_is_tried_again` (through
  `api.chat_activity`), `test_a_read_refused_for_good_still_raises`.

All nine new tests fail at the base and pass at the fix (run both ways here). L70, L71 and
M1 to M10 stand as built. No setting or switch came in, so none is recorded; no deploy step.
No Citations rows moved: none of the findings is cited in a design row I could find, and
the fix changes no ruling.

Without the skills (module-shaping, commit): I followed CONTRIBUTING.md: the `folder`
bindings the names check refused are named `generations_dir`; the new constant
`GENERATION_TRIES` went into `__all__` in sorted order; no new name carries a unit; the
CHANGELOG's Unreleased bullet already covers the record and was left as it is.

Runs, all on this cloud machine (Linux, 4 cores), at a147fcf8b, `-n 2`:
- `packages/comms/tests/test_question_delivery.py`: 26 passed; at the base with the new
  tests, 9 failed and 17 passed.
- five repeats of `test_question_delivery.py` (its tests wait on child processes and
  locks): 26 passed each time.
- `test_api.py`, `test_contract.py`, `test_store.py`: 150 passed.
- comms whole suite: **8947 passed, 76 skipped**, 13:05 (the first builder's tip: 8939
  passed, 76 skipped; the 8 more are this pass's, one test being changed in place).
- comms browser tests in Chromium, `-m browser`: **135 passed**, 7:34.
- `moxi-dev check --static`: tags, refs, names, ruff, release, pronouns, times, reads,
  starts pass; machine failed only on the first builder's CLOUD-REPORT.md (a home path),
  which this report replaces; nothing in the code. `moxi-dev check --only lint
  packages/comms`: sync pass, lint pass. `--only names packages/comms`: exit 0.
No red test anywhere.

## The cloud session

- **The notes copy**: beside the moxi checkout, 760M and 36601 files outside `.git`. Its
  clone time can't be told from here (it was there at the first command). Read: in
  `notes/designs/operator-questions/`, `cloud-prompt-opq-b7-f1-fix.md`,
  `cloud-brief-opq-b7-f1-fix.md`, `verify-b7-opq-b7-vb1.md` (whole) and `b7-build.md`
  (its later part: decisions, runs, hand-in). Every file I was sent to was there.
- **What this session could not do** that a builder on the lead's computer does:
  - the rounds commands (claim, next, check, merge-target, finish, switch): no round store;
  - the commit step's `moxi repo rules` and its Commit-Check trailer: no trailers, `[skip ci]` last;
  - Windows (mini-2) and macOS (mac-1) runs, mini-1 and mac1-vm, and the moxi remote run;
  - Firefox and WebKit runs, a render set, a look at a render test's picture;
  - skills: none was here; CONTRIBUTING.md stood in for them.
- **Installed or worked around**: uv's native-tls config (seconds); the `checker` user,
  uv and the CA bundle copied, the checkout given to it before each run (seconds); tini
  from apt (about 1 min); Playwright's Chromium revision 1248 symlinked to the preinstalled
  1243 (a minute; it ran). Waits of more than two minutes were moved to the background by
  the harness; I stopped those stray sleep shells and used shorter ones.
- **Times (UTC)**: first command 09:17:59; fix pushed 09:26; last push about 09:54 (this
  report). Test and check runs took about 27 of those 36 minutes (whole suite 13 min,
  browser 7.6 min, static and lint 4 min, the file runs and repeats 2 min).
- **Token count**, taken 09:52 UTC from this session's transcript, summed once per message
  id: input_tokens 90, cache_read_input_tokens 4514050, cache_creation_input_tokens
  91982, output_tokens 25982, requests 47.

## Hand-in

state: done
left: none
owed: Windows run on mini-2 of the changed test files: `uv run --locked python -m pytest packages/comms/tests/test_question_delivery.py packages/comms/tests/test_api.py packages/comms/tests/test_contract.py -n 2` (the generation sweep matters most there: a held or open file can't be removed, and the sweep's second try after its hold)
owed: macOS run on mac-1 of the same command
owed: comms' browser tests in Firefox and WebKit, as the lead's computer runs them (`moxi-dev check --package comms` with its browser matrix); no page file changed, so no render set is owed
owed: the scoped check at the tip, `moxi rounds check moxi/operator-questions B7 --wait`, then the finish the lead queues

L67, L68 and L69 are fixed in one commit, a147fcf8b, pushed with its tests green. Nothing
is uncommitted.
