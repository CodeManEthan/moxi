# turns' socket protocol, version 2

This is the contract between turns' endpoints and every caller. `moxi_turns` speaks it for
its callers; anything that speaks it the same way is a caller too. The legs inside an
endpoint (the Claude runner's JSON lines and its HTTP socket, a host's own connections to
its harness) are internal to the package and are not part of this contract.

Version 2 replaces version 1 whole. The two never meet on one connection: a version 2
endpoint serves only at version 2 addresses, and version 1's files and addresses are left
as version 1 left them (see "Versions").

## Finding an endpoint

Each session turns can reach has one endpoint: one turns process, keyed by its launch.

- The endpoint's name is `<harness>-<nonce>`, where `harness` is `claude`, `codex`,
  `opencode`, `copilot`, `muse`, `antigravity` or `grok`, and the nonce is minted when the
  endpoint starts. So the key is the launch, not the session id: a `/clear` keeps the
  endpoint, and its files follow the new id.
- Its caller address is `moxi.ipc.address("turns", "<harness>-<nonce>")`. On Linux and
  macOS that is the Unix socket `moxi.paths.socket_path` gives, `RUNTIME/turns/<name>.sock`
  (or a short hashed path under `/tmp/moxi-<uid>/` when that path is too long), with
  `moxi.ipc`'s lock file beside it. On Windows it is a named pipe. `RUNTIME` is Moxi's
  runtime root for turns (`moxi.paths.Layout("turns").runtime_dir()`, which
  `MOXI_TURNS_RUNTIME_DIR`, `MOXI_TURNS_HOME` or `MOXI_HOME` move).
- The endpoint keeps a directory, 0700, under version 2's own root:
  `RUNTIME/turns/v2/<harness>-<nonce>/`. It holds `hello.json` and the files of the
  endpoint's internal legs, which no caller uses. The endpoint holds its life lock
  `RUNTIME/turns/v2/<harness>-<nonce>.lock` (`moxi.files.lock`) from before it makes the
  directory until it has removed it, and then removes the lock file; on Windows it lets
  the lock go first, since Windows removes no file a process holds open. On Windows a
  clean end also removes its pipe's lock file (`moxi.ipc.sweep`).
- `hello.json` holds `address` (the caller address), `protocol: 2`, and every field of the
  `session` method's answer but `window` and `guards`, which can change at any
  `session.ready`. It is written after the endpoint listens, and rewritten, atomically,
  when the session id changes.
- A directory with no readable `hello.json` is an endpoint starting, and is left alone
  while its lock is held or has no file. When its lock is free, its endpoint ended before
  it opened, and a caller removes the directory's files, the directory and the lock file.

**By session id.** Read every `RUNTIME/turns/v2/*/hello.json`. An endpoint matches when
its current `session_id` is the id, or else when `earlier` holds it. A match counts only if
a connection to its `address` passes `rpc.hello` and its `session` answer still names the
match.

**By process id.** Walk up from the pid through its parents; the nearest ancestor that is
an endpoint's `pid` matches. Never match on `endpoint_pid` (see `session`).

**Sweeping.** A caller removes a version 2 directory only on the word of its life lock or
of `moxi.ipc.sweep(address)`, never because a connect failed. When a connect to a
directory's `address` fails, the caller calls `sweep(address)`: on `removed` or `absent` it
removes the directory's files, then the directory, then the directory's lock file; on
`live` it leaves it. On Windows `sweep` only reports, `live` or `absent`, since a pipe goes
with its server; a caller acts on those two the same way. On Windows the life lock decides
first, wherever its file is there: a free one means the endpoint is gone, and the caller,
holding it, removes the moved `mod.sock`, the pipe lock files of `address` and of
`<name>-hooks`, the directory, and then, the lock let go, the lock file. Only a directory
with no life lock file there (an older endpoint's) goes on `sweep(address)`'s word. A life
lock file with no directory beside it goes on Windows once it is free and a minute old.

**Version 1 directories.** A directory directly under `RUNTIME/turns/` with a readable
`hello.json` is a version 1 endpoint whose socket is `<dir>/sock`. A version 2 caller
matches it as it matches a version 2 one, by session id or pid. When the best match is a
version 1 directory, the caller sends version 1's own hello line,
`{"v": 1, "op": "hello", "id": 1}`, to `<dir>/sock`. If a version 1 answer comes back and
still names the match, the session's endpoint speaks version 1, and the caller reports
that (the library raises `VersionError`). If nothing answers, the match is skipped. A
version 2 caller never removes, renames or writes anything under a version 1 directory.

Any process running as the user can reach any endpoint; turns adds nothing to that trust
model.

## Framing

The wire is `moxi.ipc`'s: JSON-RPC 2.0, one message per line, UTF-8, each line ending in a
newline. A line is at most 4 MiB. Batches are refused.

- A line that is not JSON is answered -32700 and the connection stays open. A line over
  the cap is answered -32600 and the connection closes.
- The endpoint reads one message at a time per connection and answers each before it reads
  the next, so one connection's requests are served in the order sent. A method that can
  block (`wait` with a bound, `command`, `watch`, `stops.handle`) therefore wants a
  connection of its own: on a shared one it holds every later request behind it.
- The endpoint closes a connection only on an over-long line, a full write queue or a missed
  write deadline (a reader that stops reading), on a first request other than `rpc.hello`,
  after `session.gone`, or when it ends. It reads each
  request whole before it acts on it, so once a connection closes, a request sent on it was
  either acted on or never will be.

## Hello, versions and capabilities

A connection's first request is `rpc.hello`, which `moxi.ipc` answers for the endpoint.

- Params: `{"versions": [lo, hi], "capabilities": [...]}`. `moxi_turns` sends `[2, 2]`. The
  endpoint reads no client capability in version 2.
- Result: `{"version": 2, "capabilities": [...]}`, the session's capabilities below.
- No version in both ranges: error -32001, whose `data` is
  `{"client": [lo, hi], "server": [lo, hi]}`.
- A first request other than `rpc.hello`: error -32002, and the connection closes.

The session's capabilities:

| capability | Claude Code | Codex | OpenCode | ACP Claude | ACP Codex | ACP OpenCode | Copilot | Muse | Antigravity | Grok | what it offers |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `after-tool` | yes | yes | no | profile | profile | profile | profile | profile | profile | profile | an `after-tool` listener row's text reaches the model after the tool |
| `agents` | yes | yes | yes | yes | yes | yes | yes | yes | yes | yes | `agents` |
| `cancel` | yes | no | no | yes | yes | yes | yes | yes | yes | yes | `cancel` |
| `chat` | no | no | no | yes | yes | yes | yes | yes | yes | yes | `chat` and the `chat.items` notification |
| `clear` | yes | yes | yes | yes | yes | yes | yes | yes | yes | yes | `command` `clear` |
| `compact` | yes | yes | yes | profile | profile | profile | profile | profile | profile | profile | `command` `compact` |
| `deliver` | yes | yes | yes | yes | yes | yes | yes | yes | yes | yes | `deliver` |
| `environ` | yes | yes | yes | yes | yes | yes | yes | yes | yes | yes | `environ` |
| `exit` | yes | no | no | yes | yes | yes | yes | yes | yes | yes | `command` `exit` |
| `fork` | yes | no | no | no | no | no | no | no | no | no | `fork` |
| `guards` | yes | yes | no | profile | profile | profile | profile | profile | profile | profile | the guard list runs at the session's tool calls |
| `interaction-guards` | no | no | no | profile | profile | profile | profile | profile | profile | profile | policy guards at ACP interaction points |
| `interactions` | yes | no | no | profile | profile | profile | profile | profile | profile | profile | the `interaction.*` methods and notifications |
| `keep` | yes | yes | yes | yes | yes | yes | yes | yes | yes | yes | `keep` on `deliver`, `fork` and `fork.continue`, and `ack` |
| `mcp-token` | no | yes | no | no | no | no | no | no | no | no | `mcp.reload` |
| `only-if-idle` | yes | yes | yes | yes | yes | yes | yes | yes | yes | yes | `deliver` with `only_if_idle` |
| `options` | no | no | no | yes | yes | yes | yes | yes | yes | yes | `options` and `options.set` |
| `put-in` | no | no | no | no | no | no | no | no | no | no | `put_in` and `shown` |
| `reply-stream` | yes | no | no | no | no | no | no | no | no | no | `watch` with `stream`: the `reply.text` and `reply.tool` notifications |
| `reply-text` | yes | yes | no | no | no | no | no | no | no | no | listener events can carry the main loop's visible assistant text |
| `shells` | no | yes | no | no | no | no | no | no | no | no | `shells` |
| `stale-agents` | yes | no | no | no | no | no | no | no | no | no | `agents`, `facts.agents` and the busy checks read a stale `waiting` subagent `idle` |
| `steer` | yes | yes | no | yes | yes | no | no | no | yes | yes | `steer` |
| `stop-handler` | yes | yes | yes | yes | yes | yes | yes | yes | yes | yes | `stops.handle` |
| `stop-shells` | yes | yes | no | profile | profile | profile | profile | profile | profile | profile | `command` `clear` or `compact` with `stop_shells: true` |
| `turn-end` | no | no | no | profile | profile | profile | profile | profile | profile | profile | `turn.end`, where the agent can begin a turn by itself and has no idle signal |
| `usage` | yes | yes | no | profile | profile | profile | profile | profile | profile | profile | Claude Code reports its usage to `usage` listener rows; the Codex host hands each rate-limits reading to `codex_limits` rows and answers `usage.codex_limits`; usage readings the profile reports |

`profile` means the ACP profile offers the capability only when the agent version that
runs and the launch path provide it. The hello is authoritative for that live session.

On Claude Code, `cancel` and `reply-stream` are offered only once the session's runner
has said it can (turns' runner from 0.3.25 does); a session whose runner is older, or that
a connection reaches before the runner's first report, offers neither, and a caller goes
on without them.

`put-in` is offered by none of these: only the terminal host (`moxi-turns-terminal-host`),
which opens an agent tool in the person's own terminal, offers it, with `environ`. Its
`put_in` puts a text into the conversation the terminal shows by the tool's own way in,
and its `shown` says from the tool's evidence whether the text showed there.

`session`, `facts`, `watch` and `wait` are always there and carry no capability. A method or
option the session lacks is answered with the `capability` error, never a refusal. OpenCode
support is experimental. An endpoint of an older turns lacks the later capabilities
(`guards` to `stale-agents`), and a caller reads their absence as "not offered". An older
endpoint would ignore `keep` and keep nothing, so a caller sends `keep` only to a session
that offers it. On OpenCode an
`after-tool` row is still told of a finished call, observe only: its text reaches no
model, so OpenCode does not offer `after-tool`.

## Errors

**The rule.** A JSON-RPC error means the request could not be acted on as asked against this
endpoint: it was malformed, named something the session does not offer, came to an endpoint
that is ending, or asked for the stop handler another connection holds. Sent again unchanged
it gets the same error. Every reason that the session's state decides is a result value
instead (`refused`, `lost`, `failed`), because the same reasons also arrive later through
`wait`, and because `only_if_idle`, `if_turn_number` and the refusal flags ask a
conditional question: "no, a turn is open" is its answer, not a failure of the request.

| code | name | when |
|---|---|---|
| -32700 | parse error | a line that is not JSON |
| -32600 | invalid request | not a JSON-RPC request, a batch, or a line over the cap |
| -32601 | method not found | a method turns does not have |
| -32602 | invalid params | params that break this contract: an empty or missing `text`; a `ref` that is not a string, or longer than 256 bytes as UTF-8; `if_turn_number`, `refuse_draft` or `refuse_agents` without `only_if_idle: true`, or of the wrong type; `by` that is not a non-empty string or null; `senders` that is not a list of non-empty strings; a bad `until` or `timeout_ms`; a `wait` with both or neither of `delivery` and `ref`; an unknown command name; `stop_shells` not a boolean, or given with `exit`; `environ`'s `names` not a list, longer than 64, or holding something that is not a variable name; `cached` not a boolean; `keep` not a boolean, or true without a `ref`, or true under a `ref` that a kept end of the session still holds (see `ack`; after its ack the same request is taken); a `round_timeout_ms` that is not a number above 0 and at most 2147483647, or null; an `ack` without a `ref`; a `put_in` `text` without a `ref` or `ref` without a `text`, a `sender` that is not a non-empty string or null, and a `shown` without a `ref` |
| -32001 | hello refused | no version in both ranges; `data` names both |
| -32002 | hello required | a first request other than `rpc.hello`; the connection closes |
| 1001 | `gone` | the endpoint is ending or has ended |
| 1002 | `capability` | the session does not offer the method or option; `data` is `{"capability": <name>}`, for example `stop-shells` for `stop_shells: true` on a session without it |
| 1003 | `stop-handler-taken` | `stops.handle` while another connection handles stops |

**When `gone` comes.** `gone` is only for an endpoint that is ending, and an endpoint becomes
ending only through its own end conditions, never through a command's result. Until then
every method answers, `facts` included (its live read may come back `stale` or
unreadable). On Claude Code the end conditions are the end of the endpoint's process
(Claude Code ends it, as when its module unloads), the loss of its leg to the runner, and a
change or death of its parent; never a session-end hook. On Windows, where its parent
never changes, the death of the Claude Code process it was named, and a blank line on its
leg that nobody reads, take the parent's place. An `exit` that passes settles
`passed` and changes nothing else, so when Claude Code answers `/exit` with its exit dialog
instead of exiting, the endpoint keeps answering until the harness process exits.

## Values

Every result is an object with a `"kind"`. A value inside another value (`{id, ref}`, a
turn, an agent, a shell) is a plain object with no `kind`.

| kind | fields |
|---|---|
| `facts` | `session_id`, `turn_number`, `turn_open`, `turn`, `agents`, `draft`, `at`, `stale`, `ready`, `ended_at`, `box`, `live_error`, `interactions` |
| `agents` | `entries`, `complete`, `at`, `judged` |
| `started` | `delivery`, `ref`, `turn_id`, `agent_id` |
| `refused` | `delivery`, `ref`, `reason` (a delivery's); `reason` alone (a command's) |
| `lost` | `delivery`, `ref`, `reason` |
| `ended` | `delivery`, `ref`, `turn_id`, `outcome`, `answer`, `error`, `synthetic`, `error_kind`, `resets_at` |
| `ran` | `new_session_id`, `shells`, `warning` |
| `failed` | `reason` |
| `passed` | `warning` (an exit the harness's gate let through; see `command`) |
| `put-in` | `state`, `code`, `reason`, `sessions` (`code` and `reason` only when `state` is `refused`; `sessions` only from a `put_in` with no text) |
| `shown` | `state`, `code`, `reason` (`code` and `reason` only when `state` is `refused`) |
| `stop` | `turn_id`, `session_id`, `stop_hook_active`, `task_types`, `crons` (each null when the harness did not give it) |

Every value of a delivery (`started`, `refused`, `lost`, `ended`) names the `delivery` id
and echoes the `ref` the caller gave it, null when it gave none. A `started`'s `agent_id`
is null but for a `fork`'s. turns never acts on a
`ref`; `wait` only looks a delivery up by it.

**Facts.**

- `turn_number` is the current session's count of main-loop turns started; a new session id
  starts it again at 0.
- `turn_open` is true while a main-loop turn runs.
- `turn` is the open turn as its `turn.started` named it,
  `{turn_id, opening, command, started_at}`, or null. `opening` is the opening delivery's
  `{id, ref}`, or null when no delivery opened the turn: the person's own turn when
  `command` is also null, a turns command's turn (a Codex `compact`) when it is not.
  `started_at` is the wall-clock time (Unix seconds, a float like `at`) the turn began; for
  a turn the endpoint took over from an earlier load of the harness's plugin (Claude Code,
  a plugin reload mid-turn) it is the time of the takeover.
  `turn` is set in the same step that sends `turn.started` and cleared in the step that
  sends `turn.ended`. So a watch sees an open turn in its first facts or in a
  `turn.started`, never both and never neither. A turn the endpoint holds for its tie to a
  delivery (`turn_open` true, its `turn.started` not yet sent) reads `turn` null until it is
  tied, and once tied its `started_at` is still the time it began. When the endpoint closes
  a turn whose end it missed (as `error`) and opens the next in one step, it sends the old
  turn's `turn.ended` and the new one's `turn.started` in that step, so no reader sees the
  old turn after its end, or a gap between the two.
- `agents` counts the entries of `agents` whose `final` is not true and whose `state` is
  `pending`, `running` or `waiting`, and is null when the list could not be read whole
  (unknown, which counts as busy: a `deliver` with `refuse_agents` and a command refuse
  `busy-agents`).
- `draft` is true when the person has typed into the prompt box, and true when the box
  could not be read; false where the harness cannot tell. On a Codex session with a window
  it is false with `box` null, which there means the box was not read: Codex has no call
  that reads what is typed in its window.
- `at` is the wall-clock time of the read, in Unix seconds.
- `stale` is true when the turn ledger moved while the live facts were read, so the reading
  is not one moment.
- `ready` is the last `session.ready` the endpoint raised, `{source, session_id, at}`, or
  null before the first. A caller that found the endpoint after its ready reads it here
  instead of racing the watch.
- `ended_at` is the wall-clock time the endpoint recorded the end of the current session's
  last main-loop turn, or null before the first end at this session id; a new session id
  clears it. A turn the endpoint closed without its end (closed at the next turn's start)
  leaves it as it was. A caller that found the session idle reads here since when.
- `box` is the prompt box as read for this reading: `draft` when the person has typed into
  it, `empty` when not, and null when it was not read: the box could not be read, the
  live read did not answer, or the harness has no box (Codex and OpenCode). `draft` true
  with `box` null is a box that was not read, never known to hold a draft. An older
  Claude Code runner that does not send the box reads as null.
- `live_error` is why the live part did not read: `timeout` when the harness did not
  answer within the bound, `failed` when its read failed (the line to the harness closed,
  or it answered with an error or with something that could not be read); null when it
  answered.
- `interactions` is the count of open interactions a caller can answer, each with
  options or a schema; null where the session offers no `interactions` capability, and
  for Claude Code, whose interactions none can answer here.
- An endpoint of an older turns sends none of `ended_at`, `box` and `live_error`, and
  `moxi_turns` reads each as null. They are added result fields a caller of this version
  can ignore, so the version stays 2 (see "Versions"). From such an endpoint a null
  `live_error` does not say the live part answered: `draft` true with `agents` null is
  still unreadable.

The live part of the facts (`draft`, `agents`, `box`) is read from the harness within a
bound: 1 s on Claude Code, 2 s on Codex and OpenCode. Past the bound it reads unreadable:
`draft` true, `agents` null and `box` null. That refuses and never passes.

**Agents.** `entries` is a list of
`{id, kind, state, final, description, parent_id, is_fork, last_write_at}`:

- `kind` is `subagent`, `teammate` or `shell` (a Codex background terminal).
- `state` is `pending`, `running`, `waiting`, `idle`, `done`, `failed`, `stopped` or
  `unknown`.
- `final` is true when the entry's latest notice is a final one (done, failed or stopped),
  false when not, and null when the harness gives no notice to read. An entry reads `final`
  true as soon as the harness records its final notice, whether or not a main-loop turn is
  open: `agents` reads the harness's own record on every call.
- `parent_id` is the agent that spawned it, or null.
- `is_fork` is true for a fork of the session's main loop, which Claude Code lists as a
  subagent; false on every other entry.
- `last_write_at` is the newest write (Unix seconds) the stale judgment read for a
  `waiting` subagent it judged, else null.
- `complete` is false when the list could not be read whole; then `facts.agents` is null.
- `judged` is false when the session offers `stale-agents` but the endpoint could not
  judge this list: it holds a `waiting` subagent and the endpoint knows no record to judge
  it by, so each such entry keeps the harness's status and counts as live. True otherwise,
  on a harness with no judgment too. An endpoint that predates the field sends none, and
  the library reads it true.

Per harness: on Claude Code the entries are what Claude Code lists as its agents (`completed`
reads `done`, `killed` reads `stopped`), and a workflow's agents are not listed. The
endpoint judges each `waiting` subagent that is not a fork (`stale-agents`): it reads
`idle` when its own transcript's last timestamped line is at least an hour old, its last
`user` or `assistant` record is an assistant `end_turn`, and nothing it owns (the agents it
started, the output files of the background tasks it started) was written within the hour.
A transcript missing or unreadable, a record shape the endpoint does not know, and an
entry not judged within the list's 0.3 s deadline keep Claude Code's status. The endpoint
judges by the session's record, which each SessionStart names; a runner loaded again in a
running session sends the record its last SessionStart named, and an endpoint with
neither looks for `projects/<any>/<session id>.jsonl` under Claude Code's folder and takes
it only when exactly one file matches. With no record, the list reads `judged` false. On Codex
they are the collaborating agents the host has seen (`pendingInit` reads `pending`,
`errored` reads `failed`, `interrupted` and `shutdown` read `stopped`, `notFound` reads
`unknown`), and each background terminal as a `shell` entry, `running`, `final` false. A
collaborating agent named before Codex gives its status reads `pending` with `final` null.
The Codex list is not complete while the host is not connected, when a resumed load could
not read the thread's history, or when the terminals could not be listed. On OpenCode they
are the session's child sessions, `running` when busy or retrying, else `idle`, with
`final` null: OpenCode sends no final notice. On every harness a status turns does not
know reads `unknown`, with `final` null.

**Ran.** `new_session_id` is the new session's id after `clear`, and null after `compact`
and `exit`. `warning` is the warning an `exit` carried (for a session whose harness does
not report some work, that it may stop), and null otherwise. `shells` is null unless the command was given `stop_shells`, and then
`{stopped, left, complete}`:

- `stopped` lists the ids of the shells stopped.
- `left` lists each shell still running as `{id, why}`, where `why` is `timeout`, `denied`,
  `unsupported`, `unlisted` or the harness's own words.
- `complete` says whether turns could vouch for the list it stopped from. A list turns
  cannot vouch for is reported, never read as empty: when `complete` is false, `left` also
  holds one `{id: null, why: "unlisted"}`, standing for the shells turns could not name. So
  `{stopped: [], left: [], complete: true}` means nothing was running, and only that.

A shell left over does not make the command a failure: the command ran.

**Outcomes and sources.**

- `outcome` is one of `answer`, `aborted` (Esc), `error`, `refusal`.
- `answer` on `ended` is the final text of the turn that took the delivery: on Claude
  Code the assistant's final visible text, the text after the turn's last tool call if
  it made one; on a Codex host the turn's last agent message on the main thread. It is null, never "", when the turn had no text, on both harnesses
  (a Claude Code turn with no visible text, a Codex turn with no agent message or an
  empty one), and where the harness gives none (an OpenCode host). Every delivery the
  turn took, steers included, ends with the same `answer`. On Claude Code a steer can go
  in after the turn's last request: Claude Code holds it
  for the session's next request, and that turn's `turn.ended` does not name it. The steer
  then opens a turn of its own, ahead of every queued delivery, whose prompt is a short
  line saying a note came with it (Claude Code sends the held text beside that prompt).
  The session's `prompt` listeners read the steer's text as that prompt's `text`. That
  turn's `turn.started` and `turn.ended` name the steer as `opened`, and its `ended` is
  that turn's end. When another turn's request carried the held text first (the person's
  prompt, or a delivery that went ahead of the steer), no turn of its own runs: with that
  turn still open the steer joins it, as a `turn.steered` of it, and ends with it; else it
  ends with that turn, whose `turn.ended` went out without naming it. When Claude Code no
  longer holds the text by then (a `/clear` or a compaction dropped it), the steer's own
  text is that turn's prompt. When the steer's own turn ended with no request of it
  carrying the held text (a compaction inside its first request dropped it), that turn's
  `turn.ended` does not name the steer, though its `turn.started` did, and the steer
  opens one more turn, whose prompt is its own text where Claude Code no longer holds it.
  It does so once: the end of that further turn is the steer's end.
- `error` on `ended` is the harness's one-line turn error when it supplied one, else null.
- `source` is one of `startup`, `resume`, `clear`, `compact`, or null when the harness did
  not say.

**Refusals.** A delivery's refusal `reason` is one of:

- `busy-turn`: a turn is open, or a delivery is in flight or held (`only_if_idle`).
- `stale-turn`: the turn number moved from `if_turn_number`.
- `draft`: there is a draft in the prompt box (`refuse_draft`); an unreadable box counts,
  and so does every Codex window, whose box can't be read.
- `busy-agents`: a subagent is live (`refuse_agents`); an unreadable list counts.
- `idle`: a steer with no turn running to take it.
- `loading`: a Codex host has no accepted load.
- `dropped`: another plugin's hook dropped the prompt.
- `unsupported`: the harness turned it down after the endpoint offered it (the Claude Code
  gate is not loaded).

A command's refusal `reason` is one of `busy-turn`, `stale-turn`, `draft`, `busy-agents`,
`not-allowed` (no consent), `in-flight` (one is already running), `rate` (one was accepted
in the last 60 s), `loading` (`clear` or `compact` on a Codex host with no accepted load) and
`unsupported` (the harness has no way at run time; with `stop_shells`, the harness turned
the stop down before the command ran).

`gone` is not a refusal on the wire: a delivery whose endpoint ends reads `lost`, and a
request to an ending endpoint gets the `gone` error.

**Lost.**

- A `lost` `reason` that starts with `untied` or `expired` was decided by an endpoint that
  lives on: the delivery's submit closed with no turn tied to it (on Claude Code, a resolve
  with no turn in its window, a rejected submit, or the runner's bound; on Codex, a request
  Codex was sent that the host could not tie to a turn), or the harness neither started nor
  refused it within 300 s. The first settles one delivery.
- A `reason` that starts with `unknown delivery` means the endpoint holds no record of the
  delivery: an id it did not mint or settled long ago, or a `ref` no delivery of it
  carries. Nothing recorded the text.
- Any other `lost` means the endpoint went away (a reload, a crash, the session ended): a
  caller looks for the endpoint again.
- `moxi_turns` adds one `lost` reason, `unanswered`, for a delivery whose outcome it could
  not learn (see "Unanswered calls"). No endpoint sends it.

**Failed.** A `failed` `reason` that starts with `expired` is the endpoint's own bound: a
command handed to the harness that it does not settle within 300 s. `timeout` means the
call's own wait (`timeout_ms`) passed first, and the command may still run. `moxi_turns`
adds `unanswered` for a command it wrote and got no answer to, and `not-exited` (see
`command`).

### Per-harness notes

- **Claude Code.** A delivery whose submit failed before the endpoint admitted its prompt
  never runs: the prompt is dropped where it would enter. So a caller that hands the text
  again after such a `lost` delivers it once.
- **Claude Code, `fork`.** The runner spawns a background fork of the main loop with a
  one-word warm-up task of its own, waits for the warm-up's answer (30 s at most), then
  sends `text` as the fork's first resumed round; that round's answer is the delivery's.
  The runner labels the fork with the line's `name`; a `fresh` line spawns a general
  subagent with `text` as its prompt and no warm-up. Claude Code announces a resumed
  round's answer to the main loop, which it does not do for the first answer of a fork
  a plugin spawned, and the runner leaves that notice as Claude Code sends it, but for
  a checked child fork (`drop_notice` on its line), whose notice it drops so the agent
  reads the placed report once. A refused spawn reads `lost` `denied`. A warm-up with
  no answer in
  30 s or one that ends other than with an answer, a task or round Claude Code does not
  deliver, and a round with no end within its bound (the asker's `round_timeout_ms`, or
  120 s when it set none) read `lost` `gone`. `fork.continue` sends
  its text to the fork the same way. The runner holds the fork's agent id from the spawn
  (or the round's send) until the fork's own `turn.complete` for that round; a `/clear`, a
  compaction or a resume lets go of nothing. A warm-up or round past its bound reads `lost` `gone` at once, but the
  fork may still be running, so its id stays held until that late `turn.complete`, which
  lets it go and settles nothing further; a `fork.continue` the runner gets for it
  meanwhile reads `lost` `denied`. While it holds it, the fork's
  tool calls are judged by the guards at the call and ask steps and get no after-tool
  ask; a call with an agent id the runner does not hold is judged and asked after as any
  agent's, and only a call from the runner's plugin with no agent id is the runner's own.
- **Codex host.** A turn ends only on Codex's own word: its `turn/completed` (whose status
  gives the outcome), a change of the thread to a non-active status with no
  `turn/completed` for the open turn within a short grace (the turn ends `error`), a load
  whose answer shows the turn gone, or a dead app-server. The Stop and Interrupt hooks
  close nothing: between Stop and `turn/completed` the turn is still open. Once a Stop is
  answered without a block the turn is ending: Codex may complete it at any moment and can
  leave a text it takes then unanswered, so it takes no more steers. A `deliver` waits and
  starts a new turn after `turn/completed`, and a `steer` is refused `idle`, as with no turn
  running. A delivery reads `refused` only when Codex did not take its text (the request
  was never sent, or Codex answered it with an error). A `turn/start` Codex was sent but
  that the host cannot tie to a turn (no answer came, or Codex took the text into a running
  turn the host had already reported or could not name) reads `lost` with a reason
  starting `untied`. A `turn/steer` that gets no answer within the host's 30 s request
  bound reads `lost`.
- **OpenCode host** (experimental). A delivery's turn is the one whose reply names the
  host's posted message as its parent. A turn that goes idle with no such reply is the
  person's, and the delivery reads `lost` with a reason starting `untied`. At each
  main-loop idle the host asks the stop handler before it ends the turn; a non-empty
  answer is posted into the idle session as one prompt of the same turn.

## Methods

Params are an object; a missing optional param takes its default. In short:

| method | params | result |
|---|---|---|
| `session` | `{}` | `<session>` |
| `facts` | `{}` | `<facts>` |
| `relaunch.ask` | `{session_id}` | `{asked_at}` |
| `agents` | `{}` | `<agents>` |
| `shells` | `{}` | `{entries, complete, at}` |
| `deliver` | `{text, ref?, only_if_idle?, if_turn_number?, refuse_draft?, refuse_agents?, keep?, invocation?}` | `{delivery, ref, result?}` |
| `steer` | `{text, ref?, restart_limit?}` | `{delivery, ref, result?, limit_restarted?}` |
| `fork` | `{text, by, ref?, keep?, round_timeout_ms?, name?, fresh?, report?}` | `{delivery, ref, result?}` |
| `fork.continue` | `{delivery, text, ref?, keep?, round_timeout_ms?}` | `{delivery, ref, result?}` |
| `wait` | `delivery` or `ref`, `until`, `timeout_ms` | `{result}` or `{pending: true}`, with `delivery` when asked by `ref` |
| `ack` | `{ref}` | `{ref, removed}` |
| `command` | `{name, if_turn_number?, timeout_ms?, stop_shells?}` | `{result}` |
| `watch` | `{stream?}` | `{facts, stream?, reply?}`, then notifications |
| `stops.handle` | `{}` | `{}`, then `stop.asked` notifications |
| `stops.answer` | `{ask, reason}` | `{taken}` |
| `environ` | `{names}` | `{values}` |
| `usage.codex_limits` | `{cached?}` | `{payload, received_at}` |
| `mcp.reload` | `{}` | `{reloaded, servers}` |
| `report.accepted` | `{invocation}` | `{state, end}` |
| `report.ended` | `{invocation, end, reason?, by?}` | `{taken, state, end}` |
| `launched` | `{invocation, launch?, session_id?}` | `{taken, state, end}` |
| `invocation` | `{invocation}` | `{state, end}` |
| `invocation.register` | `{invocation, child, hold?, wait_s?, launch_s?, lifetime?, delivery?, late_report?, keep_open?, lost_notice?}` | `{state, end}`, or `{state, invocation}` when owed |
| `invocation.renew_life` | `{invocation, check_only?}` | `{taken, state, end}` |
| `report` | `{text}` | `{held, reason, invocation}` |
| `interactions` | `{}` | `{interactions}` |
| `interaction.answer` | `{interaction, option?, action?, content?}` | `{taken}` |
| `chat` | `{since?}` | `{items, cursor, more}` |
| `options` | `{}` | `{options}` |
| `options.set` | `{config_id, value}` | `{taken}` |
| `cancel` | `{}` | `{result}` |
| `turn.end` | `{turn_id}` | `{taken}` |
| `put_in` | `{text?, ref?, sender?}` | `<put-in>` |
| `shown` | `{ref}` | `<shown>` |

`text` is a non-empty string. `ref` is a string of at most 256 bytes as UTF-8, or absent
or null.

**No loop handler waits on the harness.** `session`, `shells`, `deliver`, `steer`, `fork`,
`fork.continue`, `environ`, `report.accepted`, `report.ended`, `launched`, `invocation`,
`invocation.renew_life`,
`report`, `options`, `interactions`, `interaction.answer`, `turn.end` and a `wait` with
`timeout_ms` 0 answer from the endpoint's own record, at once, and `ack` from its record
and turns' state folder. `facts` and `agents` answer within the harness's live bound
(above) whatever the harness is doing. The first `chat` read may wait for a bounded
`session/load`, and `options.set` waits for the agent's bounded setting call; their RPC
handlers run on answering threads, as do `cancel`, `wait` with a bound, `command`,
`usage.codex_limits` (one app-server request, unless `cached`), `mcp.reload` (the host's
settle, bounded by its deadline), and `put_in` and `shown` (the tool asked, or a `put_in`
of the same ref waited for, within a bound short of the library's read). The long-lived `watch` and `stops.handle` wait for their
own events without blocking the loop.

### `session`

Result: `{harness, pid, endpoint_pid, session_id, earlier, cwd, nonce, started,
endpoint_version, mod_version, cache_source?, agent_model?, cache_store?, agent_version?,
transport?, trouble?, after_tool_dropped?, window?, guards?, code}`.

- `harness` is one of the names under "Finding an endpoint". A caller with no note for a
  name treats it as a harness it knows nothing about and reads what the session offers
  from the hello's capabilities.
- `pid` is the harness process, the root of the session's process tree.
- `endpoint_pid` is the process that serves the endpoint, fixed for its life. A caller that
  names the session's tree uses `pid`; a caller that names the endpoint itself uses
  `endpoint_pid`. On Claude Code `pid` is Claude Code and `endpoint_pid` the endpoint
  process it runs as a child. On a Codex or OpenCode host the endpoint runs inside the host,
  so both are the host's pid; under a Codex launch run inside a caller's process, both are
  that process's pid.
- `session_id` is the current session id, null before the harness names one; `earlier`
  lists the earlier session ids of the same launch.
- `cwd` is the session's working directory; `nonce` the endpoint's; `started` the
  wall-clock time it started.
- `endpoint_version` is turns' package version; `mod_version` the version of the endpoint's
  harness-side code where there is one, else null.
- `cache_source` is where the harness keeps its sessions, as its host read it: OpenCode's
  session database, or the `sessions` folder of the Codex home the host's app-server runs
  with. `agent_model` is
  `{agent, model}`, the agent a prompt that names none runs on and its model, as the host
  read them. `cache_store` names the kind of store the harness keeps the session in
  (`opencode-2` for an OpenCode 2 session); it says nothing about what a reader of that
  store can do. Each is absent when the harness did not report it.
- `agent_version` is the version an ACP agent reported of itself in its `initialize`
  answer (`agentInfo.version`): the version of the process that answered, not of the
  configured command's first word. Absent on another host and when the agent reported
  none.
- `transport` is `acp` on an ACP host, `terminal` on the terminal host, and absent on
  another endpoint.
- `trouble` is absent when the endpoint is healthy, and otherwise gives the host's current
  load warning or failure.
- `after_tool_dropped` is absent until an after-tool row that names a tool got a call of
  it without the call's input and result, because they would not fit a message; then it
  maps each such row's id to how many calls came so.
- `window` says whether a person is at the session's prompt, as the harness itself said.
  On a Claude Code session's own endpoint it is the `isInteractive` Claude Code gave at the
  session's start, as the runner passed it on at the last ready (a start, resume, clear or
  compaction): `true` or `false`, and absent for any other value, for none, and before the
  first ready. Turns' headless Claude host sends `false`. Every other endpoint leaves it
  out. Absent means turns can't tell, and a caller counts it as no window.
- `guards` lists the ids of the guard table the session runs now: on a Claude Code
  session's own endpoint, the table it last handed the runner, in its first line or at a
  ready, whichever came later. A guard switched on since is not in it until the next ready;
  an empty table is `[]`. It is absent before any table went out, and on every other
  endpoint.
- `code` is `{state, packages, since, why, asked, asks}`. `state` is `current`, `old` or
  `unknown`; `packages` lists the short names of changed packages when old; `since` is
  the update's Unix time when known, and null unless old; `why` explains an unknown
  reading and is null otherwise. The answer never waits for installed files to be
  compared: while they are, `state` is `unknown`, and a later `session` gives what was
  found. `hello.json` keeps the reading of when it was written. `asks` is true while
  this process holds an old-code line for its session (`OLD_CODE_LINE_ENV`), which it
  gives the main agent once its code is old; a caller reads an absent `asks` as false.
  `asked` lists the Unix times the process counted that line as given, at most two, and
  is empty while `asks` is false; a process from before `asks` always sends it empty. A
  core from before held-code readings reports `unknown` with its reason.

`moxi_turns` calls `session` right after `rpc.hello` on every connection it opens.

### `facts`

Result: `<facts>`. The endpoint reads its ledger, then the live facts, then the ledger
again; `stale` says whether the ledger moved between.

### `relaunch.ask`

Pass `{session_id}` with a non-empty string. The result is `{asked_at}` with the epoch
seconds when the person typed `/relaunch`, or null when the id is no longer current or
has no standing request. The person's next submission and a change of session id end
the request. It expires after one hour. This method reads only.

### `agents`

Result: `<agents>`, read from the harness's own record on each call. Needs `agents`.

### `shells`

Result: `{entries, complete, at}`, the running Codex terminals whose output this host has
seen on its own thread. Each entry is `{id, tail, tail_cut, tail_at}`. `id` is Codex's
process id. `tail` holds at most the last 4096 bytes, decoded as UTF-8 with bad bytes
replaced. `tail_cut` says earlier output is absent, and `tail_at` is the wall-clock time of
the last delta. A command with no output yet has `tail` and `tail_at` null. The host drops
an entry when Codex completes the command. It keeps at most 64 entries in start order;
`complete` is false once it drops the oldest at that bound. `at` is the read's wall-clock
time. Needs `shells`, which only a Codex host offers.

### `deliver`

Params: `text`; `ref`; `only_if_idle` (boolean, default false); `if_turn_number` (integer
or null), `refuse_draft` and `refuse_agents` (booleans), all three valid only beside
`only_if_idle: true`; `by` (a non-empty string, or null), the module that asked; `senders`
(a list of non-empty strings, default empty), the names the text speaks for; `keep`
(boolean, default false; true needs a `ref` and the `keep` capability): the delivery's end
is kept until the caller acks its `ref` (see `ack`); `invocation` (an invocation id), on a
session stamped with a report duty (`MOXI_TURNS_REPORT`): the text is a later brief of a
child that lives with its parent, for the firing that minted the id. The endpoint puts the
child's duty line ahead of the text, and when the turn the delivery opens starts (its
prompt, or its tie), the duty moves to that invocation, with a fresh candidate and tries;
an earlier invocation still open then ends `failed`. A session with no report duty refuses
it as invalid params.

`by` and `senders` change nothing about how the delivery goes in. The endpoint hands them
to the session's `prompt` listeners on the prompt the delivery raises, as `delivery_by`
and `delivery_senders`, so a listener can tell a delivery from the person's own prompt and
whose words it carries. A prompt turns did not hand in has both null.

Without `only_if_idle`: a new turn now if the session is idle, else when the running turn
ends. Deliveries are not coalesced: two are two turns, in the order handed. On a Codex host
with no accepted load, the delivery waits until a load is accepted.

With `only_if_idle: true`: a new turn, only if no turn is open. With `if_turn_number`, only
if the turn number still equals it. `refuse_draft` refuses on a draft in the prompt box,
`refuse_agents` while a subagent is live. A delivery already handed to the harness or held
for the running turn counts as an open turn. A Codex host with no accepted load refuses
`loading`. Needs `only-if-idle`.

Result: `{delivery, ref, result?}`. `delivery` is the delivery's id and `ref` echoes the
caller's. The endpoint answers once the delivery is recorded and the checks it decides from
its own record have passed; it never waits on the harness. `result` is present only when
one of those checks refused the delivery: `busy-turn`, `stale-turn`, `loading`, or
`unsupported`. A check that needs the harness (`draft`, `busy-agents`) and every refusal
the harness gives come as the delivery's settled value, through `wait`. Where the delivery
takes effect every check runs again against the session as it is then (on Claude Code as
the prompt enters, on an OpenCode host as the host reads the session's status just before
it posts, on a Codex host before it sends `turn/start`), so a turn that began after the
answer refuses the delivery; that refusal settles it `refused`.

### `steer`

Params: `text`, `ref`, `by`, `senders` (`by` and `senders` as `deliver`'s) and
`restart_limit`, a boolean, false when absent. Needs `steer`.

The text into the running turn. The endpoint records the delivery and answers as
`deliver` does: `{delivery, ref, result?}`, with `result` present only when a check the
endpoint decides from its own record refused the steer: `idle` when no turn runs, `loading`
when a Codex host has no accepted load, or `unsupported`. The harness's take comes later:
the delivery's `started` value and the `turn.steered` notification arrive when the harness
confirms it took the text, and its `ended` is that turn's end. A steer is either taken into
the turn that is running or settles `refused` `idle`. It becomes a turn of its own only on
Claude Code, when the turn it went into ended before any request carried the text (see
`turn.ended`): its `ended` is then that later turn's end, or the end of the turn whose
request carried the text first. Either way the text runs once, so a caller that falls back
to `deliver` on `idle` runs the text once whichever way the race went. Steers reach the harness in the order the endpoint recorded them. A steer the harness
neither confirms nor refuses within 300 s settles `lost`, with a reason starting `expired`.

A caller that wants a steer where the session can take one, and a turn of its own where it
cannot, calls `steer` and, on a `refused` `idle` or `loading` it received (in the answer's
`result` or from `wait`), calls `deliver` with the same text. It falls back only on a
refusal it received; on an unknown outcome it waits for the steer's value.

`restart_limit: true` says the text is a prompt the person typed. In a child session that
owes its parent a report and has a seconds run limit, the limit's seconds count again from
this steer, from the moment the endpoint admits it, and the endpoint adds one line to the
text saying so and how many seconds that gives (left out once the turn's calls are
spent). The answer then carries `limit_restarted`, true when the seconds started again. It
is false, and the text goes in as any steer's, in any other session, where the harness's
guards cannot read the restart, and until the endpoint knows that the parent's endpoint
takes `invocation.renew_life`. A steer the harness then does not take (refused, lost or
expired) no longer counts: the seconds count from the latest restart still standing in that
turn, else from the turn's start. The turn's call count never starts again. An endpoint older
than this option ignores it and answers no `limit_restarted`.

### `fork`

Params: `text`, the fork's task; `by`, the asking module's name (a non-empty string,
required); `ref`; `keep`, as `deliver`'s; `round_timeout_ms`, a number of milliseconds above
0 and at most 2147483647 (about 24.8 days, the longest timer a runner keeps), or null: how
long the harness's half waits for the fork's answer to its task before the fork reads
`lost` `gone`. Absent or null, the harness's half waits its own default (120 s on Claude
Code). `name` labels the agent in the session's agent list (absent, Claude Code's runner
labels it with its subagent type); `fresh` starts a subagent
with no context instead of a fork; `report`, a child fork's check (`invocation`,
`fields`, `references`, `tries`, `nothing_found`, `deliver_nothing_found`, `cwd`),
makes the endpoint check each round's answer before it is returned, a refusal going
back as the next round's text. An endpoint of an older turns ignores these, as it
ignores any param it does not know, and waits its default. Needs `fork`.

Starts a fork of the session's main loop (or, `fresh`, a new subagent): an agent that
holds the session's conversation up to now and runs `text` as its task beside the main
loop. It holds no slot and waits on
no turn: it is handed on at once, whatever turn runs, and a `deliver` or `steer` made
while it runs goes as it would without it. The endpoint records it and answers as
`deliver` does, `{delivery, ref, result?}`, with `result` present only when the session
cannot fork now (`unsupported`).

Its values: `started` once the harness has started the fork, with `agent_id` naming it
(`turn_id` is null); `ended` once the fork has answered its task, with `outcome` and
`answer`, the fork's final text (`turn_id` null); or `lost`, with a reason starting
`denied` when the harness refused to start the fork, or `gone` when the fork went away
with no answer, the endpoint's end among them (`gone: ` and the endpoint's reason). A fork has no
endpoint bound of 300 s: the harness's half bounds its own waits, the wait for the task's
answer by `round_timeout_ms`.

`by` names the asker to turns. The fork's answer comes back to the session by the
harness's own way, if it has one; turns adds no delivery of its own for it.

### `fork.continue`

Params: `delivery`, the id of a fork's delivery (its `fork`, or an earlier
`fork.continue`); `text`, the round's task; `ref`; `keep`, as `deliver`'s;
`round_timeout_ms`, as `fork`'s, for this round's answer (a round asked without it waits the
default, whatever bound the fork's own task had). Needs `fork`.

Gives the fork, which has answered, its next round: a new delivery, asked by the fork's
own asker, that runs `text` in the fork's conversation as it stands. It answers as `fork`
does. The fork must have answered: the named delivery ended with an answer and no later
round of the fork is still open.

Its values are a fork's: `started` once the round went in, with the fork's `agent_id`;
`ended` with the round's `outcome` and `answer`; or `lost`, with a reason starting
`gone` when the endpoint knows no fork by that delivery (an id it did not mint, or one
settled long ago), the fork never started, the named round was lost, or the fork went
away with no answer, and `denied` while a round of the fork is still open. Each round's
answer comes back to the session by the harness's own way, as the fork's first did.

### `wait`

Params: exactly one of `delivery` (the id) and `ref`; `until`, `started` or `ended`;
`timeout_ms`, a number of at least 0, or null to wait as long as the endpoint lives.

Waits for the delivery's value. Until `started`: `started`, `refused` or `lost`. Until
`ended`: `ended`, `refused` (the delivery never went in) or `lost`. A delivery id this
endpoint did not mint, or one settled long ago, answers `lost` with a reason starting
`unknown delivery`. A delivery handed to the harness that the harness neither starts nor
refuses within 300 s settles `lost`, with a reason starting `expired`, and the next held
delivery goes in.

Result: `{result: <value>}`, or `{pending: true}` when `timeout_ms` passed first.

With `ref`, the wait is for the endpoint's newest delivery carrying that `ref`, in flight or
among the settled ones it keeps, and the answer, `{result}` or `{pending: true}` alike, also
carries that delivery's id as `delivery`, so the caller can go on waiting by id. With no
delivery carrying it, the endpoint reads the newest kept end of its session carrying that
`ref` (see `ack`), an earlier endpoint's of the same session among them, and answers it
with its delivery's id. With neither, the answer is `{delivery: null, result: <lost>}`,
with a reason starting `unknown delivery`.

### `ack`

Params: `ref`, a kept delivery's `ref` (required). Needs `keep`.

**Kept until acked.** A `deliver`, `fork` or `fork.continue` asked with `keep: true` has its
end kept. When the delivery settles, whatever settles it (the harness, a refusal, the
endpoint's 300 s bound, or the endpoint's own end, which settles every open delivery
`lost`), the endpoint writes its `started` and `ended` values to turns' state folder
(`STATE/turns/kept/`), with its id, `ref`, kind, asker (`by`; a round's is its fork's), the
session's ids and the time it settled. The endpoint leaves a kept delivery out of the
settled deliveries it drops for space, so `wait` by id or by `ref` reads the same end at
every read. Once the endpoint has ended, `moxi_turns` reads the end from the state folder:
a wait that finds nothing listening, or gets the `gone` error, returns the kept end of its
`ref` before it would return `lost`. A later endpoint of the same session answers a `wait`
by that `ref` from the state folder too. A `deliver` or `fork` answered with the `gone`
error was never taken, so nothing is kept for it. turns removes no kept end by age;
`moxi doctor` lists each one older than a day with its `ref` and asker.

**One kept end per `ref`.** A `keep` under a `ref` that a kept end of this session still
holds, one not acked yet, is answered invalid params, its message naming the `ref`, and
nothing is recorded. The end holding it may be a kept delivery of this endpoint, open or
settled, or a kept end in the state folder, an earlier endpoint's of the same session among
them. So no kept end ever replaces another, and the asker gives each kept delivery a `ref`
of its own. A `ref` asked without `keep` is never refused for this.

`ack` removes the kept end of `ref`: from the endpoint's record (the delivery then counts
among the settled ones it may drop) and from the state folder, this session's earlier
endpoints' ends included. Result: `{ref, removed}`, `removed` true when a kept end was
removed. An ack of a `ref` with no kept end succeeds and removes nothing, so a second ack is
harmless. A delivery carrying `ref` that has not settled yet is left alone: its end is kept
when it settles, so a caller acks only once the delivery has settled (`wait` returned its
end) or can never hold one (no delivery carries the `ref`). For an endpoint that has ended,
`moxi_turns` performs the ack on the state folder itself.

### `command`

This method gives callers the three session commands below. Commands installed for a
person to type in Claude Code use the runner's private leg, described in
[claude_leg.py](../src/moxi_turns/claude_leg.py).

Params: `name`, `clear`, `exit` or `compact`, each needing the capability of the same name;
`if_turn_number` (integer or null); `timeout_ms` (a number of at least 0; absent or null
waits 30000 for `clear` and `exit` and 330000 for `compact`, plus 10000 with
`stop_shells`); `stop_shells` (boolean, default false, valid with `clear` and `compact`
only; true needs `stop-shells`).

Runs `/clear`, `/exit` or a compaction. Only with consent: the user's turns config
`commands.allow`, or the launch's `MOXI_TURNS_COMMANDS` grant in the session's
environment. The grant is bound, `<session id>:<commands>`, or bare, `<commands>`, where
`<commands>` is a comma list. A bound grant counts only while the id it names is the
session's current id or one of its earlier ids (`session`'s `earlier`), so it survives a
`/clear`, and a harness started by hand inside the session, under an id of its own,
gets nothing from it; one with an empty id or a second `:` counts as absent. A bare grant
counts wherever it reaches. Only one in flight, one accepted per 60 s across all three,
and only from an idle snapshot: no open turn, no live subagent, no draft. With
`if_turn_number`, only if the turn number still equals it. The checks run again where the
command takes effect.

Result: `{result: <ran | refused | failed | passed>}`. There are two bounds. The endpoint
settles a command handed to the harness `failed`, with a reason starting `expired`, 300 s
after it was handed, which frees the slot for the next one (the 60 s rate still applies).
`timeout_ms` bounds only how long this call waits: past it the answer is `failed`
`timeout`, and the command may still run.

- **`clear`** reads `ran` with the new session's id. On Codex the host opens a new thread
  on the same app-server, and the session moves to it, with one `session.ready` of source
  `clear`, once Codex has taken the thread's first item. A clear that fails before that
  settles `failed` and leaves the session on its old thread. The new thread's first turn
  carries the listeners' start context. In a Codex window `clear` is refused `draft`; a
  `compact` there runs, since it reads no draft.
- **`compact`** reads `ran` with `new_session_id` null. Compaction is confirmed by the
  session, not by the call's return: the endpoint settles a handed `compact` `ran` at the
  next `session.ready` with source `compact`, and `failed` when the harness answers an
  error or no such ready comes within its 300 s bound. A compaction often takes longer than
  30 s, so a caller's wait should outlast that bound. A harness or version where the call
  is missing settles `refused` `unsupported`. On Codex a compaction may run as a turn of its
  own: its notifications carry `command: "compact"`, and it counts in `turn_number` like
  any turn. On OpenCode the host compacts with the model of the session's last answer, or
  the launch's model option; with neither it settles `failed`.
- **`exit`** cannot be confirmed by the endpoint, which the harness ends before or as it
  exits. When the harness's gate lets an `exit` through, the endpoint answers `passed` at
  once (or at its own end, if that comes first). The caller then watches the harness
  process that `session` names as `pid` (its identity taken before the request) and reads
  the exit as run once that process has ended, or as failed (`not-exited`) when it still
  runs 5 s after `passed`. `moxi_turns` does this and answers `Ran` or
  `Failed("not-exited")`; a caller never sees `passed` from the library.

**`stop_shells`.** With `stop_shells: true`, `clear` or `compact` also stops the session's
background shells: on Claude Code its Bash-tool background shells and Monitors, on Codex
its background terminals, on Grok Build (`clear` only) the background tasks its task list
holds that have not completed. Subagents, teammates and workflows are not stopped. The stop and
the command are one checked step under the command's consent: they pass one set of checks,
count once toward the 60 s rate, and take the one command slot. The session's background
shells do not count in the agent check, at the snapshot or where the command takes effect.
Then:

1. The harness is asked whether the shells may be stopped, with nothing stopped yet. If it
   turns the stop down, the command settles `refused` `unsupported` and does not run.
2. The command runs. A refusal or failure settles as without `stop_shells`, and nothing is
   stopped.
3. Once the command has taken effect, the endpoint stops the shells it can list through the
   harness's own call, never by signal, within 10 s. A shell not stopped by then is `left`
   `timeout`.
4. The command settles `ran` with `shells` (see "Ran") only once the stop has reported, so
   `ran` always carries `shells`. The 300 s bound covers steps 1 and 2 and stops counting
   once the command has taken effect, so a stop that runs past it is not read `expired`.

The stop comes after the command, not before it, because a stopped shell can queue a task
notice that runs a turn: after a `clear` or a compaction that turn opens in the new, small
conversation, reads like the person's own turn (`turn.started` with no deliveries and
`command` null), and does not delay `ran`. A `deliver` with `only_if_idle` made right after
`ran` can be refused `busy-turn` by it.

On Grok Build the `clear` opens the new session before the old one is closed. Once the clear
has taken effect, each task is stopped in the old session through Grok's `_x.ai/task/kill`,
and only then is the old session closed, which ends whatever it still runs. A task Grok
answers `not_found` for, or whose session it no longer knows, reads stopped. When the old
session's list of subagents or of tasks can't be read, the `clear` is refused `busy-agents`:
closing the session would end work nobody listed, so nothing is stopped or cleared. If
the new session can't be opened, the clear fails, nothing is stopped and the old session goes
on.

### `watch`

Result: `{facts: <facts>}`, then the notifications below on this connection until the
caller hangs up or `session.gone` comes. The facts are read under the same lock that orders
the notifications, so nothing falls between the snapshot and the first notification. A
caller hangs up to stop watching.

`stream: true` asks for the reply stream as well. The result then carries `stream`, true
when the session offers `reply-stream` and this watch gets it, false when it does not, and
the watch goes on as one without `stream`. With `stream` true it carries `reply`, the
open main-loop turn's text streamed so far, `{turn_id, session_id, text}`, when there is
any, and then `reply.text` and `reply.tool` notifications come on this connection: so
nothing streamed falls between `reply` and the first `reply.text`. The harness streams
only while a watch asks for it: the stream starts when the first such watch does, and
the text a turn wrote before then isn't given: it comes in neither `reply` nor a
`reply.text`, and `turn.ended` carries no text. A first such watch that comes mid-turn
gets no `reply`. An endpoint that doesn't know `stream` ignores it and answers no
`stream`, which reads as false. A watch that asks for no stream gets neither
notification. The `turn.ended` and the delivery's `ended` are as without the stream, and
the turn ends once. The stream carries the whole turn's text, while the `answer` on
`ended` holds only its last part, the text after the turn's last tool call; text before
and after a tool call joins with no space, so a reader puts the break at the
`reply.tool` itself. The last tenth of a second of a cancelled turn's text can be
missing from the stream: Claude Code aborts the runner's last post with the turn.

### `stops.handle` and `stops.answer`

`stops.handle {}` makes this connection the session's one stop handler. Result `{}`, or the
`stop-handler-taken` error when another connection handles stops. Needs `stop-handler`.

At each Stop the endpoint first takes a reporting child's report's verdict (its check ran
when the report was handed in), then asks every registered `stop` listener. A listener gets
a `SessionEvent` whose `turn_id` is the Stop's turn and may answer with text to hold the
Stop for that reason. Only then, while the connection lives, the Stop sends the
notification `stop.asked {ask, facts: <stop>}` on it. The handler answers with the request
`stops.answer {ask, reason}`, where `reason` is a string or null: a string holds the turn
open with that text, null lets it end. Result `{taken: bool}`. `taken` is false for a late
answer, past `stop_handler.wait_ms` (turns config, default 2000), which let the turn end,
or for an unknown `ask`. The report check, listeners and handler share that one bound, the
check waiting there for a verdict still being checked, but for one case: a reporting child
that awaits the main agent's reply (its duty's `await_by`), on a harness that can steer,
first waits in the check for its verdict and that reply, up to `report.await_wait_ms`
(default 60000), ended sooner by the run limit and held under the harness's own Stop hook
limit; the listeners and handler then count `stop_handler.wait_ms` from that wait's end. On
a second Stop whose `stop_hook_active` is true, listeners are told but their answers are
ignored, so a listener holds a Stop once; the report check and the handler act on it as on
any Stop. Closing the connection gives the handler up.

### `environ`

`environ {names: [string, ...]}` answers `{values: {name: string | null}}`: the value of each
named variable in the endpoint process's own copy of the session's environment, null for
one that is unset. Needs `environ`. At most 64 names a call, each an environment variable's
name (`[A-Za-z_][A-Za-z0-9_]*`); anything else is invalid params. It reads no other
process, and answers only the names asked.

Whose environment it is: on Claude Code the endpoint is the harness's child, started at
the session's start, so the values are those the session started with, not a change made
later inside a shell. The Codex and OpenCode hosts are the launch's own process, so theirs
is the launch's environment. The endpoint's address is the user's alone, and any process
of the same user can already read a session's environment, so this adds no reader.

### `usage.codex_limits`

`usage.codex_limits {cached?: bool}` answers a Codex host's reading of the account's rate
limits: `{payload, received_at}`, `payload` being `account/rateLimits/read`'s answer from
the host's own app-server as given, unparsed (the limits, with `accountId` and `planType`
beside them), and `received_at` when it arrived (Unix seconds). No thread turn runs and no
message reaches the model. When the read fails both are null and `reason` says why. With
`cached: true` nothing is asked: the answer is the last reading the host saw (its read
after each accepted load, a push from Codex, or an earlier `usage.codex_limits`) as
`{payload, received_at, kind}`, `kind` being `read` or `updated`, each null before the
first. Needs `usage`; a session of another harness that offers `usage` answers the
`capability` error too. The library's pull, `moxi_turns.codex_rate_limits`, calls it.

### `mcp.reload`

`mcp.reload {}` asks a Codex host to settle the MCP servers its launch's thread config
names, and answers `{reloaded, servers}`: whether it sent Codex's
`config/mcpServer/reload`, and each such server's status as it last read it from
`mcpServerStatus/list` (`connected`, `failed`, `cancelled`, `authenticationRequired`,
`disabled`, `starting`, `notStarted`, or null: unavailable, or never read). Needs
`mcp-token`. A session whose launch named no MCP server answers
`{reloaded: false, servers: {}}` at once.

Codex keeps a server that failed at thread start `failed` for the thread's life; a
reload brings it back. The host reads the list, waits out each server still starting on
Codex's own startup notifications (it does not poll the list, since each read opens a
fresh MCP session to every configured server), and reloads once when one reads `failed`,
then waits for those again. One deadline of 10 s bounds the whole settle; past it the host
answers with what it has. A server that ends `failed`, or unsettled at the deadline, is a
doctor record until a later settle reads it `connected`. The host settles the same way at
each `session.ready`.

One settle runs at a time. A call that comes before the running settle's first list read
joins it; one that comes later waits for it and then for one more settle, which every call
until then joins. So a call answers within 10 s, or within 20 s when it waited; a caller's
request timeout is above 20 s (the library's `Session.mcp_reload` uses 22 s).

### `report.accepted`, `report.ended`, `launched`, `invocation`, `invocation.register` and `invocation.renew_life`

The calls between endpoints that keep a child's invocation. A session that fires a child
(a launcher's child preset at a prompt) holds an **invocation** for each firing: an id
minted once per firing, which the child's report duty, its announcement, the post and
every end carry. These calls reach the endpoint of the session that fired it, the
parent, from the child's endpoint and from the process that launched the child. Each
answers at once from the endpoint's record, needs no capability, and answers the
invocation's `state`: `open`, `in-flight`, `ended` or `unknown` (an id this endpoint does
not hold), with its `end` once ended (null before). `invocation` is a string of 1 to 128
characters with no white space; `reason`, `by`, `launch` and `session_id` are strings or
null.

An invocation is `open` from its firing, `in-flight` from the answer to its
`report.accepted` until its report is placed or its flight fails, then ended with one end:
`passed`, `nothing-found`, `failed`, `undeliverable`, `unchecked`, `declined`,
`launch-failed`, `child-gone`, `capped`, `superseded` or `no-word`. The first end that
reaches an `open` invocation is its end. One in flight ends only `passed` or
`undeliverable`. Every other end, an end for an invocation already ended, and one for an
unknown id is logged and changes nothing. A child sends `unchecked` when it handed in a
report that no Stop settled: its turn or its session ended first, with the report's
check refusing it or not finished, or its check had not finished when its Stop could
refuse no longer. Its `reason` names what its check found and why it was not settled;
the report's text is in the invocation's held copy in turns' state folder
(`STATE/turns/held/`), which the parent's endpoint removes when the invocation ends,
and at its own end for every invocation it still holds. The child creates the copy at
its first hand-in and afterwards only writes over it while it is there, under the
folder's lock (`held/.lock`) that the parent's removal takes too, so a copy the parent
removed is never written again.

- `report.accepted {invocation}`: the child's report passed its check. An `open`
  invocation goes in flight and answers `in-flight`, and the child may post its report;
  one already in flight answers `in-flight` again; one ended answers `ended` with its end
  (the report is late and goes nowhere).
- `report.ended {invocation, end, reason?, by?}`: an end, `by` naming who sends it for the
  log. `taken` is true when this end became the invocation's end. An `end` not in the
  list above is invalid params.
- `launched {invocation, launch?, session_id?}`: the child's launch has its id. With the
  child's `session_id`, the endpoint finds the child's endpoint and watches it, and its
  `session.gone` ends the invocation `child-gone`. `taken` is false for an invocation
  already ended, whose launcher then ends the child it launched, and for a second
  `launched`.
- `invocation {invocation}`: reads the invocation's `state` and `end` and writes nothing,
  so the process firing a newer child can wait for an earlier one's flight to end.
- `invocation.register {invocation, child, hold?, wait_s?, launch_s?, lifetime?,
  delivery?, late_report?, keep_open?, lost_notice?}`: registers an invocation for a
  firing made outside a prompt, as a prompt row's `Fired` answer does, with its delivery,
  late report and lost notice. With `keep_open` true, for a child that lives until its
  report, while an invocation of the same child is `open` or `in-flight` the endpoint
  registers nothing and ends nothing, and answers `{state: "owed", invocation}` with that
  invocation's id (the newest such). `keep_open` is false when absent; a `with-parent`
  registration ignores it. `lost_notice`, a string, empty when absent, is the line the
  session is told in place of turns' own when the invocation ends with no report placed
  (below); a value that is not a string is invalid params.
- `invocation.renew_life {invocation, check_only?}`: the child's time limit started again
  (`steer` with `restart_limit`), so the life bound of its `open`, launched invocation
  counts its whole length again from now, as `launched` first set it. The child's endpoint
  sends it when it admits the steer, since the harness may take one only after a long tool
  call, and again once the harness took it; each is sent again for a few seconds while no
  answer comes. A steer then not taken leaves the bound where the first one put it.
  `taken` is false, and nothing changes, for an invocation in flight, ended or unknown, and
  for one not launched yet or with no life bound. With `check_only` true nothing changes
  whatever the state: the child's endpoint asks it so at its start, and an endpoint older
  than this call answers method not found, so the child's limit never starts again there.

The endpoint decides three ends itself. `undeliverable` comes when an invocation stays in
flight past turns' `report.flight_s` (config, default 10 s). `no-word` comes when an
`open` invocation gets no `launched`, no `report.accepted` and no end within the launch
bound its firing named. `superseded` comes when a newer firing of the same child that
lives until its report is registered, without `keep_open`, while the earlier one is
`open`. Each end is logged for the session and told to its listeners as an `invocation`
event. When the endpoint ends, every invocation still open or in flight is logged
`parent-gone`.

An end that leaves no report placed, `failed`, `undeliverable`, `child-gone`, `capped`,
`no-word` or `launch-failed`, is told to the session in one line, unless a prompt's hold
is open on the invocation (the hold's own line then names the end; a hold let go with no
line tells the end in this one line instead). The line is the
registration's `lost_notice` followed by ` (END: REASON)` when one is set; otherwise
`[child NAME failed to report: REASON]` for `failed` and `[child NAME's report did not
arrive (END): REASON]` for the rest, `: REASON` left out when the end has no reason. It
is steered into the running turn, or handed in as a turn of its own when none runs.
`passed`, `unchecked` (the report itself is placed, or logged as its registration chose),
`nothing-found`, `declined` and `superseded` are told in no line.

Every end of an invocation is written once to turns' reports store
(`STATE/turns/reports.jsonl`, read by `moxi turns reports`), each row naming who sent the
end (`by`), which need not be the row's writer (the parent writes a child-sent `unchecked`
with `by` the child), and, when a check finished, how long it took (`check_ms`). The
parent's endpoint
writes the row of every end it takes, except a `passed` taken at a hand-in and an end a
child sent that was taken as sent (`failed`, `nothing-found`, `undeliverable`): the child
writes those, and its own `late` and `parent-gone`, and writes a row for an end it sent
only when `report.ended` answered it taken with that end. A store holds at most one
`passed` row for an invocation: a second is logged and not written.

An end that may place the invocation's held copy is decided by the parent in one step,
whoever sends it (`report.ended`, the watch, the life bound, a prompt hold's cap or the
flight bound): `child-gone`, `unchecked` or `capped` reaching an `open` invocation, and
`undeliverable` reaching one in flight. The endpoint reads the held copy, then, under the
same lock a report's placement takes, takes the end and places the copy, so a report and
its copy are never both placed and `report.ended` answers the end taken:

- `child-gone`, `unchecked` or `capped`, with a held copy: the invocation ends
  `unchecked` and the copy is placed as its report, headed by the line
  `[turns: unchecked: NAME's report was placed without its check settled: REASON]`.
  REASON is the `reason` of a child's `unchecked`; otherwise what the copy's check found
  (`its check passed`, `its check refused it: ...`, `its check had not finished`) and why
  no Stop settled it (`its session ended`, `its life bound passed`, `its hold's cap
  passed`). A copy whose check found nothing, for a duty that does not deliver a
  nothing-found answer, places nothing and ends `nothing-found`.
- the same ends with no held copy: taken as they came, except a child's `unchecked`,
  which ends `failed`, reason `its report was not settled and its held copy is missing`.
- `undeliverable` in flight, with a held copy: the invocation ends `passed`, reason
  `placed from the held copy: ` and why the post failed, and the copy its Stop accepted
  is placed: as it is when its check passed it; headed by the copy's `cut_line` when the
  Stop accepted it as it is at the time limit (`[turns: cut at the time limit and
  accepted as it is; ...]`); otherwise headed by the unchecked line, REASON what its
  check found and `it was not delivered: ` with why. With none, `undeliverable` as
  before.

The copy goes where the registration sends a report handed in with no hold waiting for
it, under `Report from NAME:`: into a prompt's hold open on the invocation; for a
`with-prompt` registration, with its `late_report`, kept for the next prompt
(`next-prompt`), kept hidden for a tool result or its wake (`wake`), or logged only
(`log`), the end's reason then ending `logged only (late_report log)`, and nothing
reaches the session; and for every other registration (`while-running`, `with-prompt`
with `at-once`, or none kept for the id) handed in by the endpoint as a delivery of its
own, `by` `turns`, steered into the running turn or a turn of its own when none runs. A
step that fails before the end is taken still ends the invocation, `failed`, with the
error as its reason; once the end is taken, it is told whatever fails after it.

### `report`

`report {text}` hands a child session's report to its own endpoint, which keeps it as the
candidate of the invocation it owes a report for, replacing an earlier one. Its check
starts at once, on the endpoint's one check thread, and the session's next Stop takes the
verdict; a Stop that comes while the check runs waits for it within its own bound, then
refuses with `"your report is still being checked; stop again"`. For a child reporting to
its parent the endpoint first writes the text as the invocation's held copy, so the report
outlives the child's process. It answers `{held: true, reason, invocation}`, with `reason`
`"report held: the check runs when you stop. Stop now."`, or, in a Claude Code fork,
`"report held: the check runs when you stop. End with one word."`. The first report after a
`steer` with `restart_limit` is answered `"report held: the check runs when you stop. The
person's next prompt reached you while you worked. If you have not searched for it, do that
now and send a new report; else stop now."` (`end with one word.` in a Claude Code fork),
unless the harness did not take that steer or the run limit refuses the turn's tools; a Stop
that quotes such a steer says the same. For a child run headless on a Claude host the
endpoint knows only the limit's seconds, so one with its calls spent is still asked. The call
answers `{held:
false, reason: "no-report-owed", invocation}` when the session owes no report now (no
`MOXI_TURNS_REPORT` stamp, or its report was already accepted or ended). Nothing is sent
anywhere by this call. `text` is non-empty and at most 200000 characters. The `moxi turns
report` command calls it.

### `interactions` and `interaction.answer`

`interactions {}` answers `{interactions}`, the open interactions. `interaction.answer
{interaction, option?, action?, content?}` answers one: `{taken}`, false when it already
closed. It carries no author: the endpoint records `socket` for this path and `policy`
for its own answers. A permission takes one of its own `option` ids; a question takes
`accept` with `content`, `decline` or `cancel`. A record with neither options nor a
schema can't be answered here, and `interaction.answer` answers it `{taken: false}`.

Claude Code's interactions are its open permission prompts and questions, as its runner
reports them (`asks`). Each is answered in Claude Code's own window: its record has `options`
`[]` and `schema` null, and `interaction.answer` never takes it. Its id is `claude:` and
the runner's id; `title` is the command's first line, the first question, `a plan to
approve`, the tool's name, or for a prompt the runner saw no request for, Claude Code's
own word for the wait (`permission prompt`, `input needed`, `sandbox request`, `worker
request` or `goal proposal`); `detail` is `{kind, rawInput}`, the tool's name and its
input, the title and the input's text cut at 8000 characters; `turn_id` is null. It opens
with an `interaction.opened` notification and closes with `interaction.closed`, `how`
`closed` and `by` null, since Claude Code doesn't say who answered; no listener hears
either. Every open one closes when a report from the runner is lost and when the session
id changes; the runner then sends its whole set again. A Claude Code without the
`session.state` event (2.1.296, for one) opens none, since the runner hears no wait there.

### `chat`

`chat {since?}` answers `{items, cursor, more}`: the chat items that changed after
cursor `since` (0 when absent), each once, at its latest state with the `cursor` of that
change, in cursor order, and the newest cursor, with `more` false. One answer carries at
most 4 MiB less 64 KiB of items, measured as the line encodes them, so that it fits one
`moxi.ipc` line. When the items that changed don't fit, it carries those that do, from
the oldest change on, `cursor` is the cursor of the last one it carries, and `more` is
true: the reader asks again from that cursor until `more` is false. An item that changes
between two such reads comes again in a later answer, at its new state. A reader that
doesn't know `more` loses nothing for good: its next read from the `cursor` it was given
brings the rest. An item that alone is over the bound comes with `cut: true`: its largest
text is shortened from its end, and a larger field that still doesn't fit is left out;
its `id`, `kind`, `at` and `cursor` always stay. A host from before `more` answers
without it, which reads as false. The chat lives in the host's memory and starts empty
with each host: a `since` from an earlier host, past this host's newest cursor, finds
nothing until this host's chat passes it.
On the first read of a session the host resumed with `session/load`, it asks the agent to
replay once, so the chat shows what came before; a replay that fails is asked again on
the next read. An item is `{id, kind, at, cursor, ...}`, `kind` being `message` (with
`role` `user` or `agent`, and for a delivery its `delivery` and `state`: `queued`,
`delivered`, `steered`, `held` or `failed`, with `reason`), `thought`, `plan`, `tool`
(its `status`, `input`, `content` and `locations`, and with `content` a bool
`content_ran`: whether the call had run or was running when the agent wrote that content,
since an agent may write a call's input there before it runs; `status` reads `unknown` for a
subagent's call still open when the prompt's response comes, or when a turn the agent began
is released, where the harness tells no more of a subagent after its prompt (OpenCode 2):
it says neither that the call finished nor that it runs, and a later update for the call
changes it again), `interaction` (the whole interaction
record) or `moxi` (what Moxi did: `event` `stop-held`, `cancel`, `goes-on` or `release`;
or `retry`,
one line for a failed model request the harness retries, whose `state` is `retrying`,
then `retried` once the retry is under way, or `ended` when the prompt's response, or the
release of a turn the agent began, came
first, with the `agent_id` of the subagent whose request it is). Agent text
streams into one item while its chunks come one after another. `chat.items {items,
cursor}` tells a watcher which items changed.

### `options` and `options.set`

`options {}` answers `{options}`: the agent's pickers as it gave them, ACP config options
(`{id, name, category, currentValue, options}`). An agent that offers only the older
modes shows them as one option `mode` with `legacy: true`. `options.set {config_id,
value}` sets one through the agent and answers `{taken}`, false when the agent no longer
offers it.

### `cancel` and `turn.end`

`cancel {}` ends the running turn and no other, at once, outside the delivery queue and
the command slot. It answers `{result}`: `sent`, or `refused` when no turn is open. A
cancel that comes after the turn's end is refused and changes nothing; the turn ends
`aborted`, so each delivery it took reads `ended` with outcome `aborted`, never an empty
answer, and the session takes what comes next as usual.

On an ACP session it sends ACP's `session/cancel`, then answers open interactions
`cancelled`; the turn ends when the agent's prompt ends. On Claude Code the runner ends
the turn the endpoint holds open with Claude Code's own abort, and the answer waits for
the runner's word, up to 1.5 s: `refused` when the runner found that turn no longer
running (it ended first), and `sent` once the runner aborted it or when its word did not
come in that time. On a turn
the agent began that the harness's cancel can't stop (OpenCode 2), its work may go on: the
first `cancel` of that turn adds a `moxi` chat item `goes-on` saying so and that a release
ends the turn.
`turn.end {turn_id}` releases a turn the agent began by itself where the agent gives no
signal when it is idle, and answers `{taken}`, false when that turn is not open.

### `put_in` and `shown`

Both need `put-in`. They stand beside `deliver`, which is unchanged: nothing is held in
a queue of turns' and nothing runs out. A ref is written down before the tool is written
to and kept for the endpoint's whole life; neither call expires, and a text may wait in the
tool's own queue for hours.

`put_in {text, ref, sender?}` puts `text` into the session the terminal shows, by the
tool's own way in, never by typing, and answers a `put-in` value: `state` `taken`, or
`refused` with a `code` and a `reason` in plain words. `put_in {}`, with neither `text`
nor `ref`, puts nothing in and answers `can`, or `refused` with the code and reason a text
would get now. With either it may also say `sessions`, how many sessions the terminal holds
open, by what the tool's way in has just read: `one`; `several`, where the tool keeps a
session the person left loaded beside the one shown (Grok after `/clear`, `/new` or a
`/resume` back), so a text may run in the session they left; or `unknown`, where the host
can't tell. An answer to a `put_in` with a text has no `sessions`, nor has one from a host
older than turns' interface 14; a reader takes a missing value, or one it doesn't know, as
`unknown`. A `text` needs a `ref`, and a `ref` without a `text` is invalid params, as
are an empty `text` and a `ref` as `deliver`'s rules forbid it. `sender`, a non-empty
string or absent or null, is kept with the ref for the log; the text is never changed.
A ref that went in answers `taken` again and is never written twice. It answers within
the library's read bound.

`code` is one of:

- `turn-runs`: a turn runs in the tool, or an earlier text from Moxi still waits in its
  queue;
- `no-session`: the terminal shows no session a text can go into yet (a sign-in, trust or
  start screen);
- `which-session`: it isn't certain which session the terminal shows;
- `tool-refused`: the tool's own no; `reason` is the tool's own words;
- `no-answer`: the tool or its client doesn't answer now;
- `ref-ended`: this ref was refused before, or `shown` answered `never-had-it` for it.

`shown {ref}` answers a `shown` value: `state` `shown` once the tool shows the very text
back in the session it went into, live or in a replay; `refused`, with the `code` and
`reason` (a refusal by the tool that came after `put_in` answered); `not-yet`; or
`never-had-it` for a ref no `put_in` wrote down, after which that ref is refused for good,
so that a late copy can't go in. While a `put_in` of the ref is still at work, `shown`
waits for it shortly or answers `not-yet`, never `never-had-it`. In any doubt the answer
is `not-yet`, however long it lasts.

## Notifications

On a `watch` connection, in the order the endpoint's ledger saw them:

| notification | params |
|---|---|
| `session.ready` | `source`, `session_id` |
| `turn.started` | `turn_id`, `session_id`, `turn_number`, `deliveries`, `command` |
| `turn.steered` | `turn_id`, `session_id`, `delivery: {id, ref}` |
| `turn.ended` | `turn_id`, `session_id`, `turn_number`, `outcome`, `deliveries`, `command`, `error`, `stop_reason`, `synthetic`, `error_kind`, `resets_at` |
| `session.gone` | `reason`; the connection closes after it |
| `interaction.opened` | `interaction` |
| `interaction.closed` | `interaction` |
| `chat.items` | `items`, `cursor` |
| `reply.text` | `turn_id`, `session_id`, `text` |
| `reply.tool` | `turn_id`, `session_id`, `tool` |

- `session.ready` comes at a start, resume, clear or compaction.
- `turn.started` and `turn.ended` come for every main-loop turn, the person's and the
  deliveries' alike.
- `deliveries` is a list of `{id, ref, how}`, `how` being `opened` (the delivery that
  started the turn) or `steered`. On `turn.started` it holds the opening delivery, or is
  empty for a turn no delivery opened. On `turn.ended` it holds every delivery the turn
  took: the opening one first, then each steered one in the order taken. So a caller needs
  no table of its own: a turn's notifications name each delivery and its `ref`.
- A `turn.ended` can name a turn the endpoint holds no record of: one whose start went to
  an earlier load of the harness's plugin, or one the endpoint already ended. Its
  `deliveries` is then empty, and it still marks a turn boundary.
- `turn.steered` comes when the harness confirms it took a steered delivery into the
  running turn.
- `command` is `compact` for a turn the harness ran to compact on a turns command (Codex),
  else null.
- `error` is the harness's one-line turn error when it supplied one, else null.
- `stop_reason` is the ACP stop reason on an ACP turn, the tool's own on the terminal
  host's, and null on another transport. It is an optional notification field, so an
  older caller ignores it.
- `synthetic` is true when the turn ended `error` on a reply the harness made up with no
  real model request (a usage limit or an API error before a model turn); false otherwise.
  `error_kind` is that error's kind and `resets_at` its stated reset (Unix seconds), each
  null when none was stated. The same three fields ride an `ended` value. An older endpoint
  sends none of them, and a caller reads them as false and null.
- `reply.text` and `reply.tool` come only to a watch that asked for the stream, between
  the `turn.started` and the `turn.ended` of the main-loop turn they name. `reply.text`
  carries more of the turn's visible answer as the model writes it, following the text
  before it, which joined is what the turn wrote since the stream started (`watch`), its
  text between tool calls included; `reply.tool` names a tool call the turn started, by
  the tool's name. Neither carries thinking, a tool's input or output, or a subagent's
  text. A watch that falls behind is dropped as any watch is; it holds up neither the
  session nor another watch.
- A connection that ends without `session.gone` means the endpoint went away.

On a `stops.handle` connection the one notification is `stop.asked`.

## Unanswered calls

How `moxi_turns` reads a call that got no answer. Its callers rely on it, and any other
caller should read the same way.

**The rule.** A refusal is reported only when one was received, or when the request was
never written. A request written whose answer did not come has an unknown outcome, never a
refusal. Every connection passes `rpc.hello` and `session` before a method's line is
written on it, so the library can tell where a failure fell:

- **Never written.** Nothing listens at the address, or the connection failed during
  `rpc.hello` or `session`. Nothing can have acted on the request. `deliver`, `steer` and
  `command` read `refused` `gone`; `session`, `facts` and `agents` raise an error. `wait`
  reads `lost` `unanswered` only when nothing listens at the address. Any other failure
  before a wait's line went out (a stalled `rpc.hello` or `session` on an endpoint that
  still listens) raises a timeout: the delivery the wait names was recorded by an earlier
  call, so a connection that fails short of that says nothing about it. What ends such
  waits is the caller's own deadline, or the endpoint going, which leaves nothing
  listening.
- **Refused.** The `gone` error reads `refused` `gone` on `deliver`, `steer` and `command`,
  `lost` on `wait`, and an error on `session`, `facts` and `agents`. A value in an answer is
  returned as given.
- **Written, no answer** (the read bound passed, the connection closed, or a write failed
  part way):
  - `deliver` and `steer` give a delivery with no id, the caller's `ref` and no value. The
    library resolves it with `wait {ref, until, timeout_ms: 0}` on the connection the
    request went on: one connection's requests are served in order, so that answer comes
    after the endpoint has handled the unanswered request and names its id. If that
    connection has closed, the library connects again and resolves by `ref` there: the
    endpoint records a `deliver` or `steer` before it reads the connection's next line, so
    once a connection closes the delivery was recorded or never will be. The value is
    `lost` `unanswered` only when nothing listens any more or the call carried no `ref`; a
    resolve that finds no delivery with that `ref` returns the endpoint's `lost`
    `unknown delivery` as given.
  - `command` reads `failed` `unanswered`: the command may still run.
  - `wait` raises a timeout, as when the endpoint answers `pending`, and a later wait asks
    again; when its connection closed, the library connects again and waits by id. It reads
    `lost` `unanswered` only when nothing listens any more.
  - `session`, `facts` and `agents` raise an error; they change nothing, so a caller can
    ask again.
  - `stops.answer`: the outcome is logged as unknown, and a missing answer is never read as
    `taken: false`.
  - `ack` raises an error; acking again is safe.

Wherever this section reads `lost` for a wait (`unanswered`, or after the `gone` error), a
delivery asked with `keep` reads its kept end instead, when the state folder holds one for
its `ref`.

A missed read leaves its connection open: the late answer is dropped, and the resolve above
needs that connection.

## Reserved names

These are reserved for later additions, each one a hello can carry without a version bump.
An endpoint offers one only when its hello names the matching capability:

- the capabilities `interactions`, `chat`, `options`, `cancel`, `turn-end` and
  `interaction-guards`;
- the method spaces `interaction.*`, `chat`, `chat.*`, `options`, `options.*`, `cancel`
  and `turn.end`;
- the notifications `interaction.*` and `chat.*`;
- the method spaces `guard.*`, `tool.*`, `usage.*` and `mcp.*` beyond the methods this
  document names, and the notifications `tool.*`.

The client capability `guards` is no longer reserved: `guards` is an offered capability
in the table above, so its name left this list when the ACP columns landed.

## Versions

This is version 2. A client offers the range it speaks in `rpc.hello`; an endpoint with no
version in that range refuses it with -32001, naming both ranges. A change to any message's
shape raises the version, except an added optional param or result or notification field
that a peer of this version which does not know it can ignore: an endpoint ignores params it
does not know, and a client ignores fields it does not know, so neither raises it. A param
or field that changes what an older peer must do, or that an older peer would misread, does.
Offering a reserved capability or method (see "Reserved names") does not raise it either:
the hello carries it.

A version 2 endpoint serves only at version 2 addresses and keeps its files under
`RUNTIME/turns/v2/`. A version 1 library reads only the directories directly under
`RUNTIME/turns/`, so it never finds, probes or sweeps a version 2 endpoint; for a session
whose endpoint is now version 2 it finds nothing. A version 2 library reads a version 1
directory only as version 1, reports a live one as speaking version 1 (the library's
`VersionError`, whose message names both versions and says to reload the session's plugins
or restart it), and never removes anything in it. No version 2 endpoint answers a version 1
line.
