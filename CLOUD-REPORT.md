# Fix pass (oc2-b1-f1-s2)

Branch `claude/cloud-build-oc2-b1-build-2-oc2-b1-build-3-oc2-b1-f1-oc2-b1-f1-s2`, started
at `3d3c2e3f2` (slice 1's tip, `711a3d08f` plus its report). Slice 2 of the repair, job
oc2-b1-f1-s2-fix: L36, L39, L41, L42, L27, L43 with F13, L45, the three suspected
points and the check of how slice 1 reads an empty page. Slice 1's findings were left
alone. Package turns alone.

**The merge:** none. The brief says no merge of main, and this session fetched nothing
but the start branch.

**The commit:** `781f14607` "turns: tie the OpenCode server to its host and end a turn
before mail goes in". It is one commit for the slice. Its points share `opencode.py`
(`_bring_up`, `_pick_wire`, `_check_server`, `_reconcile_2`) and `opencode_server.py`
(`Server.__init__`, `start`, `stop`), and with no interactive staging here they couldn't
be split by hunk. **New tip: `781f14607`** (and this report's commit after it).

## Each finding

All in `packages/turns/src/moxi_turns/opencode.py` unless named. "Red at the base" means
the test was run with the fix's source (`packages/turns/src`) stashed and the new tests
and stand-in kept.

- **L43 with F13** (the server outlives its host; a stop that ends nothing once the first
  process is gone). In `opencode_server.py`, `Server.start` starts the server with
  `moxi.proc.tie`, with today's options (its own session, stdin from devnull, stdout as
  a pipe). That is a watchdog on Linux and macOS and a kill-on-close job on Windows.
  `Server` keeps the tied `Popen` (`_tied`) until a stop. `stop` sends the TERM and gives
  its grace as before: the group by `killpg` on POSIX, now also when the leader has
  exited; `end_tree` on Windows. Then it always closes the lifeline (`_untie`), also when
  the first process has already exited. That is F13. With `wait=True` it returns once the
  watchdog and the first process are gone, or after `GONE_WAIT` (10 s), logged. A restart
  (`_bring_up`) calls `stop(wait=True)` on the last server before anything else. The
  host's `close` calls `stop()` without waiting, so it keeps its 2 s and the watchdog
  finishes alone. If the tie can't be made, `tie` leaves nothing running and raises.
  `_bring_up` raises that as `OpenCodeOffline`: the first start fails with the reason,
  and a restart tries again with the supervisor's delays. `procs.die_with_parent` and
  `PR_SET_PDEATHSIG` are gone, with their test, so there is one mechanism. The module's
  docstring and the README say it for all three systems.
  Tests (`test_opencode_server.py`):
  - `test_a_killed_host_leaves_no_server_and_no_port[server|wrapper|shell]`: a stand-in
    host process is killed with SIGKILL (TerminateProcess on Windows); no server process
    and no listening port may be left within 10 s. `[wrapper]` and `[shell]` are red at
    the base. `[server]` passes at the base on Linux, where the parent-death signal
    worked; it is the macOS and Windows case.
  - `test_a_wrapper_killed_alone_leaves_a_server_its_stop_still_ends` (F13), red.
  - `test_an_ordinary_stop_leaves_neither_a_server_nor_a_watchdog`, red.
  - `test_a_server_that_cant_be_tied_is_not_started`, red.
  The stand-ins of `Server` in `test_opencode_host.py` and `test_opencode_host_2.py`
  take the new `wait` keyword.
- **L36** (F6: one failed read at a restart ends the session). At a restart (once
  `started` is set), `_pick_wire` raises `OpenCodeOffline` ("waiting to read the OpenCode
  version again: ...", which `trouble` shows) for a version that couldn't be read. That
  happens after the last server is stopped and before any other OpenCode command runs,
  so step 7 holds. `_check_server` raises `OpenCodeOffline` for an `/openapi.json` that
  got no answer, a non-200 or no JSON. `_bring_up` then stops that new server, so the
  next round starts one again and reads its description. Only a version read with
  another major, or a description read that lacks a needed piece, still raises
  `OpenCodeRefused`. The first start refuses as before. This holds on both wires.
  Tests: `test_a_restart_whose_version_read_fails_once_tries_again`
  (`test_opencode_host.py`, 1.x) and
  `test_a_restart_that_cant_read_the_version_or_the_description_once_comes_back[version|openapi-500|openapi-lost]`
  (2.x). All are red at the base. The stand-in's `openapi_answer` gains a None status,
  which answers nothing.
- **L27** (the refusal shows what the command printed). The new `version_read` runs
  `--version` once and returns a `VersionRead`: the line `version_text` gave, plus in
  words what the command did. That is the exit code with the last 5 lines of stdout and
  stderr, each cut to 200 characters ("it exited 3 and printed:\n  ..."); or that it did
  not end within 10 s; or that it could not be started, with the reason. The host reads
  the version through it, and `pick_wire` and `unreadable_words` take the words. A
  `version=` reader that gives a bare line, as the tests' do, still works.
  `version_text` (the doctor row's reader and the plugin's) gives the same answers as
  before, so the doctor row is unchanged. Test:
  `test_a_version_that_fails_is_refused_with_what_it_printed_and_its_exit[stderr|nothing|cut|timed-out|not-started]`
  (`test_opencode_wire.py`), red at the base.
- **L45** (a turn's end while mail is on its way). The new `_end_execution(turn_id,
  outcome, sweep)` is the one function for the stream's road (`_execution_ended`) and
  the reconcile's (`_reconcile_2`, whose sweep and in-neither-place settling are now its
  `settle` closure). The turn's id and outcome are taken under the lock when the end is
  read. If a delivery of the host's is still out then (`_post` stands for the hosted
  session and no held post waits), the turn is released and ends with its own outcome
  before the sweep, and the stop walk is not asked for it. Otherwise the sweep runs and
  then `_turn_over` by that id, as before. A held post still in the inbox keeps its turn
  open. The deliveries the sweep took out are posted only after that. Tests
  (`test_opencode_host_2.py`):
  - `test_an_esc_with_mail_on_its_way_ends_the_typed_turn_aborted_with_no_reminder[stream]`,
    red at the base.
  - `[reconcile]`, red at the base. The typed turn there ends `error`, not `aborted`: 2.7.0's
    idle message (`Session.Message.Idle`) carries `interrupted` and no reason, which slice
    1 recorded too.
  - `test_an_ordinary_end_with_mail_on_its_way_ends_the_typed_turn_with_no_reminder`, red.
  - `test_a_turn_ended_with_no_mail_on_its_way_gets_the_reminder_once_there`, already
    right at the base.
  - The held post left in the inbox, whose turn stays open and ends once, is the
    existing `test_a_held_post_whose_repost_fails_drops_its_hold_and_the_turn_ends` and
    `test_a_stop_answer_is_a_held_post_of_the_same_turn`, both still green.
  Point 5: the turn's end is still reported (`turn_released`, `turn_ended`). By reading
  `_hold_answers`, the only thing the skipped walk does is `endpoint.on_stop`: the stop
  report, the listeners and the handler walk. So for a turn ended with mail on its way,
  those stop listeners don't run at its end, and run at the mail's own turn's end.
- **L39** (F9: a subagent started while the stream was cut). The new `_learn_children`
  runs at each 2.x reconcile, before the open asks are read. Starting at the session, it
  reads `GET /api/session?parentID=` for each session and its children, every page of
  them. A later page goes by its cursor (`Wire2.children(sid, cursor=)`), with the
  `parentID` the cursor already carries beside it, which 2.7.0's description says is
  ignored. It adds what it finds to `_children`, whose asks `_answer_open_asks_2` then
  answers. A list that can't be read is passed over, logged. Test:
  `test_a_subagent_started_while_the_stream_was_cut_has_its_ask_answered` (a child on
  the second page and a grandchild, `sessions_limit = 1` on the stand-in, whose session
  list now pages at 50 like 2.7.0), red at the base.
- **L41** (F11: only the bare password is masked). `Server` masks the token of the Basic
  header made from each password as well. `last_lines` is now a property that masks the
  kept lines as one text, with a pattern that allows a line's end anywhere inside a
  secret. Test: `test_the_basic_token_and_a_password_cut_by_a_lines_end_are_masked`
  (`test_opencode_wire.py`), red at the base. One limit: the debug log through `on_line`
  is still masked a line at a time, so it masks the token, but a password cut by a
  line's end reaches it as two pieces.
- **L42** (F12: shells of a folder, not of the session). `_running_shells` reads
  `GET /api/shell?location[directory]=` for the session's own folder: its record's
  `location.directory` taken when it is loaded (`session_dir`), else the host's folder.
  When the host moves to another session (`_let_go`), the shells running at that moment
  are read first and kept as the old session's (`_old_shells`), and they don't count for
  the new one. A shell that can't be placed (that read failed) still counts as running.
  Test: `test_the_shells_are_the_sessions_own_and_not_those_left_by_new`, red at the
  base. The live proof still has to say whether a shell's record names its session.
  If it does, that is used in place of this.
- **Suspected: the last lines of an ended server.** When the process is gone,
  `wait_listening` joins the reading thread (at most `DRAIN_WAIT`, 2 s) before it
  returns, so the lines that say why are read. Test:
  `test_an_ended_servers_last_lines_are_read_to_the_end_of_its_pipe` (a slow reading
  thread), red at the base.
- **Suspected: a start inbox that can't be read or cleaned.** This was already right at
  the base of this slice. Slice 1's reconcile raises when the inbox can't be read or an
  item of a killed host can't be deleted, and at the start that ends the launch before
  `Ready`, like a session that can't be loaded. Test, to keep it:
  `test_a_start_whose_inbox_cant_be_read_or_cleaned_opens_no_session[inbox|delete]`,
  green at the base.
- **Suspected: `close` waits at most its 2 s.** The host's stop runs its sweep on a thread
  and waits for it at most `CLOSE_WAIT` (2 s), a sweep already under way included. Past
  that it logs that its mail may still run and that the next start deletes it. Test:
  `test_the_host_stopping_waits_at_most_its_two_seconds_for_a_sweep_under_way`, red at
  the base (it waited for the running sweep's 10 s request).
- **An empty page of messages.** In slice 1 the reading ended on an empty page only when
  that page gave no `next`, which the stand-in and 2.7.0's empty page both do. Now an
  empty page ends it as the session's beginning whatever cursor it gives. Test:
  `test_an_empty_page_of_messages_is_the_sessions_beginning`, red at the base.

**Citations moved:** none. No row of the round's citation list names a line here.

## Decisions

- One commit for the slice (above).
- On the reconcile's road, an Esc reads `error`, because 2.7.0's idle message has no
  reason.
- `GONE_WAIT` is 10 s, enough for the watchdog's TERM, its 2 s and its KILL. Past it the
  next server starts all the same, logged, as the terms' "or after a bound" has it.
- Without the skill, the naming came from `moxi-dev check --only names`, which caught
  `directory` names; they are now `work_dir`. The shared list `opencode_server.__all__`
  was rewritten one entry per line, sorted. No switch was added, so none is owed.

## Runs (this cloud sandbox, Linux, 4 cores, Python 3.12, at most -n 2)

- At the start (`3d3c2e3f2`): the OpenCode files (`test_opencode_host_2.py`,
  `test_opencode_2_shapes.py`, `test_opencode_wire.py`, `test_opencode_host.py`,
  `test_opencode_server.py`, `test_opencode_host_process.py`): 309 passed, 89 s.
- The whole plain turns suite: 8171 passed, 44 skipped, 4 warnings, 709 s. It ran
  before one last change: the old server is stopped before, not after, a restart's
  version read. The OpenCode files then ran five times.
- The OpenCode files five times at the committed source (the new tests wait on processes,
  sockets and the stand-in's threads): 335 passed each time, about 98 s each.
- turns' browser tests (`-m browser`) in Chromium: 86 passed, 150 s.
- `tests/test_contract.py`: 123 passed.
- `moxi-dev check --static`: names, ruff, refs, release, pronouns, machine, times,
  reads and starts pass. tags fails, and only on this file, `CLOUD-REPORT.md`, which names
  the findings by id as the brief asks; the code and tests carry no tag. Exit 1 for
  that.
- `moxi-dev check --only lint packages/turns`: sync pass, lint pass, exit 0.

## The cloud session

- **The notes copy:** `/home/user/moxi-notes`, beside the moxi checkout; 769M, 37,069
  files (37,036 outside `.git`). Its clone time can't be told from here: it was there
  before the first command. Read: `notes/designs/opencode-2-host/cloud-prompt-oc2-b1-f1-s2-fix.md`,
  `cloud-brief-oc2-b1-f1-s2-fix.md`, `lead-finding-b1-l29.md`, `look-b1-oc2-b1-look-2.md`
  (F6 to F13 and the suspected list), the "Fix pass (oc2-b1-f1)" section of
  `b1-build.md`, and the `/api/session`, `/api/shell`, `SessionsResponse` and
  `Session.Message.Idle` parts of `openapi-2.7.0.json`. Not read: `lead-notes.md`
  (the brief quotes its sections b1-repair, b1-server-ends and b1-end-before-post
  whole), `design.md`, and the live reports.
- **Named and not here:** the comms messages the brief cites, the raw live logs
  (`~/tmp/oc2-b1-live-mac/raw`, `raw/runs/oc2/s4b.log`) and the helper scripts under the
  lead's tmp folder. The brief's text was enough to go on.
- **Not done here that a builder on the lead's computer does:**
  - the moxi rounds commands (claim, next, check, merge-target, finish, switch), since
    there is no round store here;
  - runs on mini-2, mac-1, mini-1 and mac1-vm (vm-suite.sh, vm-static.sh);
  - the commit step's `moxi repo rules` and its Commit-Check trailer (the commits carry
    `[skip ci]` and no trailer);
  - the commit skill and the others (CONTRIBUTING.md was read instead);
  - the live proof.
- **Installed or worked around:**
  - uv's `native-tls` in `/etc/uv/uv.toml`, a `checker` user, uv and the CA bundle
    copied for it, and tini from apt: about 1 minute together, apt in the background.
  - Chromium 1243 linked under `/home/checker/.cache/ms-playwright` as the 1248 that
    Playwright asks for: 1 minute.
  - Runs past 2 minutes went detached, with their logs under `/home/checker`.
- **Times (UTC):** first command 15:34:23; last push about 16:33 (this report's
  commit). Test and check runs took about 40 minutes of the wall time, most of it while I
  read or wrote.
- **Tokens** (this session's transcript,
  `/root/.claude/projects/-home-user/<session>.jsonl`, each assistant message counted
  once by id, taken at 16:30 UTC): input 215, cache read 19,721,880, cache creation
  217,502, output 74,362, requests 114.

## Hand-in

state: done
left: none
owed: the lead's check of the tip with `moxi rounds check moxi/opencode-2-host B1 --wait`, which runs what this place can't
owed: Windows, the server's tie and the host's files: `moxi remote run mini-2 -- uv run --locked python -m pytest packages/turns/tests/test_opencode_server.py packages/turns/tests/test_opencode_host_2.py packages/turns/tests/test_opencode_2_shapes.py packages/turns/tests/test_opencode_wire.py packages/turns/tests/test_opencode_host.py`
owed: macOS, the same files, where `test_a_killed_host_leaves_no_server_and_no_port[server]` is the case L43 saw: `moxi remote run mac-1 -- uv run --locked python -m pytest packages/turns/tests/test_opencode_server.py packages/turns/tests/test_opencode_host_2.py packages/turns/tests/test_opencode_2_shapes.py packages/turns/tests/test_opencode_wire.py packages/turns/tests/test_opencode_host.py`
owed: turns' browser tests in Firefox and WebKit: `uv run --locked python -m pytest packages/turns/tests -m browser --browser firefox --browser webkit`
owed: the live proof at the new tip on all three machines (step 6 of b1-server-ends): the host killed with a mail in the inbox behind a running prompt, then `--resume` at once; how long the server lived after the host, and whether the item went into the transcript in that time
owed: the live proof's other points: a second page of messages with and without `order` (`limit=1` on a short session), what a shell's record holds, and step 3's race with Esc again at the new tip

Slice 2 is whole and committed in `781f14607`: L36, L39, L41, L42, L27, L43 with F13,
L45, the three suspected points, and the empty-page reading. Each item has its tests
above. Nothing is uncommitted but this report.
