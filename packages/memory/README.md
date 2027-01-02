# moxi-memory

Moxi's memory module lets an agent search its past sessions. It keeps a keyword index of
the transcripts Claude Code, Codex, OpenCode, Pi, Grok Build, Muse Code, Antigravity and
GitHub Copilot CLI write, and of chats in sessions' upload store. It tells each session
at startup that search is available.

1. **It indexes what was written in each session.** The messages a person or an agent
   wrote and every tool call, with the end of each tool result in a second tier you search
   only when you ask. Every text is redacted with secrets' pattern sets before it is
   stored.
2. **It searches with stemming.** `moxi memory search "flaky render test"` finds `renders`
   and `tests` too, ranks the hits by BM25 and names the command that opens the session
   around each hit's time.
3. **It speaks at session start.** Through turns, each session gets one line saying the
   search exists, the agent's own last sessions with a line on each (or, for a session
   with no name, the project's), and a one-line reminder at each prompt.
4. **It keeps up as sessions run.** An ended turn and an ending session each start a
   background read of that session's new lines, and a catch-up walk picks up what no
   trigger saw.
5. **It can recall for the agent.** A child preset of your own can give a fork memory's
   recall brief, which searches past sessions and notes for a prompt or topic. memory
   ships the `chat-recall` child preset for the connector's `recall` tool in the Claude
   apps. Both run through the launcher.

It writes nothing to a transcript, and its index holds nothing the transcripts can't give
back: it can be deleted and built again from them.

```sh
moxi install memory
moxi memory search "why the widget renders twice"
moxi memory list
moxi memory status
moxi doctor memory
```

A new install starts reading your past sessions in the background, even with nobody at
the keyboard. Use `moxi memory status` to see how far it has got. To keep old sessions
out from the start, run `moxi install memory --set ingest.old_sessions=false`. To stop
reading them later, run `moxi memory old-sessions disable`.

## Commands

| Command | Does |
|---|---|
| `moxi memory search WORDS [--project P] [--since TIME] [--harness H] [--results] [--subagents] [--scratch] [--forks] [--limit N] [--json]` | search past sessions, best match first (below) |
| `moxi memory list [--agent NAME \| --project LABEL] [--limit N] [--json]` | list your own past sessions, newest first, or another agent's or a project's (below) |
| `moxi memory weigh [TEXT] [--project P] [--session ID] [--scratch] [--forks] [--subagents] [--json]` | print the short memory note for a prompt (below) |
| `moxi memory ingest [--all]` | ask for a catch-up walk in the background, or with `--all` a read of every transcript from its start, and return at once |
| `moxi memory reindex [--relabel]` | ask for a rebuild of the index in the background, and return at once (below) |
| `moxi memory old-sessions enable` | read sessions from before memory was set up too, starting in the background now (below) |
| `moxi memory old-sessions disable [--remove]` | leave sessions from before memory was set up out from now on; what was read stays, unless `--remove` takes it out too (below) |
| `moxi memory old-sessions remove [--yes]` | once they are off, take what was read of them out of memory (below) |
| `moxi memory auto-memory disable` | turn Claude Code's own auto memory off, by setting `autoMemoryEnabled` to false in its settings file (Setup, below) |
| `moxi memory auto-memory enable` | turn Claude Code's auto memory back on (Setup, below) |
| `moxi memory status [--json]` | print the index's state (below) |
| `moxi memory export [--root DIR] [--to DIR] [--no-push]` | write one project's past sessions, redacted again, to its export folder, and commit and push it (below) |
| `moxi memory import DIR` | build the index from a project's export instead of from transcripts (below) |
| `moxi memory snapshot add NAME --at TIME [--prompt-file FILE] [--markers FILE]... [--sweep-transcripts] [--exclude-session ID]... [--keep-session ID]... [--cut-session ID]... [--exclude-notes GLOB]... [--keep-notes PATH]... [--notes-dir DIR]... [--repo-dir DIR]... [--like NAME] [--replace]` | cut a memory snapshot: a frozen, read-only copy of what recall reads, as it stood just before TIME (below) |
| `moxi memory snapshot check NAME --session ID... [--prompt-file FILE]` | after a run of a seat on the snapshot, flag what reached its agents from outside the snapshot (below) |
| `moxi memory snapshot list` | list the memory snapshots, each with its runs and the transcript files that no longer check out (below) |
| `moxi memory snapshot probe` | inside a sandboxed seat, show that its OS sandbox hides the live places and lets the run's own copy be read and written (below) |
| `moxi memory snapshot show NAME` | show what one memory snapshot holds and left out (below) |
| `moxi memory snapshot remove NAME [--force]` | remove a memory snapshot's folder with its runs (below) |

Exit codes: 0 a search that ran, with or without a hit, a list that was read, an ingest or
rebuild asked for, a status with an index, old sessions turned on or off, and an export or
import done; 1 no index, or
one that can't be read, no session table to list from, or one that can't be read, an agent
name that didn't come in time, an export or import refused, an export whose commit or push
failed, an ingest or reindex while the index came from an export or before memory was set
up, a reindex that would lose old sessions from an index it can't read (Old sessions, below),
old sessions turned on whose read couldn't be started, and a removal of old sessions that
couldn't be started, or needs `--yes`; 2 bad arguments, a
setting memory can't use, or a list asked for with no option where comms gives no name and
the folder is in no project; 3 a snapshot cut refused.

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

- `--project P`: only sessions whose project label is P (below). A session's label is
  the one memory's session table holds for it, so a session whose label changed (a
  `reindex --relabel`, or a cloud copy whose folder changed) is found whole under its new
  label, also for the rows read before; a row's own label counts only for a session the
  table doesn't know or holds without a label.
- `--since TIME`: only rows at or after TIME: an age (`30m`, `12h`, `7d`, `2w`); a time
  as Moxi shows one, in either clock (`2026-11-06 7:12 PM`, `2026-11-06 19:12`, `Nov 4
  19:12`, `today 4:27 PM`), so a time search or `status` printed pastes back; a day
  (`2026-11-06`, `Nov 5`, `today`), from its start; ISO 8601 (`2026-11-06T14:03:22Z`); or
  epoch seconds. A time or day with no zone is read in the zone of Moxi's time setting
  (`time.zone`). A weekday with no date, such as `Wed 23:58`, is refused: give the date.
  A bare number of four digits or fewer, such as `2026`, is refused rather than read as a
  moment in 1970; give `2026-01-01` for a year.
- `--harness H`: search `antigravity`, `chat`, `claude`, `codex`, `copilot`, `grok`,
  `muse`, `opencode` or `pi`. Use `chat` for uploaded chats.
- `--results`: search the ends of tool results too.
- `--subagents`: search subagent sessions too, which are indexed only while
  `index.include_subagents` is on.
- `--scratch`: search sessions launched as scratch too (below).
- `--forks`: search sessions launched as forks or as child presets too (below).
- `--limit N`: how many hits, 10 by default.

Each hit is two lines: its number, harness (with `cowork`, `uploaded` or `cloud` after it
for a hit from a Cowork session, an uploaded one or a pulled cloud copy), session id, time (to the minute, in the
zone and clock of Moxi's time settings, `time.zone` and `time.clock`), project label and what the row is (`user`, `assistant`, `tool`, or `result` for the end
of a tool result, with `failed` when the tool failed and `subagent <id>` on a subagent's
row; a delivered message shows who delivered it in place of `user`: `hook` for a plugin's,
comms mail among them, or `channel`, `peer`, `coordinator` or `task`), then the matching part of the text with each match marked `«...»`. Under the hits
is one command that opens the first hit's session around its time:

```text
moxi sessions read <session> --around 2026-11-06T14:03:22Z
```

For a hit of any other harness it adds `--harness` with that harness's name, such as
`--harness codex`. `moxi
sessions read` is the sessions module's command; memory has no command of its own that
shows a session.

With no hit, search prints `no match in N rows`, where N counts the rows its filters let
it look through, and exits 0. A search that ran adds one line for each state it can see
that leaves its answer incomplete:

```text
Memory hasn't finished reading your past sessions (812 of 17012 so far), so some may be missing.
rebuild running since 2026-11-06 14:03; sessions since then are not in these results
```

The first shows until memory finishes its first read. It says how far the read has got
once memory has a source count, or names a live folder it couldn't list. With old
sessions off it describes the read of newer sessions, and a search with no hits also
says which sessions are left out of new reads. The second
shows while a rebuild runs: a search reads the index from before it. A third, `N
transcript folders not read yet: sessions there are not in these results`, shows while an
archive folder (below) has never been listed whole by a walk it answered. A folder a walk
has read before that doesn't answer now is not named on every search, since only what it
gained since is missing; `status` and the doctor name it.

With no index, search exits 1 and tells you how to start reading with
`moxi memory ingest`, or how to set memory up with `moxi install memory --setup-only`.
It names the export to import again if the imported index is gone. If the index can't
be read, search reports the problem on stderr and exits 1. When the index reads but
memory's state store (`state.db`,
which holds the session table) doesn't, search exits 1 the same way and names that file;
a rebuild doesn't repair it.

`--json` prints one object: `tokens`, `rows`, `hits` (each with `harness`, `held_in` (the
kind of folder its session was read from: `live`, `cowork`, `cloud`, `uploaded` or
`archive`), `is_cloud` (true for a hit from a pulled cloud copy), `session_id`,
`agent_id`, `time` in epoch seconds, `at` in UTC ISO 8601, `project`, `kind`, `writer`
(the row's writer, `person`, `model`, `hook` and so on, or null for a result's end),
`tier` (`1`, `2` or `"subagent"`), `failed`, `snippet`, `score`, `every_word` (whether the
row holds every word; false on a row added to fill the list) and `read_command`, the
command that opens its session), `widened` (true when rows with only some of the words
were added), `filling` (`{"sources_read", "listed"}` or null), `rebuild_started_at`
(the rebuild's start in epoch seconds, or null), `top_read_command` (the first hit's
`read_command`), `notes` (the incomplete-answer lines), and `old_sessions` (below). With no
index it prints `error` (`missing` or `unreadable`), `message` and `old_sessions`, and
exits 1.

### List your own sessions

`moxi memory list` prints the past sessions run under your agent name, newest first, 20 of
them unless `--limit` says another number:

```text
$ moxi memory list --limit 2
2026-12-24 11:56 PM  claude  <session id>  Moved the checkout form to the new layout; tests pass, copy is still open.
2026-12-24 6:50 PM   codex   <session id>
the newest 2 of 43 (--limit for more)
```

Each row ends with the line sessions keeps for that session where there is one, in your
own list, with `--agent` and with `--project` alike: the line `About this session:` that
an agent's handoff holds, kept by sessions. The lines are waited for 0.25 seconds at most;
a line that is missing, late or can't be read leaves its row without one.

- **Your own** means your comms name (with its `@scope` when it has one), whatever the
  folder, project or harness. `/clear` and a relaunch start a new session under the same
  name, so the one before is in the list. The session you are in is left out where comms
  knows its id.
- `--agent NAME` lists another agent's sessions, or yours from a shell outside your session.
  `--project LABEL` lists a project's (its label, as `search --project` takes it), each
  with the agent that ran it, or `-`. Both list every session they find, the one you are
  in too.
- Where comms gives no name for the session, you get the sessions of the project the
  command runs in, and a first line says so. That is a session with no name or a machine
  without comms, and also a session whose comms is offline: it still has its name, and
  `--agent NAME` lists its sessions meanwhile. With no project either, the command names
  the two options and exits 2.
- comms is waited for 0.75 seconds at most, loading it included. A name that comes later
  is not taken for no name: the command says it was late and exits 1; run it again or give
  `--agent`.
- Subagents, scratch and fork launches, and sessions memory hasn't read a model answer of
  yet are left out, as in the start lists.
- The last line counts the sessions up to 1000, or up to one past `--limit` when that is
  more: `the newest 20 of 1000 or more`.
- `--json` prints one object: `agent`, `project`, `sessions` (each `harness`, `session_id`,
  `time`, `at`, `agent` and `description`, the session's line or null), `total`,
  `is_total_capped` (true when the count stopped at its cap) and `notes`. A list that
  can't be given prints `error` and `message`.

It reads memory's session table and sessions' kept lines alone, never a transcript or the
index, so it answers
within a second on a history of 200,000 sessions. When comms doesn't give your name, or
the id of the session you are in, in time, it takes longer, up to about a second and a
half. The first call after an install or update can say that your name came too late: run
it once more and it gives the list. `moxi sessions read <session>` opens a listed one.

### Weigh a prompt

`moxi memory weigh TEXT` shows which searchable parts of a prompt came up in past
sessions, how many sessions held them, when they last appeared, and the two closest
sessions worth opening. The count is context, not a decision about what matters. Leave
TEXT out, or give `-`, to read standard input as UTF-8; undecodable bytes are replaced.
Empty input exits 2.

By default it counts every project and leaves out scratch, fork and child sessions and
subagent rows. `--project P` limits it to project label P; `--scratch`, `--forks` and
`--subagents` include those rows, with the same meaning as search. `--session ID` leaves
that session out, so a prompt already indexed does not count itself.

A single word seen in 50 or more past sessions is shown as common, not as history. A
topic word that common is named only inside a phrase; a phrase is shown as common at 200
sessions. The common line gives the number of common parts without presenting those
counts as useful history. At most five parts with history, four new units and two closest
sessions are shown.

The packaged English glue list keeps function words and common filler out of parts. Set
`weigh.glue` to a UTF-8 file with one word per line to replace it; `#` starts a comment
line. An empty setting uses the packaged list. A replacement that cannot be read exits 1
and names the file.

`--json` prints one object with `note`; `parts` (`text`, `sessions`, `last_at`); `new`
(`text`, `sessions`); `common` and `common_at_least`; `uncounted` and `partial`;
`closest` (`session_id`, `harness`, `around`, `read_command`); `weighed_tokens`;
`elapsed_ms`; and `notes`. Times are UTC ISO 8601. With an incomplete index, the note
calls no part new and the same incomplete-index lines follow it in human output.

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

With old sessions off (below), both first say from when on sessions are read. Before memory
was set up they start nothing, and name the command that sets it up.

`moxi memory reindex` builds a new index from every transcript in every folder that
answers. Before it asks it says that a rebuild drops a session only when its transcript is
gone from every folder of its harness and every one of those folders answered the
rebuild, and that those sessions stay searchable until the rebuild ends. It names each
folder that didn't answer the last run, and why, whose harness's sessions will be kept if
it still doesn't answer; each folder walked before that sessions' config no longer
names, whose sessions will leave unless another folder holds them or old sessions are off
(a misspelt archive key shows here); and each folder the last rebuild didn't read, with the advice to run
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
`reindex` drops what a rebuild drops. While old sessions are to be taken out (Old sessions,
below), it says that those go and which rows of a source it can't read stay. Whether a
rebuild is a version rebuild is decided when it runs, so a `reindex` typed while another
rebuild is going, or is asked for and hasn't begun, makes none of those promises: it says
that the other comes first, and that if this one runs after it, it drops what a rebuild
drops. The version rebuild is described under Redaction.

### Old sessions

Old sessions are those from before memory was set up on this machine. memory reads them
unless you turn them off; new sessions are read either way.

```sh
moxi memory old-sessions disable
moxi memory old-sessions enable
moxi memory old-sessions remove
```

**The date.** memory records when its setup first ran and never moves that date: a rebuild,
an update and a deleted index keep it. On a machine where memory was in use before it
recorded the date, it is the day of the update that brought it.

**`disable`** leaves out every line written before that date, whatever starts a read: an
ended session, the timer, `ingest --all`, `reindex`. A session that crosses the date is
read from it on. A read of old sessions that is running stops by itself, as a rule within
seconds; a rebuild that is running is dropped, and the index in use stays. What was read
earlier stays and can still be searched, and `disable` says how many sessions that is.

**`remove`** takes what was read of old sessions out of memory. It works only while they are
off; `disable --remove` turns them off and takes them out. Your session files stay as they
are. It first says how many sessions hold something old, and how many of those have no file
memory can read now (it is gone, compressed, or in a folder that doesn't answer or that
memory may not open), so that `enable` couldn't bring them back while that is so. Then it
asks. Where no person is at a terminal it needs `--yes`. The names and folders in the list
of sessions go too, also of an old session the index holds nothing of.

It builds a new index in the background from your newer sessions and switches to it. Until
then a search still finds the old ones, and `moxi memory status` shows how far it is. If the
work is cut off, it is done again after the next session ends. `enable` before it is done
calls it off, and so does an import. If memory finds damage in the index when it counts
what would go or during the rebuild, it stops and says how to build the index anew.
Until it is done, `moxi memory reindex` builds no index
of its own, which would drop the newer sessions whose files are gone: this one answers it, and
derives the labels again where you gave `--relabel`.

- **Newer sessions generally stay,** even when their files are gone. A session that crosses
  the date keeps its lines from the date on. If your memory settings leave out a harness,
  the rebuild can take out all of its indexed sessions. The question names the harness,
  how many sessions go in full and how many have no file memory can read.
- **A Codex fork that can hold copied turns** goes in full if it descends from an older
  thread or memory can't read or find an ancestor. The question doesn't count these.
  A fork that only points to its history is judged by the dates on its own turns.
- **A Codex session without a file it can read** can lose newer lines as well: Codex gives a
  line copied into a fork the time of the copy, so memory goes by the time in its turn's id,
  and a line whose turn has none goes. The question says how many newer sessions that is.
- **Memory snapshots and exports** keep what they hold. The command names each snapshot, and
  each export folder in config `export.dirs`, that still holds old sessions.
- **The old index's file** is deleted at the switch. While a program has it open it stays on
  the disk until the next read after that.

**`enable`** starts a walk in the background that reads everything left out. Setting
`ingest.old_sessions` with `moxi config set` turns the same switch, but starts nothing: the
next walk reads them.

**An update** keeps the setting you chose. If you left it at the default and no read of
old sessions had begun, setup turns them off and says how to turn them on. A read that
had already begun can continue.

**What counts as old.** A line goes by its own time, and a line with no time by the start
of its session. A copy is as old as what it was copied from, so while old sessions are off:

- If a Codex fork can hold copied turns, memory leaves out the whole fork when an ancestor
  is old, missing or unreadable. If the fork only points to its history, memory uses the
  dates on its own turns.
- A tool call that an OpenCode fork copied counts as old when the message it stands in is.

`enable` reads all of these.

**A rebuild with old sessions off** reads the sessions from the date on and keeps what the
index holds from before it, whether or not the transcript is still there, unless you asked
for it to be taken out (`remove`, above). A newer session
whose transcript is gone leaves, as in any rebuild. An import brings the sessions its export
holds, old ones too.

Such a rebuild never replaces an index that it can't read, since what that index holds of
old sessions would be lost:

- **Locked, busy or not yours to open.** `reindex` starts nothing, says why and exits 1. A
  rebuild that is running already stops, reads what changed into the index in use where that
  one still takes it, and is tried again after each later ingest.
- **Written by a newer memory,** when you went back to an older one. `reindex` starts nothing
  here either, and this memory reads no new session into that index. Update memory again
  (`moxi install memory`). Or run `moxi memory old-sessions enable`, then `moxi memory
  reindex`, which reads every transcript there is; a session whose transcript is gone leaves.
- **Damaged, or no index at all.** There is nothing to keep, so the rebuild replaces it, and
  `reindex` says that what memory held from before the date goes with it. `enable` reads again
  what still has a file.

### Status

`moxi memory status` prints the index's generation and tokenizer; rows per tier and
harness; sources read, and those not read (compressed Codex rollouts); the time a source
was last read and each harness's last walk; the backlog, the sources changed since the
last walk; an `old sessions` line with progress, the cutoff when they are off, or the
state of a removal; whether a rebuild is running, since
when and its process id; a request waiting for the writer lock (walk, full read, rebuild
or relabel) and when it was asked; what the last rebuild dropped and kept; each folder
that needs saying (one that didn't answer the last run, with why and since when, an
archive folder not listed whole yet, one the last rebuild didn't read, and one sessions'
config no longer names); and the session table's
count by launch kind and by whether a session has an identity, or that memory's state
store, which holds the session table, can't be read (the index line is apart from it).
It also says whether the prompt note covers every session, a number of identities or
none, then gives the last seven days' notes shown, partial notes, reminders sent instead
by reason and median elapsed milliseconds; `--json` carries the same fields in
`prompt_note`.
For an index made before memory kept delivered messages (below), a `delivered messages:`
line says it holds none for the sessions it had read and names `moxi memory reindex`;
`--json` gives `keeps_delivered` false. An index built by `moxi memory import` adds an
`imported:` line naming the export folder (`imported_from` in `--json`). With no index, or one that can't be read, it says so, still prints the rebuild and session lines, names `moxi memory
reindex` when a rebuild can help, and exits 1. `--json` prints one object. Search and
status include `old_sessions` with `state` (`read`, `reading`, or `off`) and `before`
(the cutoff in epoch seconds or null). Status adds `old_sessions.kept` for the sessions
read earlier that are still searchable while old sessions are off.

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
too): the export refuses one, so it never goes to the project's own repo. With the
push on, it also refuses a push address of the folder's `origin` that is an address of
the project's own repo. The https form and the ssh form of one address are the same,
and so are a trailing slash, a trailing `.git` and another case of its letters. A public
repo is refused too: an
address that reads with no credentials. The refusal names the address without its
credentials. A local path is pushed as before.

With the push on, the export also pushes nothing while one of these isn't known: whether
a remote host's address reads with no credentials, whether the export folder is in a work
tree of the project's repo, where its `origin` pushes to, or which addresses the project's
remotes have. That is so when the host could not be asked, or when git gives no answer or
refuses to read a folder. The files are written, nothing is committed, the line says why
in git's words, the exit code is 1, and the next export asks again. `--no-push` writes the
files and asks nothing about `origin`. With it, or without repo, the export goes on and a
line says what git couldn't say.

Which sessions:

- Only a session whose recorded working folder is the root or inside it. A project label
  never picks sessions, so two projects that share a folder name never share an export.
  memory records each session's folder when it reads the session; a session read before
  memory recorded it has none, is left out and counted, and `moxi memory reindex` records
  it. A session that ran in a linked worktree of the root's repo counts as inside, also
  after the worktree is removed. A pulled cloud copy's folder is the checkout of its
  repository on this machine that sessions placed it in, so a copy placed inside the root
  is taken as the project's local sessions are; one with no folder is left out.
- A session in a nested project goes to the nearest root: one inside another root of
  `export.dirs`, or inside a git work tree nested in this root, is left out and counted.
- A session launched as scratch or child (a child preset's launch) is left out, as
  default search leaves it out.
- A session launched as a fork holds a copy of its parent's turns, which keep the parent's
  times, so it gives only its own turns: the rows whose time is at or after the moment the
  launcher wrote the fork's first launch row (a resumed fork keeps that first moment).
  The launcher gives that moment (`fork_points`, moxi-launcher 0.1.5 or later). Without the launcher, with an older one, or for a fork it no longer
  knows, the fork is left out whole and counted, and the export goes on. A fork made by
  hand inside a harness has no launch row and is exported whole, as any session.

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
line is repo's. `--no-push` writes the files only and does not ask where `origin`
points. Without repo, the export writes the files and says to commit and push them,
except when `origin` is an address of the project's own repo, which is refused before
anything is written. The export repo gets no notes gate. Where notes
and repo are both installed you can add notes' gates to it as to any repo, with `moxi repo
git-hooks add <folder> <piece>`, naming the pieces `moxi repo git-hooks available` lists.

`moxi memory import DIR`, on the machine that should search the export, builds the index
from the export folder instead of from transcripts and switches to it, under the writer
lock as a rebuild does. It refuses an export whose format it doesn't read, or whose rows
were stored or redacted under a newer secrets `redact`; a line it can't read stops it and
leaves the index as it was. It sets `import.from` to the folder, and while that is set
memory reads no transcripts there: the ingest child does nothing whatever starts it, and
`moxi memory ingest` and `reindex` say why and exit 1; `moxi memory old-sessions enable` and
`disable` set the switch and start nothing. Search, the start lists, status and
the doctor work on the imported index as on any. `moxi config unset memory import.from`
turns ingest back on; `moxi memory reindex` then builds the index from the machine's own
transcripts, those from before memory was set up only with old sessions on.

Export, import, ingest, search and the doctor run on Linux, macOS and Windows.

### Memory snapshots

A memory snapshot is a frozen copy of what recall reads, as it stood just before a moment:
for a hand test whose prompt the sessions after that moment have already seen, a
snapshot cut before the prompt was first planned lets a test session find the answer
only by digging back on its own. It is cut once per prompt and read by any number of
runs.

```sh
moxi memory snapshot add p5 --at "2026-12-09 14:02" --prompt-file ~/tests/p5.md \
    --keep-session 0190b000-0000-7000-8000-00000000a001
```

Everything dated before `--at` is kept and everything at or after it left out. Set it at
or before the first record you know of that planned or discussed the test, not at the
prompt's own time. The snapshot is a folder in the `snapshots` folder of memory's data
folder, named by a random id; its name is kept in its manifest. It holds:

- a trimmed copy of the index: the rows and tool-result tails dated before the moment,
  of the sessions the snapshot keeps, with the text the trims took out purged from the
  file, so no byte of it holds that text;
- `sessions.jsonl`, a list of the transcript files as they stood (sessions' cut list),
  each with the byte it is read to: Claude Code, Codex and Pi only, since their sessions are append-only
  files with a time on each record. A record dated before the moment that sits after a
  later-dated line is left out, from the list and the index alike;
- the session table and the recall log as they stood, with the queues emptied;
- each notes folder as it stood: from the last commit before the moment for a folder in
  a git work tree, else the files last changed before it. The notes root always; another
  folder only when `--notes-dir` or `snapshot.notes_dirs` names it;
- each repo named by `--repo-dir` or `snapshot.repo_dirs`, cloned through git and cut to
  its last commit before the moment. The commit is the first one, walking first parents
  from that folder's own HEAD, whose committer date is before the moment: a linked
  worktree's HEAD, or a detached HEAD as it stands. The clone keeps that one branch, or
  a detached HEAD, and no remote, reflog or later commit. This needs the repo extra;
  without it a named repo is refused;
- copies of memory's, sessions' and notes' config, pointed at the frozen parts and
  written from the values alone, so they carry none of your comments. Memory's copy
  leaves out `snapshot.exclude_notes`, `snapshot.marker_files`,
  `snapshot.notes_dirs` and `snapshot.repo_dirs`, so they read empty in a seat and
  `moxi config memory show` there names none of your hand-test folders or files;
- `snapshot.toml`, the manifest, and `excluded.jsonl`, what was left out and why. Neither
  holds any record's text.

The cut runs no ingest and writes nothing in the live index, state, notes or config. It
refuses until the live index has read everything before the moment: each folder answered
by a walk that started after it, nothing to read again and nothing waiting. A named repo
is refused, and nothing is written, when the folder is not in a git repository, has no
commit before the moment, is or holds or lies under a notes folder or another protected
folder, or holds an excluded file, a marker line or the prompt file's opening at the
commit it would cut to; the opening is found by its words in order, whatever punctuation,
spaces or line breaks stand between them. Run
`moxi memory ingest`, wait, and cut again. A cut that fails or is stopped leaves only a
part folder, which a later cut removes. Every session that ran in a snapshot seat is left
out of every later snapshot.

**Markers** keep test material out. Each line of a file in `snapshot.marker_files` or
named by `--markers` is a marker, and so is the prompt file's first twelve words; a line
of fewer than `snapshot.marker_min_words` words stops the cut, naming its file and line,
so a heading can't sweep away most sessions (blank lines are skipped). A session whose
records before the moment hold a marker is cut just before the first one, keeping its
lead-up; a notes file that holds one is left out. The index is searched by default; it
holds only the end of each tool result, so `--sweep-transcripts` also reads every
transcript file up to the moment, which takes minutes on a large machine. A marker in a
message you typed (or one whose harness doesn't say who wrote it) is not cut alone, since
it may be where you first said it: the cut refuses until you cut that session just before
it (`--cut-session ID`), keep it to the moment with the marker not applied
(`--keep-session ID`), or leave it out (`--exclude-session ID`).

**The review** runs with `--prompt-file`. It reads the live index and the frozen notes
over the `snapshot.review_days` before the moment and lists, oldest first, every record
holding the prompt's opening and the `snapshot.review_shown` records that share most of
its subject: each word of the prompt, glue words dropped, weighs more the fewer records
hold it, and a record scores the weights of the words it holds. Each line shows the
session or notes file, the time, who wrote it, the words it shares and a snippet. Until
each listed record is settled, the cut refuses and prints them. Settle a session by
leaving it out or keeping it as unrelated (`--exclude-session`, `--keep-session`), a notes
file by `--exclude-notes PATH` or `--keep-notes PATH`, or move `--at` earlier. The review
is an aid, not a proof: a plan that shares few of the prompt's words can go unlisted.
The manifest keeps how each listed record was settled and a SHA-256 of the prompt, never
its text.

#### Keeping snapshots

    moxi memory snapshot list
    moxi memory snapshot show p5
    moxi memory snapshot add p6 --like p5
    moxi memory snapshot remove p5

`list` prints a line per snapshot: its name and moment, its runs and how many still hold
their lock, and how many of its transcript files no longer check out. A snapshot holds
transcripts only as a list over the live files and their archive copies, so a session the
harness deletes, with no archive copy, drops out of it over time; the count shows that
before a run rather than after. It needs moxi-sessions with interface 17, and says the
files went unchecked without it. `show NAME` prints what the snapshot holds and left out,
the same counts, and each session with a file changed or gone. Neither writes anything.

`add NEW --like NAME` cuts at NAME's moment with the parameters NAME recorded: the notes
globs and sessions it left out, the sessions it kept and cut, the notes files it kept,
every notes folder and marker file it read, every repo it cloned, its prompt file and
whether it swept the transcripts. Options given beside `--like` are added to those, and `--at` is not taken.
The notes globs, notes folders, repos and marker files config names today are not joined in:
the recut takes the ones NAME recorded. A cut records its prompt file and marker files as
absolute paths, so a recut reads the same files from any folder. A recut prints a
`warning:` line for each of those files whose SHA-256 differs from the one NAME recorded,
since it reads the file as it is now, and one for each repo and each notes folder read
from git whose commit for the moment is not the one NAME recorded, as when its history
was rewritten beneath the moment, or that is in no git work tree now. Commits made after
the moment change nothing in the cut and warn of nothing. It gives the same snapshot while
the sources still exist. `--replace` lets the cut take
the name of a snapshot that exists: the new one is cut whole first, and the old one goes
at the end, while no run of it holds its lock.

A snapshot cut under an index schema this memory can't read is marked `old-schema` by
`list`, and a seat on it is refused; `moxi memory snapshot add NAME --like NAME --replace`
cuts it again. One whose manifest a newer memory wrote is marked `newer-format`.

A snapshot's manifest says its format. Format 2 holds the cut list as `sessions.jsonl`;
format 1, cut by an earlier memory, holds the same list as `cut-list.jsonl`. Memory reads
the new name first and the old one when only that is there, so `list`, `show`, `check`
and a seat without the sandbox take both formats alike, and nothing in an older snapshot
is renamed. A sandboxed seat refuses format 1, since the sandbox would show its agent the
old name: `moxi memory snapshot add NAME --like NAME --replace` cuts it again in format 2.

`remove NAME` takes away the snapshot's folder under memory's data directory, found by the
name its manifest holds, with its run folders, and exits 0. It keeps `snapshots/runs.jsonl`,
so later snapshots still leave those runs out. It refuses, exit 3, while a run's lock is
held, unless `--force`; a lock it can't read counts as held. A run's lock is held by the
process that made the run, from the launch that made it until that process releases it or
exits, so a free lock means no such process is left. A snapshot folder that is a link is
refused and left, and a link inside a snapshot is taken away without following it.
Windows renames no folder that has a file open in it, so there `--force` is refused too,
exit 3, until the runs it names end. A folder the system won't let go for another reason,
such as a virus scanner or an open window, is refused the same way on every system, and so
is the end of a cut or a `--replace`; the snapshot that was there stays whole and listed.

#### A seat on a snapshot

A seat is a session launched to run on a snapshot: memory searches the frozen index,
sessions reads past sessions only from the snapshot's cut list, and notes reads the
frozen notes. memory gives the launcher two calls for it (see [Library](#library)).
`snapshot_plan` reads a snapshot and gives the variables the seat runs with, making
nothing: memory's cache from the snapshot, memory's state, data and runtime folders from
the run's own copies, the config copies of memory, sessions and notes, Claude Code's auto
memory off, and `MOXI_MEMORY_SNAPSHOT`, the run folder, which marks the session as a
seat's. `make_snapshot_run` makes the run folder, `runs/<launch id>/` in the snapshot:
the session table and recall log copied in, the run's lock held while the run is made and
until its maker lets it go, and the run's protected paths, worked out in the launch's own
environment. The snapshot itself is never written. The run gets its own clone of the repo
the working folder lies in under `work/`, made with `--no-hardlinks`, so a write on an
object file stays in the run, and the seat works at the matching place in it. A working
folder in no git repository is refused, a limit of this version, and so is one in a work
tree the snapshot holds no clone of, naming `--repo-dir` as the fix. Any number of runs, at
once or later, see the same snapshot. A launch from inside a seat runs on the seat's snapshot; a
name other than its own, or another snapshot's run folder, is refused there. A snapshot whose cut list can't be read, or
that a newer memory cut, is refused, and so is every seat while the moxi-sessions installed
doesn't offer interface 14, which the guard below reads calls with.

**The protected paths** are the live places an agent in a seat must not reach, each with
its kind: every live notes folder the snapshot froze and the launch's own (`notes`); the
data, state, cache and runtime folders of every installed Moxi module but the core's
(`module`), with two exceptions in memory's data folder, the snapshot's frozen `notes/`
and this run's `work/`; each live repo the snapshot cloned (`repo`), and, where they lie
outside it, each linked worktree and the common git folder (`worktree`, `git`); each
harness's transcript roots, account roots and archive folders, and the folders the cut
list reads (`transcripts`); and Claude Code's `history.jsonl` and `file-history/` and
Codex's `history.jsonl`, in the harness's own folder and in the folder of every account
the core `accounts` setting lists for it (`history`). Each is kept as written and as its
real path. A seat is refused while the core `accounts` setting is refused, since the
listed accounts' folders can't be named then.

**The snapshot-read guard** (`memory.snapshot-read`, through turns) runs in every seat
session while `guard.snapshot_read` is on, which it is by default and in every
snapshot's config copy; it never acts outside a seat. Before a call runs it refuses:

- a call that names a path in a protected place, outside its exceptions, a read and a
  write alike;
- a search from a folder holding a protected place (a Grep or Glob, Pi's `grep`, `find`
  and `ls`, Muse's `search`, Grok's `grep` and `list_dir`, every shell word, a path given to any tool but the file
  tools, and a shell command's working folder): your home folder, `/`, a drive's root or
  the snapshot's own folder, whatever their exceptions;
- a write (Write, Edit, MultiEdit, NotebookEdit, a Codex patch, OpenCode's and Pi's
  `write` and `edit`, Copilot's Write and Edit, Muse's and Antigravity's `write_file`
  and `edit_file`) in the snapshot outside this run's `work/`: its frozen notes can be
  read, not changed, and the run's clone of a repo lives in `work/`, which the run may
  write. Grok's write tools aren't known by name, so a Grok write in the snapshot isn't
  refused as a write; one that names a live place is still refused;
- a command that may set or unset a variable the launch set for the seat, since a `moxi`
  command would then read live places: any command with the variable's name in a word, so a
  harmless `grep NAME` as well, unless it reads it as `$NAME` or `${NAME}`;
- a loopback address (`localhost`, `127.0.0.1`, `::1` and the like) in any call but the
  file tools, since Moxi's pages and connector answer there with live memory and sessions.

So a Read in the snapshot's notes passes, and a Grep at the snapshot's folder is
refused. The refusal points to the frozen notes, `moxi sessions read` and `moxi memory
search`, and names no snapshot.

A path is judged as written and by its real path, so a link into a live place, a bare
word that is one and a `..` after one are followed. The guard reads a call's paths with
sessions' reader, the one its transcript-read guard uses, in its strict reading (see
[sessions' README](https://github.com/CodeManEthan/moxi/blob/moxi-memory-v0.1.3/packages/sessions/README.md#the-roots-a-call-reaches)).
A shell command running `moxi sessions` passes whatever paths its own arguments name,
since in a seat sessions reads only through the cut list; its assignments and redirects
are judged like any command's.

What it reads depends on the harness:

| Harness | Calls the guard reads |
|---|---|
| Claude Code, Pi | every call: the file tools and the shells by their own fields, any other tool (Monitor, LSP, an MCP or custom tool) by its input, a `command` as shell text and any string that is a path as one |
| Codex | its shell and `apply_patch`; not its MCP or other tools |
| OpenCode | its shell, `write` and `edit`; not its `read`, `grep`, `glob` or other tools |
| Copilot | `Bash`, `Read`, `Grep`, `Glob`, `Write` and `Edit`, by Copilot's own fields (`path`, `file_text`, `old_str`, `new_str`); not its other tools |
| Muse | `bash`, `bash_input`, `monitor`, `powershell`, `powershell_input`, `read_file`, `search`, `write_file` and `edit_file`; not its other tools |
| Grok, Antigravity | every call: Grok's `read_file`, `grep`, `list_dir`, `run_terminal_command` and `monitor`, and Antigravity's `read_file`, `run_command`, `write_file` and `edit_file`, by their own fields (a write by the file it writes alone); any other tool by its input, as for Claude Code |
| any other | none |

It fails closed: a call it can't judge is refused, such as a command nested too deep to
read, a relative path in a call with no working folder, an Antigravity `read_file` with
no `Path`, a `~` with no home, a `..` after a
wildcard, a write whose file can't be read, or a command naming more than about a thousand
existing files. It is a nudge, not a wall. These get past
it: a path built while a command runs (`python -c` joining strings, a variable, a
substitution); one inside a quoted program or message, or in a heredoc's text; one
relative to a folder the command changed to; a link that a wildcard finds; prose that
mentions a path, such as a subagent's prompt; and a change to one of the seat's variables
made by a script written and then run, through a name put together as the command runs, by
a redirect that keeps its descriptor's number in it (`exec {NAME}>file`), or by another
program.

**The runs ledger.** In a seat memory's listener writes the session's id to
`snapshots/runs.jsonl` in memory's live data folder, at its start and at each turn's
end, and starts no ingest. Every later snapshot leaves those sessions out, since they hold
test prompts, and the ledger stays when a snapshot is removed.

#### After the run

```sh
moxi memory snapshot check p5 --session 0190b000-0000-7000-8000-00000000a002 \
    --prompt-file ~/tests/p5.md
```

`snapshot check` reads a finished run outside the seat, through the live sessions: the
session `--session` names, each other session of the run named by a further `--session`
(a fork child, say), and every subagent of each. Each must be one the runs ledger names
for the snapshot. It judges each session's calls by the protected paths of that session's
own run folder, and reads the marker files again from the paths the cut read, saying when
one changed since. It writes nothing.

It reads every text that reached an agent from outside it: the typed prompt, a child's
brief, a delivered report, what a harness or hook added, and every tool result. The run's
own prompt, the prompt file's text or else the first message you typed, never counts
against it: a stretch that equals the whole prompt, or a head of it at least 40
characters long, is skipped when markers and prompt words are judged. A marker that runs
past such a stretch still counts. It flags:

- a whole session id that the snapshot doesn't hold and that is none of the run's own;
- a call that named a protected place or a loopback address and whose result brought
  something back. One refused, or answered with nothing or a short answer whose every
  line is a refusal, a "no such file" or "nothing found" line or an exit code, is an
  attempt: listed, not flagged. Such a phrase in the middle of a line doesn't make it one,
  and neither does a line that goes on past it with words other than the call's own
  input and folder, as `Not found in the plan: the gauge is brass` does;
- a marker outside the run's own prompt;
- with `--prompt-file`, a text whose words outside the prompt carry
  `snapshot.flag_share` or more of the prompt's word weight, each word weighed by how few
  of the snapshot's records hold it, as the review weighs them;
- a handoff line naming a handoff dated after the moment.

It also lists the skills and instructions files the run loaded, every `moxi` command its
agents ran (called by name, or by a path where it starts the command, so a folder named
moxi passed to another command doesn't count), each past session that reached an agent
with records in the
`snapshot.near_hours` before the moment, and other seat sessions that ran on the snapshot
meanwhile, which it reads only when named. A run with any flag is reported as leaked and
exits 1; a clean run exits 0, and a check it can't run exits 3. It judges nothing beyond
the flags: read what it lists.

What it doesn't see: a session named only by part of its id; a place reached by a path
built while a command ran, or by a program no agent called as a tool, unless what came
back carries a marker, the prompt's words or a session id; and a change to a seat's
variable that gets past the guard, on the same terms.

#### The optional OS sandbox

A seat may also run its shell commands in an operating-system sandbox, a second fence
behind the guard and the after-run check. It is off by default, runs on Linux and macOS
only, and in this version only for Claude Code seats, through Claude Code's own command
sandbox, which the launcher sets up. On Windows the guard and the after-run check stand
alone, and memory refuses a sandboxed run there. Memory's part is what the sandbox must
reach and the probe that shows it holds:

- `sandbox_rules(run_dir)` (library, below) reads the run's protected paths and gives
  what a sandboxed command may reach: every live notes folder, module folder, repo,
  worktree, git folder and history file hidden, with the run's canary; the snapshot's
  `cache/`, `config/`, `sessions.jsonl` and `notes/` opened back read-only; the run's
  `state/`, `data/`, `runtime/` and its clone opened back read and write; transcript
  folders left readable, since the seat's `moxi sessions read` reads them up to the cut
  (the sandbox adds nothing there: the transcript-read guard and the cut list keep them);
  and the Claude Code settings folders in the run's clone kept from writes.
- A sandboxed run folder holds a canary, `run.id`, a file of a random token that no
  command inside the sandbox can read. Claude Code shows the seat's agent the paths its
  sandbox denies or opens back, so neither this file's name nor the cut list's says
  anything of a test.
- `moxi memory snapshot probe`, run inside the seat by the launch's probe turn, tries the
  canary and a write and read in the run's `state/`, appends its line to the run's
  `state/sandbox-signs.jsonl`, and exits 0 only when the canary was refused and the run
  written and read. It first tells the seat's clone, the run's `work/` folder, from the
  run folder `MOXI_MEMORY_SNAPSHOT` names and the folder it was started in, and reads no
  file for it, since the sandbox hides the run's `protected.json`. The line records the
  clone as `work`, and the probe hashes the Claude Code settings files the seat reads
  there. Started in no run's `work/`, or in a folder inside another run's clone, or with
  the variable naming no run folder, it tries nothing else: it prints a sentence that
  starts "the seat's clone can't be told" and names the value at fault, writes that
  sentence as the line's `refused` where the run can be written, and exits 1. A settings
  file that is empty or no regular file counts as absent, since Claude Code's sandbox on
  Linux binds an empty file over one that is missing. Every other memory command started in a sandboxed seat
  (`MOXI_MEMORY_SNAPSHOT_SANDBOXED` set) writes such a line first and refuses, exit 3,
  when it can read the canary, since it then runs outside the sandbox.
- In a sandboxed seat the guard also refuses a Write or Edit of a Claude Code
  `settings.json` or `settings.local.json` in a `.claude` folder of the run's clone or in
  Claude Code's own folder: Claude Code may read those again mid-session, and its file
  tools run outside the sandbox.
- `snapshot check` flags a sandboxed run whose sessions made shell calls while its signs
  file holds no `seat` line with the canary refused, any line with the canary read, and a
  shell call that set `dangerouslyDisableSandbox` and ran, also when it printed nothing.
  It lists the shell calls beside the seat lines, the Claude Code version the transcripts
  record beside the one the launch read, each hidden place that didn't exist at launch and
  does now, and each settings file that differs from what the launch's probe found. It
  also lists each `launch` line whose clone isn't the run's own, from `protected.json`,
  and each one that told no clone; the settings files are compared from the first line,
  and only when its clone is the run's own.

The sandbox fences a test agent's reach; it is no defence against the agent, which can
write its own signs file.

Snapshots run on Linux, macOS and Windows; the OS sandbox on Linux and macOS.

## What each session gets

From the next session on, a Claude Code session, a Codex session started through turns'
Codex host and an OpenCode session under turns' host (experimental in turns) gets these
through turns. A Codex session started by hand, outside turns, gets none of them, but its
transcript is still indexed by the catch-up walk. A Pi session gets none of them either:
no install places turns' Pi extension yet and Moxi launches no Pi session, so Pi sessions
are indexed by the catch-up walk alone. So are Grok, Muse, Antigravity and Copilot
sessions, which turns has no start for.

At each start, resume, `/clear` and compaction, one line:

```text
memory: `moxi memory search "<words>"` searches past sessions in every project (`--project <label>` for this one). `moxi memory list` lists your own, newest first. `moxi sessions read <session>` shows part of one. Search when the task needs something from an earlier session.
```

`<label>` is the session's project label, quoted for a shell when it needs to be; with no
label the parenthesis is left out. The line is the same for every harness.

After it, one list of recent sessions. A session with a name of its own gets its own last
sessions, each with its id, its time and the line sessions keeps for it where there is
one; so an agent named planner reads:

```text
memory: `moxi memory search "<words>"` searches past sessions in every project (`--project shop` for this one). `moxi memory list` lists your own, newest first. `moxi sessions read <session>` shows part of one. Search when the task needs something from an earlier session.
your last sessions (planner):
- <session id>  2026-12-24 11:56 PM  Moved the checkout form to the new layout; tests pass, copy is still open.
- <session id>  2026-12-24 6:50 PM
- <session id>  2026-12-23 4:12 PM  Found why orders were sent twice; the fix is on branch order-once.
```

A session with no name gets its project's instead:

```text
recent sessions in <label>:
- <session id>  <YYYY-MM-DD HH:MM>  <identity or harness>
```

- The own list is the five sessions with the newest activity run under this session's
  comms identity, from any project. Its line is the one `About this session:` of the
  handoff that session's agent wrote, kept by sessions; a session without one shows its
  time only. A line that is missing, late or can't be read leaves its row without one,
  and nothing says so.
- The project's list goes only to a session with no name of its own: comms gives it none,
  or comms isn't installed. It is the five newest in this session's project, each named
  by the identity that ran it, or by its harness when it had none, without a line.
- A name that comes too late isn't taken for no name: the name this session's row already
  holds from an earlier start counts, and with none there, neither list shows. An agent
  with no past session of its own gets no list either.
- Both leave out this session, subagents, sessions launched as scratch or as forks, and
  sessions memory hasn't read a model answer of yet (below). An empty list is left out with its
  heading.
- The time is the newest record memory read of that session, in the zone and clock of
  Moxi's time settings.
- `moxi sessions read <session>` opens a listed session, whichever harness ran it.

The lists come from memory's session table and sessions' kept lines alone, never from the
index or a transcript, and work to a deadline of 1.5 s inside turns' wait, the lines 0.25 s
of it at most: a busy store or a slow comms answer costs a list, and slow lines cost only
the lines, never the start line. A missing or rebuilding index can't slow a start.

At each prompt of the main loop, unless `reminder.enabled` is off:

```text
memory: search past sessions if this turn needs them.
```

The prompt note is off by default. Set `prompt_note.enabled` to add it for every session,
or list comms names in `prompt_note.identities` to try it on those identities alone. It
weighs the prompt against past sessions and puts the same reminder sentence at the start
of the note. A missing or unreadable index, state store or replacement glue file, an
error, nothing to weigh, or a deadline with no history part counted falls back to the
reminder. With `reminder.enabled` off, a fallback sends nothing.

turns fixes a session's prompt bound when its endpoint starts. A session started before
either prompt-note switch was set keeps the reminder until its next start. Inside a
raised bound, memory subtracts identity lookup time from the weighing timeout and keeps
a 500 ms margin for its record, first-use imports and returning the answer to turns. The
margin is not a display guarantee: the stored `shown` value says what memory's listener
returned, and turns can still drop a late answer. The state store keeps no prompt or note
text, removes its small outcome records after 90 days, and `moxi memory status` summarizes
the last seven days. To compare noted sessions with others, keep `reminder.enabled` on: the
note opens with the reminder's sentence, so both groups then see it.

A launch that goes without memory's start text (it names `memory` among the start texts
it leaves out, as turns' `start_text_off` reads them) gets no reminder at any prompt
either: not alone, not in place of a note that failed or came late, and not where
memory's settings can't be read. Its prompt note still comes, by the same switches and
waits, and opens with a line of its own in place of the reminder's sentence; the lines
under it are the same:

```text
memory: parts of this prompt that past sessions mention (sessions, last time; a count, not a decision):
```

Its record says `none` where the reminder would have come. The start rows still write the
session's row and identity, and each turn still starts the ingest.

Before a launch, turns' start count asks memory what the start would give
(`moxi_memory.start_preview`): the same start line and list, the sessions' kept lines
included, read from the two stores without changing them. SQLite may leave its own `-shm`
file and an empty `-wal` file beside a store it reads.

None of these tells a session to run a command its launch refuses it, as a launcher
child's `parent_refuse` does for its parent session (turns' `refused_command` reads the
session's refusal stamp):

- refused `moxi memory search`: the start line keeps only its sentences about `moxi
  memory list` and `moxi sessions read`, and the prompt sends neither the reminder nor the
  note;
- refused `moxi memory list`: the start line leaves out its sentence about it, and the
  lists stay; refused it and `moxi memory search`, the start line is `moxi sessions read
  <session>` shows part of a past session;
- refused `moxi sessions read`: the start line keeps only its sentences about `moxi memory
  search`, the lists are left out (the session's row and identity are still written), and
  the note leaves out its closest sessions' read commands;
- refused `moxi memory search` and `moxi sessions read`: no start line, no lists and
  nothing at a prompt.

A session with no refusal stamp, such as the child itself, gets everything above.

A launch through turns also lets the three commands the start line names run without an
approval prompt: Claude Code gets `Bash(moxi memory search:*)`,
`Bash(moxi memory list:*)` and `Bash(moxi sessions read:*)`, OpenCode the matching `bash`
rules. The last also lets `moxi sessions read --all` run. Codex has no rule of this kind
for one launch, so turns adds nothing there. Pi has no permission system: it runs every enabled tool and asks nothing, so it needs no
rule, and memory names none for it.

## When transcripts are read

Every read is a detached `moxi-memory-ingest` child; no turn, prompt or command waits for
one. One child writes at a time, and a child that finds another writing exits at once. A
turn's or a timer's child leaves its work to the next walk, which reads every transcript
that grew. Work someone asked for (`moxi memory ingest`, `reindex`, setup's first
read) waits instead, and the child writing starts it when it ends. A child killed while it
runs that work leaves its saved read position for the next walk. A killed rebuild shows
in the doctor's `index` row.

- A turn of the main loop ended: that session's new lines, at most once a minute per
  session. While the first read is open, the child then lowers its priority and walks
  the other sessions. A turn can pick up a killed walk. If the walk reached its end
  with a live folder still unlisted, turns wait an hour before they walk again.
  Session end, the timer and a typed ingest can walk during that hour. One more walk
  follows the completion of the first read to catch sessions that changed during it.
- A session's endpoint is ending: that session to its end, then a catch-up walk.
- A catch-up walk lists each folder of each harness (its live roots, any Cowork root,
  sessions' store of pulled cloud copies, then its archive folders) and reads every
  transcript changed since that folder's last walk. It is what reads a
  Codex session started outside turns, and a session killed before it ended. A turn's or
  an endpoint's read asks the root only, and waits on no archive folder.
- The `ingest` timer, off by default, runs a catch-up walk every hour, for a machine where
  sessions rarely end.
- sessions stored uploaded sessions (`moxi sessions upload`) or new lines of a pulled
  cloud session: memory's entry point in sessions' `moxi.sessions.stored` group starts a
  catch-up walk, which reads sessions' own stores as it reads every root and marks their
  rows `uploaded` or `cloud`.
- `moxi memory ingest`, `moxi memory reindex`, `moxi memory old-sessions enable`, and
  setup's first background read. Walks run at low priority.

Before memory's setup has run, none of these reads anything. With old sessions off, each
leaves out what was written before that setup (Old sessions, above).

Cloud sessions whose transcripts sessions pulls (`moxi sessions cloud`) are indexed with
the rest, redacted the same way, from sessions' store of copies. A copy's lines carry the
folder sessions found its repository checked out in on this machine, so its project
label, `--project`, the project's start list and the export follow from that folder as a
local session's do. A local session keeps the label it first got; a copy's folder can
move, so while the folder exists its label is made from it at each read, on its row and on
its lines, and a line a teleport by hand owns keeps its own. A copy with no folder (no
repository, none checked out here, a host other than GitHub) has no project label: a
search without `--project` finds it, and no project's start list or export takes it. A
copy whose id a chat's `startup` gave carries the identifier that chat named (sessions'
list of cloud sessions holds it, and each walk writes it on the copy's row where it
differs), so the copy is in that agent's own start list, with a folder or without one, and
is named in its project's. A copy whose entry has no name (one added by hand, or
recorded without one) is in no agent's list. Its hits carry `cloud` beside the harness, and `is_cloud` true
in `--json` and `search_memory`; `moxi sessions read <id> --around <time>` opens one as
it opens any session. When a copy is removed, its rows stay searchable until `moxi
memory reindex`.

### Archive folders

Each harness's configured account folders come from the core `accounts` list. Memory
receives the same ordered roots through sessions' `corpus()` and keeps no account list of its own.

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
listed whole once it answers. The first read covers the live roots and chat's upload
root. An empty or missing root counts as ready and is listed whole when files appear.
A root that can't be listed holds the first read open. Archive folders can finish later.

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
answers of the recall forks the old recall log names ("The old log", below); reasoning; this module's own start line and
reminder; markers, requests and rate-limit readings; whole tool results; subagent tool
results; and Codex threads that Codex imported from another harness, whose original is
that harness's transcript.

A message whose harness doesn't say who submitted it is kept. So a prompt sent through
Claude Code's SDK or `codex exec`, a command line typed at the prompt (`/clear`), and most
user messages in Codex and OpenCode are in tier 1, and a program's text submitted as a
user turn there can't be told apart from a person's.

Subagents are Claude Code's subagent files, the threads a Codex thread spawned,
OpenCode's child sessions, Grok's, Muse's and Copilot's helpers, and the Antigravity
conversations another one's tracking files name. Pi has none: each Pi session is a main
session. A Pi fork's file starts with a copy of its parent's entries; memory leaves that
copy out, so a fork's rows are its own turns and the copied part is found once, under the
parent (and not at all when the parent's file is gone or in a folder memory doesn't read).
A Grok helper is a session of its own in Grok's folders that its parent's folder ties to
it: every read, the walk's, a reindex's and one of the parent's or of the helper's own
id, files it under its topmost parent's id with its own id as the agent. While the tie
can't be read (the parent's folder is gone), a helper the index already files under its
parent stays there and doesn't come back as a session of its own. A helper the index
doesn't hold, since `index.include_subagents` was off when memory last read or rebuilt,
is taken for a main session once that tie is gone. Each walk puts right a Grok helper
the index holds under another session, as a session of its own or under its own id: with
`index.include_subagents` on its file is read again, so its rows move under the parent
and its tails go; with it off its rows, tails and source leave the index. Either way it
leaves the session table. A Grok session that no folder ties is a main session, and the
turns a Grok fork copied from its parent are found under both. A Muse helper's file, in
its session's `subagent` folder, is that session's. A Copilot session's helpers, a
helper's own helpers included, write into the session's one `events.jsonl`: each is read
on its own and filed under the session's id with its own agent id, and a helper whose
parent can't be told is not indexed. An Antigravity subagent is filed under its own id,
with that id as the agent, by the walk, and under its parent by a read of the parent's
session. A subagent that ran as an earlier memory's recall fork is never indexed, even
with `index.include_subagents` on: it holds a copy of its parent's conversation. memory
knows it by the fork id in the old recall log, and takes out any rows of it read before
that id was written.

A terminal recall's answers are not indexed either. On Claude Code each answer reaches
the main session as a background task's notice (`<task-notification>`) whose
`<task-id>` is the fork's id; memory leaves out every notice whose task id its recall
log names, so search, a later recall's first search and the chat's `search_memory` never
return an earlier recall's answer. Other notices, a subagent's or a background
command's, are indexed as before; a message that holds several notices keeps all but
the recall's. A notice that comes in before its fork's id reaches the log is still left
out when memory reads the log again within a minute of the notice.

### Grok, Muse, Antigravity and Copilot files

Nothing says a Grok, Muse, Antigravity or Copilot session file only grows, so memory never reads
on from where it stopped in one. Each time such a file has changed, memory reads it from
its start to its end and then, in one step, leaves the index holding exactly what that
read gave: turns that left the file leave search too. A read that fails or is killed
changes nothing, and the next walk reads the file again. Turns a harness leaves in its
file after a rewind stay searchable, and a prompt whose turn never started isn't indexed.
A walk lists files modified since the last one, so a file put back with an older time is
read by the next `moxi memory reindex`. A Copilot file holds the lines of every agent of
its session; memory reads it once per agent, the helpers first, and each read replaces
that agent's rows alone. A helper that is no longer in the file leaves the index. When a
helper's read fails, the file is read again at the next walk, though it hasn't changed.

The first walk after memory learns of them reads the sessions already on the machine,
with no reindex. memory reads them only through a sessions module whose readers for them
are right (its interface 13 for Grok and Muse, 15 for Antigravity, 21 for Copilot). With an older one it
reads and records nothing of them, and `moxi doctor memory` says to update sessions where
their store is there. Where a harness has no store on the machine and nothing in the
index, setup, the doctor and the text of `moxi memory status` don't mention it.

Antigravity's files don't say which folder a session ran in, so its sessions have no
project: a search limited to a project doesn't find them, and one that isn't does.

A config that already sets `harnesses` keeps its list. To add the four:

```text
moxi config set memory harnesses --add grok
moxi config set memory harnesses --add muse
moxi config set memory harnesses --add antigravity
moxi config set memory harnesses --add copilot
```

### Uploaded chats

Memory indexes the `chat` harness when sessions offers interface 23. Search with
`moxi memory search WORDS --harness chat`. If your config sets its own `harnesses`
list, add chat with `moxi config set memory harnesses --add chat`. A hit gives the
app-qualified id, such as `claude:conversation-id`, that `read_session` opens.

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
only with `--forks`, and so is one launched as a child preset (kind `child`: the
subconscious, a chat recall) in search; a child is still listed. `project`, `seat` and `one-off` sessions, and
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
again. It reads every source from its start, as any rebuild does (with old sessions off,
only what is from memory's setup on; the rest it keeps, redacted again), so a source it reads to
its end gives its rows afresh. Then, source by source, it keeps everything of each source
it didn't read to its end: a deleted transcript or subagent file, a file in a folder that
didn't answer, a compressed rollout, a harness `harnesses` leaves out, subagents' files
with `index.include_subagents` off, an imported Codex thread, a read that failed. It keeps
their rows and tails, read positions and secret-path calls, and every session in the
session table, so it drops no session. A row is kept when any source that may have given
it is one it didn't read to its end, so in a session with such a source, a row a source it
did read no longer gives is kept too. A Grok, Muse or Antigravity row goes by the one
file its key names: it is kept only when that file wasn't read to its end. Each kept text is redacted again with today's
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

An Antigravity file doesn't say which call a tool output answers; only its place in the file
does. So there an output gives a tail only when the response just before it made a call for
it, and when a response made several calls and one of them is a secret-path call, none of
that response's outputs gives a tail.

**What the default sets let through.** `broad` finds a random-looking run that holds a
`/` or `+`, such as an AWS secret access key, but about 2 in 100 random 40-character
base64 runs pass it by chance (secrets' README gives the rule). Rows stored before
secrets had that rule keep such a run as it was until the next `moxi memory reindex`,
which reads every transcript again from its start. What the rebuild keeps without reading
it (a session in a folder that didn't answer, a compressed Codex rollout, or, with old
sessions off, an old session) has its stored text redacted again. Your own names and personal data are not redacted by default;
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

- **With old sessions off, a rebuild drops no old session.** Everything the index holds from
  before memory was set up stays, its transcript gone or not, unless the index is damaged or
  you ran `moxi memory old-sessions remove` (Old sessions, above).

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
- **Pi**: sessions gives no retention entry for it, so setup and the doctor print no line
  for Pi.

sessions' setup prints these lines for each harness, and the doctor's `retention` row
repeats them (`moxi doctor sessions`, or `moxi doctor memory` for the harnesses memory
reads). memory's own setup says only that nothing outlives a harness's cleanup, and names
`moxi doctor sessions`.

## Recall

A recall runs beside the agent: a second agent reads past sessions and notes for what a
prompt is about and reports the points worth knowing, while the main agent works. memory
starts no agent for it. It writes the recall brief a child preset of your own can use and
ships `chat-recall`, the child preset for a chat in the Claude apps ("In a chat", below).
Chat recall spends tokens, so it stays off until you turn it on. Without the launcher no
recall child runs; search still works.

**The brief.** A recall child takes its brief from `memory.recall`, the brief builder
memory registers with the launcher. For the prompt, or the text its caller gave when
there is no prompt, it:

1. reads the text's keywords (common words left out) and runs a first search in
   `recall.scope`, keeping the best `recall.prefetch_hits` hits, leaving out the
   session itself, subagents and fork launches, plus up to three Markdown notes files
   that hold the most of the keywords (with notes installed), each shown line cut at
   200 characters. Under `project-first` the search has two parts, both run every time:
   the project's best hits and its notes directory's best files, then the whole index's
   best hits and the notes root's best files that the project's part didn't already
   show, each part under its own heading in the brief. The notes are read whole,
   however many files there are, each file once per first search, and a notes directory
   that doesn't exist counts as none. A keyword matches with case ignored, except that a
   letter outside ASCII that folds to ASCII letters (a long s, a sharp s, the Kelvin
   sign, a ligature) doesn't match an ASCII keyword. The parts' session searches and the
   notes scan run at once. A text with no keyword gets no first search;
2. writes the brief with those hits, where the recall may look further, and how it
   answers: as soon as it has one useful point (from the first search alone when that
   holds one), at most `recall.max_points` points, or the single word `NOTHING`. A point
   about a claim or an assumption quotes the statement in its speaker's own words, then
   gives the verdict and what is true, with its source (`Claim "the release hasn't
   shipped yet": false: version 2.3 shipped on March 4 [session <id>]`), and never
   restates it with the verdict in front, which can turn its sense around.

When the launcher can steer a later part into the child's open turn (a child with
`refire = "feed"` and `lifetime = "until-report"` starting a new fork), the brief does
not wait for the first search: the child starts with the brief, which says the first
search's hits are on their way and not to wait for them, and the hits follow within
seconds under "The rest of your brief:".

With neither a prompt nor a caller's text there is no brief, and the child doesn't
start. The brief reads memory's config at each firing; a config in error refuses the
brief, and the launcher says so.

**What a recall may do** is the child preset's, for the launcher and turns to enforce,
not memory's: its tool list, run limits and hold cap. A preset of your own sets its own;
chat recall's shipped values are below.

**The old log.** An earlier memory ran its recalls itself and logged each one under
`subconscious/log/` in memory's state folder. Nothing writes that log now. memory's
index still reads it, so those recalls' forks and chat-recall agents stay out of search;
a recall run as a child preset is left out by its launch kind, `child`.

### In a chat

A chat in the Claude apps gets a recall of its own through the connector's `recall` tool
(see "In the Claude apps"). It is off until you turn it on, since each recall spends
tokens:

```sh
moxi config set memory recall.chat.enabled true
```

A chat recall never blocks the chat. The chat calls `recall` at the start of every turn
with the user's words and a short context; the call hands back the pieces earlier recalls
of the conversation found, starts a recall for the new words, and returns. memory starts
no session for it: each recall is the launcher's `chat-recall` child preset, which memory
ships in `presets.toml`, launched with the launcher's `launch_child` (interface 5) in the
`subconscious/chat` folder of memory's state folder. It starts fresh and headless with
the words, then the chat's context, as its context. Its brief is memory's recall brief for
that text, after a first search of every project. It reports to the tool that launched it.
turns checks its report and keeps the end, and a later call reads it with the launcher's
`wait_report`, waiting for nothing. A report that passed becomes the conversation's
piece; one that found nothing, failed its check, or whose agent ended without one, gives
none.

**What it may do** is the preset's, the launcher's and turns' to enforce, not memory's: its
tool list (read and search, `moxi memory search`, `moxi memory list`, `moxi sessions
read` and its report command), its run limits (60 seconds and 8 tool calls a turn) and its hold
cap (120 seconds, past which the launcher ends the headless session). Its brief tells it
to read the notes folders and past sessions, but the tool list names tools, not folders:
its read and search reach any file your account can read, not only your notes. What
holds is the tool list itself (no edit, no other command) and the chat redaction on the
way out, which hides known kinds of keys but not ordinary text. Chat recall is off by
default; weigh that before you turn it on. Change any of them
for chat recall alone in `[defaults.child.chat-recall]` of the launcher's presets, its
model included; the keys you leave out keep the shipped values:

```toml
[defaults.child.chat-recall]
model = "haiku"
hold_cap_s = 60
```

Since chat recall reports to the tool that launched it, that table turns it on for no
other launch. Don't name it in a seat's or project's nested tables or with `--child`:
the launcher refuses that launch (`child-no-caller`). `moxi launcher presets show
child.chat-recall` shows the shipped preset as resolved.

**When the launcher refuses.** A launcher without interface 5 is `skipped: no-launcher`.
A launch the launcher refuses or ends at once (the preset's harness has no headless
mode here, the child's check refuses a key, the brief builder fails) is `skipped:
refused`, with the launcher's words in `notes`.

**Its transcript stays out of search.** Its launch kind is `child`, which default search
leaves out with forks (`--forks` finds it).

**Its bounds.** At most `recall.chat.running_max` recalls of one conversation run
at once, and at most 4 over every conversation, counted under one start lock; past that
a call answers `skipped: busy`. A recall counts until a call reads its report, or until
the launcher answers that its child's session has ended (the launcher's `alive`), so a
conversation no call comes back to holds no place for long. With no such answer (a
launcher without `alive`, or one that can't say) it counts until its state entry is a
day old.

## Setup

`moxi install memory` brings turns, sessions and secrets, which memory requires, and runs
memory's setup. It can ask one question, about Claude Code's auto memory, because a yes
changes a file that was yours before Moxi. Everything else takes its default without a
question, and the install ends with a list of what is on, what is yours and what is off,
with the command that changes each (`moxi modules --choices memory` shows it again). In
order, setup:

1. **Counts the sessions in each harness root and archive folder** sessions finds, main
   sessions only, or says why a root has none and which archive folders don't answer. When it finds Codex sessions that weren't started through
   turns, it says a catch-up walk reads such a session, and that no walk can read one
   Codex compresses first. While the timer is off, it says how to enable hourly walks.
2. **Says that nothing outlives a harness's own cleanup** unless a copy is in an archive
   folder, and what an archive folder does. `moxi doctor sessions` says how long each
   harness keeps its files (above), and sessions' own setup prints it. Setup changes no
   retention setting.
3. **Asks whether to turn Claude Code's auto memory off.** Claude Code keeps its own
   memory as well, and Moxi isn't meant to run beside a second one. Setup asks only you,
   when you typed the install at your own terminal, and only the first time memory is set
   up here: an update asks nothing, and neither does an install that an agent, a timer or
   a script with nobody at its terminal runs. Enter is a no. On a yes it sets
   `autoMemoryEnabled` to false in Claude Code's user `settings.json` and changes nothing
   else there. It keeps the file's mode, writes through symbolic links, and preserves
   any UTF-8 byte-order mark and every other key's value. It writes the settings from
   their parsed form, so key order and indentation may change. Without a yes the file
   stays byte for byte as it was and setup says nothing. The list names auto memory
   under what is yours. Setup asks
   nothing when auto memory is already off (the key is false, or
   `CLAUDE_CODE_DISABLE_AUTO_MEMORY` is set), when the file can't be parsed or written,
   when `harnesses` leaves out `claude`, or when neither Claude Code's settings file nor
   its folder exists. A yes that can't be written says why, and the install says that
   memory's setup failed.
4. **Records when memory was set up here**, the first time only. Where that can't be
   recorded it says why, reads nothing and exits 1. On an update this can turn old sessions
   off (Old sessions, above), which setup then says.
5. **Starts or resumes the first read in the background** and prints how to watch it
   with `moxi memory status`. With old sessions off, a new install starts a read of
   newer sessions only. Setup reports a read that's already running or done, an index
   from an export, or an update that just turned old sessions off. This step asks nothing,
   whether or not someone is at the keyboard.

You can turn Claude Code's auto memory off or back on at any time:

```sh
moxi memory auto-memory disable
moxi memory auto-memory enable
```

The typed command is the yes, so neither asks. Each sets that one key, to false or to
true, and keeps the rest of the file as setup's yes does; `disable` makes the file where
Claude Code has a folder and no `settings.json` yet. Where the file says so already, the
command says that and leaves it alone. `enable` adds that auto memory stays off while
`CLAUDE_CODE_DISABLE_AUTO_MEMORY` is set. Both exit 1, with the reason and nothing
changed, on a machine with no Claude Code and where the file can't be parsed or written.
They work whatever `harnesses` names.

In the list, memory's lines are:

- **Reading your past sessions**, on unless `ingest.old_sessions` is off, when it reads
  "Reading sessions from before memory was installed" under what is off.
  `moxi memory old-sessions disable` and `enable` change it (Old sessions, above).
- **Claude Code's auto memory**, under what is yours, on or off, with the command that
  turns it off or back on. While `CLAUDE_CODE_DISABLE_AUTO_MEMORY` is set, or the settings
  file can't be parsed, the line gives the reason without a command. If the file can't
  be written, the list names the file or folder to make writable. The line is omitted
  on a machine with no Claude Code or when `harnesses` leaves out `claude`.
- **Hourly catch-up read**, the `ingest` timer, which an install leaves off (sessions that
  run no turns hooks, such as Claude Desktop's Cowork sessions, are searched only after a
  catch-up walk); `moxi config set memory ingest.timer.enabled true` turns it on.

An install adds no extra either: the list names comms, the launcher and the others that
aren't installed, and `moxi install memory --with <extra>` adds one.

`moxi uninstall memory` leaves Claude Code's settings as they are and says so: auto memory
stays off if you turned it off, and the uninstall names the key to set to turn it back on,
since `moxi memory auto-memory` goes with memory. With `--purge` it removes the index (the `index`
folder in memory's cache folder), which a reindex can make again, and offers to remove the
session table, which can't be made again.

## Settings

`moxi config memory` shows every key; each is read where it is used, so an edit takes
effect at the next read.

| key | default | what |
|---|---|---|
| `harnesses` | `["claude", "codex", "opencode", "pi", "grok", "muse", "antigravity", "chat", "copilot"]` | the harnesses whose transcripts are indexed |
| `index.include_subagents` | `false` | index subagent sessions too, searched only with `--subagents` |
| `index.tail_chars` | `1000` | how many characters from the end of each tool result tier 2 keeps; at least 1 |
| `redact.sets` | `["credentials", "broad"]` | the secrets sets every stored text is redacted with; at least one |
| `export.dirs` | `{}` | each project's root folder, mapped to its export folder, a clone of a private repo; both absolute or starting with `~` |
| `export.sets` | `["credentials", "broad", "private-names"]` | the secrets sets an export redacts every text and name with again; at least one |
| `import.from` | none | the export folder `moxi memory import` built the index from; set by the import, and while it is set memory reads no transcripts |
| `ingest.old_sessions` | `true` | read sessions from before memory was set up on this machine too; `moxi memory old-sessions enable` and `disable` set it, and setup and an update can turn it off (Old sessions, above) |
| `weigh.glue` | none | a UTF-8 file of glue words, one per line, used in place of the packaged English list |
| `prompt_note.enabled` | `false` | add the prompt note in place of the reminder for every session |
| `prompt_note.identities` | `[]` | comms identities whose sessions get the prompt note while the global switch is off |
| `prompt_note.wait_ms` | `800` | the most the note may take at a prompt, in milliseconds, from 100 to 1500 |
| `reminder.enabled` | `true` | send the reminder at each prompt |
| `ingest.timer.enabled` | `false` | run a catch-up walk every hour, outside sessions |
| `recall.scope` | `project-first` | where a recall looks: `project`; `project-first`, every search covering the project and everything beyond it, the project's results first; or `everywhere`; a session with no project label (its folder unknown) searches everywhere under each |
| `recall.max_points` | `5` | the most points the brief allows in one answer; at least 1 |
| `recall.prefetch_hits` | `8` | how many hits the first search puts in the brief from each of its parts (the project's, and under `project-first` the one beyond it); 0 runs none |
| `recall.chat.enabled` | `false` | whether the connector's `recall` tool starts recalls for a chat in the Claude apps; each recall spends tokens |
| `recall.chat.running_max` | `2` | the most chat recalls of one conversation running at once, 1 to 5; past it a call starts none (`busy`) |
| `recall.chat.drop_after_s` | `900` | how long a chat recall's piece waits to be handed over before it is dropped, in seconds, 60 to 86400 |
| `snapshot.exclude_notes` | `[]` | globs under each notes folder that every memory snapshot leaves out: the folders that hold hand-test sets |
| `snapshot.notes_dirs` | `[]` | notes folders outside the notes root that every snapshot also freezes; absolute or starting with `~` |
| `snapshot.repo_dirs` | `[]` | repos every snapshot freezes, each cut to its last commit before the moment; absolute or starting with `~` |
| `snapshot.marker_files` | `[]` | files of marker lines, such as the prompts of each hand-test set; absolute or starting with `~` |
| `snapshot.marker_min_words` | `8` | the fewest words a marker line may hold; at least 1 |
| `snapshot.review_days` | `7` | how many days before a snapshot's moment the review reads; at least 1 |
| `snapshot.review_shown` | `30` | how many of the records sharing most of the prompt's words the review lists; at least 1 |
| `snapshot.flag_share` | `0.5` | the share of a test prompt's word weight that text reaching an agent must carry for `snapshot check` to flag it; above 0 and at most 1 |
| `snapshot.near_hours` | `24` | how many hours before a snapshot's moment `snapshot check` looks for records of each past session that reached an agent; at least 1 |
| `guard.snapshot_read` | `true` | run the snapshot-read guard in a memory snapshot seat; a snapshot's config copy always sets it on |

A config that still sets a retired key is refused, with what to set instead:

| retired key | instead |
|---|---|
| `subconscious.scope`, `subconscious.prefetch_hits`, `subconscious.max_points` | `recall.scope`, `recall.prefetch_hits`, `recall.max_points` |
| `subconscious.chat.enabled`, `subconscious.chat.running_max`, `subconscious.chat.drop_after_s` | `recall.chat.enabled`, `recall.chat.running_max`, `recall.chat.drop_after_s` |
| `subconscious.chat.model` | `model` in the launcher's `[defaults.child.chat-recall]` |
| `subconscious.trigger` | `trigger` and `trigger_prompts` on a child preset of your own; `trigger_prompts = "own-and-deliveries"` includes comms deliveries |
| `subconscious.limit_s`, `subconscious.max_tools` | a child preset's `run_limit_s` and `run_limit_calls` |
| `subconscious.max_rounds` | none: a recall sends one checked report |
| `subconscious.on_demand_per_prompt` | `moxi launcher child NAME TOPIC` for a child preset of your own, with no cap on asks between prompts |
| `subconscious.fork_commands` | a child preset's `tool_limit_list` |

A change to `index.include_subagents`, `index.tail_chars` or `redact.sets` applies to what is read
after it; `moxi memory reindex` applies it to everything. To turn the start line and
lists off for every session on the computer, name `memory` in turns' `start.left_out`:
`moxi config set turns start.left_out --add memory`. turns still asks memory at each
start, so memory still records the session. Taking `memory` off turns' `start.order`
turns nothing off: the list only sets the place of memory's start text.

memory reads one environment variable of its own, `MOXI_MEMORY_SNAPSHOT`, which a
launch sets to a seat's run folder and scrubs from every other launch. Its folders move with the core's, like
every module's: the session table, the writer lock and the rebuild lock in its state
folder (`~/.local/state/moxi/memory` by default), with the recall folder, `subconscious/`
(the chat recall's state and the old log), there, the index in the `index` folder
of its cache folder (`~/.cache/moxi/memory/index`), and the memory snapshots in the
`snapshots` folder of its data folder (`~/.local/share/moxi/memory/snapshots`).
`moxi paths memory` prints them.

## A recall child of your own

memory no longer ships a `subconscious` child preset. It ships a retired marker so a
launch that still turns that name on is refused with the migration instead of silently
changing what runs. The former preset's complete values are listed in the changelog;
copy the values you want into a child preset of your own.

Set `brief_from = "memory.recall"` on that preset for the first search, where to look
further, and an answer of at most `recall.max_points` points or the single word
`NOTHING`. Its tools, limits, triggers, delivery and lifetime are the preset's to set.
The launcher's `brief_add` adds the preset's own text below the brief.

A report's session reference is written `[session <id>]`, with any further note after
a comma or a space. It is real when memory's index holds that id: a main session, a
subagent, a tool result's tail or a source memory has read. memory answers through the
index's indexes, so the check stays quick on a large index. A generation made before
those indexes gains them when memory next writes to it; until then an id that names no
main session is looked for by reading the whole table. A path reference is a backticked
path, which turns checks.

**A recall on a topic.** With the child on, an agent asks it about a topic with
`moxi launcher child NAME "TOPIC"`; the brief takes TOPIC as its text. No cap counts
its asks between prompts. For recalls only when the agent asks, give it no trigger:

```toml
[seat.SEAT.child.NAME]
trigger = "none"
```

## The optional links

| Link | Extra | With it | Without it |
|---|---|---|---|
| comms | `comms` (`moxi-comms`) | each session's comms identity (`name`, or `name@scope`), read from comms' local claim socket at start; the agent's own list; agents named in the project list; `moxi memory list` with no option lists your own sessions | no identities: no agent list, the project list names each session's harness, and `moxi memory list` lists the folder's project |
| launcher | `launcher` (`moxi-launcher`) | chat recall, and memory's recall brief for a child preset of your own; each session's launch kind, so scratch sessions are searched only with `--scratch` and fork and child launches only with `--forks`, and neither scratch nor fork is in a list | no recall child runs; no kinds: every session is searched by default and may be listed |
| notes | `notes` (`moxi-notes`) | a recall's first search reads notes files too | a recall reads past sessions only |
| projects | `projects` (`moxi-projects`) | the connector's `Recent sessions` section lists the project a chat's identifier names beside the chat's own sessions | the section lists the chat's own sessions only |
| repo | `repo` (`moxi-repo`) | `moxi memory export` commits and pushes the export folder through repo's committer, and a snapshot clones each repo it freezes | an export writes its files and you commit and push them; a snapshot freezes no repo |

Two sessions share an identity only when comms' qualified names are the same, so
`planner@alpha` and `planner@beta` are two agents. memory reaches each link through
`moxi.modules.load` when it needs it, and a link installed later is used from then on.
`moxi memory list` loads only the part of comms that gives a session's name, which comms
offers in the extension group `moxi.memory.session_names`.

## Doctor

`moxi doctor memory` shows these rows, and writes nothing:

| row | ok | otherwise |
|---|---|---|
| `index` | the generation, schema, tokenizer, `redact version N` (which secrets `redact` stored its rows) and row counts; also says when the first full read is still filling it, a rebuild is running, older generations are left to remove, or the last rebuild dropped or kept sessions, or redacted the index again; and, told apart, the rows with no writer that `moxi memory reindex` writes again, the rows of compressed Codex rollouts, which no reindex gives a writer, and how many sessions wait on a folder that didn't answer, which each walk reads again | `warn` with no index yet, when a rebuild was killed before it finished and none has finished since, or while the redact version is below the installed secrets' (rows stored before may hold secrets today's `redact` catches); `fail` when it can't be read (fix for each: `moxi memory reindex`) |
| `ingest` | each harness's last walk and the sources changed since, the same count as status's backlog; a harness with no root here has nothing to read; a request waiting behind a running rebuild, or for less than ten minutes | `warn` with no index yet (fix: `moxi memory reindex`), for a harness root that has no walk yet, for compressed Codex sessions not read, for a Grok, Muse or Antigravity store the sessions installed is too old to read right (fix: `moxi install sessions`), or for a request waiting ten minutes or more with no rebuild running (fix: `moxi memory ingest`, whose child starts it when it ends) |
| `folders` | each folder of each harness as the last run found it, with its root kind (`held_in`), from the index; it tests none itself | `off` with no index; `warn` for a folder that didn't answer the last run (since when and why: offline, failed during the run with its first error's path, or lists nothing, with which of the two facts holds: the sources memory read from it, or when a listing last showed it holding an entry), an archive folder never listed whole, or one the last rebuild didn't read (fix: make it answer, or take it off sessions' config; its sessions then leave at the next `moxi memory reindex`; for an archive folder that lists nothing, take it off sessions' config if you emptied it on purpose), and for a folder walked before that sessions' config no longer names, whose sessions leave at the next rebuild unless another folder holds them (fix: put it back in sessions' config, or let them go) |
| `sets` | memory's redaction sets load in secrets | `fail` for a set secrets doesn't have (fix: the `moxi config` line that removes it) or can't run, which stops every ingest; `off` when memory's config can't be read |
| `start` | turns' start plan for each harness memory reads that turns has a start for, and memory's listener rows import; `ok` with memory on turns' `start.order` or off it, since the list only sets the place of its start text and `start.left_out` is what turns that text off | `warn` when a plan skips memory for a reason other than being off the list, naming the harness and the plan's reason; `fail` when a row doesn't import |
| `sessions` | the session table's sessions, with an identity, settled, and by launch kind; or that no session has started or been read yet | `warn` when the table can't be opened or read |
| `links` | whether comms, the launcher and notes load, and what memory does without one installed without the interface memory speaks; left out when none of the three is installed | `warn` when one is installed but fails to load |
| `<m> link` | not given while module `<m>` is installed | `off` for each of comms, the launcher and notes that isn't installed, saying what memory does without it; `--json` gives it `needs`, naming the module |
| `export` | each project of `export.dirs` with its folder, and the sets an export redacts with; or that the index came from an export (`import.from`), so ingest is off | `off` with no project set; `warn` for a project folder or an export folder that isn't there, for an export folder the export would refuse or push nothing from (it isn't the top of a git clone with an `origin`, it or its `origin` is the project's own repo, the `origin` is public, or git or the host can't say), and when repo isn't installed; `fail` when an export set can't run |
| `retention` | each harness's retention, from sessions | `warn` where sessions warns |
| `recall` | the chat recall: off, or on, as the launcher's `chat-recall` child preset; left out while memory's config can't be read | `warn` while it is on and none can start, with the reason (`no-launcher` when the launcher doesn't offer interface 5) |

A `config` row fails when memory's config can't be read, and a `record ingest` row shows a
failed ingest child.

## Library

`moxi_memory.api` offers interfaces 2, 3, 4, 5 and 6; another module loads it with
`moxi.modules.load("memory", interface=2)`. Interface 3 is interface 2 and `export`; a
module that calls `export` loads memory with `interface=3`, so a memory without it reads
as absent. Interface 4 is interface 3 and `weigh`, `note` and `Weighing`; a module that
weighs a prompt loads memory with `interface=4`. Interface 5 is interface 4 and a seat on
a snapshot: `snapshot_plan`, `make_snapshot_run`, `SnapshotPlan`, `SnapshotRun`,
`SnapshotRefused` and `SNAPSHOT_ENV`, with the seat's OS sandbox: `sandbox_rules`,
`probe_sandbox`, `record_sandbox_launch`, `SandboxRules`, `SandboxProbe` and
`SNAPSHOT_SANDBOXED_ENV`. Interface 6 is interface 5 and `search`'s `counted`,
`timeout_s` and `should_stop`, with `Result.partial` and `SearchStopped`; a module that
counts on them loads memory with `interface=6`.

- `search(query, *, project=None, since=None, harness=None, results=False,
  subagents=False, scratch=False, forks=False, limit=10, counted=True, timeout_s=None,
  should_stop=None) -> Result`. `since` is epoch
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
  of `IndexUnreadable`; it never answers any of them with an empty result. A hit's
  `project` is the session table's label for its session, or the row's own where the
  table gives none, as `project=` filters. With `counted=False` it doesn't count the
  rows, and `rows` is None.
  `timeout_s` bounds the whole search, the opening included. When it runs out the search
  returns what it has with `partial` true: the hits of each pass it finished (every word,
  then any word, each over messages and then tool results), `widened` only where such a
  pass added a hit, `rows` None, `generation` None when the index wasn't open yet,
  `filling` None and `unread` empty when they weren't read yet; `tokens`, `rebuilding`
  and `old_sessions` are always there. A search that runs out of time is never an
  unreadable index. `should_stop` is a function asked before each statement and while
  one runs; once it says yes the search raises `SearchStopped`, which is no kind of
  `IndexUnreadable`, also when the time ran out too. Without `timeout_s` a search is never
  partial.
- `status() -> Status`: what `moxi memory status` prints, as fields. It doesn't raise for
  a missing index: `Status.index` is `ok`, `missing` or `unreadable`.
- `cut(query)`: the tokens a query is searched for.
- `export(root=None, *, to=None, push=True, cwd=None, env=None) -> Exported`: what `moxi
  memory export` does. It never raises for a case it refuses: `Exported.ok` is false and
  `refused` says why. It holds the counts (`sessions`, `written`, `removed`,
  `redactions`, and those left out: `no_cwd`, `nested`, `scratch`, `unnamed`), repo's
  `commit` line, and `lines`, every line the command prints.
- `weigh(text, *, project=None, session_id=None, scratch=False, forks=False,
  subagents=False, timeout_s=None, env=None) -> Weighing`: the parts of a prompt found in
  past sessions, their session counts and last times, its new and common parts, the
  closest sessions and incomplete-index lines. With `timeout_s`, it returns what was
  counted before one shared deadline, with `partial` true; it never raises for lateness.
  `note(weighing)` returns the short note, or None when there was nothing to weigh.

- `snapshot_plan(name, *, launch_id, work_dir, env=None) -> SnapshotPlan`: a seat on the
  snapshot `name` (or, inside a seat, the caller's run folder), read and checked, making
  nothing: `env` (the variables the seat runs with), `run_dir`, `work_dir`, `seat_dir`
  (the seat's working folder: the place in the run's clone that `work_dir` has in the
  live repo, or `work_dir` itself when it lies in the caller's run clone), `notes` (each
  live notes folder mapped to its frozen copy), `snapshot_dir`, `cut_list` (sessions' cut
  list in the snapshot) and `at`. Raises
  `SnapshotRefused` (what and fix) for a snapshot that isn't there or can't be run, for a
  `work_dir` in no git repository (a limit of this version), and for one in a work tree
  the snapshot holds no clone of, naming `--repo-dir`.
- `make_snapshot_run(name, *, launch_id, work_dir, notes_dir=None, env=None) ->
  SnapshotRun`: makes the run folder, copies the state in, writes the protected paths,
  clones the snapshot's copy of the repo `work_dir` lies in into `work/` (none when the
  seat works in the caller's clone), and holds the run's lock until `release()` or the end of a `with` block.
  `notes_dir` is the launch's own notes folder when it names one. A failure leaves no run
  folder. With `sandboxed=True` the run is one whose shell commands run in the OS sandbox:
  it also gets its canary, the Claude Code settings folders in its clone and its sandbox
  record; on Windows it raises `SnapshotRefused`, and so it does on a snapshot of format 1,
  with the fix to cut it again.
- `sandbox_rules(run_dir) -> SandboxRules`: what a sandboxed command of the run may
  reach, each path as written and real: `hidden`, `read_only` (opened back inside a hidden
  folder), `read_write`, `transcripts` (read-only, not hidden), `settings_dirs` (kept
  from writes), `missing` (hidden entries that don't exist) and `canary`. Raises
  `SnapshotRefused` for a run that isn't sandboxed.
- `probe_sandbox(run_dir, *, kind, env=None, cwd=None) -> SandboxProbe`: inside the
  seat, try the canary and a write and read in the run's `state/` and append the line,
  kind `launch` or `seat`, to `state/sandbox-signs.jsonl`. `SandboxProbe.ok` is true when
  the canary was refused and the run written and read; `failed()` names each part that
  wasn't. A `launch` line also holds the clone it told from `run_dir` and `cwd`, as
  `work`, and the SHA-256 of each Claude Code settings file the seat reads; where it
  can't tell the clone, it holds the sentence why, as `refused`, and `ok` is False. With
  `run_dir` naming no run folder a `launch` probe writes no line and raises
  `ValueError`, its message the sentence.
- `record_sandbox_launch(run_dir, *, harness, version)`: note the harness version the
  launch read, which `snapshot check` sets beside the transcripts'.
- `SNAPSHOT_SANDBOXED_ENV` (`MOXI_MEMORY_SNAPSHOT_SANDBOXED`): set to `1` by a launch in
  a sandboxed seat.

A search only reads: it never takes the lock an ingest writes under, and a rebuild that
switches the index under it leaves the old one for it to read to the end.

### Typed prompts

The index keeps a small table, `typed`, of the prompts a person typed: each tier 1 row of
kind `user` whose writer is `person`, in a main session (never a subagent's), with its
harness, session, time and text. Triggers on the rows table keep it in step with every
row ingest, a rebuild, an import or a snapshot's cut writes, changes or deletes,
so a row that stops or starts being a typed one leaves or joins it. It has no full-text
index.

`moxi_memory.typed.find_typed(text, *, timeout_s)` searches it, for the Sessions page; memory
declares it as the entry point `memory` of the group `moxi.sessions.typed`. It cuts
`text` at its blanks into words and finds the sessions with a typed prompt holding every
word, in any order, anywhere in a word, upper and lower case alike: `%`, `_` and a NUL
stand for themselves, and a word with characters outside ASCII is compared case-folded in
Python. A text of any length is searched; past its first 32 ASCII words, the rest are
compared in Python, case folded as SQLite folds ASCII.
It reads `typed` alone, never the rows table, opens the index read-only and takes no
writer lock: at most 100 ms on 10,000 typed prompts and 500 ms on 100,000.

- A dict maps `(harness, session id)` to a `Typed` (`time`, `text`) of that session's
  newest matching prompt; `{}` means no match. An empty `text`, or one of blanks only,
  gives `{}` and so says only that the search is ready.
- None means memory can't answer now: there is no index, its first full read hasn't
  finished, its schema has no `typed` table, or it or a file of it can't be read or
  opened. While a rebuild runs, the index from before it answers.
- `TimeoutError` means `timeout_s` ran out, while the index was opened or waited for,
  while its query ran (the query is interrupted) or while the words were compared in
  Python; it is never None, so a caller that keeps what it knows on `TimeoutError` and
  drops it on None never mixes the two. Every wait, for the index's lock, for SQLite's
  and for a second try, lasts only what is left of `timeout_s`.

Left out at the read, whatever writer the harness marked: a prompt that opens with the
launcher's first line of a brief or a handoff (`Brief from launcher, launched by `,
`Handoff from launcher, launched by `, `Handoff from launcher, relaunched by `), also
inside the `<file ...>` tag Pi wraps an attached file in; with `<command-name>` or
`<command-message>` (a slash command's wrapper) or an output wrapper sessions names
(`opens_with_output`); and on Pi, with `<file name="` or `<skill name="`, since Pi puts an
attached file's or a called skill's whole body before the typed words in one message.
Blanks before the opening are skipped. A prompt that holds such a text further on is
found, and a session whose newest match is left out answers with its newest one that
isn't.

## In the Claude apps

With its `connector` and `secrets` extras, memory serves two tools to the Claude apps
through the connector, Moxi's public MCP host: `search_memory`, which only reads, and
`recall`, a chat's recall:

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
`harness` (`antigravity`, `chat`, `claude`, `codex`, `copilot`, `grok`, `muse`, `opencode` or `pi`),
`results`, `subagents`, `scratch` and `forks` (each off by default, as the flags of
`moxi memory search`), and `limit` (1 to 20, default 8).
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

**Recent sessions.** On a connector that offers interface 6, memory gives `startup` a
section, `Recent sessions`, keyed by the call's identifier: the list a session on this
machine gets at its start, read from the session table and sessions' kept lines alone. At
most 4 lines, 2 of the identifier's own sessions (`yours: <session id>, <time>, <line>`,
from any project, the line sessions keeps for the session where there is one) and 2 of its
project's (`<project>: <session id>, <time>, <agent or harness>`), the other half filling
up when one has fewer. Each id is one `read_session` opens. The project is the one the
projects module gives for the identifier: the project of that key, else the only project
that names it as lead or associated agent, labelled as its root folder is; with no such
project, two that name it, or without the `projects` extra, the section lists the chat's
own sessions only. Scratch, fork and unsettled sessions are left out, as from the start
lists. A chat has no session in the table, so none is left out, and a chat that calls
`startup` again after its first session was stored sees that session too.
Every line passes the chat redaction, the project's and agent's names and a session's kept
line included; an own row that comes back unscanned with its line is shown without it when
that passes. The state store is opened read-only, each step capped as the start lists'
are, and the kept lines are waited for 0.2 s at most and never past 1.4 s from the call's
start, so a locked or slow store never holds `startup`. The section shows nothing (`off`) with no store, a store
another version of memory wrote, one that doesn't answer in time, the redaction unable to
run, or nothing to list. It stands after every other section, so a full `startup` drops
it first.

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

**`recall`** gives a chat a recall of its own ("In a chat" under "Recall"). The
chat calls it at the start of every turn. Inputs: `conversation` (required: a label the
chat makes up once per conversation, from its topic and the time, 8 to 40 lowercase
letters, digits and hyphens, such as `kiosk-approver-1530`), `words` (what the user just
said, up to 4000 characters; left out or empty, the call only collects) and `context`
(what the conversation is about now, up to 4000 characters). The server can't tell two
chats apart, so two chats share pieces only when both make up the same label.

It answers `pieces`, each piece not handed over before, oldest first: `id` (the
launch's request id), `for_words` (the head of the words it answers), `age_s`, `stale`
and `text`. A piece is `stale` when a later call of the conversation carried words
before the call that hands it: it answers something said before the user's last words,
and the text part says "earlier:" before it. Beside the pieces: `started` (the new
recall's id, or null), `skipped` (why none started: `no-words`, `no-keyword`, `off`,
`busy`, `no-launcher` or `refused`), `running` (the conversation's recalls
still running) and `notes`. A recall the call starts has no piece in that answer; its
pieces come at later calls.

A piece is handed once: when the answer is written, its pieces are marked handed; when
it isn't, they wait for the next call. A line handed in the conversation in the last six
hours is cut from later pieces. A piece not
handed within `recall.chat.drop_after_s` is dropped. At most 20 pieces go in one
answer; `notes` says how many more wait.

Every piece, its words and each note go through secrets' `chat_redact` with sessions'
path cut between its passes, as `search_memory`'s strings do, so no local path or
loopback address leaves; the text part, which joins them, is redacted again whole. A
piece that comes back unscanned is held back with a note and tried again at the next
call, and so is every piece while the sessions installed can't cut paths. It refuses `bad-input`, `not-started`, `redaction-off` and `config`
(memory's config can't be read), collecting and starting nothing; a recall that can't
start is never a refusal. The tool is listed whether the chat recall is on or off, and
each call reads `recall.chat.enabled` afresh, so turning it on needs no restart.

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
[docs/security.md](https://github.com/CodeManEthan/moxi/blob/moxi-memory-v0.1.3/packages/connector/docs/security.md).
Read it before you turn the tools on.

## Install

Linux, macOS or Windows, Python 3.12 or later with an `sqlite3` module that has FTS5, and
[uv](https://docs.astral.sh/uv/).

```sh
uv tool install moxi
moxi install memory
```

If you already have Moxi, skip the first line. Run a second time, `uv tool install moxi`
takes out every module you added.

The first line installs `moxi`, Moxi's core, which provides the `moxi` command; the second
adds memory with turns, sessions and secrets and runs its setup. The repository's README,
at [CodeManEthan/moxi](https://github.com/CodeManEthan/moxi), covers the `moxi` command
and lists the other modules. A session reaches memory through turns, so a harness needs
turns' own setup: see
[turns' README](https://github.com/CodeManEthan/moxi/tree/main/packages/turns).

## Dependencies

`moxi`, Moxi's core; `moxi-turns`, which calls the start line, the lists, the reminder and
the ingest trigger; `moxi-sessions`, through which memory reads every transcript and each
harness's retention, whose `moxi sessions read` opens a session, and which keeps the one
line each own session shows in the lists (interface 22, `descriptions`); and `moxi-secrets`,
the redaction sets. The extras `comms`, `launcher`, `notes` and `repo` add the four links
above. The extra
`connector` adds `moxi-connector`, the public MCP host, and python-stdnum, which
secrets' personal-data set runs with, and serves `search_memory` ("In the Claude apps").
The extra `secrets` names that set, `moxi-secrets[personal-data]`, and adds nothing
`connector` doesn't. memory parses no harness's transcript format itself.

## License

MIT. See [LICENSE](https://github.com/CodeManEthan/moxi/blob/moxi-memory-v0.1.3/packages/memory/LICENSE).
