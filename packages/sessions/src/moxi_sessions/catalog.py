"""The catalog: every main session of the supported harnesses, newest change first, and the
details a list shows of one.

**The entries.** `Catalog.gather()` lists each harness's root without opening a session
(`sources(harness, heads=False)`) and keeps one `Entry` per main session:

* Claude Code: each main transcript, with the number of subagent files under its session.
  Its roots are each live root, each Cowork root and the store of pulled cloud sessions; a
  stored copy's entry carries its claude.ai/code link and its newest line's time, both
  from the cloud list, read once a gather.
* OpenCode: each session row with no parent, with the number of rows naming it as parent.
* Codex: each rollout that is not compressed and that no thread spawned, with the number
  of rollouts whose spawn link names its thread. A forked thread is a main session. The
  spawn link is on a rollout's line 1, so a gather reads the head of each rollout it has
  not read before. A rollout whose line 1 could not be read is listed: a fact that was not
  read hides no session. Compressed rollouts are not read, and are counted in
  `Gathered.unreadable`.
* Antigravity: each conversation that no other listed conversation's tracking files name,
  with the number of listed conversations its own name. No transcript is opened for it. A
  child whose parent is not listed is a main session.
* Grok Build: each session that no listed session's `subagents` folder ties to it as a
  helper, with the number of helpers its own folder ties (a helper's helper among them,
  since Grok ties it in the top session's folder).
* Muse Code: each session, with the number of helpers its file binds that have a file.
* Pi: each session, with no subagents.
* Copilot: each session, with its helpers not counted (`subagents` None): their lines are
  in the session's own file, which a gather doesn't open.

Entries are ordered by their last change, newest first, then by harness and session id
(`Entry.order`). One gather runs at a time, callers that arrive meanwhile take its result,
and a result is reused for `REUSE_S` seconds. A gather takes no filter, so every filter
shares it.

**A harness that is not there, and a root that could not be read.** A gather tells the two
apart. A harness whose root nobody named (the harness's default, or the one the
environment gives) and which does not exist is absent: the harness is not on the machine,
so it gives no entries and no failure. A root somebody named (a key of sessions' config,
or a root handed to the catalog) that does not exist, and any root that exists and cannot
be listed, is an `Unread` with the reason; the other roots still answer.
`Gathered.listed` names the harnesses whose root was listed.

**A root listed in part.** A folder or a file under a listed root that could not be listed
loses its sessions, so the counts are no longer of every session. The gather says so: that
harness has an `Unread` with no reason and `parts`, how many such folders and files there
were. For Codex a rollout whose head could not be opened is one of them: it is listed, but
whether a thread spawned it is not known. A Claude Code or Antigravity session whose
subagents folder could not be listed has `subagents` None, not 0. Of the folders and
files, `lost` names those that may hold a main session, with why each could not be
listed: all but the ones under a Claude Code or Antigravity session's subagents folder,
which holds no main session.

**Through a cut list.** While sessions' config names a cut list (`cut_list`), the roots
a gather lists are its folders, so the entries are its entries alone, each with its byte
as `size` and a change time no later than the list's moment; an entry that no longer
checks out is one of the parts a root could not list, with why. Every read here (the
head, the last turn, the prompt, the start hooks, the subagents' ends and times) stops at
the entry's byte (`_bounded`), and one whose entry no longer checks out reads nothing.

**The details.** `Catalog.details(entry)` reads what a row shows of one session, a
`Details`. A fact that was not read is None; nothing is filled in for it.

* From the head of the file (`Head`; an OpenCode session's come from its row): `folder`,
  `started`, `by_program` and, for Claude Code, the name its first lines give, for
  Copilot the name its `workspace.yaml` gives.
  `by_program` is True where a Claude head's `entrypoint` was read and starts with `sdk`,
  False where it was read and does not (a person started the session), and None where
  it was not read and for every Codex and OpenCode session: a session is listed with the
  ones started in a terminal unless its record says a program started it.
* From the session's last turn (`window(entry, turns=1)`): `name`, `model` and
  `activity`.
* From the whole session (`read_prompt`): `prompt`, the last message in the file's
  order that the record marks as typed by a person. A reply, a message the record marks
  as injected and a message with no mark are none of them a prompt, so a session that
  holds no marked message has `prompt` None. Only a Claude Code record carries a mark
  sessions reads (`TYPED`): a Codex or an OpenCode session is not read for one and has
  `prompt` None. Neither is a session a program started.

A read that fails leaves None where it would have filled and keeps nothing new, so the
next call reads again.

**The prompt's read.** The file, for this read, is its bytes up to its last newline: a
last line still being written is not read until its newline is there. The first read of
a file streams it from its start, whatever its size, and keeps a `Kept`: the file's
device, inode, size and mtime as the opened file gave them, the offset just after the
last complete line, the SHA-256 of the `WINDOW` bytes before that offset, and the
prompt. After that:

* A file whose device, inode, size and mtime are the kept ones is not read.
* A file that changed is read from the kept offset when it is the same device and
  inode, is at least as long as the offset, the offset is `WINDOW` or more, and the
  `WINDOW` bytes before the offset still have the kept digest. The last typed message
  among the new complete lines is the prompt; with none, the kept one stands.
* Anything else is read from the start again: a file that shrank below the offset, one
  written again or replaced so that those bytes differ, an offset under `WINDOW`.

So the kept prompt is what reading the whole file gives, with two limits. A file written
again with the same device, inode, size and mtime is not seen to have changed, as for the
last-turn facts. And a change that keeps the file's length and touches only bytes before
the `WINDOW` bytes ahead of the kept offset is not seen. The harness writes a record by
adding lines at its end, which is neither.

**What is kept.** A catalog keeps what it read for as long as it lives, in memory only:

* The last-turn facts of at most `TAIL_MAX` sessions, least recently used dropped. A
  file's are reused while its size and mtime are the ones they were read at, an OpenCode
  session's while its `time_updated` is. The newest thing said is cut to
  `ACTIVITY_BYTES` bytes.
* The prompt's `Kept` of at most `TAIL_MAX` files, by path, least recently used dropped;
  a dropped file is read from its start the next time. A kept prompt is cut to
  `TEXT_MAX`, the most a caller is sent. A `Kept` is replaced whole, so its parts are
  always of one read; a read that ends after a later one of the same file has been kept
  does not replace it. The same read counts the messages a person wrote, and the count
  is kept and read on with the prompt.
* The start hooks of at most `OPENED_MAX` opened sessions (`Catalog.start_hooks`), by
  path, least recently used dropped, each with the file's identity, the offset it was
  read to and the SHA-256 of the `WINDOW` bytes before that offset (every byte before
  it, when the offset is smaller). A file that changed is the kept one grown when it is
  the same device and inode, no smaller, and those bytes still have the kept digest;
  anything else, such as a file written again in place or replaced, is read from the
  start. As for the prompt, a change that touches only bytes before those is not seen.
  Once Claude Code's first prompt, Codex's first model response or the end of a
  Codex first turn with no response is reached, the hooks are settled, and a file
  that only grew is not read again past that check. The
  subagents' ends a spawning transcript tells (`read_ends`) are kept and read on the
  same way, for at most `OPENED_MAX` transcripts.
* Each file's head facts, by path, device and inode. A head is read again when the file
  has grown and the earlier read left a fact open: one that ended at the file's end,
  where later lines can still add a folder, a start, an entrypoint or a name, or a Codex
  read that found no line 1. A file that has outgrown the head's bounds has its head read
  once: the harnesses write a record by adding lines at its end, so its first lines are
  taken to stay as they were read. A file that is smaller than when its head was read
  was written again, and its head is read again; so is one at the same path with another
  inode. A gather drops the head of a file it no longer lists, so the heads kept are
  those of the files that are there.

One lock guards what is kept. It is never held while a file or a database is read.
`Catalog.read_heads(entries)` makes sure the heads of some entries are read;
`Catalog.read_heads()` does it for every session, one such call at a time.

**A session's name alone.** `Catalog.facts(entry)` reads what names a session, a `Facts`:
the head's `folder` and `started`, and `name` by the rule `Details.name` states. It is for
a caller that shows no row: it reads the head and one turn, the last, and no turn before
it; of that turn it decodes only the lines a typed name or the turn's edge needs
(`last_turn_title`). A Codex or an OpenCode session has no name, so no turn of one is
read. A list's `find` asks it for the name of every Claude Code session its id and
folder did not match.

The names it reads are kept apart from the last-turn facts, for at most `NAME_MAX`
sessions, least recently used dropped, each reused while the file's size and mtime are
the ones it was read at. `NAME_MAX` is set far above the sessions a machine is likely to
hold, so a second find reads no name the first one read. What is kept is a name or None
and no other text. A kept read is served only to a caller that wants no more than it
holds: a session's kept last-turn facts give its name with no further read, and a kept
name is never served as last-turn facts, so `details` reads the last turn of a session
that was only named and its row loses nothing to the cheaper read. One read of a file's
name runs at a time: a caller that asks for it meanwhile waits and takes that read's
name, so finds that overlap read each name once.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import logging
import os
import re
import threading
import time
from collections import Counter, OrderedDict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from moxi.config import ConfigError

from . import claude, codex, cowork
from .errors import Unreadable
from .find import Listed, Listing, sources
from .read import last_turn_title, typed_title, window
from .shape import (ANTIGRAVITY, CHAT, CLAUDE, CODEX, COPILOT, GROK, HARNESSES, MUSE, OPENCODE,
                    PI, UNKNOWN, Malformed, Marker, Message, Request)
from .view import TEXT_MAX, view_row
from .writer import PERSON, opening, writer
from .source import (ARCHIVE, CLOUD, LIVE, Source, claude_header, claude_named_head, codex_head,
                     codex_header, configured_cut, file_header, plain_unpack, root_origin,
                     roots as harness_roots, unpack)

#: How long a gather's result is reused, in seconds.
REUSE_S = 2.0

#: How many sessions' last-turn facts a catalog keeps.
TAIL_MAX = 5000

#: The most bytes of a message `Details.activity` carries.
ACTIVITY_BYTES = 300

#: How many bytes before a kept offset are hashed, to tell that the file up to the
#: offset is still the one that was read. The prompt's read does not use a kept offset
#: smaller than this; the reads of the start hooks and of the subagents' ends hash every
#: byte before one.
WINDOW = 4096

#: The harnesses whose record carries a mark sessions reads as "a person typed this
#: message" (`Message.injected` is false on a user message). The others' sessions are
#: not read for a prompt.
TYPED = frozenset({CLAUDE})

#: What an `entrypoint` starts with when a program started the session.
PROGRAM_ENTRYPOINT = "sdk"

#: `Said.who` for a message the person typed, and for the model's.
YOU = "you"
AGENT = "agent"

#: How many sessions' names a catalog keeps, apart from their last-turn facts. A find
#: asks for every Claude Code session's name, so a machine's sessions fit with room.
NAME_MAX = 50_000

#: How many opened sessions' start hooks a catalog keeps.
OPENED_MAX = 64

#: The keys of a start hook (`Catalog.start_hooks`), as a window's hook row has them.
START_HOOK_KEYS = ("time", "event", "label", "outcome", "text", "text_bytes", "truncated")

#: What a line must hold to write a hook record or begin Codex's first response, so the
#: read of the start hooks decodes no other line. A Codex response can begin with
#: reasoning, an assistant message, a tool call or its request record.
_CODEX_RESPONSE_BYTES = (
    b'"token_usage_record"', b'"reasoning"', b'"assistant"',
    *(f'"{kind}"'.encode() for kind in sorted(codex.CALL_ITEMS)),
)
_START_BYTES = {
    CLAUDE: (b'"promptId"', *claude.MARKER_BYTES["hook"]),
    CODEX: (b'"task_started"', *codex.MARKER_BYTES["hook"],
            *_CODEX_RESPONSE_BYTES),
}


# --- what a catalog hands out ---------------------------------------------------------------

@dataclass(frozen=True)
class Entry:
    """One main session, as a listing of its root found it; no session was opened.

    * `harness`, `session`: whose it is and the harness's own id for it.
    * `path`: the transcript, the rollout, or OpenCode's database.
    * `changed_ns`: its last change in epoch nanoseconds: the file's mtime, an OpenCode
      row's `time_updated`, or for a stored copy of a cloud session its newest line's time
      as the cloud list records it (the file's mtime where it records none); None where an
      OpenCode row has none. `changed` is the same in seconds.
    * `size`: the file's size when it was listed, a cut-list entry's byte; None for an
      OpenCode session.
    * `subagents`: how many subagent files, child rows, spawned threads or child
      conversations it has; None for a Claude Code or Antigravity session whose
      subagents folder could not be listed.
    * `listed`: the listing entry itself, which `window` and the other reads take.
    * `held_in`: the kind of root that holds it (`source.HELD_IN`).
    * `link`: a stored copy's claude.ai/code link, from the cloud list; None for any
      other session and for a copy the list does not name.
    * `gaps`: the turns a stored copy is known to miss, from the cloud list
      (`moxi_sessions.cloud`, "Gaps"); empty for any other session.
    """

    harness: str
    session: str
    path: str
    changed_ns: int | None
    size: int | None
    subagents: int | None
    listed: Listed = field(compare=False, repr=False)
    held_in: str = LIVE
    link: str | None = None
    gaps: tuple[dict, ...] = field(default=(), compare=False)

    @property
    def is_cloud(self) -> bool:
        """Whether it is a stored copy of a cloud session (held in the cloud store)."""
        return self.held_in == CLOUD

    @property
    def changed(self) -> float | None:
        return None if self.changed_ns is None else self.changed_ns / 1_000_000_000

    @property
    def order(self) -> tuple[int, str, str]:
        """The entry's place in the list: a smaller one comes first. Newest change
        first, then harness, then session id; an entry with no change time comes last."""
        return (-(self.changed_ns or 0), self.harness, self.session)


@dataclass(frozen=True)
class Unread:
    """What of a harness's root a gather did not read. A harness that is not on the
    machine has none, and neither has one whose root was listed whole.

    * `root`: the root; None when the config that names it could not be read.
    * `reason`: why the root could not be listed; None when it was listed.
    * `parts`: how many folders and files under a listed root could not be listed, so the
      harness's counts leave their sessions out; None when the root was not listed.
    * `lost`: `(path, reason)` under the root for each of those folders and files that
      may hold a main session, so a main session may be in no entry: every one but those
      under a Claude Code or Antigravity session's `subagents` folder. A Codex rollout whose head could
      not be opened is not one: it is an entry.
    """

    harness: str
    root: str | None
    reason: str | None
    parts: int | None = None
    lost: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class Gathered:
    """One gather: `entries` in the list's order; `roots`, the roots that could not be
    listed or were listed in part; `listed`, the harnesses whose root was listed (a
    harness in neither is not on the machine); `unreadable`, the number of compressed
    Codex rollouts left out, None when Codex's root was not listed; and `at`, the
    catalog's clock when the gather ended."""

    entries: tuple[Entry, ...]
    roots: tuple[Unread, ...] = ()
    listed: tuple[str, ...] = ()
    unreadable: int | None = None
    at: float = 0.0
    compressed_ids: frozenset[str] = frozenset()

    def live_ids(self) -> set[tuple[str, str]]:
        """The visible entries and compressed Codex rollouts that shadow older copies."""
        return {(entry.harness, entry.session) for entry in self.entries} | {
            (CODEX, session_id) for session_id in self.compressed_ids
        }


@dataclass(frozen=True)
class Head:
    """What the head of a session's record says. Each is None where it was not read.

    * `folder`: the session's directory.
    * `started`: when it started, in epoch seconds.
    * `by_program`: True where a Claude head's `entrypoint` starts with `sdk`, False
      where it is another value, None where it was not read and for the other harnesses.
    * `name`: the name a Claude file's first lines give the session, or a Copilot
      session's `workspace.yaml` (`copilot.workspace_name`).
    * `spawn`: a Codex rollout's spawn link (`Header.spawn`): None for a thread no thread
      spawned, `UNKNOWN` where line 1 was not read. None for the other harnesses.
    * `dev`, `ino`, `size`: the file the head was read from and its size then; None for an
      OpenCode session.
    * `settled`: no later read of the same file can say more.
    """

    work_dir: str | None = None
    started: float | None = None
    by_program: bool | None = None
    name: str | None = None
    spawn: Any = None
    dev: int | None = None
    ino: int | None = None
    size: int | None = None
    sidecar_stat: tuple[int, int, int, int] | None = None
    settled: bool = True
    title: str | None = None
    app: str | None = None


@dataclass(frozen=True)
class Said:
    """A message a row shows: `at` (epoch seconds, None when the record has no time), who
    said it, its text, and `truncated`, whether the text kept is less than the message's
    (set for a prompt; `activity` is cut to its first bytes and does not say).

    `who` is `you` for a user message the record says the person at the prompt typed
    (`Message.injected` is false), `agent` for the model's, and None for a user message
    whose submitter the record does not give or names as something else. It is None for
    every message of a session a program started."""

    at: float | None
    who: str | None
    text: str
    truncated: bool = False


@dataclass(frozen=True)
class Details:
    """What a row shows of one session. Each is None where it was not read.

    * `folder`, `started`, `by_program`: the head's (`Head`).
    * `name`: a name the person or a launcher gave the session in the harness: the newest
      `custom` title marker in the last turn, else the head's name. A title Claude Code
      made up is not a name. A Copilot session's is the head's: the name its
      `workspace.yaml` gives, as Copilot names the session, whether Copilot or the person
      chose it. None for Codex, which writes no title, and for OpenCode, whose title does
      not say who wrote it.
    * `model`: the newest model the last turn names, Claude Code's `<synthetic>` left out.
    * `activity`: the newest message of the last turn that is a user message with text or
      the model's reply, its text cut to `ACTIVITY_BYTES` bytes at a character boundary.
    * `prompt`: the newest user message of the whole session that the record marks as
      typed by a person (`Message.injected` is false), with `who` `you`, its text cut to
      `TEXT_MAX` bytes with `truncated` set: the most a caller is sent of it, so no more
      is kept. Newest is last in the file's order, whatever the lines' times say.
      Nothing else is a prompt: not a reply, not a message the record marks as
      injected, not one it leaves unmarked. None for a session that holds no such
      message; for a Codex or an OpenCode session, whose record carries no mark sessions
      reads; and for a session a program started.
    * `prompts`: how many messages of the whole session its record says a person wrote
      (`writer` gives `person`), read with `prompt` and None wherever it is.
    """

    work_dir: str | None = None
    started: float | None = None
    by_program: bool | None = None
    name: str | None = None
    model: str | None = None
    activity: Said | None = None
    prompt: Said | None = None
    prompts: int | None = None
    title: str | None = None
    app: str | None = None


# --- reading one session ---------------------------------------------------------------------

def _str(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def _time(value: Any) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    return None


def by_program(entrypoint: Any) -> bool | None:
    """True for an `entrypoint` a program's run writes (`sdk-cli`, `sdk-py`); False for
    one a person's run writes (`cli`, `claude-vscode`, any other text); None for one that
    was not read (not text, or empty)."""
    if not isinstance(entrypoint, str) or not entrypoint:
        return None
    return entrypoint.startswith(PROGRAM_ENTRYPOINT)


def cut(text: str, limit: int = ACTIVITY_BYTES) -> str:
    """`text` cut to at most `limit` bytes of UTF-8, at a character boundary."""
    data = text.encode("utf-8", "replace")
    if len(data) <= limit:
        return text
    return data[:limit].decode("utf-8", "ignore")


def _bounded(item: Any) -> tuple[Source, int | None]:
    """The source a read of a listing entry, a `Source` or a subagent opens, and the byte
    it stops at. While sessions' config names a cut list that is the entry's byte, and the
    source is the file the entry checks out at (`source.unpack`); otherwise None, the
    file's size when it is opened. Raises Unreadable when the item is not in the list,
    its entry no longer checks out, or the list can't be read."""
    try:
        cut_list = configured_cut()
    except ConfigError as exc:
        raise Unreadable(str(exc)) from None
    if cut_list is None:
        return plain_unpack(item)[0], None
    return unpack(item)


def _end(st: os.stat_result, bound: int | None) -> int:
    """The byte a read of an open file stops at: its size, or `bound` when smaller."""
    return st.st_size if bound is None else min(st.st_size, bound)


def row_head(listed: Listed) -> Head:
    """An OpenCode session's head facts, from the row its listing read."""
    header = listed.header
    if header is None:
        return Head()
    return Head(work_dir=_str(header.cwd), started=_time(header.started))


@dataclass(frozen=True)
class Facts:
    """What names one session. Each is None where it was not read.

    * `name`: as `Details.name`: the newest `custom` title marker in the last turn, else
      the head's name; None for Codex and OpenCode.
    * `folder`, `started`: the head's (`Head`).
    """

    name: str | None = None
    work_dir: str | None = None
    started: float | None = None


def read_name(listed: Listed) -> tuple[bool, str | None]:
    """Whether the last turn of a Claude transcript was read, and the newest `custom`
    title marker in it, None when it holds none (`last_turn_title`). One turn is read and
    none before it."""
    try:
        return True, last_turn_title(listed)
    except (Unreadable, OSError, ValueError):
        return False, None


def read_head(listed: Listed, imports: Any = None) -> Head | None:
    """The head facts of a Claude transcript or a Codex rollout, from one open of the
    file; None when it cannot be opened or read. `imports` is the Codex imports file as a
    listing read it; without it a rollout's read looks for the file itself. A cut-list
    entry is read up to its byte (`_bounded`), and None when it doesn't check out."""
    try:
        source, bound = _bounded(listed)
        with open(source.path, "rb") as fh:
            st = os.fstat(fh.fileno())
            end = _end(st, bound)
            if source.harness == CLAUDE:
                if cowork.is_audit_source(source):
                    header = cowork.audit_header(source, fh, end)
                    name = None
                    settled = header.cwd is not UNKNOWN or end >= cowork.AUDIT_HEAD_BYTES
                else:
                    header = claude_header(source, fh, end)
                    name, settled = claude_named_head(fh, end)
                spawn = None
            elif source.harness == CODEX:
                head = codex_head(fh, end)
                header = codex_header(source, head, imports)
                name = None
                spawn = header.spawn
                settled = head.meta is not None
            elif source.harness in (MUSE, GROK, ANTIGRAVITY, PI, COPILOT, CHAT):
                header = file_header(source, fh, end)
                name, spawn, settled = None, None, True
                if source.harness == COPILOT and isinstance(header.title, str):
                    name = header.title
            else:
                raise ValueError(f"{source.harness!r} is not a harness sessions reads")
    except (OSError, Unreadable):
        return None
    return Head(work_dir=_str(header.cwd), started=_time(header.started),
                by_program=(header.by_program if header.by_program is not UNKNOWN
                            else by_program(header.entrypoint)),
                name=name, spawn=spawn, dev=st.st_dev, ino=st.st_ino, size=end,
                sidecar_stat=listed.sidecar_stat, settled=settled,
                title=_str(header.title) if source.harness == CHAT else None,
                app=header.extra.get("app") if source.harness == CHAT else None)


@dataclass(frozen=True)
class Tail:
    """What a session's last turn says, `name` (the newest `custom` title marker),
    `model` and `activity`, each as in `Details`, read for a session whose `by_program`
    was `program`. `last_at` is the time on the last record, if it has one."""

    program: bool | None = None
    name: str | None = None
    model: str | None = None
    activity: Said | None = None
    last_at: float | None = None
    complete: bool = True


def _spoken(record: Any) -> bool:
    return (isinstance(record, Message) and not record.reasoning
            and bool(record.text.strip()))


def _model(records: Sequence[Any]) -> str | None:
    for record in reversed(records):
        if isinstance(record, Request):
            named = (record.response_model, record.model)
        elif isinstance(record, Message):
            named = (record.model,)
        elif isinstance(record, Marker) and record.marker == "settings":
            named = (record.fields.get("model"),)
        else:
            continue
        for model in named:
            if _str(model) is not None and model != claude.SYNTHETIC_MODEL:
                return model
    return None


def _activity(records: Sequence[Any], *, program: bool | None) -> Said | None:
    for record in reversed(records):
        if not _spoken(record):
            continue
        if record.role == "assistant":
            if record.synthetic is True:
                continue                 # the harness's own line, not the model's reply
            who = AGENT
        elif record.role == "user":
            who = YOU if record.injected is False else None
        else:
            continue
        return Said(_time(record.time), None if program is True else who,
                    cut(record.text))
    return None


def read_tail(listed: Listed, *, program: bool | None = None) -> Tail | None:
    """The last-turn facts of a session whose `by_program` is `program`; None when the
    read failed."""
    try:
        records = window(listed, turns=1).records
    except (Unreadable, OSError, ValueError):
        return None
    last = records[-1] if records else None
    return Tail(program=program,
                name=typed_title(records) if listed.source.harness == CLAUDE else None,
                model=_model(records), activity=_activity(records, program=program),
                last_at=_time(last.time) if last is not None else None,
                complete=not (isinstance(last, Malformed) and last.unterminated))


# --- the bytes before a kept offset ----------------------------------------------------------

def _before(fh: Any, offset: int) -> bytes:
    """The bytes of an open file just before `offset`: `WINDOW` of them, or every byte
    before it when `offset` is smaller; fewer when the file ends sooner."""
    size = min(offset, WINDOW)
    fh.seek(offset - size)
    return fh.read(size)


def _behind(before: bytes, line: bytes) -> bytes:
    """`before` moved on past `line`: the last `WINDOW` bytes of the two."""
    return (line if len(line) >= WINDOW else before + line)[-WINDOW:]


def _digest(before: bytes) -> bytes:
    return hashlib.sha256(before).digest()


def _still(fh: Any, offset: int, digest: bytes | None) -> bytes | None:
    """The bytes before `offset` (`_before`) when they are all there and have `digest`,
    the one kept of them: the file up to `offset` is still the one that was read. None
    when it is not."""
    held = _before(fh, offset)
    if len(held) == min(offset, WINDOW) and _digest(held) == digest:
        return held
    return None


# --- the prompt ------------------------------------------------------------------------------

@dataclass(frozen=True)
class Kept:
    """What one read of a file for its prompt found, all of it as of that read.

    * `dev`, `ino`, `size`, `mtime_ns`: the file, from the handle the read opened.
    * `offset`: the byte just after the last complete line read. The bytes of the file
      past its last newline are not read.
    * `digest`: the SHA-256 of the `WINDOW` bytes before `offset`; None when `offset` is
      smaller than `WINDOW`.
    * `prompt`: the last typed message in the file up to `offset`, None when there is
      none.
    * `prompts`: how many messages in the file up to `offset` its record says a person
      wrote (`writer` gives `person`).
    """

    dev: int
    ino: int
    size: int
    mtime_ns: int
    offset: int
    digest: bytes | None
    prompt: Said | None
    prompts: int = 0

    @property
    def stamp(self) -> tuple[int, int, int, int]:
        """What tells that the file is the one this read saw."""
        return (self.dev, self.ino, self.size, self.mtime_ns)


@dataclass(frozen=True)
class PromptRead:
    """One call of `read_prompt`: `kept`, what the file's prompt is now; `whole`,
    whether the file was read from its start; `taken`, how many bytes of complete lines
    were read through. A call that found the file as it was kept gives that `Kept`
    itself, with `whole` false and `taken` 0."""

    kept: Kept
    whole: bool
    taken: int


def reads_prompt(harness: str, *, program: bool | None) -> bool:
    """Whether a session of `harness` whose `by_program` is `program` is read for a
    prompt: its record carries a typed mark, and no program started it."""
    return harness in TYPED and program is not True


def _typed(raw: bytes, listed: Listed) -> tuple[Said | None, int]:
    """The message of one line that its record marks as typed by a person, else None,
    and how many of the line's messages a person wrote (`writer` gives `person`, which
    it gives only for a message the record marks as typed)."""
    source = listed.source
    if cowork.is_audit_source(source):
        if b'"user"' not in raw and b"\\u" not in raw and b"\x00" not in raw:
            return None, 0
        _pending, records, _turn = cowork.audit_line_records(
            raw, position={"line": None, "offset": None}, session_id=source.session_id,
            agent_id=source.agent_id)
    else:
        if not claude.may_be_typed(raw):
            return None, 0
        _request, records, _turn = claude.line_records(
            raw, position={"line": None, "offset": None}, session_id=source.session_id,
            agent_id=source.agent_id)
    said, count = None, 0
    for record in records:
        if _spoken(record) and record.role == "user" and record.injected is False:
            text = cut(record.text, TEXT_MAX)
            said = Said(_time(record.time), YOU, text, text != record.text)
        if writer(record) == PERSON:
            count += 1
    return said, count


def read_prompt(listed: Listed, kept: Kept | None = None) -> PromptRead:
    """The prompt of a Claude Code transcript: the last message, in the file's order,
    that its record marks as typed by a person, among the file's complete lines; and how
    many messages among them a person wrote. A read from the kept offset adds the new
    lines' count to the kept one.

    With no `kept`, the file is streamed from its start to its last newline, whatever
    its size. With the `Kept` of an earlier read of the same path, the file is not read
    when its device, inode, size and mtime are the kept ones, and is read from the kept
    offset when it is the same device and inode, at least as long as the offset, the
    offset is `WINDOW` or more, and the `WINDOW` bytes before the offset have the kept
    digest: the kept prompt then stands unless a later line holds a typed message. In
    every other case the file is read from its start.

    The file's identity, its length and its bytes all come from the one handle opened
    here, and the read stops at the length that handle gave, not at the listing's; a
    cut-list entry's read stops at its byte (`_bounded`). Raises Unreadable when the file
    cannot be opened or read, or ends before that length, and when a cut-list entry no
    longer checks out; nothing is returned of a read that failed part-way."""
    source, bound = _bounded(listed)
    try:
        with open(source.path, "rb") as fh:
            st = os.fstat(fh.fileno())
            end = _end(st, bound)
            if kept is not None and kept.stamp == (st.st_dev, st.st_ino, end,
                                                   st.st_mtime_ns):
                return PromptRead(kept, whole=False, taken=0)
            offset, prompt, prompts, before = 0, None, 0, b""
            if (kept is not None and kept.offset >= WINDOW and kept.offset <= end
                    and (kept.dev, kept.ino) == (st.st_dev, st.st_ino)):
                held = _still(fh, kept.offset, kept.digest)
                if held is not None:
                    offset, prompt, before = kept.offset, kept.prompt, held
                    prompts = kept.prompts
            start = offset
            fh.seek(start)
            while offset < end:
                line = fh.readline(end - offset)
                if not line.endswith(b"\n"):
                    if len(line) < end - offset:
                        raise Unreadable(f"{source.path} ended before its size")
                    break                        # the last line is still being written
                offset += len(line)
                # `before` stays the last `WINDOW` bytes ahead of `offset`, from the
                # bytes this read took, so the digest is of the same moment as the rest.
                before = _behind(before, line)
                said, count = _typed(line, listed)
                prompts += count
                if said is not None:
                    prompt = said
    except OSError as exc:
        raise Unreadable(
            f"{source.path} cannot be read ({exc.strerror or exc})") from exc
    digest = _digest(before) if offset >= WINDOW else None
    return PromptRead(Kept(st.st_dev, st.st_ino, end, st.st_mtime_ns, offset, digest,
                           prompt, prompts), start == 0, offset - start)


# --- the start hooks -------------------------------------------------------------------------

@dataclass(frozen=True)
class Start:
    """What one read of a session record found of the hooks before its first turn.

    * `dev`, `ino`, `size`, `mtime_ns`: the file, from the handle the read opened.
    * `offset`: the byte just after the last line read.
    * `digest`: the SHA-256 of the bytes before `offset` (`_before`): `WINDOW` of them,
      or every byte before it when `offset` is smaller.
    * `settled`: the read reached the line that settles the start hooks (a Claude Code
      `promptId`, a Codex first model response, or the next Codex turn's start); no
      later line can add a start hook.
    * `hooks`: each hook record before that line as a row (`START_HOOK_KEYS`, plus
      `unknown`), its text cut at `TEXT_MAX` bytes.
    * `state`: the Codex mapper state after the last line read; None for Claude Code.
    * `first_turn`: the turn the first Codex `task_started` read opened; `UNKNOWN` before
      one is read, and for Claude Code.
    """

    dev: int
    ino: int
    size: int
    mtime_ns: int
    offset: int
    digest: bytes
    settled: bool
    hooks: tuple[dict[str, Any], ...]
    state: dict[str, Any] | None = None
    first_turn: Any = UNKNOWN

    @property
    def stamp(self) -> tuple[int, int, int, int]:
        return (self.dev, self.ino, self.size, self.mtime_ns)


def _start_row(record: Any) -> dict[str, Any]:
    row = view_row(record)
    out = {key: row[key] for key in START_HOOK_KEYS if key in row}
    out["unknown"] = [key for key in row["unknown"] if key in START_HOOK_KEYS]
    return out


def _codex_response_started(records: list[Any]) -> bool:
    """Whether records include the first thing the model produced or its request."""
    return any(isinstance(record, Request)
               or record.kind == "tool_call"
               or (isinstance(record, Message) and record.role == "assistant")
               for record in records)


def _codex_turn_started(records: list[Any]) -> bool:
    """Whether records hold a turn's start, which only `task_started` gives: a
    `turn_context` also names a turn, but a thread may write one before its first turn."""
    return any(isinstance(record, Marker) and record.marker == "turn_start"
               for record in records)


def read_start(listed: Listed, kept: Start | None = None) -> Start:
    """The hook records before a Claude Code transcript's first `promptId` or in a
    Codex rollout's first turn before its first model response, among its complete
    lines. A Codex rollout's first turn is the one its first `task_started` opens, and
    a turn that ends with no response gives no later turn's hooks.

    With the `Start` of an earlier read of the same path, a file whose device, inode,
    size and mtime are the kept ones is not read. One that is the same device and inode,
    no smaller, and whose bytes before the kept offset still have the kept digest is the
    kept file grown: it is not read further when the kept read was settled, and is read
    on from the kept offset when it was not. Anything else is read from the start: a file
    written again in place or replaced, so that those bytes differ. A cut-list entry is
    read up to its byte (`_bounded`). Raises Unreadable when the file cannot be opened or
    read, or a cut-list entry no longer checks out."""
    source, bound = _bounded(listed)
    if cowork.is_audit_source(source):
        try:
            with open(source.path, "rb") as fh:
                st = os.fstat(fh.fileno())
        except OSError as exc:
            raise Unreadable(
                f"{source.path} cannot be read ({exc.strerror or exc})") from exc
        return Start(st.st_dev, st.st_ino, _end(st, bound), st.st_mtime_ns, 0,
                     _digest(b""), settled=True, hooks=())
    try:
        with open(source.path, "rb") as fh:
            st = os.fstat(fh.fileno())
            end = _end(st, bound)
            stamp = (st.st_dev, st.st_ino, end, st.st_mtime_ns)
            if kept is not None and kept.stamp == stamp:
                return kept
            held = None
            if (kept is not None and (kept.dev, kept.ino) == (st.st_dev, st.st_ino)
                    and kept.size <= end):
                held = _still(fh, kept.offset, kept.digest)
            if held is not None and kept.settled:
                return Start(*stamp, kept.offset, kept.digest, kept.settled, kept.hooks,
                             kept.state, kept.first_turn)
            offset, hooks, before = ((kept.offset, list(kept.hooks), held)
                                     if held is not None else (0, [], b""))
            codex_state = (codex.State.from_json(kept.state)
                           if held is not None and kept.state is not None
                           else codex.State(session_id=source.session_id))
            settled = False
            first_turn = kept.first_turn if held is not None else UNKNOWN
            fh.seek(offset)
            while offset < end:
                line = fh.readline(end - offset)
                if not line.endswith(b"\n"):
                    break                        # the last line is still being written
                position = offset
                offset += len(line)
                before = _behind(before, line)
                if not any(mark in line for mark in _START_BYTES[source.harness]):
                    continue
                if source.harness == CLAUDE:
                    _request, records, turn = claude.line_records(
                        line, position={"line": None, "offset": position},
                        session_id=source.session_id, agent_id=source.agent_id)
                    settled = turn is not None
                else:
                    records, codex_state = codex.line_records(
                        line, position={"line": None, "offset": position},
                        state=codex_state, agent_id=source.agent_id)
                    turned = False
                    if _codex_turn_started(records) and codex_state.turn is not UNKNOWN:
                        if first_turn is UNKNOWN:
                            first_turn = codex_state.turn
                        else:
                            turned = codex_state.turn != first_turn
                    settled = _codex_response_started(records) or turned
                if settled:
                    break
                hooks.extend(_start_row(r) for r in records if r.kind == "hook")
    except OSError as exc:
        raise Unreadable(
            f"{source.path} cannot be read ({exc.strerror or exc})") from exc
    state = codex_state.to_json() if source.harness == CODEX else None
    return Start(*stamp, offset, _digest(before), settled, tuple(hooks), state, first_turn)


# --- a subagent's times ----------------------------------------------------------------------

#: The tag a Claude Code task notification opens with, and the note it carries when the
#: agent stopped with background work of its own still running, so its result is interim
#: and the same task notifies again; a notification whose status says the task is still
#: running is interim too.
NOTIFICATION = "<task-notification>"
INTERIM_NOTE = "background work of its own still running"
INTERIM_STATUS = "running"
#: A Claude Code tool result's `toolUseResult.status` when it is the acknowledgement of
#: a background launch, not the subagent's end.
LAUNCHED = "async_launched"
#: The `toolUseResult` keys that name the subagent a message resumed, when the message
#: went to a subagent that had stopped.
RESUMED = ("resumedAgentId", "revivedAgentId")
#: The status of a subagent's end that a stop (`TaskStop`) tells: the word Claude Code's
#: own notification of a stopped task uses.
STOPPED = "killed"
#: The Codex spawn item kinds that end a child thread's run.
CODEX_ENDS = frozenset({"completed", "interrupted"})

_TAG = re.compile(r"<(task-id|tool-use-id|status|note)>(.*?)</\1>", re.S)
#: How many queued task notifications a read keeps while it waits for their delivery.
QUEUED_MAX = 256

_EDGE = re.compile(r"</?task-notification>")
_SPACE = re.compile(r"\s*")
_END_BYTES = {CLAUDE: (NOTIFICATION.encode(), b'"toolUseResult"'),
              CODEX: (codex.SPAWN_ITEM_BYTES,)}
#: The same for a Cowork `audit.jsonl`, which names a tool result's `tool_use_result`.
_AUDIT_END_BYTES = (NOTIFICATION.encode(), b'"tool_use_result"')

#: What one line tells of one subagent: `(how, at, status, interim, position)`.
Told = tuple[str, float | None, str | None, bool, int]


@dataclass(frozen=True)
class Ends:
    """What one forward read of a spawning transcript found of its subagents' ends.

    * `dev`, `ino`, `size`, `mtime_ns`, `offset`, `digest`: as `Start` has them.
    * `found`: by the id a subagent is matched on, the newest line read that tells of
      its end, as `(how, at, status, interim, position)`. `how` is `note` for a task
      notification, `stop` for a stop, `resume` for a message that resumed the
      subagent, `result` for a Claude Code tool result and `item` for a Codex spawn
      item; `position` is the line's byte offset in the file. A Claude Code subagent is
      matched on its starting call and on its agent id, which a task notification names
      as its task id (a later notification can carry the task id alone), a stop as the
      task it stopped and a resume as the agent it resumed; a Codex child on its thread
      id.
    * `queued`: a digest of each task notification read in a line that queued it and
      not yet seen delivered, oldest first, at most `QUEUED_MAX`, so its delivery is
      known as the notification already read.
    """

    dev: int
    ino: int
    size: int
    mtime_ns: int
    offset: int
    digest: bytes
    found: Mapping[str, Told]
    queued: tuple[str, ...] = ()

    @property
    def stamp(self) -> tuple[int, int, int, int]:
        return (self.dev, self.ino, self.size, self.mtime_ns)


def _content_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(block["text"] for block in content if isinstance(block, dict)
                         and isinstance(block.get("text"), str))
    return ""


def _notices(text: Any, *, anywhere: bool = False) -> list[str]:
    """The task notifications a line's text carries, each from its opening tag to the
    closing tag that matches it (or the text's end): the first where the text opens
    (after its opening characters and white space), or with `anywhere` the first
    anywhere in it, and then each that follows the one before with only white space
    between. A notification quoted in another's result is part of that one."""
    if not isinstance(text, str):
        return []
    if anywhere:
        before, tag, _after = text.partition(NOTIFICATION)
        start = len(before) if tag else -1
    else:
        rest = opening(text).lstrip()
        start = len(text) - len(rest) if rest.startswith(NOTIFICATION) else -1
    notices: list[str] = []
    while start >= 0:
        depth, end = 0, len(text)
        for edge in _EDGE.finditer(text, start):
            depth += -1 if edge.group().startswith("</") else 1
            if depth == 0:
                end = edge.end()
                break
        notices.append(text[start:end])
        start = _SPACE.match(text, end).end()
        if not text.startswith(NOTIFICATION, start):
            break
    return notices


def _notice(notice: str) -> tuple[str | None, str | None, str | None, bool]:
    """What one task notification says, as `(task_id, tool_use_id, status, interim)`,
    read from its part before `<result>`, so a notification quoted in its result says
    nothing here: each id and the status as its first tag of that name has it, stripped,
    None where it has none or it is empty; `interim` when its note holds `INTERIM_NOTE`
    or its status is `INTERIM_STATUS`. The callers judge what an end is."""
    tags: dict[str, str] = {}
    for name, value in _TAG.findall(notice.split("<result>", 1)[0]):
        tags.setdefault(name, value.strip())
    status = tags.get("status") or None
    return (tags.get("task-id") or None, tags.get("tool-use-id") or None, status,
            INTERIM_NOTE in tags.get("note", "") or status == INTERIM_STATUS)


def ended_tasks(text: Any) -> tuple[str, ...]:
    """The task ids whose end the Claude Code task notifications of a prompt tell, in
    the order of the notifications, each id once.

    `text` is a prompt as Claude Code's `UserPromptSubmit` hook gives it. It counts only
    when it opens with a notification (after its opening characters and white space);
    then each that follows the one before with only white space between is read too. A
    notification quoted in another's result is part of that one, and one after other
    text tells nothing. A notification tells an end when it has a task id and a status
    that is neither empty nor `INTERIM_STATUS`, and its note does not hold
    `INTERIM_NOTE`: any other status word is an end. Of two that name the same id the
    later decides, and the id stands at its place. The id is the `<task-id>`, never the
    `<tool-use-id>`, which can differ from the call a subagent's listing names.

    Whether an id is a subagent's (`subagents`) or a background shell's is not said
    here. Only Claude Code's notifications are read: text from another harness gives
    `()`, and so does anything that is not text. Never raises."""
    ends: dict[str, None] = {}
    for notice in _notices(text):
        task_id, _call, status, interim = _notice(notice)
        if task_id is None:
            continue
        ends.pop(task_id, None)
        if status is not None and not interim:
            ends[task_id] = None
    return tuple(ends)


def ended_subagent(tool_response: Any) -> str | None:
    """The agent id a Claude Code `Agent` tool call's result (older name `Task`) tells
    the end of, else None.

    `tool_response` is the object Claude Code's `PostToolUse` hook gives as
    `tool_response`, which a transcript line holds as `toolUseResult`. A finished
    subagent's result and a background start's both name it in `agentId`; a start's
    `status` is `LAUNCHED`, and that is no end. A result with no `status` is an end. A
    result of any other shape (no `agentId`, one that is not a non-empty string, not an
    object) gives None, and so does another harness's. Never raises."""
    if not isinstance(tool_response, dict) or tool_response.get("status") == LAUNCHED:
        return None
    agent_id = tool_response.get("agentId")
    return agent_id if isinstance(agent_id, str) and agent_id else None


def _claude_ends(entry: dict, found: dict, queued: list, position: int) -> None:
    """What a Claude Code line tells of its subagents' ends, kept in `found` under the
    ids a subagent is matched on (`Ends.found`); the newest line under an id replaces
    the one before, but a tool result never replaces a notification or a resume. Each
    form is decoded here, in one place:

    * A task notification, carried by a `queue-operation` line that enqueues it
      (`content`), an `attachment` line of type `queued_command` (`attachment.prompt`),
      a `user` line whose text opens with it, or an `isMeta` user line that holds one or
      more after a preamble. It is kept under its tool-use id and its task id. A
      notification is often carried twice, queued and then delivered, and other lines
      can come between the two: a delivered one whose text a queued one had and whose
      delivery has not been read (`queued`) is that one, and keeps the place of the
      line that queued it.
    * A resume: a tool result whose `toolUseResult` names the subagent the message
      resumed (`RESUMED`), kept under that agent id.
    * A stop: `TaskStop`'s result, whose `toolUseResult` names the `task_id` it stopped
      and its `task_type`, kept under that id with the status `STOPPED`.
    * A subagent's tool result that is not a background launch's acknowledgement
      (`ended_subagent`), kept under its call with `toolUseResult.status`.

    A notification is read by `_notice`, as `ended_tasks` reads it; this keeps an
    interim one and one with no status, which `ended_tasks` leaves out.
    """
    kind = entry.get("type")
    at = claude.parse_timestamp(entry.get("timestamp"))
    notices: list[str] = []
    result: Any = None
    content: Any = None
    queues = kind == "queue-operation"
    if queues:
        if entry.get("operation") == "enqueue":
            notices = _notices(entry.get("content"))
    elif kind == "attachment":
        attachment = entry.get("attachment")
        if isinstance(attachment, dict) and attachment.get("type") == "queued_command":
            notices = _notices(attachment.get("prompt"))
    elif kind == "user" and isinstance(entry.get("message"), dict):
        content = entry["message"].get("content")
        notices = _notices(_content_text(content), anywhere=entry.get("isMeta") is True)
        result = entry.get("toolUseResult")
    for notice in notices:
        digest = hashlib.blake2b(notice.encode("utf-8", "surrogatepass"),
                                 digest_size=16).hexdigest()
        if queues:
            queued.append(digest)
            del queued[:-QUEUED_MAX]
        elif digest in queued:
            queued.remove(digest)        # the delivery of one already read
            continue
        task_id, call, status, interim = _notice(notice)
        told = ("note", at, status, interim, position)
        for key in (call, task_id):
            if key:
                found[key] = told
    if not isinstance(result, dict):
        return
    resumed = next((result[name] for name in RESUMED
                    if isinstance(result.get(name), str) and result[name]), None)
    if resumed is not None:
        found[resumed] = ("resume", at, None, False, position)
        return
    stopped = result.get("task_id")
    if isinstance(stopped, str) and stopped and isinstance(result.get("task_type"), str):
        found[stopped] = ("stop", at, STOPPED, False, position)
        return
    if ended_subagent(result) is None or not isinstance(content, list):
        return
    status = result.get("status") if isinstance(result.get("status"), str) else None
    for block in content:
        if (isinstance(block, dict) and block.get("type") == "tool_result"
                and isinstance(block.get("tool_use_id"), str)):
            held = found.get(block["tool_use_id"])
            if held is None or held[0] == "result":
                found[block["tool_use_id"]] = ("result", at, status, False, position)


def _codex_ends(entry: dict, found: dict, thread_id: str | None, position: int) -> None:
    """A Codex line's spawn item: the child's newest item, its kind as the status."""
    payload = entry.get("payload")
    if (entry.get("type") != "event_msg" or not isinstance(payload, dict)
            or payload.get("type") != "item_completed"):
        return
    item = payload.get("item")
    if not isinstance(item, dict) or item.get("type") != codex.SPAWN_ITEM:
        return
    child, writer_id = item.get("agent_thread_id"), payload.get("thread_id")
    if not isinstance(child, str) or not child or (
            isinstance(writer_id, str) and thread_id is not None and writer_id != thread_id):
        return
    kind = item.get("kind") if isinstance(item.get("kind"), str) else None
    found[child] = ("item", claude.parse_timestamp(entry.get("timestamp")), kind, False,
                    position)


def read_ends(source: Any, kept: Ends | None = None) -> Ends:
    """The lines of a Claude Code transcript, a Cowork `audit.jsonl` or a Codex rollout
    that spawns subagents that tell of their ends, among its complete lines; only lines
    holding `_END_BYTES` (`_AUDIT_END_BYTES` for an audit log) are decoded, and an audit
    line's `tool_use_result` is read as a transcript line's `toolUseResult`. With the `Ends` of an earlier read of the same path, a file whose
    device, inode, size and mtime are the kept ones is not read, and one that is the
    same device and inode, no smaller, and whose bytes before the kept offset still have
    the kept digest is read on from the kept offset, as `read_start` reads on; anything
    else is read from the start. A cut-list entry is read up to its byte (`_bounded`).
    Raises Unreadable when the file cannot be opened or read, or a cut-list entry no
    longer checks out."""
    source, bound = _bounded(source)
    audit = cowork.is_audit_source(source)
    marks = _AUDIT_END_BYTES if audit else _END_BYTES[source.harness]
    try:
        with open(source.path, "rb") as fh:
            st = os.fstat(fh.fileno())
            end = _end(st, bound)
            stamp = (st.st_dev, st.st_ino, end, st.st_mtime_ns)
            if kept is not None and kept.stamp == stamp:
                return kept
            held = None
            if (kept is not None and (kept.dev, kept.ino) == (st.st_dev, st.st_ino)
                    and kept.size <= end):
                held = _still(fh, kept.offset, kept.digest)
            offset, found, queued, before = (
                (kept.offset, dict(kept.found), list(kept.queued), held)
                if held is not None else (0, {}, [], b""))
            fh.seek(offset)
            while offset < end:
                line = fh.readline(end - offset)
                if not line.endswith(b"\n"):
                    break                        # the last line is still being written
                position = offset
                offset += len(line)
                before = _behind(before, line)
                if not any(mark in line for mark in marks):
                    continue
                entry = claude.parse_line(line)
                if entry is None:
                    continue
                if audit and "tool_use_result" in entry:
                    entry["toolUseResult"] = entry["tool_use_result"]
                if source.harness == CLAUDE:
                    _claude_ends(entry, found, queued, position)
                else:
                    _codex_ends(entry, found, source.session_id, position)
    except OSError as exc:
        raise Unreadable(
            f"{source.path} cannot be read ({exc.strerror or exc})") from exc
    return Ends(*stamp, offset, _digest(before), found, tuple(queued))


def _newest(*held: Told | None) -> Told | None:
    """Of the lines read for one subagent under its ids, the one that decides: the
    newest notification, stop or resume, else the newest other line."""
    told = [h for h in held if h is not None]
    return max(told, key=lambda h: (h[0] != "result", h[4])) if told else None


def _ended(held: Told | None) -> dict[str, Any] | None:
    """A subagent's `ended` from the line that decides for it (`_newest`): None for
    none, for a resume, for a notification that says its result is interim, and for a
    Codex item that does not end the run; a stop is an end."""
    if held is None:
        return None
    how, at, status, interim, _position = held
    if how == "resume" or interim or (how == "item" and status not in CODEX_ENDS):
        return None
    return {"at": at, "status": status}


def _finished(path: str) -> bool:
    """Whether a Claude Code subagent's sidecar (`agent-<id>.meta.json` beside its file)
    says `finished: true`; False where it is missing, unreadable or says otherwise."""
    try:
        meta = json.loads(Path(path).with_suffix(".meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(meta, dict) and meta.get("finished") is True


def _stamp(path: str) -> tuple | None:
    """What tells that a file, and a database's write-ahead log beside it, are as they
    were; None when the file cannot be looked at."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    try:
        wal = os.stat(f"{path}-wal")
        log = (wal.st_size, wal.st_mtime_ns)
    except OSError:
        log = None
    return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, log)


def read_times(sub: Any) -> tuple[float | None, float | None]:
    """A subagent's `(started, last_at)`: the time its record's head starts at, and the
    time of the newest record of its last turn; each None where it was not read."""
    try:
        page = window(sub, turns=1)
    except (Unreadable, OSError, ValueError):
        return None, None
    last_at = next((_time(r.time) for r in reversed(page.records)
                    if _time(r.time) is not None), None)
    try:
        started = _time(page.header.started)
    except (Unreadable, OSError, ValueError):
        started = None
    return started, last_at


# --- the entries -----------------------------------------------------------------------------

def _absent(path: Path) -> bool:
    """Whether nothing is at `path`. A path that cannot be looked at is not absent."""
    try:
        os.stat(path)
    except (FileNotFoundError, NotADirectoryError):
        return True
    except OSError:
        return False
    return False


def _entry(listed: Listed, subagents: int | None, changed_ns: int | None = None, *,
           held_in: str = LIVE) -> Entry:
    """A listing entry as a main session; a file's change time is its mtime."""
    source = listed.source
    return Entry(harness=source.harness, session=source.session_id or "",
                 path=source.path,
                 changed_ns=listed.mtime_ns if changed_ns is None else changed_ns,
                 size=listed.size, subagents=subagents, listed=listed, held_in=held_in)


def _unlisted(listing: Listing) -> int:
    """How many folders and files under a listed root could not be listed. One inside a
    folder that could not be listed itself is that folder's, and is not counted again."""
    return len(_outermost(listing))


def _outermost(listing: Listing) -> dict[str, str]:
    """The folders and files under a listed root that could not be listed, by path, with
    why; one inside another of them is left out."""
    why = dict(listing.unreadable)
    return {path: reason for path, reason in sorted(why.items())
            if not any(path.startswith(f"{other}/") for other in why)}


def _lost(listing: Listing) -> tuple[tuple[str, str], ...]:
    """The folders and files under a listed root that could not be listed and may hold a
    main session (`Unread.lost`)."""
    return tuple((path, reason) for path, reason in _outermost(listing).items()
                 if not (listing.harness == CLAUDE and _in_subagents(path))
                 and not (listing.harness == ANTIGRAVITY
                          and _antigravity_session(path) is not None))


def _subagent_session(path: str) -> str | None:
    """The session id whose subagents folder `path` lies under (plain projects root or
    Cowork `.claude/projects`), else None."""
    parts = path.split("/")
    if len(parts) >= 3 and parts[2] == "subagents":
        return parts[1]
    for idx in range(len(parts) - 4):
        if parts[idx] == ".claude" and parts[idx + 1] == "projects" and parts[idx + 4] == "subagents":
            return parts[idx + 3]
    return None


def _in_subagents(path: str) -> bool:
    """Whether a path under Claude Code's root is a session's subagents folder or in it:
    `<project>/<session>/subagents/...` or Cowork's `.../.claude/projects/...`."""
    return _subagent_session(path) is not None


def _antigravity_session(path: str) -> str | None:
    """The conversation whose subagents folder `path` is under Antigravity's root
    (`brain/<id>/.system_generated/subagents`), else None."""
    parts = path.split("/")
    if (len(parts) == 4 and parts[0] == "brain"
            and parts[2:] == [".system_generated", "subagents"]):
        return parts[1]
    return None


def _claude_entries(listing: Listing) -> list[Entry]:
    agents = Counter(e.source.session_id for e in listing if e.kind == "subagent")
    # A part under `<project>/<session>/subagents` that could not be listed leaves that
    # session's count unknown.
    unknown = {sid for path, _ in listing.unreadable
               if (sid := _subagent_session(path)) is not None}
    return [_entry(e, None if e.source.session_id in unknown
                   else agents[e.source.session_id], held_in=listing.held_in)
            for e in listing if e.kind == "main"]


def _cloud_entries(entries: list[Entry]) -> list[Entry]:
    """A cloud store's entries with each one's link, gaps and newest line's time from the
    cloud list (`cloud.by_store_id`), read once; an entry the list doesn't name keeps its
    mtime and has no link."""
    from . import cloud

    if not entries:
        return entries
    listed = cloud.by_store_id()
    out = []
    for entry in entries:
        item = listed.get(entry.session)
        if item is None:
            out.append(entry)
            continue
        newest = cloud.stamp_seconds(item.get("newest_line_at"))
        out.append(dataclasses.replace(
            entry, link=cloud.link(item["key"]), gaps=cloud.gaps_of(item),
            changed_ns=entry.changed_ns if newest is None else round(newest * 1e9)))
    return out


def _opencode_entries(listing: Listing) -> list[Entry]:
    out = []
    children: Counter[str] = Counter()
    for listed in listing:
        row = listed.header.session_row if listed.header is not None else None
        if row is not None and row.parent_id is not None:
            children[row.parent_id] += 1
    for listed in listing:
        row = listed.header.session_row if listed.header is not None else None
        if row is None or row.parent_id is not None:
            continue
        updated = _time(row.time_updated)        # epoch seconds, written in milliseconds
        out.append(_entry(listed, children[row.id],
                          None if updated is None else round(updated * 1000) * 1_000_000,
                          held_in=listing.held_in))
    return out


def _antigravity_entries(listing: Listing) -> list[Entry]:
    children = Counter(e.parent_id for e in listing if e.kind == "subagent")
    unknown = {_antigravity_session(path) for path, _ in listing.unreadable}
    return [_entry(e, None if e.source.session_id in unknown
                   else children[e.source.session_id], held_in=listing.held_in)
            for e in listing if e.kind == "main"]


def _grok_entries(listing: Listing) -> list[Entry]:
    """The main sessions of a Grok, Muse or Pi listing, each with the number of its
    helpers the listing holds (`Listed.parent_id`)."""
    children = Counter(e.parent_id for e in listing if e.kind == "subagent")
    return [_entry(listed, children[listed.source.session_id])
            for listed in listing if listed.kind == "main"]


class _Flight:
    """One call in flight: who waits on it, and what it gave."""

    __slots__ = ("done", "value", "error")

    def __init__(self) -> None:
        self.done = threading.Event()
        self.value: Any = None
        self.error: BaseException | None = None


class Catalog:
    """The sessions of the harness roots and what was read of them (see the module).

    `roots` names a root per harness (a projects root, a sessions root, a database); a
    harness it leaves out takes its configured or default root. A root named here that
    does not exist is a failure, as a configured one is. A page server keeps one
    catalog for its life (`shared()`); a test makes its own. `clock` is the time a
    gather's reuse is measured on. `head_reads` and `tail_reads` count the heads and the
    last turns the catalog has read, failed reads included. For the prompt,
    `prompt_reads` counts the reads of a file that was not found as it was kept, failed
    ones included; `prompt_whole` those of them that read the file from its start; and
    `prompt_bytes` the bytes of complete lines they read through. `start_reads` counts
    the reads of a file's start hooks that read a line, failed ones included.
    `tail_max` bounds the last-turn facts kept and, separately, the prompts' kept
    reads.
    """

    def __init__(self, roots: Mapping[str, str | Path] | None = None, *,
                 clock: Callable[[], float] = time.monotonic,
                 reuse_s: float = REUSE_S, tail_max: int = TAIL_MAX,
                 name_max: int = NAME_MAX):
        self._roots = dict(roots or {})
        self._clock = clock
        self._reuse_s = reuse_s
        self._tail_max = tail_max
        # The names read for `facts`, by path: the file's size and mtime, and the name.
        self._name_max = name_max
        self._names: OrderedDict[str, tuple[tuple, str | None]] = OrderedDict()
        self.name_reads = 0              # the last turns read for a name, failed included
        self._lock = threading.Lock()
        self._flights: dict[str, _Flight] = {}
        self._gathered: Gathered | None = None
        self._refreshing = False
        self._heads: dict[str, Head] = {}
        self._tails: OrderedDict[tuple[str, str], tuple[tuple, Tail]] = OrderedDict()
        self._prompts: OrderedDict[str, Kept] = OrderedDict()
        self._starts: OrderedDict[str, Start] = OrderedDict()
        self.start_reads = 0
        self._ends: OrderedDict[str, Ends] = OrderedDict()
        self._times: OrderedDict[tuple[str, str], tuple[tuple, tuple]] = OrderedDict()
        self.end_reads = 0
        self.time_reads = 0
        self.head_reads = 0
        self.tail_reads = 0
        self.prompt_reads = 0
        self.prompt_whole = 0
        self.prompt_bytes = 0

    # -- one call at a time -------------------------------------------------------------

    def _single(self, name: str, make: Callable[[], Any],
                kept: Callable[[], Any] | None = None) -> Any:
        """`make()`, run by one caller at a time: a caller that arrives while it runs
        waits and takes its result, or its error. `kept` is asked first, under the lock,
        for a result that needs no call."""
        with self._lock:
            if kept is not None:
                value = kept()
                if value is not None:
                    return value
            flight = self._flights.get(name)
            mine = flight is None
            if flight is None:
                flight = self._flights[name] = _Flight()
        if not mine:
            flight.done.wait()
            if flight.error is not None:
                raise flight.error
            return flight.value
        try:
            flight.value = make()
        except BaseException as exc:
            flight.error = exc
            raise
        finally:
            with self._lock:
                del self._flights[name]
            flight.done.set()
        return flight.value

    # -- the entries ----------------------------------------------------------------------

    def kept_gather(self) -> Gathered | None:
        """The last completed listing, even while a new one is being read."""
        with self._lock:
            return self._gathered

    def refresh_gather(self, *, max_age_s: float) -> Gathered | None:
        """Return the last listing and start a live refresh if it is missing or old."""
        with self._lock:
            last = self._gathered
            if (last is None or self._clock() - last.at >= max_age_s) and (
                    "gather" not in self._flights and not self._refreshing):
                self._refreshing = True
                threading.Thread(target=self._refresh_gather, name="moxi-sessions-list",
                                 daemon=True).start()
            return last

    def _refresh_gather(self) -> None:
        try:
            self.gather()
        except Exception:
            logging.getLogger(__name__).exception("couldn't refresh the live session list")
        finally:
            with self._lock:
                self._refreshing = False

    def gather(self) -> Gathered:
        """Every main session of the harness roots, in the list's order. One gather runs at
        a time and its result is reused for the catalog's reuse time."""
        def kept() -> Gathered | None:
            last = self._gathered
            if last is not None and self._clock() - last.at < self._reuse_s:
                return last
            return None

        return self._single("gather", self._gather, kept)

    def _gather(self) -> Gathered:
        entries: list[Entry] = []
        unread: list[Unread] = []
        listed: list[str] = []
        unreadable = None
        compressed_ids: set[str] = set()
        live: set[str] = set()           # the files whose heads a catalog keeps
        unsure: list[str | None] = []    # roots not listed whole: their heads stay
        for harness in HARNESSES:
            if harness in self._roots:
                given = self._roots[harness]
                raw_paths = ([Path(given)] if isinstance(given, (str, os.PathLike))
                             else [Path(item) for item in given])
                targets = [(p, True, LIVE) for p in raw_paths]
            else:
                try:
                    origin = root_origin(harness)
                    all_roots = harness_roots(harness)
                except ConfigError as exc:
                    unread.append(Unread(harness, None, str(exc)))
                    unsure.append(None)
                    continue
                targets = [
                    (hr.path,
                     (origin.configured if position == 0 and hr.held_in == LIVE
                      else hr.held_in != CLOUD),
                     hr.held_in)
                    for position, hr in enumerate(all_roots) if hr.held_in != ARCHIVE]
            harness_seen: set[str] = set()
            for root_path, named, _kind in targets:
                if not named and _absent(root_path):
                    continue             # this root is not on this machine
                listing = sources(harness, root=root_path, heads=False)
                if not listing.ok:
                    unread.append(Unread(harness, listing.root,
                                         listing.reason or "could not be listed"))
                    unsure.append(listing.root)
                    continue
                if harness not in listed:
                    listed.append(harness)
                parts = _unlisted(listing)
                if harness == CLAUDE:
                    root_entries = _claude_entries(listing)
                    if listing.held_in == CLOUD:
                        root_entries = _cloud_entries(root_entries)
                elif harness == OPENCODE:
                    root_entries = _opencode_entries(listing)
                elif harness == CODEX:
                    compressed = [e.source.session_id for e in listing if e.compressed]
                    compressed_ids.update(session_id for session_id in compressed if session_id)
                    unreadable = (unreadable or 0) + len(compressed)
                    root_entries, unopened = self._codex_entries(listing)
                    parts += unopened
                elif harness == ANTIGRAVITY:
                    root_entries = _antigravity_entries(listing)
                elif harness in (MUSE, GROK, PI):
                    root_entries = _grok_entries(listing)
                elif harness in (CHAT, COPILOT):
                    root_entries = [_entry(listed, None, held_in=listing.held_in)
                                    for listed in listing
                                    if listed.kind == "main"]
                else:
                    raise ValueError(f"{harness!r} is not a harness sessions reads")
                # Within one root, newest file wins; across roots, earlier root shadows later.
                root_entries.sort(key=lambda e: e.order)
                root_kept: list[Entry] = []
                root_sessions: set[str] = set()
                for entry in root_entries:
                    if entry.session in harness_seen or entry.session in root_sessions:
                        continue
                    root_sessions.add(entry.session)
                    root_kept.append(entry)
                harness_seen |= root_sessions
                entries.extend(root_kept)
                if parts:
                    unread.append(Unread(harness, listing.root, None, parts, _lost(listing)))
                    unsure.append(listing.root)
                if harness != OPENCODE:
                    live.update(e.source.path for e in listing
                                if e.kind != "subagent" and not e.compressed)
        entries.sort(key=lambda e: e.order)
        result = Gathered(tuple(entries), tuple(unread), tuple(listed), unreadable,
                          self._clock(), frozenset(compressed_ids))
        with self._lock:
            self._gathered = result
            if None not in unsure:
                under = tuple(os.path.join(root, "") for root in unsure)
                for path in [p for p in self._heads
                             if p not in live and not p.startswith(under)]:
                    del self._heads[path]
        return result

    def _codex_entries(self, listing: Listing) -> tuple[list[Entry], int]:
        """The main threads of a Codex listing, and how many rollouts' heads could not
        be opened."""
        rollouts = [e for e in listing if not e.compressed]
        heads = self._read_heads(rollouts, listing.imports)
        spawned: Counter[str] = Counter()
        mains = []
        for listed, head in zip(rollouts, heads):
            spawn = head.spawn if head is not None else UNKNOWN
            if spawn is None or spawn is UNKNOWN:
                mains.append(listed)
            elif isinstance(spawn.parent_thread_id, str):
                spawned[spawn.parent_thread_id] += 1
        return ([_entry(e, spawned[e.source.session_id], held_in=listing.held_in)
                 for e in mains],
                sum(1 for head in heads if head is None))

    # -- the heads ------------------------------------------------------------------------

    def _kept_head(self, listed: Listed) -> tuple[Head | None, bool]:
        """The head kept for a file, and whether it stands for the file as listed. Called
        under the lock."""
        head = self._heads.get(listed.source.path)
        if head is None or (head.dev, head.ino) != (listed.dev, listed.ino):
            return None, False
        if head.sidecar_stat != listed.sidecar_stat:
            return None, False
        size, was = listed.size or 0, head.size or 0
        if size < was:
            return None, False           # written again: what was read is not its head
        return head, head.settled or size == was

    def _read_heads(self, listeds: Sequence[Listed], imports: Any = None
                    ) -> list[Head | None]:
        """The head of each listing entry, in order: the kept one where it stands, else
        one read now and kept. None where the file could not be read and none is kept."""
        out: list[Head | None] = [None] * len(listeds)
        todo = []
        with self._lock:
            for index, listed in enumerate(listeds):
                if listed.source.harness == OPENCODE:
                    out[index] = row_head(listed)
                    continue
                out[index], stands = self._kept_head(listed)
                if not stands:
                    todo.append(index)
        read = [(index, read_head(listeds[index], imports)) for index in todo]
        if read:
            with self._lock:
                self.head_reads += len(read)
                for index, head in read:
                    if head is not None:
                        self._heads[listeds[index].source.path] = head
                        out[index] = head
        return out

    def read_heads(self, entries: Iterable[Entry] | None = None) -> None:
        """Make sure the head of each of `entries` is read, so `head(entry)` answers
        from what is kept. With None, the head of every session: one such call runs at a
        time, and a caller that arrives meanwhile waits for it and reads nothing."""
        if entries is not None:
            self._read_heads([e.listed for e in entries])
            return

        def every() -> None:
            self._read_heads([e.listed for e in self.gather().entries])

        self._single("heads", every)

    def head(self, entry: Entry) -> Head | None:
        """The entry's head facts, read now unless a kept read stands; None when the file
        could not be read."""
        return self._read_heads([entry.listed])[0]

    def kept_head(self, entry: Entry) -> Head | None:
        """The entry's head facts as last read, with no read; None when none is kept."""
        if entry.harness == OPENCODE:
            return row_head(entry.listed)
        with self._lock:
            return self._kept_head(entry.listed)[0]

    # -- the name ---------------------------------------------------------------------------

    def _name(self, entry: Entry) -> str | None:
        """The newest typed name in a Claude session's last turn: from the kept last-turn
        facts where they stand, else from a kept name, else from one turn read now, which
        is kept as a name alone. One read of a file as listed runs at a time: a caller
        that asks while it runs waits and takes its name. None when there is none or the
        read failed; a failed read is not kept."""
        listed, path = entry.listed, entry.path
        stamp = (listed.size, listed.mtime_ns)

        def kept() -> tuple[str | None] | None:
            tail = self._tails.get((path, ""))
            if tail is not None and tail[0] == stamp:
                return (tail[1].name,)
            named = self._names.get(path)
            if named is not None and named[0] == stamp:
                self._names.move_to_end(path)
                return (named[1],)
            return None

        def read() -> tuple[str | None]:
            ok, name = read_name(listed)
            with self._lock:
                self.name_reads += 1
                if ok:
                    self._names[path] = (stamp, name)
                    self._names.move_to_end(path)
                    while len(self._names) > self._name_max:
                        self._names.popitem(last=False)
            return (name,)

        return self._single(f"name {stamp[0]} {stamp[1]} {path}", read, kept)[0]  # noqa: MX7 -- a key of a file's size and change time

    def facts(self, entry: Entry) -> Facts:
        """What names `entry`: its head's folder and start and its name, each read now
        unless a kept read stands. It reads the head and at most one turn, the last, and
        keeps a name or None of it (at most `name_max` of them) and no other text. Never
        raises for a session that cannot be read: a fact that was not read is None."""
        head = self.head(entry) or Head()
        name = None
        if entry.harness == CLAUDE:
            name = self._name(entry) or head.name
        elif entry.harness == COPILOT:
            name = head.name
        return Facts(name=name, work_dir=head.work_dir, started=head.started)

    # -- the details ------------------------------------------------------------------------

    def _tail(self, entry: Entry, *, program: bool | None) -> Tail | None:
        listed = entry.listed
        if entry.harness == OPENCODE:
            key, stamp = (entry.path, entry.session), (entry.changed_ns,)
        else:
            key, stamp = (entry.path, ""), (listed.size, listed.mtime_ns)
        with self._lock:
            kept = self._tails.get(key)
            if kept is not None and kept[0] == stamp and kept[1].program == program:
                self._tails.move_to_end(key)
                return kept[1]
        tail = read_tail(listed, program=program)
        with self._lock:
            self.tail_reads += 1
            if tail is not None:
                self._tails[key] = (stamp, tail)
                self._tails.move_to_end(key)
                while len(self._tails) > self._tail_max:
                    self._tails.popitem(last=False)
        return tail

    def _prompt(self, entry: Entry, *, program: bool | None) -> Kept | None:
        """The entry's prompt read (its prompt and its count): the kept one where the
        file is as it was kept, else what a read now gives, which is then kept. None
        when the session is not read for one or the read failed; a failed read leaves
        what was kept as it was."""
        if not reads_prompt(entry.harness, program=program):
            return None
        listed, path = entry.listed, entry.path
        with self._lock:
            kept = self._prompts.get(path)
            if kept is not None:
                self._prompts.move_to_end(path)
                if kept.stamp == (listed.dev, listed.ino, listed.size, listed.mtime_ns):
                    return kept
        try:
            read = read_prompt(listed, kept)
        except (Unreadable, OSError, ValueError):
            with self._lock:
                self.prompt_reads += 1
            return None
        found = read.kept
        if found is kept:
            return found                         # the file is as it was kept
        with self._lock:
            self.prompt_reads += 1
            self.prompt_whole += read.whole
            self.prompt_bytes += read.taken
            now = self._prompts.get(path)
            # A read of the same file that began after this one may have been kept
            # meanwhile: it got further, and this one does not replace it.
            if not (now is not None and now is not kept
                    and (now.dev, now.ino) == (found.dev, found.ino)
                    and now.offset > found.offset):
                self._prompts[path] = found
                self._prompts.move_to_end(path)
                while len(self._prompts) > self._tail_max:
                    self._prompts.popitem(last=False)
        return found

    def start_hooks(self, entry: Entry) -> list[dict[str, Any]] | None:
        """The opening hook records of a Claude Code or Codex session (`read_start`),
        oldest first; kept for at most `OPENED_MAX` sessions, least recently used
        dropped. None for OpenCode, whose record marks none, and when the read failed,
        which keeps nothing new."""
        if entry.harness not in (CLAUDE, CODEX):
            return None
        path = entry.path
        with self._lock:
            kept = self._starts.get(path)
            if kept is not None:
                self._starts.move_to_end(path)
        try:
            found = read_start(entry.listed, kept)
        except (Unreadable, ValueError):
            with self._lock:
                self.start_reads += 1
            return None
        if found is not kept:
            with self._lock:
                # A kept read that was only stamped again read no line.
                self.start_reads += kept is None or found.hooks is not kept.hooks
                self._starts[path] = found
                self._starts.move_to_end(path)
                while len(self._starts) > OPENED_MAX:
                    self._starts.popitem(last=False)
        return [dict(hook) for hook in found.hooks]

    def _kept_ends(self, source: Any) -> Ends | None:
        path = source.path
        with self._lock:
            kept = self._ends.get(path)
        try:
            found = read_ends(source, kept)
        except (Unreadable, ValueError):
            with self._lock:
                self.end_reads += 1
            return None
        if found is not kept:
            with self._lock:
                self.end_reads += 1
                self._ends[path] = found
                self._ends.move_to_end(path)
                while len(self._ends) > OPENED_MAX:
                    self._ends.popitem(last=False)
        return found

    def _kept_times(self, sub: Any) -> tuple[float | None, float | None]:
        key = (sub.source.path, sub.agent_id)
        stamp = _stamp(sub.source.path)
        with self._lock:
            kept = self._times.get(key)
            if kept is not None and stamp is not None and kept[0] == stamp:
                self._times.move_to_end(key)
                return kept[1]
        times = read_times(sub)
        with self._lock:
            self.time_reads += 1
            if stamp is not None and times != (None, None):
                self._times[key] = (stamp, times)
                self._times.move_to_end(key)
                while len(self._times) > self._tail_max:
                    self._times.popitem(last=False)
        return times

    def subagent_times(self, listing: Any) -> dict[str, dict[str, Any]]:
        """`{started, last_at, ended}` for every subagent of a listing
        (`find.subagents`), by its agent id: `started` and `last_at` from its own record
        (`read_times`), each kept while its file (an OpenCode child's database) is as it
        was; `ended` from the transcript that spawned it (`read_ends`), kept per
        transcript for at most `OPENED_MAX` of them and read on as it grows.

        * Claude Code: a subagent's starting call (its sidecar's `toolUseId`; for a
          Cowork audit log's subagent, the call its lines name) and its agent id are
          looked for in the main transcript or audit log, or in the file of the subagent
          that spawned it, and the lines naming either are taken in the file's order
          (`_claude_ends`). The newest task notification, in whatever line carries it,
          gives `{at, status}` (its `status`), or None when it says the agent stopped
          with background work of its own still running, or its status is `running`.
          A stop of the subagent (`TaskStop`) is an end too, with the status `killed`.
          A message that resumed the agent after its newest notification or stop makes
          it None again, until a newer one. With none of these, the call's tool result
          gives the end, with `toolUseResult.status`; a background launch's
          acknowledgement is never an end. Where all this leaves the subagent running
          and the newest line is not a resume, its sidecar's `finished: true` ends it,
          at its `last_at`, with no status. While sessions' config names a cut list the
          sidecar is not read for this: it is no part of the list, and its `finished`
          may have been written after the list's moment.
        * Codex: the newest spawn item naming the child thread in the parent rollout,
          when its kind is `completed` or `interrupted`, which is the `status`.
        * OpenCode records no end: None.
        """
        source = listing.source
        by_id = {sub.agent_id: sub for sub in listing.entries}
        try:
            sidecars = configured_cut() is None
        except ConfigError:
            sidecars = False
        ends: dict[str, Ends | None] = {}
        out: dict[str, dict[str, Any]] = {}
        for sub in listing.entries:
            started, last_at = self._kept_times(sub)
            ended, held = None, None
            if source.harness == CLAUDE:
                spawner = (source if sub.parent_agent_id is None
                           else getattr(by_id.get(sub.parent_agent_id), "source", None))
                keys = (sub.tool_use_id, sub.agent_id)
            elif source.harness == CODEX:
                spawner, keys = source, (sub.agent_id,)
            else:
                spawner, keys = None, ()
            keys = tuple(key for key in keys if isinstance(key, str) and key)
            if spawner is not None and keys:
                if spawner.path not in ends:
                    ends[spawner.path] = self._kept_ends(spawner)
                read = ends[spawner.path]
                held = (_newest(*(read.found.get(key) for key in keys))
                        if read is not None else None)
                ended = _ended(held)
            if (ended is None and source.harness == CLAUDE and sidecars
                    and (held is None or held[0] != "resume") and _finished(sub.source.path)):
                ended = {"at": last_at, "status": None}
            out[sub.agent_id] = {"started": started, "last_at": last_at, "ended": ended}
        return out

    def details(self, entry: Entry) -> Details:
        """What a row shows of `entry`: its head facts, its last turn's and its prompt,
        each read now unless a kept read stands. Never raises for a session that cannot
        be read: a fact that was not read is None."""
        head = self.head(entry) or Head()
        tail = self._tail(entry, program=head.by_program) or Tail()
        kept = self._prompt(entry, program=head.by_program)
        return Details(work_dir=head.work_dir, started=head.started,
                       by_program=head.by_program,
                       name=((tail.name or head.name) if entry.harness == CLAUDE
                             else head.name if entry.harness == COPILOT else None),
                       model=tail.model, activity=tail.activity, title=head.title, app=head.app,
                       prompt=None if kept is None else kept.prompt,
                       prompts=None if kept is None else kept.prompts)


# --- the process's catalog ------------------------------------------------------------------

_shared: Catalog | None = None
_shared_lock = threading.Lock()


def shared() -> Catalog:
    """The process's one catalog over the configured roots, made on first use. A page
    server reads through it for its whole life, so what one request read the next
    reuses."""
    global _shared
    with _shared_lock:
        if _shared is None:
            _shared = Catalog()
        return _shared


def reset() -> None:
    """Forget the process's catalog and everything it kept; the next `shared()` makes a
    new one."""
    global _shared
    with _shared_lock:
        _shared = None


__all__ = ["REUSE_S", "TAIL_MAX", "ACTIVITY_BYTES", "WINDOW", "TYPED", "YOU", "AGENT",
           "Entry", "Unread", "Gathered", "Head", "Said", "Details", "Tail", "Kept",
           "PromptRead", "Catalog", "shared", "reset", "by_program", "cut", "row_head",
           "read_head", "reads_prompt", "read_prompt", "read_tail", "NAME_MAX", "Facts",
           "read_name", "OPENED_MAX", "START_HOOK_KEYS", "Start", "read_start", "Ends",
           "read_ends", "read_times", "NOTIFICATION", "INTERIM_NOTE", "INTERIM_STATUS",
           "LAUNCHED", "RESUMED", "STOPPED", "CODEX_ENDS", "QUEUED_MAX", "Told"]
