## Fix pass (pcj-b1-f1)

Branch `claude/cloud-build-pcj-b1-f1`, from 80514b40d5 (the first cloud builder's tip;
the same files as dd771a9aa4 on the lead's computer). Fix commit a81dc5805. No merge:
the brief says no merge of main, so main was neither fetched nor merged.

### L14 (minor): fixed

What changed, all in `packages/comms`:

- `adapters/joined.py`. `join` used to wait for the claim's mark until
  `deadline + MARK_GRACE_S` and answer `failed` if it was late. Now `_settled` decides,
  from the adapter's lock (`respawn-<key>.lock`) and the claim:
  - claim marked joined: `joined`;
  - claim pending and the lock held: the join isn't over, so it keeps waiting and sends
    no `failed`;
  - lock free with the claim still pending or gone: `failed`. The pending claim and its
    socket are removed under the adapter's lock, and the name went with the adapter's
    connection.

  If the adapter still holds its lock at `deadline + MARK_WAIT_S` (30 s, new; it
  replaces `MARK_GRACE_S`), the answer is `at-work`, "still at work", never `failed`. A
  second join then finds what is true.
- `adapters/joined.py`, `word_teller`. If `on_taken` (the mark) raises, it is logged and
  `say` answers False. `serve` then takes the existing "BOUND undelivered" branch: it
  lets the name go and removes the claim file, and `_adapter_process` removes the
  session folder and claim socket, as when a word goes untaken. So the adapter no longer
  lives on bound with a pending claim that `leave` refuses. The handler then sees the
  lock free and answers `failed`.
- `claimhold.py`, `mark_joined`. A save that raises puts `pending` back and raises, so
  the holder in memory never counts as joined when its file doesn't.
- `docs/adapters.md`. One paragraph says what decides a join's answer once `bound` is
  taken.

A launched session is untouched. `_settled` runs only in `join`, `word_teller` is used
only by the joined adapter, and `mark_joined` only acts when `joined and pending`.

**Every place in the join where a time limit runs out and an answer follows**, and what
each answer is decided from:

1. **The handler's lock** (`joined-<key>.lock`, waited for within `wait_s`). When the
   wait runs out the answer is `at-work`. It is decided by that lock being held: another
   join or leave of the same `claude` is in progress. Unchanged.
2. **The word's wait** (`WordPost.wait`, until the deadline). If no word came, the
   answer is `no-answer`, "nothing was changed". It is decided by the post, not by the
   wait: the post closes under its own lock, so no word can be taken after that. A late
   adapter's `post_word` reads `taken: false`, and the adapter lets the name go and
   removes its files. Unchanged.
3. **After a taken word, up to `POST_WAIT_S`**, the post waits for the giver's connection
   to close before it closes. The answer follows the word that was taken, not this wait.
   If the "taken" reply doesn't reach the adapter, it reads False and lets go; for a
   `bound`, the handler then answers by point 4. Unchanged.
4. **After a taken `bound`** (`_settled`, the fix). The answer is decided by the claim
   and the adapter's lock, as listed above. The only time limit is the one at
   `deadline + MARK_WAIT_S`, and it answers `at-work`, which is true while the lock is
   held.
5. **The adapter's own `post_word`** (connect and call, `POST_WAIT_S`). If it times out,
   the adapter reads its word as untaken and lets go of everything. That answer is
   decided by the adapter, and the handler then answers by point 2 or 4.

`_remove_pending` takes the adapter's lock with `timeout_s=0` and leaves the claim if
the lock is taken in that instant. Under the handler's lock nothing else starts a joined
adapter for a pending claim: the daemon's respawn passes over pending. `leave`'s time
limits are not part of the join and were not changed.

**Tests**, all in `packages/comms/tests/test_joined_claim.py`, the only changed test
file. Each is red at 80514b40d5's source and green with the fix:

- `test_a_stalled_adapter_between_taken_and_marked_answers_as_it_ends_up[marked]`. The
  adapter is held between "taken" and "marked", and the handler's clock is moved past
  its wait. The join answers `joined` once the adapter marks. At the base it answered
  `failed`.
- `test_a_stalled_adapter_between_taken_and_marked_answers_as_it_ends_up[past-every-wait]`.
  The clock is moved past every wait while the adapter still holds its lock. The answer
  is `at-work`, and a join after the mark answers `already`. At the base it answered
  `failed`.
- `test_an_adapter_killed_between_taken_and_marked_answers_failed_and_leaves_no_name`.
  The answer is `failed`, with no claim file, no lock, no name and nothing to replace.
  At the base the pending claim stayed.
- `test_a_marking_save_that_raises_leaves_nothing_behind`. The answer is `failed`, with
  no claim file, no name, no session folder and no claim socket. At the base the claim
  stayed pending.

The hold uses no fixed wait. A stand-in for `start_adapter` runs the real adapter
(`joined.main`) with `ClaimHolder.mark_joined` replaced: it connects to a
`multiprocessing.connection` listener the test owns, sends its pid and marks only when
the test sends "go". In raise mode, `claimfile.write` raises for a joined, non-pending
record instead. The adapter's own stdio goes nowhere, so a pipe on stdout could not be
used. The clock is a stand-in for `joined.time` that the test moves ahead. The test
releases only after the handler has read that clock twice since the move, so the old
code had already answered by then.

**Citations moved:** none.

**New tip:** a81dc5805 (the fix). This report is the commit after it.

### Runs (this sandbox: Linux x86-64, 4 cores, Python 3.12, user `checker`, tini and timeout)

- The new tests at the base source (80514b40d5's `src`, the new test file): 4 failed,
  as above. With the fix: 4 passed.
- `test_joined_claim.py`, `test_daemon_respawn.py` and `test_claim_ops.py`, `-n 2`:
  136 passed, 1 skipped. Then five repeats under `-n 2`: 136 passed, 1 skipped, five out
  of five (15.6 to 16.2 s each).
- comms, the whole suite without browser tests, `-n 2`: **9056 passed, 76 skipped, 4
  failed** in 1048 s. The 4 are
  `test_attributed_read.py::test_the_read_answers_no_more_than_history_already_shows[mock]`
  and `[local]`, `test_times.py::test_held_and_frame_times_use_the_settings` and
  `test_times.py::test_history_helpers_use_the_settings`. They are **red at the base as
  well** (the two files with 80514b40d5's source: 4 failed, 37 passed). They expect
  "Nov 8 7:33:09 PM" and get "2026-11-08 7:33:09 PM": they depend on today's date
  (2026-12-31), not on this diff, which touches no time formatting.
- comms browser tests in Chromium, `-m browser -n 2`, in two parts:
  - part 1 (home_desk, home_mail, launch_facts, page, project_facts): 88 passed, 4
    failed in 519 s;
  - part 2 (project_leads, roster, roster_without_cache, send_block, session_where,
    words): 43 passed in 195 s.

  The 4 are `test_browser_page.py::test_the_roster_is_one_table_with_marks_and_the_notices_are_framed[12-hour-local]`
  and `[24-hour-local]`, and
  `test_browser_page.py::test_earlier_today_and_before_today_add_their_messages[12-hour-local]`
  and `[24-hour-local]`. They are **red at the base as well** (the same four with
  80514b40d5's packages: 4 failed). They read a date line ("back to Thu 2026-12-31")
  and depend on today's date. The first builder's run on another day passed all 135.
- `tests/test_contract.py` ran inside the whole suite and passed.
- ruff on the three touched Python files: pass. `moxi-dev check --only names
  packages/comms`: pass.
- `moxi-dev check --static` at a81dc5805: exit 1. Only `machine` failed, on one line of the first builder's `CLOUD-REPORT.md` (a home-folder path), which this report replaces. tags, refs, names, ruff, release, pronouns, times, reads and starts pass. This report names no home folder.
- `moxi-dev check --only lint packages/comms`: import rules and deptry pass, exit 0.

### Decisions

- `MARK_WAIT_S = 30` s past the join's own 15 s: this is the "past every sensible wait"
  after which a join that still holds its lock answers `at-work`. Weight: minor. It
  forecloses nothing, and B4 words the text.
- `MARK_GRACE_S` is removed from `adapters.joined`'s `__all__` and replaced by
  `MARK_WAIT_S`. Nothing outside the module used it. Weight: note.
- No new restriction and no lost capability. No switch, no deploy step.

## The cloud session

**The notes copy** was at `../moxi-notes`, beside the moxi checkout: 840M,
39,950 files (its `moxi-notes-export.json` included). Its clone came with the session,
so its time can't be told. Files read, in `notes/designs/plain-claude-joins/`:

- `cloud-prompt-pcj-b1-f1-fix.md`
- `cloud-brief-pcj-b1-f1-fix.md`
- `verify-b1-pcj-b1-vb1.md`, whole
- `b1-build.md`

Files I was sent to that are not in the copy: none were needed beyond these. The lead's
comms messages and the helper scripts under the lead's own folders that the brief names
are not here, and I went on from the brief's text. Not read: `design.md`'s section 3,
which the brief cites. The rule the lead's note quotes from it ("what a join leaves
behind is decided by the adapter and its claim, never by how long somebody waited")
was enough for this fix.

**What this session could not do** that a builder on the lead's computer does:

- The rounds commands (claim, next, check, merge-target, finish, switch): there is no
  round store here. No switch was added.
- The test machines: no run on katana, mac-1, mini-2, mini-1 or mac1-vm, and no Windows
  or macOS run.
- The commit step: there is no `moxi repo rules`, so there is no Commit-Check trailer;
  each message ends with `[skip ci]` instead.
- The skills (commit, module-shaping). Without them I followed CONTRIBUTING.md and the
  module's own ways: a `_S` unit on the new constant, `__all__` kept sorted, the helper
  private in the module that uses it, and nothing added to the core.
- Firefox and WebKit runs, a render set, and a look at any picture.

**Installed or worked around**, each within the setup's first minutes unless said:

- `/etc/uv/uv.toml` with `native-tls = true`; the user `checker`; `uv` in
  `/usr/local/bin`; the CA bundle.
- `tini` from apt, under a minute.
- `uv sync --locked`, about a minute, in the background.
- Chromium linked as Playwright's revision 1248 to the preinstalled 1243 under
  the test user's `~/.cache/ms-playwright`, a minute.
- The test fence refused `multiprocessing`'s default listener address (outside the
  test's tmp). The listener now takes a socket in `tmp_path`, or a random pipe on
  Windows, which cost about 5 minutes. The adapter's stdio going nowhere cost about 5
  minutes more.

**Times (UTC):** first command 19:02:18; fix pushed 19:16; last push 19:58. Test and
check runs took about 40 minutes of the wall time:

- the whole suite, 17.5 min;
- the browser tests, 8.6 and 3.2 min;
- the base reruns, 1.3 min;
- the five repeats, 1.4 min;
- the static and lint checks, 5.5 min;
- short runs.

**Tokens**, summed once per message id over this session's transcript
(the newest `.jsonl` under the session account's `~/.claude/projects`), taken at 19:56 UTC: input_tokens 147, cache_read_input_tokens 9,701,257, cache_creation_input_tokens 136,483, output_tokens 47,984, requests 78 (the report's own writing and push come after).

## Hand-in

state: done
left: none
owed: the changed test file and its neighbours on macOS, on mac-1: `uv run --locked python -m pytest packages/comms/tests/test_joined_claim.py packages/comms/tests/test_daemon_respawn.py packages/comms/tests/test_claim_ops.py -n 2`, five times, then the comms suite `uv run --locked python -m pytest packages/comms/tests -n 2`
owed: the same runs on Windows, on mini-2 (PowerShell, same commands). The new tests' hold uses a named pipe there, and the adapter isn't forked, which only this run shows.
owed: the same runs on katana, the lead's computer
owed: comms' browser tests in Firefox and WebKit: `uv run --locked python -m pytest packages/comms/tests -m browser --browser firefox --browser webkit -n 2`
owed: `moxi rounds check moxi/plain-claude-joins B1 --wait` at the tip, by the lead or the queue

L14 is fixed in a81dc5805, with four new tests, each red at the base. Nothing is
uncommitted except this report. Eight tests are red here at the base too: four plain and
four browser, all depending on today's date (2026-12-31). They are not this diff's, and
I didn't mend them; the lead may want to look at them separately.
