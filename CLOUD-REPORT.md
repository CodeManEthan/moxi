# Build report: launch-end-kept, B1

Branch `claude/cloud-build-lek-b1`, from the base f621d796121235551e8f5f9aa79fc283b11cc64b. One package: packages/launcher. packages/turns, packages/comms and packages/moxi are not touched.

## Slice 1 (B1): a waiter's end is written also after a locked launch log

Commits:

- `54dd53ee7` launcher: a waiter writes its run's end also after a busy launch log
- `e695e1a8f` launcher: the waiter shows the end it could not write through moxi.times (the fix the static check's times step asked for, below)

### What changed

- `waiter.py`
  - `keep_end(conn, request_id, write, *, what, reopen)` is the one helper for an end that must not be lost. It runs `write(conn)` in one write transaction (`store.writing`). On `store.Busy` it tries again every `END_RETRY_S` (1 s), for up to `END_WRITE_S` (600 s). When the connection can't be used (closed, or stuck in a transaction it can't roll back, `_usable`), it opens a fresh one through `reopen` and closes it afterwards. Past the bound it raises `EndUnwritten`, whose text is the one line. Any other error goes up as it does today.
  - `write_end(conn, request_id, detail, *, reopen)`: the `ended` event through `keep_end`. Inside the same transaction it first reads whether an `ended` event is already there. If one is, it writes nothing and returns that event's detail.
  - `_end_failed`: the `failed`/`spawn-failed` end of a harness the waiter couldn't start (cap refused or not made, spawn `OSError`), through `keep_end`, at the time it failed. A row another process already ended `failed` is left alone. `begin` uses it in place of its two `targets.fail` calls and takes `reopen`.
  - `follow` takes `reopen` and writes its end through `write_end`. The `at` is still `ended_at`, read when the harness was seen ended, before any try. Every other field is built as before.
  - `run` gives `begin` and `follow` a `reopen` (`store.connect(db)`). It catches `EndUnwritten`, says the line in the run log (`say`, which prints to the waiter's output, the run log) and returns `UNWRITTEN` (`exits.TEMPFAIL`, 75). `after` runs through `after_end`: a `store.Busy` there leaves the written end in place, says one line ("its settling is left to the next tick") and the waiter exits 0.
  - New public names, in sorted order in `__all__`: `END_RETRY_S`, `END_WRITE_S`, `EndUnwritten`, `UNWRITTEN`, `after_end`, `keep_end`, `say`, `write_end`. Module test hooks: `_monotonic`, `_pause`. The module docstring gains one paragraph on the rule.
- `tick.py` (slot waiter): `follow_slot` builds a `reopen` and writes every end through `waiter.write_end`. That covers `_write_slot_end`, `end_at_stop`, and `end_at_bound` when `by == waiter.WAITER`. The tick's own `end_at_bound` (by `tick`) still writes with a plain `store.add_event`, unchanged. `follow_slot` catches `EndUnwritten` (one line, exit `UNWRITTEN`), and its `after` goes through `waiter.after_end`.
- `targets.py`: `fail` takes `at=` (default now, as before) for its row move and its `start-failed` event, so a waiter's late write keeps the time the start failed.
- `README.md` (the headless target's paragraph) and `CHANGELOG.md` (Unreleased): one entry each.

### The bound: 600 s

While the waiter tries, it lives, so `tick.end_of` reads the run as running (`waiter_alive`) and the tick's bound end (`not waiter_alive(row)`) leaves it to the waiter. A long bound therefore only makes a job read as running a little longer. Giving up makes a finished run read as lost and run again. Ten minutes is ten times `tick.SETTLE_WAIT_S`, the minute a waiter waits for the queue's lock, and it outlasts a copy of the log. It is still short enough that the job is free before a person would think it stuck. The reason is written at `END_WRITE_S` in the code too.

### The end is written once

- A try that raised Busy wrote nothing. Every launch-log write goes through `moxi.store.transaction`, which begins with `BEGIN IMMEDIATE`. A Busy on that BEGIN means no lock was taken and nothing was written. A Busy on the COMMIT is rolled back (`if conn.in_transaction: ROLLBACK`) before it is raised. `store._writing` turns either into `Busy`, so no half-written end can stay behind. The `ended` insert is one statement in that one transaction.
- If a second waiter or a tick wrote an end meanwhile, `write_end` reads for an `ended` event inside its own write transaction, holding the lock. If one is there it writes none and hands that one's detail to `after`. So two `ended` events can't come from a waiter's retry. Test: `test_an_end_another_wrote_during_the_wait_is_not_written_twice`. For a spawn failure, a row already `failed` (for example the headless target's own `TimeoutError` fail after `START_S`) gets no second `start-failed`.

### What the wait costs, and shutdown

- While it waits, the waiter process stays alive, with its open run log (its stdout) and its one connection. A harness that ran in a job scope keeps that scope open: the scope is bound to the waiter, and the harness in it has already ended. The waiter tries one `BEGIN IMMEDIATE` a second, and each try waits up to the connection's 5 s busy timeout. That comes to about 100 tries in the 600 s, each a blocked SQLite lock wait, not a busy loop.
- If the machine shuts down, or a person ends the waiter while it waits, the waiter dies with nothing written. That is exactly today's state: the harness is gone, the waiter is gone, there is no end, and the next tick reads the run as lost. Nothing worse can happen, because a failed try wrote nothing (above).
- An update of the install meanwhile: the running waiter keeps the code it started with. A fresh connection onto a log a newer launcher has moved on raises `StoreTooNew`, which is not Busy, so it goes up as today.

### Readers looked at

- `tick.end_of` reads the `ended` event first, then a live harness, then a live recorded waiter (None, so running). So a waiter that lives while it retries keeps its run from reading as lost. No reader needed changing.
- `settle` is reached only once `end_of` gives an end.
- In the tick's own bound end (tick.py `bound = end is None and past_bound(row) and not waiter_alive(row)`), a live waiter is left to write its own end.
- `listing` and `scratch` read `waiter_alive` the same way.
- Test: `test_a_tick_while_the_waiter_waits_on_a_busy_log_leaves_the_run_running`.

### Tests (all new; no older assertion changed)

In `packages/launcher/tests/test_waiter.py`. "Red" means run against the base code with the source change stashed and the two test hooks set with `raising=False`, so the failure shown is the real one:

| test | before | after |
|---|---|---|
| `test_an_end_the_log_is_busy_for_is_written_once_the_lock_is_let_go`: lock held past the busy timeout and let go at the second pause; one `ended`, status 3, `at` before the lock was let go | red (`store.Busy`) | green |
| `test_an_end_another_wrote_during_the_wait_is_not_written_twice` | red (`store.Busy`) | green |
| `test_a_connection_that_cant_be_used_is_left_for_a_fresh_one` | red (no `reopen`) | green |
| `test_an_end_the_log_stays_busy_for_past_the_bound_is_said_in_one_line`: one line naming the run, "not written" and "status 3"; no `ended`; exit `UNWRITTEN`; no traceback | red (`END_WRITE_S` missing; at base the waiter dies with `Busy`) | green |
| `test_only_a_busy_log_is_tried_again`: a full disk is raised at once, one try, no pause | green (today it isn't retried either) | green |
| `test_a_harness_the_waiter_cannot_start_is_written_failed_after_a_busy_log` | red (`store.Busy`) | green |
| `test_a_run_cut_at_its_bound_is_written_after_a_busy_log`: the wall-clock end | red (`store.Busy`) | green |
| `test_a_busy_log_after_the_end_leaves_the_end_written` | red (`Busy` goes up from `after`) | green |

In `packages/launcher/tests/test_tick.py`:

| test | before | after |
|---|---|---|
| `test_a_tick_while_the_waiter_waits_on_a_busy_log_leaves_the_run_running`: a real tick between two tries gives exit 0, job `running`, one run, `end_of` None; then the end settles the run with status 0, not `lost` | red (`store.Busy`) | green |
| `test_a_slot_runs_waiter_writes_its_end_at_its_bound_after_a_busy_log`: slot waiter, wall clock, lock held after the tree end; one `ended` (`wall-clock`, `slot`), settled `continuing`, `cut-off (wall-clock)` | red (`store.Busy`) | green |

None of these has a fixed wait. The lock is a second SQLite connection holding `BEGIN IMMEDIATE`. The waiter's connections get a 0.05 s busy timeout, so it meets the lock at once. The waiter's pause is replaced, and the lock is let go (or a tick run) at a counted pause. The bound is passed with a fake `_monotonic` clock. Nothing in them is POSIX-only.

### Runs (this cloud sandbox, Linux, 4 cores)

- New tests, 5 repeats at -n 2, from both files (`-k "busy or bound_is_said or only_a_busy or cant_be_used or not_written_twice"`): 13 passed each time (5.6 s, 4.6 s, 4.4 s, 4.8 s, 5.6 s).
- `test_waiter.py` whole, after the second commit: 24 passed.
- Whole launcher suite, `uv run --locked python -m pytest packages/launcher -q -n 2`, at `54dd53ee7`'s tree: **15137 passed, 14 skipped** in 1365.7 s. The second commit changed one line's text in `waiter.py`; `test_waiter.py` was run again for it, the suite was not.
- Launcher browser tests in Chromium (`-m browser`): one file per run, -n 2, each run bounded at 1500 s, 15:20 to 16:42 UTC: **607 passed, 0 failed** over the 38 files that hold browser tests (`test_suite_groups.py` holds none and selected nothing). A first try of 20 files in one run reached its 25-minute bound at 58% with no failure, and was run again file by file. The slice changes no page, so no render test is added.
- `uv run --locked moxi-dev check --only names packages/launcher`: first run 6 MX3 findings in my new tests (connections named `locker`, `reader`, `mine`), renamed `lock_conn`, `read_conn`, `waiter_conn`; then pass.
- ruff on the touched files: pass.
- `uv run --locked moxi-dev check --static`: the first run failed one step, `times` (waiter.py: the stamp shown in the unwritten line). Fixed in `e695e1a8f` with `moxi.times.moment`. The second run: tags, refs, names, ruff, release, pronouns, machine, times, reads and starts all pass, exit 0.
- `uv run --locked moxi-dev check --only lint` (all packages, import rules and deptry): pass, exit 0.

### What the next builder must know

- The uncapped `begin` spawns the harness inside the launch log's write transaction (`with store._writing(conn)`), as before. A log that is busy at the start, before the harness is spawned, still makes the waiter die with `Busy`. Then the headless target fails the row itself after `START_S`. That is a start, not an end, and it is left as it was. The same holds for the `started` write (`mark_started`) of a capped start. Both are outside the scope's ends.
- The tick's own wall-clock end (`end_at_bound` with `by="tick"`) writes as before: a tick never waits ten minutes on the log.

## Decisions the scope left open

1. **The bound, 600 s, retried every 1 s.** Weight: low. Forecloses nothing: it is a constant (`END_WRITE_S`), not a setting, so there is no switch.
2. **The exit code past the bound is 75 (`exits.TEMPFAIL`, the code `store.Busy` already carries).** It differs from 0 (ended) and 1 (couldn't start). Weight: low.
3. **A busy log in `after` (the queue's settle) is said in one line and the waiter exits 0.** The end is written, and the next tick settles from it. Only `store.Busy` is caught there; every other error goes up as today. Weight: low.
4. **The fresh connection is opened only when the old one can't be used.** That means closed, or stuck in a transaction a rollback can't end; a plain Busy rolls back cleanly and the same connection is used again. Weight: low.
5. **`targets.fail` takes `at=`** so a late spawn-failed write keeps its time. It is a new keyword with the old default, and no caller changes. Weight: low.
6. **The slot waiter writes through the helper only when `by == waiter.WAITER`.** The tick's path is unchanged, so no new restriction and no lost capability. Weight: low.

No switch was added, and nothing needs deploying after it lands.

## The cloud session

- The notes copy was at /home/user/moxi-notes, beside the moxi checkout: 835M, 39724 files. I can't tell how long its clone took (it was there before my first command).
- I read, from notes/designs/launch-end-kept: cloud-prompt-b1.md, brief-b1-build-1.md, base-b1-1.md, note-b1.md, scope.md, lead-notes.md, slices-b1.txt, round-note.md, queue-lek-b1-vb1.md (the checker's brief), and shown.md (its table, part 2, appendix B and method notes).
- Files I was sent to that were not there: none were missing. There is no b1-build.md, which is expected for a first build; this file stands in for it. The brief names a design.md, and the cloud prompt says there is none and scope.md is the whole scope.
- What this session could not do that a builder on the lead's computer does:
  - the rounds commands (claim, next, check, merge-target, finish, switch): there is no round store here, and no switch was needed;
  - the test machines (mini-2 for Windows, mac-1 for macOS) and `moxi remote run`;
  - the commit step's `moxi repo rules` and its Commit-Check trailer: I committed in the repo's style, ending with [skip ci];
  - the commit and module-shaping skills: I read CONTRIBUTING.md instead. Without the module-shaping skill, I put the new public names in `waiter`, the module that uses them, sorted in `__all__`, with the core untouched;
  - Firefox and WebKit runs, the render set, and looking at a render's picture.
- What I installed or worked around:
  - uv native-tls, the checker user, uv and the CA bundle copied, safe.directory and tini: about 1 min;
  - `uv sync --locked --all-packages --all-extras`: about 1 min, in the background;
  - Playwright 1248 symlinked to the preinstalled Chromium 1243: about 1 min;
  - the browser suite, which needed more than 25 minutes in one run, was split to one file per run: 25 min of the first try lost.
- Times (UTC): first command 13:56:51. Last push: the push of this report, just after 16:45. Of the 2 h 48 min of wall time, about 2 h 15 min went to test and check runs: the suite 23 min, browser 107 min, static checks about 13 min, names check about 4 min, and focused runs and repeats a few minutes.
- My token count, taken at 16:44:54 UTC from /root/.claude/projects/-home-user/43b1ead0-d4fd-569e-82c7-c5a3faada956.jsonl, summed once per message id: input_tokens 177, cache_read_input_tokens 13104114, cache_creation_input_tokens 157690, output_tokens 57195, requests 94.

## Hand-in

state: done
left: none
owed: the changed test files on Windows (mini-2): moxi remote run mini-2 -- uv run --locked --all-packages pytest packages/launcher/tests/test_waiter.py packages/launcher/tests/test_tick.py -n 2 -q -p no:cacheprovider
owed: the changed test files on macOS (mac-1): SSH_AUTH_SOCK=/run/user/1000/ssh-agent.socket moxi remote run --system-temp --env UV_PYTHON=3.12 mac-1 -- uv run --locked --all-packages pytest packages/launcher/tests/test_waiter.py packages/launcher/tests/test_tick.py -n 4 -q -p no:cacheprovider
owed: launcher's browser tests in Firefox and WebKit: uv run --locked python -m pytest packages/launcher -m browser --browser firefox --browser webkit -n 2
owed: the render set at the tip: moxi rounds render moxi/launch-end-kept B1
owed: the scoped check at the tip: moxi rounds check moxi/launch-end-kept B1 --wait

The one slice is built and committed in two commits on claude/cloud-build-lek-b1. The launcher suite and Chromium browser tests are green on Linux. The new tests were red before the change and green after. The lead queues the check and the finish.
