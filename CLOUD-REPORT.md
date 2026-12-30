# B1 build report: OpenCode 2 under turns' host (cloud session)

Branch `claude/cloud-build-oc2-b1`, base `5af33e29653011a000057d782982955f69b9da8b`.
Three of the six slices are built, in the brief's order, each committed and pushed with
its tests green. Slices 4 to 6 are left (see the hand-in). All runs below were on the
cloud sandbox (Linux, 4 cores, Python 3.12), at most `-n 2`, one pytest run at a time.

## S1: Wire1, today's OpenCode 1 code behind `opencode_wire.py`

Commit `27671f2a7` "turns: move OpenCode 1's routes behind a wire".

What it built:
- `opencode_wire.py` (new): `Wire1` owns the serve argv, the window argv (`attach`), the
  health route, the event path, the silence bound (30 s), the session request (create,
  load or fork as `(doing, method, path, body)`), every route and body the harness posts
  (status, messages, children, prompt, no-reply prompt, summarize, select-session,
  permission reply, question reject, the open-ask lists), the idle reading and the
  message id. `mint_message_id`, `idle_from_status` and the context reading moved there.
- `opencode.py`: the harness has `self.wire` and asks it wherever it wrote a route; `can`
  is the wire's.
- `opencode_server.py`: `Server` takes `argv` (OpenCode 1's by default); `EventStream`
  takes `path` (`/event` by default). `serve_argv` stays, and gives Wire1's.
- `opencode_host.py`: the window's argv and health route come from `harness.wire`;
  `window_argv` stays, and gives Wire1's.

Tests: OpenCode 1's host tests pass unedited: `test_opencode_host.py`,
`test_opencode_host_process.py`, `test_opencode_server.py`, `test_opencode_console.py`,
`test_opencode_plugin.py`: 265 passed, 6 skipped (79 s), the same as at the base (265
passed, 6 skipped). New `test_opencode_wire.py` (5 tests). Names check and ruff clean.

For the next slice: the harness passes `argv=` to its server factory only when the wire
is not OpenCode 1's, so the 1.x tests' stand-in factories stay unedited.

## S2: the version and the refusals

Commit `771c71d12` "turns: read OpenCode's version before its server starts".

What it built:
- Before each server start the harness reads the version (`version=`, `version_text`'s
  form, given as `reader` is) and picks the wire by the major (`pick_wire`,
  `opencode_wire.wire_for`): 1 gives `Wire1`, 2 gives `Wire2`, a 2.x never tried included.
- Refusals (`OpenCodeRefused`, raised before a server starts), in the design's words:
  `turns can't run OpenCode 3.0.0; it runs 1.x and 2.x. Install a 2.x: npm install -g
  @opencode/cli@2` (a 0.x the same); `/path/opencode didn't say its version; it printed
  ... . Install a 2.x: ...`.
- A major that changed at a restart ends the session with a sentence that says so; the
  supervisor ends the endpoint on a refusal instead of retrying it.
- `Server` keeps the last 20 lines and masks the host's password (`OPENCODE_SERVER_PASSWORD`,
  `OPENCODE_PASSWORD`) as `***` in every line it keeps, logs to its file or hands to
  `on_line`. A server that ends before it listens fails the launch with today's sentence,
  the version in it, then those lines.
- On 2.x: `cache_store = "opencode-2"` (the B4 seam; None on 1.x), no `db path` and no
  `debug config` are run, and `can` has no `clear` or `compact`.
- `Wire2` (first part): serve argv with `--log-level info`, window `opencode --server URL
  --session ID`, health `/api/info`, silence 45 s, the `/api/session` create, load and fork.
- The doctor's binary row: ok for 1.x and 2.x with the version, saying when a 2.x is newer
  than 2.7.0; fail for any other major and for an unreadable version, with the refusal's
  words and the 2.x install as its fix.

Tests touched, and why:
- `test_opencode_host.py`: the `host` fixture and one other harness get
  `version=lambda _binary: "1.19.6"` (the one argument); the stand-in of
  `test_a_launch_whose_server_never_listens_fails_with_the_reason` now prints a version
  for `--version` (a program with no version is refused now); the doctor-row parametrize
  and `test_the_version_comes_from_opencode_itself` follow the new row (2.x ok, others fail).
- `test_environ.py`: its two OpenCode harnesses get the same `version=` argument.
- `test_opencode_wire.py`: the pick, both refusals, no server for a refused version, the
  store and `can` on 2.x, Wire2's argv, the major change at a restart, the masked last lines
  in the launch error and in the server's log.

Runs: the OpenCode tests with `test_doctor.py` and `test_environ.py`: 370 passed, 7
skipped after the one fix above. **The whole turns suite at this commit: 8027 passed, 44
skipped, 4 warnings (662 s).** Names, machine, refs, pronouns, starts, times and ruff clean.

## S3: the 2.x stand-in and the `/openapi.json` check

Commit `80095fa79` "turns: check an OpenCode 2 server's description before its session".

What it built:
- `opencode_wire.check_openapi(doc) -> (missing, off)`: paths compared with parameter names
  blanked; needed: create, load, prompt, inbox, inbox item delete, active and message routes;
  the events of a delivery, a step and an execution; the prompt's `id`, `text`, `delivery`
  and `queue` among its values. Missing compact, fork, form, permission or shell routes turn
  that feature off (`harness.off`), logged. Events and enum values are found as any `const`
  or `enum` string under `components`, `$ref`s followed.
- The harness reads `/openapi.json` once each 2.x start, with its password, after the server
  listens and before the session request; refusal words as the design gives them
  (`OpenCode 2.9.0 no longer has POST /api/session/{sessionID}/prompt, which turns needs.
  The newest version turns was tried on is 2.7.0: npm install -g @opencode/cli@2.7.0`); one
  that can't be read refuses with the same way on. A `--fork` whose route is off fails.
- `tests/fake_opencode_2.py` (new): an in-process 2.x server: sessions, fork with
  `session.forked` and a `steer` notice, children by `parentID`, active list, messages with
  an `idle` message per execution, inbox with prompt/delete/synthetic, shells, plugins,
  info, `/openapi.json` less what `missing` names, SSE at `/api/event`, and the four 2.7.0
  behaviours, plus a prompt queued during a turn delivered at its last step in the same
  execution.

Tests: new `test_opencode_host_2.py` (32): every needed piece named when missing, every
feature turned off, blanked parameter names, the harness refused before any session request
and its server stopped, an unreadable description, the read with the password, and each of
the stand-in's 2.7.0 behaviours. With `test_opencode_wire.py`: 53 passed, five repeats at
`-n 2` all 53 passed (20 s, then 4 s each). OpenCode host, process, server, environ and
doctor tests again: 252 passed, 1 skipped. Names (after giving three `noqa` marks their
`--` reason), ruff, machine, refs and pronouns clean.

For the next slice (S4):
- `Wire2` inherits every route it doesn't name from `Wire1`; S4 replaces status, messages,
  prompt, inbox, children, shells and the event route with 2.x's, and the body
  `{id, text, delivery: "queue"}`.
- The event route `/api/event` and the shapes of every event's `properties`, the inbox
  items and the messages in `fake_opencode_2.py` are this builder's reading; the design
  names routes and events but not those shapes (see the decisions).
- Not yet built of the start: `OPENCODE_PASSWORD` owned and dropped when inherited, and the
  wait (at most 20 s) for `GET /api/plugin` to show the guards active.
- The event handling is still 1.x's `on_event` in the harness; the design's neutral facts
  (`busy`, `idle(outcome)`, `delivered`, `step`, `child`, `new session`, `compacted`, `ask`)
  are not yet a wire method. S4 adds them for Wire2, and may move Wire1's reading behind the
  same method.
- Where commit `56b309fd22` (fixes-turns-3) goes in: it replaces the `self.http.json(...)`
  call in `_load_session` with `_first_answer(doing, method, path, body)`. On this branch
  that call already takes all four from `self.wire.session_request(...)`, so the merge keeps
  the wire's line and calls `_first_answer` with its four values; its `Http(timeout=None)`
  change to `opencode_server.py` merges as is (`Http.json` still takes `timeout`).

## Checks before hand-in

At `80095fa79`: `moxi-dev check --static` exit 0 (tags, refs, names, ruff, release,
pronouns, machine, times, reads and starts pass; 193 s); `moxi-dev check --only lint
packages/turns`: sync pass, lint pass, exit 0. The whole turns suite was last run at
`771c71d12` (above); S3 changed `opencode.py` only on the 2.x path, and its OpenCode tests
were run again at `80095fa79`.

## Decisions the design left open

- **The 2.x event route and payload shapes** (medium; forecloses nothing): the design names
  `/api/...` routes and event names but not the event route or what each event and inbox
  item carries. The stand-in uses `/api/event` and the shapes written in its docstring. The
  host's 2.x code built on them must be checked against 2.7.0's real `/openapi.json` before
  the live proof; a mismatch is mended in the wire and the stand-in alone.
- **Unreadable version in the doctor row** (low; forecloses nothing): the design says the
  row fails for any other major and is silent on an unreadable version. The host refuses
  one now, so the row fails too, with the same words, instead of warning.
- **`argv=` passed to the server factory only off OpenCode 1** (low): keeps OpenCode 1's
  tests unedited as the note asks; Server defaults to OpenCode 1's argv.
- **The refusal of a changed major** (low): the design asks for "a sentence that says so";
  the words are `/x/opencode is OpenCode 2.7.0 now, a major version other than the 1.19.6
  this session started on; start the session again`.
- **What the unreadable refusal shows** (low): the version read keeps `version_text`'s form
  (the first line on a zero exit), so for a binary that fails the refusal says it printed
  nothing rather than its error output.
- **Slice 4 not started** (process): at the end of S3 this session's context stood near
  230k tokens against its 250k mark; S4 (Wire2's delivery, sweep, turns, reconcile, shells
  and subagents with a test for each bold rule) can't be finished in what was left, and a
  part of it can't be committed, so it is left whole for the next builder.

No switch was added; no deploy step is needed.

## The cloud session

- The notes copy: `/home/user/moxi-notes` beside the checkout, 763M, 36821 files; its clone
  was made before the session started, so its time can't be told. Read: `cloud-prompt-b1.md`,
  `brief-b1-build-1.md`, `note-b1.md`, `design.md` (whole), `lead-notes.md`, the commission
  and head of `base-b1-1.md` (its body is `design.md`), `slices-b1.txt`, and greps of
  `draft-notes.md`, `verify-v1.md` and `recheck-v3.md` for the inbox's behaviour. Nothing
  the brief or design sent me to was missing; `versions/` holds `design-v1.md` to `-v4.md`,
  not read. `ci/queue-5af33e296530-1143` was gone; the commit was fetched by its id.
- Not done here that a builder on the lead's computer does: the rounds commands (claim,
  next, check, merge-target, finish, switch); runs on mini-2 (Windows) and mac-1 (macOS);
  the commit skill and `moxi repo rules` (commits carry no Commit-Check trailer); the
  module-shaping skill (CONTRIBUTING.md was read instead: new names one word per concept,
  `noqa` with `--` reasons, sorted `__all__`); Firefox and WebKit runs and render sets.
- Installed or worked around: `/etc/uv/uv.toml` native-tls, user `checker`, uv and the CA
  bundle copied, tini from apt (about 1 minute together, in the background); a local branch
  `main` set at the base so `moxi-dev check --static` counts this branch's changes (never
  pushed).
- Times (UTC): first command 11:13:39; pushes 11:20, 11:29, 11:48, the report after.
  Test and check runs: about 30 minutes of the wall time, 11 of them the whole turns suite
  in the background while slice 3 was written.
- Token count at 11:48:36 UTC, from this session's transcript, once per message id: input
  157, cache read 12,960,750, cache creation 200,951, output 73,144, 83 requests.

## Hand-in

state: left
left: S4 (Wire2's start, session, delivery with the sweep, turns, outcome, background shells, abort, reconcile, subagents; section 4), S5 (the window on 2.x, `/new`, a fork made in it, resume and fork at the start, asks with no window, a lost server), S6 (turns' README and CHANGELOG, comms' README line)
left: the turns CHANGELOG entry for S1 to S3 (S6 writes it)
owed: Windows run on mini-2 of the changed test files: `uv run --locked python -m pytest -n 2 packages/turns/tests/test_opencode_wire.py packages/turns/tests/test_opencode_host_2.py packages/turns/tests/test_opencode_host.py packages/turns/tests/test_opencode_host_process.py packages/turns/tests/test_opencode_server.py packages/turns/tests/test_environ.py`
owed: the same run on mac-1 (macOS)
owed: turns' browser tests in Chromium were not run in this session (no page was changed): `uv run --locked python -m pytest -n 2 -m browser packages/turns/tests`
owed: Firefox and WebKit runs of turns' browser tests, and the render set, on the lead's computer
owed: section 7's live proof with a real OpenCode 2 and 1.19.6, after S4 to S6

S1 to S3 are in `27671f2a7`, `771c71d12` and `80095fa79`; nothing of S4 is in the tree.
A fresh builder starts S4 from this branch's tip, reading the S3 section's notes for the
next slice first, and checks the stand-in's event shapes against a real 2.7.0 description.
