# moxi-sessions

Moxi's sessions module reads the records Claude Code, Codex, OpenCode, Muse Code, Grok
Build, Antigravity, Pi and GitHub Copilot CLI keep of their own sessions, and turns each into one set of record kinds with
one set of field names. It never changes a harness record: it writes nothing in any
harness's folder, Claude Desktop's folders or an archive folder, and keeps only stores of
its own: one bounded state file holding an ended Claude Code shell's output tail, copied
because Claude Code can clean that temporary output file before its transcript; the
upload store, the sessions a user uploaded from export files (see [Uploads](#uploads));
one short line for each session another module describes (see
[A session's description](#a-sessions-description)); an index of older sessions (see
[Archive folders](#archive-folders)); and, with cloud pulls on, its cloud list and its store of pulled cloud transcripts (see
[Cloud sessions](#cloud-sessions)). It
leaves what a record or a miss means to the caller.

It starts from one root per harness:

- Claude Code's projects root, `${CLAUDE_CONFIG_DIR:-~/.claude}/projects`, where each
  session is a transcript and each subagent a file beside it;
- Codex's sessions root, `${CODEX_HOME:-~/.codex}/sessions`, where each thread is one or
  more rollout files (a compressed `.jsonl.zst` one is found and marked, but not read);
- OpenCode's database, `${XDG_DATA_HOME:-~/.local/share}/opencode/opencode.db`, which it
  opens read only and reads only the session, message and part tables of: OpenCode 1's
  `session`, `message` and `part`, and OpenCode 2's `session_v2`, `session_message` and
  `session_part`. A database OpenCode 1 used before OpenCode 2 holds both, each with
  sessions of its own; sessions lists the sessions of both, each once, and reads each
  from the one that holds it. OpenCode 2 copies OpenCode 1's sessions into its own store
  under the same ids, the content of each copied message in the message row itself, and
  sessions reads it from there; a forward read of the whole database gives a message both
  stores hold once, from OpenCode 1's, so its requests are counted once. A database with
  neither is one sessions doesn't know, and `moxi sessions doctor` says so. Since the
  database is in WAL mode, SQLite may leave its `-wal` and `-shm` files beside it after
  a read;
- Muse Code's sessions root, `${MUSE_SESSIONS_DIR:-${XDG_DATA_HOME:-~/.local/share}/muse/sessions}`,
  where each session is `YYYY/MM/DD/<session>/session.jsonl`. The folder was observed
  on Linux; Muse's own binary names the same XDG rule and `muse resume <session-id>`
  on every system, and no other folder. Its `session-index.db` and `tool-outputs/`
  folders are not read;
- Grok Build's sessions root, `${GROK_HOME:-~/.grok}/sessions` (under `%USERPROFILE%`
  on Windows), where each session folder has `updates.jsonl` and may have
  `summary.json`. The default was observed on Linux; the macOS and Windows locations
  follow Grok Build's own documentation. Grok's per-profile daemon stores under
  `<grok home>/daemon/run/<profile>` are not read;
- Pi's sessions root, by default `~/.pi/agent/sessions`, where each session is one JSONL
  file (see Pi under [The records](#the-records) for how the root is chosen and the two
  layouts under it);
- GitHub Copilot CLI's sessions root, `${COPILOT_HOME:-~/.copilot}/session-state` (under
  `%USERPROFILE%` on Windows), or sessions' `copilot.sessions` setting, where each
  session is a folder `<session>/` holding `events.jsonl`, every agent's lines in the
  one file, and `workspace.yaml` beside it. A folder whose `events.jsonl` Copilot hasn't
  written yet holds no session. Copilot's other files in its home are not read.

For every harness it reads an ordered list of roots (`roots()`), each with its kind
(`held_in`). The reading process's root comes first, then the roots of every configured
account of that harness in the core `accounts` list (`moxi config moxi`), then, for
Claude Code and Codex, the harness's default folder, when it exists, while its variable
names another. Claude
Desktop's local Cowork folders follow when `cowork.enabled` is on (see
[Cowork](#cowork)), then, for Claude Code, Codex and OpenCode, the upload store once an
upload made it (see [Uploads](#uploads)), then archive folders, older transcripts kept
outside the harness's root (see [Archive folders](#archive-folders)), only for a caller
that asks for them. Roots that resolve to the same place are read once. A session held by
an earlier root is read from that root only. While sessions' config names a cut list, the
roots are its folders instead, of kind `cut` (see
[Reading through the list](#reading-through-the-list)).

It finds a session's records, asking each root in turn and saying for each whether it held
the session, held none, could not be read, or was not asked because the id is not one;
only a root that was read and held none counts as a miss. It lists every source under a
root with the keys a caller needs to tell what changed, and lists a session's subagents:
Claude Code's subagent files, the Codex threads a thread spawned (named in the parent's
rollout, each found by its thread id), OpenCode's child sessions, and the conversations an
Antigravity conversation's tracking files name (each file's name, never its content; each
child found beside its parent). Claude Code's listing of a session holds every agent of
the session, nested ones included. A Codex listing, like OpenCode's, Antigravity's and
Copilot's, holds the direct children only: a nested spawn is listed by calling `subagents()` on the
child's entry. An Antigravity child whose transcript isn't there, and an entry in the
tracking folder that names no child, is named among the parts that could not be read. A
spawned Codex thread's header names its parent thread, its depth and its task. A Grok
Build session's listing holds the child sessions its `subagents/<id>/meta.json` files
name, labelled from them; Grok ties a helper's own helper in the top session's folder, so
a top session's listing holds its whole tree, as Claude Code's does. A Muse Code
session's listing holds the helpers its file binds (`child_session_bound`), each with the
bound `subagent_id` as its agent id; Muse's own reminder observers are not helpers and
are not listed, and a `subagent/` folder no line binds is named among the parts that
could not be read. A Copilot session's listing holds the helpers its file's
`subagent.started` lines start, each whose `toolCallId` is a call of the agent listed
(the agent whose `tool.execution_start` has that id): the main agent's, or a helper's on
that helper's entry. A helper has no file of its own, so its entry's source is the
session's file and its agent id, its `tool_use_id` the parent's call. A helper whose
parent can't be told, and a `subagent.started` line that can't be read or names no
agent, is named among the parts that could not be read, in each listing of the file.
Pi's subagents are reported as unsupported.
A Claude Code entry's `plugin_steered` is True when its sidecar says a plugin started the
subagent (`"pluginSteered": true`) and False when it says `false`. It is None where the
sidecar says nothing, and on every other harness's entry: an entry without it is one the
session's own agent started, as far as anybody knows.

## The records

Every harness's lines and rows map into the same eleven kinds of record:

- `request`, one model request: its id, model, provider, token counts (the whole prompt
  in `input_tokens`, with cache reads and cache writes also counted apart), cost where the
  harness gives one, and whether more of it can still arrive (`final`);
- `message`, a user, assistant, system or developer message, or a thinking item;
- `tool_call` and `tool_result`;
- `marker`, a point in a session such as a compaction, the start or end of a turn, or a
  change of settings;
- `limits`, a rate-limit reading;
- `hook`, what a hook gave the agent or refused it, as the harness records it. From
  Claude Code that is text a hook added (one record per text), a Stop hook's block, a
  denied permission request, and a tool call a hook refused before it ran (its result,
  an error opening `<Event>:<Tool> hook error`, stays a `tool_result` too). From Codex it
  is a `developer` message marked `hooks.additional_context`, a Stop block wrapped in
  `<hook_prompt>`, or a call output opening `Command blocked by PreToolUse hook:` or
  `Tool call blocked by PreToolUse hook:`; a refused call's output stays a `tool_result`
  too. Each carries the hook `event`, the harness's `label` for the run where it writes
  one, its `outcome` (`added` or `refused`) and its `text`. OpenCode's record marks no
  hook result, so its sessions give none here; with turns installed, the session's page
  draws the refusals turns' OpenCode plugin keeps instead (under The page). Grok Build
  sessions give none either;
- `malformed`, a line or row that could not be read;
- `other`, a line or row no other kind maps, with whether the harness's kind is one the
  mapping knows.
- `skill_load`, one skill that one of the harness's own skill mechanisms loaded, given
  only to a read that names the kind in `kinds`.
- `unmapped`, an Antigravity record of a type sessions doesn't recognise (its
  `SYSTEM_MESSAGE` and `CHECKPOINT` among them), kept without its content: its
  `type` (as `raw_kind`), its key names (`keys`, an object's names one level down as
  `key.name`, an object that reads as a map, such as environment names or paths, giving
  none), the values of its top-level metadata keys (`meta`: `status`, `step_index`,
  `id`, a key ending in `_at`, `_id` or `Id`, or one holding `conversation`, each only
  when it is a number, a boolean, null or one word of at most 64 characters; no
  nested value shows, so a nested link such as `metadata.parentConversationId`
  gives its key name in `keys` only), and
  `linked`, the subagent tracking file it came from. No content, tool input or tool
  output reaches it. A whole forward read (`records`, `moxi sessions read --all`) also
  lists the conversation's subagent tracking files: the regular files directly in
  `brain/<id>/.system_generated/subagents/` whose name ends in `.json`, in name order,
  no file's content read. Each is one `unmapped` record whose `linked` names the file
  and whose `meta` holds the child's conversation id as `childConversationId`, when
  its stem is 1 to 64 ASCII letters, digits, `-` or `_`; an entry that isn't such a
  link (a symlink or non-file named `*.json`, a stem outside that form, or a
  regular `*.json.*` atomic-write temp) is one record with its name and no id, and
  any other name is ignored. At most 64 of these records are
  given (a record of type `subagent_tracking_skipped` counts the rest, a cap on
  this read only); with none, one record of type `subagent_tracking_none` says so.
  A reverse read, a window and `records_since` read no tracking file.

A `skill_load` is one harness skill mechanism firing for one skill. Sessions gives each
mechanism's own name, folder, id, turn, agent, time and outcome. It gives a failed load
with `ok` false and an unfinished one with `final` false. A later read gives the record
again when the outcome or folder arrives. A copy keeps the first load's id, so a caller
can count it once. The harness ids are:

- Claude Code's `Skill` tool-use id, or the lineage id of a typed load or preload;
- Codex's injected-message id, command item id, or `skills.read` call id;
- OpenCode's `skill` tool `callID` together with its message creation time.

For Codex, reading a file its current skill list names is a skill mechanism and counts.
Reading an unlisted `SKILL.md` does not. A command whose record cannot show whether it
read a listed skill comes back as `unsure`, not as a load. A compacted rollout line is
read only as a compaction marker; its nested replacement history is not read again.
`SKILL_LOAD_VERSION` is 1. A caller that stores loads reads every source again when this
number rises.

A message says who submitted it, in `injected`. It is true when the harness's own field
for where the message came from names something other than the person at the session's
prompt: the harness itself, a plugin, a channel, another session or a background task.
It is false when that field names the person, or the message is the model's own, and
unknown when the harness writes no such field. Claude Code writes `origin.kind` and flags
the lines it adds or summarises (`isMeta`, `isCompactSummary`); Codex writes which kinds
of content a user message holds; OpenCode marks a text part it added `synthetic`. Where
no such field is written, a short fixed list of wrappers the harness puts around text it
composed (Claude Code's `<local-command-stdout>`, an older Codex rollout's
`<environment_context>`) marks the message true. Three more cases read as true because the
harness wrote the message itself: a Claude Code assistant message whose model is
`<synthetic>`, a Codex `developer` or `system` message, and an OpenCode `summary`
message. A message's text never makes it false.
So a prompt sent through Claude Code's SDK, a command line typed at the prompt, and most
user messages in Codex, OpenCode, Grok Build and Antigravity read as unknown: the harness
does not say who wrote them.

A prompt the person typed while the agent worked is a message the person wrote, for every
read. Claude Code writes one that joins the turn mid-way as an `attachment` line of type
`queued_command`, and one that waits for the turn's end as a `user` line with
`promptSource` `queued`. Where the attachment's own `origin` says `human`, the line is a
user message with the attachment's prompt as its text, `injected` false, so its writer is
`person`; a `queued_command` of another origin (a task's notification) or of none stays
`other`.

A user message also says when the person sent it, in `sent` (epoch seconds), beside
`time`, when its line was written. A prompt that waited can be written when it joined
the turn, so the two differ. For Claude Code, `sent` is the line's time for a prompt sent
as typed (`promptSource` `typed`), `sentAtMs` for one that waited for the turn's end, and
the attachment's own `timestamp` for one that joined mid-way, which is also that line's
`time`, though the line is written where the prompt joined. It is None for any other user
line, one that doesn't say how it was sent included, and `UNKNOWN` on other roles and
harnesses.

Grok Build's `updates.jsonl` is an append-only stream of session updates. Sessions maps
each message or thought chunk to one `message`, a tool start to `tool_call`, a completed
or failed tool update to `tool_result`, compaction updates to `marker`, and each
`turn_completed` to a turn-end `marker` carrying the input, cache-read, cache-write,
output and reasoning token counts Grok wrote. It holds a prompt and any lines after it
until the next update names the prompt's turn. An answer or a thought is the model's own
message; a prompt's submitter is unknown. `summary.json` supplies the session's
title, folder, start and whether Grok says it was headless.

Muse Code's `session.jsonl` is a stream of envelopes. A user intent becomes the
prompt of its turn, held until the run's started line names that turn; run events become
assistant and reasoning `message`s, `tool_call`s, `tool_result`s, turn markers and one
`request` per model completion, carrying the input, cache-read, cache-write, output and
reasoning token counts Muse wrote (its `cached_tokens` is not mapped: it duplicates
the cache-read count). An answer or a thought is the model's own message; a prompt's
submitter is unknown. A session name Muse made itself is the header's title. Its folder is
the `cwd` its route facts record, or else the workspace root in its metadata. The
mapping was checked against Muse Code 1.4.25 (`muse.CHECKED_VERSIONS`).

Antigravity's `transcript.jsonl` is one record per step. A `USER_INPUT` is a user
`message` whose text is what its `<USER_REQUEST>` block holds, without the blocks
Antigravity adds after it: a block left open runs to the end of the record, several are
joined with an empty line between, and a record with no such block gives its whole text. A
`PLANNER_RESPONSE` is the model's thought and its answer as `message`s, then each tool
call, then one `request` with the token counts Antigravity wrote; where those can't be
read, a `malformed` record stands in the request's place. A `GENERIC` is a `tool_result`.
The file names no call in an output, but the output of a response's first call is the
record one step after the response, the next call's two steps after, and so on: the
`call_id` of both is `step:<the output's step>`. Whether a tool failed is unknown. A
record's `turn_id` is its step number. Every other record is `unmapped`. A turn of an
Antigravity session is not one step: it runs from a user message (a `USER_INPUT`, its
content read or not) to just before the next, and the steps before the first user
message are a turn of their own. `window`, `moxi sessions read` and the page count its
turns so.

Pi keeps one JSONL file per session, `<time>_<session id>.jsonl`, in one of two layouts:
with no session folder set, in its agent dir's `sessions` folder under a folder named for
the session's working directory (`--<cwd>--/<time>_<session id>.jsonl`); with one set
(Pi's session-dir flag, `PI_CODING_AGENT_SESSION_DIR` or the `sessionDir` key of Pi's
settings), flat in that folder. Line 1 is the header (the format
version, the session id, the working directory, the start and, for a fork, the file it
came from); every entry after it has an `id` and a `parentId`, so the file holds a tree,
and the conversation is the branch from the root to the last entry. A user message maps
to a `user` message; an assistant message to its reasoning, text and tool calls and then
one `request`; a tool result to `tool_result`; a system message to a `system` message; a
custom message, which an extension adds, to a `user` message with `injected` true and the
extension's type as its `origin`. A `usage` entry is a `request`, a compaction its marker
and summary (and a `request` when it names usage), `model_change` a `settings` marker,
`session_info` a `title` marker, and any other entry `other`. A request is keyed by the
provider's response id, else `<entry id>@<entry time>`, and carries its provider, model,
usage and Pi's cost, with the API in its `extra` under `api`. A fork's file starts with a
copy of its parent's entries: each record of a copied entry is marked carried
(`is_carried`), so a count of what the fork spent leaves them out, and a `fork` marker
stands where the fork's own entries begin, none on a read resumed past the copy. Versions
1 and 2 are read as Pi migrates them; a newer version is unreadable. This is the reader
module `moxi_sessions.pi`, which reads a file it is handed in either layout, with the test
kit's `PiSession`, `fork`, `pi_usage` and `research_pair`. It is on the api as
`moxi_sessions.api.pi`, which reads a file it is handed. The listing reads both layouts
alike under the one root: a session file in a `--<cwd>--` folder and one kept flat in the
root; a file whose name isn't a Pi session file's is not listed. `find`, `list`, `read`
and `root` take Pi, and so do the doctor, the page and the connector. A read of a fork
shows where it began, `Forked from <parent session id>`, and the row's `parent` names the
parent session. A Pi file's header (`source.pi_header`) holds the session id, the
working directory, the start and, for a fork, the parent session's id from line 1; its
`version` is unknown, since line 1 writes the format's version, not Pi's.

Pi's root (`source.pi_root`) is, in this order: sessions' `pi.root` setting;
`PI_CODING_AGENT_SESSION_DIR` when it is set and not empty; the `sessionDir` key of the
`settings.json` in Pi's agent folder (`PI_CODING_AGENT_DIR`, else `~/.pi/agent`) when it
is a non-empty string; else `<agent dir>/sessions`. The agent folder, the variable and
`sessionDir` are read by the core's Pi path reader (`moxi.paths.pi_path`) as Pi reads
them: a leading `~` under Pi's home (on Windows `USERPROFILE`), a `file://` URL as its
path and, on Windows, a Git Bash or WSL drive path (`/c/...`, `/mnt/c/...`) as `C:\...`.
A folder that reader can't place, such as a `file://` URL Pi can't open, is taken as
given, so the listing finds nothing there, and `moxi sessions root` says it can't be
placed and what named it. A settings file that is missing, can't be
read or isn't a JSON object gives no folder, and the rule goes on; one that starts with a
byte-order mark is read past it, as Pi reads it.

- A session folder set in a project's `<cwd>/.pi/settings.json` (Pi merges it over the
  agent folder's, the project's winning) is out of sessions' reach, as one set with Pi's
  session-dir flag is: sessions reads only the agent folder's settings. Such files are
  read by path, or by setting `pi.root` to that folder. A relative `sessionDir` is the
  same: Pi places it under each run's working directory, while sessions places it under
  the working directory of the process reading.
- The root is one folder. After a session folder is set, the files Pi wrote before in the
  other layout (under `<agent dir>/sessions/--<cwd>--/`) stay where they were, and are
  found only through `pi.root` or by path. Pi itself lists only the one folder too.
- `pi.root`, when set, is the root the listing reads.

A GitHub Copilot CLI session (checked on 1.0.129) is `<session>/events.jsonl` under
Copilot's root, one JSON event a line, every agent's lines in the one file and a
helper's carrying its `agentId`. So a Copilot source names its agent as well as its
file: the session's source (`agent_id` None) reads the main agent's lines alone, and a
helper's source (the session's file and the helper's `agent_id`, as its listing entry
gives it) reads that helper's alone. No read of a session gives a helper's text unless
it asks: `records(source, helpers=True)` and `records_since(source, cursor,
helpers=True)` read every agent's lines, each record naming its agent, and for every
other harness `helpers` changes nothing. A user message maps to a user `message`, an
assistant message to an assistant one, a tool's start and end to `tool_call` and
`tool_result`, each `session.usage_record` to one `request` keyed by its `usageId` (its
input count holding the cached tokens), a turn's start, end and abort, a compaction and a
model change to their markers, and any other type to `other` or `unmapped`; the sums in
`session.shutdown` and `subagent.completed` are never requests. A record's turn is the
`interactionId` of the prompt it answers, carried to the lines that name none, and
`records_since` carries each agent's newest one in its cursor, so a read of what a file
gained keeps the turn; a cursor made for another agent, or with the other `helpers`, starts
the read over. A source's header (`source.copilot_header`) reads `session.start` for the
working directory and the start, and the title from `workspace.yaml`'s `name` when it is
one plain line. `find`, `list`, `read`, `root` and `subagents` take Copilot, and so do the
doctor, the page (a helper opens under its parent's session, at
`copilot/<session>/<agent>`) and the connector; the resume line is `copilot --resume
<session>`, run in any folder. A cut list holds no Copilot session, and archive folders,
cloud pulls and subagent ends don't take Copilot. Copilot's root (`source.copilot_root`)
is sessions' `copilot.sessions` setting, else `$COPILOT_HOME/session-state`, else
`~/.copilot/session-state` (`%USERPROFILE%` on Windows).

Nothing is dropped without its fact represented: a line sessions cannot map still comes
back as `malformed` or `other`. A paginated Codex history's completed `HookPrompt` item
is left out because the persisted user message gives the same Stop-hook record. Every
record says which harness and session it came from, where in the source it sits, its
time, its turn, and the
harness's own name for the line. A field the harness did not write is `UNKNOWN`, which is
neither None nor 0 and refuses to be read as true or false or added to a number, so an
unknown never turns into a zero by accident.

Codex's lists of line kinds and line-1 keys were checked against Codex 0.153.0 and
0.172.0 (`codex.CHECKED_VERSIONS`). When the newest rollout was written by a later Codex
and holds a line kind or line-1 key these lists don't know, `moxi doctor sessions` says so
in one `warn` row, `codex`, naming the version and those names, never their content: cache
reads such sessions as `unknown` until Moxi is updated.
The look is short, so `moxi doctor` stays quick: at most the five newest rollouts by name,
the first 256 KiB of each, and the version on line 1. A kind that first turns up later in a
long rollout, or in an old thread a newer Codex went on with, gives no warning.

The record fields follow the OpenTelemetry GenAI semantic conventions where those have a
name: `session_id`, `model`, `provider`, `request_id`, the token counts and a tool's
`name` and `call_id` are the tails of the `gen_ai.*` attributes. They were checked
against the conventions' 1.41.0 release (`OTEL_CONVENTIONS`). The conventions are still
experimental; if one of these names changes there, sessions raises its shape version
rather than renaming the field quietly.

`SHAPE` is that shape version, an integer, now 1. It is the first key of every JSON
document sessions writes, `{"shape": 1, ...}`. Adding a field or a kind keeps the number;
renaming or removing one, or changing what a field means, raises it. A reader takes a kind
it does not know as `other` and skips fields it does not know.

## Reading a session

Five reads take a source (a file, a Grok Build session folder's `updates.jsonl`, a
Copilot session's file with the agent it names, or a session in OpenCode's database) and
return its records with the session's header, all
from one snapshot of the source:

- `records` reads every record, oldest first, holding one line at a time.
- `records_back` reads from the end, newest first, for a question about how a session
  ends, without reading the whole file.
- `last_request` is the source's own newest request: on a main session, its own and not
  a subagent's. Its input tokens are the size of the session's current prompt.
- `records_since` reads what was written since a cursor it handed back last time.
  sessions stores nothing; the caller keeps the cursor. A cursor it cannot trust starts
  the read over, and says so. A Claude batch also names the prompt ids its lines moved
  the turn to (`prompt_ids`), a prompt that drew no request included, whatever kinds it
  keeps. `complete` says the call read every complete line the file holds. A Grok Build or
  Muse Code prompt whose turn hasn't started is left out of a complete batch, and the
  cursor points at it, so it comes with its turn from a later call; `max_bytes` doesn't
  stop a call while a prompt is held.
- `window` reads the last few turns, and pages back from there. An Antigravity turn runs
  from one user message to just before the next (above).

A read that cannot open or read its source raises `Unreadable`, never an empty read. A
read backward gives each field the value a forward read gives it, or `UNKNOWN` where it
cannot know it from the lines it read: a Codex request's provider, for one, when the
setting that names it was written before the turn the read reached.

## Use

Other Moxi modules use it through `moxi_sessions.api` (cache reads its transcripts this
way), and it adds four commands, besides `moxi sessions cloud` (see
[Cloud sessions](#cloud-sessions)):

- `moxi sessions find SESSION [--harness H] [--root PATH] [--json]`
  prints where a session's records are, or every root it looked in and why each held none,
  and exits 1 then. It looks in every non-archive root, then the harness's archive folders, then
  each `--root` (for OpenCode, a database). When no folder holds the session and an
  archive folder didn't answer, it says the session is unknown, names the folder, and
  exits 1.
- `moxi sessions root [--json]` prints the root each harness is read from and where that
  root came from: a config key, an environment variable, or the harness's default; and
  each archive folder, without testing it.
- `moxi sessions list [--harness H] [--since TIME] [--folder PATH] [--limit N] [--text]
  [--json]` prints the main sessions of the six harnesses, newest change first, 30
  unless `--limit` asks for another number. Each line is a session: when it started, when
  it last changed (both in the time settings' zone and clock), its harness, the name typed for it in the harness or
  else its folder, and its id. `-` stands for a fact the record did not give. A subagent
  is not a line of its own: an Antigravity conversation that another listed one's tracking
  files name is a subagent, and one whose parent isn't there is a line. `--since` takes
  the times `read --around` takes, and `--folder` an absolute path. Nothing a person or a model said is printed unless
  `--text` is given; then the newest thing said in each session follows its line, cut at
  300 bytes. A root that can't be listed is named on stderr and the others are listed.
- `moxi sessions read SESSION [--harness H] [--around TIME] [--turns N] [--all]
  [--before-position POSITION] [--results] [--json]` prints part of one session, the way the page below shows a transcript: the last five turns, or
  `--turns` of them (at most 50); with `--around TIME` (a time as `list` and `read` print
  one, such as `2026-11-06 2:03:22 PM` or `2026-11-06 14:03:22`; ISO 8601 such as
  `2026-11-06T14:03:22Z`, a time with no zone read in the time settings' zone; or epoch
  seconds) the turns around that time; with `--all` the whole session. To page back, a
  read of the last turns that leaves earlier ones out prints a line `position: POSITION`
  right after its `showing:` line, and `--before-position POSITION` reads the `--turns`
  turns before it and prints the next position, until a read prints none: that one
  reached the session's start. Pass a position as it was printed; it is a byte offset in
  a session file and a message id in OpenCode's database, and one that is neither is
  refused, exit 2. `--before-position` goes with neither `--around` nor `--all`. Each line starts
  with its time in the time settings' zone and clock, a form `--around` takes back. A message shows as its text, cut at 64 KiB with
  the cut said; a tool call as one line naming the tool and what it was called on, cut at
  160 characters; a tool result as its size and whether it failed. No flag prints more of
  a tool's input than that line. `--results` also prints each tool result's output below
  its `Result:` line, redacted as the messages are and then cut to its first and last
  4,000 characters, with a line saying how many were cut between them. A result whose
  call names a secret path (secrets' `secret_path`), or whose call is not among the turns
  read, says its output is withheld instead. Antigravity's record ties an output to a
  call by place alone, so there every output of a response that made such a call is
  withheld, and so is one the response just before it made no call for. `--results`
  needs the secrets module and refuses without it (exit 3), naming why and
  `moxi install secrets`; without the flag no tool output is printed. Without `--harness` it reads
  the session from whichever harness's non-archive roots hold it, and asks the archive folders
  only when none does; when more than one harness holds it, it names them and exits 2 for
  `--harness` to choose. With `--harness` it asks that harness's non-archive roots, then its
  archive folders. A session no folder holds, or a source that can't be read, exits 1
  with the reason. A session no folder holds while an archive folder didn't answer is
  unknown: the read says so, names the folder, and exits 1.

With `--json`, each command prints one JSON object that starts with the shape version.
`read --json` holds the same rows the page is sent, under `records`, with the header and
whether earlier or later turns were left out; `position` is where its turns start, the
value `--before-position` takes for the turns before them (null when none are earlier),
and `before_position` the one the read was asked for (null for the last turns). With `--results`, each tool result row also
carries `output` (its first and last 4,000 characters put end to end, or null when
withheld), `output_cut_chars` (how many were cut from between them) and `withheld_why`
(null, or why the output is withheld). `list --json` holds the counts (`all`,
`total`, one per harness that was read), the roots that could not be listed and the
sessions under `rows`; a row's `activity` and `prompt` carry their `text` only with
`--text`.

**Redaction.** When the secrets module is installed (the `secrets` extra), `read` passes
each message's text, each tool call's line and each title through secrets' `credentials`
and `broad` sets before it is cut, so a cut never leaves part of a secret that no longer
matches. The sets are fixed. A `gitleaks:allow` mark beside a secret doesn't keep it, nor
does a line a rule's allowlist names (a secret mount, say), and a token split by an
invisible character (a zero-width space, a soft hyphen) is still found and redacted. Without secrets, `read` prints as written and says so once on
stderr, and `read --json` says `"redacted": false`. `list` passes a session's name
through the same sets, and with `--text` what was said; without secrets it says so when
`--text` is given, and `list --json` says `"redacted": false`. What `list --text` shows
of a message is cut at 300 bytes before it is redacted, and the prompt in `list --json
--text` at 64 KiB, so a secret the cut splits can show its first part. `read` keeps no secret-path rule: a
shell command that reads a secret file shows its first 160 characters, redacted.

## Listing sessions

`sessions_list` (interface 4) answers the main sessions of all four roots as plain data,
for a page or a caller that wants the same list: how many there are before and after its
filters, how many each harness holds, and the sessions in groups. The main list is the
sessions started in a terminal. The first group is those that changed in the last hour
(the setting `list.recent_s`, in seconds); then one group for each of the newest seven calendar days that hold a session,
in the reading process's time zone; then the rest as a count with its oldest change. A
session whose record says a program started it (a Claude Code `entrypoint` starting
`sdk`) is never in the first group: it is counted under its day, apart from the others,
and listed when asked for (`kind` `program`; the others are `main`). A session whose
record does not say how it started is listed with the ones started in a terminal.

A row holds the session's harness, id, path, last change and size, how many subagents it
has (for an Antigravity conversation, how many listed ones its tracking files name), its
folder and start, the name typed for it in the harness (never a title the harness made
up), its model, the newest thing said in it and the newest prompt a person typed. A fact
that was not read is None, never zero or an empty text.

A row's `prompt` is the newest message in the whole session that the record marks as
typed by a person, and nothing else. Claude Code writes that mark (`origin.kind` is
`human`). A reply is not a prompt, and neither is text the record marks as injected (a
hook's or a plugin's text, a channel delivery, a task notification) or a message with no
mark, such as a slash command. A session with no marked message has no `prompt`; on a
machine where most sessions are started and fed by other programs, most rows have none.
A session a program started has none either.

For the prompt, a Claude Code session a row shows is read from its start once,
whatever its size. What that read keeps, in memory, is the file's device, inode, size
and modification time, the place just after the last complete line it read, a SHA-256 of
the 4,096 bytes before that place, and the prompt. From then on:

- A file whose device, inode, size and modification time are the kept ones is not read.
- A file that grew is read from the kept place only, as long as the 4,096 bytes before
  it are still the ones that were hashed. The last typed message in the new lines is the
  prompt; when they hold none, the kept prompt stands.
- Any other file is read from its start again: one that shrank, one written again or
  replaced by another file of the same name, one shorter than 4,096 bytes.

A last line with no newline yet is not read for the prompt until its newline is
written, so a message can show as the newest thing said a moment before it shows as the
prompt. The prompts of at most 5,000 files are kept, the least recently used dropped
first. A read that fails gives no prompt for that answer, keeps nothing new, and is
made again for the next.

So the prompt a row carries is the one a read of the whole file would give, with two
limits:

- A file written again so that its device, inode, size and modification time are all as
  before is taken as unchanged and is not read. The last turn's facts have the same
  limit.
- A change that keeps the file's length and touches only bytes more than 4,096 before
  the kept place is not seen: the lines after that place are read, and the kept prompt
  stands.

Claude Code writes a session by adding lines at the end of its file, which is neither
of them.

**Left out.** Codex rows have no `prompt`. A Codex rollout does say which messages were
submitted as a person's text (the `user.text` item kind), but sessions does not read
that kind as a typed mark, so it cannot say a Codex message was typed. To give Codex
rows a `prompt`, sessions would need to read `user.text` as the mark and leave out the
rollouts of `exec` runs, where a program passes the text. OpenCode and Grok Build rows
have no `prompt` because their records do not say who submitted a message.

A harness that is not on the machine is not a failure. When a harness's root is its
default one and does not exist, the list holds nothing for that harness: no count and no
reason. When a root from the core `accounts` list or a root you set (`claude.projects`,
`codex.sessions`, `opencode.database`, `muse.sessions`, `grok.sessions`,
`antigravity.sessions`, `pi.root`) does not exist, or any root exists and cannot be read,
the answer names it under `roots` with the reason, gives no count for that harness, and
still lists the others. When a root was listed but a folder or a file under it could not
be, its sessions are missing
from every count; the answer names that harness under `roots` with no reason and with
`parts`, how many such folders and files there were, and `moxi sessions list` says so on
stderr. A session whose subagents folder could not be listed, or whose entries could
not be looked at, has no subagent count, and the rest still answers.

Filters: `harness`, `since` and `until` on the last change, `folder` (the folder the
session's own record names, with or without a slash at its end) and `find` (the start of an id, or part of the folder's last
segment or of the name typed for the session in Claude Code, in any case; not what was
said in the session). `sessions_more` answers the next rows of a group from the place an answer gave,
`sessions_newest` the same sessions as one run with no groups (what `moxi sessions list`
prints), `session_dirs` the folders with how many sessions each holds, and
`session_opened` one session's row with its last reply, the eight subagents that changed last and the
harness's command for picking it up again. Claude Code's, OpenCode's and Grok Build's
commands work only in the session's folder, so they come with that folder, and no command
is given when the folder was not read; Codex's and Copilot's run anywhere and come with no
folder.

A list opens no transcript to find the sessions: it lists each root. To tell the sessions
a program started from the others, it then reads the first lines of every session that
changed in the last hour or on one of the seven days it returns, whether a row shows the
session or not. It reads the last turn of each session its rows show. Every Codex
rollout's first line is read once, whatever its age, since that line says whether
another thread spawned it. Asking by `folder` or `find`, or for the folders, reads every
session's first lines once; `find` also reads the last turn of each Claude Code session
its id and folder don't match, for the session's name, once until the file changes. What
was read is kept in the reading process's memory for as long as it runs and read again
only when a file changed. Apart from ended Claude Code shell tails, nothing is written to
disk. So the page server answers from what it
has read, and a module that calls `sessions_list` from another process pays its own first
reads. The functions take no cache from their caller, and `recent_s` left out is the
setting `list.recent_s`. A compressed Codex rollout is counted, not
listed.

## Naming sessions by key

`session_facts(keys)` (interface 5) is for a caller that already holds sessions' keys
from somewhere else, such as a page that ranks sessions by a figure of its own, and
wants to show each by the name the list shows. `keys` is up to 200 `(harness, session)`
pairs:

```python
from moxi import modules

sessions = modules.load("sessions", interface=5).api
answer = sessions.session_facts([("claude", "0190b000-0000-7000-8000-000000000001"),
                                 ("codex", "0190c000-0000-7000-8000-000000000002")])
# {"sessions": [{"harness": "claude", "session": "0190b000-0000-7000-8000-000000000001",
#                "name": "fix the tests", "folder": "/work/proj-a",
#                "started": 1793354400.0},
#               {"harness": "codex", "session": "0190c000-0000-7000-8000-000000000002",
#                "name": None, "folder": "/work/proj-b", "started": 1793354405.0}],
#  "roots": []}
```

`sessions` holds one item for each pair that is a main session of a root, in the order
asked. `name` is the name a list's row carries, read by the same code: the name typed for
the session in the harness, never a title the harness made up; it is None for a Codex or
an OpenCode session. `folder` and `started` come from the first lines of the session's
record. Each of the three is None where it was not read, so a session whose file cannot
be read is answered with three Nones.

A pair with no item is no main session of any root: its record is gone, or it is a
compressed Codex rollout, a subagent, or a Codex thread another thread spawned. `roots`
holds `{harness, root, reason}` for each harness whose root was not listed whole, as a
list's `roots` does: with a `reason` when the root could not be listed, with `reason`
None when some folders or files under it could not be. A pair of such a harness that has
no item may be in the part that was not listed, so "no item" means "not held" only for a
harness that is not in `roots`.

It raises ValueError for more than 200 pairs, for a key that is not a pair and for a
harness that is not one, and never for a session that cannot be read.

It reads each root's listing (and every Codex rollout's first line, once), then, of each
session it answers, the first lines and one turn, the last; it reads no turn of a Codex
or an OpenCode session, which have no name. It keeps a name or None for at most 50,000
sessions in the reading process's memory, for as long as the file's size and mtime
stand, and no other text of the turn. A session a list has already read is named with
no further read. A list reads the last turn of a session that was only named, so a row
loses nothing to this cheaper read.

## A session's description

A session can have one short line that says what it was about, written by its own agent.
sessions keeps the lines and gives them back; it never makes one up, and most sessions may
have none. Both calls are in interface 22:

```python
from moxi import modules

sessions = modules.load("sessions", interface=22).api
key = ("claude", "0190b000-0000-7000-8000-000000000001")
sessions.save_description(*key, "Moved the checkout form to the new layout; tests pass.")
# True
sessions.descriptions([key, ("codex", "0190c000-0000-7000-8000-000000000002")],
                      timeout_s=0.25)
# {("claude", "0190b000-0000-7000-8000-000000000001"):
#      "Moved the checkout form to the new layout; tests pass."}
```

`save_description(harness, session_id, text)` makes one line of the text: line breaks
and tabs become spaces, control and format characters go, and the line, redacted as said
below, is cut at 120 characters between two words, with `…`. Chinese, Japanese and Korean
text is cut between two of its characters, never beside a Latin letter or a digit. A line
never ends inside a word, since half a credential can't be told from a word, so text whose
first word alone is longer gives no line. A new line replaces the old one, and the same
one again writes nothing. The answer is True when the
store holds the line. It is False, and an earlier line stays, when the text gives none or
the store can't be written; a failure leaves one line in the log, without the text. The
call waits about a second at the most for another process that holds the store. The
redaction before that has no limit: it takes milliseconds with secrets' `re2` extra, and
can take some seconds without it.

`descriptions(keys, *, timeout_s)` gives the lines of the `(harness, session_id)` pairs
asked for, by pair, and leaves out a session with none. The call ends at `timeout_s`, and
answers `{}` when the lines aren't there by then, whether the store, loading secrets or the
redaction took the time; what is left of the work ends on a thread of its own and changes
nothing. It also answers `{}` when there is no store, when a newer sessions wrote it, when
it is broken, and while sessions' config names a [cut list](#the-cut-list), since a line
may be newer than the moment the list was cut for. Neither call raises for any of these.

**Redaction.** With secrets installed, the text as given and the line made of it each pass
through the sets `moxi sessions read` uses, and only what both leave standing is kept. The
line passes through them again each time it is given, so one kept before secrets was
installed comes out redacted. A line secrets can't redact, or can't scan in its time, is
not kept, so an earlier one stays, and isn't given. Without secrets a line is kept as written.

The store is `descriptions.db` in sessions' state folder, private to your account, and
made by the first line kept. Nothing rebuilds it, so `moxi uninstall sessions --purge` is
what removes it.

## How long transcripts last

sessions reads transcripts where each harness keeps them. Except for an ended Claude Code
shell's kept output tail and a pulled cloud session's stored copy, nothing outlives a
harness's own cleanup. `retention()`
(interface 3) reads each harness's setting as it is set:

- Claude Code: `cleanupPeriodDays` in `settings.json` under
  `${CLAUDE_CONFIG_DIR:-~/.claude}`. Claude Code deletes transcripts older than that many
  days; unset, 30.
- Codex: no setting deletes rollouts by age. The switch
  `features.local_thread_store_compression` in `${CODEX_HOME:-~/.codex}/config.toml`
  compresses rollouts to `.jsonl.zst`, which sessions finds but can't read, and an
  archived thread's rollout moves under `archived_sessions/`, which sessions doesn't read.
- OpenCode: sessions reads no retention setting for it.
- Muse Code: `session_retention_days` in
  `${XDG_CONFIG_HOME:-~/.config}/muse/settings.json` on Unix; unset keeps sessions.
  On Windows Muse Code does not apply the setting, because its session retention
  runs on Unix only, so sessions are kept there.
- Grok Build: `storage.cleanup_ttl_days` in `${GROK_HOME:-~/.grok}/config.toml`;
  unset or zero keeps idle sessions, and a positive value deletes sessions idle for that
  many days.
- Pi: no setting deletes sessions by age; Pi deletes a session only when you delete it in
  its session picker.
- Antigravity: sessions reads no retention setting for it.

Claude Code and Codex can have several accounts in the core `accounts` list, and
sessions reads each one's transcripts, so each config folder gets its own answer: your
environment's first, then each configured account's, then the harness's default folder
when it exists and `CLAUDE_CONFIG_DIR` or `CODEX_HOME` names another, each naming its folder, and a
folder listed twice once. An account folder that doesn't exist or can't be read says so, which
is not the same as a folder with no settings file (the default days). With one account
the answer reads as it always has.

sessions' setup prints these lines at install, and `moxi doctor sessions` shows them in its
`retention` row, which warns when any answer does: Codex compresses rollouts, a settings
file can't be read, a configured account's folder doesn't exist or can't be read, or
`cleanupPeriodDays` is not a whole number of days, 1 or more. Neither changes a setting:
to keep Claude Code's transcripts longer, raise `cleanupPeriodDays` yourself, in each
account's folder.

When `/api/shells` first reads an ended Claude Code shell, it copies the last 4,096 bytes
of the shell's output file into sessions' private `shell-tails.jsonl`. The file rolls at
4 MB and keeps one older generation, so the two use at most about 8 MB. This copy is made
only on a read. If Claude Code cleans the output file before anyone reads the session's
shells, no output tail remains to copy. Codex needs no copy because its rollout holds the
ended command's output. `moxi doctor sessions` reports the kept-tail store's size in its
`shell tails` row.

Root settings such as `claude.projects`, `codex.sessions`, `opencode.database` and
`grok.sessions` name the first root when it is not the usual one. Further roots come from
the harness's rows in the core `accounts` list (`moxi config moxi path`). The reading
process's own root always comes first, so it wins when two accounts hold the same session.

For Claude Code and Codex the harness's default folder (`~/.claude`, `~/.codex`), when
its root exists, stays a live root while `CLAUDE_CONFIG_DIR` or `CODEX_HOME` names another
folder, after the accounts' roots, so its sessions are live whether or not the shell that
starts the reading process sets the variable; a root setting (`claude.projects`,
`codex.sessions`) that names the root leaves it out. A folder only the variable names is live only in a
shell that sets it: to have its sessions read from every shell, list it as an account in
the core `accounts` list. With no configured account rows and the variable unset, sessions
keeps the one-root default.

`pi.root` names Pi's sessions root (see Pi under "The records").

`moxi config sessions` shows the root settings.

## Cowork

When `cowork.enabled` is true (default `false`; `moxi install sessions` leaves it off
and lists it, and `moxi config set sessions cowork.enabled true` turns it on), sessions
also reads Claude Desktop's local Cowork sessions under each existing Desktop data
folder's `local-agent-mode-sessions` directory:

| system | Desktop data folders |
|---|---|
| Linux | `${XDG_CONFIG_HOME:-~/.config}/Claude`, `${XDG_CONFIG_HOME:-~/.config}/Claude-3p` |
| macOS | `~/Library/Application Support/Claude`, `~/Library/Application Support/Claude-3p` |
| Windows | `%APPDATA%\Claude`, `%LOCALAPPDATA%\Packages\Claude_*\LocalCache\Roaming\Claude`, `%LOCALAPPDATA%\Claude-3p` |

Only Linux was checked on a real machine; the macOS and Windows folders follow Claude
Desktop's documented and reported paths. Set `cowork.desktop_dirs` to replace the table
when Desktop lives elsewhere.

Inside each `local_*` session folder (up to five levels below the Cowork root), sessions
reads from the best source present: the Claude Code transcript under
`local_*/.claude/projects/<project>/<id>.jsonl` where one exists (with its subagent and
workflow files), else `local_*/audit.jsonl` (Claude Code's stream-json log, with its
session id taken from its first `system/init` line within 1 MiB and inline subagents
grouped by `parent_tool_use_id`). Where both exist for the same session id, the transcript
shadows the audit log. Next to a transcript, an audit log lacks `parentUuid` chains (lines
read in file order), per-line `cwd`, `gitBranch` and version (taken from `system/init`),
Claude Code's own timestamps on assistant answers (using Desktop's `_audit_timestamp`),
`custom-title` lines, attachment/queue lines, and separate subagent files under their own
agent ids.

**sessions never writes, locks or changes modes in a Desktop folder, and never opens
`local_<id>.json` metadata, `.audit-key`, `uploads`, or `outputs`.** Cowork rows carry
`held_in` `"cowork"`, carry no resume command, and omit VM folders that do not exist on
this machine from folder lists. `moxi doctor sessions` reports each Cowork root in its
`cowork` row (session counts from transcripts, from audit logs, and any unreadable parts),
and `moxi sessions root` prints the same counts. Because Cowork runs no turns hooks,
searching Cowork sessions in memory uses memory's catch-up timer
(`moxi config set memory ingest.timer.enabled true`).

## Uploads

`moxi sessions upload PATH...` reads export files into sessions' own upload store, so
sessions from another machine, or exported from a harness, are listed, read and searched
with the rest. Each PATH is a file, a zip (each file in it is one member, read as a stream,
never unpacked to disk) or a folder (walked for files, links not followed). One upload is
one set: a Claude Code subagent's file joins its session's transcript wherever it sits in
the set.

```
moxi sessions upload ~/from-laptop/projects      # a copied projects folder
moxi sessions upload rollout-2026-11-30T23-47-02-01a23024-....jsonl
moxi sessions upload session.json --json         # opencode export ses_... > session.json
moxi sessions upload claude-export.zip
moxi sessions upload --formats                   # each format's name and line
moxi sessions uploads list [--harness H] [--json]
moxi sessions uploads remove SESSION [--harness H] [--app APP]
```

The formats, each recognised by its content and asked in this order:

- `claude-code`: Claude Code transcripts (`<session>.jsonl`) and subagent files, copied
  from a projects folder (Claude Code has no export command). A subagent's file is known
  by its lines whatever its name, and is refused when the upload holds no transcript of
  its session and the store holds none. A copied projects folder's `memory/` and
  `tool-results/` folders and `agent-<id>.meta.json` sidecars are skipped, unopened.
  `/export`'s text is no transcript and is refused.
- `codex`: Codex rollouts (`rollout-<time>-<thread>.jsonl`, Codex has no export command
  either) whose first line is the `session_meta` its name names. A `.jsonl.zst` is
  refused: decompress it with zstd first.
- `opencode-export`: `opencode export <id>`'s JSON. Its rows go into the store's database;
  the export carries no part times, so each part takes its message's time, and a model
  step's times read as its message's.
- `claude-ai-export`: the zip from Claude's Settings → Privacy → Export data, or its
  `conversations.json` alone. The reader skips the other zip members unopened and
  stores each conversation as a chat with app `claude`. If the conversation branches,
  it follows the newest message back through its parents and reports the number of
  messages outside that path. A conversation over 512 MiB or missing a required field
  is refused on its own.
  The reader keeps only the fields in the [chat line format](#chat-line-format).
  It drops summaries, account data, message `updated_at`, block citations and timestamps,
  `display_content`, attachment sizes and types, and `file_uuid`.

More formats come from installed packages, through the entry-point group
`moxi.sessions.formats` (`moxi_sessions.formats` says what a format is). Each is asked
after the built-ins, by entry-point name; `--format NAME` asks only that one. `moxi doctor
sessions` names one that won't load.

**The store** is `uploads/` in sessions' data folder, laid out as each harness lays out
its own records (`claude/sessions/<uuid>.jsonl`, `codex/YYYY/MM/DD/rollout-...jsonl`,
`opencode/opencode.db`, `chat/<app>/<id>.jsonl`), so its sessions read as any other.
Each stored path is built from
ids that pass the harness reader's tests, never from an uploaded file's name, and the
reader reads each file whole before it is put in place. The store and its record
(`uploads.json` in sessions' state folder) are private to you. The record holds ids,
formats, times, sizes and counts, never a session's text, an uploaded file's name or a
member's path; an installed format's own words for a member it failed on are shown, not
recorded. Nothing of an upload is kept but its sessions: the files given are read
where they are and nothing is written beside them. One upload runs at a time
(`uploads.lock`); a second says it is waiting.

**One session, one copy.** A stored session is keyed by its harness and id (a Codex
thread's rollouts are one set). Chats also use the app, so two apps can share an id.
The time used to compare copies is the newest time in the transcript, OpenCode's
`time.updated`, or the chat header's `updated_at`.

| | |
|---|---|
| `added` | nothing stored and no root holds it |
| `updated` | stored and the upload's copy is later: the files it brings replace theirs |
| `unchanged` | stored at the same time with the same bytes |
| `kept` | stored as new or newer, or at the same time with other bytes |
| `here` | the live root or a Cowork root holds it at all, or an archive folder as new or newer: not stored |
| `refused` | it can't be stored: it names no time, its id or a name disagrees, its reader can't read it, or a file of it couldn't be copied in or put in place (a damaged zip member, a file another process holds); the other sessions go on |

An upload never deletes: a newer copy keeps every stored file it doesn't bring (a later
transcript without its subagent folder keeps the stored subagent files), and an OpenCode
export keeps the stored rows it doesn't bring. Only `moxi sessions uploads remove` removes
a stored session, files and rows only, never a folder; its rows stay in memory's search
until `moxi memory reindex`. If two apps share a chat id, give `--app APP` to choose
which copy to remove. When a stored file can't be removed (another process holds
it open on Windows), it says so with the OS's reason but doesn't name the file, writes the
record again from what the store still holds, and exits 1. An archive folder that doesn't
answer is named ("not compared with ...") and the session stored.

**Limits.** `uploads.max_file_mib` (2048) is the largest file an upload takes, a zip
counted packed, refused before it is read. `uploads.max_read_mib` (8192) is the most one
upload reads, every file and zip member together, each byte counted once however often it
is read; the members read whole by then are kept and the rest refused. An upload takes at most 100,000 members; a zip inside a zip,
and a member whose name is absolute, holds `..` or is longer than 1,024 characters, is
refused.

`upload` prints one line per member (its name, its format, its counts, skipped, or why it
was refused) and a total line, `added 41, updated 3, unchanged 210, kept 0, here 2,
skipped 14, refused 1`, or with `--json` one object. It exits 0 when nothing was refused,
1 when anything was, 2 for bad arguments; a skipped member is no refusal. Once it is done,
sessions calls each entry point of `moxi.sessions.stored` with each harness and the
sessions it added or updated: memory's starts a catch-up walk, so they are searched.

Uploaded rows carry `held_in` `"uploaded"`, the list and the page mark them `uploaded`,
and they carry no resume command. A folder an uploaded session names that isn't on this
machine is in no folder list. The connector serves them like every session.

**From the page.** At the desk, the sessions list's header has `Upload`, which opens a
panel naming the formats installed, with a drop area and two pickers (several
files, or a folder). One drop or pick is one upload: the page sends each file, with its
position and its path in what was dropped, to sessions' page server, which keeps them in
`incoming/<run>/` in sessions' state folder, then starts one child, `moxi sessions upload
--run RUN`, that reads them as one set, as above, and removes the folder at its end. The
panel shows each file's bytes sent, then what each file brought; the list reads again when
the upload is done. `--run` is for that child: it takes a run's id, never a path, and
reads only that run's folder. The record keeps the run's state and its counts by each
file's position, never a name; a page reloaded mid-upload shows the files as `file 3`. A
run left behind (opened and never started, or its child gone) is removed by the page's next
upload and named by the doctor's `uploads` row until then. The page server takes a file up
to `uploads.max_file_mib` as it stood when the page server started. The phone has no
`Upload`.

### Chat line format

The `chat` harness reads Moxi chat files from the upload store under
`chat/<app>/<id>.jsonl`. The first line is a JSON object with `type: "chat"`,
`format: 1`, `app`, `id`, `title` (text or null), `created_at`, `updated_at`, and
`read_by` (the format that wrote it). Timestamps are ISO 8601.

Each following line has `type: "message"`, an `id`, `role` (`user` or `assistant`),
`at` (ISO 8601), and a list of `blocks`. A block has a `type` and the fields below.

| Block | Fields |
| --- | --- |
| `text` | `text` |
| `thinking` | `text` |
| `tool_use` | `id`, `name`, `input` |
| `tool_result` | `tool_use_id`, `text`, `is_error` |
| `attachment` | `name`, `text` |
| `file` | `name` |
| `other` | `kind`, `text` |

The reader uses fields it knows in newer versions and treats an unknown block type as
`other`. Use `moxi sessions list --harness chat` to list chats. To read one, use
`moxi sessions read ID --harness chat`. Use `APP:ID` when more than one app has that ID.

## Archive folders

A harness deletes or moves old transcripts, so you may keep copies elsewhere: copied out
before Claude Code's cleanup, or on another machine's disk. Name those folders in
sessions' config and sessions reads them after every live root:

    moxi config set sessions claude.archives '["/mnt/old/claude-projects"]'
    moxi config set sessions codex.archives '["/mnt/old/codex-sessions"]'

A folder is named by an absolute path: one starting with `/` on Linux and macOS; on
Windows a drive path (`E:\old`, `E:/old`) or a UNC path (`\\nas\old`). A folder with no
drive (`/old`) or a drive-relative one (`E:old`) is offline without a test.

Each folder is laid out as the harness lays out its root: Claude Code's
`<project>/<session>.jsonl` (subagent files beside it as usual), Codex's
`YYYY/MM/DD/rollout-...jsonl`. They are read in the order named, after the live roots, and a
session an earlier folder holds is read from that folder only, whatever the copies' times.
OpenCode has no archive key: its records are one database the harness keeps. None is
configured by default.

**sessions never writes, creates, moves, renames, deletes or locks anything in an archive
folder, and never changes a mode there.** It opens files there read only.

To resume an older session, copy its file and any same-named directory beside it
back to the corresponding folder in the harness's own root. The next listing picks
up the live copy. Claude Code clears old transcripts, so it can clear a transcript
you copied back with its old date. If the archive folder is another account's own
root, you can add that account to the core `accounts` list to see and resume its
sessions as ordinary sessions.

**Offline is not gone.** A folder answers when it can be listed within `archives.answer_wait_s`
(5 seconds by default; raise it for a slow link). Before a call asks archive folders,
sessions tests every one it will ask together, one child process each, and waits for all
of them at most once, however many don't answer. A folder that is absent, isn't a
directory, fails, or doesn't answer in time is offline: a read skips it and says so, and it
is never read as holding no session. A process keeps each folder's answer for a minute.
Once a folder has answered, its listing and reads run in the calling process, and a mount
that stops answering partway can hang that call; the wait doesn't bound that. The test is
the core's (`moxi.archives`), which other modules use for their own archive folders.

Only a caller that asks pays that wait:

- `moxi sessions read` asks the archives only when no non-archive root holds the session,
  and `moxi sessions find` does the same.
- Through the API, `find(harness, session, include_archives=True)` asks every non-archive
  root, then each archive folder; `find` without it asks the non-archive roots only.
  `sources` asks the root it is handed, or the first live root. `corpus(harness,
  since=None, heads=True)` lists every folder of a harness, the live roots and then each
  archive folder, one `Listing` each, for a caller that walks
  them all.
- The Sessions page server's older-session routes require `archived=1`.
  `/api/archived` filters and pages a local index of the configured folders. It starts a
  detached walk for each folder due for a refresh. If a folder goes offline, its last
  indexed rows stay visible in the response. Each folder's entry counts the sessions it
  gives under the request's filters. The ordinary list uses the live roots.
- An opted-in session request tries the live roots first. If it needs an archive
  folder, the thread, earlier turns, subagents and background shells use separate
  readers. Up to four older reads can run at once. A request waits up to ten seconds,
  including any wait for a reader. The shell view uses the transcript and output
  tails Sessions already kept.

What the API says of a folder: a probe of one that doesn't answer is `unreadable: <why>`,
never `miss`; `Found.unknown` is true when no folder asked holds the session and one
didn't answer; a `corpus` listing of one is `ok=False` with its reason, never an empty
listing. A `corpus` listing records in `unreadable`, at any depth, a directory it can't
list, a file it can't open, and an entry it listed and then found gone, since a mount that
drops partway often shows as files not found. It marks a folder whose top level holds no
entry `empty`, since a disk that isn't mounted can leave its mount point an empty
directory, and `archive_answers(folders, fresh=True)` says the same of a folder now. A live
root that doesn't exist is `absent` and the archive folders are listed; a live root that
exists and can't be listed lists none of them, since which of their sessions it holds is
not known. Every Codex folder is read with the live root's imports file.

Setup prints each archive folder and whether it answers now; `moxi doctor sessions` has an
`archives` row, `off` with none configured, `ok` when each answers, and `warn` naming each
that doesn't, with the fix in words: make each folder answer, or take it off
`claude.archives` or `codex.archives`. `retention()` names each harness's archive folders in
`archive_dirs` without touching them.

The index for older sessions keeps transcript details in sessions' local state directory.
It stores session names, paths and times without storing message text. `moxi uninstall
sessions --purge` removes the index along with sessions' other state.

Each archive folder has a separate walk. A later walk reuses completed reads for files
with the same path, size and modification time. On Windows and macOS, the walk lists
files that the operating system marks as not downloaded using file metadata alone.
On Linux it reads the head and tail of each new transcript. An archive folder that stops
answering keeps its last known entries.

Opening a marked older session on the page or with `moxi sessions read` tries to read
the file. If the read returns no data or fails, download the file or make it available
offline in your file sync app, then try again.

The `older sessions index` and `older sessions walk` rows of `moxi doctor sessions` read
the local index. They show whether the index is readable and report each folder's saved
walk status, files seen and last completed walk.

## Cloud sessions

A cloud Claude Code session (one started at claude.ai/code, by `claude --cloud`, or by
Moxi's cloud module) keeps its transcript in the cloud, not on this machine. With
`cloud.enabled` on, sessions pulls each such transcript it knows of into a store of its
own, lists and reads it like a local Claude Code transcript marked `cloud`, and memory
indexes it with the rest. Off by default: `moxi install sessions` leaves it off without
asking and lists it, and this turns it on:

    moxi config set sessions cloud.enabled true

**Which sessions.** Moxi can't list an account's cloud sessions, so sessions pulls only
those on its list. An id reaches the list by `moxi sessions cloud add`, by hand, or
through the API's `cloud_add`, which other modules call when they learn of a session. It
takes a `session_...` or `cse_...` id, or the session's `https://claude.ai/code/session_...`
link; a share link or anything else is refused. A session started at claude.ai/code that
nothing reports is pulled only once someone adds it.

Two ways need no one to type the id, and each records only while `cloud.enabled` is on:

- **A chat's `startup`.** With the `connector` extra, a chat in the Claude apps that passes
  its session id to the connector's `startup` has it handed to sessions with the
  identifier the call gave (the agent's name), whatever the grant, and sessions starts one
  detached child, `moxi-sessions-cloud --took SESSION --at TIME --identity NAME`
  (`--identity` left out when there is no name), and waits on nothing. The child records
  the id (source `startup`), when `startup` handed it over, and the name, which the list
  keeps as the entry's `identity`. When the same identifier gave another session's id
  before, that previous session is pulled at once, as `pull` would, so its last turns are
  copied when that agent's new chat starts; another identifier's sessions are never its
  previous one. An id given without a name, or added by hand, is nobody's previous session
  and pulls none. The same id again pulls nothing; the same id under another identifier
  takes the new name, and the one before it among that identifier's sessions is pulled.
  Two children that run out of order leave the list as in order. While copying is stopped
  the child records the id and its name and pulls nothing. When the name changed and a
  copy is stored, the child tells memory at once, without a pull, so the copy is in that
  agent's start list. An agent whose name is qualified by its project (`name@project`)
  isn't told apart from another of the same name: an identifier can't hold the `@`, so its
  copies carry the bare name. A child
  that can't start leaves a line in sessions' log, `<sessions state dir>/logs/cloud.log`
  (where the children write), and a `warn` row in `moxi connector status` until a later
  hand-off starts one; that id isn't recorded. sessions takes no part in agents' mail,
  so `startup` never reads its taking an id as the chat's address being saved.
- **`moxi cloud start --cli`.** With cloud's `sessions` extra, the session link `claude
  --cloud` printed is recorded with source `cloud-cli`.

The API's `cloud_add` with either of those sources records nothing and returns None while
`cloud.enabled` is off; with `hand` it records all the same.

**The pull.** A timer, `cloud`, pulls each listed session every 5 minutes. A pull that
brings no new line doubles that session's wait, up to 2 hours; one that brings a new line
sets it back to 5 minutes. A session with no new line for `cloud.settle_days` (7) is
`settled` and the timer stops pulling it; adding it again or pulling it by hand makes it
live again. Three pulls in a row that find no such session, can't load its history or won't
copy it without a checkout of its repository turn it `unpullable`, as twelve refused for
another reason do, and the timer leaves it alone until you add or pull it again. Three that
fail turn it `failing`, pulled every 2 hours. Each pull runs Claude Code's own teleport,
bounded by `cloud.pull_wait_s` with everything it started:

    claude -p --teleport <session> --safe-mode --strict-mcp-config --tools "" \
      --model haiku --output-format json "/model"

`/model` is a command Claude Code answers itself, so a pull runs no model turn and costs
nothing; the next part says how Moxi makes sure. `--safe-mode` loads none of your hooks,
plugins, MCP servers or `CLAUDE.md` files, `--strict-mcp-config` loads no MCP server, and
`--tools ""` gives it no tool. sessions takes the cloud's lines from the copy Claude Code
writes, merges them into the store, and removes the copy with `claude purge`. The pull's
own command and its output are never stored, and the cloud session doesn't show them. A copy
a pull couldn't remove is never listed as a session, and `moxi doctor sessions` warns of
it.

It uses the `claude`, the `git` and the Claude config folder your terminal uses: the `PATH`
and `CLAUDE_CONFIG_DIR` the core's terminal record holds (made by `moxi modules` typed in
your own terminal), with every `MOXI_*` name and a Claude Code session's own `CLAUDE*` names
removed, so a pull from the timer finds what your terminal finds. Where the core's
`accounts` setting has a row for Claude Code, the default account's folder is used instead.
Where it has several, a session the default account doesn't hold is asked for under each
of the others in turn, each try a pull like any other, and "no such session" is the pull's
answer only when every account gave it: one of the three, however many accounts there are.
The account that held a session is kept with it, and later pulls ask that one alone.

**Never in a checkout of yours.** Claude Code copies a session that has a repository only
into a checkout of it, and would fetch and check out its branch there. A pull runs in a
folder of sessions' own, `<sessions state dir>/cloud-pull`, made an empty git repository
for every run, with `origin` naming the session's repository once Claude Code asks for it,
and with git kept from fetching anything. So a pull brings the conversation and no code.

**The copy's folder.** A stored copy is placed in the folder its repository is checked
out in on this machine: every stored line's `cwd` names it, so the copy lists in the recent
group and under its project, `moxi memory search --project` finds it, and the project's
start list and `moxi memory export` take it, as they do a local session. `cwd` is that
folder here, not the folder the cloud session ran in, which no copy holds. The repository
is the one Claude Code asked a checkout of, when it is a GitHub `owner/name`; nothing is
guessed from the conversation. sessions asks git, never the folder itself, in this order:
the folder the copy already has, the roots in projects' list (with the `projects` extra),
then the working folders of this machine's own sessions, newest first, those with a part
named as the repository first. A folder whose `origin` names the repository (an https, an
SSH or an SSH alias's remote) is its checkout; a subfolder or a linked worktree stands
for its main work tree, and sessions' own pull folder never does. A projects root wins
over everything, then a checkout named as the repository, then the newest. Each git call
gets 3 seconds and one repository's look 20 in all; a folder that doesn't answer is
passed over. The look runs after the pulls, without their locks, at each run for a copy
that was never placed, and once a day for each repository; within the day a new copy of
a repository only asks for the folder the others have. A copy whose folder is gone keeps
it until another checkout is found. A copy has no folder when it has no repository,
when none is checked out here, or when its repository is on a host other than GitHub;
it then lists with the folders of no project, and memory gives it no label. A pull is a
program's run, so the line's `entrypoint`, which would say so, is never stored: a copy
reads as a person's session, also one of a cloud session a program started.

**When a pull might have used a model, everything stops.** After every run sessions reads
Claude Code's own count of turns, cost and model use. All three must be zero, or Claude Code
must have refused before a session began, with no answer and no transcript. Anything else,
a number that is missing, an answer that can't be read, or a pull that was ended or never
came back, stops the timer, `pull` and every other caller. The stop is a file,
`<sessions state dir>/cloud-stop.json`, written before each pull starts and removed only
when the pull is proved free, so it lasts over a restart, and turning `cloud.enabled` off
and on doesn't end it. `moxi doctor sessions` fails, `moxi sessions cloud list` says it
first, and with the `comms` extra comms' queue owner is told once. The words name the
session and what its copy used. One command turns copying on again, typed by a person in a
terminal of their own:

    moxi sessions cloud enable

**Privacy.** Every pull downloads the session's transcript to this machine, up to a few MB,
and sends nothing of it anywhere. The store, the list and the stop file are private to your account (mode
0700 and 0600 where the system has modes), outside any repository. Logs and the list hold
ids, times, counts and Claude Code's first error line, never a transcript's text; the list
also holds the folder each copy is placed in. `moxi memory export` takes a copy whose
folder is in the project, redacted, as it takes the project's local sessions, so its turns
go to the project's export repo.

**The store.** Every pull of a session merges into one stored copy, matched by each
line's id. No merge drops a stored line or puts a shorter version in its place, so what the
cloud has since dropped in a compaction stays. Turns written between the last pull and a
compaction are lost, and recorded as a gap. The store is laid out as Claude Code lays out
its projects folder,
`<sessions data dir>/cloud/claude/sessions/<store id>.jsonl`, where the store id is a
UUID made from the session's id, the same on every machine. The list is `<sessions state
dir>/cloud.json`. Nothing removes a stored copy unless you set `cloud.keep_days`: the
cloud may no longer hold what a copy holds, and Claude Code's `cleanupPeriodDays` does not
apply to it.

**Reading it.** `moxi sessions list`, `find`, `read`, the page and the API read a stored
copy like any Claude Code transcript, by its store id. A row has `held_in` `cloud`,
`is_cloud` true and `link`, the session's claude.ai/code link, and no resume command: the
page shows `cloud` after the row's name and offers `Open in Claude` instead of `Resume`.
Its `gaps` are the turns no pull brought. Above a copy, `moxi sessions read`, `read_session`
and the page say what it lacks: the turns missing before a compaction, with the session's
link, and that a subagent's own turns are never in a cloud copy (`lacks` in `read --json`).
`claude --resume` can't open a stored copy, and its row's `folder` is its checkout's
folder here, or none. A session you also teleported by hand lists
twice: once as the local copy Claude Code left, once as `cloud`. When memory is installed
it indexes each stored copy on its next walk, which a pull that stored lines starts.

**Commands.**

- `moxi sessions cloud add SESSION` records a session by its id or link (exit 2 for a form
  Moxi can't pull).
- `moxi sessions cloud list [--json]` shows each session: its id and store id, state,
  where its id came from, the last pull and its answer, lines stored and gaps.
- `moxi sessions cloud pull [SESSION] [--json]` pulls one session, or every due one, now;
  exit 1 when a pull failed, exit 3 with the reason while copying is stopped.
- `moxi sessions cloud enable` says why Moxi stopped copying, asks for a yes, and turns it
  on again. Without a person's terminal it changes nothing and exits 3.
- `moxi sessions cloud remove SESSION` forgets the session and removes its stored copy.

Each refuses, exit 3, while `cloud.enabled` is off, except `list`, `enable` and `remove`.
`moxi-sessions-cloud --due` is the `cloud` timer's script, and `moxi-sessions-cloud --took
SESSION --at TIME [--identity NAME]` the child a chat's `startup` starts; neither is a
command to type.

**Removing.** `remove`, or a `cloud.keep_days` you set, doesn't take a copy's rows out
of memory's search: they stay until `moxi memory reindex`, which reads the store without
them.

**Settings.**

| Key | Default | What |
|---|---|---|
| `cloud.enabled` | `false` | Pull the cloud sessions on the list, on the `cloud` timer, and record ids. |
| `cloud.settle_days` | `7` | Days with no new line before the timer stops pulling a session. |
| `cloud.pull_wait_s` | `120` | Seconds one pull may run before it is stopped. |
| `cloud.keep_days` | `0` | Days after a copy's newest line before the timer removes it, 1 or more; 0 keeps every copy until you remove it. A negative number is refused. |

**The doctor.** `moxi doctor sessions` has a `cloud` row. It checks what a timed pull
will use, not what the doctor's own shell has: the environment the timer starts with,
with the terminal record's `PATH` and `CLAUDE_CONFIG_DIR`. It fails, with the reason and
the command, while copying is stopped. It is `off` while `cloud.enabled` is off. It warns when there is no terminal record or it can't be read,
when no `claude` or no `git` is on the `PATH` the record holds, when `claude auth status` doesn't say
it is signed in with claude.ai (a pull needs a claude.ai sign-in), when the `cloud` timer
isn't written, when the newest pull failed, when the newest pulls of two or more sessions
all found no such session (the config folder may be signed in to another account), when a
session is `failing`, when Claude Code
won't copy a session into the empty repository, when one is set aside after twelve
refusals, or when a pull's copy is still on disk. Otherwise it is `ok` with the sessions' counts by state, the
newest pull's time, the sessions with gaps, and those set aside because the cloud has no
history of them.

Pulls were run on Linux and not yet on macOS or Windows.

## The cut list

A cut list names the transcript files a reader may read as they stood at a past moment,
and the byte each is read to. It holds paths, sizes and hashes, never a record's text, so
it costs one `stat` per file unchanged since the moment and almost no disk. A test that
must see only what was there before a moment uses one, rather than a copy of the
transcripts.

`make_cut_list(at, dest, *, exclude_sessions=(), session_cuts=None, harnesses=None)`
writes one for `at` (an aware datetime or epoch seconds) to `dest`. It lists Claude Code,
Codex and Pi, whose sessions are append-only line files with a time on each record, across
every root and archive folder `corpus` lists, sessions' own stores among them, and each
Claude Code session's `tool-results` files. OpenCode, Muse Code, Grok Build,
Antigravity and GitHub Copilot CLI are left out, and the list's head names them.

- A file last modified 2 seconds or more before the moment is read whole. The 2 seconds
  cover a filesystem that keeps coarse times (FAT keeps 2 s, HFS+ 1 s), where a write just
  after the moment can carry a time just before it.
- Any other file is scanned from its start and stops at its first record dated at or after
  the moment, of whatever kind. Its byte is the end of the last record dated before the
  moment ahead of that stop, so nothing dated at or after the moment is ever inside it.
  The cost: a record dated before the moment that sits after a later-dated one is left
  out. On Claude Code this happens in nearly every session that spans the moment, since a
  bookkeeping line (a `call-started` line, a queued prompt) often carries a later time
  than the conversation lines written after it, so such a session loses its last records
  before the moment. A record with no time stays only when a record dated before the
  moment follows it, and a last line with no newline is never kept.
- A `tool-results` file holds no dated record: it is listed whole when last modified 2
  seconds or more before the moment and left out otherwise.
- `session_cuts` maps a session to an earlier moment of its own, at which each of its files
  is cut instead. A session whose main file holds no record before its moment, and each
  session `exclude_sessions` names, gets no entry.

What it returns, `CutListMade`, counts the entries, the files read whole and cut short, the
sessions held, cut at a moment of their own, excluded and left out as later, and names each
root, folder or file it couldn't read.

The file is JSON lines. The first line is the head, `{"cut_list": 1, "at": ...,
"harnesses": [...], "left_out": [...]}`; each later line is one file: its harness, session,
role (`main`, `subagent` or `tool_result`), agent and workflow, the root it was listed under
and that root's kind, its path under the root and in full, the same file in an archive
folder when one holds it, the byte, and the SHA-256 of the up to 4 KiB before the byte.

An entry checks out while its file, or else its archive copy, holds at least its byte and
the up to 4 KiB before the byte hash the same. The check covers only those 4 KiB: an
append leaves an entry checking out, and so does a change further back in the file, while
a change within them, a truncation or a delete doesn't. Name a list in sessions' config and `moxi doctor sessions` has a `cut list` row:
`off` with none named, `ok` when every entry checks out, and `warn` counting the entries
changed or gone since the cut and those read from an archive folder that doesn't answer,
or when the file can't be read or isn't a cut list. The row checks entries as a read
through the list does, testing each archive folder for an answer before it opens anything
there:

    moxi config set sessions cut_list /path/to/sessions.jsonl

### Reading through the list

When `cut_list` is set, past sessions are read only from the list, never from the live
roots, and each file only up to its byte:

- `roots()` gives the folders the list's entries were listed under, each a root of kind
  `cut` whose `cut_from` is the kind it had when the list was cut; a harness the list
  leaves out has none.
- `sources`, `corpus`, `find` and `subagents` answer from the list alone and walk no
  folder. Each entry is listed with its byte as its size and a change time no later than
  the list's moment, and a hit carries its byte as `size`. A root handed in that is none of
  the list's folders, and a harness the list leaves out, is refused.
- `locate`, which `moxi sessions read ID` uses, gives the session's entry with its byte as
  `size`, and the read keeps that bound. The catalog behind `moxi sessions list` and the
  page lists the list's entries, and every read it makes of one (its head, last turn,
  prompt, start hooks, and its subagents' ends and times) stops at the entry's byte. A
  subagent's sidecar is not read for whether it finished.
- Every read of a source stops at its entry's byte, whoever hands it in. A source the list
  doesn't hold is refused.

An entry is read only while it checks out, from its live file or else its archive copy.
Before any file in an archive folder is opened, every archive folder the entries need is
tested together, one wait of at most `archives.answer_wait_s`, so an archive that doesn't
answer is a refusal naming it, never a hang. An entry that no longer checks out is refused
as `changed since it was listed` with why, never read whole: a listing names it among its
unreadable parts, `find` probes it as `unreadable`, and `moxi sessions read` exits 1
naming the list. A list that can't be read, or isn't a cut list, refuses every read
rather than fall back to the live roots. `moxi sessions root` prints the list's folders.

`check_cut_list(path)` says how the entries of the cut list at `path` check out now,
checked as a read checks them, and writes nothing: how many it holds, how many are
changed, gone, or in an archive folder that doesn't answer, how many sessions it holds,
and each session with an entry changed or gone. A session the harness deleted, with no
archive copy, shows there.

The transcript-read guard keeps covering every live root and adds each of the list's
folders that is none of them, so a folder the list names is guarded however the seat's
own roots are set. A folder listed from an archive folder is compared as an archive folder
is, by its path as written, never resolved, so judging a call touches none of them. While
the list can't be read, the guard refuses every call it judges that names a path, naming
the list and `moxi doctor sessions`, rather than fall back to the live roots alone.

`find_markers(at, markers, *, harnesses=None)` reads every file a cut list for `at` would
hold, each up to its byte, for marker lines, such as the prompts of a test that must not be
found. A marker matches when its words, case folded, stand in that order with nothing
between them inside one text of a record, or in a `tool-results` file; a marker with no
word is refused. For each session it gives its earliest hit (`MarkerHit`): the time to cut
the session at (the record's own time; for a record with no time the next dated record's,
or with none after it just after the last dated one before it, or with none in the file
the file's last-modified time; for a `tool-results` file its last-modified time), which
marker, the file, and the record's
kind and `writer`, so a hit in a message the person at the keyboard typed reads `person`.
Handing those times to `make_cut_list` as `session_cuts` keeps each such session up to just
before its first marker.

Both read transcript, account and archive files read only, and write nothing but the list.

### A copy to resume

`copy_cut_session(cut_list, session, *, work_dir, env=None)` copies one session's entries of
the cut list at `cut_list`, each up to its byte, under a new session id into the live home
the harness has in `env`, where it looks for the sessions of `work_dir`, and returns the
new id. A harness resumed with that id in `work_dir`, started with `env`, begins from the
session as the list holds it. `cut_list_holds(cut_list, session, *, harness)` says whether
the list holds an entry for the session of that harness, and writes nothing.

- Claude Code: `<projects root>/<project>/<new id>.jsonl`, the project folder named from
  `work_dir` as Claude Code names it (each character but an ASCII letter or digit made
  `-`, cut at 200 characters with a hash after it), and the session's subagents and saved
  tool output under `<new id>/`, at the places they have under the session's folder.
- Codex: `<sessions root>/YYYY/MM/DD/rollout-<time>-<new id>.jsonl`, the date and time the
  rollout's name gives. A thread Codex spawned is a session of its own in the list, and is
  not copied with it.
- Pi: `<time>_<new id>.jsonl` in the folder Pi looks in when it runs in `work_dir`: the
  session folder `PI_CODING_AGENT_SESSION_DIR` or Pi's `sessionDir` setting names, else
  `--<work_dir>--` under its agent folder's `sessions`.

The roots are each harness's own rule over `env` (the calling process's environment when it
is not given), not sessions' `claude.projects`, `codex.sessions` or `pi.root`. The source
is read at the path its entry names, so it may lie in another home than the copy, an
account's for one. The new id has the old one's
shape: time-ordered (UUID version 7) for a version 7 id, random (version 4) otherwise. In
each record every value that is exactly the old session id, or a copied rollout's thread
id, becomes the new one, and a working folder (a line's `cwd`, a Codex line's
`payload.cwd`) at or under the one the session's first record names moves to `work_dir`.
A line that changes is written again as compact JSON; every other line keeps its bytes,
and saved tool output is copied as it is. Text inside a record that names the old folder
or id, such as a path in a tool's output, is left as it is.

Every entry is read from its live file or else its archive copy and checked against its
hash before anything is written. The files go into a staging folder under the harness's
root (`.moxi-copy-<new id>`) and are moved into place one by one, the session's main file
last; a copy that fails takes back what it placed, so the copy is there whole or not at
all, and no file that is there is ever written over. On Windows a copy whose path passes 260
characters is placed all the same: Claude Code and Pi open such a path whether or not the
system has long paths turned on, and so does Codex while the file's folder stays under
260. Without long paths on, sessions' own `find` doesn't read a file there. A session the
list holds no entry for, or an entry changed or gone since the cut, is refused
(`CopyRefused`, a `ValueError`) naming the session or the file, with nothing written. The
source files are only read.

## The transcript-read guard

With turns installed (the `turns` extra), sessions offers turns a guard,
`sessions.transcript-read`, that keeps agents out of harness transcripts. It is off until
you turn it on, with `guard.transcript_read` (an install leaves it off and lists it) or by adding
`sessions.transcript-read` to turns' `guards.run`:

    moxi config set sessions guard.transcript_read true

When it is on, turns refuses, before it runs, an agent's call that names a path under a
transcript root: Claude Code's Read, Grep and Glob, and a shell command on Claude Code or
Codex. Copilot's Read (by its `path`), Grep, Glob and Bash are judged as Claude Code's,
Bash read as PowerShell too on Windows. Muse's `read_file` is judged by its `path`, its
`search` by each of its `paths` (the working directory when it names none), and its
`bash`, `monitor` and `bash_input` (read as sh) and `powershell` and `powershell_input`
(read as PowerShell) by their command, in the folder `workdir` names. Grok's `read_file`
is judged by its `target_file`, its `grep` by its `path` and its `list_dir` by its
`target_directory` (each by the working directory when it names none; a `grep`'s `glob`
filters names and is not joined), and its `run_terminal_command` and `monitor` by their
command. The tool sets Grok's agent type can pick bring other names, judged the same way:
`Read` by its `path` and `hashline_read` by its `target_file`; `Grep`, `hashline_grep` and
`grep_files` by their `path` and `Glob` by its `target_directory` (each by the working
directory when it names none), a `Glob`'s `glob_pattern` joined to that up to its first
wildcard; and `Shell` by its command, in the folder its `working_directory` names. The
codex set's `read_file` names its file by `file_path` and its `list_dir` its folder by
`dir_path`, and each is judged by that field as well as by its own: a call that names
both is judged by both, and a `list_dir` by the working directory only when it names
neither. A set that brings names not listed here is not judged by them. Antigravity's
`read_file` is judged by its `Path` and its `run_command` by its command. Grok's and
Antigravity's shell tools are read as sh, and as PowerShell too on Windows, since their
names don't say which shell runs them. An Antigravity `read_file` with no `Path` that can
be read can't be checked: the judge raises, and the call runs with the line below. Pi's
tools are judged too, once turns runs Pi's calls through its guards: `read`,
`grep`, `find` and `ls` by their `path` (`grep`, `find` and `ls` by the working directory
when they name none), each path read as Pi reads it by the core's Pi path reader (a
leading `@` dropped, a `file://` URL taken as its path and, on Windows, `/c/...` or
`/mnt/c/...` as `C:\...`), a path that reader can't place refused, and the commands of
`bash` (read as sh) and `powershell` (read as
PowerShell). Each harness's tools are told apart by the call's harness, so Claude Code's
capitalised names on Pi, or Pi's lower-case ones on Claude Code, are not judged. A call a
script of Pi's codemode tool makes is judged as a call of its own. sessions declares Pi's
tools to turns only while turns' guard table lists Pi, since turns refuses a guard that
names a harness it doesn't know; until then no Pi call is judged. turns' shell reader splits a shell command into simple commands, each judged on its
own, and so are the commands of each substitution in it, a `$(...)` in double quotes or
in an unquoted heredoc's body included; one is refused when one of its words, or the file
one of its redirects names, is such a path. Where bash splits an unquoted `${...}`
default or alternate into words (`cat ${x:- <transcript> }`), each of them is judged as a
word. A script a command hands a shell is read the
same way, in that shell's language: a `-c` argument (`bash -lc`, `bash --login -c`,
`bash -co pipefail`), a heredoc or here-string fed to a shell, literal text `echo` or
`cat` pipes into one, and `pwsh -Command` and `cmd /c` scripts. What the command's own text
settles is followed too: a glob that can match a transcript root or something under one
(`cat ~/.cl*/projects/*/x.jsonl`), a variable set in the same command (`d=~/.claude; ls
$d/projects`), and a path or bare word after a literal `cd` (`cd ~/.claude && ls projects`).
A glob is compared by its text, so it is refused whether or not a file is there, and one
that reaches a root through a symbolic link is found by a short look at the disk. The refusal points the agent to `moxi sessions read <session>` (adding `--harness <harness>`
for every harness other than `claude`). The roots are each harness's live roots (Claude's
configured account folders included), any enabled Cowork roots, each archive folder, and
each folder of a configured cut list. An archive
folder is compared by its path as written, with a trailing `/`, `//`, `.` and `x/..` folded
by the text alone, and is never resolved, so judging a call touches no archive folder. In a
Cowork root, judging is also text-only and opens no Desktop folder: `Read` refuses only a
session folder's `.claude/projects` and `audit.jsonl` (letting metadata files, `outputs`,
`uploads`, and `skills-plugin` pass), while `Grep`, `Glob`, and shell words also refuse
folders that may hold one (the root, folders above a session folder within five segments, a
session folder, and its `.claude`) while letting `outputs`, `uploads`, and `.claude`'s other
folders pass. Copilot's `session-state` root is narrowed by that same check: `Read` refuses
only a session folder's `events.jsonl` and `workspace.yaml`, and a search (`Grep`, `Glob`,
or a shell word) of that session folder or of `session-state` is refused too. `plan.md`,
`files/`, `research/`, `checkpoints/` and the rest of the session folder pass.

A simple command that runs this environment's own `moxi sessions` passes whatever paths it
names. The command after it on the same line is judged on its own, so `moxi sessions root;
cat <transcript>` is refused. The verbs that pass are the list
`guard.transcript_read_escapes`, `["sessions"]` by default. A module of your own that
reads transcripts for its agents can be let through by adding its verb:

    moxi config set sessions guard.transcript_read_escapes '["sessions", "<verb>"]'

A call it can't judge runs, so one fault never refuses every read: the judge raises, and
turns runs the call with one line to the model, `[turns] guard sessions.transcript-read
could not check this call (it raised ...); it ran unchecked.`, the reason in the brackets.
It raises when sessions' config or the core's list of accounts can't be read, when it
can't reach turns' path reader or refusal, for an Antigravity `read_file` with no `Path`,
and on any other fault; the log says so once
per kind and process, and a fault that lasts gives that line on every call it would judge.
A call that isn't the guard's (another tool, or no input) passes with no line. `moxi
doctor sessions` shows the fault in its `guard` row. The one exception is a configured
cut list that can't be read (above), which refuses every call that names a path. That row is `off` when the guard is off, `ok` when it
is on, turns is there to enforce it and turns offers the shell interface, and `warn` when
it is on and turns is not installed, since then nothing enforces it, when turns is
installed but offers no shell interface, since then shell commands aren't judged until
turns is updated, or while the configured cut list can't be loaded, since then it refuses
every call that names a path.

The guard is a nudge, not a boundary. Its known gaps:

- A variable the command doesn't set itself, a command's output used as a path, a brace
  expansion (`~/.{claude,codex}/...`), or a path a script builds gets past it.
- Of a command over 64 KiB, or one whose path work passes 10,000 characters, only the paths
  as written are judged. A path is charged its length, a folder a `cd` joins has a length
  limit, and a settled path is charged again for its realpath.
- In PowerShell a variable in single quotes is put in too, since the shell reader doesn't
  tell those quotes apart there. In sh a wildcard in double quotes or after a backslash is
  read as a glob, so `git add "*"` is refused where the shell expands nothing.
- In a glob a leading dot must be written: `~/*/projects` passes, since bash and zsh match
  no `.claude` with `*`. After `shopt -s dotglob` they do, and the guard doesn't see it.
- A glob that could match a root is refused even when you mean another folder beside it:
  `ls ~/.claude/*/` names `projects` too. Name the folder instead.
- It needs a turns that offers interface 9. With an older one, shell commands run unjudged,
  the log says the guard couldn't judge them, and `moxi doctor sessions` warns that they
  aren't judged until turns is updated.
- A heredoc's body fed to anything but a shell is not read as commands; only the
  substitutions of an unquoted one are.
- A path counts only when it is a transcript root or lies under one, so a search that
  starts above a root passes: `grep -r x ~/.claude`, Grep with the path `~/.claude` and
  the glob `projects/**`, Glob with the path `~/.claude` and the pattern
  `**/projects/*.jsonl`, or Pi's `find` or `grep` whose path is above a root (a `find`
  is judged by its path alone; its pattern is not joined).
- A script is read only where turns' shell reader finds one: a script file, text handed
  to a program other than a shell (`python -c`, `ssh`), a file or another program's
  output piped into a shell, and a shell option the reader doesn't know get past it. A
  script inside a script is read three deep; past that its words are judged as words.
- A path that reaches an archive folder through a symbolic link passes, since the guard
  compares an archive folder by its written path and never resolves it.
- OpenCode's root is its database file, so the `opencode.db-wal` and `opencode.db-shm`
  files beside it are not under it.
- Copilot's root is its `session-state` folder. A session folder's `events.jsonl` and
  `workspace.yaml` are refused for every harness's calls, and so is a search of that
  session folder or of `session-state`. The rest of the session folder passes, and so do
  Copilot's other files in its home, such as its config and logs.
- The doctor's `ok` means the switch is on, turns is installed and it offers the shell
  interface. It doesn't check that turns' guard loader has the guard on, so a loader that
  misses it without reporting a problem still reads `ok`.
- A word that starts with `/` is read as a path even when it is text, quotes or not:
  `echo '<transcript path>'` is refused. A quoted
  sentence that holds such a path is one word that doesn't start with `/`, and passes.
- On Windows the guard reads paths by Windows' rules (a drive or a share, either
  separator, any case), but a command's words by sh's, as Git Bash reads them: an
  unquoted `C:\Users\...` there is `C:Users...` to bash and to the guard, and passes.
  Quoted, or with forward slashes, it is read.

### The roots a call reaches

Another guard can read a call's paths with the same reader. `named_under(call, roots, *,
reach=False, escapes=(), exceptions=None, strict=False)` takes turns' tool call and a
list of absolute roots, and gives, in the order given, each root a path the call names
is at or under. It reads a shell command's paths as they are written, and follows no
glob, variable or `cd`; a guard that needs those reads them with turns' `shell_paths`.
Any call the transcript-read guard doesn't judge is read by turns' `touched_files`, so
every file a write call touches counts: Claude Code's `Write`, `Edit`, `MultiEdit` and
`NotebookEdit`, OpenCode's and Pi's `write` and `edit`, Copilot's `Write` and `Edit`,
Muse's and Antigravity's `write_file` and `edit_file`, and each file of a Codex
`apply_patch`, both ends of a move. With `reach`, it also gives each root at or under a path the call searches
below (a `Grep` or `Glob` path, Pi's `grep`, `find` and `ls`, Muse's `search`, Grok's
`grep` and `list_dir`, every shell word), and a
shell command reaches its working folder too, so a search that starts above a root
reaches it. Paths and roots are compared as written and by their real paths, and on
Windows and macOS in any case, since their default volumes name a file in any case. A
tool or harness neither reader knows reaches nothing. A simple command running one of this
environment's own `moxi` verbs passes only when the caller names the verb in `escapes`;
the guard's `guard.transcript_read_escapes` setting is not read. `exceptions`, `strict`,
`changed_env` and `find_loopback` are in interface 14. `exceptions` maps a root,
as `roots` gives it, to folders under it that don't count: a path reaches the root only
through a form, as written or real, under none of them, while a search from a folder
holding the root reaches it whatever its exceptions. `find_loopback(text)` gives the first
loopback origin in a text, read as the local-path cut reads one, or None. A Pi path Pi's reader
can't place raises ValueError, so a guard that must fail closed can, and a call that needs
turns' reader raises LookupError when turns can't be loaded or is too old to have it.

`strict` is for a guard that must fail closed. Claude Code's and Copilot's `Read`, `Grep`
and `Glob`, Pi's path tools, Muse's `read_file` and `search`, Grok's `read_file`, `grep`
and `list_dir`, Antigravity's `read_file`, and each harness's write tools are read by
their own fields. Copilot's `Read` takes `path`. Muse's `search` takes each of its
`paths`, or the working folder when it names none, as Grok's `grep` (its `path`) and
`list_dir` (its `target_directory`) do. Grok's `read_file` takes `target_file` and
Antigravity's `Path`. A Copilot `Bash`, and Grok's and Antigravity's shell tools, are read
on Windows as `sh` and as PowerShell. Any other tool is read by its input: a `command` or
`cmd` as shell text (PowerShell's where the tool's name says so), a
string under a key that names a path (each line of it, and each piece between blanks that
starts as a path does, as well as the whole), and any other string that is wholly an
absolute, `~` or `file:` path or a list of them, or that holds a separator and no blank.
Prose that mentions a path is not read as one. A path is compared by its real path too, worked out before any `..` is
folded, and a shell word is one however it is spelled: a bare word, each word of a brace
list, a `file:` URL, the rest of a short option (`-f/<path>`), and each part that `:`,
`,`, `;`, `=`, `|` or `@` sets off; on Windows Git Bash's `/c/<path>` is `C:\<path>`. A command that passes by `escapes` passes for its own
arguments; its leading assignments and its redirects are judged. What can't be read raises
ValueError: a command nested too deep, a relative path with no working folder, a file
tool's call with no path (an Antigravity `read_file` with no `Path`), a `~` with no home, a `..` after a wildcard, a brace list too long to write out that goes up a
folder, and a write call whose file can't be read. So does a call past the reader's bounds,
which keep one call from holding up the guard: 10,000 files and folders looked up, 8 Mi
characters of paths, 1 Mi characters of command, heredocs included, 64 Ki characters of
shell text inside it (substitutions and scripts), 20,000 words and commands in all of that,
and input nested 64 deep. One command in it may open with 64 words that each leave the next
one a command's first (`{`, `!`, `time`, `if` and the like; a text of them in quotes or a
heredoc doesn't count), hold 1,000 words in PowerShell, and hold a `${name:-default}` in a
word of 64 Ki characters. About
a thousand existing files (fewer the deeper they lie, since each folder above one is looked
up too), several thousand paths that don't exist, a long heredoc and a large JSON body are
all within them. A path inside a quoted program or a heredoc's text, one built
while the command runs, one relative to a folder the command changed to, and a link a
wildcard finds are not read.

`changed_env(call, names)` gives the first of the environment variables `names` that a
command in the call may set or unset, or None. A word that holds a variable's whole name
may, as written or as its brace lists make it, whatever the command: `NAME=x`, `unset NAME`,
`((NAME = 1))`, `declare -n r=NAME`, and `grep NAME` too. A word that only reads it doesn't:
`$NAME`, `${NAME}` and the like, but for `${NAME=x}` and `${NAME:=x}`, and PowerShell's
`$env:NAME` where nothing is assigned to it. `env -i` changes them all. It raises ValueError
where the command can't be read or names the variable only as it runs (`unset $x`). It
doesn't see a script written and then run, a name put together as the command runs or
spelled with an escape, a change another program makes, one made by a heredoc's text, or a
redirect that keeps its descriptor's number in the variable (`exec {NAME}>file`).

## The page

With the `ui` extra (`moxi-ui`, Moxi's browser UI shell), sessions has a page in the shell.
At its own address it lists the sessions; at a session's address it shows that session.

The page server also has `/api/shells?harness=<harness>&session=<id>`, with optional
`since` and `until` epoch seconds. It reads background shells from each session's own file
and from its Claude Code subagent files or spawned Codex threads. Claude Code shells come
from background Bash results and task notifications. Codex shells are commands whose tool
answer says the process is still running, with their end and final output from the
rollout's completed command item. OpenCode has no background-shell record, so its answer
is empty. An answer has at most 200 entries, newest noted first, and `complete` is false
when a source could not be read whole or more entries were left out. Commands,
descriptions and output tails carry the `redact` mark; working directories carry `path`.

**The list.** The sessions started in a terminal that changed in the last hour come first,
under `Active recently` (the setting `list.recent_s`). Then one group per day, for the
newest seven days that hold a session, and `Earlier` for the rest, with how many there are
and how far back they go; its `Show` brings the next older days. A day shows its first
eight sessions, and `N more · Show` adds the next thirty. The sessions a program started
are not in those rows: a day that has any ends with `N started by a program · Show`, which
shows them under the line and hides them again.

The page is drawn in the ui kit's frame: a header with the title `Sessions`, a summary of
the counts (`3 running · 1 working · 62 sessions`) and the header's acts at the right
(`Live sessions` and `Upload`, below), then the toolbar, then one section per group. Each
section is a heading with its icon, a count chip (the sessions the group holds, less those
the running group draws) and a dim note, over a box that holds one table. The first group
after the running one notes that its rows are `ended, or started outside Moxi`, since the
list can't tell which.

At the desk, an open request leads its row's State cell with `waiting on you` and
an amber diamond. The row gives the first line of the request's title, up to 80 characters,
or `has several requests`, followed by the time the oldest request opened. The Running
and Active recently groups put these rows first, oldest request first. A request appears
on a row after it has been open for one second. While the request text is unavailable,
the state reads `waiting on you` alone.

Each table has six columns: Session, Project (Folder where projects is not installed),
State, Last message, Cache and Harness, then the row's chevron. A row is named by the name
typed for the session in its harness, with its folder in the second column; without one, by the folder and when it started. With the
`projects` extra, where a project holds the session's folder, the project's key stands in
the folder's place, on the list and on the session's page alike. A stored session's State
is a dashed ring and `not running in Moxi`, with `2 subagents` after it when there are
any. Last message is the time of the newest message a person typed in the session; the
message itself shows when the row is opened. A session with no such message, and every
Codex and OpenCode session, has no time there. Harness names the harness. From 1280 px of
window up a row's cells stay on one line; the Running table has column widths of its own,
with more room for the place, the cache fact and the Harness cell and less for the state
words. Where the box is narrower than 960 px the Harness column goes, under 780 px the Project column and under
620 px the Cache column; at 720 px of window and under each row is a card that shows every
cell again. A group's `N more`, a day's program line and `Earlier`'s line are rows of the
same table.

In the toolbar, the find field takes a session id or the start of one, or part of a
folder's name or of the name the session was given in Claude Code (the one its row
shows), in any case, from two characters on. Those matches have no heading. When
memory can search your typed prompts, matches found only there appear under
`In your prompts`. Each matching row shows a `You typed:` excerpt with the matching
words in bold. The find looks through the older sessions too (below). Beside the find field are three
filters, each a button with a menu: Folder (the folders the sessions ran in, which you can
narrow by typing), Harness (the harnesses that have sessions) and When (today, the last 7
or 30 days, or a range of days), then `Clear` once one is set. The header's summary ends
in the count: `62 sessions`, or `15 of 62 sessions` once something narrows the list. With
no session yet the sections' place reads `No sessions yet.` with what the list shows, and
`Start one from Home` where launcher is installed; a list that a filter leaves empty reads
`No sessions match.`. With the `projects` extra, Project stands in Folder's place: the
projects that hold a folder the sessions under the other filters ran in, each with when
its newest session changed, which you can narrow by typing. When none is listed the menu
says why: `No project matches.`, `No project holds a folder these sessions ran in.`, or
projects' own sentence when it could not be read. A folder no project holds can't be
picked there; its rows still name the folder. The list is read when the page opens, when its tab is shown again, and
every 30 seconds while the tab is visible; groups you showed more of stay as they were.

**Older sessions.** With an archive folder set up (see [Archive folders](#archive-folders)),
the list ends in one more group, closed: `Older sessions, kept in /mnt/old/claude-projects`,
or `kept in 2 other folders`, with its count, and one line, `1,204 sessions, back to Jun 3`,
which names the folders when there are two or more. It holds the sessions that only an
archive folder holds; a session a harness's own folder still has stands in the list as
always, and is never drawn twice. A folder under your home folder is written with `~`.
`Show` opens the group, 30 sessions at a time and then `N more · Show`, newest first; its
last line is the sessions a program started, as in a day. Its rows are the list's own: the
State cell says `not running in Moxi`, and `not downloaded` where the file is marked so,
Last message is when the session last changed, and the Cache cell is empty. The group is in
no day, no count of the header and no filter menu, but the filters and the find narrow it
too, and it is not drawn when they leave none of its sessions. Lines under it say what its
folders are doing: `Reading the folder, 2,400 files so far` on a first walk; `/mnt/old isn't
answering; its sessions are listed as they were on Nov 14`, or `... so its sessions can't be
listed yet` for one never read; `Moxi couldn't read 3 parts of /mnt/old`; `12 Codex sessions
there are compressed and not listed`; and `No sessions beyond the ones in the list above`
once every folder is read whole and no filter is set. With no session in the list but older
ones, the find field, the filters and the group are drawn, and no `No sessions yet.`.

A find opens the group by itself: the older sessions whose name, id or folder match stand
under its heading, below the list's matches and `In your prompts`, and a session matched by
one of your prompts alone stands there too when it is an older one. The group is asked for
after the list's first answer, so that it never shows a copy of a session the list holds.

An older session opens in place and on its own page as any other. The page asks for it as
always and, when no live folder has it, once more in the archive folders; every later read
of that opening, `Earlier turns`, its subagents, the reading pane and its background shells,
asks there too. Under its facts one line says where it is kept: `Kept in
/mnt/old/claude-projects. It can't be resumed from there.`. It has no `Resume`, no command
and no message box, whatever launcher says. When some of its background shells couldn't be
read, a line says so: `Moxi couldn't read all of this session's background shells.`. When
its folder doesn't answer, the page says so in the server's words: `/mnt/old isn't
answering. The session is kept there; try again when it is back.`, or `/mnt/old is slow to
answer. Try again in a moment.`, and draws no `Subagents` box of the same refusal. Only a session found there is drawn without them: one found
nowhere, as a session just started whose transcript isn't written yet, keeps its `Resume`
and message box while the server's words stand. A press on `Refresh` asks again; the reads every 30
seconds do not look in the archive folders again. To resume one, copy it back (see
[Archive folders](#archive-folders)). Other pages and the window block never ask the
archive folders.

**Running now.** With launcher installed, the sessions it runs now come first, under
`Running` (noted `launched by Moxi`, its chip the number of rows), in the order Home draws
them: a session that waits on agents while nothing will keep its cache warm leads, and the
summary counts them (`3 running`). A row is named by the launch's name, with where it runs
in the Project column (`slot 3 · atlas-api`), its cache fact in the Cache column (`goes
cold at 14:20`), and in the Harness column the harness and the model, where launcher says
it. Its State is a filled dot and what it waits on (`waiting on 2 agents`, heavier, as a
need), else `launched` before it has a message, else `running`; Last message is the time
of its newest message, or of its launch. A running
session is drawn in this group only, not again under `Active recently` or its day, though
`N more` still counts it. With a filter set the group keeps the launches whose session
the narrowed list holds. A find keeps those launches when it can search prompts. With nothing running
there is no group, and a read that fails draws `Running` with `Moxi couldn't read the
running sessions`. A waiting session nothing keeps warm is a warning with nothing to
press: keep-warm is set when a session is launched. A launch whose session id launcher
has not learned has no chevron, so its State cell carries its newest message after the
words (`You:` before one you typed). Each running row with a session shows launcher's own
`state` component for it, where launcher offers it, in its Harness cell. The cell names
the harness and, where launcher gives it, the model the launch runs at, but leaves the
model out while the table is narrower than 1200 px, as the page's 1200 px column keeps
it, so that State and Cache stay on one line in a wider fallback font. The opened row
names the model on its `Session` line.
Without launcher none of this is drawn and the list starts with `Active recently`.

**Pin.** With launcher installed, at the desk, a row the launcher launched carries ui's
pin control in its Session cell. The kind is `session` and the key is
`<harness>/<session id>`, the form launcher's session pin uses. The label is the name
the row shows. The control is drawn when the row is hovered or focused. It takes no
column and adds no height. A running launch has it from `/api/running`. A row that is
not running has it when a launch holds its session. One read of
`/api/sessions?limit=200&with_session=true` says so, and a further page (`before`, the
page's oldest `created_at`) is asked only while a shown row is still unmatched and the
last page came back full. The read runs when the list first arrives, when a later page
of rows is shown and the log is not finished, and a second after launcher's topics
`launches` and `sessions` change. The refresh every 30 seconds does not read it again.
A session started by hand has no control. Without launcher, and on the phone, the list
places none and does not read the past sessions. Pinning requires a newer `moxi-ui` and
`moxi-launcher` than 0.2.10 and 0.1.6; with those releases no pin control shows. `P` on a
focused row is the shell's.

**Held mail.** With comms installed, at the desk, the list reads comms' `/api/roster` with
each read of the list and follows comms' topic `roster`. A row whose session comms' live
binding holds says the mail waiting for that name, `1 held`, on its problem line. A read
that fails, and a session no live binding holds, draw nothing of it. Without comms, and
through the phone gateway, comms is not read.

**Live state.** With turns installed too, each running row says what turns says of its
session, paired by session id as turns' Live sessions panel pairs them, in its State
cell: `working` while a turn is open, when the summary counts it (`1 working`), and the
ring of `idle` with no state word of turns' while it is closed; then what is busy (`1 subagent busy`, `2 teammates busy`, `3 shells running`, Codex's background
terminals among the shells). After a heavy `waiting on 2 subagents`, which counts
subagents and teammates, neither is counted again; shells still are. A session turns
can't read says so on its problem line, under the row, in turns' words (`Moxi can't read its live state:
…`), and so does every launch with a session id when turns' list can't be read. An opened running row adds turns' `Now` (`working on turn 9
since 18:34`), `Agents` (each subagent, teammate and shell with its state) and `Prompt
box` lines. A launch turns has no session for says nothing of it. Without turns, and
through the phone gateway, none of this is drawn and turns is not read. With sessions
installed, turns' `Live sessions` leaves the band of pages, and the list links it instead:
`Live sessions`, worded with turns' page title, among the header's acts. It is there
in every state of the page and opens `/m/turns/`. It is drawn only with turns installed,
and not through the phone gateway.

**Cache.** With cache installed, at the desk, the list reads cache's `/api/clocks` when it
opens and when its tab is shown again, and follows cache's topic `clocks`. A row of
`Active recently` whose session cache keeps a clock record for, matched by harness and
session id, says `warm until 19:12` in its Cache column, or `cold` once that time has
passed on cache's clock; the list is drawn again at that time, so the row turns cold with
no read. Opened, the row has a `Cache` line, `warm until 19:12` or `cold since 18:35` (with when cache last read it,
where cache has not rewritten the record lately), and a `Cache` link to cache's page.
Which records have a clock time and when each goes cold are cache's rules. On a running
launch launcher's cache fact wins, as it does on Home and the Comms page: the row's fact
and its `Cache` line are launcher's (`kept warm while 1 agent works` after a covered
one's), and cache's record is used only where launcher gives the launch no cache. A
record with no clock time, a session with no record and a read that fails draw nothing.
The rows of a day's group, of `Earlier` and of a find say nothing of cache, closed or
opened, whatever cache holds for them.
Without cache, and through the phone gateway, none of this is drawn and cache is not read.

A row opens in place, by its chevron (`Open <name>`, then `Close <name>`) or by a click on
its line, and several can be open at once. The session is read when its row is opened.
Opened, a row shows the newest message a person typed (`You`) and the model's newest
message after it (`Reply`), each with its time and cut at 600 characters. The row's own
message stands there from the start, while the read is on its way, when it fails and when
it has no such message: a stored session's typed message as `You`, a running launch's
newest one as `You` where you typed it, else as `Reply`. A session a program started
has no message of its own. Then it shows up to eight of its subagents, the ones that
changed last, each with what it was asked, its type, when it ran and the newest thing it
said; the `Session` line (the harness, the model, from the start to the last change; for
a running launch the model launcher gives where the read names none, and with the read
failed the harness and that model alone); the
`Cache` line, with cache's or launcher's fact (above); and `Resume`, the harness's own command for picking the session up again, with the folder to
run it in where the harness needs one (Pi's is `pi --session <id>`, run in the session's
folder; a Pi session filed outside the folder Pi looks in for an id, such as one found only
under `pi.root`, is given by its file, `pi --session <file>`), and `Copy`, which puts the command on the
clipboard. A folder under your home folder is written with `~`, here and in the Folder
menu; any other folder is written whole. A piece the record does not give is not drawn. Under them,
where launcher can resume the session, `Resume` opens Home's box on it (`/m/ui/box/resume/<session
id>`); the harness's command line above stays, its label then `Resume command`, so the two read
apart. Then `Open` goes to the session's page and `Copy id` copies its id. The
row asks launcher for its past-sessions entry of the session (`/api/sessions?session=<id>`) when it
is opened, and again when the sessions launcher runs change. Launcher can resume only a session it
launched, and not while it runs: a session started by hand, a live one, every session without
launcher, and every session on the phone, where Home seats no box, draw no `Resume` link, and
nothing stands in its place. An opened row is read again after
a newer list only when that list shows the session changed.

**The list's address.** The list keeps its state in the query of its own address,
`/m/sessions/`: `folder` (an absolute path) or, with the `projects` extra, `project` (a
project's key) in its place, `harness`, `when` (`today`, `7d`, `30d`, or a
range of days such as `2026-11-01..2026-11-05`, either end left open), `find` (the text as
it was sent), `more` (how many times each group's `Show` read more, such as
`recent:1,2026-11-09:2`; `archived:1` is the older sessions' group opened, and each count
past 1 one more `Show` of it, or in a find, where it stands open, each `Show`) and `program`
(each day whose program line is open, and how far it was paged; `archived:N` for the older
sessions' program line). A key is written only when it differs from its default, so the plain list is
`/m/sessions/` with no `?`. Each change rewrites the address in place and adds no history
entry, so one Back leaves the list. Back from a transcript, a reload and a link opened
elsewhere bring the list back with its filters, find and depth: the list reads each group
again to the depth the address names, one read at a time and at most 40 reads, then writes
the depth it reached. Back and a reload also bring back the rows that were open and the
scroll, which the browser's history entry keeps; a link carries neither. The scroll lands
once those rows and, with launcher installed, the running group are drawn. A transcript
opened from the list carries the list's query in its own address, on through its subagents
and its parent, and its `Sessions` link goes back to the list with it.

An address is a request. A value the list's own controls could have set is taken. Anything
else (a harness the list does not know, a folder that is not absolute, a `folder` with
projects installed, a `project` without it or longer than 256 characters, a `when`,
`more` or `program` value of another form, a count of 0, a group or a key given twice, a key the list
does not use) is dropped before the list is read, and one dim line above the list names
it: `This address held harness=foo, which the list does not take; the list is shown
without it.` A value that matches nothing narrows the list to nothing, as the filter would.
A depth the list cannot reach is read as far as the list goes. Once the list has read to
the address's depth, the address is rewritten to say exactly what the list shows.

Under the list a dim line names each harness whose sessions could not be read, with the
reason, and says how many Codex sessions are left out because their files are compressed.
On a machine with no session the page says so in place of the list.

**One session.** A session's address is `<harness>/<session id>`, or
`<harness>/<session id>/<agent id>` for a Claude Code, Muse Code or Copilot subagent, which opens its
parent session's page with the subagent in the reading pane. An OpenCode or Grok Build child
session and a Codex subagent thread each open at their own id; on its page the head names its
parent session as a link to the parent's page, and the header's `Parent session` is a link
there too. A session the list holds opens its own page, one thread of what happened in it and
around it.

**Live chat and requests.** With turns installed, `Waiting on you` stands above the list
and each session page. At the desk it shows open permission requests and questions,
including ones Claude Code asks in its own window. Those show the whole request and
`Answer it in its window`, with the place launcher gives when it knows where it runs.
The request's id in turns' live session list selects its full record from `/api/asks`.
With an older turns, the page reads the count and `/api/interactions`. The phone
continues to use `/api/interactions` for requests it can show.
Where the request matches a live row, the id links to that session. A child interaction
with no row keeps its id as plain text. Permission requests that Moxi can answer
show every option the agent supplied, including an `always` option. Questions use the
agent's flat object schema for string, number, boolean and enum fields, with Answer,
Decline and Cancel request.
A chat item or request a subagent sent says whose it is: its label, a request's heading
and each `Waiting on you` row beside the session's link carry ` · ` and the subagent's
title from the session's list of agents, or its id where the list has no title for it.
On the phone the title arrives redacted, as in the list of agents, so the id shows.

A main session's page puts turns' live chat before sessions' stored transcript. Chat
items stay in creation order when a later update changes a tool call or interaction.
When turns can't read the chat and none is shown yet, the section says "Moxi can't read
this chat right now." under "No live chat yet."; a later read that brings the chat clears
it.
The composer has Send. While a turn is open, it also has Next turn, Interrupt and Cancel;
Send steers when the session offers `steer`, Next turn queues the message, and Interrupt
cancels before it queues. A session that offers `turn-end` also has Release for its
current turn. Cancel comes first. The note under them says that Release ends Moxi's wait
but does not stop the agent's work. Mode, model and thought pickers show the options the
agent supplied and set them through turns.

The page draws only the acts the live row's capabilities offer. Without turns it draws
no waiting list or live chat. On the phone, the Sessions page shows only `Waiting on
you` and, at a session's address, that session's live chat; the session list and the
stored transcript are not shown there, and no sessions read reaches the phone (its one
gateway read, `/api/phone`, returns only the shape version). turns' gateway supplies
the chat and open requests. With no request open, the page that names no session says
`No agent is waiting on you.` once turns' read has answered so, and `Can't read what is
waiting on you right now.` when that read fails; before an answer, and at a session's
address, it says neither, and the desk shows no such line. The page's announcement says it
is a page for the phone with `phone_needs`, the other modules its phone screen is made of:
`["turns"]`, whose reads and acts are all that screen holds. Where the gateway has confirmed acts mounted, answers go
through its confirmed answer route and the page then reads the answer's status back.
Otherwise the page says that requests can be shown but answered only at the desk, and
it shows no answer controls. The gateway has already taken out what holds a tool's input or
output, by turns' marks: the input, a call's title, paths and content, and a permission's
option names. So on the phone a permission request and a tool row show the kind of call
(`Run a command`), and the request says that what it would run is hidden there and can be
read at the desk. A tool row has its status too and, unless the call has yet to run, says
that any output is hidden there and can be read at the desk; the page draws none there even
from a turns that still sends it. A request's buttons read `Allow once`, `Reject once` or `Reject always`, by the
option's kind. An option that allows for good is not offered there, since what it would
allow is hidden, nor is one of another kind or options that would read the same, and the
page says that some answers can be chosen only at the desk. A question keeps its title and its form, and is answered there.

With launcher installed, the page lists the sessions launcher runs now beside it, in the
running group's order: at 900 px and wider as a `Running` column at the left, narrower as
a `Session` picker above the head. Each names the launch and where it runs (`builder-1
slot 2 · atlas`) and opens that session's page; under it what turns says is busy
(`working · 1 subagent busy`, or `idle since 14:31`, at the desk), the mail held for the
name comms' live binding gives it (`1 held`), its open questions from rounds, which never
block it (`1 question · not blocking`, read for that name since the session took it), and
launcher's own `state` component. The session shown is marked; one no launch runs stays
picked under its own name. A session started by hand has no row there; the list holds it.
At the column's foot, with turns installed, turns' `Live sessions` links turns' page. With
nothing running, a failed read of the launches, or without launcher, none of this is drawn.
At the desk, the column and picker put sessions with an open request first, in the
same order as Running on the list. Each waiting session's row shows the diamond, request
text and time in the column and the open picker.

The first line has `Sessions`, which goes back to the list (as it was left, when the
session was opened from it), the session's name, where it runs and `Refresh`. Where
launcher can resume the session, `Resume` before `Refresh` opens Home's box on it. The
page asks launcher when it opens and at each `Refresh`; without launcher, for a session
launcher never launched or still runs, and on the phone, the link is absent and nothing
stands in its place. The name is
the one comms bound to the session's id, while bound or since (comms' `/api/name-of`; the
newest, where it held names in more than one span of time); without comms, or for a
session comms never bound or no longer keeps, it is the list's name for it (a name typed
for it, else its folder and when it started), and nothing that hangs on a comms name is
drawn. Where it runs is a running launch's where (`slot 2 · atlas`), else the key of the
project that holds the session's folder, else the folder's last part, as the list names
it. For a session a running launch holds, launcher's own `state` component stands
beside the name. Under that line, one fact a line, each only where its module is
installed and its read worked:

- `Session`: the harness, the model, the effort a running launch runs at, when it started
  and how many prompts a person typed in it (`7 prompts`, sessions' count; left out where
  the harness marks no message as typed), then usage's cost and context (`$4.13 · context
  61,200 of 200,000 tokens`).
- `Now`: turns' words for the session (`working on turn 2 since 14:29`, `idle since 14:31
  · turn 2`), then its open questions from rounds, which never block it (`1 question open,
  not blocking`). Turns is read at the desk only.
- `Round`: while the session holds its name, the step of each round the name leads or
  builds in, from rounds (`atlas/tooltips B1 · build, waiting`).
- `Cache`: a running launch's cache fact (launcher), else cache's clock for the session.
- `Mail from`: who mailed the name since the newest span began, most first, with a count
  each (comms' `/api/senders`); what the name sent; and, while the session holds the name,
  the mail waiting for it (`1 held`, comms' roster). A name opens its latest message in the
  thread, showing mail as one line first if it was hidden and reading earlier turns until
  the message is among them. A name whose count rises is tinted for a moment.

Then `Details`, which shows and hides the rest of the header (the harness's name, the
session's id, its title, directory, last activity, version, parent session, entrypoint and
the file it was read from), `Copy id`, and, for a session no launch runs now, `Resume`
with the harness's command, the folder to run it in and `Copy`. While the `Cache` line's
fact says the session is cold, `Resume` ends in what resuming it costs (`cold, about $3.25
to resume`), usage's own figure for writing its context to the cache again
(`context.resume` on usage's `/api/session`), with the cache-write price it used as its
hover. It is left out while the cache is warm, where nothing says it is cold, where usage
sends no figure or could not price it, and without usage or cache.

The Activity line follows: a chip for each kind the page reads (`Agent mail` and `For you`
with comms, `Rounds` with rounds, and always `Hooks` and `Background`), each with its mark,
its name in its kind's colour (ui's kind colours), how many of its items the thread holds
and its level where it isn't shown, each opening the `Levels` row at its kind; then
`Levels`, which opens and closes that row, and `Just the chat`, which hides every kind, and
reads `Show everything` once they all are. Each kind is drawn at a level: hidden, as one
line, or as a card bordered all round in its kind's colour, which opens to its detail. The
`Levels` row, open at first above 720 px wide and closed at 720 px and under, has a line
per kind the page reads: its mark, name and count, a `Hidden` / `Minimal` / `Shown` switch
(ui's segmented switch), `Show only`, which keeps that kind at its level (shown, where it
was hidden) and hides the rest, and `Hide only`, which hides it and shows the kinds that
were hidden. Your messages, the agent's replies and questions show at every level. The
levels start with agent mail, hooks and background as one line and For you and rounds as
cards; they are one set for every session, kept in the browser's storage.

The thread covers the turns read so far, the last five at first, with `Earlier turns`
reading the ones before; every kind is drawn only inside the time those turns cover. Your
messages show as `You` and the agent's replies under the session's name, at every level;
the tool calls, results and other records between two messages fold into one line, `3
tool calls`, which opens to them. Compactions, aborted turns and rollbacks stay as rules.
Around them, by time:

- Hooks (sessions): what a hook added to the agent (`PostToolUse:Bash added 1.2 KB`) or
  refused it, a message the harness says a hook wrote, and, once the turns reach the
  start, `Before turn 1, hooks gave the agent 3 injections · 8.2 KB`; each opens to its
  exact text and size in bytes. OpenCode's own record marks no refusal, so where turns is
  installed and offers its page, an OpenCode session's page (a child session's too, by its
  own id) reads the refusals turns' plugin kept for it from turns' `/api/hooks`, since the
  oldest turn read: at the open, when turns' topic shows a turn start or end, every 30 s
  while the tab is shown, and again on `Earlier turns`. Each is a Hooks item after its
  call, or by its time where the call isn't read: `tool.execute.before refused bash`,
  opening to the reason turns kept, cut at 8,000 characters where it was longer (`cut at
  8,000 characters of 12.4 KB`). The Hooks chip counts them with the rest. Without turns,
  through the phone gateway, or where turns' read fails, none is drawn and nothing says
  so.
- Agent mail and For you (comms): each message by or to the name, inside the span it was
  bound to this session. A message from the name to you is For you. Any separate quotes
  and question appear with the message text, as in Comms. Your own messages to the name
  show at every level, with how each was delivered.
- Rounds (rounds): one card for each event of a round the name leads or builds in, the
  newest per round open with rounds' own `round` block; and each open question asked in the
  span, rounds' `answers` block, at every level.
- Background (sessions): each subagent's start and, where the harness records it, its
  end, opening its transcript. And each background shell of a Claude Code or Codex session
  or its subagents, from `/api/shells`: its start, `Shell started · Run tests` (its
  description, else its command's first line), and its end where one is recorded, `Shell
  finished · exit 0 · ran 3m 12s`, `Shell failed · exit 1`, `Shell stopped` or `Shell
  ended`. At minimal a shell is one line, `Shell · Run tests · exit 0`, on its end where it
  has one, else on its start. A card shows the command and opens the shell in the pane.

While a turn is open (turns), the thread ends with `builder-1@atlas is working…`. A new
item is tinted for a moment, except under reduced motion.

At the desk, the dock follows the thread and stays at the foot of the screen: `Answer its
questions` with rounds' `answers` block for the name's open questions in each span (folded
at first at 720 px and narrower), the agents turns says are busy and the shells that are
running, and, only while the name is still bound to this session, comms' `send` block
written to it. Each piece is drawn only where its module offers it.

A shell with no end recorded is not taken to be running: it may have died with its
session. It reads running only while turns lists the session, and on Codex only while
turns' agent list for the session was read whole and names the shell. Otherwise its start
stands alone. Without turns (today every Windows and macOS system) no shell reads running.

The page has a reading pane, ui's, 540 px wide at the right at the desk, with the thread
beside it, and the whole screen at 720 px and under, with a back link named for the session.
A Claude Code, Muse Code or Copilot subagent opens there: from its chip in the dock, from `Open its
transcript` on its Background card and from the subagents under the thread. Opening it writes
the subagent's address, so a reload or a link opens it again; closing it, with `Close`, the
back link or Escape, writes the session's address back. The Back button of the browser
doesn't close it, since opening replaces the address. A Codex, OpenCode or Grok Build subagent
opens its own page from its card and the subagents list; from the dock it opens in the pane
with `Open its page`. While the pane is open the `Running` column gives way to the `Session`
picker.

A background shell opens in the pane too, from its chip in the dock or `Show its output`
on its card: the command whole as sessions keeps it, its description, folder, start and
end, exit and state, and the last of its output in a fixed-width block, with the
terminal's escapes and control characters (but line breaks and tabs) taken out and each
line shown as it reads after its last carriage return; `last 4 KB` beside it when that is
not the whole output. For a running Codex shell, turns' live tail (`/m/turns/api/shells`)
stands in for sessions' when it was written later. While the pane is open on a running
shell and the tab is shown, the shell's reads are made every 2 seconds. The pane stops
nothing.

At the desk, with launcher, comms and rounds installed and rounds offering its `answers`
block, `Questions 3` at the right of the first line counts the questions open in every
running session and opens the one answer place in the pane: rounds' `answers` block for
each running session that holds an open question, under its launch's name and where it
runs, in the running group's order, each other session with `Open its thread`. Picks and
typed answers are rounds' tray, shared with every `answers` block on the page and the
Rounds page. A question that arrives in another running session raises ui's toast,
`kestrel asks a question, Q2`, whose `Show` opens the same pane; the page's first read
raises none, and neither does a session whose last read failed.

Everything is read when the page opens, on `Refresh`, when its tab is shown again and
every 30 seconds while it is shown. Between those, launcher's and cache's topics bring
their facts; a turn starting or ending on turns' topic reads the turns, the header, and
comms' mail and senders again, and the shells, as does a change to the shells turns lists
for the session; a change on comms' roster to the name's row reads the names again, and to
the mail waiting for it, the mail and senders; and rounds' topic reads rounds again. A module not installed is not read, and its pieces are not drawn, with no gap; a read
that fails leaves out only its own pieces.

Where the turns reach a Claude Code session's start, the line there reads `Started today
07:40 in harbor-infra, by hand` when both of these say a person started it: its head names
an entrypoint that isn't a program's (`by_program` false), and launcher, asked once when the
page opens, refuses the session as never launched. Anywhere else (a Codex or OpenCode
session, whose record doesn't say who started it, a Claude Code session whose head wasn't
read or names a program, one a launch holds, or no launcher) the line is the plain `This is
the start of the session.`

A subagent, and a session another one started, is not in the list: in the pane, or on its
own page, it keeps a heading that names it by its id or title, with the header's facts in the open, and its records drawn one
a line. Each message shows as text, cut at 2,000 characters with a way to show the rest;
each tool call as one line naming the tool and what it was called on; each tool result as
its size and whether it failed; compactions, aborted turns and rollbacks as labelled rules;
and each request's model and token counts. A result that failed starts with `Failed`, and
the message Claude Code writes for a request that failed starts with `Error`, each in
heavier text: the page marks what went wrong with a word, not a colour. Every session's
page lists its subagents under the thread, and opening one shows its turns. While the
turns are read the page says so. A session that can't be found or read shows why, and only
that: the list's line for a harness whose sessions were not all read is not repeated over a
session.

The page server runs in the shell's environment, so the roots it reads are the ones that
environment and sessions' settings name, which can differ from your terminal's.

Other modules' pages can place the one-session view with the shell's `place()`, as the
`window` block, with the attributes `harness` (any harness sessions reads), `session`
and, for a subagent, `agent`. A Claude Code, Muse Code or Copilot CLI subagent opens
under its session; for every other harness a subagent is a session of its own, so the
block opens the `agent` id as the session. `archived="true"` looks in archive folders too
when no live folder has the session, for each read the block makes. It links to the page
at the usual address of the session or subagent it shows, with no query, also when the
answer came from an archive folder. A subagent chosen in the block opens in the block,
with Back to return.

With `at`, a moment in epoch seconds, and optionally `kind` (`user`, `assistant`, `tool`
or `result`), the block shows the records around the moment instead of the last turns,
counted as records: 30 on either side at first. The record nearest the moment, the first
of `kind` among several as near, has a border and a tint and reads `The moment you opened`
to a screen reader, and the block scrolls to it once; a later page or a refresh leaves
the reader where they are. `Show earlier` and `Show later` each read 60 more records on
their side, up to 480; a side with more past that says `Open in Sessions for the rest`. A
session none of whose records has a time shows its last turns. Without `at` the block
reads and pages as it always has.

The block tells the page that placed it whether the transcript can be shown: after each
read that changes it, it sends `moxi-window-state`, which bubbles out of the block, with
`{state, line}`. `state` is `shown` (line null), `missing` (every folder asked answered
and none has the session: `This session's transcript isn't in any folder Sessions
reads.`), `offline` (an archive folder that has the session, or may have it, isn't
answering, or the lookup is slow, in sessions' words) or `unreadable` (anything else,
a live folder that couldn't be read among them, with sessions' reason); the block draws
the same line.

`/api/window` answers both. With `at=` (and `kind=`, `earlier=` and `later=`, each up to
480) it reads forward from the session's start and returns the records around the
moment, with `here`, the place of the nearest record in `records`, and `has_earlier` and
`has_later`; it leaves out `turns`, `before` and `ended`. It reads on until 481 records
past the nearest so far, so the same record is `here` for every `earlier` and `later`.
`at` with `turns` or `before` is refused, and so are `kind`, `earlier` and `later` without
`at`. With `with_state=1` a transcript that can't be shown is a 200 with `state` and
`line` and no records, and one that can carries `state` `shown`; without it each of those
is the 422 it always was.

**On the Projects page.** With the `projects` extra too, and projects' page in the shell,
sessions places a `project-facts` component on the Projects page. A project's row gets
when it was last active (the newest change of any of its sessions) and `N active
recently`, its sessions that changed within `list.recent_s`. sessions reads every session,
and draws none of these facts when one can't be read, so `not used yet` means the project
has no session. An opened project gets a `Sessions` row, `N sessions this week` with a
link to the list narrowed to that project (`/m/sessions/?project=<key>`), left out when none changed in the last 7 days; and Remove lists `its N
sessions and their transcripts` among what stays. Under the projects, `Not a project`
lists up to 20 folders no project holds where a session changed in the last 7 days, each
with `N sessions this week`, and says how many more there are. A session a program started
counts toward a project's last activity and its Remove line, never toward `active
recently` or the week. The component reads the page server when it is placed and every 60
seconds while the tab is visible. It reports nothing, so the page draws none of these
facts, when projects is not installed or is too old, when projects' store can't be read,
when a session can't be read (a harness's sessions folder exists and can't be listed, a
folder or a file under it that may hold a session can't be listed, or a session's first
lines can't be read: it would be missing from the counts), and when the read fails. A
session's subagents folder that can't be listed holds no session of its own, so it changes
no count and the facts still show.

Its read is `/api/projects`. It reads every session's first lines, once for as long as the
page server runs, as `/api/folders` does, then asks projects' read API (`for_paths`) once
which project holds each folder the sessions ran in; sessions never decides that itself.
It answers `projects` (`{key, at, all, week, recent}` each: the newest change, how many
sessions, and the sessions changed in the last 7 days and within `list.recent_s`, each
named `<harness>/<session id>`), `folders` (`{folder, at, week}`) and `more`, beside
`now`, `today`, `home`, `recently_s`, `state` and `detail`. `state` is `up`, `off`
without projects or with one older than its read API's interface 2, or `error`; `detail`
is then a fixed sentence that names no file, and an `error`'s reason goes to the page
server's log.

**On Home.** sessions' `session-facts` component (`home_as: "facts"`, `about: "session"`,
`order` 30) gives Home the name typed in the harness for each of the newest sessions. It
draws nothing. It sends what ui's `docs/home.md` asks of a facts component, a
`moxi-home-facts` event: one fact for each named session, keyed by the session's claim,
`<harness>/<session id>`, with its `name`, newest change first:

```json
{"facts": [{"key": "claude/<session id>", "name": "release notes"}]}
```

Home hands these facts to the row components that draw sessions, such as launcher's
running sessions, which show the name over their own. A name that isn't one line is left
out. Its read is `/api/names`, when it is placed and every 60 seconds while the tab is
visible. A read that fails or is refused reports null, and the rows draw their own names.
On the phone it reads nothing and reports nothing, since sessions' routes are not the
gateway's.

`/api/names` answers `now` and `names`: `{claim, name}` for each of the 100 Claude Code
sessions in their own sessions folder (not an archive, an upload or Cowork's) that changed
most recently and has a name, newest first. The name is the one a list's row carries, read
by the same code: the newest name typed for the session (`/rename`, or a name given at
launch), never a title Claude Code made up. Codex and OpenCode sessions carry no name
sessions reads, so none of theirs is read. Of each session it reads the first lines and
the last turn, and keeps the name while the file is unchanged. A session that can't be read
has no name; nothing is refused.

The list is four reads of the page server: `/api/list` (the counts and the groups, with
the first 30 recent rows and the first 8 of each day), `/api/more` (the next 30 rows of a
group, or the next older days), `/api/session` (one session opened) and `/api/folders`.
`/api/list` and `/api/session` also carry `home`, the home folder of the account the page
server runs as, which is what the page writes as `~`, and `today`, the server's local date.
The header over one session asks `/api/session` for that one session beside its turns,
which does not search every session's first lines as a `find` does. On a page server's
first open the name comes a fraction of a second after the turns, while the server lists
the sessions it can show.
They take the list's filters as query keys and read the setting `list.recent_s` at each
request. With launcher installed the page also reads launcher's routes and its push
topics: `/api/running` (the launches running now) with each read of the list; the topic
`running` at the desk, which brings each new value as launcher has it;
`/api/sessions?limit=200&with_session=true` when the list first arrives, to learn which
shown sessions a launch holds, with an older page only while one is still unmatched;
the topics `launches` and `sessions`, which read that list again a second after a change;
`/api/state?session=<id>` once when a Claude Code session's page opens; and
`/api/sessions?session=<id>` for an opened row and when a session's page opens or is
refreshed, to learn whether launcher can resume it. With turns installed, at the desk, it reads turns' `/api/sessions` with each read of
the list and follows turns' topic `sessions`. Of a message they send at most 64 KiB, saying when it was cut; of the newest
thing said on a row and of a subagent's last message, 300 bytes. The server keeps what
the list read in memory for as long as it runs, and keeps no more of a message than it
sends.

`/api/list`, `/api/more` and `/api/folders` also take `typed=1`, which asks for the
prompts a person typed as well: with `find`, the list gains a second group, `typed`, after
`found`, of the sessions in which you typed the words looked for (and only there), each
row carries `typed`, the time and about 160 characters of its newest matching prompt
around the first word, and the folders count those sessions in. `/api/list` then also
says `finds_typed`, whether prompts can be searched now, and all three say `typed_late`
when the search didn't answer within half a second and no earlier answer for the same
words was kept. memory answers it when it is installed, through its entry point
`moxi.sessions.typed`; without memory, or while its index can't answer, nothing is found
by a prompt and the rest of the list is unchanged. Without `typed=1` the three carry none
of these keys and nothing is asked. The page sends `typed=1` on these reads and retries
without it if the server refuses that query key. After a late list or page of rows,
the page draws the answer and reads the list once more after a second.

**Facts for the session's page.** The routes carry more than today's page draws:

- Each `/api/window` row carries `writer`, who the harness says wrote it (`person`,
  `model`, `peer`, `hook`, `task` and the rest under Interfaces), null for a record that
  is neither a message nor a tool call. Hook records come as rows of kind `hook` with
  their `event`, `label`, `outcome` (`added` or `refused`) and `text`.
- `/api/session` carries `prompts`, how many messages of the session a person wrote,
  and `start_hooks`, the opening hook records in Codex's first turn through its
  first model response,
  each with its time, event, label, outcome and text (cut at 64 KiB). `prompts` is null
  where the row's prompt is not read (Codex, OpenCode, a session a program started);
  `start_hooks` is null for OpenCode, whose record marks no hook result. Both are kept
  with how far the session record was read, so an unchanged one is not read again and a
  grown one is read on from there.
- Each `/api/subagents` entry carries `started`, `last_at` and `ended` (`{at, status}`
  or null). A Claude Code subagent ends where the parent's newest task notification for
  it says so, one naming its call or its agent id as the task id (a later notification
  can name the task alone), whether the parent's transcript holds it as a message, as an
  attachment or as a queued command; null while that notification says the agent still
  has background work running, or its status is `running`. A stop of the subagent
  (`TaskStop`) ends it too, with the status `killed`. A message that resumes a stopped
  subagent makes it null again until its next notification or stop. With none, it ends
  where the call's result comes back; a background launch's reply is not an end. Where
  all this leaves a subagent running and no resume came last, its sidecar's `finished`
  ends it, at its `last_at` and with a null status. A Codex child ends at the parent's
  `completed` or `interrupted` spawn item. OpenCode records no end.
- `/api/list`, `/api/more` and `/api/folders` take `project`, a project's key, and keep
  the sessions in that project, as projects' `for_paths` places their folders. Without
  projects the filter is refused.
- Each row of `/api/list`, `/api/more` and `/api/session` carries `project`, the key of
  the project that holds its folder, from one `for_paths` call per answer: null where the
  folder was not read or no project holds it, and on every row without projects or when
  projects can't answer. `/api/folders` also answers `projects` (`{key, count, changed}`
  for each project that holds one of its folders, newest change first) and
  `projects_detail`, projects' own sentence when `projects` is null. Neither refuses the
  read.

Sessions' own page server only reads harness records. The live chat, option and interaction
controls call turns' page server, which owns those acts. A session's page also holds
comms' message box and rounds' answers; those blocks send through their own modules.
It sends no stored tool call's input and no stored tool's
output, and sends at most 64 KiB of any one message, saying when it cut one. It reads a session when it is shown and
when you ask it to, and the list as said above; the page server runs nothing in the
background. Without the extra, nothing of
sessions changes.

**Left out.** The page shows what sessions reads from the harnesses' own records, and
other modules' facts only where those modules are installed. A piece whose fact is not
read is not drawn: no empty place, no zero and no greyed control stands in for it. What is left out, and what each needs:

- A second line on Codex rows: sessions would need to read the rollout's `user.text` item
  kind as the mark of a typed message (see "Listing sessions"). A second line on OpenCode
  rows: OpenCode's record has no such mark to read.
- The template a running session was started from: it needs more of launcher's read of
  what it launched than `/api/running` gives.
- Cost, the number of prompts and the context's size on a row of the list (a session's
  page has them): they need usage's figures read for every row, and the count of prompts
  on `/api/list`'s rows.
- A time zone and a clock of your choice for the page's times: it needs a setting in the
  core. Times are written as the shell writes them.

## In the Claude apps

With its `connector` extra, sessions serves two read-only tools to the Claude apps
through the connector, Moxi's public MCP host:

```sh
moxi install sessions --with connector
```

That installs `moxi-sessions[connector]`, which brings the host and, through sessions'
own `secrets` extra, secrets, whose redaction every tool needs. While secrets is missing,
or one of its chat sets can't run, every tool refuses `redaction-off` and the
`sessions redaction` row of `moxi doctor connector` says why.

**`list_sessions`** lists recent sessions, newest change first. Inputs: `harness`
(`antigravity`, `chat`, `claude`, `codex`, `copilot`, `grok`, `muse`, `opencode` or `pi`), `since` (an age
such as `7d` or `12h`, a time as the tools show one, such as `2026-11-06 2:03 PM`, or an
ISO 8601 time) and `limit` (1 to 30, default 10). Each row gives `session`, `harness`, `kind`
(`main`, or `program` for one a program started), `started` and `changed` as ISO 8601 with the time settings' zone's offset,
`changed_shown` in the time settings' zone and clock, `name`
and `folder`. `folder` is the last part of the session's folder only, never its full
path. Roots that couldn't be listed are named in `unlisted`, by their last part too.

**`read_session`** reads part of one session's transcript. Inputs: `session` (required),
`harness` (needed only when more than one harness holds the id), `agent` (a subagent's
id at any depth, as `search_memory` gives it, to read that subagent's own transcript; a
Codex or OpenCode subagent's subagent is found down the session's tree), `around` (a
time as the tools show one, an ISO 8601 time or epoch seconds; left out, the last turns), `turns` (1 to 10, default 3)
and `thoughts` (default false).
It finds a session as `moxi sessions read` does, archive folders included, and reads the
records, since only a record says who wrote a message (`writer`, under Interfaces):

- A message's text shows when its writer is the person at the prompt, the model writing
  its own turn, or another agent's session (`peer` or `coordinator` mail, named on the
  row). A message whose writer sessions doesn't know shows when its text doesn't open
  with `<` and a letter. In each case a text that opens with an output wrapper
  (`OUTPUT_WRAPPERS`) shows as one line instead. The text goes through the chat
  redaction whole, then is cut at 4,000 characters, the cut said.
- Every other message is one line of its kind and its size in characters: `unknown
  writer`, `channel`, `hook`, `task`, `harness`, `summary` (a compaction summary) or
  `command output`.
- The model's thoughts show only with `thoughts`.
- A tool call is its one-line summary, redacted before its cut. A call whose input names
  a secret path shows as its tool and that path only: `cat ~/.env` shows `Bash(.env)`.
- A tool result is its size and whether it failed. No tool output shows.
- A Pi bash execution (a command run with Pi's `!`, with its output) is one line of kind
  `command output` and its size: neither the command nor its output shows.
- A file's body that `pi @file` puts in the person's message is one line of kind `file`
  and its size for each file, and a skill's body that `/skill:` puts there is one line
  of kind `skill` and its size. Only what the person typed after them shows, as their
  text.

The header gives `session`, `harness`, `kind`, `title` and `folder` (its last part), and
`earlier` and `later` say whether turns were left out on either side. A whole answer,
its text and its structured rows together, holds at most 40,000 characters: the oldest
turns go first, on either side of `around`, and the turn around `around` (or the last
turn) always stays; once it is the only turn left, its rows farthest from that point go
first. Each row names its turn, so a turn left out after `around`'s shows as a gap. Refusals: `bad-session`, `unknown-session` (naming an
archive folder that didn't answer, by its last part), `ambiguous`, `unknown-agent`,
`unreadable`, `bad-around`, `redaction-off`, `busy` and `timeout`.

**Local paths.** No full local path leaves through `read_session`. In every string it
shows (message text, tool-call lines, the title, the folder, refusal texts), each path
under a root is cut to its last segment, so `Read(/home/you/notes/x.md)` shows as
`Read(x.md)`, and each loopback origin (`localhost`, `127.0.0.1`, `[::1]` and the like,
with any scheme, port and path) shows as `local`. The roots are your home folder, `~/`,
`$HOME/`, `/home/`, `/tmp/`, `/root/`, `/etc/`, `/var/`, `/usr/`, `/opt/`, `/mnt/`,
`/media/`, `/run/` and `/srv/`, in any case; a path runs to the first space, quote,
backtick or one of `<>|,;(){}[]`, and takes a redaction placeholder in it whole, so
`/home/you/[REDACTED:github-pat]/x.md` shows as `x.md`. A bare root shows its own name
(`/home/` shows `home`, `~/` shows `~`). The cut runs inside `chat_redact`, between its
two passes, and so do the folder's cut and the squeeze that puts a tool call's argument on
one line (before the path cut). Only a cut to length comes after, so the last redaction
sees exactly the text sent. A path outside the roots in a message stays whole;
the `folder` is always its last part. A refusal or `unlisted` reason that names a path
sessions holds (a root, an archive folder, the session's file and its folder) cuts that
path to its last part wherever it occurs, under any root or none, and a path under the
same top folder (`/data/` for `/data/sessions`) too.

**Redaction.** Every string an answer holds goes through secrets' `chat_redact`, which
redacts with its chat sets (`credentials`, `broad` and `personal-data`) in strict mode:
message text, tool-call lines, names, titles, folders, and refusal texts that name a
folder. Session ids, harness names, kinds, times, counts and flags come from a fixed
vocabulary or format and go as they are. `moxi sessions read` keeps its own redaction and
shows more than these tools do.

**Limits.** At most two calls of sessions' tools run at once; a third waits up to 5
seconds and then refuses `busy`. A call still running at 20 seconds refuses `timeout`.

**Status.** `moxi connector status` and `moxi doctor connector` show a `redaction` row
(whether the chat sets load, and secrets' engine) and a `roots` row (each harness's root,
and any that can't be listed).

**The call log** records `rows` for `list_sessions`, and `harness`, `turns`, `rows`,
`cut` and `redactions` for `read_session`, each with `refusal`. It never holds a session
id or text read.

What a chat that reads these tools can do with what it read, and what redaction doesn't
catch, is in the connector's
[docs/security.md](https://github.com/CodeManEthan/moxi/blob/moxi-sessions-v0.2.15/packages/connector/docs/security.md).
Read it before you turn the tools on.

## Install

Linux, Python 3.12 or later, and [uv](https://docs.astral.sh/uv/).

```sh
uv tool install moxi
moxi install sessions
```

If you already have Moxi, skip the first line. Run a second time, `uv tool install moxi`
takes out every module you added.

The core's README, at
[CodeManEthan/moxi](https://github.com/CodeManEthan/moxi/tree/main/packages/moxi), covers
the `moxi` command and how `moxi install` works; the repository's README lists the other
modules.

## Dependencies

`moxi`, Moxi's core, and nothing else. The optional extra `ui` adds `moxi-ui`, the browser
UI shell, whose page-server base sessions' page server runs on. The optional extra
`secrets` adds `moxi-secrets`, which `moxi sessions read`, the tools in the Claude
apps and sessions' descriptions redact with. The optional
extra `turns` adds `moxi-turns`, which enforces the transcript-read guard. The optional
extra `projects` adds `moxi-projects`, whose read API (interface 2, `for_paths`) says which
project holds each folder, for the facts on the Projects page; a projects that doesn't
offer it reads as absent.
The optional extra `connector` adds `moxi-connector`, the public MCP host, and
python-stdnum for the chat redaction: it serves the tools of "In the Claude apps", and
needs the `secrets` extra beside it.

## Interfaces

`moxi_sessions.api` offers interfaces 2 to 23. Interface 3 is interface 2 plus
`retention()` and `Retention`; a module that calls them loads sessions with
`interface=3`. Interface 4 is interface 3 plus the list's reads: `sessions_list`,
`sessions_more`, `sessions_newest`, `session_dirs` and `session_opened`; a module
that calls them loads sessions with `interface=4`. Interface 5 is interface 4 plus
`session_facts`; a module that calls it loads sessions with `interface=5`. Interface 6
is interface 5 plus the archive folders: `corpus`, `find`'s `include_archives`,
`Found.unknown`, a listing's `is_archive`, `absent`, `empty` and `shadowed`,
`archive_dirs`, `archive_answers`, `ArchiveAnswer`, and `Retention`'s `archive_dirs`; a
module that calls them loads sessions with `interface=6`. Interface 7 is interface 6
plus who wrote a message and what it opens with: `writer`, `WRITERS`, `OPENING`,
`opening`, `OUTPUT_WRAPPERS`, `opens_with_output` and `opens_with_tag`, and the local-path
cut `cut_local`; a module that calls them loads sessions with `interface=7`. Interface 8 is
interface 7 plus ordered harness roots (`roots()`, `HarnessRoot`, `LIVE`, `COWORK`,
`CLOUD`, `UPLOADED`, `ARCHIVE`, `HELD_IN`), `cowork_dirs()`, `session_of(harness, root,
path)`, `held_in` on listings and rows, `find` and `sources` reading a root handed in
by its kind, Grok Build's `grok` mapper module and `testing.GrokSession`, and
`SkillLoad` and `SKILL_LOAD_VERSION`; a module that stores loads uses the version to
decide when it must read every source again. A module that calls them loads sessions
with `interface=8`. Interface 9 is interface 8 plus `turn_end(harness, *, opening,
since, root=None)` and `TurnEnd`, which say whether an Antigravity session's last turn
has ended from its own transcript; a turn counts as ended only when its last record
is a final answer, no background command it started is still to come back, and every
subagent its tracking files name (the listing above, read fresh with no cap, each
child under the same `brain` folder and read by this same rule) has ended its own
last turn no later than the parent's last record. `TurnEnd.links` gives the set of
parent-child tracking links read in an ended tree, so a caller can require two reads
to agree on it as well as the last record. A tracking entry that isn't a
link, a tracking folder that cannot be listed, a child whose record can't be read, a link that names a record already read
and a last record with no time on either side each hold the turn; a module that
calls it loads sessions with `interface=9`. Interface 10 is interface 9 plus the `unmapped` kind (`Unmapped`): an
Antigravity record interface 9 gave as `other` now comes as `unmapped`, so a caller whose
`kinds` names `other` no longer gets it, and one that names `unmapped` does; a module that
reads it loads sessions with `interface=10`. Interface 11 is interface 10 plus Muse
Code's full record mapping, `muse.CHECKED_VERSIONS` and `testing.MuseSession`; a module
that calls them loads sessions with `interface=11`. Interface 12 is interface 11 plus the
cut list, `make_cut_list`, `CutListMade`, `find_markers`, `MarkerHits` and `MarkerHit`
(see [The cut list](#the-cut-list)), and `named_under` (see [The roots a call
reaches](#the-roots-a-call-reaches)); a module that calls them loads sessions with
`interface=12`. `HELD_IN` has a sixth kind, `cut`, which a root has only while
`cut_list` is set (see [Reading through the list](#reading-through-the-list)).
Interface 13 is interface 12 with no new name: the number says Grok Build's and Muse
Code's readers are right, so a module that keeps what they give loads sessions with
`interface=13`. With it, a `records_since` on a file that ends on a held prompt is
`complete`, an assistant message's `writer` is `model`, `session_of` names a Muse
session's id, and a Muse header with no recorded `cwd` gives the workspace root.
Interface 14 is interface 13 plus `named_under`'s `exceptions` and `strict`,
`changed_env` and `find_loopback` (see [The roots a call
reaches](#the-roots-a-call-reaches)); a module that uses them loads sessions with
`interface=14`. Every call of interface 7 behaves as it did for the other harnesses.

Interface 15 is interface 14 with no new name: Antigravity's prompts, thoughts, answers,
tool calls and tool outputs come as `message`, `tool_call` and `tool_result` records,
where they came as `unmapped` or not at all, so a module that keeps what Antigravity's
sessions say loads sessions with `interface=15`. Antigravity's requests are what they
were. Every call of interface 7 behaves as it did for the other harnesses.

Interface 16 is interface 15 plus uploads:
`upload_files(paths, *, names=None, format=None)`, `uploads()`, `remove_upload(harness,
session, *, app=None)`, `formats()`, the format contract (`Member`, `Pick`,
`FileSession`, `OpenCodeSession`, `MemberSession`), the results (`UploadResult`,
`MemberResult`, `SessionResult`, `StoredSession`), and the entry-point groups
`moxi.sessions.formats` (`FORMATS_GROUP`) and `moxi.sessions.stored` (`STORED_GROUP`);
`roots()` also gives the upload store, kind `UPLOADED`, once made. A module that calls
them loads sessions with `interface=16`. Every call of interface 7 behaves as it did.

Interface 17 is interface 16 plus `check_cut_list` and `CutListCheck` (see [Reading
through the list](#reading-through-the-list)); a module that calls them loads sessions
with `interface=17`.

Interface 18 is interface 17 plus the cloud sessions' list: `cloud_add(session, *, source)`
records a cloud Claude Code session (raising `CloudRefused` for a form Moxi can't pull;
for the sources `startup` and `cloud-cli` it records nothing and returns None while
`cloud.enabled` is off),
`cloud_sessions()` gives every entry of the list (one whose copy was placed also holds
`folder` and `folder_looked_at`, and one a chat's `startup` named also holds `identity`,
see [Cloud sessions](#cloud-sessions)), and
`cloud_pull(session=None)` pulls one
session, or every due one, now, and raises `moxi_sessions.cloudstop.Stopped` while copying
is stopped; a module that calls them loads sessions with
`interface=18`. After a run whose pulls or looks wrote a copy, sessions calls each entry
point of `moxi.sessions.stored` once, as after an upload, with `claude` and the store ids
that changed, each once; memory's starts its walk.

Interface 19 is interface 18 plus two reads of a
Claude Code subagent's end as a hook gets it, and `Subagent.plugin_steered` (see the
listing of subagents above). `ended_tasks(text)` gives the task ids whose end the task
notifications a prompt opens with tell, in their order, each id once: a notification
with a status other than `running` and no note that its result is interim is an end,
the later of two about one id decides, and an id is a `<task-id>`, never a
`<tool-use-id>`. `ended_subagent(tool_response)` gives the agent id of an `Agent` call's
result that isn't a background start's acknowledgement (`async_launched`), else None.
Both read Claude Code's forms alone, in the one decoding the subagents' ends of a
transcript are read by, and never raise; whether a task id is a subagent's is found in
`subagents()`. Interface 19 also has `cut_list_holds` and `copy_cut_session` (see [A copy to
resume](#a-copy-to-resume)). A module that calls them loads sessions with
`interface=19`.

Interface 20 is interface 19 plus a prompt typed while the agent worked, read as the
person's message, and `Message.sent`, when a user message was sent (see [The
records](#the-records)). A module that reads either loads sessions with `interface=20`.

Interface 21 is interface 20 plus Grok Build's and Muse Code's helpers. `subagents()`
lists them: a Grok session's from its `subagents/<id>/meta.json` files, a Muse
session's from the `child_session_bound` lines of its file, each read from
`subagent/<child>/session.jsonl`. `sources()` gives each as a `subagent` with its
parent (`Listed.parent_id`), so the list shows it under its session. A Grok child stays
a main session when the session that ties it has no transcript of its own in the walk;
a parent that is only older than asked, or held by an earlier root, still makes it a
subagent. A Grok helper was a main session of its own before.
`ToolCall.context_tokens` is the size Grok writes on each tool call's line, its input
plus that call's output; it is never a request, so no
token count or cost moves. `last_context(source)` and `first_context(source)` give the
newest and the first size a source's own chain gives (`ContextSize`): a Grok tool
call's `context_tokens`, else a request's input count. Interface 21 also has GitHub
Copilot CLI as a harness (`copilot`): its sessions found, listed and read, a helper's
lines read as the helper's source (the session's file and its `agent_id`), its helpers
in `subagents()`, and `helpers=True` on `records` and `records_since`, which reads every
agent's lines of a Copilot file, each record naming its agent, and changes nothing for
another harness. A module that reads any of these loads sessions with `interface=21`.

Interface 22 is interface 21 plus one kept line for a session, `save_description` and
`descriptions` (see [A session's description](#a-sessions-description)). A module that
calls them loads sessions with `interface=22`.

Interface 23 is interface 22 plus `chat` in `HARNESSES`, the `ChatSession` format
type, `chat.valid_key` and the `app` argument to `remove_upload`. Load sessions with
`interface=23` to list and read chats or write a format that returns `ChatSession`.

`writer(record)` names who a message or tool call's harness says wrote it, from the
record's role, `injected`, `origin_kind` and flags, never its text: `person` (typed at
the prompt), `model` (the model's own turn or call), `peer` and `coordinator` (mail
another agent's session sent, named only by the line's own `origin` object), `unknown`
(a user message whose submitter the harness doesn't say), or the kind of a message
something else wrote: `channel`, `hook`, `task`, `harness` or `summary`. `OPENING` is the
characters every test of what a message opens with skips first (U+0000 to U+0020,
U+007F to U+00A0, U+1680, U+2000 to U+200A, U+2028, U+2029, U+202F, U+205F, U+3000 and
every Cf character), and `opening(text)` drops them from a text's front. Claude Code's
and Codex's wrapper tests skip exactly that set, so a wrapper after a zero-width space or
a no-break space still marks a message injected.

`cut_local(text, env=None)` makes each loopback origin in a text `local` and cuts each
local path under a root (the home folder `env` names, `~/`, `$HOME/` and the system roots
above) to its last segment; a redaction placeholder (`[REDACTED:<rule>]`) inside a path
counts as part of it. It changes text, so a caller that redacts runs it as
`chat_redact`'s `between`, never before or after the redaction.

## License

MIT. See [LICENSE](https://github.com/CodeManEthan/moxi/blob/moxi-sessions-v0.2.15/packages/sessions/LICENSE).
