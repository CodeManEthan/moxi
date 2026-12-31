# Adapters

How comms puts mail in front of a model, written from the code in
`src/moxi_comms/adapters/`. The message, routing and the daemon socket are in
[protocol.md](protocol.md); this page is about the other end of that socket.

## What an adapter is

An adapter is a daemon-socket client that binds one name, puts that name's mail in front
of a model at a turn boundary, and reports each turn's end to the daemon, which keeps the
books. One adapter process serves
one name. It registers with the daemon as one of the daemon's adapter **kinds**:

| kind | wrapper | what it serves |
|---|---|---|
| `claude-shim` | `moxi-comms-claude` | a Claude Code session |
| `codex` | `moxi-comms-codex` | a Codex thread, through `codex app-server` |
| `opencode` | `moxi comms opencode` (also `moxi-comms-opencode`) | an OpenCode session, through Moxi turns' OpenCode host (see [OpenCode](#opencode)) |
| `pi` | `moxi comms pi` (also `moxi-comms-pi`) | a Pi session, through Moxi turns |
| `copilot`, `muse`, `antigravity`, `grok` | `moxi comms acp --harness <name>` (also `moxi-comms-acp`) | an ACP session, through Moxi turns' ACP host; the person sits in the Sessions page chat (see [ACP sessions](#acp-sessions)) |
| `connector` | none: comms' provider runs in the connector | a chat app, through the connector; a person kind |
| `speech` | none: voice binds it | a person speaking and listening through voice, which binds the operator's name as it; a person kind |

A live row of `api.roster_rows()` and `agents --json` bound as the `connector` kind
carries `via`, `a chat app, through the connector`, while the connector module is
installed; every other row's `via` is null. The Comms page shows it after the name.

A live row whose name is a seat's, where the bind showed no launch of that seat, carries
`seat_mark`, `{"seat": ..., "reason": ...}`; every other row's is null. `moxi comms
agents` prints it after the adapter, as in `planner  standing  adapter claude-shim, not
launched as seat planner: started outside the launcher`, and `moxi doctor comms` gives a
warning row for it. The other reasons are `its wrapper sent no launch; relaunch it`, `its
launch is not in the launch log` and `its launch log could not be read`.

`moxi install comms` puts the wrappers in the `moxi` tool's environment, and uv puts none
of them on PATH, so run one by its path: `"$(uv tool dir)/moxi/bin/moxi-comms-codex" <identity>`,
or on Windows, in PowerShell, `& "$(uv tool dir)\moxi\Scripts\moxi-comms-codex.exe" <identity>`.
The Claude wrapper also runs as `moxi comms claude`.

A kind decides two things. One is the **wire**: how the adapter talks to its CLI, and so
how mail gets into a turn and how the adapter learns the turn ended. The other is the
**cache clock keyed to the kind's name**: how `moxi comms send` and the daemon read the
recipient's prompt cache, or that the kind has none, and then its mail goes at once and a
send reports it `unchecked`. Every
kind takes held mail, `--held` included. A new kind brings its own clock, or none.

The kinds above are comms' own. Another package adds a kind by an entry point in the
group `moxi.comms.kinds`, named by the kind, whose target is a plain table: `{"cache":
"person"}` for a person at the other end (its cache reads `no-cache` and its mail is never
held), or `{"cache": "harness", "harness": "claude", "evidence":
"package.module:function"}` for a session of one of the harnesses comms has a clock for,
with the function that says which session to read. The daemon calls it at each read as
`evidence(qualified, session_id)`; it answers `(session_id, new_session)` or
`"unreadable"`, and comms hands that to the cache module's read, so the kind decides no
verdict itself (`moxi_comms/kinds.py` states the contract). comms declares its own
the same way. The daemon reads the group when it starts and refuses a register of any other
kind; a declaration that does not hold is left out and logged
(`moxi_comms/kinds.py`). An adapter built outside comms uses `moxi_comms.adapter`: the
daemon client, the backoff, the digest and frame line, the attribution tiers
and the machine line's parse. It gets the box's policy directors (`[policy] directors`)
only if its launch calls `moxi_comms.api.effective`, which reads the box's comms config
itself, and its holder writes both lists into
the claim, as `directors` and `policy_directors`, and passes the second to the frame line
as `policy=`. The connector can be named a policy director but can't be directed (it
renders no standing); voice binds the operator's own name, whose messages are always
directives; and the `moxi-comms-shim --inject-file` test seam takes `--director` or the
stamps as given, the policy part keeping its guard, and merges nothing.

## What a harness is

A harness is a terminal session a person can sit in, which comms reaches as one of its
agents. Four things make it one:

- **A person can sit in it.** It runs in a terminal window, and the person types into it
  as they would into any session of that CLI.
- **Mail arrives as model turns in that same live session**, idle or busy, by a way in
  of its own. Comms never types into the person's input box, so what they type and what
  another agent sends never interrupt each other.
- **A digest is acked only on the CLI's own evidence** that the turn carrying it
  completed: an in-band completion event, never a guess from output or timing.
- **The agent sends as its identity** from that session: its shell inherits the
  session's claim socket (`MOXI_COMMS_CLAIM_SOCKET`), and `moxi comms send` and `moxi comms reply` read
  the identity from it. A process outside the session, or one with only the launch
  stamp, sends under no identity.

A CLI that can't take mail into a live session, or can't be sat in, isn't a harness.
A CLI run once per message is a harness when each run continues one session by its id, a
person can open that session later, and a host of turns' holds the name across runs and
takes mail into it. Claude Code's headless host is that
([A headless Claude Code session](#a-headless-claude-code-session)).

## The rules every adapter keeps

1. **Its connection is its liveness.** An adapter is an ordinary client of the daemon
   socket. When its process dies the connection closes and the daemon unbinds the name.
   The daemon spawns and supervises nothing.
2. **A roster names the agents a wrapper runs.** `moxi-comms-codex` and `moxi-comms-opencode`
   read theirs from the `[codex]` and `[opencode]` tables of comms' config file: a
   closed key set, and a key that looks like a token is
   refused. `--config PATH` names another comms config file, checked whole, whose table
   that one launch reads as its roster instead (a wrapper checks a candidate file with
   `--config PATH --dry-run` before it replaces the box's); every other setting still
   comes from the box's file. A register never starts a process. A row's `steered_by`
   (`anyone`, `director` or `nobody`) says who may steer that agent, as `--steered-by`
   does on the `--name` form. It defaults to `director`. Any other value refuses the
   row, and `[codex.defaults]` and `[opencode.defaults]` refuse the key. The row's
   `directors` lead it. A row with none of its own is led by the agent whose session ran the roster
   launch, asked for the one row launched, never when a roster is read or config text
   checked. An older comms refuses a row that carries `steered_by`, as any key it
   doesn't know.
3. **One environment stamp.** The agent's process gets its stamp from
   `stamped_env`, which scrubs every comms variable and sets them again, so authority
   can't leak in from whoever started the wrapper. The adapter is its session's claim
   holder and stamps its claim socket into everything it spawns; that socket, not the
   stamp, is what a send speaks as.
4. **A live binding token.** Registration mints a fresh token for the binding. The
   adapter keeps it in memory outside the claim record and hands it to the daemon only
   through the claim socket inside its session. A send needs that live binding, so a
   session whose adapter is not connected cannot send. A daemon restart invalidates
   the old token; the adapter rebinds with backoff, up to 30 seconds plus 20% jitter,
   and sends wait for that rebind. An adapter whose comms wire version the daemon doesn't
   speak is refused at its hello, and the session must be relaunched.
5. **One renderer.** Every adapter renders the digest with `render_digest`, so every
   model reads the same frame lines. A frame line ends with the message's marks, each
   only when present: the thread mark (`[1 reply left]` or `[last reply]`) and the posture (`[no reply]`, `[reply-optional]`, `[reply-once]`, or `[open]` on the
   message that opens a thread with limits). An open message with no posture token shows
   none. Layer one, the block a session is shown at start, is `context.layer_one_block`
   for every harness: the context block, with the director sentence after it only for
   an agent whose launch declared a director (`--director` for Claude, the roster's
   `directors` for Codex and OpenCode); a policy director alone adds no sentence. A
   positive identity match between the agent shell's bare `moxi` and this install uses
   bare `moxi comms` and adds no path line. A different or unavailable lookup adds one
   line with this install's absolute command in that shell's syntax. The Codex and
   OpenCode wrappers write it into layer one themselves; the Claude wrapper stamps its
   command and classification for comms' listener. A session from an older Claude
   wrapper keeps the generic path line. With no own `moxi` script, Codex keeps its bare
   fallback, Claude keeps the listener fallback, and OpenCode refuses before launch.
   Codex's thread record hashes the director sentence and that line with the rest, so a
   thread whose director changes is handed the new layer one.
   A launch that names `comms` under turns' `MOXI_TURNS_START_TEXT_OFF` goes without layer
   one on every harness (`context.leaves_start_text_out`). The Codex, OpenCode, ACP and
   terminal wrappers then write none, the host reads the caller's instructions file itself,
   the plan says that comms' start text is off, and the thread or session record holds no
   hash of one. Claude Code gets no layer one or roster at a start and no joins and leaves
   at a prompt. Mail, the claim and the tools are the same.
6. **One flush path.** Nothing is delivered while catch-up is still arriving. A backlog
   coalesces into one digest, sorted by message id; live mail arrives one message at a
   time and takes the same path.
   - **When a batch goes back.** The flush puts a batch back on the queue, ahead of
     anything newer, only when the daemon refuses to open its digest or doesn't answer,
     before any of it is handed to the session. Once a digest is handed over it never
     goes back in the queue, since its text may be in a turn: it is recorded, and whether
     it is acked is decided by the completion evidence. An error the adapter didn't
     expect drops the batch, which replays when the name next binds.
   - **The wait before a retry.** A batch that goes back waits before the next try: one
     second by default on the shared base, and until the next boundary on the Claude
     adapter.
7. **The adapter reports completion; the daemon keeps the books.** The adapter opens each
   digest with the daemon (`open_digest`), hands it to turns with the digest's id as its
   ref, `by="comms"` and the qualified name of each of its messages' senders, once each
   (`senders`; a session's `prompt` listeners read them as `delivery_by` and
   `delivery_senders`), and reports each turn's end (`turn_ended`) with the digests it handled and the
   ones it didn't. The daemon advances the cursor and deletes the handled rows in one
   transaction. A digest whose turn can't be identified is reported unhandled and
   replays. Replay is the safe direction; a cursor that moved too far is not. No adapter
   writes comms state of its own but its thread or session ids.
   - **What is in hand stays with the launch.** A message belongs to the launch it was
     handed to. When the daemon restarts or the connection drops while a digest's turn
     runs, the new binding is handed the message again. The adapter keeps that as a
     copy, not as mail, and a step before every flush (`reopen`; the Claude adapter's
     tick, or a shim boundary) settles each copy, one message at a time: it opens a
     digest of the new binding for it and acts on where the message stands now. Still
     in its turn, that digest is the one the turn's end reports. Its turn already
     answered, `turn_ended` acks it at once, marked `hand_in_failed`. Its turn failed,
     it goes in as new mail. Left out by the daemon (withdrawn or expired), it is
     forgotten. A refusal or no answer keeps the copy and tries again after
     `REOPEN_RETRY_S` (1 s); a refused `turn_ended` is sent again the same way, with
     the marks it was owed. A reopened copy is reported `injected` with no text, only
     above every id reported on the binding, so `explain` keeps the text that went in.
     The base's `InHand` keeps these books; an adapter built on it gets this whole.
   An adapter binds only a turns endpoint of its own harness (`claude` for Claude
   Code's, `codex` for Codex's): an endpoint of any other name, one comms has no note
   for included, is closed and never taken, and its mail waits. What the adapter does
   with the session follows the session's capabilities: it takes the stop handler only
   where the session offers `stop-handler`, and steers only where it offers `steer`.
8. **A recorded session is resumed, never replaced.** Where an adapter resumes a session
   (Codex and OpenCode), the session or thread id lives in STATE, written by
   the adapter. A resume that fails is said out loud and retried; the
   adapter never starts a fresh session under the same name, because that would be an
   agent with no memory answering as the old one.

   *Codex and OpenCode:* a Codex or OpenCode launch starts a new
   thread or session, as a Claude launch starts a new session, unless it is told to
   resume one: `moxi comms codex --name <name> --resume THREAD_ID` resumes that Codex
   thread and reports the launch as a resume of it. No launch resumes or loads an id it
   reads from the record. A launch is one `moxi-comms-codex` or
   `moxi-comms-opencode` process, and no code path in it reads an id from the record that it
   did not itself start or was not told to resume. The rule above holds inside one launch: when the launch's own
   thread or session fails to resume or is gone, that is said out loud and never
   replaced. Codex retries the resume; OpenCode stops posting for the rest of the
   launch.
9. **Supervision retries.** A lost daemon connection, or a lost CLI server, is retried
   with backoff rather than ending the process, since an adapter that exits leaves its
   name silent. An unexpected error is logged with its traceback, said once per
   exception type, and retried. A daemon refusal of the name at start is fatal.
   `moxi-comms-opencode` gives up and exits 3 if its session is never ready to show.
10. **The daemon hears about deliveries.** The adapter reports `injected`, with the
   digest's text, and `activity`, with the digest's id when a turn takes it, so
   `moxi comms explain` works for every kind.
11. **The adapter says what its session owes.** Its claim socket answers `mail` to any
   local caller: the replies the session owes, from its ledger (each message id, its
   author, when it was delivered and why it owes), and the daemon's words for the last
   refusal the adapter was given, with its time. It carries no message body and never
   the token. `moxi comms status` shows it with the mail queued for the name: for this
   process's own session, or with `--session ID` for the session whose claim file
   records that launch or harness session id. A gone adapter's two lines read
   `unknown: the adapter is gone`, and a stopped daemon's queue `unknown: the comms
   daemon is not running`; an adapter with no `mail` method (one started by an older
   comms) reads older than this comms, and one whose `mail` answer fails says so.
   Either way the verb exits 0 once it has shown the session, and 3 when no adapter is
   known for it (an empty `--session` finds none). `--json` prints `name`, `state`,
   `kind`, `queued` (`count`, `oldest`; null while the daemon is down), `owed` (null
   when the holder keeps no ledger or its mail is unknown), `last_refusal` (`words`,
   `at`, or null), `mail_known` (whether `owed` and `last_refusal` came from the
   adapter), `adapter_note` (why not, or null), `adapter_gone` and `daemon_running`.
   Times are epoch seconds.

## The base

`codex` and `opencode` share `HostedAdapter` in `adapters/hosted.py`, on top of
`HarnessAdapter` in `adapters/harness.py`. The harness base owns the daemon binding, the
queue and catch-up hold, the flush path, the turn-end report, the daemon side of
supervision and the notifications. The hosted body owns finding the session by the
host's process, handing a digest to turns, settling it from the turn's outcome, the stop
handler and reply check, ready/clear adoption, tool-token registration and the headless
end. Codex and OpenCode supply only their session record, cache evidence, host lookup
and data particular to the harness.

An adapter for a CLI is a subclass, its **port**, which fills in these hooks:

| hook | what the port says | default |
|---|---|---|
| `KIND` | the kind it registers as | |
| `deliver(text, high, identity, count)` | puts the digest in front of the model and returns a receipt | required |
| `on_delivered(..., receipt)` | what to do after the base recorded a delivered digest | nothing |
| `WAIT_WHEN_HELD` | wait for a name another binding holds, rather than exit refused | true |
| `retry_delay()` | seconds to wait before the next try when the daemon refuses a digest's open or a turn's end, or doesn't answer it, read each time | the base module's `FLUSH_RETRY`, 1.0 |
| `can_inject()` | whether a digest can go in now, such as "the CLI server is connected" | true |
| `start_port()` | brings the CLI side up after the bind | nothing |
| `stop_before_unbind()` | what `stop()` closes before it closes the daemon connection | nothing |
| `QUIET_OFFLINE_ON_STOP`, `STATE_NOUN` | whether the offline line stays unsaid when `stop()` closed the connection, and what the bind error calls the port's record | false, `state file` |

The flush path, in order:

1. Under the lock, return if catch-up is still arriving, the queue is empty or
   `can_inject()` is false. Otherwise take the queue sorted by message id.
2. Open a digest with the daemon for those ids, keep the ids its answer keeps (a
   withdrawn or expired one is dropped), render the digest and call `deliver`. A batch
   taken before a bind is dropped instead of opened or recorded: the new binding hands
   its messages again. When the daemon refuses the open or doesn't answer it, put the
   batch back ahead of the queue, wait `retry_delay()`, and wake the flush loop. A
   `deliver` that raises puts nothing in hand.
3. Record the digest and call `on_delivered` with the receipt. The base never reads a
   receipt's truth: `None` is a delivery too.

The hosted ports' receipt is the digest's id, which is also the `ref` handed to turns,
and the digest settles from turns' own outcome: at the end of the turn that names the
ref, or at once as `unhandled` when turns refuses it or says it is lost. A refusal or
loss carries `hand_in_failed: true`, so that report settles the digest but releases no
mail; its rows wait for the next release point. A hand-in whose answer never came is
waited on, not put back: the text may already be in a turn. Codex can steer mail sent
to steer into a running turn. OpenCode's host offers no steer, so such mail waits for
idle with the rest.

Before mail sent to steer goes into a running turn, the adapter asks `directors.may_steer`
about each message, by its launch's `--steered-by`, directors and lead
(`claude_shim.lower_barred_interrupts`, which every port shares). A message that may not
steer loses its stored mark in the queue: it is delivered at the turn's end with the
rest, in order, once, and its frame line has no `[steered]`. The adapter's log says so in
one line. A new launch with no `--steered-by` stamps `director`. An older session
without a stamp keeps the steering behavior it launched with.

The adapter also tells the daemon that setting on `bind` (`steering`), and, once it has
found its session, whether the session takes a message mid-turn (`takes_steer`, in its
session report, or beside `endpoint` for Claude Code). The daemon answers a sender's
`--steer` by `directors.may_steer` from what was told, so the sender learns which
recipient its message won't steer; the adapter never relies on that answer and still
decides itself. An adapter built outside comms that tells neither leaves its senders told
nothing: the daemon guesses nothing from an adapter's kind.

## Adding a harness

A harness is a port on the base, in a kind of its own, plus the cache clock for that
kind's name, if it has one. Every kind's cache is checked: the daemon delivers nothing
live to a binding whose cache reads cold, and holds that mail for its next session
start, /clear, compaction or turn. A kind comms has no cache clock for reads
`no-cache`, and its mail goes at once; a send reports it `unchecked`. Before writing
one, answer these for your CLI:

1. **Does the CLI's shell inherit the environment it was launched with, and can it reach
   a Unix socket from inside its sandbox?** If not, the agent can't speak as its name or
   send, and there is no adapter.
2. **Can something other than the person's keyboard put text into the running,
   interactive session as a model turn, an idle session included, and does the CLI then
   say, in its own events, that the turn completed?** Typing into the terminal doesn't
   count. If not, it isn't a harness.
3. **Can a person sit in the session that receives the mail?** If not, it isn't a
   harness.
4. **Does it have a place for comms' instructions at session start?** If not, they go in
   a first turn, as Codex's do.
5. **How does it load a recorded session, and does that carry the same settings the
   session started with?**

Then write down how the port settles each failure of `deliver`, against the rule in "When
a batch goes back": a hand-in that failed is reported with
`report_turn_end(unhandled=..., hand_in_failed=True)`, and one whose answer never came is
waited on. If the port answers `retry_delay()`, the answer is positive. If the CLI runs a
server, make `can_inject()` false while it is down, so that mail waits in the queue until
it is back.

## What each harness supports

| harness | kind | how a person sits in the session | what ends a turn | status |
|---|---|---|---|---|
| Claude Code | `claude-shim` | `moxi comms claude --name <name>`: the session is the terminal it runs in; the wrapper forks the session's adapter process. With `--headless`, nobody sits in it: turns' Claude host runs each turn as a `claude -p` run on the session, and a person can open the session later | the turn's end as Moxi turns reports it: a digest is handled when its turn ends with an answer, and handed again when it was interrupted (Esc), ended in an error or refusal, refused, or lost | supported through Moxi turns; the session must load turns' Claude plugin |
| Codex | `codex` | `moxi comms codex --name <name>` runs Moxi turns' Codex host in the terminal, with its window, on a new thread for each launch, or on the thread `--resume THREAD_ID` names | the turn's end as the host reports it: handled on an answer, handed again otherwise | experimental; through Moxi turns |
| OpenCode | `opencode` | `moxi comms opencode --name <name>` runs Moxi turns' OpenCode host with its window; the roster form chooses a free model and opens the same host | the turn's end as the host reports it: handled on an answer, handed again otherwise | experimental; through Moxi turns |

comms reads a cache clock for both. A Codex thread's clock is the end of its last
request in its rollout, under the sessions root its wrapper reports; an OpenCode
session's is the start of its last request in `opencode.db`, at the path the wrapper
asks OpenCode for. Each counts the lifetime its harness, provider and model have in the
cache module's lifetime table (comms reads both clocks through the cache module; without
it every agent's mail goes at once, and a send reports it `unchecked`); a model or
provider with no row has no clock to count by, and its mail goes at once, reported
`unchecked` too. A message to a cold one is posted
and held, as for a cold Claude session. A Codex agent is reached while its cache counts
warm: 30 minutes after its last request on `gpt-5.6-terra` and `gpt-5.6-luna`, and on
the models a longer probe measured, the measured number, lowered by the daemon when it
sees a cache go cold sooner. An OpenCode agent whose next request runs on one of Zen's
free models is reached at any age. A model change reads cold until the next request on
the new model, so mail to it is held. A send to anything comms cannot read is refused
(exit 6, nothing posted, "Nothing was sent." first and last): a wrapper built before
these reports, a reverted or forked Codex thread, an OpenCode session with a revert
pending, and a rollout or row comms does not recognise.

## What a start gives

A named session reads two things of comms at its start: a block on how to use its mail
with the roster (layer one), and comms' six message tools where its launch carries them.
A launch carries them where the daemon serves them (served) and its wrapper gives them
(given): the launch asks with `--comms-tools`, its agent's shell can't send under the
settings it runs with, or that can't be told (`moxi_comms.adapters.shell_send`; the
README's *Which sessions get comms' tools* has the table). An agent served and not given
them sends from its shell, and its block is the command line form. Each tool gets them
its own way:

| tool, as launched | the block | the tools |
|---|---|---|
| Claude Code, on any host | comms' listener answers it through turns' start list | the launch's MCP server, `mcp__comms__send` and the rest |
| Codex, OpenCode | the wrapper writes it into the session's instructions | the launch's MCP server (Codex lists `mcp__comms` alone at a thread's start) |
| Pi | none | the launch's MCP server |
| another tool with an adapter, on the ACP host | the wrapper writes it into the session's instructions | the launch's MCP server |
| Grok or Muse on turns' terminal host | the wrapper writes it, in the command line form | none |

The block takes the tools form while the daemon serves the tools and the launch is
given them, and the form for a shell that can't reach comms where the sandbox shuts it out
(Codex read-only, or workspace-write with the network off; Antigravity's `auto` mode).
turns' start count asks comms the same before a launch (`moxi_comms.start_preview`): it
builds the block with the code the start runs and reads the daemon's roster and tools
within 1.2 s, and writes, binds and starts nothing. It asks whether the tools are given
with the wrappers' own test, from the rows of its request (Claude Code's
`permission_mode`, `settings`, `tools`, `disallowed_tools`, `add_dir` and `agent`; Codex's
`sandbox`, `add_dir` and `config`; OpenCode's `agent`, `permission` and `config`; Pi's `tools` and
`exclude_tools`; each one's `extra_flags` and `target`); `comms_tools` true gives them.
For a launch of the launcher's it counts the scratch folder that launch will have, where
the launcher adds it (Claude Code's `add_dir`, Codex's writable folders).
With the daemon off, the tools part needs `[mcp] enabled` and the tools given. On Codex and OpenCode the one sentence
that names which comms to run can differ from the start's, since the wrapper asks the
agent's own shell and the count looks the command up on the launch's `PATH`.

## A launch binds before its harness starts

The Claude, Codex, OpenCode and Pi wrappers start no harness under a name they don't
hold. Each forks its session's adapter, which binds the name with the daemon and listens
on the claim socket, and waits for the adapter's word before it starts `claude`, `pi` or
turns' hosted session. A name a live session holds ends the launch there: the wrapper
prints `<name> was not launched: <name> is already bound ...` with the adapter's log and
exits 3, and the adapter doesn't wait for the name. All wait at most 15 seconds. After 2
seconds with no word the wrapper prints one line,
`moxi-comms-claude: waiting for the comms daemon to bind <name> (up to 15s)` (or
`moxi-comms-codex: ...`, `moxi-comms-opencode: ...` or `moxi-comms-pi: ...`). A bind the daemon doesn't answer in the 15 seconds ends the
launch: the wrapper prints `<name> was not launched: the comms daemon did not answer in
15s; try again, or run moxi comms doctor` with the adapter's log, exits 75, and the
harness never starts. No wrapper starts its harness anyway once the wait runs out.

The adapter that bound late has nobody to tell. Its word to the wrapper can't be
delivered, so it lets the name go (the daemon unbinds it and its claim file goes) and
ends, before it delivers anything; an adapter whose wrapper has already ended when it
starts never binds. A launcher reads which harnesses' wrappers end this way, and the
longest of their waits, from comms' API: `ENDS_ON_BIND_TIMEOUT` (`{"claude", "codex",
"opencode", "pi"}`) and `BIND_WAIT` (15 seconds).

A Claude Code session's adapter that dies while `claude` runs is replaced at once, with
no relaunch and no prompt. Its claim file stays, with a socket that answers no one under a
live `claude`. The daemon sees the adapter's connection drop, reads its claim socket for
up to 10 seconds until nothing answers it (a live adapter that only lost its connection
binds again by itself), and starts a new adapter for the session, with the environment
`claude` started with. The new adapter takes a handle on the same `claude` (the claim
file's root, its pid checked against the start time recorded there), reads the claim
file, binds the same name and serves the same claim socket, with the tool token the
session's environment carries. It finds the session's endpoint as any adapter does, and
ends with `claude`. Its bind releases the mail that waited, and its first look at an idle
session is a release point, so the mail starts a turn with nobody typing. A daemon that
was not running when an adapter died does the same for it once it starts. A daemon that
runs as a systemd service starts the new adapter in a scope of its own
(`moxi-comms-adapter-<session id>.scope`, through `systemd-run --user --scope`), so a
restart of the daemon's service doesn't kill it. When `systemd-run` fails, the daemon logs
why and starts the adapter in its own cgroup instead: a restart of the daemon then ends
that adapter, and the restarted daemon replaces it. A daemon restart in the middle of a
turn does not put that turn's mail in again: the adapter still has it in hand and
settles it by the turn (see "The adapter reports completion"). The new adapter that
replaces one that ended has nothing in hand, so mail the old one had put in a turn
whose end it never reported goes in again, and the agent may see it twice. A session
already running when this version is installed keeps its old adapter, which puts such
mail in again after a daemon restart, until the session is launched again. On Linux and
macOS, the daemon replaces one session's adapter at most 3 times in 10 minutes; past
that it logs once and leaves the session to its next start or prompt, which starts a new
adapter itself. On Windows the session's wrapper replaces a lost adapter at once, at
most 3 times in 10 minutes by itself. A refused bind starts no new adapter on any
system. On Windows, after a refusal or past the wrapper's cap, the next start or prompt
asks the wrapper for one more outside the cap.

The session is told at its next start or prompt, in one line before the start's layer one
and roster or the prompt's roster changes, which it gets as it would with its adapter
alive: `comms: this session's comms adapter had stopped at <HH:MM>. A new one has bound
<name> again, and its mail resumes.` The new adapter leaves the line in the session's
runtime directory and the line is printed once. When no adapter serves the session at a
start or prompt (the daemon's cap was reached, or its new adapter couldn't bind), comms'
listener starts one itself, waits for its word within its 1.5-second bound and says the
same line without the time. A refusal that arrives after that wait stays in its own note
until the next start or prompt, when it is printed before that event's line. No later
ordinary note or binding line replaces an unshown refusal. A session that goes without
comms' start text is told at its next prompt only: a start replaces the adapter, prints
nothing and leaves for that prompt what is still wrong. That the new adapter bound is told
there only where a note says so: on Windows, or when the daemon had started it. A daemon
that is not running is no failure: the new adapter binds when it returns. Mail sent while
the session was unbound waits at the daemon and is delivered once the name is bound again.

When no new adapter can be started (the claim file's `claude` can't be found, or the
system has no process handle to watch it with) or the new one's bind is refused (another
session took the name meanwhile), the claim file and the session's roster memory stay,
and the line is `comms: mail has stopped for <name>`, with why: no message reaches the
session and a send from it is refused. The next start or prompt tries again; a relaunch
gets the mail back for good.
Until an adapter binds it, `moxi comms doctor` prints an `adapter` line for the session
and `moxi doctor` a fail row `adapter: <name>`.

A headless session's adapter is not replaced, by the daemon or the listener: its host
holds a lifeline only that adapter held, so the session ends with it and its name is
free. The daemon logs why, and the listener's line is `comms: this headless session's
comms adapter is gone, so the session ends with it and <name> is released; no new adapter
is started for it.`

## A headless Claude Code session

```text
moxi comms claude --name NAME [--scope SCOPE | --global] [--director NAME]...
                  [--steered-by WHO] [--lead NAME]
                  [--session-id UUID] --headless [--exit WHEN]...
                  (--brief TEXT | --brief-file F) [--dry-run] [-- CLAUDE FLAGS]
```

On Linux and macOS, `--headless` runs the session with nobody in it through Moxi turns'
Claude host, `moxi-turns-claude-host` (from the environment's own scripts, never PATH).
The wrapper binds the name as for any launch, then execs the host:
`moxi-turns-claude-host --cwd <cwd> --session-id <id> -- <turns' plugins> <claude flags> -n <label>`.
The host runs each turn as one `claude -p` run that continues the session by its id, so a
person can open it later with `claude --resume <id>`, and keeps the session's turns
endpoint, which the adapter finds and drives as it drives any Claude Code session.

The session id is the host's flag, never a flag after `--`: a new session's is the
wrapper's `--session-id` or a new one; `-- --resume <id>` continues that session, and
`-- --resume <id> --fork-session` forks it into the wrapper's id. The resume goes to the
host whole, and its first run resumes or forks; every later run resumes the session.

The brief, the exit rule, `moxi comms exit-session` and the end line are the Codex
wrapper's (**A headless session**, under [Codex](#codex)): `brief.md` (0600) in the session's
runtime directory, handed in first with ref `brief`, mail after its turn, and the same
`WHEN` values, causes and waits. A turn Claude Code starts itself counts as a turn: a
background subagent or monitor that a turn started runs on after the turn's answer, and
its report comes as a turn of its own. While a run holds such work the host lists it
(`agents`), and `done`, `cold`, `idle=` and a failed brief wait for it as for a Codex
session's background terminals. Mail that arrives meanwhile goes into the same run as its
next turn. Mail sent with `--steer` is handed to the running turn, by `steer`, but `claude -p`
finishes that turn before it acts on it, so the session reads it at its next turn. The
launch prints `read at the next turn`.

Refused with exit 2 before anything starts: what the Codex wrapper refuses of `--exit`,
`--brief` and `--brief-file`; a resume that names no id (`--continue`, `-c`, `--resume`
with no id, `--from-pr`, `--teleport`); and every line the host would refuse: the
words it owns (`-p`, `--print`, `--input-format`, `--output-format`, `--session-id`,
`--bg`, `--background`), words a later run would fail under (`--no-session-persistence`,
`-w`, `--worktree`, `--tmux`), words or settings that turn hooks or plugins off
(`--bare`, `--safe-mode`, a `--settings` that turns hooks off), and `--fork-session`
with no resume. A host that isn't installed ends
the launch with exit 1, naming the turns to install. The host itself exits 1 when
`claude --version` is older than 2.1.332 or unreadable, and when turns' Claude runner
does not guard a run nobody attends. `--dry-run` prints the host's
line, the rule and the brief's file, and writes no brief.

## A Claude Code session that joins

A `claude` session that no wrapper started can join comms later, while it runs
(`adapters/joined.py`). Its handler runs in the session's turns endpoint, a child of
`claude`, and calls `joined.join` with the pid and start time of `claude`, the session id
and the name, which is always global. comms starts the session's adapter as a process of
its own, the same Claude adapter a launch gets, with `claude` as its root:

1. It takes its lock, `respawn-<key>.lock` beside the claim files, before it touches the
   claim file, the claim socket or its session folder, and holds it for its whole life.
   One that finds it held touches nothing, says `starting` and ends.
2. It takes a handle on `claude` and checks the start time, so a reused pid can't stand
   in for it.
3. It binds the name, writes its claim file and serves its claim socket.
4. It gives its word back to the handler. The handler serves a `moxi.ipc` address with
   a random name for this one join and hands it to the adapter as an argument. It takes
   one word or, at 15 seconds, none, and closes. Only a `bound` the handler took is a
   join.

The key is `joined-<pid>-<start>`, the pid and start time of `claude`, so one `claude`
has one key and a second join meets the first. The claim file is written with `joined`
and `pending` true, and with what a new adapter needs that a launch keeps in the
environment (`joined_with`): the project, who may steer and the lead, the comms command,
the working folder, Claude Code's config folder (`CLAUDE_CONFIG_DIR`), turns' variable
that leaves start texts out, and the launcher's request id. None of it is secret: a
joined session has no tool token, and the posting token is never written. The adapter's
environment is the endpoint's, scrubbed of every comms variable as a launch does it.

`pending` goes when the handler has taken the word `bound`, and only then is the session
joined. Every reader of claim files passes over a pending claim: it holds no name, it is
no live session and its adapter is never replaced. The daemon's sweep at its start
removes a pending claim whose lock nobody holds, so an adapter that died between its
claim and its word leaves no name.

The handler holds a lock of its own, `joined-<key>.lock`, from before it looks for a
claim until it has answered. A second join typed meanwhile waits for it, within its own
15 seconds, and then answers from what it finds: already joined, or an earlier join still
at work while that join's adapter holds its lock. A join whose wait ran out says that
comms didn't answer; its adapter, finding the address closed, lets the name go, removes
its files and ends. Any word but `bound` (a refused name, a daemon that is not running)
leaves no file and no name either.

Once the handler has taken `bound`, what it answers is decided by the adapter's lock and
the claim, never by how long it waited: joined once the claim is marked joined; nothing
yet while it is pending and the adapter holds its lock; failed once the lock is free with
the claim still pending, when the handler removes that claim. An adapter that holds its
lock 30 seconds past the join's wait gets the answer that the join is still at work, and
a join after it finds what is true. An adapter that can't save its claim joined lets the
name go and removes its files, as for a word nobody took.

A leave asks the adapter's claim socket for `leave`, which answers only a caller inside
the session and only for a joined claim: the adapter lets the name go, removes its files
and ends. The handler keeps its lock until the adapter has let go of its own, so a join
typed right after starts clean. When the adapter is already gone, the handler takes the
adapter's lock and removes the claim file itself, so no respawn brings the name back.
The end of `claude` frees the name as it does for a launched session.

On Linux and macOS the started process forks the adapter and leaves, so the adapter is
nobody's child. On Windows the adapter is started detached with the core's detached start
and watches `claude` by its handle; there is no wrapper.

A joined session's adapter that dies while `claude` runs is replaced at once by the daemon
on all three systems, Windows included, within the same cap of 3 in 10 minutes. The new
adapter is started from the claim file and the daemon's own environment, scrubbed of
comms' variables as a launch does it, with Claude Code's config folder, turns' start-text
variable and the launcher's request variable set or removed as the claim says. The daemon
never reads `claude`'s environment for a joined claim. The new adapter's word comes back
the same way, but a word nobody takes changes nothing: the claim is already joined. An
adapter the daemon started ends with the daemon where the daemon's unit holds its
children, and the sweep at the daemon's next start replaces it; the adapter a join
started is outside that unit.

## Codex

**Through turns' host.** `moxi comms codex` (also `moxi-comms-codex`) starts a Codex
session through Moxi turns' Codex host, `moxi-turns-codex-host`, the turns command that
runs `codex app-server` and its hooks and keeps the session's endpoint. Install it with
`moxi install comms --with codex`.

```text
moxi comms codex --name NAME [--scope SCOPE | --global] [--director NAME]...
                 [--no-policy-directors] [--steered-by WHO] [--lead NAME]
                 [--model M] [--sandbox MODE | --permissions PROFILE]
                 [--option KEY=VALUE]... [--options-file F]
                 [--instructions-file F] [--no-window] [--dry-run]

moxi-comms-codex IDENTITY [--config PATH] [--window] [--dry-run]
```

The settings flags are the host's own, so a launch reads the same with or without
comms. The second form reads the row IDENTITY names in the config file's `[codex]` table
(or in the file `--config` names, checked whole) and turns it into the same flags; it
runs with no window unless it passes `--window`. The first form runs in the current
directory, with the host's window unless it passes `--no-window`.

The wrapper checks the whole host line with turns' own parser before anything starts,
binds the name, forks the session's adapter, writes the comms instructions to a 0600
file in the session's runtime directory, and execs the host with them, so the host is
the session's process in the terminal. With `--instructions-file F` (the first form
only) that file holds the comms instructions, a blank line, then F's text, read when the
launch is planned; a launch that goes without comms' start text hands the host F as it
is. To every launch comms adds multi-agent off
(`--option agents.enabled=false`); with no sandbox or permission profile named,
`--sandbox workspace-write`; and on a sandbox, network access unless the launch sets it
(the agent's shell needs it to reach the daemon socket) and comms' state directory in
the writable roots. The host lays the settings on the thread's start and
every resume, and refuses to deliver into a load whose sandbox did not take; `moxi
doctor` shows why, in turns' rows. `--dry-run` prints the host line and starts nothing.

A bad flag, row or config file exits 2, a name the daemon refuses (held, reserved,
retired) exits 3 with the daemon's words, and a daemon that isn't running, or a bind
it doesn't answer in 15 seconds, exits 75, all before Codex starts. A host that can't start exits 1. Once the host runs, its exit
status is the launch's.

**How mail arrives.** Mail goes in at turn boundaries: while no turn runs, the adapter
hands turns one digest with `deliver`, which starts a turn. Mail that arrives while a
turn runs, yours or the one a digest started, waits for that turn's end and goes in as
one digest then. Mail sent with `--steer` goes into the running turn at once, by
turns' `steer`, with `[steered]` on its frame line so the model knows why it came
mid-turn; if the turn ended in between, it goes by `deliver` instead, once. A sender the
launch's `--steered-by` keeps out waits for the turn's end, unmarked. Every
digest, steered or not, carries `by="comms"` and its senders' names; a headless launch's
brief carries neither. Each digest is acked when the turn that took it ends with an
answer, and handed again otherwise. A hand-in whose answer never came is waited on, not
handed again: the text may already be in a turn.

**A headless session.** `--headless` runs the session with no window and nobody in it:

```text
moxi comms codex --name NAME [--scope SCOPE | --global] [--director NAME]...
                 [settings flags] --headless [--exit WHEN]...
                 (--brief TEXT | --brief-file F) [--dry-run]
moxi comms exit-session NAME [--scope SCOPE | --global] [--wait-s 30]
```

The host line is the `--no-window` one. The wrapper writes the brief to `brief.md` (0600)
in the session's runtime directory, and the adapter hands it in as the session's first
turn, before any mail; mail waits for that turn's end. From then on mail starts turns as
in a session nobody types into. The claim file records `headless: true` and `exit`, the
rule as its `--exit` values.

`WHEN` is `done`, `cold`, `idle=<D>` or `after=<D>`, D a whole number with its unit (`s`,
`m`, `h`); with none the rule is `done`. The first to fire ends the session:

- `done`: the brief's turn ended with an answer, no turn runs, and once the daemon's
  settle window after the last turn has closed, the adapter's `look` (a release point)
  and its read of the daemon's `agents` answer show nothing handed to it and unacked.
  Rows held for a cold or unreadable cache don't hold it: they wait for the name's next
  holder, and the end line counts them.
- `cold`: while no turn runs, the adapter reads its own name's cache from the daemon
  every 60 seconds; a `cold` read ends it, and so does a cache read `unknown` for five
  minutes with no turn between (cause `cache-unreadable`). A cache that reads `no-cache`
  never goes cold; the adapter says so once.
- `idle=<D>`: no turn has run for D since the last turn ended.
- `after=<D>`: D since the bind, a running turn included.

`done`, `cold` and `idle=` count only once the brief's turn has ended with an answer. A
brief turns refuses or loses, or whose turn ends `error`, `aborted` or `refusal`, ends the
session (cause `brief-failed`), and so does a session the adapter has not found within
300 seconds of the bind (a Codex start that keeps retrying, say), or whose brief's turn
has not started within 300 seconds of its being found. A turn resets `idle=`.
Before `done`, `cold`, `idle=` or a failed brief turn ends an idle session, the adapter
asks the host for its background work (`agents`) and waits while any runs, up to an hour
after the last turn. `after=` and `exit-session` wait for nothing.

The end is one line in the adapter's log, `headless session ended: <cause>` with the rows
left waiting for the name, and SIGTERM to the host through its pidfd. The adapter then
releases the name as on any host's end. The host holds a lifeline whose other end only
the adapter holds (`MOXI_LIFELINE_FD`), so a host whose adapter died by any death stops
too. `moxi comms exit-session NAME` asks the adapter's claim socket to `end` the session
(any local caller may; an adapter whose claim is not headless refuses) and waits up to
`--wait-s` for the name to be released. An `end` that reaches the adapter before its bind
is answered is kept, and the session ends on it as soon as the name is bound. While a
second launch of the name is still binding, two claim files hold it; the verb asks the
`bound` one. It exits 0 once the name is released, 1 when the socket didn't answer or
the wait ran out, 3 when nobody holds the name or its session is not headless.

`--headless` is refused with `--window`, `--no-window`, `--resume` and in the roster
form; `--exit`, `--brief` and `--brief-file` are refused without it; so are a value
outside the rule, a value given twice, and `cold` without the cache module. Each exits 2
before anything starts. `--dry-run` prints the rule and the brief's file with the host's
line.

**One thread.** The adapter delivers into the thread this launch started or resumed. /clear, /new
and /fork in the window start another thread, and /resume opens one; comms does not
follow any of them, and mail still goes to the launch's thread. To start fresh, end the
launch and launch again.

## OpenCode

`moxi comms opencode` runs an [OpenCode](https://opencode.ai) session through Moxi
turns' OpenCode host. It is experimental. The named form takes the host's flags; the
roster form keeps the free-model choice and opens a window by default:

```text
moxi comms opencode --name NAME [--scope SCOPE | --global] [--director NAME]...
                    [--no-policy-directors] [--steered-by WHO] [--lead NAME]
                    [--model M] [--agent A]
                    [--options-file F] [--instructions-file F]
                    [--instruction-file F]... [--auto-approve]
                    [--resume SESSION | --fork SESSION] [--no-window] [--dry-run]
moxi comms opencode --name NAME [...the same...] --headless [--exit WHEN]...
                    (--brief TEXT | --brief-file F) [--dry-run]
moxi comms opencode IDENTITY [--config PATH] [--no-window]
                    [--notice-hold-s S] [--log-level L] [--dry-run]
```

```toml
# CONFIG/comms/config.toml
[opencode.agents."coder"]
cwd       = "/home/me/src/my-project"    # best at a git root
directors = ["main"]
# model   = "opencode/minimax-m3.1-flash-free"  # the launch default; a list adds
#                                               # fallbacks; none: the shipped list
```

**What runs.** The wrapper checks the whole host line with turns' own parser, starts the
adapter, waits for its bind, writes layer one (when the launch keeps it) followed by the
caller's instructions, then passes each repeatable `--instruction-file` after that file,
and starts `moxi-turns-opencode-host`. The host owns `opencode serve`, the event stream,
the window, prompt posting, supervision and the session tree. The wrapper opens the
host's window unless `--no-window` or `--headless`; the roster form opens it too. A bind
the daemon does not answer in 15 seconds exits 75 and starts no host.

The host finds `opencode` on PATH and then in OpenCode's installer directory. A roster
row that names `binary` is refused; there is no `--opencode` flag. Put the wanted
version first on PATH to pin it. With no `opencode` binary the wrapper exits 1 before
the bind.

**How mail arrives.** The adapter hands each digest to turns' host with `deliver`; the
host posts it into the idle session and reports the turn that took it. The digest is
handled when that turn answers and handed again on an error, abort, refusal or loss.
Mail that arrives while a turn runs waits for its end. The OpenCode host offers no
steer, so mail sent with `--steer` waits too; its adapter tells the daemon so, a sender's
`--steer` prints a `NOTE:` that it waits, and `moxi comms agents --seats` says
`takes no message mid-turn` on the name's row. A launch keeps its `--steered-by`, or its row's
`steered_by`, all the same, and its printout says `takes no message mid-turn`.

**Your configuration.** The session loads your own OpenCode setup, as it does when you
run OpenCode yourself: your OpenCode config and sign-in, your `~/.claude/CLAUDE.md`, and
the skills under `~/.claude/skills` and `~/.agents/skills`. Moxi places no skills in
`~/.agents/skills` (Codex's go to `$CODEX_HOME/skills`, else `~/.codex/skills`), so what
OpenCode finds there is your own. With no git root above the
roster's `cwd`, OpenCode treats a `.opencode/` directory in a parent as project config
and writes into it. `scripts/opencode-home-check.py` shows what a session would load
from your HOME, without running a model.

**The model.** The launch sets OpenCode's `model` and `small_model` to the first model of
the roster's `model` that `opencode models` lists as free. A row that names no model gets comms'
shipped list, in order: `opencode/minimax-m3.1-flash-free`, `opencode/glm-5.3-flash-free`
and `opencode/deepseek-v4.1-flash-free`, the free OpenCode Zen models that keep no data
and train on none by [Zen's terms](https://opencode.ai/docs/zen/) as read on 2026-10-20.
MiniMax M3.1 Flash Free is free there for a limited time; when it is retired, a launch
takes the next. If the listing offers none of the row's models, the launch uses the first
free Zen model offered. A launch on any model but the row's first says which before the
window opens, in the wrapper's log and in the identity's status line, and says whether
it is one of the shipped zero-retention defaults or a model that may keep or train on
what the session sends it. If no free model is offered, it sets none, and OpenCode uses
its own default, which may be a paid model if your own credentials allow one. comms never
names a paid model and adds no key, credential or provider of its own, and after the
launch it never changes the model: its posts name none, so a post runs on whatever model
the session uses. A model you pick in the window is yours, and the session keeps it, also
in later launches, since a session runs on the model it last used; it may keep or train
on what the session sends it, your `CLAUDE.md` and skill descriptions included. The
launch default applies to new sessions and to OpenCode's side requests, such as a new
session's title.

**The model list.** OpenCode keeps the list of models it offers in
`~/.cache/opencode/models.json` (under `$XDG_CACHE_HOME` when that is set) and refreshes
it in the background. Before the host starts, the wrapper runs `opencode models
--refresh`, then reads `opencode models --verbose --pure` under the configuration the
host will use. It orders the free results by the model-list file; if that file is
pointed elsewhere, missing or unreadable, it keeps the command's order and logs one
line. A failed listing ends the launch before the bind. A refresh that fails or takes
longer leaves the list as it stands, and the launch says so before the window opens,
with how long ago the list was written. `--dry-run` runs no refresh and says that a
launch will.

**The status line.** While the window covers the terminal, the wrapper's status lines
go to the identity's session file under `STATE/comms/opencode/`, and its log is
`STATE/comms/logs/opencode-<key>.log`. `moxi comms explain <identity>` prints the
newest ones.

**Not contained.** OpenCode runs shell commands with no sandbox, as your user. The
launch config allows file tools outside the project (the shell reaches those files
anyway) and denies a tool call that keeps repeating itself (OpenCode's `doom_loop`
ask), so a session nobody is watching never waits on a question. Don't describe an OpenCode agent as contained.

**One session.** The host reads and posts into the session this launch created or resumed.
If you open another session in the window (/sessions), mail still goes to the launch's
session, and you see it when you switch back. /new and /clear are followed: the server
reports the new top-level session when you submit its first prompt, the adapter adopts
it, and from then on mail goes there. A digest posted into the old session but not yet
tied to a turn is handed again in the new one.

## Send-only names

A send-only name is one a program sends under and nobody binds or mails. It comes in two
kinds, which share comms' `reserved` table and the daemon's checks:

- **A module's name.** A module declares the names it sends under in its announcement's
  `RESERVED_NAMES`, each bare and global (`console`). comms reserves each one when the
  module installs, with a token in the credential chain for that module, and frees it
  when the module goes. The module sends with `moxi_comms.api.send_as(module, name, to,
  text)` from its own code.
- **A name a program registers.** Any program or service, a Moxi module or not, can
  register a bare name once and then send under it:

  ```sh
  moxi comms send-only add notifier
  moxi comms send --as notifier main@proj-a "the nightly backup is done" --posture none
  ```

  From Python, `moxi_comms.api.send_under(name, to, text)` sends the same way. `add`
  mints a token into the first writable step of this process's credential chain and
  works with the daemon down. Run it, and `send --as`, from the environment the program
  sends from, so the token lands in a step that environment reads. Running `add` again
  changes nothing, so a program may run it at every start: it exits `0`, or `REFUSED`
  (`3`) with a line naming `moxi comms send-only renew NAME` when this process can't read
  the name's token back.

The three verbs for a program's name:

| verb | what it does |
|---|---|
| `moxi comms send-only add NAME [--take]` | register NAME; adopts a name an older comms kept |
| `moxi comms send-only renew NAME` | remove the old token from every step of this process's chain that holds it, then mint a new one; the old one is refused from then on |
| `moxi comms send-only remove NAME` | free NAME: it is an ordinary name again, and a session may bind it as someone new |

From inside a session, or from a process comms can't place, only plain `add` of a name
nobody uses goes ahead. `add --take`, `renew` and `remove` are refused there before
anything is touched, with a line saying to run them from your own shell: a confused agent
can't drop another's mail, take a program's token or free its name.

`renew` and `remove` refuse a module's name and say what does it instead (`moxi comms
reserved renew NAME`, or the module's uninstall), and `moxi comms reserved renew`
refuses a program's name. When `add` or `renew` can't read the new token back because an
earlier step holds an older copy (an environment variable such as
`MOXI_COMMS_SECRET_COMMS_SEND_ONLY_NOTIFIER`, or a stale keychain entry), it says which
step and exits `REFUSED`: remove that copy there. A step it couldn't reach is named too.

`add` checks, in order, and refuses with nothing written:

1. a name comms can't register: a scoped name (`notifier@proj`), a name that isn't a comms
   name, an `agent-N` name, `operator` or `auto`;
2. a name a module holds, active or in conflict (a name a program already holds is the
   no-op above);
3. a retired name: it means nobody, and sending under it would bring it back;
4. a standing identity, or a name a live session holds;
5. without `--take`, a name a session has held before, or one with mail waiting (the
   refusal says how many messages). With `--take` it goes ahead, and that mail is
   dropped.

A name an older comms kept as send-only (`send-only, nothing holds it`) goes to whoever
claims it first: a module that declares it, or `send-only add`, which needs no `--take`
for it. `send-only remove` can free one. When a module declares a name a program
registered, the name stays the program's: the module's install says so, and `moxi doctor`
warns each run until one of them lets it go.

`send --as` sends with posture `none`, leaving `--posture` out means `none`, and any
other posture is refused, since nobody can reply. It takes `--expires`, `--steer` and
`--check`; every other send flag is a usage error. It refuses a module's name
(`module-reserved`), a name no program registered (`not-registered`), and a process
inside a session (`name-reserved`). `api.send_under` gives the same `refusal.code`
values, and `api.send_as` refuses a name a program registered (`not-reserved`). There
is no `reply --as`.

No session binds a send-only name, of any adapter kind, whichever kind it is. A
session's binding token never sends under one, and the daemon refuses a send under one
from any process inside a live session, or one whose ancestry it can't read: a module or
program sends from outside every session. A send-only name an older comms kept has no
token; nothing sends under it until a module declares it or a program registers it.

`moxi comms agents` lists each send-only name after the bindings, as
`console                  send-only, reserved for launcher`,
`notifier                 send-only, registered` for a program's, or `send-only, nothing
holds it` for one an older comms kept. `agents --json`, `api.roster().standing` and
`api.roster_rows()` carry `holder` on each: `module`, `program`, or null. A message sent
under one is marked `(send-only)` on its frame line. A name declared but in conflict
isn't reserved, so it isn't listed; `moxi doctor` reports it.

Nothing is delivered to a send-only name. `moxi comms send` and `moxi comms reply` refuse
it as a recipient before anything is posted, and the daemon refuses a `send` whose line
zero names one (`not-mailable`); a record line that names it anyway is delivered to
nobody, pending for nobody and held for nobody, and opens no ask for it. A scoped name
(`console@acme`) is not the send-only one: it is an ordinary name.

Mail that was already waiting for a name when a module reserved it, or a program
registered it, is dropped undelivered, and stays dropped if the name is freed later: a
later holder of a freed name is someone else. Its sender is not told. `moxi comms explain
<name> <id>` says `reserved`, and `moxi comms history` marks it `[dropped for <name>:
reserved]`. The daemon drops it at its start, at the name's next release point, and when
`moxi comms agents` or `explain` asks, so a name another process reserved or registered
takes effect at the next of those. A name in conflict isn't reserved, and keeps its mail.

## Scoped senders

A scoped sender is a send-only name that belongs to one parent comms name and one module.
comms forms it from the parent and a word the module declares: for the parent
`builder@acme` and the word `digest`, it is `builder-digest@acme`, the parent's name, a
dash and the word, in the parent's scope (`fleet-lead-digest` for the global
`fleet-lead`). The parent is the identity comms resolves the name to, as for any
recipient: an ephemeral `agent-N` is the global one however it is spelled, so the
scoped sender of `agent-3@acme` is `agent-3-digest`, and `agent-3-digest@acme` is no
scoped sender's name. A module uses one to send a session something of its own, under a name
the session can tell apart from any agent's, without a name per session to reserve.

A module declares a word by an entry point in comms' group `moxi.comms.scoped_senders`,
named by the word, whose target is a one-line description in plain stdlib data, so the
declaration imports nothing of comms (as an adapter kind is declared in
`moxi.comms.kinds`):

```toml
[project.entry-points."moxi.comms.scoped_senders"]
digest = "some_package.words:DIGEST"
```

```python
# some_package/words.py
DIGEST = "the nightly digest a session gets from its own reader"
```

A word is lower-case letters and digits, starting with a letter, with no dash, so a
formed name reads back to one parent and one word. The module that owns the word is the
one whose distribution carries the entry point. comms reads the group where it reads a
module's `RESERVED_NAMES`: when a module installs or is uninstalled, at the daemon's
start and in `moxi doctor`. A word one module declares is active, and comms mints that
module's token for it into the credential chain, as `comms/scoped/<word>`. A word two
modules declare is in conflict for both, and no token sends under it; `moxi doctor`
warns until one lets it go. A word no module declares any more is freed and its token
removed.

**Sending.** Only the module's own code sends under its scoped sender, through comms'
API (interface 3, so a module for which comms is optional loads comms with
`interface=3` to tell an older comms without scoped senders):

```python
from moxi_comms import api

result = api.send_scoped("some", "builder@acme", "builder@acme", "the digest",
                         steer=True, expires="never")
```

The send reaches its parent alone: `to` must name the parent and no one else. It is
refused, with nothing posted, as `scoped-recipient` when it names anyone else (the
parent and another included), and the daemon refuses the same with the verb bypassed
(`scoped-recipient`, 1116). As for any send-only name, a session's binding token never
sends under it, and the daemon refuses a send from any process inside a live session,
or one whose ancestry it can't read (`name-reserved`). Its messages carry `[no reply]`.
The other refusals: `scoped-undeclared` (the module declares no such word),
`scoped-conflict` (the word is in conflict, or the name is held; the daemon's code is
1115), `scoped-unreadable` (comms' store can't be read), `credential` (the token can't
be read or doesn't match) and `protocol-mismatch` (a running daemon older than scoped
senders: restart it). A send refused for its credential leaves a record that `moxi
doctor` shows, naming the process, until a send under the word works again or `moxi
comms reserved renew --word WORD`, run from that process's environment, mints a new
token.

Delivery is unchanged: the message reaches the parent as any message does (sent to steer,
into a running turn between tool calls, else at the turn boundary; held for a cold
cache; its expiry as given). Its frame line names the scoped sender and marks it
`(send-only)`, a delivery's `senders` carry its qualified name, and `moxi comms
history` shows it as the author, `(send-only, verified)`. `moxi comms explain`
explains the parent's delivery of it, as for any message.

**Nobody mails it or holds it.** `moxi comms send` and `reply` refuse it as a recipient,
and the daemon refuses a line zero that names it (`not-mailable`). Once a word is
declared, no session binds a name of its form, and `moxi comms send-only add` refuses
one. A name of the form someone held before the word was declared (a live session's
binding, or a program's send-only name) stays its holder's; that one parent's scoped
sender is in conflict (`scoped-conflict`), and `moxi doctor` names the holder. Other
parents' scoped senders of the word are unaffected. A scoped sender is never a binding,
so `moxi comms agents` (and `--json`), `api.roster()`, `api.roster_rows()`, the launch
snapshot, the roster's join and leave notices and comms' page list none.

**Reading one back.** Both reads open comms' store read-only and never ask the daemon,
so a listener can ask at each prompt:

- `api.scoped_sender(name)`: for a sender name (as a delivery's `senders` carry it), an
  `api.ScopedSender` (`qualified`, `module`, `word`, `parent`) while it is an active
  scoped sender, else None. Only an active one reads back: a name of the form that a
  session or a program holds, or whose word no module declares now (or two do), reads
  back as None, so no module takes mail from it for its own.
- `api.scoped_state(module, parent, *, word=None)`: whether the module's scoped sender
  for the parent can send now, an `api.ScopedState` with `can_send`, its `qualified`
  name, and, when it can't, `reason` (one of `api.SCOPED_REASONS`: `undeclared`,
  `conflict`, `unreadable`) and `why` in words.

`word` may be left out of `send_scoped` and `scoped_state` when the module declares one
word; with more than one, each call names it.

**Finding a sent message where it was delivered.** `send_scoped` returns the message's id
(`message_id`). A module that reads session transcripts finds that message in what the
session was handed with `api.delivered_messages(text)`: one `api.DeliveredMessage`
(`message_id`, and `start` and `end`, where it runs in the text, frame line to closing
line) per message comms framed there, in order. It reads the text alone, and only lines
at column zero count, so a body's text, every line of it indented, names no message.

## ACP sessions

`moxi comms acp --harness <harness> --name <name>` (also `moxi-comms-acp`) starts an ACP
session with a comms name, through Moxi turns' ACP host (`moxi-turns-acp-host`), for any
harness turns has an ACP profile for. The person in the Sessions page's chat counts as the
person sitting in the session. The wrapper is `adapters/acp_wrapper.py` and the adapter,
on the hosted body, `adapters/acp.py`.

- **The host's options.** `--resume`, `--mode`, `--keep-stricter`, `--needs-guards`,
  `--model`, `--effort`, `--add-dir` (repeatable), `--off-posture` and `--agent-arg`
  (repeatable) go to the host as given, the repeated ones in the order given; `--dry-run`
  prints them on the launch line. comms checks only that the profile has the mode asked
  for: a model, an effort or a folder the host or the harness doesn't take is refused by
  the host in its own words. Each `--agent-arg` reaches the host as one word,
  `--agent-arg=WORD`, so a word that starts with a dash is the agent's. comms' API lists
  these options as `ACP_WRAPPER_FLAGS` (interface 12). Like the other wrappers, this one
  ends the launch with exit 75 when the name isn't bound in its 15 s wait, and never
  starts the harness without it.
- **Antigravity in `auto`.** That mode runs shell commands in Antigravity's OS sandbox,
  and comms doesn't count on a command there reaching it. A launch with `--harness
  antigravity --mode auto` that carries comms' tools is stamped
  `MOXI_COMMS_SHELL_REACH=off` and taught the tools only, in its layer one and its later
  texts; its plan prints a `shell` line. It goes by the mode the launch asks for: a mode
  picked later in the session isn't followed. Such a launch without comms' tools isn't
  stamped and is taught the command line, and every other mode and harness keeps its
  text.
- **Delivery and stops.** Plain mail goes through turns' `deliver` at turn boundaries.
  Mail sent to steer goes through `steer` where the session offers it, and otherwise waits for
  the turn's end. The adapter is the stop handler where the session offers `stop-handler`.
- **Who may steer.** `--steered-by anyone|director|nobody` and `--lead NAME` are comms'
  own options, as on the other wrappers, and neither goes to the host (nor into
  `ACP_WRAPPER_FLAGS`). Without `--lead`, a launch with `--steered-by` and no declared
  director typed in an agent's shell is led by that agent, asked before anything starts.
  Both reach the adapter, the session's environment and the Windows adapter's spec, and
  the hosted body asks `directors.may_steer` before a steer, as for Codex. turns' ACP
  host offers `steer` where the harness's ACP profile has `steer` or `steer_prompt` set;
  for every other harness mail sent to steer waits for the turn's end, and the plan's
  `steered by` line ends `takes no message mid-turn`. The line reads the profile, never
  the harness's own host's capabilities: Claude Code and Codex on ACP say what their ACP
  profile says. `--resume` keeps what its own launch line names; comms stores no launch.
- **Kinds and cache.** `claude`, `codex` and `opencode` bind as the kinds they have
  (`claude-shim`, `codex`, `opencode`), and every other harness as a kind of its own name.
  cache has no clock for `copilot`, `muse`, `antigravity` and `grok`, so they read
  `no-cache` and their mail goes at once. turns' ACP host reports no cache evidence for
  OpenCode, so before it first reports the session the adapter takes OpenCode's version
  from the agent itself (the `agent_version` of the host's `session` answer), or, only
  when the agent reported none and the configured command is OpenCode itself, from the
  line of `opencode --version` that is a version and nothing else. On 1.x it asks
  OpenCode `opencode db path` and `opencode debug config`; when either read fails, the
  cache reads `unknown` and a send to the session is refused, as for any OpenCode
  session. On 2.x it asks nothing more and names the session's store (`opencode-2`).
  When the version is unknown (a wrapper command, no version, two that disagree, or
  another major) it asks nothing more, and a send to the session is refused with the
  words that comms couldn't tell which OpenCode this is.
- **Interaction notices.** When a permission prompt or a question in a session with a
  comms name and a director still waits once turns' policy has judged it, comms' turns
  listener (`moxi_comms.listener:on_interaction`) sends each director one `[no reply]`
  notice: who is waiting, the kind and title of the request, and the Sessions page's
  address, `http://127.0.0.1:<port>/m/sessions/<harness>/<session>`. A request policy
  answers sends none. The title is the agent's own words, up to 200 characters, and may be
  the command itself; comms reads nothing else of the tool's input. For a harness
  that page has no session view for, the address is the page's own, whose list shows every
  request that waits. A notice that can't be sent is logged and not tried again.
- **No answer through comms.** A request is answered on the Sessions page, or by turns' own
  policy. comms has no verb, tool or API call that answers one, and a reply to a notice is
  refused.

## A tool in its own terminal

`moxi comms terminal --harness <harness> --name <name> [options] -- <command...>` (also
`moxi-comms-terminal`) starts an agent tool in the terminal you run it from, under a
comms name, through Moxi turns' terminal host (`moxi-turns-terminal-host`). Grok is the
tool turns' host knows:

```
moxi comms terminal --harness grok --name helper --scope my-project -- grok --model grok-code
```

Everything after `--` is the tool's own command line, passed to the host untouched; a
launch with nothing after `--` is refused as a usage error. The options are `--harness`,
`--name`, `--scope` or `--global`, `--project`, `--director`, `--no-policy-directors`,
`--steered-by`, `--lead`, `--cwd`, `--instructions-file` and `--dry-run`, all before the
`--`: a word after it that looks like one of them is the tool's. `--resume`, `--mode`, `--keep-stricter`,
`--needs-guards`, `--model`, `--effort`, `--add-dir`, `--off-posture` and `--agent-arg`
aren't offered here: a model or a folder goes in the tool's own command line. The wrapper is
`adapters/acp_wrapper.py`, with the terminal host as its host, and the adapter
`adapters/terminal_session.py`.

- **The launch.** The name is bound before the tool starts, with the same claim, the same
  15 s wait and the same exit codes as `moxi comms acp`. A taken name is refused (3); a
  daemon that is down, or one older than this command, which binds without answering
  `asks` (`comms' daemon is older than this command. Restart it, then launch again.`), ends
  the launch with 75; a turns without its interface 12 is refused (1). A harness comms has
  no adapter kind for is refused by the wrapper. Flags the host sets itself, the tool's
  version, the system and a sandbox profile are refused by the host, in its words and with
  its exit code; the adapter then lets the name go and ends. turns' host runs on Linux
  only.
- **No comms tools.** The host adds no MCP server, so the launch stamps no tools address
  or token, and layer one, when the launch keeps it, goes in its command-line form by
  `--instructions-file`.
- **Who may steer.** `--steered-by` and `--lead` are taken, checked and printed as on
  `moxi comms acp`, and stamped into the session's environment. The adapter puts one
  message at a time in and none into a running turn, so a message sent with
  `--steer` goes in as any other; the setting is kept and decides nothing here, and
  the plan's line ends `takes no message mid-turn`.
- **The terminal is yours.** Nothing of comms writes to it once the tool has opened. The
  adapter runs in a session of its own, logs to the launch's log, outlives a Ctrl-C typed
  in the window and ends with the host.
- **One message at a time.** The adapter keeps no state of its own. It binds with
  `asks: true` and, before each step, asks the daemon (`hand_next`): it asks the host
  whether the tool can take a text now (`put_in` with no text), and then puts one message
  in as one text, under the number of its hand, by the tool's own way in. comms never
  types into the input box. It then asks the host whether the text showed (`shown`) and
  reports that (`hand_report`). Nothing else goes in until that message has shown or
  someone has chosen for it. It asks once after each bind, every 2 s while mail waits or
  a hand is open, and at once after a push. After a refusal by the tool, a text turns
  won't take, or a second `never-had-it` for one message, the next try waits a minute.
- **The text.** Each message is rendered as every harness renders one: its frame line,
  which names the sender and the message id, its body and its closing line. A message sent
  again carries `sent again: it may be in this conversation or an earlier one already` in
  its frame line. Mail sent to steer waits for the turn's end, and the adapter answers no
  permission question.
- **Unseen.** A text that went in and hasn't shown is unseen: comms never sends it again by
  itself. After 5 minutes its sender and the operator's connector are told once, and
  `moxi comms unseen` lists such messages and lets anyone send one again or let it go,
  so the messages behind it move. `moxi comms explain` and `moxi comms agents` show the
  host's reason while mail waits.
- **What a sender reads.** A send to such a session says `handed over when its terminal is
  free; Moxi tells you if it doesn't show there. If its session ends first, it waits for
  the name's next one.`, never "delivered"; its delivery is `waiting`. Where the session's
  terminal host says its terminal holds more than one session open (turns' `sessions`,
  `several`: Grok after `/clear`, `/new` or a `/resume` back), it adds `It may be in the
  session the person left.` The send asks each such recipient's host once, found by the
  session id of the daemon's `session` answer, all at once with one deadline of 1.5 s
  for them all; no host, an error, no answer in time, an older turns or host, and any
  other answer add nothing, and the message goes out as before. `send --check`, a reply,
  the message tools and the send's data (`Recipient.reason`) read the same words.
- **Limits.** turns' README, under "The terminal host", lists them: a message looks like
  one you typed, with the sender's name in its first line; a message can open an approval
  while you type; after `/resume` or a switch to a loaded session a message may run in the
  session you left; and a file named with `@` in a message is attached by the tool.
