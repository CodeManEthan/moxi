# B1 build report, third cloud builder: OpenCode 2 under turns' host

Branch `claude/cloud-build-oc2-b1-build-2-oc2-b1-build-3`, started at `8c102ecc3` (the
second builder's tip, S1 to S4). This session's two slices are built in the brief's order,
and each was committed and pushed with its tests green: S5 and S6. All runs were on the
cloud sandbox (Linux, 4 cores, Python 3.12), at most `-n 2`, one pytest run at a time.

## S5: the window on 2.x, `/new`, a fork made in it, resume and fork at the start, asks with no window, a lost server

Commit `31e57e458` "turns: answer OpenCode 2's asks and follow its window's sessions".

What it built:
- **Asks with no window** (`opencode.py`): `_on_event_2` answers `ask` facts now,
  through `_ask_2_locked` (the session's own asks and those of children the stream
  announced; never another session's; each ask only once; none while `asks` is None) and
  `_ask_request_2`. A permission is answered at
  `/api/session/ID/permission/REQ/reply` with `asks` as the decision. A `reject` always
  carries the message `NOBODY` ("Nobody is at this session to answer; go on without
  it."), and `once` carries none. A form is deleted at `/api/session/ID/form/FORM` with
  the same message. A 409 on 2.x counts as "no longer open", like a 404. When the
  `permissions` or `forms` feature is off (its route is missing from `/openapi.json`),
  the ask is left waiting and the log says so. `_answer_open_asks_2` reads
  `GET /api/session/ID/permission` and `/form` of the session and its announced children
  at the end of each `_reconcile_2`, to catch an ask the stream missed.
- **`opencode_wire.py`**: `ask_fact(reason, record)` is one reader for an ask's record,
  both from the event (`permission.asked`'s data, `form.created`'s `form`) and from the
  open lists (`Permission.Request`, `Form.Info`). `fact_of` uses it. `Wire2.open_asks(sid)`
  names the two lists with their feature.
- **`/new` and a fork made in the window** (moment four of the sweep): before the host
  lets go of the old session, `_let_go` sweeps that session's inbox (`_sweep(sid=...)`).
  `_follow_locked` has already released the post and the hold by then, so every marked
  item in the old inbox is deleted. Then the delivery still out is looked for in the old
  session's messages: if it is there, `Lost` "moved: it went into the old session";
  otherwise `Lost` "moved: taken out of the old session's inbox".
- **A fault of S4 mended, which S5 needed:** `_reconcile_2` ended any turn open at its
  end, and that included a turn opened by a post of its own sweep after its reads. So a
  delivery that a lost server never took was posted again and then ended at once as
  `error`. Now it ends only the turn its reads saw open (`_turn_over(..., turn_id=)`).
- **The stand-in** (`fake_opencode_2.py`): `ask` and `form` open a permission ask and a
  form, with their events. The GET lists answer. A reply and a delete settle an ask and
  answer 204, or 404 with 2.7.0's error shape for an id that isn't open. `settled` keeps
  each answer. A stopped (killed) stand-in writes nothing more to the sessions it shares
  with the next one; before, its execution thread went on delivering into the shared
  store after the kill.
- **The cut description** (`opencode_2_openapi.json`): it gains
  `GET /api/session/{sessionID}/permission` and `GET /api/session/{sessionID}/form`, with
  `Permission.Request` and `Form.Info` cut the way the existing rows are (`fields` and
  `metadata` blanked, as in `Form.Info_1`). The cut now has 18 routes and 84 schemas.
- **The stub binary** (`fake_opencode.py`): it also runs OpenCode 2's window
  (`opencode --server URL --session ID`). That window records `wire: 2`, checks
  `/api/info`, and stays open while its server is gone, as 2.x's window does while it
  reconnects.

Tests added, all on the stand-in, with `off_description() == []` at each fixture's end.
In `test_opencode_host_2.py` (+17):
`test_after_new_mail_goes_to_the_new_session_and_the_old_inbox_is_swept_first`,
`test_a_new_session_with_no_window_is_not_followed`,
`test_a_fork_made_in_the_window_is_followed_and_takes_mail`,
`test_a_fork_of_another_session_is_not_followed`,
`test_a_fork_at_the_start_takes_mail_after_its_notice_and_is_not_followed_twice`,
`test_a_resumed_session_takes_mail`,
`test_the_window_on_2_opens_on_the_session_and_again_when_its_server_is_lost` (Linux, on a
pty, with the stub's 2.x window),
`test_the_window_on_2_names_the_server_and_the_session`,
`test_a_refused_permission_carries_a_message_so_the_model_goes_on`,
`test_a_permission_answered_once_carries_no_message`,
`test_a_form_is_deleted_with_the_message`,
`test_a_childs_ask_is_answered_and_another_sessions_is_not`,
`test_asks_are_left_to_a_client_when_the_host_answers_none`,
`test_an_open_ask_the_stream_missed_is_answered_at_the_reconcile`,
`test_an_ask_whose_answer_has_no_route_is_left_waiting`,
`test_a_post_the_lost_server_never_delivered_is_posted_again_and_answered_once`,
`test_a_post_the_lost_server_had_delivered_unseen_reads_lost`.
In `test_opencode_2_shapes.py`, two existing tests were extended: the "lacks nothing"
test now checks the open-ask lists, and the shapes run now opens, lists, answers and
deletes asks.

Runs at S5's commit: `test_opencode_host_2.py`, `test_opencode_2_shapes.py` and
`test_opencode_wire.py` gave 112 passed (95 at the base). OpenCode 1's host, process,
server, environ, doctor, console and plugin tests gave 349 passed and 7 skipped, the same
as at the base. The names check passed and ruff was clean.

For whoever follows: the reconcile's fix above changes S4's code. The four rules of the
stand-in still hold. A deliberate close of the window (`move`) is B2's, with clear.

## S6: docs

Commit `b6d20a70f` "turns: say that the OpenCode host runs OpenCode 2".

- turns' `README.md` has a new paragraph under the OpenCode host. It covers the version
  read and the refusals, the doctor row, the description check and the features it turns
  off, one marked id per delivery and the inbox read at four moments, the turn's rule,
  shells, asks with a message, `/new` and a fork followed, the window reopened, and what
  2.x doesn't offer yet (clear, compact, `after`, the database and the agent's model).
  The window sentence now says `opencode attach` is 1.x's, and the report reads are
  marked as 1.x's.
- turns' `CHANGELOG.md` has one entry, under Unreleased, for the whole stage (S1 to S5).
- comms' `README.md` (the OpenCode bullet of the launch list) now says that `--name` runs
  on OpenCode 1 and 2, and that the roster form needs OpenCode 1 for now.

Runs: the tests that read the READMEs (turns: `test_keep_sorted.py`,
`test_plain_shell.py`, `test_acp_at_names.py`, `test_codex_user.py`, 476 passed and 3
skipped; comms: `test_release.py`, `test_steer_word.py`, `test_keep_sorted.py`, 87
passed). The names check on turns and comms passed.

## Checks before hand-in (at `b6d20a70f`)

- The whole turns suite, `-n 2`: **8118 passed, 44 skipped**, 4 warnings (675 s).
- turns' browser tests in Chromium (`-m browser`, `-n 2`): **86 passed** (146 s). No page
  was changed. The Chromium preinstalled here (revision 1243) was linked under the name
  Playwright asks for (1248).
- Five repeats at `-n 2` of `test_opencode_host_2.py` and `test_opencode_2_shapes.py`,
  which hold every test added here: 91 passed each time (21.6 to 22.7 s).
- `moxi-dev check --static`: exit 0 (tags, refs, names, ruff, release, pronouns,
  machine, times, reads and starts all pass).
- `uv run --locked moxi-dev check --only lint packages/turns`: exit 0 (sync and lint
  pass; deptry found nothing).

## Decisions the design left open

- **Asks are answered when `asks` is set, as on 1.x** (low; forecloses nothing). The
  design says "with no window". The 1.x host answers whenever `asks` is set, and the
  launch sets it only for a headless run, so the 2.x wire keeps that one rule instead
  of adding a window check.
- **Where the description and the design differ on a shape** (low): the design calls the
  form's route a "delete", and the description agrees (`DELETE .../form/{formID}`, the
  message as a query parameter). The description also gives a reply for a settled form
  as 409 (`FormAlreadySettledError`), which the host reads as "no longer open". Nothing
  else differs.
- **A delivery lost when the window moves** (low): it reads `Lost` in both cases, as on
  1.x. The reason says whether it went into the old session in that instant, which the
  host learns from the old session's messages after the delete.
- **The stand-in doesn't interrupt a turn for a refusal with no message** (low): the
  design's table says 2.7.0 does, but the description doesn't show it, and the host
  never sends one. Owed to the live proof below.
- **The reconcile fix** (medium; forecloses nothing): S4's reconcile ended a turn that a
  repost of its own sweep had just opened. I mended it where S5's lost-server test showed
  it, as the brief allows.

Where the fixes-turns-3 commit `56b309fd22` goes in: the harness sends the session's
request (create, load or fork) in one place, `_load_session`, with method, path and body
from `wire.session_request`. `Http.json` still takes `timeout`. Its wait for the first
session while the server runs belongs around that one call. S5 didn't touch it.

No switch was added, and no deploy step is needed.

## The cloud session

- The notes copy: `/home/user/moxi-notes`, beside the checkout. 766M, 36908 files. It
  was cloned before the session started, so how long that took can't be told. Read:
  `cloud-prompt-oc2-b1-build-3.md`, `cloud-brief-oc2-b1-build-3.md`, `b1-build.md` (the
  second builder's report whole, the first's headings), `design.md` (whole),
  `lead-notes.md` (head), and `openapi-2.7.0.json` by queries only. Nothing I was sent
  to was missing.
- Not done here that a builder on the lead's computer does:
  - the rounds commands (claim, next, check, merge-target, finish, switch);
  - runs on mini-2 (Windows) and mac-1 (macOS);
  - the commit skill and `moxi repo rules` (the commits carry no Commit-Check trailer);
  - the module-shaping skill. I followed CONTRIBUTING.md's ways instead: the names check,
    `__all__` sorted (`ask_fact` added in order), and new test helpers kept in turns'
    tests.
- Installed or worked around:
  - `/etc/uv/uv.toml` native-tls, the user `checker`, uv and the CA bundle copied, and
    tini from apt: about a minute;
  - a local branch `main` at the base `5af33e296` for the checks (never pushed): seconds;
  - Chromium 1243 linked as Playwright's 1248 under `/home/checker/.cache/ms-playwright`:
    a minute.
- Times (UTC): first command 13:00:29; pushes at 13:02 (notes), 13:14 (S5), 13:18 (S6),
  and this report at about 13:40. Test and check runs took about 25 minutes of the wall
  time, most of it the whole suite (11 min), the static check (3 min) and the browser
  tests (2.5 min).
- Token count at 13:38:08 UTC, from this session's transcript, counted once per message
  id: input 149, cache read 12,549,945, cache creation 196,514, output 49,981, 79
  requests.

## Hand-in

state: done
left: none
owed: Windows run on mini-2 of the changed test files: `uv run --locked python -m pytest -n 2 packages/turns/tests/test_opencode_wire.py packages/turns/tests/test_opencode_host_2.py packages/turns/tests/test_opencode_2_shapes.py packages/turns/tests/test_opencode_host.py packages/turns/tests/test_opencode_host_process.py packages/turns/tests/test_opencode_server.py packages/turns/tests/test_environ.py`
owed: the same run on mac-1 (macOS)
owed: Firefox and WebKit runs of turns' browser tests, and the render set, on the lead's computer: `uv run --locked python -m pytest -n 2 -m browser packages/turns/tests` under each browser
owed: the live proof (section 7) with a real 2.7.0, for what the description leaves open: what a prompt under an id already delivered answers; that a delete answers 204 for a delivered item; what a 409 to a prompt means; the plugin list's id and source for turns' plugin; the shape of `server.heartbeat`; whether `/api/shell` lists only the server's own sessions' shells; that a refused permission with no message and a form deleted without one interrupt the turn, and with the message go on
owed: section 7's live proof on mini-1, mac-1 and mini-2 with that day's OpenCode 2, and steps 1 to 5 again with 1.19.6

S1 to S3 are the first builder's (`27671f2a7`, `771c71d12`, `80095fa79`), S3b and S4 the
second's (`41d938874`, `16835574a`), and S5 and S6 this session's (`31e57e458`,
`b6d20a70f`). Nothing of the stage is left in the tree. The checks that the second
builder's hand-in left (the whole suite, the static and lint checks, the five repeats)
are done above at this tip. Its owed Chromium run is done too.
