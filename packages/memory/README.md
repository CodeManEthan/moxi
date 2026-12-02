# moxi-memory

Moxi's memory module lets an agent search its past sessions. It keeps a keyword index of
the transcripts Claude Code, Codex and OpenCode write, read where each harness keeps them,
and tells every session at its start that the search is there.

1. **It indexes what was written in each session.** The messages a person or an agent
   wrote and every tool call, with the end of each tool result in a second tier you search
   only when you ask. Every text is redacted with secrets' pattern sets before it is
   stored.
2. **It searches with stemming.** `moxi memory search "flaky render test"` finds `renders`
   and `tests` too, ranks the hits by BM25 and names the command that opens the session
   around each hit's time.
3. **It speaks at session start.** Through turns, each session gets one line saying the
   search exists, the agent's own recent sessions and the project's, and a one-line
   reminder at each prompt.
4. **It keeps up as sessions run.** An ended turn and an ending session each start a
   background read of that session's new lines, and a catch-up walk picks up what no
   trigger saw.
5. **It can recall for the agent.** In a session launched with the subconscious on, a
   second agent searches past sessions and notes for each prompt, or for a topic the
   agent names, and its points come back to the main agent as it finds them (below). A
   chat in the Claude apps can have one too, through the connector's `recall` tool.

It writes nothing to a transcript, and its index holds nothing the transcripts can't give
back: it can be deleted and built again from them.

```sh
moxi install memory
moxi memory search "why the widget renders twice"
moxi memory status
moxi doctor memory
```

## Commands

| Command | Does |
|---|---|
| `moxi memory search WORDS [--project P] [--since TIME] [--harness H] [--results] [--subagents] [--scratch] [--forks] [--limit N] [--json]` | search past sessions, best match first (below) |
| `moxi memory ingest [--all]` | ask for a catch-up walk in the background, or with `--all` a read of every transcript from its start, and return at once |
| `moxi memory reindex [--relabel]` | ask for a rebuild of the index in the background, and return at once (below) |
| `moxi memory status [--json]` | print the index's state (below) |
| `moxi memory export [--root DIR] [--to DIR] [--no-push]` | write one project's past sessions, redacted again, to its export folder, and commit and push it (below) |
| `moxi memory import DIR` | build the index from a project's export instead of from transcripts (below) |
| `moxi memory subconscious list [--session ID] [--json]` | print the subconscious's log of recalls (below) |
| `moxi memory subconscious recall TOPIC [--json]` | start a recall on TOPIC, from an agent's shell in an on-demand session (below) |
| `moxi memory subconscious discard RECALL_ID` | end a recall's line whose answer memory still holds to send (below) |

Exit codes: 0 a search that ran, with or without a hit, an ingest or rebuild asked for, a
status with an index, and an export or import done; 1 no index, or one that can't be read,
an export or import refused, an export whose commit or push failed, and an ingest or
reindex while the index came from an export; 2 bad arguments or a setting
memory can't use; 3 a `subconscious recall` or `subconscious discard` refused, with the
reason.

### Search

The words are cut into tokens the way the index cuts text: letters, digits and marks make
a token, and spaces, punctuation and symbols only separate tokens. Each token is searched
as written and stemmed (Porter's English rules: `running` finds `runs`). Phrase, prefix
and NEAR queries are not offered, and no character you type can break a search. A query
keeps at most 64 tokens of at most 100 characters each.

Search looks first for rows that hold every word. When fewer than the limit do, it fills
the list up to the limit with rows that hold any of the words, leaving out the ones
already shown. The rows with every word come first. Each group is ranked by BM25, and a
tie goes to the newer row. Where the rows with only some of the words begin, search prints
one line, N being the limit:

```text
fewer than N hits had every word; the rest have any word
```

When no row holds every word, the list is just the rows with any word, and there is no
line. A search for one word is a single search.

- `--project P`: only sessions whose project label is P (below).
- `--since TIME`: only rows at or after TIME: an age (`30m`, `12h`, `7d`, `2w`); a time
  as Moxi shows one, in either clock (`2026-11-06 7:12 PM`, `2026-11-06 19:12`, `Nov 4
  19:12`, `today 4:27 PM`), so a time search or `status` printed pastes back; a day
  (`2026-11-06`, `Nov 5`, `today`), from its start; ISO 8601 (`2026-11-06T14:03:22Z`); or
  epoch seconds. A time or day with no zone is read in the zone of Moxi's time setting
  (`time.zone`). A weekday with no date, such as `Wed 23:58`, is refused: give the date.
  A bare number of four digits or fewer, such as `2026`, is refused rather than read as a
  moment in 1970; give `2026-01-01` for a year.
- `--harness H`: only `claude`, `codex` or `opencode` sessions.
- `--results`: search the ends of tool results too.
- `--subagents`: search subagent sessions too, which are indexed only while
  `index.include_subagents` is on.
- `--scratch`: search sessions launched as scratch too (below).
- `--forks`: search sessions launched as forks of another session too (below).
- `--limit N`: how many hits, 10 by default.

Each hit is two lines: its number, harness, session id, time (to the minute, in the
zone and clock of Moxi's time settings, `time.zone` and `time.clock`), project label and what the row is (`user`, `assistant`, `tool`, or `result` for the end
of a tool result, with `failed` when the tool failed and `subagent <id>` on a subagent's
row; a delivered message shows who delivered it in place of `user`: `hook` for a plugin's,
comms mail among them, or `channel`, `peer`, `coordinator` or `task`), then the matching part of the text with each match marked `«...»`. Under the hits
is one command that opens the first hit's session around its time:

```text
moxi sessions read <session> --around 2026-11-06T14:03:22Z
```

For a Codex or OpenCode hit it adds `--harness codex` or `--harness opencode`. `moxi
sessions read` is the sessions module's command; memory has no command of its own that
shows a session.

With no hit, search prints `no match in N rows`, where N counts the rows its filters let
it look through, and exits 0. A search that ran adds one line for each state it can see
that leaves its answer incomplete:

```text
index still filling: 812 of 17012 sources read
rebuild running since 2026-11-06 14:03; sessions since then are not in these results
```

The first shows until the first full read of every harness root has finished (while no
root has been listed yet it says `N sources read, the rest not listed yet`). The second
shows while a rebuild runs: a search reads the index from before it. A third, `N
transcript folders not read yet: sessions there are not in these results`, shows while an
archive folder (below) has never been listed whole by a walk it answered. A folder a walk
has read before that doesn't answer now is not named on every search, since only what it
gained since is missing; `status` and the doctor name it.

With no index, or one that can't be read, search exits 1 and says so on stderr, names
`moxi memory status`, and either says a rebuild is running or names `moxi memory reindex`,
which "starts a detached rebuild; this search can't wait for it". A missing index is never
answered with an empty list. When the index reads but memory's state store (`state.db`,
which holds the session table) doesn't, search exits 1 the same way and names that file;
a rebuild doesn't repair it.

`--json` prints one object: `tokens`, `rows`, `hits` (each with `harness`, `session_id`,
`agent_id`, `time` in epoch seconds, `at` in UTC ISO 8601, `project`, `kind`, `writer`
(the row's writer, `person`, `model`, `hook` and so on, or null for a result's end),
`tier` (`1`, `2` or `"subagent"`), `failed`, `snippet`, `score`, `every_word` (whether the
row holds every word; false on a row added to fill the list) and `read_command`, the
command that opens its session), `widened` (true when rows with only some of the words
were added), `filling` (`{"sources_read", "listed"}` or null), `rebuild_started_at`
(the rebuild's start in epoch seconds, or null), `top_read_command` (the first hit's
`read_command`) and `notes` (the incomplete-answer lines). With no
index it prints `{"error": "missing" | "unreadable", "message": ...}` and exits 1.

### Ingest and reindex

Neither runs the work itself. Each starts the ingest child, `moxi-memory-ingest`, detached,
and exits 0, so an agent that runs one is never held by it. The child records what was
asked for before it tries memory's writer lock, so another ingest holding that lock
delays the work but never loses it: the ingest that holds it starts the work when it
ends. Two requests made while the lock is held run once, as the larger of the two: a
relabel covers a rebuild, a rebuild covers a full read, and a full read covers a walk.

The command can't see whether an ingest holds the lock, only whether a rebuild is
running, so it never says the work started. It prints `asked for ... in the background
(process N)`, then either that the work is queued behind the rebuild that started at a
given time and runs when it ends, or that it runs now or, if an ingest holds memory's
writer lock, as soon as that ingest ends; and `watch it with: moxi memory status`, which
shows a request still waiting.

`moxi memory reindex` builds a new index from every transcript in every folder that
answers. Before it asks it says that a rebuild drops a session only when its transcript is
gone from every folder of its harness and every one of those folders answered the
rebuild, and that those sessions stay searchable until the rebuild ends. It names each
folder that didn't answer the last run, and why, whose harness's sessions will be kept if
it still doesn't answer; each folder walked before that sessions' config no longer
names, whose sessions will leave unless another folder holds them (a misspelt archive key
shows here); and each folder the last rebuild didn't read, with the advice to run
`reindex` again once it answers. Searches keep reading the old index while it runs. When
it ends it switches to the new index, removes the dropped sessions from the session table,
records how many it dropped and how many it kept, and starts one catch-up walk for what
was written meanwhile, or the waiting request, which reads everything anyway.

**What a rebuild keeps.** A rebuild that finds a folder not answering (an archive folder
offline, a permission or read error) lists and reads that harness once more before it
decides. A harness with a folder that still didn't answer keeps
every session it read no file for: the rebuild copies the session from the index it
replaces (rows, tails, read positions and secret-path calls), with today's `harnesses`,
`index.include_subagents`, `redact.sets` and tier sizes applied to what is copied and the
session table's label on each row, and keeps its session table row. A session it began
reading and couldn't finish is taken out of the new index and copied whole the same way. A
Codex session found only as compressed rollouts, which sessions lists and doesn't read,
counts as found and is copied too. What needs the transcript itself (a larger size, a set
taken away, a new tier rule) reaches a kept session only at a rebuild that reads it. A
harness config `harnesses` leaves out keeps its session table rows, and its rows leave the
index.

**Sessions waiting on a folder.** Each source a rebuild or a walk couldn't read because
its folder raised waits on that folder, recorded in memory's state store. Every later
walk reads it again from its start, whether or not the file changed, once the folder
lists again, so a session a rebuild kept without reading it gets its rows written again
with their writer. A source stops waiting when a read reaches its end, when its
folder answers and the file is gone, or at the first walk after its harness leaves
config `harnesses`, which no walk reads again. One that exists and keeps failing waits
on, and `moxi doctor memory`'s `index` row counts the sessions waiting. A compressed Codex
rollout never waits: sessions can't read it, at a walk or at a rebuild.

`--relabel` also derives each session's project
label again from its folder where that folder still exists; a session whose folder is gone
keeps its label.

**After secrets' `redact` changes.** No ingest rebuilds the index, and none redacts again
the rows already stored: an ingest stores its new rows under the `redact` installed now
and leaves the rest as they are. Each index records which `redact` stored its rows
(secrets' `REDACT_VERSION`; an index without the record counts as version 1). When an
upgrade brings a secrets whose version is higher, the doctor's `index` row warns, and the
fix is to run `moxi memory reindex` once. That rebuild is a version rebuild: before it
asks, `reindex` says that it redacts every row again, drops no session and no row of a
source it can't read to its end, keeps those rows redacted again and trimmed at their
stored cuts, that a row of a source it reads to its end which the source no longer gives
still leaves (unless its session has a source it can't read), and that a later
`reindex` drops what a rebuild drops. The version rebuild is described under Redaction.

### Status

`moxi memory status` prints the index's generation and tokenizer; rows per tier and
harness; sources read, and those not read (compressed Codex rollouts); the time a source
was last read and each harness's last walk; the backlog, the sources changed since the
last walk; whether the first full read has finished; whether a rebuild is running, since
when and its process id; a request waiting for the writer lock (walk, full read, rebuild
or relabel) and when it was asked; what the last rebuild dropped and kept; each folder
that needs saying (one that didn't answer the last run, with why and since when, an
archive folder not listed whole yet, one the last rebuild didn't read, and one sessions'
config no longer names); and the session table's
count by launch kind and by whether a session has an identity, or that memory's state
store, which holds the session table, can't be read (the index line is apart from it).
For an index made before memory kept delivered messages (below), a `delivered messages:`
line says it holds none for the sessions it had read and names `moxi memory reindex`;
`--json` gives `keeps_delivered` false. An index built by `moxi memory import` adds an
`imported:` line naming the export folder (`imported_from` in `--json`). With no index, or one that can't be read, it says so, still prints the rebuild and session lines, names `moxi memory
reindex` unless a rebuild is running, and exits 1. `--json` prints the same as one object.

### Export and import

A project's past sessions can go where its transcripts can't, such as a cloud session,
through an export: the sessions of that one project, redacted again, kept in a private git
repo of their own.

`moxi memory export` writes the sessions whose working folder was inside the project's
root. The root is `--root`, or the top of the git work tree the command runs in; a linked
worktree stands for its main work tree. The folder is `--to`, or the root's entry in
`export.dirs`, a folder you keep as a clone of a private repo, one repo per project (a
private GitHub repo, or your own git server):

```sh
moxi config set memory export.dirs '{ "~/code/api" = "~/code/api-memory" }'
moxi memory export --root ~/code/api
```

`moxi config set` replaces the whole table, so to add a second project, give every
project's entry again:

```sh
moxi config set memory export.dirs '{ "~/code/api" = "~/code/api-memory", "~/code/web" = "~/code/web-memory" }'
```

The export folder is never the project's own checkout, a folder that holds it, or a
folder anywhere in a work tree of its repo, a linked worktree included (of a bare repo
too): the export refuses one, so it never goes to the project's own repo.

Which sessions:

- Only a session whose recorded working folder is the root or inside it. A project label
  never picks sessions, so two projects that share a folder name never share an export.
  memory records each session's folder when it reads the session; a session read before
  memory recorded it has none, is left out and counted, and `moxi memory reindex` records
  it. A session that ran in a linked worktree of the root's repo counts as inside, also
  after the worktree is removed.
- A session in a nested project goes to the nearest root: one inside another root of
  `export.dirs`, or inside a git work tree nested in this root, is left out and counted.
- A session launched as scratch or fork is left out, as default search leaves it out.

What it writes: `sessions/<session id>.jsonl`, one JSON line per stored row (its tier,
kind, text, time, ids and label; a row's key as a digest, since a key can hold a
transcript's path), and `export.json`, which names the export format, the `redact` version
the rows were stored and exported under, the sets, and the root folder's name. The root's
full path is never written. A file is rewritten only when it changes, and a session that
left the export leaves the folder, so each commit carries only what changed.

The filter: every text, and every name the export writes (the root folder's name, labels,
ids), is redacted again with `export.sets`, by default `credentials`, `broad` and
`private-names`, so an export leaves the machine at least as filtered as a notes push. A
hit is redacted in the file, not refused, and the export's line counts them. A set that
can't run (a `private-names` list that can't be read, say) stops the export before it
writes anything.

The commit and push: with repo installed (`moxi install memory --with repo`), the folder
must be the top of a git clone, and the export ends with one pass of repo's committer,
which commits `export.json` and `sessions` alone and pushes to the clone's `origin`; its
line is repo's. `--no-push` writes the files only. Without repo, the export writes the
files and says to commit and push them. The export repo gets no notes gate. Where notes
and repo are both installed you can add notes' gates to it as to any repo, with `moxi repo
git-hooks add <folder> <piece>`, naming the pieces `moxi repo git-hooks available` lists.

`moxi memory import DIR`, on the machine that should search the export, builds the index
from the export folder instead of from transcripts and switches to it, under the writer
lock as a rebuild does. It refuses an export whose format it doesn't read, or whose rows
were stored or redacted under a newer secrets `redact`; a line it can't read stops it and
leaves the index as it was. It sets `import.from` to the folder, and while that is set
memory reads no transcripts there: the ingest child does nothing whatever starts it, and
`moxi memory ingest` and `reindex` say why and exit 1. Search, the start lists, status and
the doctor work on the imported index as on any. `moxi config unset memory import.from`
turns ingest back on; `moxi memory reindex` then builds the index from the machine's own
transcripts.

Export and import run where memory runs, Linux and macOS.

## What each session gets

From the next session on, a Claude Code session, a Codex session started through turns'
Codex host and an OpenCode session under turns' host (experimental in turns) gets these
through turns. A Codex session started by hand, outside turns, gets none of them, but its
transcript is still indexed by the catch-up walk.

At each start, resume, `/clear` and compaction, one line:

```text
memory: `moxi memory search "<words>"` searches past sessions in every project (`--project <label>` for this one). `moxi sessions read <session>` shows part of one of the sessions listed below. Search when the task needs something from an earlier session.
```

`<label>` is the session's project label, quoted for a shell when it needs to be; with no
label the parenthesis is left out. The line is the same for every harness.

After it, two lists of recent sessions, session ids and times only:

```text
your recent sessions (<identity>):
- <session id>  <YYYY-MM-DD HH:MM>
recent sessions in <label>:
- <session id>  <YYYY-MM-DD HH:MM>  <identity or harness>
```

- The first list is the five sessions with the newest activity run under this session's
  comms identity, from any project. It shows only when the session has an identity, which
  needs comms.
- The second is the five newest in this session's project, leaving out those in the first
  list, each named by the identity that ran it, or by its harness when it had none.
- Both leave out this session, subagents, sessions launched as scratch or as forks, and
  sessions memory hasn't read a model answer of yet (below). An empty list is left out with its
  heading.
- The time is the newest record memory read of that session, in the zone and clock of
  Moxi's time settings.
- `moxi sessions read <session>` opens a listed session, whichever harness ran it.

The lists come from memory's session table alone, never from the index, and work to a
deadline of 1.5 s inside turns' wait: a busy store or a slow comms answer costs a list,
never the start line. A missing or rebuilding index can't slow a start.

At each prompt of the main loop, unless `reminder.enabled` is off:

```text
memory: search past sessions if this turn needs them.
```

A launch through turns also lets the two commands the start line names run without an
approval prompt: Claude Code gets `Bash(moxi memory search:*)` and `Bash(moxi sessions
read:*)`, OpenCode the matching `bash` rules. The second also lets `moxi sessions read
--all` run. Codex has no rule of this kind for one launch, so turns adds nothing there.

## When transcripts are read

Every read is a detached `moxi-memory-ingest` child; no turn, prompt or command waits for
one. One child writes at a time, and a child that finds another writing exits at once. A
turn's or a timer's child leaves its work to the next walk, which reads every transcript
that grew. Work someone asked for (`moxi memory ingest`, `reindex`, setup's first full
read) waits instead, and the child writing starts it when it ends. A child killed while it
runs that work doesn't run it again; a killed rebuild shows in the doctor's `index` row.

- A turn of the main loop ended: that session's new lines, at most once a minute per
  session.
- A session's endpoint is ending: that session to its end, then a catch-up walk.
- A catch-up walk lists each folder of each harness (its root, then its archive folders)
  and reads every transcript changed since that folder's last walk. It is what reads a
  Codex session started outside turns, and a session killed before it ended. A turn's or
  an endpoint's read asks the root only, and waits on no archive folder.
- The `ingest` timer, off by default, runs a catch-up walk every hour, for a machine where
  sessions rarely end.
- `moxi memory ingest`, `moxi memory reindex`, and setup's offer of the first full read.

### Archive folders

Older transcripts can be kept outside a harness's own root, copied out before its cleanup
deletes them or kept on another disk. They are sessions' feature: name them in sessions'
`claude.archives` and `codex.archives` (`moxi config sessions`), and memory reads them
through sessions after the root, a session an earlier folder holds read from that folder
only. Nothing memory or sessions does writes in an archive folder.

A folder can be offline (an unplugged disk, a network mount that doesn't answer), and
offline is not gone. A folder **answered** a walk or a rebuild only when it was listed at
the start, nothing in it failed at any depth (a directory that can't be listed, a file
that can't be read, a file listed and then gone), and it still answered when sessions
tested it again just before the run's decision. A folder whose top level lists nothing
didn't answer while memory has read sessions from it ("lists nothing, though memory read
N sources from it"), or once any listing showed it holding an entry, a session another
folder shadows included ("lists nothing, though it held entries at <time>"): an unmounted
disk can leave its mount point an empty directory, and an archive's copies are mostly
shadowed, since they were copied out before the harness's cleanup and memory read them
from the live root. A folder never seen holding anything answers, and so does a root that
doesn't exist, was never read from and was never seen holding an entry. If you empty an
archive folder on purpose, take it off sessions' config. Each folder's answer, why it
didn't answer, since when and its first error are kept in the index, and `status`,
`reindex` and the doctor's `folders` row show them.

A folder that answered moves its last walk to the walk's start. One that failed during a
walk moves it too and keeps the paths that failed, which the next walk reads again by
their session, so one bad file doesn't make every walk list the folder from an old time;
it stays not answered while any fail. One that was offline keeps its last walk, so the
next walk it answers lists it from there, and an archive folder first seen offline is
listed whole once it answers. The first full read finishes on the harness roots, whatever
the archive folders do.

Each run tests each archive folder twice at most, at its start and before its decision,
each test one wait (`archives.answer_wait_s` in sessions, 5 s) however many folders don't
answer. Once a folder answered, a mount that hangs partway can hang the child reading it,
which then holds the writer lock until the mount answers; a request made meanwhile waits,
and `status` shows it.

Each transcript's read position is kept in the index beside its rows, so a read carries on
where the last one stopped, and a row read twice is stored once.

A failed child (a setting memory can't use, a redaction set that won't run) leaves a
`record ingest` row in `moxi doctor`, which the next child that finishes clears.

## What is indexed

| Tier | What | Kept per row | Searched |
|---|---|---|---|
| 1 | each `user` or `assistant` message of a main session, delivered messages included, and each tool call, as its summary line and its input | a message's first 16,384 characters, a tool call's first 2,048 | always |
| 2 | the end of each main-session tool result, with whether the tool failed | the last `index.tail_chars` characters, 1,000 by default | with `--results` |
| subagents | tier 1 rows of subagent sessions, under their main session's id | as tier 1 | with `--subagents`, and only while `index.include_subagents` is on |

A cut text says how much went: `[... N more characters cut]` after a message, `[... N
earlier characters cut]` before a tail.

Delivered messages are indexed: what a plugin (comms mail among them), a channel,
another session (a peer or a coordinator) or a background task put into the session,
each row naming who delivered it (sessions' `writer`: `hook`, `channel`, `peer`,
`coordinator`, `task`), also when Claude Code flags the line as meta. An index made
before memory kept them holds none for the sessions it had read; `moxi memory status`
and `moxi doctor memory` say so, and one `moxi memory reindex` reads them in. Nothing
reindexes by itself.

Not indexed: system and developer messages; other messages the harness says it added
itself, or flags as meta (sessions' writer `harness`), and compaction summaries; the
subconscious's recall answers (below); reasoning; this module's own start line and
reminder; markers, requests and rate-limit readings; whole tool results; subagent tool
results; and Codex threads that Codex imported from another harness, whose original is
that harness's transcript.

A message whose harness doesn't say who submitted it is kept. So a prompt sent through
Claude Code's SDK or `codex exec`, a command line typed at the prompt (`/clear`), and most
user messages in Codex and OpenCode are in tier 1, and a program's text submitted as a
user turn there can't be told apart from a person's.

Subagents are Claude Code's subagent files, the threads a Codex thread spawned, and
OpenCode's child sessions. A subagent that ran as a subconscious recall's fork is never
indexed, even with `index.include_subagents` on: it holds a copy of its parent's
conversation. memory knows it by the fork id in its recall log, and takes out any rows
of it read before that id was written.

A terminal recall's answers are not indexed either. On Claude Code each answer reaches
the main session as a background task's notice (`<task-notification>`) whose
`<task-id>` is the fork's id; memory leaves out every notice whose task id its recall
log names, so search, a later recall's first search and the chat's `search_memory` never
return an earlier recall's answer. Other notices, a subagent's or a background
command's, are indexed as before; a message that holds several notices keeps all but
the recall's. A notice that comes in before its fork's id reaches the log is still left
out when memory reads the log again within a minute of the notice.

### Project labels

A session's project label is the name of the nearest folder at or above its working
folder that holds `.git`. In a linked git worktree it is the main repository's folder
name, so a worktree's sessions share their project's label; for a bare repository it is
the repository's name without `.git`. With no `.git` above, it is the working folder's own
name. The label is fixed when memory first reads the session or sees it start, and a
rebuild keeps it, since by then a worktree may be gone. `moxi memory reindex --relabel`
derives it again where the folder still exists.

### Launch kinds

With the launcher installed, memory asks it how each session was launched. A session the
launcher launched as `scratch` is left out of search, in every tier, unless you pass
`--scratch`, and is in neither start list. A session launched as a `fork` (`moxi launcher
fork`, a copy of another session's whole conversation) is treated the same way, found
only with `--forks`. `project`, `seat` and `one-off` sessions, and
sessions with no kind (started by hand, by a script, or before the launcher was
installed), are searched and listed. The kind is read from the session table at each
search, so a kind learned later applies at once.

A session joins the start lists once a child has read a model answer in it and the
launcher has answered for it, with a kind or with none; without the launcher, once a child
has read a model answer. A launcher that can't be asked leaves the session out until the
next read. So a session no child has read yet is in no list.

## Redaction

Every text memory stores goes through `moxi_secrets.redact` with the sets in `redact.sets`,
`credentials` and `broad` by default, and is cut to its size only after, so a cut doesn't
leave part of a secret whose shape no longer matches. A long text is redacted a window at a
time, and the window grows until its redacted form runs 64 KiB past the cut, so only a
secret longer than 64 KiB that straddles the window's edge could leave a part in what is
kept. A text secrets reports it could not scan is stored as `[REDACTED:unscanned]` alone.
What search prints, and what the library returns, is the redacted text.

secrets' `redact` keeps no secret whole for text beside it: a secret on a line marked
`gitleaks:allow`, or on a line one of a rule's line allowlists names, is redacted. It also
reads past the characters a renderer may show as nothing (controls, format characters
such as the zero-width space and the soft hyphen, and the rest Unicode names
default-ignorable), so a token one of them splits is redacted too, the characters inside
it included, and every character outside a secret is stored as it was. It reads past the
backslashes that escape a quote as well, so a key quoted inside a command in a tool
call's input (`{\"key\": \"...\"}`) is redacted, the backslashes left in place.

**Rows stored under an older `redact`.** Rows already in the index were redacted by the
`redact` installed when they were stored. The rebuild a typed `moxi memory reindex` runs
over an index whose `redact` version is below the installed secrets' redacts every row
again. It reads every source from its start, as any rebuild does, so a source it reads to
its end gives its rows afresh. Then, source by source, it keeps everything of each source
it didn't read to its end: a deleted transcript or subagent file, a file in a folder that
didn't answer, a compressed rollout, a harness `harnesses` leaves out, subagents' files
with `index.include_subagents` off, an imported Codex thread, a read that failed. It keeps
their rows and tails, read positions and secret-path calls, and every session in the
session table, so it drops no session. A row is kept when any source that may have given
it is one it didn't read to its end, so in a session with such a source, a row a source it
did read no longer gives is kept too. Each kept text is redacted again with today's
`redact.sets`, cut to today's sizes and given the session table's label. A kept text
that was cut first loses its cut edge: from the cut to the first whitespace at least 64
characters away, or to the text's other end when there is none, and its marker counts
what went, since a secret the older `redact` let through could straddle the cut and leave
a fragment no rule matches. The characters `redact` reads past count nothing toward the
64 and don't end the span. A secret written over several lines, cut, from a source that
is gone, keeps the lines further than that from the cut. Kept rows of a folder that
didn't answer stay trimmed until a later rebuild reads that folder.

A tool call is a secret-path call when any whitespace-separated word of a string in its
input is a path secrets says must not be read (`.env*`, `auth.json`, anything under
`.ssh/`, `*.pem` and the rest of secrets' list); strings inside lists, nested objects and
JSON text count, and a word is also split at `=`, `<`, `>`, `|`, `;`, `&`, `,`, `:`,
quotes, backticks, parentheses, brackets, braces and NUL. Such a call
is stored as one line, the tool's name and the path, `Read(/srv/app/.env)`: its input is
not stored and its result gives no tail. The path is the one word that matched, so
`cat > /srv/app/.env <<EOF ...` is stored as `Bash(/srv/app/.env)`, and a path with a space
in it shows only its last part. The call stays findable; the file's content is not in the
index. An `echo .env` is a false hit that costs that call's input.

**What the default sets let through.** `broad` finds a random-looking run that holds a
`/` or `+`, such as an AWS secret access key, but about 2 in 100 random 40-character
base64 runs pass it by chance (secrets' README gives the rule). Rows stored before
secrets had that rule keep such a run as it was until the next `moxi memory reindex`,
which reads every transcript again from its start; a session the rebuild keeps without
reading it (one in a folder that didn't answer, or a compressed Codex rollout) keeps its
rows as they were stored. Your own names and personal data are not redacted by default;
the `private-names` and `personal-data` sets are a `redact.sets` change away.

`moxi sessions read`, which opens a session, reads the transcript itself, not the index,
and redacts with its own fixed sets, `credentials` and `broad`: changing `redact.sets`
changes what search shows, not what the read shows. The read has no secret-path rule, so
for a shell command that reads a secret file it shows the command's first 160 characters,
redacted, where the index keeps only the tool and the path.

## How long sessions stay

memory reads transcripts where each harness keeps them, so nothing outlives a harness's
own cleanup unless a copy is in an archive folder. The index is derived from the
transcripts, and a session leaves it at the first rebuild that finds its transcript in no
folder of its harness while every one of them answers: until you run `moxi memory
reindex`, a deleted session's rows stay searchable, though `moxi sessions read` can no
longer open it.

- **A folder that doesn't answer keeps its harness's sessions.** While one folder of a
  harness is offline, or keeps an error such as a file memory may not read, no rebuild
  drops a session of that harness, deleted on purpose or not, and there is no other way
  to take one out. The doctor's `folders` row names the folder and the path.
- **Claude Code's own cleanup during a rebuild.** Claude Code deletes old transcripts when
  it starts, and those are the ones a long rebuild reads late. A transcript deleted
  between the listing and its read is an error in the root, so that rebuild drops no
  Claude Code session; run `reindex` again, as `status` says.
- **The version rebuild drops nothing.** The one rebuild after an upgrade that raises
  secrets' `redact` version keeps every session and every row of a source it can't read
  (see Redaction). The rebuild after it is an ordinary one again: it drops each session
  whose transcript is gone, and the rows it kept of a gone source in a session it reads.
- **A session read from an archive copy** loses the lines written after the copy was made
  once the live file is gone, since it is read from the first folder that holds it.

- **Claude Code** deletes transcripts older than `cleanupPeriodDays` days, set in
  `settings.json` under `${CLAUDE_CONFIG_DIR:-~/.claude}`; unset, 30. To keep sessions
  longer, raise it there. memory never changes it.
- **Codex** deletes no rollout by age. With `features.local_thread_store_compression` on
  in Codex's `config.toml`, Codex compresses rollouts to `.jsonl.zst`, which sessions can't
  read: status and the doctor count the ones memory never read as not read, and a
  rebuild loses what memory had read of a rollout Codex has since compressed. An archived
  thread's rollout moves under `archived_sessions/`, which sessions doesn't read, so the
  next rebuild drops it.
- **OpenCode**: sessions reads no retention setting for it.

Setup prints these lines for each harness, and the doctor's `retention` row repeats them.

## The subconscious

The subconscious is memory's second way to recall. Where search waits for the agent to
ask, a recall runs beside the agent: a second agent reads past sessions and notes for
what the prompt is about and sends the main agent the points worth knowing, while the
main agent works. Each recall spends tokens, so it is off unless a launch turns it on.

**Turning it on.** The launcher's `subconscious` row sets it for one launch, or for every
launch of a preset that sets it:

```sh
moxi launcher run --subconscious automatic
moxi launcher run --subconscious on-demand
```

The launch stamps the mode in the session's environment (`MOXI_MEMORY_SUBCONSCIOUS`). A
session with no stamp, such as one started by hand, has it off. The launcher's
`subconscious_route` row selects `subagent`, the only terminal route, and the launch
stamps it beside the mode (`MOXI_MEMORY_SUBCONSCIOUS_ROUTE`). The separate
`child.subconscious` preset runs a fork in a slot; it is described below.

- `automatic`: each prompt `subconscious.trigger` counts starts a recall. By default that
  is the user's own prompts.
- `on-demand`: the agent starts one with `moxi memory subconscious recall "<topic>"`, at
  most `subconscious.on_demand_per_prompt` times between two counted prompts. The session
  gets one line at its start that names the command. The command returns at once; the
  points come back to the agent as the recall finds them. It exits 3 with the reason
  when it refuses: the subconscious off or automatic in this session, the count used up,
  memory's config file in error, or the session itself a recall's fork.

**Where it runs.** A terminal recall runs on Claude Code as a `subagent`: a subagent
forked from the session through turns' `fork`, so it starts from the session's own
conversation and reads its prompt cache. Each answer reaches the main agent the way any
subagent's answer does. A Claude Code session whose turns endpoint offers no `fork` has
no fallback. Codex has no terminal route in memory; use the `subconscious` child preset
for a child in a slot.

A session where no route can run has the subconscious off. memory checks this at every
try, not once. When a try finds no route, it writes an `off` line to its log with the
reason, at the first such try and again only when the reason changes, the on-demand
command's refusal says it, and memory's doctor names each live session it holds for.
The reasons include no turns `fork`, Codex having no turns fork, and an unknown launch
route. A session that still carries the retired `slot` stamp gets `slot route moved to
the subconscious preset`.

**One recall.** memory's prompt listener returns at once and starts a detached child,
so a recall never holds the prompt. The child:

1. reads the prompt's keywords (common words left out) and runs a first search in
   `recall.scope`, keeping the best `recall.prefetch_hits` hits, leaving out
   this session, subagents and fork launches, plus up to three Markdown notes files that
   hold the most of the keywords (with notes installed), each shown line cut at 200
   characters. Under `project-first` the search has two parts, both run every time: the
   project's best hits and its notes directory's best files, then the whole index's best
   hits and the notes root's best files that the project's part didn't already show,
   each part under its own heading in the brief. The notes are read whole, however many
   files there are, and a notes directory that doesn't exist counts as none. A prompt
   with no keyword gets no first search;
2. writes the fork's brief with those hits, the rules below and this session's id;
3. forks the session with the brief. The fork answers as soon as it has
   one useful point (from the first search alone when that holds one), at most
   `recall.max_points` points, or `NOTHING`;
4. asks for further rounds, each a turn of the same fork, until an answer is `NOTHING`
   or ends `End of recall.`, `subconscious.max_rounds` rounds have run, the fork has made
   `subconscious.max_tools` tool calls over all its rounds, or `subconscious.limit_s` has
   passed. Each round is bounded at `limit_s` plus 30 seconds from its own send.

**What the fork may do.** turns guards hold every terminal recall fork to reads. A fork
may call Read, Grep and Glob, and the shell only for a plain read: one command, or a
pipeline of commands joined by `|`, each starting with an entry of
`subconscious.fork_commands` word for word, in the foreground with no timeout of its
own. Anything the guard can't see whole (`;`, `&`, redirection, substitution, a comment,
quoting tricks and the like) is refused. Only Claude Code's `Bash` tool counts as the
shell: its `PowerShell` tool (on Windows) and `Monitor` are refused, so a fork with no
`Bash` reads with Read, Grep and Glob alone. Every permission ask a recall fork raises
is refused rather than shown to you; a fault in that guard refuses the ask too. Once
the recall's tool calls or time are used up, every further call is refused with a line
telling the fork to answer from what it has.

The guards run in a session launched on the subagent route (`MOXI_MEMORY_SUBCONSCIOUS_ROUTE`
unset or `subagent`). A fork's calls are known by its agent id once the child has
written it. Before that, a subagent call from an unknown agent id is judged as the fork
of the newest recall still waiting for its fork (newest by the order the records were
written). A recall waits only while the process that holds it, named on its record
from its first write (the starter, then the child), still runs, and at most
`subconscious.limit_s` plus 60 seconds from its start (120 seconds at the defaults); a
record whose holder could not be named waits 30 seconds. On Linux these ages and the
holder's liveness are read on clocks a wall-clock step doesn't move; elsewhere on the
wall clock, a record's start later than now read as now.

**The log.** `moxi memory subconscious list` prints one line per recall (its id, state,
start, session, how it started, the head of its prompt or topic, its route, rounds and
the reason of a `lost` state) and one per stretch a session's subconscious was `off`.
`--session ID` keeps one session's lines and prints each round's answer. A line is
`open` while its round runs, `back` once an answer came, `lost` when none did,
`discarded` or `off`. A `lost` line shows its reason and its error. The reason is
`config` (the child's read of memory's config was refused), `spawn` (the child could not
be started), `hurried` (a newer recall of the session started before this one asked its
fork), `gone` (the fork went away with no answer, or its child died and turns kept no
end), or otherwise the first word of turns' own reason for the round: `denied` (the
harness refused to start the fork), `untied`, `expired`, `unanswered`, or a refusal such
as `busy-agents`. Each round's end stays with turns
until memory's line holds it. If a recall's child dies, the next recall child of any
session, or a taker memory starts when that session ends, finishes its line from what
turns kept. A recall's working record is removed after a day unless its line still
waits on turns. The log itself is never swept: memory leaves each recall's fork out of
its index by the fork id the log holds, and the answers it hands back too, so a sweep
added later must keep those ids. Each
recall child and each read of a subagent transcript reads the whole log, so that work
grows with every session that ever ran the subconscious.

A stored line from the retired comms route can still read `sending`.
`moxi memory subconscious discard RECALL_ID` marks that old line `discarded`; memory
creates no new `sending` lines. On the subagent route the harness brings every answer
back itself, so no current line waits and the command refuses each one.

### In a chat

A chat in the Claude apps gets a recall of its own through the connector's `recall` tool
(see "In the Claude apps"). It is off until you turn it on, since each recall spends
tokens:

```sh
moxi config set memory subconscious.chat.enabled true
```

A chat recall never blocks the chat. The chat calls `recall` at the start of every turn
with the user's words and a short context; the call hands back the pieces earlier recalls
of the conversation found, starts a recall for the new words, and returns. Each recall
runs as a fresh headless Claude Code agent (`claude -p`, started, continued and ended
through the launcher's interface 4), with its own brief: the chat's context, then the
terminal recall's brief for the words, after a first search of every project. It is
stamped `MOXI_MEMORY_SUBCONSCIOUS_FORK` with its recall id. Its
records and lines are kept under the session key `chat-<conversation>`, so `moxi memory
subconscious list --session chat-<conversation>` shows them.

**The fence.** A chat recall's agent can read and nothing else, with nothing installed
that could widen that and no person needed to keep it so. Every launch has `--tools
Read,Grep,Glob` (plus `WebFetch` and `WebSearch`, with an allow rule for the two, only
where the brief allows the web), `--disallowedTools mcp__*` and no MCP config,
`--safe-mode` and `--restricted` (no CLAUDE.md, skills, plugins, hooks, MCP servers or
settings files of yours or the project's), `--permission-mode dontAsk` and
`--permission-prompts none`, and the limits `--max-budget-usd 0.50` and `--max-turns`
(`subconscious.max_tools` plus 1). Every launcher row is typed or left out, so nothing
in your `[defaults]`, a preset or the name template reaches it. Moxi's own launcher
additions (turns' guards) still load; turns' hooks only deny or pass.

**The probe.** What Claude Code's docs leave unconfirmed is checked on the machine: at
the first chat recall after each change of the `claude` binary the launcher would start
(its resolved path, size or modification time), the recall's child launches the same
request with a one-word prompt and reads the session's first `system/init`: every flag
must be taken (Claude Code 2.1.259 or later), the session's tools must be within Read,
Grep, Glob, the web tools where allowed, and the harmless `EndConversation`, holding all
three read tools, and no MCP server may be connected. The outcome is kept in
`subconscious/chat/fence.json`. A failed part stops every chat recall on the machine
(`skipped: fence`, naming the part) until `claude` changes; `moxi doctor memory` shows
it. A probe that gets no `system/init` (no sign-in, no network) records nothing, and the
next recall probes again. What no flag turns off: an organization's managed settings,
their policy hooks and mods, and the mods Claude Code builds in, which can let through a
read the session would deny, still only a read.

**When the launcher refuses.** Before a call starts a chat recall, it asks the launcher
about the launch. A `claude` the launcher's PATH lookup can't find is `skipped:
no-harness` (a connector run as a service may have a shorter PATH than your terminal);
any other refusal, such as a launcher row it won't take or turns' additions failing, is
`skipped: refused`, with the launcher's words in `notes`. The recall's child asks again
about the very launch its first round runs, its own brief and notes folders included,
before the probe. A refusal that depends on the brief, such as a brief past the launch
log's 64 KiB cap, ends that recall `lost` with reason `denied` and the launcher's words,
which `moxi memory subconscious list --session chat-<conversation>` prints. A refusal of
the fence probe's own launch ends it the same way.

**What it can't do** that the terminal recall can. It has no shell, so it can't search
past sessions again with other words or read around a hit (`moxi memory search`, `moxi
sessions read`): past sessions reach it only through the first search, at most
`recall.prefetch_hits` hits. It reads the notes folders that search names with
Read, Grep and Glob.

**Its transcript stays out of the index.** Each recall's agent session id is minted and
written on its line before the agent starts, and ingest leaves out every source whose
main session is one of them, deleting any rows of it already stored.

**Its bounds.** At most `subconscious.chat.running_max` recalls of one conversation run
at once (a new one hurries the oldest past it), and at most 4 over every conversation,
counted under one start lock; past that a call answers `skipped: busy`. A recall runs on
the settings memory's config holds when it starts, the shared `subconscious.*` keys
included; `subconscious.chat.model` picks its model.

## Setup

`moxi install memory` brings turns, sessions and secrets, which memory requires, runs
memory's setup and asks about its timer, then offers the comms and launcher extras. At a terminal setup asks two
questions, each answered no unless you type yes; with nobody at the keyboard it asks
nothing, changes nothing, and prints the command for each. Run `moxi install memory` again
to see it again. In order, it:

1. **Counts the sessions in each harness root and archive folder** sessions finds, main
   sessions only, or says why a root has none and which archive folders don't answer. When it finds Codex sessions that weren't started through
   turns, it says such a session is read only by a catch-up walk, which runs when some
   other session ends, and that one Codex compresses first is never read; and while the
   timer is off, that the `ingest` timer runs that walk every hour.
2. **Says how long each harness keeps transcripts** (above). It changes no retention
   setting.
3. **Offers to turn Claude Code's auto memory off.** When `autoMemoryEnabled` isn't false
   in Claude Code's user `settings.json` and `CLAUDE_CODE_DISABLE_AUTO_MEMORY` isn't set,
   it says Moxi isn't meant to run beside a second memory tool, and asks. On a yes it sets
   that one key to false and keeps the file's mode, a symbolic link (it writes the
   target), and every other key's value; the file is written back from its parsed form, so
   key order and indentation may change, which it says before it asks. It won't write a
   file it can't parse, and says why. With no yes it prints the key to set. When auto
   memory is already off it says nothing. Skipped when `harnesses` leaves out `claude`,
   and on a machine with no Claude Code, where neither its settings file nor its folder
   exists.
4. **Offers the first full read**, every transcript from its start, in the background,
   asked for as `moxi memory ingest --all` asks, with `moxi memory status` to watch it;
   or prints `moxi memory ingest --all`.

Right after setup, `moxi install` asks whether to turn the `ingest` timer on, default no;
`moxi config set memory ingest.timer.enabled true` turns it on later.

`moxi uninstall memory` leaves Claude Code's settings as they are and says so: auto memory
stays off if setup turned it off. With `--purge` it removes the index (the `index`
folder in memory's cache folder), which a reindex can make again, and offers to remove the
session table, which can't be made again.

## Settings

`moxi config memory` shows every key; each is read where it is used, so an edit takes
effect at the next read.

| key | default | what |
|---|---|---|
| `harnesses` | `["claude", "codex", "opencode"]` | the harnesses whose transcripts are indexed |
| `index.include_subagents` | `false` | index subagent sessions too, searched only with `--subagents` |
| `index.tail_chars` | `1000` | how many characters from the end of each tool result tier 2 keeps; at least 1 |
| `redact.sets` | `["credentials", "broad"]` | the secrets sets every stored text is redacted with; at least one |
| `export.dirs` | `{}` | each project's root folder, mapped to its export folder, a clone of a private repo; both absolute or starting with `~` |
| `export.sets` | `["credentials", "broad", "private-names"]` | the secrets sets an export redacts every text and name with again; at least one |
| `import.from` | none | the export folder `moxi memory import` built the index from; set by the import, and while it is set memory reads no transcripts |
| `reminder.enabled` | `true` | send the reminder at each prompt |
| `ingest.timer.enabled` | `false` | run a catch-up walk every hour, outside sessions |
| `subconscious.trigger` | `user` | which prompts count as new work: `user`, the user's own; `user-and-comms`, those and comms deliveries. In automatic mode each starts a recall; in on-demand mode each resets the agent's count |
| `subconscious.limit_s` | `60` | how long a recall may run, all its rounds, in seconds, 1 to 3600; each round is also bounded at this plus 30 |
| `subconscious.max_tools` | `8` | the most tool calls a recall's fork may make over all its rounds; at least 1 |
| `subconscious.max_rounds` | `4` | how many rounds a recall may run, each answer delivered; at least 1 |
| `subconscious.on_demand_per_prompt` | `2` | in on-demand mode, the most recalls between two counted prompts; 0 refuses every one |
| `recall.scope` | `project-first` | where a recall looks: `project`; `project-first`, every search covering the project and everything beyond it, the project's results first; or `everywhere`; a session with no project label (its folder unknown) searches everywhere under each |
| `recall.max_points` | `5` | the most points the brief allows in one answer; at least 1 |
| `recall.prefetch_hits` | `8` | how many hits the first search puts in the brief from each of its parts (the project's, and under `project-first` the one beyond it); 0 runs none |
| `subconscious.chat.enabled` | `false` | whether the connector's `recall` tool starts recalls for a chat in the Claude apps; each recall spends tokens |
| `subconscious.chat.running_max` | `2` | the most chat recalls of one conversation running at once, 1 to 5; a new one hurries the oldest past it |
| `subconscious.chat.drop_after_s` | `900` | how long a chat recall's piece waits to be handed over before it is dropped, in seconds, 60 to 86400 |
| `subconscious.chat.model` | `""` | the model a chat recall's agent runs on; empty means Claude Code's default |
| `subconscious.fork_commands` | `moxi memory search`, `moxi sessions read`, `grep`, `cat`, `head`, `tail`, `ls`, `wc`, `cut` | the shell commands a recall's fork may run; a program you add must not run another from its arguments |

A config that still sets `subconscious.scope`, `subconscious.prefetch_hits` or
`subconscious.max_points` is refused. Set `recall.scope`, `recall.prefetch_hits` and
`recall.max_points`.

A change to `index.include_subagents`, `index.tail_chars` or `redact.sets` applies to what is read
after it; `moxi memory reindex` applies it to everything. To turn the start line and
lists off, take `memory` off turns' `start.order`. A recall runs on the settings memory's
listener last read cleanly: a config file edited into error leaves running sessions on
the last good settings (on the defaults when none read cleanly yet), the listener logs
the error as a warning, once per error, and a recall child that must read the
file itself and can't stops with its line `lost` (`config`).

memory reads three environment variables of its own: `MOXI_MEMORY_SUBCONSCIOUS` and
`MOXI_MEMORY_SUBCONSCIOUS_ROUTE`, which the launcher stamps on a session launched with
the subconscious on (its mode, and its route; unset means `subagent`), and
`MOXI_MEMORY_SUBCONSCIOUS_FORK`, which marks a recall's fork and is stamped on a chat
recall's headless launch with the recall's id. Its folders move with the core's, like
every module's: the session table, the writer lock and the rebuild lock in its state
folder (`~/.local/state/moxi/memory` by default), with the subconscious's log and
records under `subconscious/` there, the index in the `index` folder of its
cache folder (`~/.cache/moxi/memory/index`). `moxi paths memory` prints both.

## The shipped child preset

memory ships one child preset, `subconscious`. A launch turns it on for that launch
with `--child subconscious`, or for a seat with `[seat.NAME.child.subconscious]`. It
stays off until a launch turns it on.

It is a fork of the session, in a slot, at each of your prompts. Its brief comes from
`memory.recall`: the first search, where to look further, and an answer of at most
`recall.max_points` points or the single word `NOTHING`. It may read and search, and
it may run `moxi memory search` and `moxi sessions read`. It reports to its parent
before the agent reads the prompt, and it ends once it has reported.

A report's session reference is written `[session <id>]`, with any further note after
a comma or a space. It is real when memory's index holds that id. A path reference is
a backticked path, which turns checks.

## The optional links

| Link | Extra | With it | Without it |
|---|---|---|---|
| comms | `comms` (`moxi-comms`) | each session's comms identity (`name`, or `name@scope`), read from comms' local claim socket at start; the agent's own list; agents named in the project list | no identities: no agent list, and the project list names each session's harness |
| launcher | `launcher` (`moxi-launcher`) | each session's launch kind; scratch sessions searched only with `--scratch` and fork launches only with `--forks`, and neither in a list; the `subconscious` and `subconscious_route` rows; headless chat recalls | no kinds: every session is searched by default and may be listed; no session is launched with the terminal subconscious on, and chat recalls cannot run |
| notes | `notes` (`moxi-notes`) | a recall's first search reads notes files too | a recall reads past sessions only |
| repo | `repo` (`moxi-repo`) | `moxi memory export` commits and pushes the export folder through repo's committer | an export writes its files, and you commit and push them |

Two sessions share an identity only when comms' qualified names are the same, so
`planner@alpha` and `planner@beta` are two agents. memory reaches each link through
`moxi.modules.load` when it needs it, and a link installed later is used from then on.

## Doctor

`moxi doctor memory` shows these rows, and writes nothing:

| row | ok | otherwise |
|---|---|---|
| `index` | the generation, schema, tokenizer, `redact version N` (which secrets `redact` stored its rows) and row counts; also says when the first full read is still filling it, a rebuild is running, older generations are left to remove, or the last rebuild dropped or kept sessions, or redacted the index again; and, told apart, the rows with no writer that `moxi memory reindex` writes again, the rows of compressed Codex rollouts, which no reindex gives a writer, and how many sessions wait on a folder that didn't answer, which each walk reads again | `warn` with no index yet, when a rebuild was killed before it finished and none has finished since, or while the redact version is below the installed secrets' (rows stored before may hold secrets today's `redact` catches); `fail` when it can't be read (fix for each: `moxi memory reindex`) |
| `ingest` | each harness's last walk and the sources changed since, the same count as status's backlog; a harness with no root here has nothing to read; a request waiting behind a running rebuild, or for less than ten minutes | `warn` with no index yet (fix: `moxi memory reindex`), for a harness root that has no walk yet, for compressed Codex sessions not read, or for a request waiting ten minutes or more with no rebuild running (fix: `moxi memory ingest`, whose child starts it when it ends) |
| `folders` | each folder of each harness as the last run found it, from the index; it tests none itself | `off` with no index; `warn` for a folder that didn't answer the last run (since when and why: offline, failed during the run with its first error's path, or lists nothing, with which of the two facts holds: the sources memory read from it, or when a listing last showed it holding an entry), an archive folder never listed whole, or one the last rebuild didn't read (fix: make it answer, or take it off sessions' config; its sessions then leave at the next `moxi memory reindex`; for an archive folder that lists nothing, take it off sessions' config if you emptied it on purpose), and for a folder walked before that sessions' config no longer names, whose sessions leave at the next rebuild unless another folder holds them (fix: put it back in sessions' config, or let them go) |
| `sets` | memory's redaction sets load in secrets | `fail` for a set secrets doesn't have (fix: the `moxi config` line that removes it) or can't run, which stops every ingest; `off` when memory's config can't be read |
| `start` | memory is on turns' start list for each harness it reads, and its listener rows import | `warn` when it is off the list; `fail` when a row doesn't import |
| `sessions` | the session table's sessions, with an identity, settled, and by launch kind; or that no session has started or been read yet | `warn` when the table can't be opened or read |
| `links` | whether comms, the launcher and notes load, and what memory does without one installed without the interface memory speaks; left out when none of the three is installed | `warn` when one is installed but fails to load |
| `<m> link` | not given while module `<m>` is installed | `off` for each of comms, the launcher and notes that isn't installed, saying what memory does without it; `--json` gives it `needs`, naming the module |
| `export` | each project of `export.dirs` with its folder, and the sets an export redacts with; or that the index came from an export (`import.from`), so ingest is off | `off` with no project set; `warn` for a folder that isn't there or, with repo, isn't the top of a git clone with an `origin`, and when repo isn't installed; `fail` when an export set can't run |
| `retention` | each harness's retention, from sessions | `warn` where sessions warns |
| `subconscious` | how many live sessions have the subconscious on, and that a recall fork's permission asks are refused; or that none has it on | `warn` for a live session launched with it on where no route can run now, with the reason (fix: `moxi memory subconscious list`); while memory's config is in error, for the recalls it stopped since the config last read cleanly for a recall, with the newest error (fix: `moxi config memory`); for a recall line whose child and taker are gone, with its age, until the next recall child or session end takes it; for a stored line from the retired comms route still `sending`, which can be ended with `moxi memory subconscious discard RECALL_ID`; for recalls in the last day whose child could not start (reason `spawn`), with the newest error; for a recall `starting` or `hurried` 30 seconds on with no fork and no log line naming its child (the child gone before it wrote its line, or with no identity of its own to write); and for one on the subagent route whose holder still runs past its wait for the fork's id, with its state and age. Last, the chat recall: off, or on with the fence's outcome for the `claude` the launcher would start (passed, or not probed yet); `warn` while it is on and none can start, with the reason (`no-launcher`, `no-harness` when the launcher can't find `claude` on its PATH, `refused` with the launcher's refusal, or `fence` with the failed part, which stands until `claude` changes) |

A `config` row fails when memory's config can't be read, and a `record ingest` row shows a
failed ingest child.

## Library

`moxi_memory.api` offers interfaces 1 and 2; another module loads it with
`moxi.modules.load("memory", interface=1)`. Interface 2 is interface 1 and `export`; a
module that calls `export` loads memory with `interface=2`, so a memory without it reads
as absent.

- `search(query, *, project=None, since=None, harness=None, results=False,
  subagents=False, scratch=False, forks=False, limit=10) -> Result`. `since` is epoch
  seconds or a
  `datetime` (no zone is the zone of Moxi's time setting). A `Result` holds `hits` (each a `Hit`: `harness`,
  `session_id`, always the main session's, `agent_id` on a subagent's hit, `time`,
  `project`, `kind`, `tier`, `snippet`, `key`, `score`, `failed` and `writer`), `rows` (how
  many rows
  were searched), `tokens`, `filling` (a `Filling(read, listed)` while the first full read
  hasn't finished, else None), `rebuilding` (a running rebuild's start time, else None),
  `unread` (the archive folders no walk they answered has listed whole) and
  `generation`. With no index it raises `IndexMissing`, with one that can't be read
  `IndexUnreadable`, and with a state store that can't be read `StateUnreadable`, a kind
  of `IndexUnreadable`; it never answers any of them with an empty result.
- `status() -> Status`: what `moxi memory status` prints, as fields. It doesn't raise for
  a missing index: `Status.index` is `ok`, `missing` or `unreadable`.
- `cut(query)`: the tokens a query is searched for.
- `export(root=None, *, to=None, push=True, cwd=None, env=None) -> Exported`: what `moxi
  memory export` does. It never raises for a case it refuses: `Exported.ok` is false and
  `refused` says why. It holds the counts (`sessions`, `written`, `removed`,
  `redactions`, and those left out: `no_cwd`, `nested`, `scratch`, `unnamed`), repo's
  `commit` line, and `lines`, every line the command prints.
- `SUBCONSCIOUS_ENV`: the name of the variable a launch stamps with the session's
  subconscious mode, which the launcher's `subconscious` row reads here.

A search only reads: it never takes the lock an ingest writes under, and a rebuild that
switches the index under it leaves the old one for it to read to the end.

## In the Claude apps

With its `connector` and `secrets` extras, memory serves two tools to the Claude apps
through the connector, Moxi's public MCP host: `search_memory`, which only reads, and
`recall`, a chat's subconscious:

```sh
moxi install memory --with connector,secrets
```

That installs `moxi-memory[connector,secrets]`. The `connector` extra brings the host
and python-stdnum, the validators secrets' personal-data set runs with. secrets itself is
one of memory's dependencies, so with `connector` alone the tool redacts with every chat
set; the `secrets` extra names the personal-data set and adds nothing more. While secrets
or one of its chat sets can't run (python-stdnum removed, say), the tool refuses
`redaction-off` and the `memory redaction` row of `moxi doctor connector` says why.

**`search_memory`** searches past sessions in memory's index. Inputs: `words` (required,
1 to 500 characters, cut into at most 64 tokens as `moxi memory search` cuts them),
`project` (a project label), `since` (what `--since` reads: an age such as `7d` or
`12h`, a time as the tool's text shows one, a day, or an ISO 8601 time),
`harness` (`claude`, `codex` or `opencode`), `results`, `subagents`, `scratch` and
`forks` (each off by default, as the flags of `moxi memory search`), and `limit` (1 to 20, default 8).
Each hit gives `session` (the main session's id, which `read_session` opens), `agent`
(the subagent's id, or null), `harness`, `at` as ISO 8601 with the shown zone's offset,
`project`, `kind` (`user`,
`assistant`, `tool` or `result`), `writer`, `failed`, `snippet` and `every_word` (whether
it holds every word). Beside the hits,
`rows` counts the rows the search looked through after its filters, whatever the words;
`notes` holds memory's lines for an incomplete answer (the index still filling, a rebuild
running, archive folders not read whole); `cut` says the search stopped at its time
limit; and `widened` says any-word hits were added to fill the list. The text part, which
the person reads through their chat, gives each hit's time as `moxi memory search` does,
in the zone and clock of Moxi's time settings; `at` uses ISO 8601 with that zone's offset
for the agent to pass on.

**Rows record their writer.** Each row memory stores names who wrote it, from sessions'
`writer`: `person` (typed at the prompt), `model` (the model's own turn or tool call),
`unknown` (a user message whose harness doesn't say who submitted it), or the kind of
message something else wrote, such as `summary`. A row stored before memory recorded
writers has none, and the tool never returns it. One `moxi memory reindex` writes every
row again with its writer, except the rows of a session the rebuild keeps without reading
it. A session in a folder that didn't answer the reindex (an archive folder offline, a
read error) waits on that folder: the reindex tries the folder once more before it ends,
and every later ingest walk reads the session again until it reads cleanly, which gives
its rows their writer. Until then the chat doesn't find them.

**A compressed Codex rollout is never found.** Codex can compress a rollout to
`.jsonl.zst`, and sessions can't read that. memory keeps the rows it read before the
rollout was compressed, but they record no writer, and no reindex or walk can give them
one, so `search_memory` never finds that session. `moxi memory search` at the machine
still does.

An index from before the writer column is migrated the next time memory writes to it,
and the tool refuses `index-unreadable` until then.

**What it returns.** Only what `read_session` would show as text: a row whose writer is
the person or the model, `unknown` with a text that opens neither with `<` and a letter
nor with a redaction placeholder, or a delivered message. A text that opens with one of
sessions' output wrappers (`<task-notification>`, `<local-command-stdout>`,
`<system-reminder>` and the rest) is never a hit unless the row is a delivered one, and
a `harness` or `summary` row never is. These are clauses of the search itself, so a
hidden row takes no place and changes no count. Leading spaces, no-break spaces and
invisible characters don't hide a wrapper.

A delivered message is what a plugin (comms mail among them), a channel, another
session or a background task put into the session: writer `hook`, `channel`, `peer`,
`coordinator` or `task`. It is a hit exactly when `moxi memory search` would return it.
Its writer comes from its line's own origin, so the wrapper and tag tests, which judge a
row whose writer is unsure, don't apply: a background task's notice opens with
`<task-notification>` and is still found. Its text is redacted, windowed and ranked
like every row's, the hit's `writer` names who delivered it, and its line in the text
part reads `delivered by hook` (or the other writer) where a typed row's reads `user`.
With `results`, the ends of tool results are searched too, each a `result` hit with no
writer.

**How it picks and ranks.** The tool doesn't take `moxi memory search`'s ranking, which
is computed over the stored text and so over what the chat redaction hides. It reads the
newest 500 rows holding every word, newest first, and puts each through the chat
redaction. A row stays only when every word still matches its redacted text. The rows
that stay are ranked by BM25 over their redacted text, a tie going to the newer. When
fewer than `limit` stay, the tool does the same with the newest 500 rows holding any
word, ranks that window on its own, and fills the list without repeating a row. The
every-word hits come first. Where the any-word hits begin, the text answer says `fewer
than N hits had every word; the rest have any word`, with `N` as the limit. With no
every-word hit, the list is the any-word one and the line is absent. A one-word query
uses one window. So a word that sits only inside a redacted value neither makes a hit
nor moves one, and which hits come back, their order and the counts are the same whether
a guessed value is in a hidden span or in no row. What it costs: an older row holding
only some of the words, past the newest 500 that do, isn't found; `moxi memory search`
at the machine finds it.

**Snippets.** Each row's text goes through three steps, in order. memory stored long
texts cut, redacted only with its own `redact.sets`, so the text within 64 characters of
a stored cut, widened to the next whitespace, shows as `[REDACTED:cut-edge]`: a secret
the cut split could leave a part no rule matches. Then the whole text goes through the
chat redaction. Between its two passes it makes each run of spaces, tabs and newlines one
space, then cuts each local path to its last segment and shows each loopback address as
`local`, as `read_session` does (sessions' `cut_local`): `/home/you/notes/x.md` shows as
`x.md`, `http://localhost:8080/api` as `local`. So its last pass sees the text as the
snippet shows it: a key and a value blank lines apart, which one space would join, are
redacted. Then the snippet is taken from the redacted text around the words, at most 64
tokens and 300 characters, cut at a space, with `…` where it leaves text out and no marks
around the words. Nothing else changes it. The words must match the text after the cut,
so a row whose only match for a word was inside a path (`zircon` in
`/home/you/zircon/run.sh`) is dropped, as a row whose word sat only in a redacted value
is.

**Redaction.** Every string an answer holds goes through secrets' `chat_redact`, which
redacts with its chat sets (`credentials`, `broad` and `personal-data`) in strict mode,
with the path cut between its two passes: snippets, project labels, notes, and an id
that isn't in a session id's shape. Session
ids, harness names, kinds, writers, times, counts and flags go as they are. The text part
joins a hit's project label and snippet into a line, so it goes through `chat_redact`
again whole: a label such as `keycloak` before `user: <value>` makes a keyed shape that
neither piece held. A row that
comes back unscanned is dropped. The tool also refuses `redaction-off` while memory's own
`redact.sets` lacks `credentials` or `broad`, since a stored cut could then split one of
their values where the cut-edge step can't see it.

**Limits and refusals.** The search stops 16 seconds after the call began, ranks what it
has and says `cut`. At most two calls of the tool run at once; a third waits up to 5
seconds and then refuses `busy`, and a call still running at 20 seconds refuses
`timeout`. Refusals: `no-index` (run `moxi memory reindex` at the machine),
`index-unreadable`, `bad-since`, `redaction-off`, `no-sessions` (the sessions installed
is missing, broken or too old to say who wrote each message; the `memory search` row
says which), `busy`, `timeout`, and `not-started` for a call before the host has
started the provider, which the host never makes.

**Status.** `moxi connector status` and `moxi doctor connector` show a `memory search`
row (the index's generation and rows, with a warning while it fills, at an old schema,
with rows that record no writer that `moxi memory reindex` would give one, which it
advises, or with sessions waiting on a folder that didn't answer, which it says each
walk reads again; the rows of compressed Codex rollouts are counted on a line of their
own that warns of nothing and advises no reindex, since none would help; and a failure
when the index or memory's sets can't be used)
and a `memory redaction` row (whether the chat sets load, and secrets' engine).

**The call log** records `words` (how many), `hits`, `hits_dropped` (rows whose words
matched only text the redaction hid or a path the cut shortened), `unscanned`, `redactions`, `cut` and `refusal`. It
never holds the words searched for, text read or a session id.

**`recall`** gives a chat the subconscious ("In a chat" under "The subconscious"). The
chat calls it at the start of every turn. Inputs: `conversation` (required: a label the
chat makes up once per conversation, from its topic and the time, 8 to 40 lowercase
letters, digits and hyphens, such as `kiosk-approver-1530`), `words` (what the user just
said, up to 4000 characters; left out or empty, the call only collects) and `context`
(what the conversation is about now, up to 4000 characters). The server can't tell two
chats apart, so two chats share pieces only when both make up the same label.

It answers `pieces`, each piece not handed over before, oldest first: `id`
(`<recall>:<round>`), `for_words` (the head of the words it answers), `age_s`, `stale`
and `text`. A piece is `stale` when a later call of the conversation carried words
before the call that hands it: it answers something said before the user's last words,
and the text part says "earlier:" before it. Beside the pieces: `started` (the new
recall's id, or null), `skipped` (why none started: `no-words`, `no-keyword`, `off`,
`busy`, `no-launcher`, `no-harness`, `refused` or `fence`), `running` (the conversation's recalls
still running) and `notes`. A recall the call starts has no piece in that answer; its
pieces come at later calls.

A piece is handed once: when the answer is written, its pieces are marked handed; when
it isn't, they wait for the next call. A line handed in the conversation in the last six
hours is cut from later pieces and told to later recalls as already had. A piece not
handed within `subconscious.chat.drop_after_s` is dropped. At most 20 pieces go in one
answer; `notes` says how many more wait.

Every piece, its words and each note go through secrets' `chat_redact` with sessions'
path cut between its passes, as `search_memory`'s strings do, so no local path or
loopback address leaves; the text part, which joins them, is redacted again whole. A
piece that comes back unscanned is held back with a note and tried again at the next
call, and so is every piece while the sessions installed can't cut paths. It refuses `bad-input`, `not-started`, `redaction-off` and `config`
(memory's config can't be read), collecting and starting nothing; a recall that can't
start is never a refusal. The tool is listed whether the chat recall is on or off, and
each call reads `subconscious.chat.enabled` afresh, so turning it on needs no restart.

It returns at once. Its calls run under a limit of their own, so a slow `search_memory`
never delays one: two at once, a third waiting up to 5 seconds, each ended at 20
seconds. Inside that, a call's own work has 5 seconds from its start, and every lock it
waits for takes at most what is left: a conversation busy past it collects nothing and
says so, and a start past it is `skipped: busy`. Its status row, `memory recall`, says
whether it is on, why no recall can start, and how many opened today (since midnight in
the zone of Moxi's time setting). The call log
records `pieces`, `held_back`, `waiting`, `started`, `skipped`, `running`, `redactions`
and `refusal`, never the words, the context or the label.

What a chat that reads these tools can do with what it read, and what redaction doesn't
catch, is in the connector's
[docs/security.md](https://github.com/CodeManEthan/moxi/blob/moxi-memory-v0.1.1/packages/connector/docs/security.md).
Read it before you turn the tools on.

## Install

Linux, Python 3.12 or later with an `sqlite3` module that has FTS5, and
[uv](https://docs.astral.sh/uv/).

```sh
uv tool install moxi
moxi install memory
```

The first line installs `moxi`, Moxi's core, which provides the `moxi` command; the second
adds memory with turns, sessions and secrets and runs its setup. The repository's README,
at [CodeManEthan/moxi](https://github.com/CodeManEthan/moxi), covers the `moxi` command
and lists the other modules. A session reaches memory through turns, so a harness needs
turns' own setup: see
[turns' README](https://github.com/CodeManEthan/moxi/tree/main/packages/turns).

## Dependencies

`moxi`, Moxi's core; `moxi-turns`, which calls the start line, the lists, the reminder and
the ingest trigger; `moxi-sessions`, through which memory reads every transcript and each
harness's retention, and whose `moxi sessions read` opens a session; and `moxi-secrets`,
the redaction sets. The extras `comms`, `launcher`, `notes` and `repo` add the four links
above. The extra
`connector` adds `moxi-connector`, the public MCP host, and python-stdnum, which
secrets' personal-data set runs with, and serves `search_memory` ("In the Claude apps").
The extra `secrets` names that set, `moxi-secrets[personal-data]`, and adds nothing
`connector` doesn't. memory parses no harness's transcript format itself.

## License

MIT. See [LICENSE](https://github.com/CodeManEthan/moxi/blob/moxi-memory-v0.1.1/packages/memory/LICENSE).
