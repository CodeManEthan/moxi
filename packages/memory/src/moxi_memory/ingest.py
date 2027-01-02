"""`moxi-memory-ingest`: the ingest child, the one process that writes the index.

    moxi-memory-ingest --turn HARNESS SESSION   read one session since its cursor
    moxi-memory-ingest --gone HARNESS SESSION   read one session to its end, then walk
    moxi-memory-ingest --walk                   a catch-up walk
    moxi-memory-ingest --walk --asked           a catch-up walk someone asked for
    moxi-memory-ingest --all                    read every source from its start
    moxi-memory-ingest --rebuild                build a new generation from every source
    moxi-memory-ingest --relabel                the rebuild, deriving labels again
    moxi-memory-ingest --waiting                run the request waiting, if one still is

One child writes at a time, under the writer lock, and a child that finds it held exits
at once. Every read goes through `moxi_sessions.api`, and every row through
`moxi_memory.rows`.

**A first read goes on after a turn.** The child reads the turn's session first at
normal priority, then lowers its priority and walks if the first read is open. Other
children start at low priority. A walk that reaches its end with the first read still
open pauses turn walks for an hour. A walk that gets cut off leaves no pause. The child
that finishes the first read starts one more walk when no request waits.

**Nothing asked for is lost to a held lock.** A turn's, a `gone`'s or a timer's walk
that finds the lock held leaves nothing behind: a later walk reads every source that grew.
Work someone asked for (`--walk --asked`, `--all`, `--rebuild`, `--relabel`) is a request
(`moxi_memory.state`):

1. The child records its request in the state store, then tries the writer lock once.
   A request already waiting takes it in, keeping the higher kind and the earlier time.
2. The child that takes the lock to run a request reads and clears the waiting one in
   one transaction and runs what it read; when nothing waits (another child ran it), it
   does nothing. A request written after that take keeps waiting.
3. Every child that held the writer lock reads the store after it frees the lock, also
   when it stopped on an error, and when a request waits starts a `--waiting` child to
   run it. A rebuild starts that in place of its closing walk.
4. A `--waiting` child records nothing: when it finds the lock held it exits, and the
   request stays for the holder to start on its way out.
5. A rebuild that stopped because the index in use can't be read now ("Old sessions left
   out", below) puts its request back once it freed the lock, so a later child runs it, and
   starts none for it itself.
6. While old sessions are to be taken out ("Old sessions taken out", below), a rebuild or a
   relabel is no request of its own: the removal is that rebuild.

A run killed after its take is not run again, since its request was cleared at the take;
a killed rebuild is recorded for the doctor by the next child's tidy.

**Cursors.** Each source's cursor lives in the index's `sources` table beside the rows it
produced, written in the same transaction. A cursor sessions can't trust restarts the
read, and the key's replace rule makes that harmless: a row whose key is stored is
replaced only when its text, kind or writer differs, when the same session is read
from another kind of root, or when a cloud copy's row is read again from the cloud store,
under the same session, with another label (its folder changed). So a line two sessions
share (a cloud session teleported by hand and its pulled copy hold the same uuids) is one
row, under the session read first, and keeps its label whichever is read later.

**Files read whole.** Nothing says a Grok, Muse, Antigravity or Copilot file only grows,
so a source of a harness in `WHOLE_READ` is never read from a cursor. Whoever asks, `read_source` reads
it from its start to its end, with no secret-path call known beforehand, and then, in one
transaction, leaves the index holding for it exactly what that read gave: the rows, tails
and secret-path calls the read didn't give go, the rest are written where any column
differs, and the cursor and reuse value are stored. A source's rows and tails are those
whose key lies in `key_range`. A read that fails or is killed changes nothing, so the file
still reads as changed. A read whose cursor comes back a second time with the source not
complete fails, and so does one whose file was written again between two of its batches.
memory reads each of these harnesses only through a sessions that offers the interface
`WHOLE_READ` names for it (`reader_is_right`); with an older one a child leaves the harness
out, records nothing for it, and keeps what the index holds of it, a rebuild included.

**Which sources.** The main sessions of each harness in config `harnesses`; subagents only
with `index.include_subagents` on, their rows under their main session's id and their
own agent id. A subagent that was a subconscious recall's fork (its agent id is a fork id in memory's recall log)
is never read, and any rows of it read before its id reached the log are taken out when
it is next met, since the fork holds a copy of its parent's conversation. The fork's
answers, the task notices Claude Code hands the main session for it, are left out of the
main session's rows (`moxi_memory.rows`'s "Recall answers"); a notice whose task id the
run's read of the log doesn't name reads the log again when it is within
`FORK_LOG_SLACK_S` of that read or newer. A main session that is a chat recall's agent
(its id is a
`headless_session` in memory's recall log, written before the agent starts) is never
read either, its subagents included, and any rows and tails of it already stored are
taken out. A Codex thread whose
import marks say it was imported (it is listed in Codex's imports file, or its turns
carry the import prefix) is skipped: the Claude Code transcript is the original. A
compressed Codex rollout, which sessions doesn't read, is recorded in `sources` and counted
by `not_read`. Pi has no subagents, so each Pi session is a main session. A Pi fork's file
starts with a copy of its parent's entries; the records sessions marks carried
(`is_carried`) give no rows, so a fork's rows are its own turns and the copied part is
found once, under the parent, and not at all when the parent's file is gone or in a
folder memory doesn't read.

**Copilot sessions.** Every agent of a Copilot session writes into the session's one
`events.jsonl`; sessions lists the main agent alone, and its helpers by `subagents`, each
a source of the same file with its `agent_id`. A helper's source key is
`<path>#<agent id>` (`source_key`, taken apart by `split_key`), so its rows lie outside the
main agent's `key_range` and the other way round: each agent's read replaces its own rows
alone. Every read of the file, the walk's, `read_session`'s and a waiting source's, goes
through `Ingest.read_copilot`, one read per agent, each giving that agent's lines alone:
with `index.include_subagents` on, every helper first, to any depth, then the main agent,
each its own transaction, all storing the file's reuse value taken before the first. A
helper that couldn't be read leaves the main agent's source with no reuse value, so the
next walk reads the file again; a child killed between two agents leaves the main
source's old value, with the same effect. A listing that names a part it couldn't read (a
helper whose parent can't be told is never read) leaves no reuse value either, so the next
walk that lists the file reads it again; a walk lists only the files that changed, so an
unchanged file is not read again. Once every listing was read whole, the
helpers' sources of the session that no listing names leave the index. With the setting
off no helper is read, and the rows read before stay. A helper gives no row in the session
table and no tails, as every subagent.

**Grok helpers.** A Grok helper is a session of its own in Grok's folders, tied to its
parent in the parent's folder. A run lists every Grok folder once, with no time filter,
the first time it needs to (`Ingest.grok_parents`), and `classify` files a source whose
listing names a parent under its topmost parent's id, with its own id as the agent, so the
walk, a reindex and a read of one session (the parent's, or the helper's own, which with
the setting off reads nothing) file it alike. Where the listing names no parent but the
index already files the source under another session (in a rebuild, the generation it
replaces), the source stays there. Each walk also compares the stored Grok sources with
that listing (`Ingest.grok_moved`): one filed under another session than its listed
parent is read again whole with the setting on, or taken out with it off, and its own row
leaves the session table. One the listing names no parent for, or doesn't hold, stays as
it is.

**The walk** lists every folder of each harness, its roots in sessions' order (the live
roots, any Cowork root, sessions' store of pulled cloud copies, then the archive
folders), through sessions' `corpus`, each from
that folder's last walk, and reads each source whose
reuse keys changed. A folder answered the run only when the run listed it, nothing in it
failed at any depth (a listing's `unreadable`, a read that raised, a `find` probe that
couldn't read it), and it still answered when tested again just before the run's decision
(`archive_answers(..., fresh=True)` for an archive folder, the top level listed again for
a live root; a Cowork root is not tested again). A folder whose top level lists nothing didn't answer while memory read
sources from under it, or once a listing showed it holding an entry, in any run, answered
or not. Each folder's answer goes into the index's `meta` (`moxi_memory.roots`).
A climb from a subagent to its main session asks only the folders that answered the run's
start, so it waits on no archive folder. A turn's or `gone`'s read of one session asks
every root but the archive folders. The first full read finishes once every live root
has been listed whole, is empty, or is gone. A live root that can't be listed keeps it
open. A root that was empty or gone after holding entries is listed whole on return.

**The rebuild** makes a new generation, reads every source of every folder into it, keeps
each session's label from the session table, tests the folders again and decides, takes
out what it wrote for each session it couldn't read to its end, copies from the
generation it replaces each session it keeps (every session of a harness with a folder
that didn't answer that it didn't read whole, and every session found only as compressed
rollouts), switches the pointer, removes from the table each session it found no source
for (except a row written after it started, and every row of a harness with a folder that
didn't answer, or one config `harnesses` leaves out), records the counts dropped and
kept, frees its locks and starts one child: the waiting request's when one waits, else one
walk.

**The version rebuild.** Each generation records which secrets `redact` stored its rows
(`index.stored_redact_version`). A rebuild that replaces one below the installed secrets'
`REDACT_VERSION` redacts every row again: it reads every source from its start as any
rebuild does, and then, per source, keeps everything of each source it didn't read to its
end (a gone file, a folder that didn't answer, a compressed rollout, a harness config
`harnesses` leaves out, a subagent's with `index.include_subagents` off, an imported
thread, a read that failed): its rows and tails, its `sources` row and its secret-path
calls, each kept text trimmed at its stored cut (`rows.EDGE_CHARS`), redacted again and
cut to today's sizes. It removes no session from the session table. A row of a source it
read to its end that the source no longer gives leaves, as in any rebuild, unless its
session also has a source it didn't read to its end; a row of a harness in `WHOLE_READ`
leaves either way. Nothing an ingest does starts it:
only a typed `moxi memory reindex` does, and until then an ingest stores its new rows
under the new `redact` and leaves the stored ones as they are. It records the version it
replaced (`REPLACED_KEY`), and the new generation records today's, so the next rebuild
is an ordinary one, which drops what a rebuild drops.

**Writers.** sessions is read at interface 8 (`SESSIONS_INTERFACE`), whose `writer`
names each row's writer as the row is written. A row read again whose writer differs
is replaced. A rebuild's copy keeps the writer a row was stored with, and a row copied
from a generation from before the column has none, as every row stored before it has
until a rebuild, or a walk reading a waiting source again, reads its source.

**The session table.** For each main session it reads, a child writes the label when the
row has none, the newest record's time, the launch kind, and the working folder the
transcript's header gives (the folder the label is made from) with its place in the main
work tree when it is a linked worktree, which memory's export selects sessions by, and
whether it read the session from the cloud store (`is_cloud`). A Cowork session gets no
label. A cloud copy's lines carry the folder its repository is checked out in on this
machine, where sessions found one: its label, its place in `--project` and the project's
start list, and the export follow from that folder as a local session's do. A local
session keeps the label it first got, since it ran there; a copy's folder can change, so
while its folder exists its label is made from it at each read, and a stored one that
differs is replaced (`table.relabel`, only then). A copy with no folder has no label.

**A cloud copy's name.** The row of a session read from the cloud store takes its identity
from the entry of sessions' list of cloud sessions with its store id: the identifier the
chat whose `startup` gave the id last named (`cloud_names`, read through sessions'
`CLOUD_INTERFACE` once in a run, and only when the run reads `claude`). So the copy is in
that agent's start list (`table.agent_sessions`) and named in its project's. A copy that
isn't read again (it hasn't changed) is named too: each walk first writes the names the
list holds on the rows the table already has, and a rebuild, which reads every copy,
names each as it reads it. Either way a name is
written only where it differs from the row's (`table.write_identity` moves the row's
`written`), an entry without a name writes and clears nothing, and an entry with no row
makes none. A local session's identity comes from its start listener alone. Where the
sessions installed doesn't offer `CLOUD_INTERFACE`, or its list can't be read (one warning
in the log), there are no names and the walk goes on. It
asks the launcher for the
kind of a session whose row has none or isn't settled. The kind is settled once the index
holds a model answer of the session and the launcher answered, with a kind or with none;
with no launcher interface, at that read with no kind. A launcher that can't be asked
leaves it unsettled.

**Sources waiting on a folder.** A source a walk or a rebuild couldn't read because its
folder raised (an archive folder offline, a permission or read error) waits on that
folder, recorded in the state store (`state.Waiting`); a rebuild records, in place of
what waited before, each source it tried and couldn't read and each source of the
generation it replaces in a folder that didn't answer that it didn't read. Every later
walk reads each waiting source again from its start, whatever its time, once its folder
lists, so a row a rebuild copied with no writer gets one. A source stops waiting when a
read reaches its end, when the walk finds it and chooses not to read it, when its
folder answered and the source is gone, or when its harness has left config
`harnesses`, so no walk would read it again. A rebuild with a folder that didn't answer
lists and reads that harness once more before it decides (`Ingest.walk_again`). A
compressed Codex rollout, which sessions never reads, never waits: its rows keep no
writer.
`writerless` tells the rows with no writer apart by which of these holds.

**An imported index.** While config `import.from` is set, the index came from a
project's export (`moxi_memory.importer`), and a child does nothing: it records no
request, takes no lock and reads no transcript.

**Before memory's setup.** A child first settles when memory was set up here
(`moxi_memory.old_sessions.settle`). Where setup hasn't run and nothing shows an earlier
memory, it does nothing either: setup starts the first read. A child that runs work someone
asked for (`--walk --asked`, `--all`, `--rebuild`, `--relabel`) then says so on stderr,
naming `moxi install memory --setup-only`, and exits `NOT_SET_UP_EXIT`, so a script that
asked for it doesn't take it for done; a trigger's child (a turn's, a `gone`'s, the
timer's plain `--walk`) and a `--waiting` one say it on stdout and exit 0.

**Old sessions left out.** With config `ingest.old_sessions` off, `run` gives the child the
time memory was set up here (`not_before`), whatever its mode. `rows.convert`, which makes
every row and tail read from a transcript, then leaves out each line from before it, and
every folder is listed from it on (`Ingest._list_from`), which only saves work: a source
opened for another reason goes through the same `convert`. What the index holds stays, in
a file read whole too (`_put_exactly`). A Codex thread that can hold another's lines gives
them the time of the copy, so all of it is left out when a thread above it is old or can't
be told (`Ingest.copies_old`), the turns said in it since included. The generation is marked, and a child that finds
the mark with the switch on reads everything again (`moxi_memory.old_sessions`).

A rebuild with the switch off reads the sessions since that time and keeps what the
generation it replaces holds of the rest: the stored row of each line it met and left out
(`Ingest._keep_left_out`), and everything of each source it neither read to its end nor
chose not to read, but for one that is gone and gave no old line (`Ingest.copy_unread`).

Where such a rebuild can't read the generation in use, at its start or later on, it stops
and leaves it in use (`old_sessions.IndexStays`), since a switch would lose what that one
holds of old sessions. Only one that is damaged or holds no index is replaced all the same.
One that can't be read now (it is locked or busy, or its file may not be opened) may still
take rows, so the child walks once before it ends, and its request waits again. One a newer
memory wrote takes none and no later try can read it, so its request is not put back.

**Old sessions taken out.** A rebuild that starts with the switch off while someone has
asked for old sessions to be taken out (`state.read_removal`) keeps nothing old
(`Ingest.removing`). It copies no line it left out, and of each source it neither read to
its end nor chose not to read it keeps only the stored rows that are surely new
(`old_sessions.is_surely_new`), a source that is gone among them, so no newer session goes
for want of a file. From the session table it also removes each session with no row in the
new index whose newest time is old. Then it clears the note. One that finds, once it has
read everything, that old sessions were turned on meanwhile, or that the note is gone,
drops its new generation and leaves the one in use.

The note itself is what waits, with no request for a rebuild beside it: that one would run
after the removal as an ordinary rebuild, which drops a newer session whose file is gone.
So whoever asks for a rebuild or a relabel while the note stands joins the removal
(`state.join_removal`), also one that runs already; one asked for before the note is taken
with it. A relabel asked for once a removal without one had begun leaves the note at its
end, and the child after it takes old sessions out once more, deriving labels again, which
keeps every newer session as the first did.

A `waiting` child that finds no request but finds the note does the removal, so a held lock
or a kill never loses one. Every child that held the writer lock starts that child while
the note stands, except one that tried the removal itself and didn't finish it, so one that
keeps failing starts no chain of children: the next session's end or the next command tries
again. Once one has tried, a turn's child starts none either, since turns come often. A
child that finds old sessions on clears the note (`old_sessions.forget_removal`), whoever
turned them on.

**The switch, thrown during a read.** A child that reads old sessions looks at the switch
before each harness and each source, and after each batch (`Ingest.stop_if_off`). Once it
is off the child stops: what it wrote stays, a rebuild's new generation is dropped and the
one in use stays, and one walk follows, with old sessions left out.

A failure that stops a child (config memory can't use, a redaction set that can't run) is
left as the doctor record `ingest`, which the next child that finishes clears.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import sys
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass, field
from typing import Any, NamedTuple

from . import index, labels, links, old_sessions, roots, rows, settings, state, table

#: The most bytes one `records_since` call reads; a longer source is read in batches,
#: each written with its cursor in one transaction.
MAX_BYTES = 8 * 1024 * 1024
#: How many keys one query of a rebuild names, under what any SQLite takes.
KEYS_AT_ONCE = 500
#: How long a child waits for the launcher's answer about one session.
KIND_WAIT = 1.0
#: The kinds of request that build a new generation.
REBUILDS = ("rebuild", "relabel")
#: The doctor record a failed child leaves.
RECORD = "ingest"
#: A `sources` row's reuse value for a compressed rollout.
COMPRESSED = "compressed"
#: The `meta` key a version rebuild writes: the `redact_version` of the generation it
#: replaced.
REPLACED_KEY = "replaced_redact_version"
#: How far up a chain of subagents a child looks for the main session.
MAX_DEPTH = 16
#: How long before the recall log's last read a task notice can be and still send the
#: log to be read again when its task id is not a fork the log names.
FORK_LOG_SLACK_S = 60.0
#: How a probe of sessions' `find` that couldn't read its root begins.
UNREADABLE_PROBE = "unreadable"
#: The exit code of a child run for work someone asked for that did nothing because
#: memory's setup hasn't run here.
NOT_SET_UP_EXIT = 3
#: The command that sets memory up, named when such a child exits.
SETUP_COMMAND = "moxi install memory --setup-only"


@dataclass
class Report:
    """What one child did."""

    mode: str
    busy: bool = False
    idle: bool = False
    sources: int = 0
    rows: int = 0
    tails: int = 0
    sessions: int = 0
    skipped: int = 0
    unreadable: int = 0
    compressed: int = 0
    dropped: int | None = None
    kept: int | None = None
    imported: bool = False
    not_set_up: bool = False
    switched_off: bool = False
    removed_old: bool = False
    called_off: bool = False
    is_file_left: bool = False
    finished_first_read: bool = False

    def line(self) -> str:
        if self.imported:
            return "the index came from an export (config import.from); nothing done"
        if self.not_set_up:
            return "memory isn't set up here yet; nothing done"
        if self.busy:
            return "another ingest is running; nothing done"
        if self.idle:
            return "nothing waiting: another child ran the request"
        if self.switched_off and self.mode in REBUILDS:
            return (f"{self.mode}: stopped, since old sessions were turned off; the index "
                    "in use stays")
        if self.called_off:
            return (f"{self.mode}: stopped, since old sessions aren't to be taken out any "
                    "more; the index in use stays")
        text = (f"{self.mode}: {self.sources} sources read, {self.rows} rows and "
                f"{self.tails} tails written, {self.sessions} sessions")
        if self.skipped:
            text += f", {self.skipped} imported threads skipped"
        if self.unreadable:
            text += f", {self.unreadable} unreadable"
        if self.compressed:
            text += f", {self.compressed} compressed rollouts not read"
        if self.dropped is not None:
            text += f", {self.dropped} sessions dropped"
        if self.kept is not None:
            text += f", {self.kept} kept from the last index"
        if self.removed_old:
            text += "; it holds nothing old now"
            if self.is_file_left:
                text += (", but a program still has the last index's file open, which goes "
                         "at a later read")
        if self.switched_off:
            text += "; stopped, since old sessions were turned off"
        return text


class SwitchedOff(Exception):
    """Old sessions were turned off while a child read them: it stops, keeping what it
    wrote."""


@dataclass
class Seen:
    """One folder in one run: whether the run listed it (a live root that doesn't exist
    and from which memory read nothing counts, as it holds nothing), whether whole, and
    what went wrong in it: why it was offline, why it lists nothing, and each path that
    failed with why. It answered only with none of those."""

    path: str
    is_archive: bool = False
    held_in: str = "live"
    listed: bool = False
    whole: bool = False
    absent: bool = False
    offline: str | None = None
    empty: str | None = None
    errors: dict[str, str] = field(default_factory=dict)
    #: A listing in this run showed its top level holding an entry.
    held_entries: bool = False

    def __post_init__(self) -> None:
        if self.is_archive and self.held_in == "live":
            self.held_in = "archive"
        else:
            self.is_archive = self.held_in == "archive"

    @property
    def answered(self) -> bool:
        return (self.listed and self.offline is None and self.empty is None
                and not self.errors)


#: `Ingest`'s `prior` when the run reads its own generation's records.
_OWN = object()


@dataclass(frozen=True)
class Role:
    """Whose rows a source's records become: the main session's id, and the subagent's
    own id (None for the main session itself)."""

    main: str
    agent: str | None = None


@dataclass
class Tree:
    """What one read of a session's subagents met, at every depth: the source key of
    each subagent a listing named (`named`), whether every listing was read whole
    (`whole`: each was listed or held none, named no part it couldn't read, and lay
    within `MAX_DEPTH`), and whether a subagent's read failed (`failed`)."""

    named: set[str] = field(default_factory=set)
    whole: bool = True
    failed: bool = False


#: The sessions interface memory reads at: roots, `held_in`, `session_of`, and `writer`.
SESSIONS_INTERFACE = 8
#: The sessions interface that reads uploaded chats.
CHAT_INTERFACE = 23
#: The sessions interface whose `cloud_sessions()` gives the list of cloud sessions, each
#: entry with its `store_id` and, once a `startup` named it, its `identity`.
CLOUD_INTERFACE = 18
#: The harness of the copies in sessions' cloud store.
CLOUD_HARNESS = "claude"
#: The `held_in` kinds whose sessions get no project label: a Cowork session.
UNLABELLED = (roots.COWORK,)
#: The harnesses whose files are read whole (the module's "Files read whole"), each with
#: the sessions interface from which its reader is right.
WHOLE_READ = {"grok": 13, "muse": 13, "antigravity": 15, "copilot": 21}
#: The file name after which a source key's `#<agent id>` names an agent of that file, by
#: harness: a Claude Code subagent read from a Cowork `audit.jsonl`, a Copilot helper.
AGENT_FILES = {"claude": "audit.jsonl", "copilot": "events.jsonl"}


def _primary_root(harness: str, held_in: str) -> bool:
    """Whether a root counts toward the first read of its harness."""
    return held_in == "live" or (harness == "chat" and held_in == "uploaded")


def _api():
    """sessions' API at `SESSIONS_INTERFACE`. Raises `RuntimeError` when the sessions
    installed doesn't offer it."""
    from moxi import modules

    found = modules.load("sessions", interface=SESSIONS_INTERFACE)
    if found.api is None:
        raise RuntimeError(f"memory reads sessions at interface {SESSIONS_INTERFACE}: "
                           f"{found.reason or found.state}")
    return found.api


_log = logging.getLogger("moxi.memory")


def cloud_names() -> dict[str, str]:
    """Each cloud copy's identity by its store id, from sessions' list of cloud sessions;
    an entry without a name gives none. Empty where the sessions installed doesn't offer
    `CLOUD_INTERFACE`, and where the list can't be read, which logs one warning."""
    from moxi import modules

    found = modules.load("sessions", interface=CLOUD_INTERFACE)
    if found.api is None:
        return {}
    try:
        listed = list(found.api.cloud_sessions())
    except Exception as exc:  # noqa: BLE001 - a list that can't be read names no copy
        _log.warning("memory: the list of cloud sessions can't be read, so no cloud copy "
                     "is named in this run: %s", exc)
        return {}
    names = {}
    for entry in listed:
        if not isinstance(entry, Mapping):
            continue
        sid, name = _text(entry.get("store_id")), entry.get("identity")
        if sid is not None and isinstance(name, str) and name.strip():
            names[sid] = name
    return names


def reader_is_right(harness: str) -> bool:
    """Whether sessions offers the reader memory needs for `harness`."""
    from moxi import modules

    wanted = CHAT_INTERFACE if harness == "chat" else WHOLE_READ.get(harness)
    return wanted is None or modules.load("sessions", interface=wanted).api is not None


def source_key(src) -> str:
    """A source's name in `sources`: its file, `<database>#<session>` for OpenCode,
    `<audit log path>#<agent id>` for a Claude Code subagent read from a Cowork
    `audit.jsonl`, or `<events.jsonl path>#<agent id>` for a Copilot helper, whose lines
    are in its session's file (the main agent's is the path). `split_key` takes one
    apart."""
    if src.harness == "opencode":
        return f"{src.path}#{src.session_id}"
    if (src.harness == "claude" and src.agent_id is not None
            and os.path.basename(str(src.path)) == "audit.jsonl"):
        return f"{src.path}#{src.agent_id}"
    if src.harness == "copilot" and src.agent_id is not None:
        return f"{src.path}#{src.agent_id}"
    return str(src.path)


def split_key(harness: str, skey: str) -> tuple[str, str | None]:
    """The file a source key names, and the agent it names in that file or None: a
    Claude Code `<path>/audit.jsonl#<agent>` and a Copilot `<path>/events.jsonl#<agent>`
    (`AGENT_FILES`) give the path and the agent. The key is split at its last `#` only
    when the part before it ends in a path part of that very name and the part after it
    is no path, so a `#` in a folder's name changes nothing; `/` and `\\` both end a path
    part, on any system. Every other key, an OpenCode `<database>#<session>` among them,
    is its own path with no agent."""
    name = AGENT_FILES.get(harness)
    head, sep, agent = skey.rpartition("#")
    if (name is None or not sep or not agent or "/" in agent or "\\" in agent
            or re.split(r"[\\/]", head)[-1] != name):
        return skey, None
    return head, agent


def _reuse(entry) -> str | None:
    size = getattr(entry, "size", None)
    if size is None or getattr(entry, "mtime_ns", None) is None:
        return None
    return json.dumps([entry.size, entry.mtime_ns, entry.dev, entry.ino])


def _reuse_now(src) -> str | None:
    """The reuse value a listing would give the file of `src` now, or None when it can't
    be asked."""
    try:
        st = os.stat(src.path)
    except OSError:
        return None
    return json.dumps([st.st_size, st.st_mtime_ns, st.st_dev, st.st_ino])


def _text(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def _time(value: Any) -> float | None:
    """`value` as a time, or None for sessions' unknown sentinel and anything else that
    is no number."""
    return (float(value) if isinstance(value, (int, float)) and not isinstance(value, bool)
            else None)


def _holds_copies(header) -> bool:
    """Whether a Codex thread's own file can hold lines copied from the thread above it,
    by line 1. A fork's holds them unless it only points at its history (`history_base`),
    and a spawned thread's when it says where its own begin
    (`subagent_history_start_ordinal`). Codex writes each only when it has a value, and
    sessions names the two among line 1's `unlisted_keys`."""
    meta = getattr(header, "meta", None)
    if not isinstance(meta, Mapping):
        return False
    names = meta.get("unlisted_keys") or ()
    return ("subagent_history_start_ordinal" in names
            or bool(meta.get("forked_from_id")) and "history_base" not in names)


def imported(header) -> bool:
    """Whether a Codex thread's import marks say Codex imported it from another harness:
    the imports file lists it, or its turn ids carry the import prefix."""
    marks = getattr(header, "import_marks", None)
    if marks is None:
        return False
    return marks.listed is True or marks.turn_id is True


def _spawned(header) -> bool:
    spawn = getattr(header, "spawn", None)
    return spawn is not None and spawn is not _api().UNKNOWN


def not_read(conn) -> int:
    """How many compressed Codex rollouts the index knows of whose thread has no rows:
    sessions memory could not read."""
    return conn.execute(
        "SELECT count(*) FROM sources AS s WHERE s.reuse = ? AND NOT EXISTS ("
        "SELECT 1 FROM rows AS r WHERE r.harness = s.harness "
        "AND r.session_id = s.session_id)", (json.dumps(COMPRESSED),)).fetchone()[0]


class Writerless(NamedTuple):
    """The rows that record no writer, told apart: those a `moxi memory reindex` gives
    one (`fixable`), those of a session found only as compressed Codex rollouts, which no
    reindex can read (`compressed`), and those of a session with a source waiting on a
    folder (`waiting`), which a walk reads again once the folder answers."""

    fixable: int
    compressed: int
    waiting: int


def writerless(conn, state_schema: str | None = None) -> Writerless | None:
    """The rows of the generation `conn` reads that record no writer, told apart
    (`Writerless`); None for a generation at a schema before the column. `state_schema`
    names memory's state store attached to `conn`, which says which sessions wait; with
    none, no row counts as waiting."""
    if not index.has_writer(conn):
        return None
    waits = (f"EXISTS (SELECT 1 FROM {state_schema}.waiting AS w WHERE "
             "w.harness = r.harness AND w.session_id = r.session_id)"
             if state_schema and state.has_waiting(conn, state_schema) else "0")
    waiting, compressed, total = conn.execute(
        f"SELECT coalesce(sum(w), 0), coalesce(sum(c AND NOT w), 0), count(*) FROM ("
        f"SELECT {waits} AS w, EXISTS (SELECT 1 FROM sources AS s WHERE "
        "s.harness = r.harness AND s.session_id = r.session_id AND s.reuse = ?) AS c "
        "FROM rows AS r WHERE r.writer IS NULL)", (json.dumps(COMPRESSED),)).fetchone()
    return Writerless(total - waiting - compressed, compressed, waiting)


class Ingest:
    """One child's reads into one open generation (`conn`), with the session table
    (`sc`)."""

    def __init__(self, conn, sc, config, *, mode: str = "walk", fresh: bool = False,
                 relabel: bool = False, launcher: links.Link | None = None,
                 rebuilding: bool = False, prior: Any = _OWN,
                 started: float | None = None, not_before: float | None = None,
                 versioned: bool = False, is_on: Callable[[], bool] | None = None,
                 removing: bool = False):
        """`rebuilding` for a rebuild's run, whose `prior` is the generation it replaces
        (None when there is none), `versioned` for a version rebuild's; a walk's `prior`
        is `conn` itself. A run reads folder records and what memory read from under a
        folder in `prior`. `not_before` is the time before which a line is old and left
        out, None when old lines are read. `is_on` says whether the switch for old
        sessions is on now, asked while they are read (`stop_if_off`); None for a run
        that asks nothing. `removing` for a rebuild that takes old sessions out."""
        self.conn = conn
        self.prior = conn if prior is _OWN else prior
        self.rebuilding = rebuilding
        self.versioned = versioned
        self.is_on = is_on if not_before is None else None
        self.started = time.time() if started is None else started
        self.run: dict[str, dict[str, Seen]] = {}
        self.records: dict[str, list[roots.Root]] = {}
        self.began: dict[str, float] = {}
        self.failed: dict[str, str] = {}
        self.find_roots: dict[str, list[str]] = {}
        self.begun: set[tuple[str, str]] = set()
        self.broken: set[tuple[str, str]] = set()
        self.read_whole: dict[tuple[str, str], str] = {}
        self.compressed: set[tuple[str, str]] = set()
        #: Each source this run couldn't read: `(harness, source key)` to its main
        #: session, the id `find` takes for it, and why.
        self.unread: dict[tuple[str, str], tuple[str, str, str]] = {}
        #: The sources this run read from their start to their end.
        self.from_start: set[tuple[str, str]] = set()
        #: The sources this run began to read, and those it found and chose not to
        #: read (an imported thread, a subagent with `index.include_subagents` off).
        self.touched: set[tuple[str, str]] = set()
        self.passed: set[tuple[str, str]] = set()
        #: The sessions a rebuild's second pass reads again whole.
        self.again: set[tuple[str, str]] = set()
        #: The sources waiting on a folder when the walk began, and the
        #: `(harness, folder, lookup)` groups of them it asked their folder for cleanly.
        self.waiting: list[state.Waiting] = []
        self.asked_waiting: set[tuple[str, str, str]] = set()
        self._reading: Seen | None = None
        self.sc = sc
        #: The harnesses this run reads, and those of config `harnesses` it doesn't,
        #: because the sessions installed is too old for them.
        self.harnesses = tuple(h for h in config["harnesses"] if reader_is_right(h))
        self.held_back = tuple(h for h in config["harnesses"] if h not in self.harnesses)
        self.subagents = bool(config["index.include_subagents"])
        self.policy = rows.Policy(tuple(config["redact.sets"]),
                                  int(config["index.tail_chars"]), not_before)
        #: A rebuild that takes in what was left out of the generation it replaces: what
        #: it copies from there counts as not read, so the next walk reads it.
        self.unread_copies = (rebuilding and self.prior is not None and not_before is None
                              and old_sessions.is_marked(self.prior))
        #: A rebuild that leaves old lines out keeps what the generation it replaces
        #: holds of them (the module's "Old sessions left out"); each session it copied
        #: anything of.
        self.keeps_old = (rebuilding and self.prior is not None
                          and not_before is not None and not removing)
        #: A rebuild that takes old sessions out keeps of a source it didn't read only
        #: what is surely new (the module's "Old sessions taken out").
        self.removing = removing
        self.carried: set[tuple[str, str]] = set()
        self.fresh = fresh
        self.relabel = relabel
        self.first_read_ready = False
        self._launcher = launcher
        self.labels: dict[tuple[str, str], str | None] = {}
        self.mains: dict[tuple[str, str], str] = {}
        #: Each Codex thread climbed past, to whether it is old (`_is_old_thread`).
        self._old_threads: dict[str, bool] = {}
        self.seen: set[tuple[str, str]] = set()
        self.report = Report(mode)
        self._forks: frozenset[tuple[str, str]] | None = None
        self._headless: frozenset[tuple[str, str]] | None = None
        #: The cloud copies' names by store id (`cloud_names`), read at the first need.
        self._cloud_names: dict[str, str] | None = None
        #: When the recall log was last read for `_forks`, or None before the first read.
        self._forks_at: float | None = None
        #: Each Grok source of each folder that listed, by source key, to its parent's
        #: session id or None (`grok_parents`), read at the first need; each listed
        #: session's id to its parent's; and each listed source by its key.
        self._grok: dict[str, str | None] | None = None
        self._grok_ids: dict[str, str | None] = {}
        self._grok_sources: dict[str, Any] = {}

    # -- the launcher ------------------------------------------------------------------

    def launcher(self) -> links.Link:
        if self._launcher is None:
            self._launcher = links.launcher()
        return self._launcher

    def ask_kind(self, session_id: str, *, answered: bool) -> tuple[str | None, bool]:
        """The launch kind to store and whether the kind is settled."""
        link = self.launcher()
        if link.state == links.NONE:
            return None, answered
        if not link.ready:
            return None, False
        try:
            kind = link.api.launch_kind(session_id, timeout_s=KIND_WAIT)
        except Exception:  # noqa: BLE001 - a launcher that can't be asked settles nothing
            return None, False
        return (kind if isinstance(kind, str) and kind else None), answered

    # -- labels and the table ----------------------------------------------------------

    def label_for(self, harness: str, main: str, cwd: Any, *,
                  held_in: str = "live") -> str | None:
        key = (harness, main)
        if key in self.labels:
            return self.labels[key]
        if held_in in UNLABELLED:
            self.labels[key] = None
            return None
        cwd = _text(cwd)
        label = None
        if held_in == roots.CLOUD and labels.cwd_exists(cwd):
            # A copy's folder can change: its label follows the folder it has now.
            label = labels.project_label(cwd)
            if label:
                row = table.row(self.sc, harness, main)
                if row is not None and row.label != label:
                    table.relabel(self.sc, harness, main, label)
        elif self.relabel and labels.cwd_exists(cwd):
            label = labels.project_label(cwd)
            if label:
                table.relabel(self.sc, harness, main, label)
        if not label:
            row = table.row(self.sc, harness, main)
            label = row.label if row is not None and row.label else (
                labels.project_label(cwd) if cwd else None)
        self.labels[key] = label
        return label

    def answered(self, harness: str, main: str) -> bool:
        """Whether the index holds a model answer of the main session.

        A row's key leaves out the session id, so a line a Claude `--resume` copied from
        its parent lands under whichever session was read first. A full read takes
        sources in path order, so a resume can be read before its parent; the parent's
        copied answers are then the resume's, and the parent has no answer of its own
        here, is never settled and is in no start list. The resume holds the content and
        is listed, and a session settles only on answers it holds."""
        return self.conn.execute(
            "SELECT 1 FROM rows WHERE harness = ? AND session_id = ? AND agent_id IS NULL "
            "AND kind IN ('assistant', ?) LIMIT 1", (harness, main, rows.TOOL)
        ).fetchone() is not None

    def write_table(self, harness: str, main: str, newest: float | None, cwd: Any, *,
                    held_in: str = "live") -> None:
        row = table.row(self.sc, harness, main)
        if row is None and newest is None:
            return
        label = self.label_for(harness, main, cwd, held_in=held_in)
        kind, settled = None, False
        if row is None or row.kind is None or not row.settled:
            kind, settled = self.ask_kind(main, answered=self.answered(harness, main))
        table.write_read(self.sc, harness, main,
                         newest=newest if newest is not None else row.newest,
                         label=label, kind=kind, settled=settled, cwd=_text(cwd),
                         main_cwd=labels.main_tree_cwd(_text(cwd)),
                         is_cloud=held_in == roots.CLOUD)
        if held_in == roots.CLOUD and harness == CLOUD_HARNESS:
            name = self.cloud_names().get(main)
            if name is not None:
                self._name(main, name)
        self.report.sessions += 1

    def cloud_names(self) -> dict[str, str]:
        """The cloud copies' names by store id, read once in this run, and only when it
        reads `claude`."""
        if self._cloud_names is None:
            self._cloud_names = cloud_names() if CLOUD_HARNESS in self.harnesses else {}
        return self._cloud_names

    def name_cloud_rows(self) -> None:
        """Write the names sessions' list holds on the cloud copies' rows the table has,
        each only where it differs."""
        for sid, name in self.cloud_names().items():
            self._name(sid, name)

    def _name(self, sid: str, name: str) -> None:
        row = table.row(self.sc, CLOUD_HARNESS, sid)
        if row is not None and row.is_cloud and row.identity != name:
            table.write_identity(self.sc, CLOUD_HARNESS, sid, name)

    # -- errors, and finding a session ------------------------------------------------

    def _error(self, path: str, why: str, session: tuple[str, str] | None = None) -> None:
        """An error in the folder being read: the folder didn't answer this run, and the
        session it belongs to doesn't count as read."""
        self.report.unreadable += 1
        if self._reading is not None:
            self._reading.errors.setdefault(path, why)
        if session is not None:
            self.broken.add(session)

    def _unread(self, src, main: str | None, why: str) -> None:
        """Note a source this run couldn't read, so it waits on its folder
        (`state.Waiting`)."""
        own = _text(getattr(src, "session_id", None))
        session = main or own
        if session is not None:
            self.unread[(src.harness, source_key(src))] = (session, own or session, why)

    def _clean(self, key: tuple[str, str]) -> bool:
        """Whether this run read the source `key` names from its start to its end, its
        session not one it began and couldn't read to its end."""
        main = self.read_whole.get(key)
        return (key in self.from_start and main is not None
                and (key[0], main) not in self.broken)

    def find_in(self, harness: str, session_id: str, asked: list[str] | None = None):
        """The hits of `find` for a session: in `asked` when given, else in the folders
        this run listed for the harness that answered its start, else every root but the
        archive folders. A
        folder that can't be read in it is an error in that folder."""
        api = _api()
        asked = asked if asked is not None else self.find_roots.get(harness)
        found = (api.find(harness, session_id, root=asked) if asked
                 else api.find(harness, session_id))
        for probe in found.probes:
            if probe.outcome.startswith(UNREADABLE_PROBE):
                seen = self.run.get(harness, {}).get(probe.root)
                if seen is not None:
                    seen.errors.setdefault(probe.root, probe.outcome)
        return found.hits

    # -- classifying a source ----------------------------------------------------------

    def header_of(self, src):
        api = _api()
        try:
            with api.records(src, kinds=("marker",)) as read:
                return read.header
        except (api.Unreadable, ValueError, OSError):
            return None

    def main_of(self, harness: str, parent: Any) -> str | None:
        """The main session above `parent`, climbing past subagents that spawned
        subagents."""
        start = _text(parent)
        if start is None:
            return None
        if (harness, start) in self.mains:
            return self.mains[(harness, start)]
        current = start
        for _ in range(MAX_DEPTH):
            hit = next((h for h in self.find_in(harness, current) if not h.compressed),
                       None)
            if hit is None:
                break
            if harness == "opencode" and hit.source.agent_id is None:
                break
            header = self.header_of(hit.source)
            if header is None or (harness == "codex" and not _spawned(header)):
                break
            above = _text(header.parent)
            if above is None or above == current:
                break
            current = above
        self.mains[(harness, start)] = current
        return current

    def classify(self, src, header) -> Role | None:
        """Whose rows a source gives, or None for a source skipped (an imported
        thread)."""
        own = _text(src.session_id) or _text(getattr(header, "session_id", None))
        if own is None:
            return None
        if src.harness == "codex":
            if imported(header):
                self.report.skipped += 1
                return None
            if _spawned(header):
                return Role(self.main_of("codex", header.parent) or own, own)
            return Role(own)
        if src.harness == "opencode" and src.agent_id is not None:
            return Role(self.main_of("opencode", header.parent) or own, src.agent_id)
        if src.harness == "grok":
            return self.grok_role(src, own)
        return Role(own, src.agent_id)

    # -- the switch, thrown during a read -----------------------------------------------

    def switched_off(self) -> bool:
        """Whether this run reads old sessions and the switch for them is off now."""
        return self.is_on is not None and not self.is_on()

    def stop_if_off(self) -> None:
        """Raise `SwitchedOff` when old sessions were turned off while this run reads
        them."""
        if self.switched_off():
            raise SwitchedOff

    # -- which lines are old -----------------------------------------------------------

    def copies_old(self, src, header) -> bool:
        """Whether every line of a source counts as old while old sessions are left out:
        a Codex thread that can hold copied lines (`_holds_copies`), which carry the time
        of the copy, when a thread above it is old or can't be told (`_is_old_thread`)."""
        if (self.policy.not_before is None or src.harness != "codex"
                or not _holds_copies(header)):
            return False
        return self._is_old_thread(_text(header.parent))

    def _is_old_thread(self, thread: str | None) -> bool:
        """Whether a Codex thread, or any above it up to the top, began before the time
        before which a line is old, or can't be told: not found, compressed, its first
        lines unreadable or without a time, imported from another harness, or below more
        than `MAX_DEPTH` others. Each answer is kept for the run."""
        climbed, is_old = [], True
        for _ in range(MAX_DEPTH):
            if thread is None:
                is_old = not climbed        # a copy whose parent isn't named, or the top
                break
            if thread in self._old_threads:
                is_old = self._old_threads[thread]
                break
            climbed.append(thread)
            hit = next((h for h in self.find_in("codex", thread) if not h.compressed), None)
            header = None if hit is None else self.header_of(hit.source)
            started = None if header is None else _time(header.started)
            if (started is None or started < self.policy.not_before
                    or imported(header)):
                break
            thread = _text(header.parent)
        self._old_threads.update(dict.fromkeys(climbed, is_old))
        return is_old

    # -- Grok helpers ------------------------------------------------------------------

    def grok_parents(self) -> dict[str, str | None]:
        """Each Grok source of each folder, by `source_key`, to its parent's session id or
        None, from sessions' listing of every folder with no time filter and no heads,
        read once in a run, the first time it is needed. A folder that doesn't list, or a
        listing that fails, holds no entry here."""
        if self._grok is None:
            self._grok = {}
            try:
                listings = _api().corpus("grok", heads=False)
            except Exception:  # noqa: BLE001 - a listing that fails names no parent
                listings = ()
            for listing in listings:
                if not listing.ok:
                    continue
                for entry in listing:
                    src, parent = entry.source, _text(getattr(entry, "parent_id", None))
                    skey = source_key(src)
                    self._grok[skey] = parent
                    self._grok_sources[skey] = src
                    if _text(src.session_id) is not None:
                        self._grok_ids[src.session_id] = parent
        return self._grok

    def grok_main(self, skey: str) -> str | None:
        """The session a Grok source is a helper of, by `grok_parents`: its parent's id,
        climbing past parents that are helpers themselves, at most `MAX_DEPTH`; None when
        the listing names no parent."""
        current = self.grok_parents().get(skey)
        passed = set()
        for _ in range(MAX_DEPTH):
            above = self._grok_ids.get(current) if current is not None else None
            if above is None or above in passed or above == current:
                break
            passed.add(current)
            current = above
        return current

    def grok_role(self, src, own: str) -> Role:
        """Whose rows a Grok source gives, asked by `classify` alone: a source whose
        listing names a parent is its topmost parent's helper (`grok_main`), under its own
        id as the agent. Where the listing names none (the parent's folder is gone or
        can't be read) but the index already files the source under another session than
        its own id (its `sources` row; in a rebuild, the generation it replaces), it stays
        that session's helper. Any other source, one the index holds nowhere or under its
        own id, is a session of its own."""
        skey = source_key(src)
        main = self.grok_main(skey)
        if main is not None and main != own:
            return Role(main, own)
        stored = self._filed_under(src.harness, skey)
        if stored is not None and stored != own:
            return Role(stored, own)
        return Role(own)

    def _filed_under(self, harness: str, skey: str) -> str | None:
        """The session the index files a source under: its `sources` row's, in a rebuild
        the generation it replaces; None when it holds none."""
        db = self.prior if self.rebuilding else self.conn
        if db is None:
            return None
        row = db.execute("SELECT session_id FROM sources WHERE harness = ? AND source = ?",
                         (harness, skey)).fetchone()
        return None if row is None else _text(row[0])

    def grok_moved(self, run: dict[str, Seen]) -> list:
        """Put right each Grok source the index files under another session than the one
        its listing's parent names (`grok_main`), once its folder has been listed in this
        walk: with `index.include_subagents` on it is read again whole (the items
        returned, as the walk reads them, whatever their time and reuse value), with it
        off its rows, tails, secret-path calls and `sources` row are taken out; either way
        the helper's own row leaves the session table. A source the listing names no
        parent for, one it doesn't hold, and one whose folder didn't list stay as they
        are."""
        from moxi import store

        stored = self.conn.execute("SELECT source, session_id FROM sources "
                                   "WHERE harness = 'grok'").fetchall()
        if not stored:
            return []
        out = []
        for skey, session in stored:
            main = self.grok_main(skey)
            src = self._grok_sources.get(skey)
            if main is None or src is None or session == main:
                continue
            seen = run.get(_longest(list(run), skey) or "")
            if seen is None or not seen.listed or seen.offline is not None:
                continue
            own = _text(src.session_id)
            if own is None or own == main:
                continue
            if self.subagents:
                out.append((src, None, Role(main, own), seen))
            else:
                with store.transaction(self.conn):
                    for table_name in ("rows", "tails"):
                        _put_exactly(self.conn, table_name, "grok", skey, [])
                    self.conn.execute("DELETE FROM secret_calls WHERE harness = 'grok' "
                                      "AND source = ?", (skey,))
                    self.conn.execute("DELETE FROM sources WHERE harness = 'grok' "
                                      "AND source = ?", (skey,))
                self.passed.add(("grok", skey))
            table.remove(self.sc, "grok", own)
        return out

    # -- reading one source ------------------------------------------------------------

    def recall_fork(self, harness: str, agent: str | None) -> bool:
        """Whether `agent` is a subconscious recall's fork, read from memory's recall log
        once per run."""
        if agent is None:
            return False
        self._read_log()
        return (harness, agent) in self._forks

    def _read_log(self) -> None:
        """Read memory's recall log for its fork ids, unless this run has read it since
        it was last let go."""
        if self._forks is not None:
            return
        from . import recalls

        self._forks_at = time.time()
        try:
            self._forks = recalls.fork_ids()
        except (OSError, ValueError):
            self._forks = frozenset()

    def _stale(self, when: float | None) -> bool:
        """Whether a delivery of time `when` may be newer than the run's read of the log
        (`FORK_LOG_SLACK_S` before it, or of no known time)."""
        return not (when is not None and self._forks_at is not None
                    and when < self._forks_at - FORK_LOG_SLACK_S)

    def recall_notice(self, harness: str, task_id: str, when: float | None) -> bool:
        """Whether a task notice's `task_id` is a subconscious recall's fork. An id the
        log read for this run doesn't name sends the log to be read again, once per
        notice, when the notice may be newer than that read (`FORK_LOG_SLACK_S` before
        it, or of no known time): a fork's id can reach the log just after its answer
        reaches the session."""
        if self.recall_fork(harness, task_id):
            return True
        if not self._stale(when):
            return False
        self._forks = None
        return self.recall_fork(harness, task_id)

    def leave_out_fork(self, src, skey: str, role: Role) -> None:
        """Pass a recall fork's source by, taking out any rows of it already stored."""
        from moxi import store

        self.passed.add((src.harness, skey))
        with store.transaction(self.conn):
            self.conn.execute("DELETE FROM rows WHERE harness = ? AND session_id = ? "
                              "AND agent_id = ?", (src.harness, role.main, role.agent))

    def recall_agent(self, harness: str, main: str) -> bool:
        """Whether `main` is a chat recall's agent's session, read from memory's recall
        log once per run."""
        if self._headless is None:
            from . import recalls

            try:
                self._headless = recalls.headless_sessions()
            except (OSError, ValueError):
                self._headless = frozenset()
        return (harness, main) in self._headless

    def leave_out_agent(self, src, skey: str, role: Role) -> None:
        """Pass a chat recall's agent's source by, its subagents' included, taking out
        any rows and tails of its session already stored."""
        from moxi import store

        self.passed.add((src.harness, skey))
        with store.transaction(self.conn):
            self.conn.execute("DELETE FROM rows WHERE harness = ? AND session_id = ?",
                              (src.harness, role.main))
            self.conn.execute("DELETE FROM tails WHERE harness = ? AND session_id = ?",
                              (src.harness, role.main))

    def note_compressed(self, src) -> None:
        self.report.compressed += 1
        self.conn.execute(
            "INSERT INTO sources (harness, source, session_id, cursor, reuse, read) "
            "VALUES (?, ?, ?, NULL, ?, ?) ON CONFLICT (harness, source) DO UPDATE SET "
            "reuse = excluded.reuse, read = excluded.read",
            (src.harness, source_key(src), src.session_id, json.dumps(COMPRESSED),
             time.time()))

    def read_source(self, item, header, role: Role, *, reuse: str | None = None,
                    reuse_known: bool = False, from_start: bool = False,
                    held_in: str = "live") -> bool:
        """Read one source since its cursor (from its start when `fresh` or
        `from_start`) and write its rows, tails and cursor, batch by batch. A source of a
        harness in `WHOLE_READ` is read whole and written at once (`_read_whole`), and
        stores `reuse`, or with `reuse_known` false and none given, its file's reuse value
        taken just before the read. False when the read failed. Raises `SwitchedOff`
        before the read, and after any batch but the last, when old sessions were turned
        off (`stop_if_off`); what was written stays."""
        from moxi import store

        self.stop_if_off()
        api = _api()
        src = item if isinstance(item, api.Source) else item.source
        skey = source_key(src)
        if self.recall_fork(src.harness, role.agent):
            self.leave_out_fork(src, skey, role)
            return True
        if self.recall_agent(src.harness, role.main):
            self.leave_out_agent(src, skey, role)
            return True
        if src.harness in WHOLE_READ:
            return self._read_whole(item, src, skey, header, role, reuse=reuse,
                                    reuse_known=reuse_known, held_in=held_in)
        stored = self.conn.execute("SELECT cursor FROM sources WHERE harness = ? AND "
                                   "source = ?", (src.harness, skey)).fetchone()
        cursor = None if self.fresh or from_start or stored is None else stored[0]
        if src.harness == "chat" and stored is not None and cursor is None:
            return self._read_whole(item, src, skey, header, role, reuse=reuse,
                                    reuse_known=reuse_known, held_in=held_in)
        at_start = cursor is None
        self.touched.add((src.harness, skey))
        secret = {r[0] for r in self.conn.execute(
            "SELECT call_id FROM secret_calls WHERE harness = ? AND source = ?",
            (src.harness, skey))}
        cwd = getattr(header, "cwd", None)
        label = self.label_for(src.harness, role.main, cwd, held_in=held_in)
        all_old = self.copies_old(src, header)
        newest = None
        read_any = stopped = False
        ok = True
        self.begun.add((src.harness, role.main))
        while True:
            try:
                batch = api.records_since(item, cursor, kinds=rows.KINDS,
                                          max_bytes=MAX_BYTES)
            except OSError as exc:   # sessions' Unreadable is one, a file gone another
                why = getattr(exc, "reason", None) or exc.strerror or str(exc)
                self._error(str(src.path), why, (src.harness, role.main))
                self._unread(src, role.main, why)
                ok = False
                break
            if src.harness == "chat" and cursor is not None and batch.reset:
                # A newer export can replace the chat with a different branch.
                return self._read_whole(item, src, skey, header, role, reuse=reuse,
                                        reuse_known=reuse_known, held_in=held_in)
            read_any = True
            # A Pi fork's copy of its parent's entries lands once, under the parent.
            records = [r for r in batch.records if not api.pi.is_carried(r)] \
                if src.harness == "pi" else batch.records
            got = rows.convert(records, source_key=skey, main_id=role.main,
                               agent_id=role.agent, label=label, policy=self.policy,
                               writer=api.writer, secret_calls=secret,
                               recall_fork=lambda tid, when, h=src.harness:
                               self.recall_notice(h, tid, when),
                               started=_time(getattr(header, "started", None)),
                               all_old=all_old)
            secret |= got.secret_calls
            with store.transaction(self.conn):
                self._keep_left_out(got.left_out)
                # The reuse value says that the file was read to its end, so a read cut
                # off between two batches stores none and the next walk goes on with it.
                self._write(src, skey, role, got, batch.cursor,
                            reuse if batch.complete else None, held_in=held_in)
            if got.newest is not None:
                newest = got.newest if newest is None else max(newest, got.newest)
            cursor = batch.cursor
            if batch.complete:
                self.read_whole[(src.harness, skey)] = role.main
                if at_start:
                    self.from_start.add((src.harness, skey))
                break
            stopped = self.switched_off()
            if stopped:
                break
        if read_any:
            self.report.sources += 1
            if role.agent is None:
                self.write_table(src.harness, role.main, newest, cwd, held_in=held_in)
        if stopped:
            raise SwitchedOff
        return ok

    def _read_whole(self, item, src, skey: str, header, role: Role, *,
                    reuse: str | None, reuse_known: bool = False, held_in: str) -> bool:
        """Read a source from its start to its end, then put the index where the read is
        in one transaction (the module's "Files read whole"). A read that fails writes
        nothing, its source waits on its folder, and it returns False."""
        from moxi import store

        key, session = (src.harness, skey), (src.harness, role.main)
        cwd = getattr(header, "cwd", None)
        label = self.label_for(src.harness, role.main, cwd, held_in=held_in)
        self.touched.add(key)
        self.begun.add(session)
        if reuse is None and not reuse_known:
            reuse = _reuse_now(src)     # before the read: a later write then shows
        try:
            got, cursor = self._gather(item, skey, role, label)
        except OSError as exc:   # sessions' Unreadable is one, a file gone another
            why = getattr(exc, "reason", None) or exc.strerror or str(exc)
            self._error(str(src.path), why, session)
            self._unread(src, role.main, why)
            return False
        with store.transaction(self.conn):
            self._replace(src.harness, skey, role, got, cursor, reuse, held_in=held_in)
        self.read_whole[key] = role.main
        self.from_start.add(key)
        self.report.sources += 1
        if role.agent is None:
            self.write_table(src.harness, role.main, got.newest, cwd, held_in=held_in)
        return True

    def _gather(self, item, skey: str, role: Role,
                label: str | None) -> tuple[rows.Converted, str]:
        """Everything a source gives, read from its start to its end, and the cursor at
        its end. Raises `OSError` when it can't be read to its end: the read fails, gives
        a cursor it gave before without saying complete, or starts over because the file
        was written again. Raises `SwitchedOff` between two batches when old sessions were
        turned off."""
        api = _api()
        out, placed = rows.Converted(), rows.Placed()
        kinds = rows.kinds_read(getattr(item, "source", item).harness)
        cursor, given = None, set()
        started, is_first = None, True
        while True:
            batch = api.records_since(item, cursor, kinds=kinds, max_bytes=MAX_BYTES)
            if batch.reset and cursor is not None:
                raise OSError("the file was written again while it was read")
            if is_first and batch.records:
                # Only the first line's own time: a later one's would hide older lines
                # with no time before it.
                started, is_first = _time(batch.records[0].time), False
            got = rows.convert(batch.records, source_key=skey, main_id=role.main,
                               agent_id=role.agent, label=label, policy=self.policy,
                               writer=api.writer, secret_calls=out.secret_calls,
                               placed=placed, started=started)
            out.rows += got.rows
            out.tails += got.tails
            out.secret_calls |= got.secret_calls
            out.left_out |= got.left_out
            if got.newest is not None:
                out.newest = (got.newest if out.newest is None
                              else max(out.newest, got.newest))
            cursor = batch.cursor
            if batch.complete:
                return out, cursor
            if cursor in given:
                raise OSError("the read made no progress: sessions gave the same cursor "
                              "twice and never said the file was read to its end")
            given.add(cursor)
            self.stop_if_off()

    def _replace(self, harness: str, skey: str, role: Role, got: rows.Converted,
                 cursor: str, reuse: str | None, *, held_in: str) -> None:
        """Leave the index holding for one source exactly what `got` holds, and beside it
        the stored rows and tails of the lines `got` left out as old, each row under the
        session and agent the source has now."""
        self._keep_left_out(got.left_out)
        session_id = role.main if harness == "chat" else None
        self.report.rows += _put_exactly(
            self.conn, "rows", harness, skey,
            [{**vars(r), "held_in": held_in} for r in got.rows], keep=got.left_out,
            session_id=session_id)
        self.report.tails += _put_exactly(
            self.conn, "tails", harness, skey,
            [{**vars(t), "failed": int(t.failed), "held_in": held_in} for t in got.tails],
            keep=got.left_out, session_id=session_id)
        self.conn.executemany(
            "UPDATE rows SET session_id = ?, agent_id = ? WHERE key = ? "
            "AND (session_id IS NOT ? OR agent_id IS NOT ?)",
            [(role.main, role.agent, key, role.main, role.agent)
             for key in sorted(got.left_out)])
        self.conn.execute("DELETE FROM secret_calls WHERE harness = ? AND source = ?",
                          (harness, skey))
        self.conn.executemany(
            "INSERT INTO secret_calls (harness, source, call_id) VALUES (?, ?, ?)",
            [(harness, skey, call) for call in sorted(got.secret_calls)])
        self.conn.execute(
            "INSERT OR REPLACE INTO sources (harness, source, session_id, cursor, reuse, "
            "read) VALUES (?, ?, ?, ?, ?, ?)",
            (harness, skey, role.main, cursor, reuse, time.time()))

    def _write(self, src, skey: str, role: Role, got: rows.Converted, cursor: str,
               reuse: str | None, *, held_in: str = "live") -> None:
        c = self.conn
        if got.rows:
            cur = c.executemany(
                "INSERT INTO rows (key, harness, session_id, agent_id, label, time, "
                "turn_id, kind, text, writer, held_in) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT (key) DO UPDATE SET harness = excluded.harness, "
                "session_id = excluded.session_id, agent_id = excluded.agent_id, "
                "label = excluded.label, time = excluded.time, turn_id = excluded.turn_id, "
                "kind = excluded.kind, text = excluded.text, writer = excluded.writer, "
                "held_in = excluded.held_in "
                "WHERE rows.text IS NOT excluded.text OR rows.kind IS NOT excluded.kind "
                "OR rows.writer IS NOT excluded.writer OR (rows.held_in IS NOT "
                "excluded.held_in AND rows.session_id IS excluded.session_id) "
                "OR (rows.label IS NOT excluded.label AND rows.held_in IS 'cloud' "
                "AND excluded.held_in IS 'cloud' "
                "AND rows.session_id IS excluded.session_id)",
                [(r.key, r.harness, r.session_id, r.agent_id, r.label, r.time, r.turn_id,
                  r.kind, r.text, r.writer, held_in) for r in got.rows])
            self.report.rows += max(cur.rowcount, 0)
        if got.tails:
            cur = c.executemany(
                "INSERT INTO tails (key, harness, session_id, label, time, turn_id, "
                "failed, text, held_in) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT (key) DO UPDATE SET harness = excluded.harness, "
                "session_id = excluded.session_id, label = excluded.label, "
                "time = excluded.time, turn_id = excluded.turn_id, "
                "failed = excluded.failed, text = excluded.text, "
                "held_in = excluded.held_in "
                "WHERE tails.text IS NOT excluded.text OR tails.failed IS NOT excluded.failed "
                "OR (tails.held_in IS NOT excluded.held_in "
                "AND tails.session_id IS excluded.session_id) "
                "OR (tails.label IS NOT excluded.label AND tails.held_in IS 'cloud' "
                "AND excluded.held_in IS 'cloud' "
                "AND tails.session_id IS excluded.session_id)",
                [(t.key, t.harness, t.session_id, t.label, t.time, t.turn_id,
                  1 if t.failed else 0, t.text, held_in) for t in got.tails])
            self.report.tails += max(cur.rowcount, 0)
        if got.secret_calls:
            c.executemany("INSERT OR IGNORE INTO secret_calls (harness, source, call_id) "
                          "VALUES (?, ?, ?)",
                          [(src.harness, skey, call) for call in sorted(got.secret_calls)])
        c.execute("INSERT INTO sources (harness, source, session_id, cursor, reuse, read) "
                  "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (harness, source) DO UPDATE SET "
                  "session_id = excluded.session_id, cursor = excluded.cursor, "
                  "reuse = COALESCE(excluded.reuse, sources.reuse), read = excluded.read",
                  (src.harness, skey, role.main, cursor, reuse, time.time()))

    # -- one session, and the walk -----------------------------------------------------

    def read_subagents(self, item, role: Role, depth: int = 0, *,
                       from_start: bool = False, held_in: str = "live", header: Any = None,
                       reuse: str | None = None, tree: Tree | None = None) -> Tree:
        """Read each subagent sessions' `subagents` lists under `item`, and below a
        subagent that isn't Claude Code's (whose session's listing holds every agent) the
        subagents it lists, to `MAX_DEPTH`; returns what the listings named and how the
        reads went (`Tree`). Each subagent's read is its own (`read_source`). `header`,
        when given, stands for each subagent's own: a Copilot helper's lines are in its
        session's file, which is read once per agent. `reuse`, when given, is the reuse
        value each subagent's read stores."""
        api = _api()
        tree = Tree() if tree is None else tree
        if depth >= MAX_DEPTH:
            tree.whole = False
            return tree
        listing = api.subagents(item)
        if listing.state != "listed" or listing.unreadable_parts:
            tree.whole = tree.whole and listing.state == "none"
        if listing.state != "listed":
            return tree
        for sub in listing:
            tree.named.add(source_key(sub.source))
            sub_header = header if header is not None else self.header_of(sub.source)
            agent = _text(sub.agent_id) or _text(sub.source.agent_id) or \
                _text(sub.source.session_id)
            sub_role = Role(role.main, agent)
            if sub_header is None:
                self._error(str(sub.source.path), "its first lines can't be read",
                            (sub.source.harness, role.main))
                self._unread(sub.source, role.main, "its first lines can't be read")
                tree.failed = True
                tree.whole = False      # its own listing is not asked
                continue
            if not self.read_source(sub, sub_header, sub_role, reuse=reuse,
                                    reuse_known=reuse is not None, from_start=from_start,
                                    held_in=held_in):
                tree.failed = True
            if sub.source.harness != "claude":
                self.read_subagents(sub, sub_role, depth + 1, from_start=from_start,
                                    held_in=held_in, header=header, reuse=reuse, tree=tree)
        return tree

    def read_copilot(self, item, header, role: Role, *, reuse: str | None = None,
                     from_start: bool = False, held_in: str = "live") -> None:
        """Read one Copilot session's file, every agent's lines on their own, each agent
        its own read and transaction (the module's "Copilot sessions"): the file's reuse
        value is taken once, before anything is read (`reuse` when the listing gave it);
        with `index.include_subagents` on every helper is read first, to any depth
        (`read_subagents`), each storing that value; then the main agent. Its source
        stores the value too, unless a helper couldn't be read or a listing named a part
        it couldn't read: then it stores none. After a helper that couldn't be read the
        next walk reads the file again; after a part a listing couldn't read, the next
        walk that lists the file reads it again, and a walk lists only files that changed.
        Once every listing was read whole and the main agent was read, each helper's
        source of this session (`<path>#<agent>`) that no listing names leaves the index:
        its rows, tails, secret-path calls and `sources` row. With the setting off no
        helper is read and none is taken out."""
        api = _api()
        src = item if isinstance(item, api.Source) else item.source
        if reuse is None:
            reuse = _reuse_now(src)
        tree = None
        stored = reuse
        if self.subagents:
            tree = self.read_subagents(item, role, from_start=from_start, held_in=held_in,
                                       header=header, reuse=reuse)
            if tree.failed or not tree.whole:
                stored = None
        ok = self.read_source(item, header, role, reuse=stored, reuse_known=True,
                              from_start=from_start, held_in=held_in)
        if ok and tree is not None and tree.whole:
            self._take_out_helpers(src, role, tree.named)

    def _take_out_helpers(self, src, role: Role, named: set[str]) -> None:
        """Take out of the index each helper's source of `src`'s file that session
        `role.main` holds and `named` doesn't: its rows, tails, secret-path calls and
        `sources` row, each source in a transaction of its own."""
        from moxi import store

        path = str(src.path)
        held = [skey for (skey,) in self.conn.execute(
            "SELECT source FROM sources WHERE harness = ? AND session_id = ?",
            (src.harness, role.main))
            if skey not in named and split_key(src.harness, skey)[0] == path
            and split_key(src.harness, skey)[1] is not None]
        for skey in held:
            with store.transaction(self.conn):
                for table_name in ("rows", "tails"):
                    _put_exactly(self.conn, table_name, src.harness, skey, [])
                self.conn.execute("DELETE FROM secret_calls WHERE harness = ? AND source = ?",
                                  (src.harness, skey))
                self.conn.execute("DELETE FROM sources WHERE harness = ? AND source = ?",
                                  (src.harness, skey))

    def read_session(self, harness: str, session_id: str) -> None:
        """Read one session's sources since their cursors, and its subagents' when
        `index.include_subagents` is on (a Copilot session's file as `read_copilot`
        reads it)."""
        if harness not in self.harnesses:
            return
        found = _api().find(harness, session_id)
        held_in = found.held_in or "live"
        for hit in found.hits:
            if hit.compressed:
                self.note_compressed(hit.source)
                continue
            reuse = _reuse_now(hit.source) if harness in ("chat", "copilot") else None
            header = self.header_of(hit.source)
            if header is None:
                self.report.unreadable += 1
                self._unread(hit.source, None, "its first lines can't be read")
                continue
            role = self.classify(hit.source, header)
            if role is None or (role.agent is not None and not self.subagents):
                continue
            if harness == "copilot":
                self.read_copilot(hit.source, header, role, reuse=reuse, held_in=held_in)
                continue
            self.read_source(hit.source, header, role, reuse=reuse, held_in=held_in)
            if self.subagents and role.agent is None:
                self.read_subagents(hit.source, role, held_in=held_in)

    def walk(self, *, full: bool = False) -> None:
        """List every folder of each harness through sessions' `corpus` and read each
        source that changed since that folder's last walk (with `full`, every source),
        read again from its start each source waiting on a folder this run listed (not
        in a rebuild, which reads every source), then test the folders again and record
        each one's answer (`moxi_memory.roots`) and, outside a rebuild, which sources
        wait on a folder now (`state.Waiting`). Before it lists, a walk names the cloud
        copies' rows the table has (`name_cloud_rows`); a rebuild reads every copy, so
        each copy's row is named as it is read, and the row of a copy that is gone is
        not written to keep it.
        """
        if not self.rebuilding:
            self.name_cloud_rows()
        for harness in self.harnesses:
            self._walk_harness(harness, full=full or self.fresh)
        if not self.rebuilding:
            self._read_waiting()
        self._reading = None
        self._retest()
        self._record()
        if not self.rebuilding:
            self._settle_waiting()

    def _since(self, harness: str, records: list[roots.Root]) -> dict[str, float]:
        """Each folder's last walk, for `corpus`: a folder never listed whole, or holding
        a failed path no session can be named for, is left out and listed whole."""
        since = {}
        for rec in records:
            if (rec.listed_whole and rec.last_walk_at is not None
                    and all(_session_of(harness, rec.path, p) for p in rec.retry)):
                since[rec.path] = rec.last_walk_at
        if not records and self.prior is not None:
            # An index written before folder records: its live root's last walk.
            last = index.meta_get(self.prior, f"last_walk.{harness}")
            if last is not None and index.meta_get(self.prior, "first_read") == "1":
                since[str(_api().root(harness))] = float(last)
        return since

    def _list_from(self, harness: str,
                   last_walks: dict[str, float] | None) -> dict[str, float] | None:
        """The time `corpus` lists each folder from: its last walk (`last_walks`, None in a
        full read), and with old sessions left out no earlier than the time before which a
        line is old, for every folder."""
        from_time = self.policy.not_before
        if from_time is None:
            return last_walks
        listed = {str(root.path): from_time for root in _api().roots(harness)}
        for path, walked_at in (last_walks or {}).items():
            listed[path] = max(walked_at, from_time)
        return listed

    def _walk_harness(self, harness: str, *, full: bool) -> None:
        self.stop_if_off()
        api = _api()
        records = roots.read(self.prior, harness) if self.prior is not None else []
        if self.unread_copies:
            records = roots.never_listed(records)
        self.records[harness] = records
        held_at = {r.path: r.held_entries_at for r in records}
        retry = {r.path: r.retry for r in records}
        self.began.setdefault(harness, time.time())   # a second pass keeps the first's
        try:
            since = None if full else self._since(harness, records)
            listings = api.corpus(harness, since=self._list_from(harness, since),
                                  heads=True)
        except Exception as exc:  # noqa: BLE001 - an error in every folder of the harness
            self.failed[harness] = f"sessions can't list this harness's folders: {exc}"
            return
        run = self.run.setdefault(harness, {})
        if listings:
            self.find_roots[harness] = [listings[0].root, *(
                each.root for each in listings[1:] if each.ok)]
        found: list[tuple[Any, Any, Role, Seen]] = []
        compressed = 0
        whole_count = 0
        read_paths: set[str] = set()
        for listing in listings:
            held_in = getattr(listing, "held_in", "archive" if listing.is_archive else "live")
            primary = _primary_root(harness, held_in)
            seen = Seen(listing.root, is_archive=listing.is_archive, held_in=held_in,
                        whole=since is None or listing.root not in since)
            run[listing.root] = seen
            self._reading = seen
            if not listing.ok:
                # OpenCode's database listing does not set `absent`.
                absent = listing.absent or (
                    primary and harness == "opencode" and _top_now(listing.root)[0] == "absent")
                if absent and primary:
                    seen.absent = True
                    seen.empty = _lists_nothing(roots.held(self.prior, harness, listing.root),
                                                held_at.get(listing.root))
                    if seen.empty is None:
                        seen.listed = True
                else:
                    seen.offline = listing.reason or "it can't be listed"
                continue
            seen.listed = True
            if listing.empty:
                seen.empty = _lists_nothing(roots.held(self.prior, harness, listing.root),
                                            held_at.get(listing.root))
            else:
                seen.held_entries = True
            for rel, why in listing.unreadable:
                seen.errors.setdefault(os.path.join(listing.root, rel), why)
            for entry in listing:
                src = entry.source
                read_paths.add(str(src.path))
                read_paths.add(source_key(src))
                if entry.compressed:
                    compressed += 1
                    self.note_compressed(src)
                    if src.session_id:
                        self.seen.add((harness, src.session_id))
                        self.compressed.add((harness, src.session_id))
                    continue
                header = entry.header or self.header_of(src)
                if header is None:
                    main = src.session_id if src.agent_id is None else None
                    self._error(str(src.path), "its first lines can't be read",
                                (harness, main) if main else None)
                    self._unread(src, main, "its first lines can't be read")
                    if main:
                        self.seen.add((harness, main))
                    continue
                role = self.classify(src, header)
                if role is None:
                    self.passed.add((harness, source_key(src)))
                    continue
                if role.agent is None:
                    self.seen.add((harness, role.main))
                if role.agent is None or self.subagents:
                    found.append((entry, header, role, seen))
                else:
                    self.passed.add((harness, source_key(src)))
            if seen.whole:
                whole_count += len(listing)
            for path in retry.get(listing.root, ()):
                if path not in read_paths:
                    found += self._retry(harness, listing.root, path, seen)
        if run and next(iter(run.values())).whole:
            # A whole listing: how many sources this run will record, so a search
            # during the first full read can say how far it is.
            index.meta_set(self.conn, f"listed.{harness}",
                           sum(1 for _, _, role, _ in found
                               if role.agent is None or self.subagents) + compressed)
        if harness == "grok":
            found += self.grok_moved(run)
        found.sort(key=lambda item: item[2].agent is not None)   # mains, then subagents
        for item, header, role, seen in found:
            self._reading = seen
            src = item if isinstance(item, _api().Source) else item.source
            key = (harness, source_key(src))
            if key in self.read_whole and (harness, role.main) not in self.again:
                continue    # a second pass: read to its end already
            reuse = _reuse(item)
            if not self.fresh and reuse is not None:
                stored = self.conn.execute(
                    "SELECT reuse FROM sources WHERE harness = ? AND source = ?",
                    (harness, source_key(item.source))).fetchone()
                if stored is not None and stored[0] == reuse:
                    continue
            if harness == "copilot":
                self.read_copilot(item, header, role, reuse=reuse, held_in=seen.held_in)
                continue
            self.read_source(item, header, role, reuse=reuse, held_in=seen.held_in)
            if (isinstance(item, _api().Source) and self.subagents and role.agent is None
                    and harness == "claude"):
                self.read_subagents(item, role, held_in=seen.held_in)
        self._reading = None

    def _retry(self, harness: str, root: str, path: str, seen: Seen) -> list:
        """The sources of the session a path that failed at an earlier walk belongs to,
        found in its folder again; none when the session is gone from it."""
        session_id = _session_of(harness, root, path)
        if session_id is None:
            return []
        out = []
        for hit in self.find_in(harness, session_id, [root]):
            if hit.compressed:
                self.note_compressed(hit.source)
                continue
            header = self.header_of(hit.source)
            if header is None:
                self._error(str(hit.source.path), "its first lines can't be read",
                            (harness, session_id))
                self._unread(hit.source, session_id, "its first lines can't be read")
                continue
            role = self.classify(hit.source, header)
            if role is not None and (role.agent is None or self.subagents):
                if role.agent is None:
                    self.seen.add((harness, role.main))
                out.append((hit.source, header, role, seen))
        return out

    def _retest(self, harnesses: list[str] | None = None) -> None:
        """The test just before the run's decision: every archive folder that has answered
        so far is tested again by sessions, taking no kept answer (all at once, one wait),
        and each live root's top level is listed again; any other root is not. A folder that fails then, or that
        lists nothing though memory read from it or a listing once showed it holding an
        entry (this run's included), didn't answer the run. With `harnesses`, only
        their folders are tested."""
        api = _api()
        tested = {h: run for h, run in self.run.items()
                  if harnesses is None or h in harnesses}
        archive_dirs = [s.path for run in tested.values() for s in run.values()
                        if s.is_archive and s.answered]
        answers: dict[str, Any] = {}
        why = None
        if archive_dirs:
            try:
                answers = api.archive_answers(archive_dirs, fresh=True)
            except Exception as exc:  # noqa: BLE001 - a test that can't run isn't an answer
                why = f"its test before the decision couldn't run: {exc}"
        for harness, run in tested.items():
            for s in run.values():
                if not s.answered:
                    continue
                if s.held_in == "archive":
                    answer = answers.get(s.path)
                    if answer is None or not answer.ok:
                        s.offline = why or ("didn't answer the test before the decision: "
                                            f"{getattr(answer, 'reason', None)}")
                        continue
                    top = "empty" if answer.empty else "entries"
                elif _primary_root(harness, s.held_in):
                    top, reason = _top_now(s.path)
                    if reason is not None:
                        s.offline = f"couldn't be listed at the test before the decision: {reason}"
                        continue
                    s.absent = top == "absent"
                else:
                    continue
                if top in ("absent", "empty"):
                    prev = next((r.held_entries_at for r in self.records.get(harness, [])
                                 if r.path == s.path), None)
                    s.empty = _lists_nothing(
                        roots.held(self.prior, harness, s.path),
                        self.began[harness] if s.held_entries else prev)
                else:
                    s.held_entries = True

    def harness_answered(self, harness: str) -> bool:
        """Whether every folder of `harness` answered this run."""
        return harness not in self.failed and all(
            s.answered for s in self.run.get(harness, {}).values())

    def _record(self) -> None:
        """Write each folder's answer to this run, its last walk and what failed, into
        `meta`. An empty or missing primary root doesn't hold the first read open, even
        when its earlier contents mean it hasn't answered."""
        first_read_ready = True
        for harness in self.harnesses:
            old = {r.path: r for r in self.records.get(harness, [])}
            recs: list[roots.Root] = []
            if harness in self.failed:
                first_read_ready = False
                paths = list(old)
                if not paths:
                    try:
                        paths = [str(_api().root(harness))]
                    except Exception:  # noqa: BLE001 - no root to name
                        paths = []
                for path in paths:
                    prev = old.get(path)
                    rec = self._carried(path, prev)
                    rec.why, rec.errors = roots.FAILED, 1
                    rec.first_error = (path, self.failed[harness])
                    recs.append(rec)
                roots.write(self.conn, harness, recs)
                continue
            run = self.run.get(harness, {})
            primary_ready = []
            for path, s in run.items():
                prev = old.pop(path, None)
                rec = self._carried(path, prev, held_in=s.held_in)
                if s.held_entries:          # answered or not; the last walk is apart
                    rec.held_entries_at = self.began[harness]
                failed = bool(s.errors) and s.offline is None and s.empty is None
                primary = _primary_root(harness, s.held_in)
                if primary and (s.absent or s.empty is not None):
                    # A restored folder can have files older than its former last walk.
                    rec.last_walk_at = None
                    rec.listed_whole = False
                elif s.answered or failed:
                    rec.last_walk_at = self.began[harness]
                    if s.whole:
                        rec.listed_whole = True
                if primary:
                    primary_ready.append(s.offline is None and (
                        s.absent or s.empty is not None or rec.listed_whole))
                if s.answered:
                    rec.answered, rec.since_at = True, None
                    if self.rebuilding:
                        rec.missed_rebuild_at = None
                elif s.offline is not None:
                    rec.why, rec.reason = roots.OFFLINE, s.offline
                elif s.empty is not None:
                    rec.why, rec.reason = roots.EMPTY, s.empty
                else:
                    rec.why, rec.errors = roots.FAILED, len(s.errors)
                    rec.first_error = next(iter(s.errors.items()))
                    rec.retry = tuple(s.errors)
                recs.append(rec)
            first_read_ready &= bool(primary_ready) and all(primary_ready)
            if not self.rebuilding:
                for prev in old.values():   # left until a rebuild leaves it out
                    prev.in_config = False
                    recs.append(prev)
            roots.write(self.conn, harness, recs)
            primary_rec = next((r for r in recs if _primary_root(harness, r.held_in)), None)
            if primary_rec is not None and primary_rec.last_walk_at is not None:
                index.meta_set(self.conn, f"last_walk.{harness}", primary_rec.last_walk_at)
        self.first_read_ready = first_read_ready

    def _carried(self, path: str, prev: roots.Root | None, *,
                 is_archive: bool | None = None,
                 held_in: str | None = None) -> roots.Root:
        """A new record of `path` for this run, not answered, carrying from `prev` what
        a run that didn't read the folder keeps: its last walk, whether it was listed
        whole (a rebuild starts a live root's afresh), since when it hasn't answered, the
        last rebuild it missed, and when a listing last showed it holding an entry."""
        if held_in is None:
            if is_archive is not None:
                kind = "archive" if is_archive else "live"
            elif prev is not None:
                kind = prev.held_in
            else:
                kind = "live"
        else:
            kind = held_in
        rec = roots.Root(path, held_in=kind, run_at=self.started)
        if prev is not None:
            rec.last_walk_at = prev.last_walk_at
            rec.listed_whole = prev.listed_whole and (kind != "live" or not self.rebuilding)
            rec.missed_rebuild_at = prev.missed_rebuild_at
            rec.held_entries_at = prev.held_entries_at
            if not prev.answered and prev.since_at:
                rec.since_at = prev.since_at
        if rec.since_at is None:
            rec.since_at = self.started
        if self.rebuilding:
            rec.missed_rebuild_at = self.started
        return rec

    # -- sources waiting on a folder ---------------------------------------------------

    def _read_waiting(self) -> None:
        """Read again, from its start and whatever its time, each source waiting on a
        folder (`state.Waiting`) whose folder this run listed: sessions' `find` names it
        there by its `lookup`, and its session is read as `read_session` reads one, its
        subagents with it when `index.include_subagents` is on. A folder that still
        doesn't list leaves its sources waiting."""
        self.waiting = state.read_waiting(self.sc)
        groups: dict[tuple[str, str, str], list[state.Waiting]] = {}
        for w in self.waiting:
            groups.setdefault((w.harness, w.root_dir, w.lookup), []).append(w)
        for (harness, root_dir, lookup), items in groups.items():
            if harness not in self.harnesses or harness in self.failed:
                continue
            seen = self.run.get(harness, {}).get(root_dir)
            if (seen is None or not seen.listed or seen.offline is not None
                    or seen.empty is not None):
                continue
            if all(self._clean((harness, w.source)) for w in items):
                continue
            self._reading = seen
            errors = len(seen.errors)
            for hit in self.find_in(harness, lookup, [root_dir]):
                if hit.compressed:
                    continue
                header = self.header_of(hit.source)
                if header is None:
                    why = "its first lines can't be read"
                    self._error(str(hit.source.path), why, (harness, items[0].session_id))
                    self._unread(hit.source, items[0].session_id, why)
                    continue
                role = self.classify(hit.source, header)
                if role is None or (role.agent is not None and not self.subagents):
                    self.passed.add((harness, source_key(hit.source)))
                    continue
                if harness == "copilot":
                    self.read_copilot(hit.source, header, role, from_start=True,
                                      held_in=seen.held_in)
                    continue
                self.read_source(hit.source, header, role, from_start=True,
                                 held_in=seen.held_in)
                if self.subagents and role.agent is None:
                    self.read_subagents(hit.source, role, from_start=True,
                                        held_in=seen.held_in)
            if len(seen.errors) == errors:
                self.asked_waiting.add((harness, root_dir, lookup))
        self._reading = None

    def _settle_waiting(self) -> None:
        """Write which sources wait on a folder after this walk: each it couldn't read
        is added, and one waiting is cleared when this run read it from its start to its
        end, found it and chose not to read it, or asked its folder cleanly and the
        source is gone (its file no longer exists, or `find` no longer names it), and
        when its harness has left config `harnesses`, since no walk reads it again."""
        now = time.time()
        add = []
        for (harness, skey), (session, lookup, why) in self.unread.items():
            root_dir = self._root_of(harness, skey)
            if root_dir is not None and not self._clean((harness, skey)):
                add.append(state.Waiting(harness, skey, session, lookup, root_dir, why,
                                         now))
        adding = {(w.harness, w.source) for w in add}
        cleared = []
        for w in self.waiting:
            key = (w.harness, w.source)
            if key in adding:
                continue
            if w.harness in self.held_back:
                continue
            if (w.harness not in self.harnesses or self._clean(key) or key in self.passed
                    or (not self.subagents and _is_subagent_key(w.harness, w.source))):
                cleared.append(key)
            elif ((w.harness, w.root_dir, w.lookup) in self.asked_waiting
                  and key not in self.touched and is_gone(w.harness, w.source)):
                cleared.append(key)
        if add or cleared:
            state.write_waiting(self.sc, add, cleared)

    def _root_of(self, harness: str, skey: str) -> str | None:
        """The folder of `harness` that holds the source `skey` names: the longest of
        this run's folders, the folders recorded before and sessions' roots that it lies
        under; None when none does."""
        paths = [*self.run.get(harness, {}), *(r.path for r in self.records.get(harness, []))]
        try:
            paths.extend(str(hr.path) for hr in _api().roots(harness))
        except Exception:  # noqa: BLE001 - no roots to name
            pass
        return _longest(paths, skey)

    def _unanswered(self, harness: str) -> dict[str, str]:
        """Each folder of `harness` that didn't answer this run, with why: every folder
        known when sessions couldn't list the harness at all."""
        if harness in self.failed:
            paths = [r.path for r in self.records.get(harness, [])]
            try:
                paths.append(str(_api().root(harness)))
            except Exception:  # noqa: BLE001 - no live root to name
                pass
            return dict.fromkeys(paths, self.failed[harness])
        return {s.path: (s.offline or s.empty or next(iter(s.errors.values()), None)
                         or "it didn't answer")
                for s in self.run.get(harness, {}).values() if not s.answered}

    def walk_again(self) -> None:
        """A rebuild's second try at each harness with a folder that didn't answer its
        first pass, before it decides: its archive folders are tested afresh, its
        folders listed again, and each source read that the first pass didn't read to
        its end, every source of a session it couldn't read to its end included; then
        those folders are tested and recorded again."""
        harnesses = [h for h in self.harnesses if not self.harness_answered(h)]
        if not harnesses:
            return
        api = _api()
        archive_dirs = [s.path for h in harnesses for s in self.run.get(h, {}).values()
                        if s.is_archive]
        if archive_dirs:
            try:
                api.archive_answers(archive_dirs, fresh=True)
            except Exception:  # noqa: BLE001 - the listing below tests them itself
                pass
        for harness in harnesses:
            again = {key for key in self.broken if key[0] == harness}
            self.broken -= again
            self.again |= again
            self.failed.pop(harness, None)
            self._walk_harness(harness, full=True)
        self._reading = None
        self._retest(harnesses)
        self._record()

    def rebuild_waiting(self) -> list[state.Waiting]:
        """The sources a rebuild leaves waiting on a folder: each it tried and couldn't
        read to its end, and each source of the generation it replaces that lies in a
        folder that didn't answer and that it didn't read. A compressed rollout, a
        session it read cleanly from another folder, and a Claude Code subagent's file or a
        Copilot helper with `index.include_subagents` off never wait."""
        now = time.time()
        out: dict[tuple[str, str], state.Waiting] = {}
        for (harness, skey), (session, lookup, why) in self.unread.items():
            root_dir = self._root_of(harness, skey)
            if root_dir is not None and not self._clean((harness, skey)):
                out[(harness, skey)] = state.Waiting(harness, skey, session, lookup,
                                                     root_dir, why, now)
        if self.prior is None:
            return list(out.values())
        done = self.begun - self.broken
        compressed = json.dumps(COMPRESSED)
        for harness in self.harnesses:
            down = self._unanswered(harness)
            if not down:
                continue
            for skey, session, reuse in self.prior.execute(
                    "SELECT source, session_id, reuse FROM sources WHERE harness = ? "
                    "AND session_id IS NOT NULL", (harness,)).fetchall():
                key = (harness, skey)
                if (reuse == compressed or key in out or self._clean(key)
                        or (harness, session) in done
                        or (not self.subagents and _is_subagent_key(harness, skey))):
                    continue
                root_dir = _longest(down, skey)
                if root_dir is not None:
                    out[key] = state.Waiting(harness, skey, session,
                                             _lookup(harness, root_dir, skey) or session,
                                             root_dir, down[root_dir], now)
        return list(out.values())

    # -- the rebuild's keep rule -------------------------------------------------------

    def take_out_broken(self) -> None:
        """Take out of this generation what the run wrote for each session it began and
        couldn't read to its end."""
        from moxi import store

        with store.transaction(self.conn):
            for harness, session_id in sorted(self.broken):
                srcs = [r[0] for r in self.conn.execute(
                    "SELECT source FROM sources WHERE harness = ? AND session_id = ?",
                    (harness, session_id))]
                self.conn.executemany(
                    "DELETE FROM secret_calls WHERE harness = ? AND source = ?",
                    [(harness, s) for s in srcs])
                for table_name in ("rows", "tails", "sources"):
                    self.conn.execute(f"DELETE FROM {table_name} WHERE harness = ? "
                                      "AND session_id = ?", (harness, session_id))

    def keeping(self) -> set[str]:
        """The harnesses whose sessions a rebuild keeps: those with a folder that didn't
        answer this run, and those the sessions installed is too old to read."""
        return {h for h in self.harnesses if not self.harness_answered(h)} | set(
            self.held_back)

    def copy_kept(self) -> int:
        """Copy from the generation this rebuild replaces each session it keeps: every
        session of a harness with a folder that didn't answer that it didn't read whole,
        and every session it found only as compressed rollouts, which sessions lists and
        doesn't read. Returns how many sessions it copied.

        A copy takes the session's rows, tails, sources with their cursors and secret-path
        calls, under the rules a stored row allows: no row of a harness config
        `harnesses` leaves out, no subagent row with `index.include_subagents` off, each
        text redacted with today's `redact.sets` and cut to today's sizes, and each row
        given the session table's label. Each row keeps the writer it was stored with."""
        from moxi import store

        old = self.prior
        if old is None:
            return 0
        keep = self.keeping()
        done = self.begun - self.broken
        copied = 0
        for harness in (*self.harnesses, *self.held_back):
            sessions = sorted({r[0] for r in old.execute(
                "SELECT session_id FROM rows WHERE harness = ? UNION "
                "SELECT session_id FROM sources WHERE harness = ? "
                "AND session_id IS NOT NULL", (harness, harness))})
            for session_id in sessions:
                key = (harness, session_id)
                if key in done or not (harness in keep or key in self.compressed):
                    continue
                with store.transaction(self.conn):
                    if self._copy_one(old, harness, session_id):
                        copied += 1
        return copied

    def _copy_one(self, old, harness: str, session_id: str) -> bool:
        stored_rows = _stored(old, "rows", _OF_SESSION, (harness, session_id))
        stored_tails = _stored(old, "tails", _OF_SESSION, (harness, session_id))
        rows_out = [r for r in stored_rows if r["agent_id"] is None or self.subagents]
        self._put_copies(rows_out, stored_tails)
        srcs = old.execute("SELECT harness, source, session_id, cursor, reuse, read "
                           "FROM sources WHERE harness = ? AND session_id = ?",
                           (harness, session_id)).fetchall()
        self._put_sources(srcs)
        for _, source, *_ in srcs:
            self.conn.executemany(
                "INSERT OR IGNORE INTO secret_calls (harness, source, call_id) "
                "VALUES (?, ?, ?)", old.execute(
                    "SELECT harness, source, call_id FROM secret_calls "
                    "WHERE harness = ? AND source = ?", (harness, source)).fetchall())
        return bool(rows_out or stored_tails or srcs)

    def _put_copies(self, stored_rows: list[dict[str, Any]],
                    stored_tails: list[dict[str, Any]]) -> None:
        """Write rows and tails of the generation this rebuild replaces (`_stored`), each
        text redacted again with today's `redact.sets` and cut to today's sizes, its
        stored cut edge trimmed first in a version rebuild (`rows.EDGE_CHARS`), and each
        under the session table's label. A copy never replaces what is written already."""
        sets, edge_chars = self.policy.sets, rows.EDGE_CHARS if self.versioned else 0
        given: dict[tuple[str, str], str | None] = {}

        def label(stored: dict[str, Any]) -> str | None:
            session = (stored["harness"], stored["session_id"])
            if session not in given:
                row = table.row(self.sc, *session)
                given[session] = row.label if row is not None and row.label else None
            return given[session] or stored["label"]

        self.conn.executemany(
            "INSERT OR IGNORE INTO rows (key, harness, session_id, agent_id, label, time, "
            "turn_id, kind, text, writer, held_in) VALUES (:key, :harness, :session_id, "
            ":agent_id, :label, :time, :turn_id, :kind, :text, :writer, :held_in)",
            [{**r, "label": label(r), "text": rows.recut_head(
                r["text"], rows.TOOL_CHARS if r["kind"] == rows.TOOL else rows.MESSAGE_CHARS,
                sets, edge_chars=edge_chars)} for r in stored_rows])
        self.conn.executemany(
            "INSERT OR IGNORE INTO tails (key, harness, session_id, label, time, turn_id, "
            "failed, text, held_in) VALUES (:key, :harness, :session_id, :label, :time, "
            ":turn_id, :failed, :text, :held_in)",
            [{**t, "label": label(t), "text": rows.recut_tail(
                t["text"], self.policy.tail_chars, sets, edge_chars=edge_chars)}
             for t in stored_tails])

    # -- what a rebuild with old sessions left out keeps -------------------------------

    def _keep_left_out(self, left_out: set[str]) -> None:
        """Copy from the generation this rebuild replaces the stored row or tail of each
        line a read met and left out as old (their keys), inside the caller's
        transaction. Does nothing in any other run."""
        if not self.keeps_old:
            return
        keys = sorted(left_out)
        for start in range(0, len(keys), KEYS_AT_ONCE):
            some = keys[start:start + KEYS_AT_ONCE]
            where = f"key IN ({', '.join('?' * len(some))})"
            stored_rows = [r for r in _stored(self.prior, "rows", where, some)
                           if self._may_copy(r["harness"], r["session_id"], r["agent_id"])]
            stored_tails = _stored(self.prior, "tails", where, some)
            self._put_copies(stored_rows, stored_tails)
            self.carried |= {(r["harness"], r["session_id"])
                             for r in (*stored_rows, *stored_tails)}

    def _may_copy(self, harness: str, session_id: str, agent: str | None) -> bool:
        """Whether a rebuild may copy a row of this session, or of its subagent `agent`:
        always in a version rebuild; in any other not a subagent's with
        `index.include_subagents` off, nor what a subconscious recall's fork or a chat
        recall's agent wrote."""
        if self.versioned:
            return True
        if self.recall_agent(harness, session_id):
            return False
        return agent is None or self.subagents and not self.recall_fork(harness, agent)

    def _is_gone(self, harness: str, skey: str, session_id: str) -> bool:
        """Whether a source of the replaced generation that this run didn't read is gone:
        its file isn't there and `find`, asked for its session, names neither it nor a
        compressed rollout. Never while a folder of its harness doesn't answer."""
        if not is_gone(harness, skey):
            return False
        root_dir = self._root_of(harness, skey)
        lookup = root_dir and _lookup(harness, root_dir, skey)
        hits = self.find_in(harness, lookup or session_id)
        return (harness not in self.keeping()
                and not any(h.compressed or source_key(h.source) == skey for h in hits))

    def kept_old(self) -> int:
        """What a rebuild that leaves old lines out, or takes them out, copies once it has
        read everything (`copy_unread`). Returns how many sessions it copied that any
        rebuild would keep: of a harness with a folder that didn't answer, or found only as
        compressed rollouts."""
        copied = self.copy_unread() - (self.begun - self.broken)
        keep = self.keeping()
        return sum(1 for key in copied if key[0] in keep or key in self.compressed)

    # -- what a rebuild keeps source by source -----------------------------------------

    def read_to_end(self) -> set[tuple[str, str]]:
        """The `(harness, source key)` of each source this run read to its end: its read
        stopped at a batch sessions marked complete, and its session isn't one the run
        began and couldn't read to its end."""
        return {key for key, main in self.read_whole.items()
                if (key[0], main) not in self.broken}

    def copy_unread(self) -> set[tuple[str, str]]:
        """Copy from the generation this rebuild replaces everything of a source it didn't
        read to its end, decided per source. Returns the sessions it copied anything of,
        and adds them to `carried`.

        A row or tail is counted against every source that may have given it: each source
        the old `sources` lists under its harness and session, the source its key names
        (`<source>@line:N` or `@offset:N`), and for an OpenCode subagent's row its own
        session's source. A row of a harness in `WHOLE_READ` is counted against the source
        its key names alone. It is copied when one of those is unread, or when none is
        known. Every unread `sources` row is copied with its cursor and reuse, and the
        secret-path calls of each. A copy never replaces what this run wrote, keeps the
        writer it was stored with, and is redacted and cut as `_put_copies` says.

        **A version rebuild** skips nothing the config leaves out: it copies every harness
        the old generation holds, and subagents' rows whether or not
        `index.include_subagents` is on.

        **Any other rebuild with old lines left out** lists only what changed since the
        time before which a line is old, so a source it didn't read is as a rule an old
        session's. It copies nothing the config leaves out (`_may_copy`, and no harness
        `harnesses` doesn't name) and nothing of a source it chose not to read
        (`passed`). It drops a source that is gone (`_is_gone`) and gave no old line, as
        every rebuild drops one that is gone.

        **A rebuild that takes old sessions out** goes by the same two rules, but of what
        they would copy it copies only the rows and tails that are surely new
        (`old_sessions.is_surely_new`), of a source that is gone too, and the `sources` row
        and secret-path calls only of a source that gave one of them."""
        from moxi import store

        old = self.prior
        if old is None:
            return set()
        settled = self.read_to_end()
        if not self.versioned:
            settled |= self.passed
        wanted = {*self.harnesses, *self.held_back}
        listed: dict[tuple[str, str], set[str]] = {}
        for harness, source, session_id in old.execute(
                "SELECT harness, source, session_id FROM sources"):
            if not (self.versioned or self.subagents
                    or not _is_subagent_key(harness, source)):
                settled.add((harness, source))
            if session_id is not None:
                listed.setdefault((harness, session_id), set()).add(source)
        sessions = sorted(set(old.execute(
            "SELECT harness, session_id FROM rows UNION "
            "SELECT harness, session_id FROM tails UNION "
            "SELECT harness, session_id FROM sources WHERE session_id IS NOT NULL")))
        copied = set()
        for harness, session_id in sessions:
            if not self.versioned and harness not in wanted:
                continue
            own = listed.get((harness, session_id), set())
            with store.transaction(self.conn):
                if self._copy_unread_one(old, harness, session_id, own, settled):
                    copied.add((harness, session_id))
        for harness, source in old.execute(
                "SELECT harness, source FROM sources WHERE session_id IS NULL").fetchall():
            if (not self.removing and (harness, source) not in settled
                    and (self.versioned or harness in wanted)):
                with store.transaction(self.conn):
                    self._copy_source(old, harness, source)
        self.carried |= copied
        return copied

    def _copy_unread_one(self, old, harness: str, session_id: str, own: set[str],
                         settled: set[tuple[str, str]]) -> bool:
        """`copy_unread` for one session, whose sources are `own`. `settled` holds the
        sources nothing is copied of. Returns whether it copied anything."""
        def counted(key: str, agent: str | None) -> set[str]:
            named = _named_source(key)
            given = set() if harness in WHOLE_READ and named is not None else set(own)
            if named is not None:
                given.add(named)
            if harness == "opencode" and agent is not None:
                given.update(f"{s.rpartition('#')[0]}#{agent}" for s in own if "#" in s)
            return given

        stored = [(r, counted(r["key"], r.get("agent_id")))
                  for name in ("rows", "tails")
                  for r in _stored(old, name, _OF_SESSION, (harness, session_id))
                  if self._may_copy(harness, session_id, r.get("agent_id"))]
        known = own.union(*(given for _, given in stored))
        unread = {s for s in known if (harness, s) not in settled}
        if not self.versioned and not self.removing:
            holds_old = {s for r, given in stored for s in given
                         if r["time"] is None or r["time"] < self.policy.not_before}
            unread -= {s for s in unread - holds_old
                       if self._is_gone(harness, s, session_id)}
        copied = [(r, given) for r, given in stored if not given or given & unread]
        if self.removing:
            is_new = old_sessions.is_surely_new([r for r, _ in stored], self.policy.not_before)
            copied = [(r, given) for r, given in copied if is_new(r)]
            unread &= set().union(*(given for _, given in copied))
        kept = [r for r, _ in copied]
        self._put_copies([r for r in kept if "agent_id" in r],
                         [r for r in kept if "agent_id" not in r])
        for source in sorted(own & unread):
            self._copy_source(old, harness, source)
        return bool(kept or own & unread)

    def held(self) -> set[tuple[str, str]]:
        """Each session the generation this run writes holds a row or a tail of."""
        return set(self.conn.execute("SELECT harness, session_id FROM rows UNION "
                                     "SELECT harness, session_id FROM tails"))

    def _copy_source(self, old, harness: str, source: str) -> None:
        """Copy one `sources` row, with its cursor and reuse, and its secret-path calls."""
        self._put_sources(old.execute(
            "SELECT harness, source, session_id, cursor, reuse, read "
            "FROM sources WHERE harness = ? AND source = ?", (harness, source)).fetchall())
        self.conn.executemany(
            "INSERT OR IGNORE INTO secret_calls (harness, source, call_id) "
            "VALUES (?, ?, ?)", old.execute(
                "SELECT harness, source, call_id FROM secret_calls "
                "WHERE harness = ? AND source = ?", (harness, source)).fetchall())

    def _put_sources(self, stored: list[tuple]) -> None:
        """Write copied `sources` rows, each with its cursor and reuse; without them, but
        for a compressed rollout, in a rebuild that takes in what was left out of the
        generation they come from."""
        if self.unread_copies:
            compressed = json.dumps(COMPRESSED)
            stored = [(harness, source, session_id, None,
                       reuse if reuse == compressed else None, read)
                      for harness, source, session_id, _, reuse, read in stored]
        self.conn.executemany(
            "INSERT OR IGNORE INTO sources (harness, source, session_id, cursor, reuse, "
            "read) VALUES (?, ?, ?, ?, ?, ?)", stored)


def _longest(paths, skey: str) -> str | None:
    """The longest of `paths` that the source `skey` names lies under (a file below it,
    or an OpenCode `<database>#<session>`); None when none."""
    best = None
    for path in paths:
        if (skey.startswith(path.rstrip(os.sep) + os.sep) or skey.startswith(path + "#")
                or skey == path) and (best is None or len(path) > len(best)):
            best = path
    return best


def _is_audit_subagent_key(harness: str, skey: str) -> bool:
    """Whether `skey` names an audit-borne Claude Code subagent (`<path>/audit.jsonl#<agent>`)."""
    return harness == "claude" and split_key(harness, skey)[1] is not None


def _key_path(harness: str, skey: str) -> str:
    """The filesystem path of `skey`: the file before an agent's `#<agent>` (`split_key`)."""
    return split_key(harness, skey)[0]


def _lookup(harness: str, root_dir: str, skey: str) -> str | None:
    """The id sessions' `find` takes for the source `skey` names in `root_dir`: an
    OpenCode session's own id, else the session sessions' `session_of` names for its
    file (a Copilot helper's is its session's)."""
    if harness == "opencode":
        return skey.rpartition("#")[2] or None
    return _session_of(harness, root_dir, skey)


def _is_subagent_key(harness: str, skey: str) -> bool:
    """Whether `skey` names a subagent read from a file of its own kind: a Claude Code
    subagent (a `/subagents/` file or an audit-borne `<path>/audit.jsonl#<agent id>`) or
    a Copilot helper (`<path>/events.jsonl#<agent id>`)."""
    if harness == "claude" and f"{os.sep}subagents{os.sep}" in skey:
        return True
    return harness in ("claude", "copilot") and split_key(harness, skey)[1] is not None


def is_gone(harness: str, skey: str) -> bool:
    """Whether the file a source key names no longer exists. An agent's key checks the
    file it names (`split_key`), so a Copilot helper isn't gone while its session's file
    is there; a key that isn't a file (an OpenCode `<database>#<session>`) is gone too,
    which its caller asks only once `find` has answered without it. A path that can't be
    checked (a folder above it unreadable) isn't gone."""
    try:
        os.lstat(_key_path(harness, skey))
    except (FileNotFoundError, NotADirectoryError):
        return True
    except OSError:
        return False
    return False


def readable_now() -> Callable[[str, str], bool]:
    """What tells, by a harness and a source key, whether a rebuild started now could read
    the file the key names: the file lies under a folder sessions reads for the harness, each
    folder down to it can be listed, and it can be opened. It reads nothing of the file, and
    asks each folder once. False for a key that isn't a file (an OpenCode
    `<database>#<session>`)."""
    api = _api()
    listed: dict[str, bool] = {}
    root_dirs: dict[str, list[str]] = {}

    def can_list(at_dir: str) -> bool:
        if at_dir not in listed:
            try:
                os.scandir(at_dir).close()
                listed[at_dir] = True
            except OSError:
                listed[at_dir] = False
        return listed[at_dir]

    def answering(harness: str) -> list[str]:
        if harness not in root_dirs:
            roots_now = api.roots(harness)
            archive_dirs = [str(r.path) for r in roots_now if r.held_in == "archive"]
            answers = api.archive_answers(archive_dirs) if archive_dirs else {}
            root_dirs[harness] = [
                str(r.path) for r in roots_now
                if r.held_in != "archive" or answers[str(r.path)].ok]
        return root_dirs[harness]

    def is_readable(harness: str, skey: str) -> bool:
        path = _key_path(harness, skey)
        root = _longest(answering(harness), path)
        if root is None:
            return False
        at_dir, below = os.path.dirname(path), path
        while len(at_dir) >= len(root) and at_dir != below:
            if not can_list(at_dir):
                return False
            at_dir, below = os.path.dirname(at_dir), at_dir
        try:
            with open(path, "rb"):
                return True
        except OSError:
            return False

    return is_readable


def _writer_column(conn) -> str:
    """What a copy selects for a row's writer from the generation it replaces: the
    column, or NULL from a generation at a schema before it."""
    return "writer" if index.has_writer(conn) else "NULL"


def _held_in_column(conn) -> str:
    """What a copy selects for a row's or tail's `held_in` from the generation it
    replaces: the column, or `'live'` from a generation at a schema before it."""
    return "coalesce(held_in, 'live')" if index.has_held_in(conn) else "'live'"


#: A `_stored` condition: the rows of one harness's session.
_OF_SESSION = "harness = ? AND session_id = ?"


def _stored(conn, table_name: str, where: str, params) -> list[dict[str, Any]]:
    """The rows of `rows` or `tails` in the generation a rebuild replaces that meet
    `where`, each its columns by name, whatever the generation's schema."""
    own = (("agent_id", "kind", _writer_column(conn)) if table_name == "rows"
           else ("failed",))
    names = ("key", "harness", "session_id", "label", "time", "turn_id", "text", "held_in",
             *(("agent_id", "kind", "writer") if table_name == "rows" else own))
    asked = ("key", "harness", "session_id", "label", "time", "turn_id", "text",
             _held_in_column(conn), *own)
    return [dict(zip(names, row)) for row in conn.execute(
        f"SELECT {', '.join(asked)} FROM {table_name} WHERE {where}", params)]


def _named_source(key: str) -> str | None:
    """The source a row's key names (`<harness>|<source>@line:N|<place>`, or
    `@offset:N`), or None for a key that names the line by the harness's own id."""
    harness, _, rest = key.partition("|")
    if harness == "chat":
        return None
    line, _, _ = rest.rpartition("|")
    source, sep, place = line.rpartition("@")
    if sep and source and (place.startswith("line:") or place.startswith("offset:")):
        return source
    return None


def key_range(harness: str, skey: str) -> tuple[str, str]:
    """The bounds, the first in and the second out, between which lie the keys of every
    row and tail that names a line of the source `skey`: those that start with
    `<harness>|<source>@`. The range ends at `@`, so a Copilot helper's keys
    (`<path>#<agent>@...`, `#` sorting before `@`) lie outside its session's main agent's
    range, and the main agent's outside each helper's."""
    start = f"{harness}|{skey}"
    return f"{start}@", f"{start}{chr(ord('@') + 1)}"


def _put_exactly(conn, table_name: str, harness: str, skey: str,
                 wanted: list[dict[str, Any]], *,
                 keep: set[str] | frozenset[str] = frozenset(),
                 session_id: str | None = None) -> int:
    """Leave `table_name` (`rows` or `tails`) holding for one source exactly `wanted`, each
    a row's columns by name: delete each stored one whose key is neither among them nor in
    `keep`, and write each that is new or differs in any column. Returns how many it
    wrote. A chat uses its session id to select its rows."""
    given = {row["key"] for row in wanted}
    if session_id is None:
        keys = (key for (key,) in conn.execute(
            f"SELECT key FROM {table_name} WHERE key >= ? AND key < ?",
            key_range(harness, skey)) if _named_source(key) == skey)
    else:
        keys = (key for (key,) in conn.execute(
            f"SELECT key FROM {table_name} WHERE {_OF_SESSION}", (harness, session_id)))
    gone = [(key,) for key in keys if key not in given and key not in keep]
    conn.executemany(f"DELETE FROM {table_name} WHERE key = ?", gone)
    if not wanted:
        return 0
    columns = list(wanted[0])
    others = [c for c in columns if c != "key"]
    done = conn.executemany(
        f"INSERT INTO {table_name} ({', '.join(columns)}) "
        f"VALUES ({', '.join(f':{c}' for c in columns)}) ON CONFLICT (key) DO UPDATE SET "
        f"{', '.join(f'{c} = excluded.{c}' for c in others)} WHERE "
        f"{' OR '.join(f'{table_name}.{c} IS NOT excluded.{c}' for c in others)}", wanted)
    return max(done.rowcount, 0)


def _lists_nothing(n: int, held_at: float | None) -> str | None:
    """Why a folder that lists nothing didn't answer, naming each fact that holds: `n`
    sources memory read from under it, and when a listing last showed it holding an entry.
    None when neither holds: a folder never seen holding anything answers."""
    from .clock import show

    said = []
    if n:
        said.append(f"memory read {n} source{'' if n == 1 else 's'} from it")
    if held_at is not None:
        said.append(f"it held entries at {show(held_at)}")
    return f"lists nothing, though {' and '.join(said)}" if said else None


def _top_now(path: str) -> tuple[str, str | None]:
    """A live root's top level now: `absent`, `empty`, `entries` or `file` (an OpenCode
    database), or why it can't be listed."""
    import stat as stat_mod

    try:
        st = os.stat(path)
    except FileNotFoundError:
        return "absent", None
    except OSError as exc:
        return "", exc.strerror or str(exc)
    if not stat_mod.S_ISDIR(st.st_mode):
        return "file", None
    try:
        with os.scandir(path) as it:
            return ("empty" if next(it, None) is None else "entries"), None
    except OSError as exc:
        return "", exc.strerror or str(exc)


def _session_of(harness: str, root: str, path: str) -> str | None:
    """The session a failed path under `root` belongs to, delegated to sessions'
    `session_of` (taking the file an agent's key names, `split_key`)."""
    return _api().session_of(harness, root, _key_path(harness, path))


# -- the modes -------------------------------------------------------------------------

#: The modes a trigger starts: never recorded, and lost harmlessly to a held lock.
TRIGGERS = ("turn", "gone", "walk")
_FIRST_READ_PAUSE_S = 3600
#: The mode of a child started to run the waiting request.
WAITING = "waiting"


@contextmanager
def _stays_while_busy(not_before: float | None) -> Iterator[None]:
    """Raise `old_sessions.IndexStays` for an SQLite error in the block that says another
    connection holds a database, in a rebuild with old lines left out (`not_before`)."""
    import sqlite3

    try:
        yield
    except sqlite3.OperationalError as exc:
        if not_before is None or not old_sessions.is_busy(exc):
            raise
        raise old_sessions.IndexStays(str(exc), is_newer=False) from exc


def _open_replaced(env, not_before: float | None) -> index.Reader | None:
    """The generation a rebuild replaces, open to read; None when there is none it can
    read. With old lines left out (`not_before`) it raises `old_sessions.IndexStays` for
    one that still holds what the rebuild is to keep."""
    try:
        return index.open_read(env)
    except (index.IndexMissing, index.IndexUnreadable, OSError) as exc:
        stays = None if not_before is None else old_sessions.why_it_stays(exc, env)
        if stays is not None:
            raise stays from exc
        if isinstance(exc, OSError):
            raise
        return None


def _is_called_off(sc, is_on: Callable[[], bool]) -> bool:
    """Whether old sessions aren't to be taken out any more: they were turned on, or the
    note that asks for it is gone."""
    return is_on() or state.read_removal(sc) is None


def _rebuild(w, *, env, relabel: bool, config, launcher, not_before: float | None,
             is_on: Callable[[], bool], removing: bool = False) -> Report:
    """Build a new generation from every source of every folder that answers, under the
    held writer lock `w`; keep what can't be known gone; switch to it; and drop from the
    session table each session it found no source for.

    A rebuild that replaces a generation whose `redact_version` is below the installed
    secrets' (a version rebuild) keeps more and drops nothing from the table: in place of
    `Ingest.copy_kept` it copies, per source, everything of each source it didn't read to
    its end (`Ingest.copy_unread`), and it removes no session. It runs only when someone
    types `moxi memory reindex`, as any rebuild does; an ingest into such a generation
    leaves its stored rows as they are.

    A rebuild with old lines left out (`not_before`) keeps the old lines the replaced
    generation holds, so it copies per source too, by its own rule (`Ingest.copy_unread`),
    and leaves in the session table every session it copied anything of and every one
    whose newest time is before `not_before`: it doesn't list those, and no transcript
    holds the name a start gave one.

    With `removing`, a rebuild with old lines left out keeps nothing old and clears the
    note that asked for it (the module's "Old sessions taken out"). Its report says when it
    stopped because that isn't to be done any more.

    A rebuild that reads old sessions stops when they are turned off meanwhile (`is_on`):
    it drops the new generation, the one in use stays, and its report says so.

    A rebuild with old lines left out raises `old_sessions.IndexStays`, before it switches,
    when it can't read the generation in use, unless that one is damaged or holds no index
    (the module's "Old sessions left out").

    Its steps, in order: it reads every folder `corpus` lists; it tests the folders again
    and decides which answered (`Ingest.walk`); for each harness with a folder that
    didn't answer, it lists and reads that harness once more and decides again
    (`Ingest.walk_again`); it takes out of the new generation what it
    wrote for each session it couldn't read to its end; it copies the sessions it keeps
    from the generation it replaces, which it holds open read only under the reader's
    shared lock until then (`Ingest.copy_kept`); it switches; and it records which
    sources wait on a folder in place of those recorded before
    (`Ingest.rebuild_waiting`). A session of a harness with
    a folder that didn't answer is unknown, not gone: the rebuild keeps it, and its row in
    the session table, as it keeps every row of a harness config `harnesses` leaves
    out."""
    with w.rebuilding() as started:
        if removing:
            relabel = _begin_removal(env, relabel=relabel)
        old = _open_replaced(env, not_before)
        stopped = False
        try:
            with _stays_while_busy(not_before):
                versioned = (old is not None and index.stored_redact_version(old.conn)
                             < rows.redact_version())
                replaced = index.stored_redact_version(old.conn) if versioned else None
            n, conn = w.new_generation()
            sc = state.connect(env)
            try:
                try:
                    if not_before is not None:
                        old_sessions.mark(conn, not_before)
                    job = Ingest(conn, sc, config, mode="relabel" if relabel else "rebuild",
                                 fresh=True, relabel=relabel, launcher=launcher,
                                 rebuilding=True, prior=old.conn if old else None,
                                 started=started, not_before=not_before,
                                 versioned=versioned, is_on=is_on, removing=removing)
                    try:
                        with _stays_while_busy(not_before):
                            job.walk(full=True)
                            job.walk_again()
                            job.take_out_broken()
                            with old_sessions.name_damage(env) if removing else nullcontext():
                                kept = (len(job.copy_unread()) if versioned else
                                        job.kept_old() if job.keeps_old or removing
                                        else job.copy_kept())
                            waiting = job.rebuild_waiting()
                            job.stop_if_off()
                            if job.first_read_ready:
                                index.meta_set(conn, "first_read", 1)
                        held = job.held() if removing else set()
                    except SwitchedOff:
                        stopped = True
                finally:
                    conn.close()
                if old is not None:
                    old.close()
                    old = None
                if stopped or removing and _is_called_off(sc, is_on):
                    w.remove_old()      # the new generation, which nothing points at
                    job.report.switched_off = stopped
                    job.report.called_off = not stopped
                    return job.report
                w.switch(n)
                job.report.is_file_left = index.generations(env) != [n]
                every_session = set(sc.execute("SELECT harness, session_id FROM sessions"))
                if versioned:
                    seen = every_session
                else:
                    keep = job.keeping()
                    seen = job.seen | job.carried | {
                        (h, s) for h, s in every_session
                        if h in keep or h not in job.harnesses}
                    if job.keeps_old:
                        seen |= table.older(sc, not_before)
                dropped = 0
                if removing:
                    old_ones = table.older(sc, not_before) - held
                    # Its read of one may have written the row, which `remove_unseen` keeps.
                    dropped = sum(table.remove(sc, *key) for key in old_ones & job.begun)
                    seen -= old_ones
                dropped += table.remove_unseen(sc, seen, started)
                state.clear_unfinished(sc)
                state.write_waiting(sc, waiting, (), replace=True)
                if removing:
                    # Last: a kill before here does it again.
                    state.finish_removal(sc, relabeled=relabel)
                    job.report.removed_old = True
            finally:
                sc.close()
        finally:
            if old is not None:
                old.close()
        conn = w.connect()
        try:
            index.meta_set(conn, "dropped", dropped)
            index.meta_set(conn, "kept", kept)
            index.meta_set(conn, "rebuilt", started)
            if replaced is not None:
                index.meta_set(conn, REPLACED_KEY, replaced)
        finally:
            conn.close()
        job.report.dropped = dropped
        job.report.kept = kept
    return job.report


def _do(w, mode: str, harness: str | None, session_id: str | None, *, env, config,
        launcher, not_before: float | None, is_on: Callable[[], bool],
        removing: bool = False, before_walk: Callable[[], object] | None = None) -> Report:
    """One mode's work under the held writer lock `w`. `not_before` is the time before
    which a line is old and left out, None when old lines are read; then the work stops
    once `is_on` says that they were turned off, and the report says so. `removing` makes
    a rebuild take old sessions out."""
    if mode in REBUILDS:
        return _rebuild(w, env=env, relabel=mode == "relabel", config=config,
                        launcher=launcher, not_before=not_before, is_on=is_on,
                        removing=removing)
    conn = w.connect()
    sc = state.connect(env)
    try:
        if not_before is None:
            old_sessions.take_in_again(conn)
        else:
            old_sessions.mark(conn, not_before)
        job = Ingest(conn, sc, config, mode=mode, fresh=mode == "all", launcher=launcher,
                     not_before=not_before, is_on=is_on)
        try:
            if mode in ("turn", "gone"):
                job.read_session(harness, session_id)
            first_read_open = index.meta_get(conn, "first_read") != "1"
            if mode == "turn":
                if not first_read_open or _first_read_paused(conn):
                    return job.report
                if before_walk is not None:
                    before_walk()
            if first_read_open:
                # A walk that dies partway leaves no pause for the next turn.
                conn.execute("DELETE FROM meta WHERE key = ?",
                             (old_sessions.FIRST_READ_PAUSE_KEY,))
            job.walk(full=mode == "all")
            if first_read_open:
                if job.first_read_ready:
                    index.meta_set(conn, "first_read", 1)
                    job.report.finished_first_read = True
                else:
                    index.meta_set(conn, old_sessions.FIRST_READ_PAUSE_KEY,
                                   f"{time.time()} {time.monotonic()}")
        except SwitchedOff:
            job.report.switched_off = True
    finally:
        conn.close()
        sc.close()
    return job.report


def _first_read_paused(conn) -> bool:
    paused_at = index.meta_get(conn, old_sessions.FIRST_READ_PAUSE_KEY)
    if paused_at is None:
        return False
    try:
        wall_at, monotonic_at = map(float, paused_at.split())
    except ValueError:
        return False
    # The wall clock survives a reboot. The monotonic clock bounds the pause when
    # the wall clock moves back without crossing the time the walk ended.
    wall_age_s = time.time() - wall_at
    elapsed_s = time.monotonic() - monotonic_at
    return (0 <= wall_age_s < _FIRST_READ_PAUSE_S
            and 0 <= elapsed_s < _FIRST_READ_PAUSE_S)


def _take(env) -> state.Request | None:
    sc = state.connect(env)
    try:
        return state.take_request(sc)
    finally:
        sc.close()


def _is_removal_asked(env) -> bool:
    """Whether old sessions are still to be taken out."""
    sc = state.connect(env)
    try:
        return state.read_removal(sc) is not None
    finally:
        sc.close()


def _begin_removal(env, *, relabel: bool) -> bool:
    """Record that this child takes old sessions out now; whether it derives labels again."""
    sc = state.connect(env)
    try:
        return state.begin_removal(sc, relabel=relabel)
    finally:
        sc.close()


def _walk_instead(w, **given) -> None:
    """After a rebuild that left the index in use as it is: remove what it built, and read
    what changed into the one in use, under the held writer lock `w`. An index that takes
    no rows now either is left to a later walk."""
    try:
        w.remove_old()
        _do(w, "walk", None, None, **given)
    except Exception as exc:  # noqa: BLE001 - why the rebuild stopped is what the child says
        _log.warning("the walk in place of a rebuild stopped: %s", exc)


def _ask(env, kind: str, asked: float | None = None, *, joins: bool) -> None:
    """Record a request of `kind`, asked at `asked` (now by default). With `joins`, a rebuild
    or a relabel is left to the removal of old sessions where one is still to be done; both
    are one step, so a removal that ends meanwhile leaves no request it was to answer."""
    from moxi import store

    sc = state.connect(env)
    try:
        with store.transaction(sc):
            if not (joins and kind in REBUILDS
                    and state.join_removal(sc, relabel=kind == "relabel")):
                state.ask(sc, kind, asked)
    finally:
        sc.close()


def _after(env, then, *, walk: bool, removal: Callable[[Any], bool]) -> None:
    """After the writer lock is freed: start a child for what waits, the request or, where
    `removal` says so of the open state store, the removal of old sessions. When nothing
    waits and `walk`, start one walk."""
    try:
        sc = state.connect(env)
        try:
            waits = state.read_request(sc) is not None or removal(sc)
        finally:
            sc.close()
    except Exception:  # noqa: BLE001 - a store that can't be read starts nothing it holds
        waits = False
    if waits:
        then([f"--{WAITING}"])
    elif walk:
        then(["--walk"])


def run(mode: str, harness: str | None = None, session_id: str | None = None, *,
        asked: bool = False, env: Mapping[str, str] | None = None, config=None,
        launcher: links.Link | None = None, then=None,
        before_walk: Callable[[], object] | None = None) -> Report:
    """Run one child's work: `turn`, `gone` or `walk` for a trigger; `walk` with `asked`,
    `all`, `rebuild` or `relabel` for a request; `waiting` to run the request waiting, or
    with none waiting to take old sessions out where that was asked for.

    A held writer lock gives a busy report at once; a request stays recorded for the
    holder to start, and a rebuild asked for while old sessions are to be taken out joins
    that (the module's "Old sessions taken out"). While config `import.from` is set (the
    index came from an export), and before memory's setup has run here
    (`old_sessions.settle`), it does nothing and records nothing. After it frees the lock,
    the child starts the next child with `then(args)` (by default
    `moxi_memory.start.spawn`): the waiting request's, or the one that takes old sessions
    out unless this child tried to and didn't, or, with neither waiting, one walk after a
    first read or rebuild that finished and after a read or a rebuild that stopped
    because old sessions were turned off or on meanwhile. A turn calls `before_walk`
    after reading its own session if it is going to continue the first read.

    Raises `old_sessions.IndexStays` when a rebuild with old sessions off left the index
    in use as it is; the request waits again unless a newer memory wrote that index, or it
    is the removal, which waits by itself.
    """
    if then is None:
        from .start import spawn as then
    if mode not in (*TRIGGERS, *state.KINDS, WAITING):
        raise ValueError(f"{mode!r} is not a mode of the ingest child")
    given = config
    config = settings.read(env) if given is None else given
    from .importer import imported_from

    if imported_from(config) is not None:
        return Report(mode, imported=True)
    moment = old_sessions.settle(env)
    if moment is None:
        return Report(mode, not_set_up=True)
    if given is None:
        config = settings.read(env)     # settling may have turned old sessions off
    not_before = None if old_sessions.is_on(config) else moment
    is_on = old_sessions.watch(env) if given is None else (
        lambda: old_sessions.is_on(given))
    if not_before is None:
        old_sessions.forget_removal(env, is_on=is_on)
    kind = mode if mode in state.KINDS and (asked or mode not in TRIGGERS) else None
    if kind is not None:
        _ask(env, kind, joins=not_before is not None)
    given_on = {"env": env, "config": config, "launcher": launcher,
                "not_before": not_before, "is_on": is_on, "before_walk": before_walk}
    held, taken, tried = False, None, False

    def is_removal_next(sc) -> bool:
        return not (tried or state.read_removal(sc) is None
                    or mode == "turn" and state.is_removal_tried(sc))

    try:
        with index.writer(env) as w:
            held = True
            if kind is None and mode != WAITING:
                report = _do(w, mode, harness, session_id, **given_on)
            else:
                tried = True        # a child that can't even look starts no other to look
                # The note first: a request the take misses was then asked for after it, and
                # joined it.
                removing = not_before is not None and _is_removal_asked(env)
                taken = _take(env)
                todo = "rebuild" if taken is None and removing else taken and taken.kind
                tried = removing and todo in REBUILDS
                try:
                    report = (Report(mode, idle=True) if todo is None else
                              _do(w, todo, None, None, removing=removing, **given_on))
                    # A note that still stands once it is done asks for something more.
                    tried = tried and not report.removed_old
                except old_sessions.IndexStays as exc:
                    if not exc.is_newer:
                        _walk_instead(w, **given_on)
                    raise
    except index.WriterBusy:
        if held:
            raise
        return Report(mode, busy=True)
    except BaseException as exc:
        if held:
            try:
                _after(env, then, walk=False, removal=is_removal_next)
            except Exception:  # noqa: BLE001 - the error that stopped the child is raised
                pass
            if (isinstance(exc, old_sessions.IndexStays) and not exc.is_newer
                    and taken is not None and not (tried and _is_removal_asked(env))):
                # Last, so this child starts none for it.
                _ask(env, taken.kind, taken.asked, joins=True)
        raise
    _after(env, then, removal=is_removal_next,
           walk=report.switched_off or report.finished_first_read
           or (report.mode in REBUILDS and not report.idle))
    return report


def rebuild(*, env: Mapping[str, str] | None = None, relabel: bool = False,
            config=None, launcher: links.Link | None = None, then=None) -> Report:
    """Ask for a rebuild (a relabel with `relabel`) and run it when this child takes the
    writer lock. Raises `index.WriterBusy` when another child holds it; the request then
    waits for that child to start it."""
    report = run("relabel" if relabel else "rebuild", env=env, config=config,
                 launcher=launcher, then=then)
    if report.busy:
        raise index.WriterBusy("another ingest holds memory's writer lock")
    return report


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="moxi-memory-ingest",
                                     description="Read session transcripts into memory's "
                                                 "index. Started detached by memory.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--turn", nargs=2, metavar=("HARNESS", "SESSION"))
    group.add_argument("--gone", nargs=2, metavar=("HARNESS", "SESSION"))
    group.add_argument("--walk", action="store_true")
    group.add_argument("--all", action="store_true")
    group.add_argument("--rebuild", action="store_true")
    group.add_argument("--relabel", action="store_true")
    group.add_argument(f"--{WAITING}", action="store_true")
    parser.add_argument("--asked", action="store_true",
                        help="with --walk: someone asked for it, so a held lock "
                             "doesn't lose it")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if args.asked and not args.walk:
        parser.error("--asked goes with --walk only")
    harness = session_id = None
    if args.turn or args.gone:
        mode = "turn" if args.turn else "gone"
        harness, session_id = args.turn or args.gone
    else:
        mode = next(m for m in ("walk", "all", "rebuild", "relabel", WAITING)
                    if getattr(args, m))
    from moxi import doctor, proc

    # With explicit arguments this entry point can also run in a calling process.
    lower_priority = getattr(proc, "lower_priority", None) if argv is None else None
    if mode != "turn" and lower_priority is not None:
        lower_priority()
    try:
        report = run(mode, harness, session_id, asked=args.asked, before_walk=lower_priority)
    except Exception as exc:  # noqa: BLE001 - a failed child leaves a record and exits
        if isinstance(exc, old_sessions.PartialDamage):
            doctor.record(settings.MODULE, f"an ingest ({mode}) stopped: {exc.problem}",
                          key=RECORD, problem="An ingest stopped, as the index in use is "
                                              "damaged in part", fix=exc.fix)
        elif isinstance(exc, old_sessions.IndexStays) and exc.is_newer:
            doctor.record(settings.MODULE, f"an ingest ({mode}) stopped: {exc}", key=RECORD,
                          problem="An ingest stopped, as a newer memory wrote the index",
                          fix_words="Update memory", fix_command=["moxi", "install", "memory"])
        else:
            doctor.record(settings.MODULE, f"an ingest ({mode}) stopped: {exc}", key=RECORD,
                          problem="An ingest stopped before it finished, so recent sessions "
                                  "may not be searchable",
                          fix_words="Start an ingest again",
                          fix_command=["moxi", "memory", "ingest"])
        print(f"moxi-memory-ingest: {exc}", file=sys.stderr)
        return 1
    if not report.busy:
        doctor.clear(settings.MODULE, RECORD)
    if report.not_set_up and (args.asked or mode in state.KINDS and mode not in TRIGGERS):
        print(f"moxi-memory-ingest: {report.line()}; set memory up with: {SETUP_COMMAND}",
              file=sys.stderr)
        return NOT_SET_UP_EXIT
    print(report.line())
    return 0


__all__ = ["MAX_BYTES", "NOT_SET_UP_EXIT", "RECORD", "REPLACED_KEY", "TRIGGERS", "WAITING", "WHOLE_READ", "Report",
           "Role", "Ingest", "Writerless", "is_gone", "key_range", "reader_is_right", "source_key",
           "split_key",
           "imported", "not_read", "readable_now", "writerless", "rebuild", "run", "main"]
