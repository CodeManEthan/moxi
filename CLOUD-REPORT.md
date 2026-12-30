# B1 build report, second cloud builder: OpenCode 2 under turns' host

Branch `claude/cloud-build-oc2-b1-build-2`, started at `4ed9612a4` (the first builder's
tip, S1 to S3). Two of this builder's four slices are built, in the brief's order, each
committed and pushed with its tests green: S3b and S4. S5 and S6 are left: this session's
context passed its 250k mark right after S4's commit. All runs were on the cloud sandbox
(Linux, 4 cores, Python 3.12), at most `-n 2`, one pytest run at a time.

## S3b: the stand-in put right against 2.7.0's description

Commit `41d938874` "turns: hold the OpenCode 2 stand-in to 2.7.0's own description".

The differences found between `fake_opencode_2.py` (S3's guess) and `openapi-2.7.0.json`,
each mended in the stand-in:
- Every answer with a body is `{"data": ...}`: sessions, forks, the inbox, messages, the
  active list, shells, plugins, a prompt's and a synthetic's item. Lists of sessions and of
  messages carry `cursor` (`previous`, `next`); shells and plugins carry `location`.
- Events are `{id, created, type, durable, location, data}`, their fields under `data`
  (S3 used `properties`). `server.connected` is `{id, type, data}`. `durable` is
  `{aggregateID, seq, version}` (version 2 on `session.forked`, 1 elsewhere).
- The inbox item's route is `/api/session/{sessionID}/inbox/{inboxID}` (S3: `{itemID}`);
  `session.inbox.enqueued`, `.delivered` and `.cancelled` carry `inboxID`; `enqueued`
  carries the item as `{type, payload: {text}, delivery}`; `delivered` carries no kind.
- An inbox item is `{id, sessionID, time, type, payload: {text}, delivery}` (S3: `kind`,
  `text` at the top).
- `POST .../prompt` answers 200 with the inbox item (S3: 204). `POST .../synthetic`
  answers 200 with its item. A permission reply answers 204 (S3: 200 `true`).
- Messages are typed by `type` (`user`, `synthetic`, `assistant`, `shell`, `idle`, ...),
  not `role`; a user message has `text`; an assistant message has `agent`, `model`,
  `content`, `finish`, `tokens` and **no `parentID`**; an `idle` message has `outcome`
  (`succeeded`, `failed`, `interrupted`) and `error`, **no reason**.
- `GET /api/session/active` is `{"data": {sessionID: {"type": "running"}}}` (S3: a list).
- A session record (`Session.Info`) has `id`, `projectID`, `cost`, `tokens`, `time`,
  `location`; a fork's record names its source under `fork: {sessionID, boundary}`, not
  `parentID`. `session.created` carries `sessionID` and `parentID` (S3: `info.id`);
  `session.forked` carries `sessionID`, `parentID` (the source) and `boundary`.
- Steps: `session.step.started` and `.ended` name the reply as `assistantMessageID` (S3:
  `stepID`); `.ended` carries `finish`, `cost` and `tokens` (`input`, `output`,
  `reasoning`, `cache.read`, `cache.write`) and **no `error`**: a step's error comes as
  `session.step.failed`. `session.execution.*` carry `sessionID` only (no execution id);
  `.failed` has `error: {type, message}`; `.interrupted` has `reason`.
- Ids: a message and an inbox item id match `^msg_`, a session `^ses`, a shell `^sh_`,
  an event `^evt_`, a permission `^per`.
- A plugin is `{id?, source, features, state: {status: active | failed, error}}`; a shell
  is `{id, status, command, cwd, shell, file, metadata, time}` and **names no session**.
- `server.heartbeat` is not in the description (as the design says); the stand-in sends
  `{id, type, data: {}}` for it.

What was built: `tests/opencode_2_openapi.json` (new), a cut of the real description:
the 17 routes and 82 schemas the host meets, the descriptions and the event union left
out, no machine's name or path; the stand-in serves it as its `/openapi.json` (less what
`missing` names) and takes its route and event lists from it. `fake_opencode_2.faults`
checks a value against a schema of it (`$ref`, `type`, `enum`, `const`, `pattern`,
`properties`, `required`, `additionalProperties`, `patternProperties`, `items`, `anyOf`,
`oneOf`, `allOf`); `FakeOpenCode2.off_description()` holds every answer, event and
request body the stand-in met against it. In the host: `NEEDED_ROUTES` names
`{inboxID}`, and the wire reads a session request's record (`Wire2.session_of`: the
answer's `data`), a fault of S3 that S4 needed.

Tests: new `test_opencode_2_shapes.py` (16): the cut lacks nothing the host needs, names
no machine, the shape check's reading, an event in OpenCode 1's frame is off the
description, every answer and event of a run through the stand-in holds 2.7.0's shapes,
a departure is found. `test_opencode_host_2.py` follows (`{inboxID}`, 200 for a prompt,
the fork's record). With `test_opencode_wire.py`: 67 passed. OpenCode 1's host, process,
server, environ and doctor tests: 252 passed, 1 skipped. Names check and ruff clean.

## S4: Wire2's start, session, delivery with the sweep, turns, outcome, shells, abort, reconcile, subagents

Commit `16835574a` "turns: speak OpenCode 2's inbox and turns in the host".

What it built:
- `opencode_wire.py`: `Fact` and `fact_of(event)` (busy, idle with outcome/reason/error,
  enqueued with type, delivered, cancelled, step with finish/error/tokens, child, new
  session, forked, compacted, compact failed, ask); `outcome_2`; `MARK`,
  `mint_marked_id`, `is_marked`; Wire2's routes: events `/api/event`, `status` = the
  active list (with `idle` and `running` reading it), messages newest first and paged,
  children `?parentID=`, inbox and inbox item, prompt and its body
  `{id, text, delivery: "queue"}`, plugins, shells, a permission reply and a form cancel
  with a message (for S5), `data`.
- `opencode.py`, on 2.x only (OpenCode 1's paths are unchanged): `on_event` and
  `reconcile` go to `_on_event_2` and `_reconcile_2`; the turn rule in
  `_delivered_locked` and `_open_turn_2_locked`; `_execution_ended` sweeps, then runs the
  stop walk (`_turn_over`); `_sweep` at the four moments (session loaded: the reconcile
  before Ready; an execution ended; the server back: the reconcile; given up: expiry and
  the host stopping); a `session.inbox.cancelled` the host didn't ask for loses the
  delivery; `_agents_2` (children, running while active; running shells as `shell`
  agents; a failed read not complete); the stop's `task_types` name the running shells
  (None when they can't be read); `_wait_guards` (at most 20 s, `guards_wait`);
  `OPENCODE_PASSWORD` dropped from the server's environment on 2.x; a 404 `--resume` adds
  `OpenCode 2 may not know a session started on OpenCode 1`; `tool_points()` answers
  `after: false` on a 2.x host; `command` answers unsupported for what `can` lacks; the
  listeners' text at a ready other than the start waits for the next delivery on 2.x; a
  409 to a post is tried again on 2.x.
- `fake_opencode_2.py`: `hide_active`, `mute`, `drop_clients`, `broken`,
  `fail_next(times)`, `finish_next`, `interrupt(reason)`, `shell`.

Tests: `test_opencode_host_2.py` +28, on the stand-in, each fixture end asserting the
host spoke within 2.7.0's shapes (`off_description() == []`): one marked id with
`queue`, tied by its delivery; the server's password and the dropped inherited one, the
store and `after: false`; mail sent during the person's turn goes in after it as its own
turn; a post delivered after a step ends the open turn and opens its own; an execution
alone and a compaction alone open no turn; a subagent's result opens a turn nobody
prompted; outcomes (Esc aborted, shutdown error, content-filter refusal, error, length
answer); a failed execution is an error with OpenCode's words kept; an item left by an
ended execution is posted again once under its id; one waiting at two sweeps is deleted
and `Lost` with OpenCode's error; a given-up delivery is taken out of the inbox; a cancel
the host didn't ask for; a loaded session is swept before ready, and a killed host's mail
never runs; the host stopping deletes its own items; the reconcile ties and ends a turn
the stream missed; a stop answer is a held post of the same turn; a running shell at the
stop and among the agents; a shell list that can't be read; child sessions; clear and
compact not offered; the resume sentence; the guards wait (active, failed, timed out).

Runs: `test_opencode_host_2.py`, `test_opencode_2_shapes.py`, `test_opencode_wire.py`:
95 passed (29 s). OpenCode 1's host, process, server, environ, doctor, console and plugin
tests: 349 passed, 7 skipped (93 s). Names check exit 0, ruff clean.

For the next slice (S5):
- Asks: `fact_of` reads `permission.asked` and `form.created` as `ask` facts, and
  `Wire2.permission_reply_2` and `Wire2.form_cancel` (with `NOBODY` in `opencode.py`)
  are there, but `_on_event_2` doesn't answer them yet, and no open-ask list is read at
  the reconcile; `GET /api/session/{sessionID}/permission` and `/form` are not in the cut
  yet: add them (extract script: the cut keeps `OPS` and the event list; schemas two refs
  deep).
- `/new` and a fork in the window: `_new_session_locked` follows a top-level
  `session.created` and a `session.forked` of the hosted session while a window is open;
  the old session's inbox is not yet swept when one is followed (moment four): sweep the
  old id, which `_follow_locked` has already replaced.
- A lost server: `_server_lost` marks the post `restarted`; `_reconcile_2` loses a
  restarted post found in the transcript and posts an unseen one again under its id; no
  test yet.

## Decisions the design left open

- **Where the description and the design differ on a shape** (medium; forecloses
  nothing): the description wins for the shape: (1) a step's error is
  `session.step.failed`, not a field of `step.ended`; the host reads both as one `step`
  fact; (2) an `idle` message carries the outcome but not an interrupt's reason, so the
  reconcile reads an `interrupted` it missed as `error`, not `aborted`; (3) a shell names
  no session, so the host reports every running shell of its own server (one server per
  host) as its session's; (4) `delivered` carries no kind, so the host keeps each item's
  type from `enqueued`; one it never saw enqueued opens a turn as a user item does; (5)
  messages have no `parentID`: the tie is by the delivered id alone, as the design says.
- **The mark** (low): `msg_` + 12 hex digits of the time + `moxiturns` + 8 base62
  characters. OpenCode's own ids have 14 random characters after the hex, so a chance hit
  needs 9 exact ones.
- **A 409 to a post** (low): tried again on 2.x, where the description lists 409 for the
  prompt and doesn't say what it means; on 1.x it still ends the endpoint.
- **Asks left to S5** (process): `ask` facts are read and not answered in S4.
- **S5 and S6 not built** (process): this session's context passed its 250k mark at the
  end of S4.

No switch was added; no deploy step is needed.

## The cloud session

- The notes copy: `/home/user/moxi-notes` beside the checkout, 765M, 36856 files; cloned
  before the session started, so its time can't be told. Read: `cloud-prompt-oc2-b1-build-2.md`,
  `cloud-brief-oc2-b1-build-2.md`, `b1-build.md`, `design.md` (whole), `lead-notes.md`,
  and `openapi-2.7.0.json` by queries only. Nothing I was sent to was missing.
- Not done here that a builder on the lead's computer does: the rounds commands (claim,
  next, check, merge-target, finish, switch); runs on mini-2 (Windows) and mac-1
  (macOS); the commit skill and `moxi repo rules` (commits carry no Commit-Check
  trailer); the module-shaping skill (CONTRIBUTING.md's ways instead: names checked by
  `moxi-dev check --only names`, `__all__` sorted, test helpers in the package's tests).
- Installed or worked around: `/etc/uv/uv.toml` native-tls, user `checker`, uv and the
  CA bundle copied, tini from apt: under a minute, in the background; a local branch
  `main` set at the base `5af33e296` for the checks (never pushed).
- Times (UTC): first command 12:14:56; pushes 12:17 (notes), 12:26 (S3b), 12:42 (S4),
  then this report. Test and check runs: about 8 minutes of the wall time.
- Token count at 12:43:28 UTC, from this session's transcript, once per message id:
  input 138, cache read 11,476,931, cache creation 223,620, output 99,275, 73 requests.

## Hand-in

state: left
left: S5 (the window on 2.x, `/new`, a fork made in it, resume and fork at the start, asks with no window, a lost server; section 4)
left: S6 (turns' README and CHANGELOG with the entry for S1 to S5, comms' README line)
left: the whole turns suite at this tip, `moxi-dev check --static` and `uv run --locked moxi-dev check --only lint packages/turns` (last whole suite: 8027 passed at `771c71d12`)
left: five repeats at `-n 2` of the new timed tests: `uv run --locked python -m pytest -n 2 packages/turns/tests/test_opencode_host_2.py packages/turns/tests/test_opencode_2_shapes.py` (run once here: 76 passed)
owed: Windows run on mini-2 of the changed test files: `uv run --locked python -m pytest -n 2 packages/turns/tests/test_opencode_wire.py packages/turns/tests/test_opencode_host_2.py packages/turns/tests/test_opencode_2_shapes.py packages/turns/tests/test_opencode_host.py packages/turns/tests/test_opencode_host_process.py packages/turns/tests/test_opencode_server.py packages/turns/tests/test_environ.py`
owed: the same run on mac-1 (macOS)
owed: turns' browser tests in Chromium (no page was changed): `uv run --locked python -m pytest -n 2 -m browser packages/turns/tests`
owed: Firefox and WebKit runs of turns' browser tests, and the render set, on the lead's computer
owed: the live proof (section 7) with a real 2.7.0 for what the description leaves open: what a prompt under an id already delivered answers; that a delete answers 204 for a delivered item; what a 409 to a prompt means; the plugin list's id and source for turns' plugin; the shape of `server.heartbeat`; whether `/api/shell` lists only the server's own sessions' shells
owed: section 7's live proof with a real OpenCode 2 and 1.19.6, after S5 and S6

S3b is `41d938874`, S4 `16835574a`; nothing of S5 or S6 is in the tree. A fresh builder
starts S5 from this branch's tip, reading S4's "For the next slice" first.
