# b1-build: stage B1 of plain-claude-joins, built in a cloud session

Branch `claude/cloud-build-pcj-b1`, base f621d796121235551e8f5f9aa79fc283b11cc64b. All
four slices are built, each committed and pushed with its tests green, in the brief's
order. This file stands in for `b1-build.md` in the round's folder.

Every run below was made in this sandbox (Linux, x86-64, 4 cores, Python 3.12, as the
user `checker`, under `tini` and `timeout`). Nothing ran on katana, mac-1 or mini-2,
and nothing reached a real comms daemon: every test has the rig's daemon in its own
process and the `env` fixture's scratch home.

## S1: the joined claim — commit 1de2c86eb

Built:
- `claimhold.py`: `ClaimHolder` carries `joined`, `pending` and `joined_with`, writes
  them only for a joined claim (a launched session's claim file is unchanged),
  reads them back in `load`, and has `start_joined` and `mark_joined`.
- `claimfile.py`: `joined_key(pid, start)` gives `joined-<pid>-<start>`;
  `is_pending`, `is_joined`, `pending_records`. `held_identity`, `is_live` and
  `adapter_gone` (so `live_records` and `gone_records`) pass over a pending claim.
- `adapters/respawn.py`: `sweep_pending` removes a pending claim whose
  `respawn-<key>.lock` nobody holds, with its claim socket. The daemon's start sweep
  (`Respawner.sweep`) runs it first.
- `adapters/joined.py` (new): `handler_lock_path` and `key_lock`, which makes the threads
  of one process queue for a lock file before the core's `files.lock`.

Tests: `test_joined_claim.py`, 13 at that commit (the key, the claim's fields, a launched
claim without them, the load round trip, the readers passing over a pending claim, the
sweep for a free lock, a held lock, a joined and a launched claim, the daemon's start
sweep, the thread queue and its timeout, the handler lock's place): 13 passed. With
`test_claim_ops.py`, `test_claims.py`, `test_daemon_respawn.py` and
`test_claim_server.py`: 167 passed, 3 skipped. ruff and `moxi-dev check --only names`
pass.

The next slice must know: `files.lock_held` tells a held lock without taking it, and
`key_lock` is the only way to take an adapter's or a handler's lock inside a process
with threads.

## S2: the late adapter — commit 667ddec22

Built, in `adapters/joined.py`:
- `join(name, harness_pid=, harness_start=, session_id=, env=, directors=,
  policy_directors=, project=, steered_by=, lead=, comms=, work_dir=, wait_s=15)` →
  `Answer(state, qualified, reason)`, the state one of `joined`, `already`,
  `other-name`, `at-work`, `refused`, `offline`, `no-answer`, `failed`, `ended`. It
  checks `claude`'s start time, takes the handler's lock (the wait counted in its 15 s),
  answers from a joined claim, answers `at-work` while the adapter's lock is held,
  removes a pending claim whose lock is free, serves a `WordPost`, starts the adapter
  and waits for its word. After a taken `bound` it waits (at most 2 s past the wait,
  `MARK_GRACE_S`) for the claim to be marked joined.
- `WordPost`: a `moxi.ipc` address `word-<random>` served by `wire.Host`, one method
  `word`, which takes one word until the deadline and answers `{"taken": true}` once. It
  closes only once the connection that gave the word has closed, so the answer is out.
- `post_word` and `word_teller`: the adapter's side; `on_taken` marks the claim joined.
- `start_adapter`: `python -I -m moxi_comms.adapters.joined <spec>` through
  `moxi.proc.spawn(detached=True)` in comms' runtime folder. `main` forks on Linux and
  macOS, and the started process leaves; on Windows it doesn't fork.
- `serve_spec`: takes `respawn-<key>.lock` (or says `starting` and ends, touching
  nothing), a handle on `claude` and the start-time check, then builds the session
  (`session_for`) and serves through `session._adapter_process`.
- `joined_with_of`, `adapter_env`: the claim's `joined_with` (project, steered_by, lead,
  comms, work_dir, config_dir, start_text_off, request_id) and the adapter's
  environment, `Session.env` over the endpoint's (scrubbed as a launch scrubs it), with
  `CLAUDE_CONFIG_DIR`, turns' `START_TEXT_OFF_ENV` and the launcher's `REQUEST_ENV` set
  or removed as `joined_with` says.
- `adapters/session.py`: `_adapter_process` takes `tell` (the word other than by pipe),
  `joined_with` and `on_shim`. `adapters/claude_shim.py`: `ClaudeShim(joined_with=...)`
  writes a new claim joined and pending, with the `work_dir` it is given.

Tests, `test_joined_claim.py`, with a stand-in `claude` (a sleeping process), the rig's
daemon and adapters started as the handler starts them:
`test_a_join_binds_the_name_and_lists_it_and_its_claim_is_joined`,
`test_the_end_of_claude_frees_the_name_and_leaves_no_file`,
`test_a_refused_bind_leaves_no_file_and_no_name`,
`test_a_late_bind_leaves_no_file_and_no_name`, `test_two_joins_at_once_leave_one`,
`test_a_retry_while_the_first_still_binds_starts_no_second_adapter`,
`test_an_adapter_that_finds_its_lock_held_says_starting_and_touches_nothing`,
`test_an_adapter_killed_before_its_word_was_taken_leaves_no_name`. The two the lead's
note asks for first (a retry while the first binds, an adapter killed before its word)
were written with the code and are among them. 21 passed. `test_claude_launch.py`,
`test_claude_adapter.py`, `test_claim_adapters.py` and `test_adapter_starts.py`, which
run the launched adapter: 173 passed, 5 skipped. ruff and names pass (names first refused
a second constant for `MOXI_TURNS_START_TEXT_OFF`; it is read from turns now).

The next slice must know: the adapter ends through `claude_adapter.serve`; a leave has to
end that wait.

## S3: leave, and the daemon's respawn — commit 444766772

Built:
- `claimhold.py`: the claim socket's `leave` (`LEAVE_OPS`, `NOT_JOINED`,
  `ClaimHolder.on_leave`, `leave_answer`): answered only to a caller inside the session
  and only for a joined claim that isn't pending, by running the adapter's leave on a
  thread of its own.
- `adapters/claude_adapter.py`: `serve(..., leave=)` ends its wait on the event, then
  lets the name go and removes the claim file; `session._adapter_process` passes it and
  removes the session folder and socket after a leave too.
- `adapters/joined.py`: `leave(harness_pid=, harness_start=, wait_s=15)` → `left`,
  `not-joined`, `at-work` or `failed`, as section 3 and 8 say: the handler's lock held
  until the adapter's lock is free; an adapter already gone has its claim file removed
  under the adapter's lock. `respawn_joined`: the daemon's new adapter for a joined
  claim, started from the claim file with `respawn_env` (the daemon's own environment,
  scrubbed, and the claim's), its word over a `WordPost`.
- `adapters/respawn.py`: `Respawner(start_joined=)`; `replace` starts a joined claim's
  adapter with it and never calls `session_env` for it; `after_drop` and `sweep` replace a
  joined claim's adapter where `WRAPPER_REPLACES` (Windows) too, and leave a launched
  claim to its wrapper as before; `wait_gone` passes over a pending claim.

Tests: in `test_joined_claim.py`,
`test_leave_frees_the_name_and_a_join_right_after_starts_clean`,
`test_leave_when_not_joined_changes_nothing`,
`test_leave_after_the_adapter_is_gone_removes_the_claim_itself`,
`test_a_killed_adapter_is_replaced_at_once_from_its_claim_without_claudes_env` (the
daemon's respawner on with `wrapper_replaces=True`, `respawn.session_env` set to fail,
and the daemon's own environment naming another session and another config folder: the
new adapter binds the same name for the same `claude`, with the same directors,
`joined_with`, working folder, and on Linux and macOS an environment with the claim's
name, socket, config folder and steering),
`test_the_respawn_env_is_the_daemons_scrubbed_with_what_the_claim_says`. In
`test_claim_ops.py`, `test_leave_answers_a_caller_inside_a_joined_session_and_runs_its_leave`,
`test_leave_is_refused_on_a_claim_that_is_not_joined_or_still_pending`, and the list of
ops the socket names. In `test_daemon_respawn.py`,
`test_a_joined_claims_drop_is_replaced_from_its_claim_on_every_system` (both values of
`wrapper_replaces`),
`test_where_the_wrapper_replaces_a_launched_claim_is_still_left_to_it`,
`test_the_start_sweep_replaces_a_gone_joined_adapter_where_wrappers_replace`,
`test_a_pending_joined_claims_drop_starts_nothing`. With `test_claude_launch.py`,
`test_claude_adapter.py` and `test_claims.py`: 321 passed, 6 skipped. ruff and names
pass.

The leave tests use this test process as `claude`, since `leave` is answered only
inside the session and the handler is a child of `claude`.

## S4: docs and the rest of the done line — commit 9a88dd16c

Built: `docs/adapters.md`, a section "A Claude Code session that joins" (the late
adapter, its key, lock, pending claim and word, the handler's lock, a late or refused
bind, the leave, each system, and the daemon's respawn). `docs/protocol.md`: the claim
socket's `leave` and its refusal, the one-use address's `word` and its answers, and
four rows in the data layout (claim file, `respawn-<key>.lock`, `joined-<key>.lock`,
`word-<random>.sock`).

Tests: `test_a_joined_name_is_listed_by_moxi_comms_agents`,
`test_a_retry_while_the_first_adapter_still_binds_answers_that_it_is_at_work` (the
first join's wait runs out while the rig's daemon is held from answering, a second join
finds the first adapter's lock, starts nothing and answers `at-work`; the first adapter
lets the name go when it binds late, and a join after it binds). 2 passed. Each case of
the done line now has a test: binds and lists, refused, late, two at once, retry while
the first binds (S2 with a held lock, S4 with a real adapter), killed before its word,
leave, end of the process, a killed adapter replaced at once with no prompt and without
reading the process's environment.

`moxi-dev check --static`: exit 0 (tags, refs, names, ruff, release, pronouns, machine,
times, reads, starts pass).

## The whole runs, at tip 9a88dd16c

- comms, whole suite without the browser tests, `-n 2`: **9056 passed, 76 skipped** in
  821 s.
- comms' browser tests in Chromium (`-m browser -n 2`, 11 files): **135 passed** in
  470 s, in one part under 25 minutes.
- The five repeats under `-n 2` of the tests that wait on a process, a socket or time
  (`test_joined_claim.py`, `test_claim_ops.py`, `test_daemon_respawn.py`): 132 passed,
  1 skipped, five times out of five (12 to 23 s each).
- `moxi-dev check --only lint packages/comms`: import rules and deptry pass, exit 0.
  `moxi-dev check --static`: exit 0. ruff and names on every file touched: pass.
- At the base: the first whole run started at f621d79 and ran while S1 was written in
  the same tree (and uv rebuilt the editable packages under it), so it is not a clean
  base run: 9009 passed, 76 skipped, 10 failed, all in `test_send_check.py`. That file
  passed whole on its own at S3 (210 passed, 2 skipped) and in the whole run at the tip,
  so none of the 10 is red now; whether they are red at a clean base was not run.
- No page's files changed, so no render test was added.

## Decisions the design left open

1. **`claimfile.py` is a 13th file.** The design names 12 files; the readers that must
   pass over a pending claim (`held_identity`, `is_live`, `adapter_gone`) live in
   `claimfile.py`, so the pending check is there and every reader gets it. Weight:
   minor. Forecloses nothing.
2. **Who clears `pending`.** The adapter clears it as soon as the handler answers that
   its `bound` was taken, and the handler waits for that mark (at most 2 s past its
   15 s) before it says joined; if the adapter dies in between, the claim stays
   pending, the sweep removes it, and the handler answers `failed`. Weight: minor.
   Forecloses nothing; the handler could write the mark itself only by sharing the
   adapter's claim file.
3. **The word's address closes after the answer is out.** `WordPost` waits for the
   connection that gave the word to close (at most 5 s) before it closes, since a close
   right after the take lost the answer. Weight: minor.
4. **`join` is a function with its outcome as a state word, not text.** The texts of
   section 2's table are B4's; `Answer.state` and `reason` carry what B4 needs. The
   directors are passed in already merged (B4 reads `[policy] directors` and
   `--no-policy-directors`). Weight: minor; B4 may rename states.
5. **The joined adapter is started by the core's detached start on every system**, and
   on Linux and macOS forks once more and the started process leaves. A daemon's
   respawn of a joined adapter does not go through `systemd-run --scope` as a launched
   session's does: under a systemd service a daemon restart ends it, and the sweep at
   the daemon's next start replaces it, which section 8 says holds for Linux without
   `systemd-run`. Weight: minor. Forecloses nothing; the scope can be added the way
   `respawn._start` does it.
6. **A joined claim's `leave` refuses a pending claim**, as for any claim that isn't
   joined. Weight: note.
7. **The listener** (`listener.respawn_gone_adapter`) still reads `claude`'s environment
   and so can't replace a joined claim's adapter; it finds joined claims in B2, as the
   fold says. Weight: note, B2's.
8. **No CHANGELOG line.** Until B4 nothing a person sees has changed; B4 adds the line.
   Weight: note.

No deploy step for the lead. No switch was added.

## The cloud session

**The notes copy** was at `/home/user/moxi-notes`, beside the moxi checkout: 837M, 39,841
files (with its `moxi-notes-export.json`). Its clone came with the session, so its time
can't be told. Files read in `notes/designs/plain-claude-joins/`: `cloud-prompt-b1.md`,
`brief-b1-build-1.md`, `note-b1.md`, `lead-notes.md`, `fold-v2.md`, `base-b1-1.md`, and
of `design.md` sections 1 to 3, 8, 10 to 12 and the B1, B2 and B4 stages of section 13.
Files the brief sends to that are not in the copy: none. Earlier stages' build reports:
none exist (B1 is the first). No picture was named.

**What this session could not do** that a builder on the lead's computer does:
- the rounds commands (claim, next, check, merge-target, finish, switch): no round store
  here; no switch was added;
- the test machines: no run on katana, mac-1 or mini-2 (Windows, macOS), and no run
  with the real Claude Code;
- the commit step: no `moxi repo rules`, so no Commit-Check trailer; each message ends
  with `[skip ci]` instead;
- the skills: no commit skill and no module-shaping skill. From CONTRIBUTING.md:
  `adapters/joined.py` is a module of its own because the joined adapter is new public
  surface inside comms only; nothing was added to comms' API or to the core, the names
  follow CONTRIBUTING's rules (units on durations, `_ENV` constants, `on_` callbacks,
  verbs for writers), and the `__all__` lists added to are kept sorted;
- Firefox and WebKit runs, a render set, and a look at any picture.

**Installed or worked around**, each in the sandbox's setup minute unless said:
`/etc/uv/uv.toml` with `native-tls = true`; the user `checker`, `uv` in
`/usr/local/bin`, the CA bundle; `tini` from apt (under a minute); `uv sync --locked`
(about a minute); Chromium linked as Playwright's revision 1248 to the preinstalled 1243
under `/home/checker/.cache/ms-playwright` (a minute). The first baseline run overlapped
the build of S1, and a few short test runs overlapped it too, against the one-run rule:
said so here, and the whole runs at the tip were made one at a time.

**Times (UTC):** first command 16:49:31; last push 17:43. Test and check runs took about
45 minutes of the wall time (two whole suites of about 14 minutes each, the browser run
of 8, the static and lint checks of about 5, and short runs).

**Tokens**, summed once per message id over this session's transcript
(`/root/.claude/projects/-home-user/<session>.jsonl`), taken at 17:43 UTC:
input_tokens 200, cache_read_input_tokens 19,015,005, cache_creation_input_tokens
223,260, output_tokens 81,092, requests 106.

## Hand-in

state: done
left: none
owed: the whole done line on macOS, on mac-1: `uv run --locked python -m pytest packages/comms/tests/test_joined_claim.py packages/comms/tests/test_daemon_respawn.py packages/comms/tests/test_claim_ops.py -n 2`, then the comms suite `uv run --locked python -m pytest packages/comms/tests -n 2`
owed: the same two runs on Windows, on mini-2 (PowerShell, same commands); the join's adapter there is started detached and is not forked, which only this run shows
owed: the same two runs on katana, the lead's computer
owed: comms' browser tests in Firefox and WebKit: `uv run --locked python -m pytest packages/comms/tests -m browser --browser firefox --browser webkit -n 2`
owed: `moxi rounds check moxi/plain-claude-joins B1 --wait` at the tip, by the lead or the queue

All four slices are built and pushed: S1 1de2c86eb, S2 667ddec22, S3 444766772, S4
9a88dd16c. Nothing is uncommitted but this report. The build's finish is the lead's to
queue; the builder hands in.
