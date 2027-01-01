"""The Claude endpoint's leg to its own runner: turns' internal protocol, not the contract.

The runner (the `moxi-turns` plugin) spawns the endpoint at `session.start` with
`$.process.spawn`. The two talk over two channels:

- **Endpoint to runner: JSON lines on the endpoint's stdout**, one object per line, each
  with an `"op"`. The child's stdin is a fixed string, so nothing comes back that way.
- **Runner (and gate) to endpoint: HTTP POSTs with JSON bodies to `mod.sock`**, the
  second socket in the endpoint's directory, because `$.http.fetch` speaks HTTP. Every
  answer is `200` with a JSON object, or `4xx` with `{"ok": false, "error": …}`.

The runner and the endpoint ship in one package and `hello.json` names both versions, so
this leg changes only with the package. `LEG` is its version; the endpoint's first line
names it and the runner sends nothing to an endpoint whose leg it does not speak.

Lines (endpoint to runner)
--------------------------

The first line, always first, before the runner sends anything:

    {"op": "hello", "leg": 6, "mod_sock": "<absolute path>", "stop_wait_ms": n,
     "listen_wait_ms": n, "first_ready_wait_ms": n, "prompt_wait_ms": n,
     "endpoint_version": "…",
     "pid": <endpoint pid>, "stop_after_clear": bool, "guards": [<entry>, ...],
     "guards_ok": bool, "stand_in": ["<fact>", ...],
     "after_tool_wait_ms": n, "floors": {"<row id>": n, ...},
     "after_tool_io": ["<tool>", ...]}

A headless endpoint (`--headless`, a session nobody attends) speaks the same leg; its
table never holds question mode.

`moxi_command` names the absolute Moxi command if the launcher is installed. With no
command the runner leaves `/relaunch` unregistered.

`typed_commands` is a list of objects with string fields `name`, `description` and
`argument_hint`, one per installed command. An older endpoint omits it and an older
runner ignores it. The runner posts a typed command to `/ask/typed-command` with its
`name`, raw `args`, `origin` (`composer`), current `session_id` and optional `cwd`.
The endpoint gives back a whole-number `request` and runs the handler on its own thread.
The runner posts `{"request": n}` to the same path until it gets `text` and a list of
`context` strings, or an `error`. A poll that still has no answer returns
`{"pending": true}` after a short wait. The endpoint expires an uncollected result
after 20 s. Expiry does not interrupt the handler.

`stop_wait_ms` is the session's Stop bound (`Endpoint.stop_bound_s`), decided at the
endpoint's start: `stop_handler.wait_ms`, plus `report.await_wait_ms` for a reporting
child that awaits a reply, held within the harness's `stop_ceiling_s` (the Claude runner's
`STOP_CEILING_S`). The runner waits that plus its margin for `/ask/stop`.

`first_ready_wait_ms` bounds the first `ready` of the endpoint's life that is not late
(`Endpoint.first_ready_wait_s`): 6 s on Windows, where that first ask loads the listeners'
code, unless the user set `listen.wait_ms`; else `listen_wait_ms`. Every later `ready`, a
late one and every other event keep their own bounds, and a late one leaves the first
bound for the next. The runner waits that plus its margin for that ready's context; a
runner that finds no `first_ready_wait_ms` waits `listen_wait_ms`. The runner itself waits
for this first line up to 12 s on Windows and 2 s elsewhere.

`prompt_wait_ms` is the session's prompt bound, decided at the endpoint's start: the
longest of `listen_wait_ms` and the `prompt` rows' own waits for this session. The runner
waits that plus its margin for a prompt's context; a runner that finds no
`prompt_wait_ms` waits `listen_wait_ms`.

`stop_after_clear` says whether the runner stops a `clear`'s shells through `TaskStop`
after the clear (`STOP_AFTER_CLEAR`); false, it stops none after a clear and reports
every listed one left, why `not-stopped-after-clear`.

`guards` is the guard table for Claude, which the runner matches every tool call against
in its own process (`moxi_turns.guards.run` states the rule). Each entry:

    {"id": "<module>.<name>", "calls": ["<pattern>", ...], "who": "any" | "main" | "agents",
     "match": {"<input field>": "<regex>"} | null, "match_flags": "" | "i",
     "judge": bool, "deny": "<text>", "wants": ["prompts"]?, "on_error": "allow" | "deny",
     "deadline_ms": n, "step": "call" | "ask", "log_only": bool}

`guards_ok` says whether turns' config read when the table was made; a table made while
it didn't holds no guard of the list, and the runner keeps refusing by the record of the
last table. `stand_in` names the record's facts (`removal`, `no_nested_agents`,
`ask_step`) whose stand-ins apply: a guard configured on that stands for the fact didn't
load, so the runner refuses what that guard covers by its own copy of the cover rule. A
runner that finds no `guards_ok` reads it as true, no `stand_in` as empty, and no
`log_only` as false. A `log_only` entry's break gives no line the model reads, whether the
endpoint or the runner found it: its `broken` leaves it out, and so does the runner.

`deadline_ms` is already clamped to `guards.max_wait_ms`. A covering entry with no judge
refuses with its `deny` and no trip; covering judge entries are asked on `/ask/guard`.
The runner matches `call` entries at each tool call and `ask` entries at each permission
request (Claude Code's `PermissionRequest`, which fires only when a person would be asked):
nothing covering leaves the ask to Claude Code at once, a covering data-only entry denies
it with its `deny`, and covering judge entries are asked on `/ask/guard` with `step`
`ask`. A deny answer denies the call, and the model reads its text; anything else leaves
the ask to Claude Code. A runner of leg 3 would match ask entries at tool calls, so the
step came with leg 4.

`floors` names every after-tool row (a listener row naming `after-tool`) by its id, with
its floor in tokens (0 for a row with no floor, or before its first read). While hidden
findings or reports wait, the map also names `WAKE_FLOOR_ROW` at 0, so the main-loop
trip is made even when every listener row is above the context; the row is absent once
those items are taken. An answer past the runner's wait leaves them queued. The
endpoint adds their text and asks no listener for that id. An empty map means no row:
the runner never asks `/ask/after-tool`. After a tool
call the runner asks the rows the floors let through: on the main loop (no `agentId`),
a row whose floor is above the context's tokens from the last `session.measure` is
skipped; an agent's call, or a context not known yet (none since the last SessionStart),
skips none.
`after_tool_wait_ms` is `after_tool.wait_ms`, the bound the endpoint keeps on the rows.
`after_tool_io` names the tools some after-tool row names (its `tools` option); a runner
that finds none forwards no call's input or result.

or, when the endpoint cannot start (its config is broken), its only line:

    {"op": "failed", "leg": 5, "error": "<words>"}

Then, in any order:

    {"op": "submit", "delivery": id, "kind": "start" | "deliver", "text": "…",
     "nonce": "<the window nonce>", "note"?: "…"}
        `$.prompt.submit` the text, framed under the plugin's name, with the line
        `NONCE_LINE + nonce` first (entry, below). The window nonce is random, 128 bits,
        minted per window, so no other window of this endpoint or any earlier one names
        it. The endpoint sends the next `submit` only once this one's window has closed.
        `note` comes only on a held steer's submit (`append.held`, below): the steer's
        text, which Claude Code holds as a plugin note, while `text` is a prompt that
        points at it. The runner first reads `$.session.messages({as: "api"})`. When a
        request has carried the note already (it sits in a user message before the last
        assistant message), or a main-loop turn is open whose requests carry it, the
        runner submits nothing and reports `submit.close` with `end` `carried`. When no
        user message holds the note (a /clear or a compaction dropped it), or the
        messages cannot be read, it submits `note` in place of `text`, so the steer's
        text still reaches the model. When it submitted `text`, it reads the messages
        again at the `turn.complete` of the main-loop turn that started next, and
        reports `append.held` for the delivery, ahead of that `turn.complete`, when the
        note sits in no user message before the last assistant message: no request of
        that turn carried it (a compaction inside the turn's first request dropped it).
        A read that fails there reports nothing.
    {"op": "append", "delivery": id, "text": "…"}
        `$.session.append` a user-role row into the running turn (a steer). The runner
        reports `append.done` when the call resolves without a deny while a main-loop
        turn is open, `append.held` when it resolves with none open, else
        `append.failed`. Claude Code sends the row as a plugin note with the turn's next
        request; a turn that makes no further request ends with the note unsent, and
        Claude Code holds it for the session's next request. At each main-loop
        `turn.complete` the runner reads `$.session.messages({as: "api"})`, the messages
        the next request is built from, and reports `append.held`, ahead of the
        `turn.complete`, for each steer of that turn whose text is in a user message
        after the last assistant message. A read that fails reports none held.
    {"op": "command", "request": id, "name": "clear" | "exit" | "compact",
     "stop_shells": bool}
        `$.command.run` the command; the gate re-checks it (`/gate/command`). With
        `stop_shells` (never with `exit`), before the run the runner asks
        `$.tool.check` for a `TaskStop` of each background shell and Monitor it lists,
        and any answer but `allow` reports `refused` `unsupported` with nothing run.
        Once the run returns without the gate's withdrawal, it stops each listed one
        with `$.tool.call` `TaskStop` within `SHELL_STOP_S` and reports `shells`.
    {"op": "live", "ask": n}
        Read `$.agent.list()` and `$.prompt.read()` and answer on `/live`.
    {"op": "agents", "ask": n}
        Read `$.agent.list()` and answer on `/agents`, each entry as the engine gives it.
    {"op": "recent", "ask": n, "count": k}
        Read the last `k` `(prompt, answer)` pairs from `$.session.messages({as: "api"})`
        and answer on `/recent`.
    {"op": "reply", "ask": n}
        Read the main loop's visible assistant text in the current turn so far from
        `$.session.messages({as: "api"})` and answer on `/reply`.
    {"op": "stream", "on": bool}
        Whether a watch wants the reply stream; sent only to a runner whose `session`
        report names `reply-stream`, each time it changes. While on, the runner posts
        `/report/step` (below) as the main loop's answer is written; off, or before the
        first such line, it posts none.
    {"op": "cancel", "request": id, "turn_id": "…"}
        End the running main-loop turn `turn_id` and no other, with Claude Code's
        `$.turn.abort({turnId})`; sent only to a runner whose `session` report names
        `cancel`. The runner reports `cancel.done`: `cancelled` once the abort resolved,
        `refused` with why when `turn_id` is not the turn it holds open (it ended, or
        another one runs) or the abort was refused (the turn is already ending). The
        turn's own `turn.complete` follows, `is_aborted`.
    {"op": "guards", "table": [<entry>, ...], "guards_ok": bool, "stand_in": [...]}
        The guard table again, read at a `ready` (start, resume, clear, compaction), with
        `guards_ok` and `stand_in` as on the first line; it replaces the one the runner
        holds. Sent before the `ready`'s `/ask/context` answer.
    {"op": "floors", "rows": {"<row id>": n, ...}}
        Every after-tool row's floor, sent each time one changes: at a `ready` (before
        its `/ask/context` answer), after a call of the row's listener, or when hidden
        wake items start or stop waiting (which adds or drops `WAKE_FLOOR_ROW`). It
        replaces the map the runner holds.
    {"op": "fork", "delivery": id, "text": "…", "round_timeout_ms"?: n, "name"?: "…"}
        Start a fork of the main loop with `text` as its task (the `fork` request). The
        runner spawns it with `$.agent.spawn({subagentType: "fork", prompt: <warm-up>,
        description: <name>})`, the line's `name` labelling the agent in the session's
        agent list (the subagent type when the line has none). The warm-up is the
        runner's own one-line task asking for one word and saying the task follows, so
        that the task runs as the fork's first resumed round: Claude Code announces a
        resumed round's answer to the main loop and not the first answer of a fork a
        plugin spawned. A spawn answered `{deny}`, or one that throws or names no agent,
        reports `fork.lost` `denied: …`. Else the runner holds the fork's agent id,
        reports `fork.started`, and waits for the fork's first `turn.complete`, at most
        `WARM_UP_WAIT_MS` (30 s); it reports nothing of the warm-up's answer. A warm-up
        that does not complete in that time, or ends other than `answer`, reports
        `fork.lost` `gone: …`. Then it sends `text` with
        `$.session.send({to: {agentId}, text})`; a send that throws or is not delivered
        reports `fork.lost` `gone: …`. The round's
        `turn.complete`, within `round_timeout_ms` (the asker's bound, a positive number;
        absent, `ROUND_WAIT_MS`, 120 s), reports `fork.done`; none in that time reports
        `fork.lost` `gone: …`.

    {"op": "fork.continue", "delivery": id, "agent_id": "…", "text": "…",
     "round_timeout_ms"?: n}
        Give the fork `agent_id`, which has answered, `text` as its next round (the
        `fork.continue` request), a delivery of its own. A fork the runner still holds
        (a round of it is open) reports `fork.lost` `denied: …` and nothing is sent.
        Else the runner holds the id again for this delivery and sends `text` with
        `$.session.send({to: {agentId}, text})`, which resumes the finished fork; a send
        that throws or is not delivered reports `fork.lost` `gone: …`. A delivered send
        reports `fork.started`, and the round's `turn.complete`, within
        `round_timeout_ms` as on a `fork` line, `fork.done`; none in that time reports
        `fork.lost` `gone: …`.

    {"op": "fork.cancel", "delivery": id, "agent_id": "…"}
        Stop the fork because the invocation that asked for it ended. The runner calls
        `TaskStop` for the agent id and releases the wait for its answer.

        The runner holds a fork's agent id from its spawn, and from a further round's
        line, until the fork's own `turn.complete` for that round; a /clear, a
        compaction or a resume lets go of nothing, and only the end of the process that
        holds it drops it. A warm-up or round past its bound reports `fork.lost` `gone: …`
        at once, but the fork may still be running, so the id stays held until that late
        `turn.complete`, which lets it go and reports nothing; a `fork.continue` line for
        it meanwhile reports `fork.lost` `denied: …`. A warm-up that ends other than
        `answer` and a send that fails let the id go at once. While it holds the id,
        each tool call carrying it is the fork's: the guards judge it as any call, at
        the call step and the ask step, and the runner makes no after-tool ask for it. A call
        counts as the runner's own, judged by no guard, only when it carries no
        `agentId` at all; a call with an id the runner does not hold is judged and asked
        after as any other. For a checked child fork, its `turn.complete` hook waits for
        `fork.done` to return the endpoint's decision. The runner returns that hook, then
        reports `fork.released`; only then may a retry start. It drops the engine notice
        with the exact task id, including a late notice, so only endpoint placement
        supplies report text.

Requests (runner and gate to endpoint, `POST` on `mod.sock`)
------------------------------------------------------------

`/report` — one report from the runner's ordered queue. Each carries `seq`, the queue's
own count from 1 for this load, and `kind`:

    session        {session_id, mod_version, transcript_path?, turn_id?, can?}
                                                    the runner's `$.session.id()`; a
                                                    runner loaded again in a running
                                                    session adds the `transcript_path` of
                                                    its last ready, kept in its session
                                                    record, when that ready's session id is
                                                    this one, and `turn_id`, the main-loop
                                                    turn the record held open (a carried
                                                    turn, which the runner takes as open).
                                                    `can` names what of `RUNNER_CAN` the
                                                    runner does; an older runner sends
                                                    none, and the endpoint offers none
    turn.start     {turn_id, prompted}              a main-loop `turn.start`; `prompted`
                                                    is true when the prompt that opened it
                                                    is one whose `prompt` ask the runner
                                                    made (an older runner sends none)
    turn.uncarried {turn_id}                        the carried turn is not open: 2 s on,
                                                    the session record no longer held it
    turn.complete  {turn_id, reason, is_aborted, answer, synthetic?, error_kind?,
                    error?, resets_at?}
                                                    a main-loop `turn.complete`; `answer`
                                                    is its final visible text. An error
                                                    turn with no usage is `synthetic`:
                                                    `error_kind` and `error` come from
                                                    its StopFailure (else its answer),
                                                    and `resets_at` is the stated reset
                                                    of a full usage window (ISO 8601),
                                                    else null
    submit.close   {delivery, end, reason}          a submit settled: `end` is `resolve`,
                                                    `drop` or `fail` (it rejected); a
                                                    drop's `reason` is the gate's code read
                                                    from its line, else `dropped`. Sent
                                                    whenever it settles, after a bound's
                                                    report too. `carried`: a held steer's
                                                    submit was not made, since another
                                                    request carried its note
    submit.bound   {delivery, reason}               the runner's bound: still unsettled
                                                    after 5 s with no main-loop turn open
    append.done    {delivery}                       a steer appended: `$.session.append`
                                                    resolved without a deny
    append.failed  {delivery, reason}               a steer the runner could not append
    append.held    {delivery}                       a steer appended, which its turn
                                                    ended without sending: Claude Code
                                                    holds it for the next request; or a
                                                    held steer whose own turn ended
                                                    without sending its note
    fork.started   {delivery, agent_id}             the fork's spawn resolved with its
                                                    agent id, or a further round's task
                                                    was delivered
    fork.done      {delivery, answer, reason, is_aborted}
                                                    the fork's task round completed:
                                                    `answer` is its final text, `reason`
                                                    and `is_aborted` the round's
                                                    `turn.complete`'s. For a checked fork
                                                    the response is `{fork: {delivery,
                                                    decision}}`; decision is `accepted`,
                                                    `nothing-found`, `retry`, `failed` or
                                                    `retired`
    fork.released  {delivery}                       the checked round's completion hook
                                                    returned; an arranged retry may start
    fork.lost      {delivery, reason}               the fork never answered its task:
                                                    `reason` starts `denied` (the spawn
                                                    was refused) or `gone`
    command.done   {request, state, reason, new_session_id, shells?}
                                                    `$.command.run` settled: `state` is
                                                    `ran`, `refused` or `failed`. With
                                                    `stop_shells` a `ran` carries
                                                    `shells: {stopped: [id], left: [{id,
                                                    why}], complete}`, sent once the
                                                    stop is done
    asks           {asks: [{ask, kind, title, detail: {kind, rawInput}, agent_id,
                    opened_at}]}
                                                    the whole set of the session's open
                                                    permission prompts and questions,
                                                    each time it changes: the endpoint
                                                    opens an interaction for each id that
                                                    is new and closes each one gone
    cancel.done    {request, state, reason}         a `cancel` line settled: `state`
                                                    is `cancelled` or `refused`, with
                                                    `reason` the words of a refusal
    relaunch.asked {session_id, origin, asked_at, expires_at, prompt_agent}
                                                    a typed /relaunch, at epoch seconds,
                                                    runs only for the composer origin.
                                                    The report returns {taken, reason}
                                                    without waiting for the handoff
                                                    prompt the endpoint may place.

The endpoint caches report responses by `seq`; a resend gets the same decision without
checking or placing the answer twice. Reports are keyed by their window's delivery: an
end for a window that is not the open one is logged and changes nothing. A `fork.*`
report names a delivery handed to the runner on a `fork` or `fork.continue` line; one
naming any other delivery, or one already settled, is logged and changes nothing. The
bound is a report, not a close: the endpoint fails
the open window by it only while its prompt is not admitted (entry, below).

A report is applied once, in `seq` order. One whose `seq` the endpoint has already
applied is answered `ok` and changes nothing, so the runner may send a report again when
its answer missed the runner's bound. A `seq` past the next one expected means a report
was lost: the endpoint fails the open submit window (its delivery reads `Lost`, reason
`untied: …`) rather than tie a delivery from a partial record, and closes every open ask,
since a lost `asks` may have changed the set; then it applies the report. The runner
sends `asks` again with the whole set after any report it drops, so what is open comes
back with it. A new session id (`/clear`) closes every ask of the old one. Answer:
`{"ok": true}`.

`/live` — `{ask, agents, draft, box}` (or `{ask, error}`), the answer to a `live` line.
`agents` is `$.agent.list()` unmapped, each `{id, type, status, parentId?, teammateId?}`:
the endpoint maps it, judges the `waiting` subagents (`claude_stale`) and counts the busy
entries. An integer is an older runner's own count of busy entries, read unjudged. `box`
is the prompt box as read, `draft` or `empty`, null when it could not be read (then
`draft` is true); an older runner sends none, read as null.
`agents` is null when `$.agent.list()` could not be read: unknown, which counts as busy
and never as 0. An unreadable box is sent as `draft: true`. Answer `{"ok": true}`.

`/agents` — `{ask, entries}` (or `{ask, error}`), the answer to an `agents` line. `entries`
is `$.agent.list()` unmapped, each `{id, type, description, status, parentId?,
teammateId?}`; the endpoint maps the states. `entries` is null when the list could not be
read: the list is then not complete, which counts as busy. Answer `{"ok": true}`.

`/recent` — `{ask, turns}`, the answer to a `recent` line: the last `count` `(prompt,
answer)` pairs read from `$.session.messages({as: "api"})`. Answer `{"ok": true}`.

`/reply` — `{ask, text}`, the answer to a `reply` line: the main loop's visible assistant
text in the current turn so far, read from `$.session.messages({as: "api"})`, or null
when there is none. Answer `{"ok": true}`.

`/report/step` — `{turn_id, text}` or `{turn_id, tool}`, outside the report queue, while
the stream is on: `text` is more of the main-loop turn's visible answer, the `text`
chunks of its `turn.step` streams in order, gathered for at most `STEP_EVERY_MS`; `tool`
names a tool call the turn started, its `tool` chunk, after the text before it. Thinking,
a tool's input and a subagent's steps are never posted. The endpoint tells the streaming
watches (`Endpoint.reply_text`, `Endpoint.reply_tool`). Answer `{"ok": true}`.

`/ask/stop` — `{turn_id, session_id, stop_hook_active, task_types, crons}` at a main-loop
`classic.Stop`. Answer `{"ok": true, "reason": "<text>" | null}`: a reason holds the turn
open (`block`), null lets it end. The endpoint answers within the first line's
`stop_wait_ms`.

`/ask/context` — `{event: "ready" | "prompt", source, session_id, wait_ms}` at
`classic.SessionStart` (`ready`) and `classic.UserPromptSubmit` (`prompt`). A `ready` also
carries `transcript_path`, the file Claude writes the session's records to (the hook
input's), `is_interactive`, the `isInteractive` the runner's first `session.start` carried,
as it came (left out when that carried none; the endpoint reads only true or false, as
whether a person is at the prompt), and `late: true` when the runner makes it after its
SessionStart passed (its context goes nowhere, so the endpoint keeps a reporting child's
duty line for the next prompt's answer); a `prompt` carries `text`, the prompt as the hook
got it, `origin`, its origin's kind as the runner's `prompt.submit` hook recorded it, or
null when the runner can't tie the two, and `opens`, true when no main-loop turn was open
in the runner as the hook ran. The first ask also carries `abandon_ms`, the runner's outer bound. The endpoint
runs the event once. While it is unfinished, it answers
`{"ok": true, "ask": <id>, "pending": true}`; the runner polls with
`{ask: <id>, wait_ms}`. If the runner abandons an ask after receiving its id, it sends
`{ask: <id>, cancel: true}` and the endpoint answers `{cancelled: true | false}`. A
cancelled ask, or one its abandon timer drops, puts back any wake items its answer had
taken. The final answer is `{"ok": true, "context": "<text>" | null}`, the event's
`additionalContext`. One request waits no more than 20 seconds, below Claude Code's
30-second mod HTTP limit. The whole ready wait stays inside `listen.wait_ms`
(`first_ready_wait_ms` for the first), and the whole prompt wait inside `prompt_wait_ms`.

`/ask/after-tool` — `{call: {tool, tool_use_id, agentId, is_error}, rows: [id, ...]}` after
a tool call ran (`next(e)` resolved with a result or an error, not a deny), naming the
rows the floors let through. For a tool `after_tool_io` names, `call` also carries
`tool_input`, the call's input, and `tool_response`, the result's `result` as the runner
holds it; when the body with them would pass `MAX_BODY`, it carries neither and
`tool_io_dropped: true`. The endpoint hands them only to the rows naming the tool. The endpoint asks those rows, bounded together by
`after_tool.wait_ms` from the ask's arrival; an id it doesn't know is skipped. Answer
`{"ok": true, "context": "<text>" | null}`: the rows' texts joined, which go into the
result's `context` after any guard lines. The runner bounds the trip by
`after_tool_wait_ms` plus its margin.

`/report/usage` — `{usage}`, a usage reading as Claude gave it, unparsed: the figures of a
`session.measure` whose `changed` names `context` or `rateLimits`, and at each main-loop
`turn.complete` what `$.session.usage()` answers, never a `breakdown`. Outside the report
queue; the endpoint tells the `usage` rows with the time it arrived. Answer
`{"ok": true}`.

`/gate/entry` — `{nonce, draft, agents}` from the gate, for every runner prompt as it
enters. `nonce` is the window nonce the gate read off the prompt's first
line; `draft` (bool) and `agents` are the gate's readings. `agents` is the list's
entries, as `/live` sends them, which the endpoint judges and counts; an integer, an
older gate's own count, is read unjudged; true is a list that could not be read. The endpoint admits the prompt only if the nonce names the window now
open and that window has admitted nothing yet; for a start it then re-checks the ledger
and the refusals the start asked for, with the readings. It records its answer before it
sends it. Answer `{"ok": true, "verdict": "pass"}` (the gate takes the nonce line off and
calls `next`) or `{"ok": true, "verdict": "drop", "reason": r, "text": "<one line for the
person>"}`; the gate drops a `drop` with `text` and never calls `next`. A nonce that names
no open window reads `late`, and the endpoint logs the late entry.

`/ask/guard` — `{call: {tool, tool_use_id, input, agentId, cwd?, prompts?}, guards: [id,
...], step?}` for a tool call that judge entries of the table cover (`step` absent or
`call`), or a permission ask that ask entries cover (`step` `ask`; the call then also
carries `permission_mode` and `transcript_path` from the hook input, and an ask's answer
carries no lines; a call at either step may carry `transcript_path`, which the endpoint
takes as the record path over the last `ready`'s): `input` is the call's envelope
less `tool`, `tool_use_id` and `agentId` (absent or null on the main loop); `cwd`, the
directory the call runs in, `$.session.cwd()` read in the call's hook (a subagent's own in
a subagent, and meant to follow the Bash tool's `cd`s), absent when that read failed, and
the endpoint judges against the launch directory when `cwd` is absent or not absolute;
`prompts`, the current main turn's prompts `[{origin, text}]`, when an asked entry `wants`
them. The endpoint judges each named entry within its own `deadline_ms` from the ask's arrival, so
the answer comes within the largest of them; the runner bounds the trip by that plus its
margin. An id not on the endpoint's table (it changed at a `ready`) is skipped. Answer
`{"ok": true, "deny"?: "<reason>", "lines": ["<text>", ...], "broken": ["<text>", ...]}`:
`deny` refuses the call; else `lines` (the judges' allow lines) and `broken` (one line
per guard that broke and let the call through) go after the tool's result, in that order.
A trip that fails or overruns breaks every entry it asked: the runner refuses with
"turns could not check this call with guard <id> (<why>)" when one declared `on_error`
`deny`, else adds the line "[turns] guard <id> could not check this call (<why>); it ran
unchecked." per entry that is not `log_only`.

`/hook-times` — `{samples: [{event, ms}]}` from the runner or the gate, each at most
once a minute: how long each of its hook handlers took, entry to return less the time in
`next`. The gate's events carry the prefix `gate `. The leg keeps them for the doctor
(`hooktimes`), apart from the report queue, so a lost batch costs only its samples.
Answer `{"ok": true}`.

`/run-limit/refused` — `{session_id}` from the runner, once a session, when its run-limit
stand-in refused a call after a table came. The endpoint marks the session as turns marks
every run-limit refusal (`run_limit.mark_refused`), under the session it knows, else the
body's. Answer `{}`.

`/gate/command` — `{request, agents, draft}` from the gate, for a command its runner
queued, as it comes off the queue. The endpoint re-checks it and records its decision
before it answers, as `/gate/entry` does.

`/ask/previous` — `{}` from `/previous`'s plugin (`moxi-turns-previous`), not the
runner, at each session start once the runner's mod.sock path is in its `$.state`. Answer
`{moxi_command, launcher, memory, sessions}`: the absolute Moxi command when the sessions
module is installed, else null, and whether each of the three modules is installed. The
plugin registers `/previous` only with a command, and starts that command, by its path,
for each read. An older endpoint has no such path; the plugin then registers nothing.

`/ask/hold` and `/report/hold-release` are Pi's alone (below); Claude's runner asks
neither.

Pi's runner on this leg
-----------------------

Pi's extension (`pi-extension/moxi-turns.ts`) is a second runner on this same leg, under
the endpoint's Pi half (`pi_endpoint.PiHarness`), which the extension spawns as
`moxi-turns-endpoint --harness pi`. It speaks the lines, reports and asks above, with
these differences, and the leg's version is the same: the extension refuses an endpoint
whose `hello` names another `leg`.

- Its `hello` also carries `"harness": "pi"`. It gets no `fork`, `fork.continue`,
  `fork.cancel`, `agents` or `recent` line, and has no gate: it asks no `/gate/entry` or
  `/gate/command`, and its submit lines carry no `nonce`.
- `submit` carries `refuse_draft: true` when the delivery refuses a draft, and
  `steer: true` with the steer's own text when it is a held steer: Pi keeps no held text,
  so the submit carries it. The extension then looks for the steer among the session's
  entries (its delivery id in a message's `details`); when a request carried it already
  it submits nothing and reports `submit.close` `carried`. It submits with
  `pi.sendUserMessage`; a draft in the editor with `refuse_draft` closes `drop` `draft`,
  and a running turn closes `drop` `busy-turn` (Pi rejects a user message while
  streaming). The endpoint hands the next submit only once this one's window has closed.
- `turn.start` carries `delivery`, the open window's delivery when the run is the one its
  submit started (the first `input` with source `extension` and the submit's text), and
  that ties the delivery and closes the window. The extension sends no `resolve`; one
  with no run tied to the window reads `Lost` (`untied: …`). Its `prompted` is true when
  a `before_agent_start` asked the run's `prompt`.
  A `prompt` ask carries the same `delivery`, and `api`, the model's request API.
- A `submit.close` `drop` names a delivery refusal (`busy-turn`, `draft`, ...) as its
  `reason`, which the delivery reads `Refused` with.
- `append.done` comes at the steer's `message_end`; `append.held` at a run that settled
  `aborted` before the steer's `message_end` came, ahead of that run's `turn.complete`.
- `live` is answered `{ask, draft, box}`: Pi lists no subagents.
- `session` and a `ready`'s `/ask/context` carry `session_file`, the file Pi writes the
  session to (the endpoint's record path), in place of `transcript_path`. A `ready` of
  source `compact` comes after each compaction Pi completes. Context asks are single
  requests (no `ask`, `wait_ms` or polling).
- A `prompt`'s `/ask/context` answer opens no wait. When a fired child holds the prompt,
  the answer carries `hold: {id, children, cap_s}` beside a `context` that is never empty,
  and the endpoint keeps the hold open by its id.
- `command.done` for `stop_shells` carries `shells: {stopped: [], left: [], complete:
  true}`: Pi has no background shells.

`/ask/hold` — `{hold}` at the `message_start` of the context message whose answer opened
the hold, once Pi has written the session's file. The endpoint waits on the hold's
children, each cap counted from the answer and the whole wait inside the session's prompt
bound counted from this ask, and answers `{"ok": true, "lines": ["<text>", ...]}`: an
accepted report under `Report from NAME:`, or one line naming how an invocation ended. A
hold already released, already asked, or never made answers no lines. The extension sends
the lines as one steer.

`/report/hold-release` — `{hold, reason}`: let the hold go without waiting, `reason`
`aborted` (the run was aborted during the hold) or `no-file` (the run started from a
custom message, so Pi has no file to fork from yet). A wait on it returns at once with no
lines, and a later report goes by its preset's `late_report`. Answer
`{"ok": true, "released": bool}`, false when no hold was open under the id.
"""

from __future__ import annotations

import http.server
import json
import logging
import os
import socket
import socketserver
import threading
from collections.abc import Callable
from typing import Any, BinaryIO

from . import hooktimes, unix_link

log = logging.getLogger("moxi.turns.claude")

#: This leg's version.
LEG = 6

#: Whether the runner stops a `clear`'s shells after the clear. Claude Code may no longer
#: find a task through `TaskStop` once `/clear` has run; until a live session shows it
#: does, this stays as the design has it, and turning it off keeps the order (the stop
#: after the command) and stops nothing after a clear.
STOP_AFTER_CLEAR = True
#: The `why` of a listed shell left running because the runner stops none after a clear.
NOT_STOPPED_AFTER_CLEAR = "not-stopped-after-clear"

#: The endpoint's line ops.
LINE_HELLO, LINE_FAILED = "hello", "failed"
LINE_SUBMIT, LINE_APPEND, LINE_COMMAND, LINE_LIVE = "submit", "append", "command", "live"
LINE_AGENTS, LINE_GUARDS, LINE_FLOORS = "agents", "guards", "floors"
LINE_FORK, LINE_FORK_CONTINUE, LINE_FORK_CANCEL = "fork", "fork.continue", "fork.cancel"
LINE_RECENT = "recent"
LINE_REPLY = "reply"
LINE_STREAM = "stream"
LINE_CANCEL = "cancel"

#: The request paths on `mod.sock`.
PATH_REPORT = "/report"
PATH_LIVE = "/live"
PATH_AGENTS = "/agents"
PATH_RECENT = "/recent"
PATH_REPLY = "/reply"
PATH_STOP = "/ask/stop"
PATH_TYPED_COMMAND = "/ask/typed-command"
PATH_CONTEXT = "/ask/context"
PATH_GUARD = "/ask/guard"
PATH_AFTER_TOOL = "/ask/after-tool"
PATH_USAGE = "/report/usage"
PATH_STEP = "/report/step"
PATH_GATE_ENTRY = "/gate/entry"
PATH_GATE_COMMAND = "/gate/command"
PATH_HOOK_TIMES = "/hook-times"
PATH_RUN_LIMIT_REFUSED = "/run-limit/refused"
#: Pi's two paths: the prompt's hold, asked and let go.
PATH_HOLD = "/ask/hold"
PATH_HOLD_RELEASE = "/report/hold-release"
#: Claude Code's session ends (its session-end hook, on Windows): a report the session
#: holds is settled before the answer.
PATH_SESSION_END = "/report/session-end"
#: What `/previous`'s plugin asks once the runner's endpoint is up.
PATH_PREVIOUS = "/ask/previous"
PATHS = (
    PATH_AFTER_TOOL,
    PATH_AGENTS,
    PATH_CONTEXT,
    PATH_GATE_COMMAND,
    PATH_GATE_ENTRY,
    PATH_GUARD,
    PATH_HOLD,
    PATH_HOLD_RELEASE,
    PATH_HOOK_TIMES,
    PATH_LIVE,
    PATH_PREVIOUS,
    PATH_RECENT,
    PATH_REPLY,
    PATH_REPORT,
    PATH_RUN_LIMIT_REFUSED,
    PATH_SESSION_END,
    PATH_STEP,
    PATH_STOP,
    PATH_TYPED_COMMAND,
    PATH_USAGE,
)

#: What a runner may say it can do in its `session` report (`can`), beyond what its leg
#: holds; the endpoint offers each such capability only for a runner that names it.
RUNNER_CAN = ("cancel", "reply-stream")

#: The report kinds.
R_SESSION, R_TURN_START, R_TURN_COMPLETE = "session", "turn.start", "turn.complete"
R_TURN_UNCARRIED = "turn.uncarried"
R_SUBMIT_CLOSE, R_SUBMIT_BOUND = "submit.close", "submit.bound"
R_APPEND_DONE, R_APPEND_FAILED, R_APPEND_HELD = "append.done", "append.failed", "append.held"
R_COMMAND_DONE = "command.done"
R_FORK_STARTED, R_FORK_DONE, R_FORK_RELEASED, R_FORK_LOST = (
    "fork.started", "fork.done", "fork.released", "fork.lost")
R_ASKS = "asks"
R_RELAUNCH_ASKED = "relaunch.asked"
R_CANCEL_DONE = "cancel.done"
REPORTS = (R_SESSION, R_TURN_START, R_TURN_COMPLETE, R_TURN_UNCARRIED, R_SUBMIT_CLOSE,
           R_SUBMIT_BOUND, R_APPEND_DONE, R_APPEND_FAILED, R_APPEND_HELD, R_COMMAND_DONE,
           R_FORK_STARTED, R_FORK_DONE, R_FORK_RELEASED, R_FORK_LOST, R_ASKS,
           R_CANCEL_DONE)
#: How a runner's cancel settled (`cancel.done`'s `state`).
CANCEL_STATES = ("cancelled", "refused")

#: A submit window's ends: the three of every submit, and a held steer's `carried`.
END_RESOLVE, END_DROP, END_FAIL, END_CARRIED = "resolve", "drop", "fail", "carried"
ENDS = (END_RESOLVE, END_DROP, END_FAIL, END_CARRIED)

#: The refusal codes the plugins decide on their own, with no word from the endpoint: the
#: gate's `gone` (no answer within its 1 s, no `mod.sock` path, a fault in its hook) and
#: the runner's `unsupported` (the gate is not loaded, so nothing was submitted). A drop
#: whose reason is one of these reads `Refused` with it; any other drop the endpoint did
#: not record reads `dropped`, another plugin's.
GATE_CODES = ("gone", "unsupported")

#: The first line of every runner prompt is this prefix and the window nonce; the gate
#: takes the line off as it admits the prompt, so the model never reads it.
NONCE_LINE = "moxi-turns-window: "
#: What the endpoint answers for a runner prompt whose nonce names no open window: a
#: closed window's, an earlier endpoint's, or one already admitted.
LATE = "late"

#: The longest request body the endpoint reads.
MAX_BODY = 4 * 1024 * 1024


class BadRequest(Exception):
    """A request the endpoint cannot read; answered 400."""


class LineWriter:
    """The endpoint's half of the leg: one JSON object per line on its private stdout.

    A write that fails (EPIPE: the runner is gone) calls `on_broken` once and every later
    write is dropped, since nobody reads them.
    """

    def __init__(self, out: BinaryIO, on_broken: Callable[[str], None] | None = None):
        self._out = out
        self._lock = threading.Lock()
        self._broken = False
        self._on_broken = on_broken

    @property
    def broken(self) -> bool:
        return self._broken

    def write(self, obj: dict[str, Any]) -> bool:
        return self._write((json.dumps(obj, separators=(",", ":")) + "\n").encode())

    def write_blank(self) -> bool:
        """A blank line, which the runner skips: a write that fails says nobody reads."""
        return self._write(b"\n")

    def _write(self, data: bytes) -> bool:
        with self._lock:
            if self._broken:
                return False
            try:
                self._out.write(data)
                self._out.flush()
                return True
            except (BrokenPipeError, OSError, ValueError) as exc:
                self._broken = True
                reason = f"EPIPE on the runner's line: {exc}"
        log.info("%s", reason)
        if self._on_broken is not None:
            self._on_broken(reason)
        return False


_WINDOWS = os.name == "nt"

#: Why `LegServer` refuses on a Windows whose Winsock has no Unix sockets.
NO_UNIX_SOCKETS = ("this Windows has no Unix sockets; Windows 10 version 1803 is the "
                   "first with them")


class _WinsockServer(socketserver.ThreadingMixIn, socketserver.BaseServer):
    """The leg's server on Windows, where socketserver has no Unix one: the same threads
    and handler over `unix_link.listen`. A file already at the path fails the listen; it
    is never removed."""

    daemon_threads = True
    #: The listen backlog, socketserver's own for its Unix server.
    request_queue_size = 5

    def __init__(self, path, handler):
        super().__init__(path, handler)
        self.socket = unix_link.listen(path, self.request_queue_size)

    def fileno(self) -> int:
        return self.socket.fileno()

    def get_request(self):
        return self.socket.accept()

    def server_close(self) -> None:
        self.socket.close()
        super().server_close()

    def shutdown_request(self, request) -> None:
        try:
            request.shutdown(socket.SHUT_WR)
        except OSError:
            pass
        self.close_request(request)

    def close_request(self, request) -> None:
        request.close()


if hasattr(socketserver, "UnixStreamServer"):
    class _UnixServer(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
        daemon_threads = True
        allow_reuse_address = False


#: The leg's server class, or None where this Python has none: the Winsock one on
#: Windows, socketserver's Unix server elsewhere. The module's other names import on any
#: system.
_Server = _WinsockServer if _WINDOWS else globals().get("_UnixServer")


def serves() -> bool:
    """Whether `mod.sock` is served here: this Python has a Unix socket server, and on
    Windows Winsock opens a Unix socket (`unix_link.has_unix_sockets`). Where not,
    `LegServer` refuses."""
    if _Server is None:
        return False
    return not _WINDOWS or unix_link.has_unix_sockets()


class LegServer:
    """The HTTP server on `mod.sock`. `handle(path, body)` answers each request with a
    dict (sent as `200`), or raises `BadRequest` (`400`). The server answers
    `/hook-times` itself, into `times`."""

    def __init__(self, path: str, handle: Callable[[str, dict[str, Any]], dict[str, Any]],
                 *, times: hooktimes.Recorder | None = None):
        self.path = path
        self.times = hooktimes.Recorder("claude") if times is None else times
        handler = _handler_for(_with_hook_times(handle, self.times))
        if not serves():
            if _WINDOWS and _Server is not None:
                raise OSError(NO_UNIX_SOCKETS)
            raise OSError("the Claude leg's mod.sock is a Unix socket, which this Python "
                          "has no server for")
        self._server = _Server(path, handler)
        self._thread = threading.Thread(target=self._server.serve_forever,
                                        kwargs={"poll_interval": 0.2}, daemon=True,
                                        name="turns-claude-leg")

    def start(self) -> "LegServer":
        self._thread.start()
        self.times.start()
        return self

    def close(self) -> None:
        try:
            self._server.shutdown()
        finally:
            self._server.server_close()
            self.times.close()


def _with_hook_times(handle, times: hooktimes.Recorder):
    def answer(path: str, body: dict[str, Any]) -> dict[str, Any]:
        if path != PATH_HOOK_TIMES:
            return handle(path, body)
        samples = body.get("samples")
        if not isinstance(samples, list):
            raise BadRequest("hook times without a samples list")
        for sample in samples:
            if isinstance(sample, dict):
                times.add(sample.get("event"), sample.get("ms"))
        return {}

    return answer


def _handler_for(handle):
    class Handler(http.server.BaseHTTPRequestHandler):
        server_version = "moxi-turns-endpoint"

        def address_string(self) -> str:
            return "runner"

        def log_message(self, fmt, *args) -> None:  # noqa: D401 - quiet by design
            log.debug("leg: " + fmt, *args)

        def do_POST(self) -> None:  # noqa: N802 -- http.server's name
            try:
                length = int(self.headers.get("Content-Length") or 0)
                if length < 0 or length > MAX_BODY:
                    raise BadRequest(f"a body of {length} bytes")
                raw = self.rfile.read(length) if length else b"{}"
                try:
                    body = json.loads(raw or b"{}")
                except (ValueError, UnicodeDecodeError) as exc:
                    raise BadRequest(f"a body that is not JSON: {exc}") from None
                if not isinstance(body, dict):
                    raise BadRequest("a body that is not a JSON object")
                if self.path not in PATHS:
                    self._send(404, {"ok": False, "error": f"no such path {self.path!r}"})
                    return
                answer = handle(self.path, body)
                self._send(200, {"ok": True, **answer})
            except BadRequest as exc:
                self._send(400, {"ok": False, "error": str(exc)})
            except Exception as exc:  # noqa: BLE001 - one bad request never ends the leg
                log.exception("leg request %s failed", self.path)
                self._send(500, {"ok": False, "error": f"{type(exc).__name__}: {exc}"})

        def do_GET(self) -> None:  # noqa: N802 -- http.server's name
            self._send(405, {"ok": False, "error": "POST only"})

        def _send(self, status: int, obj: dict[str, Any]) -> None:
            data = json.dumps(obj, separators=(",", ":")).encode()
            try:
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            except OSError:
                pass              # the runner gave up on this request (its own bound)

    return Handler


__all__ = ["LEG", "STOP_AFTER_CLEAR", "NOT_STOPPED_AFTER_CLEAR", "LINE_HELLO", "LINE_FAILED", "LINE_SUBMIT", "LINE_APPEND", "LINE_COMMAND",
           "LINE_LIVE", "LINE_AGENTS", "LINE_GUARDS", "LINE_FLOORS", "LINE_FORK", "LINE_FORK_CONTINUE", "LINE_FORK_CANCEL", "LINE_RECENT", "LINE_REPLY", "PATH_REPORT",
           "PATH_LIVE", "PATH_AGENTS", "PATH_RECENT", "PATH_REPLY", "PATH_STOP", "PATH_CONTEXT", "PATH_GUARD",
           "PATH_AFTER_TOOL", "PATH_USAGE",
           "PATH_GATE_ENTRY", "PATH_GATE_COMMAND", "PATH_HOOK_TIMES", "PATH_RUN_LIMIT_REFUSED",
           "PATH_HOLD", "PATH_HOLD_RELEASE", "PATH_SESSION_END",
           "PATH_TYPED_COMMAND",
           "PATHS",
           "R_RELAUNCH_ASKED",
           "R_SESSION",
           "R_TURN_START", "R_TURN_COMPLETE", "R_TURN_UNCARRIED", "R_SUBMIT_CLOSE", "R_SUBMIT_BOUND", "R_APPEND_DONE",
           "R_APPEND_FAILED", "R_APPEND_HELD",
           "R_COMMAND_DONE", "R_FORK_STARTED", "R_FORK_DONE", "R_FORK_RELEASED", "R_FORK_LOST", "R_ASKS", "REPORTS", "END_RESOLVE", "END_DROP", "END_FAIL", "END_CARRIED", "ENDS",
           "GATE_CODES", "NONCE_LINE", "LATE", "MAX_BODY", "NO_UNIX_SOCKETS",
           "BadRequest", "LineWriter", "LegServer", "serves"]
