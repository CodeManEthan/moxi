"""Reading one source's records: `records`, `records_back`, `last_request`,
`records_since` and `window`.

Every read takes a `Source` (or a listing entry, a hit or a `locate` result, which also
bounds the read at the size it carries) and returns its records with the session's `Header`
from the same snapshot: a file read takes the size from the open handle once and reads no
byte past it, and an OpenCode read runs in one read transaction. A read that cannot open or
read its source raises `Unreadable`; it never stands for an empty read. While sessions'
config names a cut list, every read stops at its entry's byte, from the file the entry
checks out at, and one the list doesn't hold or whose entry no longer checks out raises
`Unreadable` with why (`source.unpack`).

* `records` streams every record forward, one line or one message at a time.
* `records_back` maps the newest lines first, for a question about the end of a session.
* `last_request` is the newest request on the source's own chain.
* `records_since` is the forward cursor: the records written since the caller's cursor.
* `window` is the last few turns, with a position to page further back.

**Records read backward.** A line's records need state from lines before it (Claude's
current `promptId`; Codex's turn, model, provider and context window), and a backward read
meets those lines last. So the backward read collects lines back to the line that sets the
turn (a Claude line that writes its own `promptId`, a Codex `task_started`), maps that run
forward, and hands its records on newest first. A Codex run starts from the state after
line 1, which the read always takes. Two facts stay out of reach of a run: a Codex
`thread_settings_applied` written before the run, and, for lines the byte limit cut off
from their turn, the turn itself (their `turn_id` and model are unknown). So a Codex run
that does not start at line 2 starts with its provider unknown, until a settings line in
the run names it: a backward read gives a request the provider a forward read gives, or
none, never another. A backward read counts no lines, so its records' `at` is
`{"line": None, "offset": b}`, except where a request's key is its line number (a Claude
request with no id of any kind, a legacy Codex request): that line is numbered, so its
`request_id` is the one a forward read gives.
"""

from __future__ import annotations

import base64
import binascii
import json
import os
from collections import deque
from collections.abc import Callable, Iterable, Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any, BinaryIO, NamedTuple

from moxi import files

from . import antigravity, chat, claude, codex, copilot, cowork, grok, muse, pi
from .errors import Unreadable
from .reader import LIMIT, START, read_back
from .shape import (ANTIGRAVITY, CHAT, CLAUDE, CODEX, COPILOT, GROK, MUSE, OPENCODE, PI,
                    UNKNOWN, Marker, Record, Request, known)
from .source import Header, Source, file_header, opencode_header, sessions_root_of, unpack

#: The cursor format this reader writes. A cursor with a newer version is refused, and
#: one with an older version restarts the read.
CURSOR_VERSION = 1

#: How many bytes from a file's start the cursor's fingerprint covers (fewer while the
#: file is shorter): the core reader's head.
FINGERPRINT_BYTES = files.HEAD_BYTES

#: The backward read's block and byte limit, and `window`'s limit.
BLOCK = 65536
BACK_LIMIT = 67108864
WINDOW_LIMIT = 8388608

#: The reason a compressed rollout cannot be read.
ZSTD_REASON = ("is a compressed rollout, and sessions reads no zstd (Python 3.12's "
               "standard library has none)")

#: The reason a newer cursor is refused.
NEWER_CURSOR = "cursor from a newer sessions"


# --- opening a file ------------------------------------------------------------------------

def _refuse_compressed(source: Source) -> None:
    if source.harness == CODEX and str(source.path).endswith(".zst"):
        raise Unreadable(f"{source.path} {ZSTD_REASON}")


def _cannot(source: Source, error: OSError) -> Unreadable:
    return Unreadable(f"{source.path} cannot be read ({error.strerror or error})")


def _open(source: Source, bound: int | None) -> tuple[BinaryIO, os.stat_result, int]:
    """The open file, its stat, and the byte the read treats as its end."""
    _refuse_compressed(source)
    try:
        handle = open(source.path, "rb")
    except OSError as exc:
        raise _cannot(source, exc) from exc
    try:
        st = os.fstat(handle.fileno())
    except OSError as exc:
        handle.close()
        raise _cannot(source, exc) from exc
    end = st.st_size if bound is None else min(st.st_size, bound)
    return handle, st, end


def _lazy_header(source: Source, dev: int, ino: int, end: int) -> Callable[[], Header]:
    """The file's header, read from its head up to `end` when first asked for. It is read
    from the file the read opened: if the path names another file by then, it raises
    Unreadable rather than describe that one."""
    def read() -> Header:
        try:
            handle = open(source.path, "rb")
        except OSError as exc:
            raise _cannot(source, exc) from exc
        with handle:
            st = os.fstat(handle.fileno())
            if (st.st_dev, st.st_ino) != (dev, ino):
                raise Unreadable(f"{source.path} was replaced after it was read")
            return file_header(source, handle, end)
    return read


class _Once:
    """A value computed on first use."""

    __slots__ = ("_make", "_value", "_done")

    def __init__(self, make: Callable[[], Any] | None = None, value: Any = None):
        self._make = make
        self._value = value
        self._done = make is None

    def get(self) -> Any:
        if not self._done:
            self._value = self._make()
            self._done = True
            self._make = None
        return self._value


def _wanted(kinds: Iterable[str] | None) -> frozenset[str] | None:
    if kinds is None:
        return None
    if isinstance(kinds, str):
        return frozenset({kinds})
    return frozenset(kinds)


def _require_session(source: Source) -> str:
    if source.session_id is None:
        raise ValueError("an OpenCode read of records names its session "
                         "(Source.session_id); only records_since reads the database whole")
    return source.session_id


def _opencode():
    # Imported on first use: it brings sqlite3, which a file reader never needs.
    from . import opencode
    return opencode


# --- results -------------------------------------------------------------------------------

class Read:
    """A forward read: iterate it for the records, in `at` order (a Claude request comes
    where it ended, at its newest line). `header` is the session's header from the same
    snapshot. The source stays open until the records run out or `close()` is called; use
    it as a context manager to be sure."""

    def __init__(self, harness: str, header: _Once, records: Iterator[Record],
                 closer: Callable[[], None]):
        self.harness = harness
        self._header = header
        self._records = records
        self._closer = closer

    @property
    def header(self) -> Header:
        return self._header.get()

    def __iter__(self) -> Iterator[Record]:
        return self._records

    def close(self) -> None:
        self._records.close()  # type: ignore[attr-defined]
        self._closer()

    def __enter__(self) -> Read:
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()


class Back:
    """A backward read: iterate it for the records, newest first, each request key once
    (from its newest line, with that line's values).

    * `ended`: how the read ended, as `read_back` says it: `start` once every line back to
      line 1 (line 2 with `read_head`) was read, `limit` when the byte limit stopped it with
      lines left, None until the records run out or when the caller stops first. An
      OpenCode read always reaches the session's first record, so it is `start`.
    * `first`: with `read_head`, line 1's records (an OpenCode session's first message's), not
      also among the records iterated; None without `read_head`, or when line 1 does not end
      within the limit.
    * `header`: the session's header, read when first asked for.
    """

    def __init__(self, harness: str, header: _Once, records: Iterator[Record],
                 first: tuple[Record, ...] | None, ended: str | None = None,
                 closer: Callable[[], None] | None = None):
        self.harness = harness
        self._header = header
        self._records = records
        self._closer = closer
        self.first = first
        self.ended = ended

    @property
    def header(self) -> Header:
        return self._header.get()

    def __iter__(self) -> Iterator[Record]:
        return self._records

    def close(self) -> None:
        close = getattr(self._records, "close", None)
        if close is not None:
            close()
        if self._closer is not None:
            self._closer()

    def __enter__(self) -> Back:
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()


class LastRequest:
    """The newest request on a source's own chain (`request`, None when the read found
    none) and how the read ended (`ended`): None when it found one, `start` when it read
    back to the source's start and found none, `limit` when the byte limit stopped it
    first. `header` is read when first asked for."""

    __slots__ = ("request", "ended", "_header")

    def __init__(self, request: Request | None, ended: str | None, header: _Once):
        self.request = request
        self.ended = ended
        self._header = header

    @property
    def header(self) -> Header:
        return self._header.get()

    def __repr__(self) -> str:
        key = self.request.request_id if self.request is not None else None
        return f"LastRequest(request={key!r}, ended={self.ended!r})"


class Batch:
    """One `records_since` call.

    * `records`: the records new since the cursor, in order. Only requests and skill
      loads ever come again: a request a later line adds to, a load a later line gives
      its outcome or folder, or (OpenCode) every record of a message read again; the
      caller replaces them by `request_id` (a load: by its `id`; OpenCode: by
      `request_id`, `call_id` or `at`).
    * `cursor`: the opaque cursor to hand back next time.
    * `reset`: true when the caller must drop what it holds for the source: the cursor
      could not be trusted, or the file was rewritten, and the read started over.
    * `complete`: whether the call read every complete line the source holds: false when
      `max_bytes` stopped it with complete lines left. An unterminated last line is left
      for a later call and does not make a batch incomplete, and neither does a Grok or
      Muse prompt held at the file's end because no line has named its turn yet.
    * `closed`: the keys of requests an earlier batch handed on with `final` false that
      this batch saw end. A key this batch yields is never also in `closed`.
    * `gone`: OpenCode only, at least how many message rows read earlier are gone; None
      for a file.
    * `header`: the session's header, read when first asked for; None when nothing was
      read (the caller keeps the one it has).
    * `prompt_ids`: Claude only, the `promptId`s this batch's lines moved the turn to, in
      order, whatever `kinds` keeps (`claude.Mapper.started`). The batches of a file from
      no cursor name every prompt id it wrote, a prompt that drew no request included.
      Empty for Codex and OpenCode.
    """

    __slots__ = ("records", "cursor", "reset", "complete", "closed", "gone", "prompt_ids",
                 "_header")

    def __init__(self, *, records: tuple[Record, ...], cursor: str, reset: bool,
                 complete: bool, closed: tuple[str, ...], gone: int | None,
                 header: _Once | None, prompt_ids: tuple[str, ...] = ()):
        self.records = records
        self.prompt_ids = prompt_ids
        self.cursor = cursor
        self.reset = reset
        self.complete = complete
        self.closed = closed
        self.gone = gone
        self._header = header

    @property
    def header(self) -> Header | None:
        return self._header.get() if self._header is not None else None

    def __repr__(self) -> str:
        return (f"Batch(records={len(self.records)}, reset={self.reset}, "
                f"complete={self.complete}, closed={self.closed!r}, gone={self.gone!r})")


class Window:
    """The last turns of a session, oldest record first.

    * `records`: the turns' records, oldest first.
    * `has_earlier`: true when the session has records before them.
    * `before`: with `has_earlier`, the position to hand back as `window(before=...)` for
      the turns before these (a byte offset in a file, a message id in OpenCode); None
      otherwise.
    * `ended`: the backward read's ending, as `Back.ended`. At `limit` the byte limit
      stopped the read: a turn it may have cut short is left out unless it is the only
      one, and then it is returned as far as it was read.
    * `header`: read when first asked for.
    """

    __slots__ = ("records", "has_earlier", "before", "ended", "_header")

    def __init__(self, records: tuple[Record, ...], *, has_earlier: bool, before: Any,
                 ended: str | None, header: _Once):
        self.records = records
        self.has_earlier = has_earlier
        self.before = before
        self.ended = ended
        self._header = header

    @property
    def header(self) -> Header:
        return self._header.get()

    def __repr__(self) -> str:
        return (f"Window(records={len(self.records)}, has_earlier={self.has_earlier}, "
                f"before={self.before!r}, ended={self.ended!r})")


# --- the forward read ----------------------------------------------------------------------

#: The file mapper each harness uses; OpenCode maps database rows in its snapshot.
MAPPERS = {CHAT: chat.Mapper, CLAUDE: claude.Mapper, CODEX: codex.Mapper, OPENCODE: None, MUSE: muse.Mapper,
           GROK: grok.Mapper, ANTIGRAVITY: antigravity.Mapper, PI: pi.Mapper,
           COPILOT: copilot.Mapper}
#: The feed kind each harness uses; OpenCode feeds database rows rather than file lines.
FEEDS = {CHAT: "file", CLAUDE: "file", CODEX: "file", OPENCODE: "database", MUSE: "file",
         GROK: "file", ANTIGRAVITY: "file", PI: "file", COPILOT: "file"}

def _mapper(source: Source, *, keep_raw: bool, wanted: frozenset[str] | None, prompt_id: str | None = None, open_key: str | None = None,
            state: codex.State | None = None, loads: claude.SkillLoads | None = None,
            linked: bool = False, provider: Any = None, helpers: bool = False,
            turns: dict[str | None, str] | None = None):
    """The mapper for one read of `source`. `linked` marks a whole forward read: only it
    hands Antigravity's mapper the transcript's path, so only it reads the subagent
    tracking files beside it. `helpers` and `turns` are Copilot's alone: a read of every
    agent's lines, and the turns an earlier read held."""
    mapper = MAPPERS[source.harness]
    if mapper is chat.Mapper:
        return chat.Mapper(session_id=source.session_id, keep_raw=keep_raw, turn_id=prompt_id)
    if mapper is claude.Mapper:
        if cowork.is_audit_source(source):
            return cowork.AuditMapper(session_id=source.session_id, agent_id=source.agent_id,
                                      keep_raw=keep_raw, prompt_id=prompt_id, open_key=open_key,
                                      kinds=wanted)
        return claude.Mapper(session_id=source.session_id, agent_id=source.agent_id,
                             keep_raw=keep_raw, prompt_id=prompt_id, open_key=open_key,
                             kinds=wanted, loads=loads)
    if mapper is codex.Mapper:
        return codex.Mapper(session_id=source.session_id, agent_id=source.agent_id,
                            keep_raw=keep_raw, state=state, kinds=wanted,
                            sessions_root=sessions_root_of(source.path))
    if mapper is antigravity.Mapper:
        return antigravity.Mapper(session_id=source.session_id, agent_id=source.agent_id,
                                  keep_raw=keep_raw, path=source.path if linked else None)
    if mapper is muse.Mapper:
        return muse.Mapper(session_id=source.session_id, agent_id=source.agent_id,
                           keep_raw=keep_raw, provider=provider)
    if mapper is grok.Mapper:
        return grok.Mapper(session_id=source.session_id, agent_id=source.agent_id,
                           keep_raw=keep_raw)
    if mapper is pi.Mapper:
        # The path lets a read that starts past line 1 read the head a fork is read by.
        return pi.Mapper(session_id=source.session_id, agent_id=source.agent_id,
                         keep_raw=keep_raw, path=source.path)
    if mapper is copilot.Mapper:
        return copilot.Mapper(session_id=source.session_id, agent_id=source.agent_id,
                              keep_raw=keep_raw, helpers=helpers, turns=turns)
    raise ValueError("OpenCode records come from database rows")


def _skipper(source: Source, mapper: Any,
             wanted: frozenset[str] | None) -> Callable[[bytes], bool] | None:
    """What tells a filtered read that a line can be passed by, None for a read that
    keeps every kind."""
    if wanted is None:
        return None
    if source.harness == CLAUDE:
        return mapper.skip
    if source.harness in (MUSE, GROK, ANTIGRAVITY, PI, COPILOT, CHAT):
        return None
    return lambda raw: (not mapper.busy
                        and not codex.needs_decode(raw, wanted, legacy=mapper.state.legacy))


def _feed(source: Source, mapper: Any, data: bytes, wanted: frozenset[str] | None, *,
          line: int, offset: int, unterminated: bool = False) -> list[Record]:
    """One line through the mapper, skipping what a filtered read does not need: a line
    that cannot give a requested record or change one is not decoded, and a Claude line
    that can only move the turn is read for its `promptId` alone (`claude.Mapper.skip`)."""
    if wanted is not None:
        if source.harness == CLAUDE:
            if mapper.skip(data):
                return []
        elif source.harness == CODEX and not mapper.busy and not codex.needs_decode(
                data, wanted, legacy=mapper.state.legacy):
            return []
    return mapper.feed(data, line=line, offset=offset, unterminated=unterminated)


def _file_records(source: Source, handle: BinaryIO, end: int,
                  wanted: frozenset[str] | None, *, keep_raw: bool,
                  linked: bool = False, helpers: bool = False) -> Iterator[Record]:
    try:
        mapper = _mapper(source, keep_raw=keep_raw, wanted=wanted, linked=linked,
                         helpers=helpers)
        handle.seek(0)
        offset = 0
        number = 0
        while offset < end:
            data = handle.readline(end - offset)
            if not data:
                break
            number += 1
            start, offset = offset, offset + len(data)
            for record in _feed(source, mapper, data, wanted, line=number, offset=start,
                                unterminated=not data.endswith(b"\n")):
                if wanted is None or record.kind in wanted:
                    yield record
        for record in mapper.finish():
            if wanted is None or record.kind in wanted:
                yield record
    except OSError as exc:
        raise _cannot(source, exc) from exc
    finally:
        handle.close()


def records(source: Any, *, kinds: Iterable[str] | None = None,
            keep_raw: bool = False, helpers: bool = False) -> Read:
    """Every record of the source, forward, one line (OpenCode: one message and its
    parts) held at a time.

    A Copilot source reads the lines of the agent it names (`Source.agent_id`, the main
    agent's with None); `helpers` reads every agent's lines of the file instead, each
    record naming its agent in `agent_id`. For every other harness `helpers` changes
    nothing.

    `kinds` keeps only records of those kinds, and a line that cannot give one is not
    decoded; the records that come are the same as without it. `keep_raw` puts each
    line's or row's decoded object in its records' `raw`. A request still open at the end
    of the file comes with `final` false. Raises Unreadable when the source cannot be
    opened or read (a compressed rollout among them), and ValueError for an OpenCode
    source that names no session. An OpenCode read checks the session table when it
    opens and the message and part tables when its records are first asked for, so its
    `header` needs only the first.
    """
    src, bound = unpack(source)
    wanted = _wanted(kinds)
    if src.harness == OPENCODE:
        oc = _opencode()
        session_id = _require_session(src)
        snap = oc.Snapshot(src.path)
        try:
            row = snap.session(session_id)
        except BaseException:
            snap.close()
            raise

        # The message and part columns are checked when the records are first asked
        # for, so a caller that reads only the header needs only the session table.
        def stream() -> Iterator[Record]:
            try:
                snap.require("message", "part")
                yield from snap.records(session_id, kinds=wanted, keep_raw=keep_raw)
            finally:
                snap.close()
        return Read(OPENCODE, _Once(value=opencode_header(src, row)), stream(), snap.close)
    handle, st, end = _open(src, bound)
    return Read(src.harness, _Once(_lazy_header(src, st.st_dev, st.st_ino, end)),
                _file_records(src, handle, end, wanted, keep_raw=keep_raw,
                              linked=wanted is None or "unmapped" in wanted,
                              helpers=helpers),
                handle.close)


# --- the backward read ---------------------------------------------------------------------

class _LineNumbers:
    """Line numbers for byte offsets of one file, counted from the newlines before the
    offset. The first count reads from the file's start; later ones count only between
    the offset asked for and the one counted last."""

    def __init__(self, source: Source, end: int):
        self.source = source
        self.end = end
        self.known: tuple[int, int] = (0, 1)

    def _newlines(self, start: int, stop: int) -> int:
        try:
            with open(self.source.path, "rb") as fh:
                fh.seek(start)
                count = 0
                left = stop - start
                while left > 0:
                    data = fh.read(min(BLOCK, left))
                    if not data:
                        break
                    count += data.count(b"\n")
                    left -= len(data)
                return count
        except OSError as exc:
            raise _cannot(self.source, exc) from exc

    def number(self, offset: int) -> int:
        at, line = self.known
        if offset >= at:
            line += self._newlines(at, offset)
        else:
            line -= self._newlines(offset, at)
        self.known = (offset, line)
        return line


class _Pushback:
    """An iterator that takes lines back."""

    def __init__(self, items: Iterator):
        self.items = items
        self.back: deque = deque()

    def __iter__(self) -> _Pushback:
        return self

    def __next__(self):
        if self.back:
            return self.back.popleft()
        return next(self.items)

    def push(self, items: list) -> None:
        self.back.extendleft(reversed(items))

    def at_start(self) -> bool:
        """True when no line is left: none taken back, and the read under it reached
        the line it stops at (`ended` is set one line early, as `read_back` does)."""
        return not self.back and getattr(self.items, "ended", None) == START


def _own_prompt(raw: bytes) -> str | None:
    """The `promptId` a Claude line writes for itself, None when it writes none (or an
    empty one, or one that is not a string, or the line does not decode)."""
    if b'"promptId"' not in raw:
        return None
    entry = claude.parse_line(raw)
    prompt = entry.get("promptId") if entry is not None else None
    return prompt if isinstance(prompt, str) and prompt else None


def _claude_anchor(raw: bytes) -> bool:
    """A line that writes its own `promptId`: the turn of every line after it, up to the
    next such line, is known from it."""
    return _own_prompt(raw) is not None


def _codex_anchor(raw: bytes) -> bool:
    """A `task_started` event: a turn's start, from which its lines map forward."""
    if b'"task_started"' not in raw:
        return False
    entry = claude.parse_line(raw)
    payload = entry.get("payload") if entry is not None else None
    return (entry.get("type") == "event_msg" and isinstance(payload, dict)
            and payload.get("type") == "task_started")


def _codex_token_count(raw: bytes) -> bool:
    if b'"token_count"' not in raw:
        return False
    entry = claude.parse_line(raw)
    payload = entry.get("payload") if entry is not None else None
    return (entry.get("type") == "event_msg" and isinstance(payload, dict)
            and payload.get("type") == "token_count")


def _unnumbered(request_id: str) -> bool:
    """A request key that fell back on a line number the backward read did not know."""
    return request_id == "line:None" or (request_id.startswith("tc:")
                                         and request_id.endswith(":None"))


class _ClaudeBack:
    """Claude Code lines, newest first, to records, newest first."""

    def __init__(self, source: Source, wanted: frozenset[str] | None, *, keep_raw: bool,
                 numbers: _LineNumbers):
        self.source = source
        self.wanted = wanted
        self.keep_raw = keep_raw
        self.numbers = numbers
        self.seen: set[str] = set()
        self.ended_newer = False       # a newer line ended every request older than it

    def _map(self, raw: bytes, at_line: int | None, offset: int, prompt: str | None,
             *, unterminated: bool):
        return claude.line_records(raw, position={"line": at_line, "offset": offset},
                                   session_id=self.source.session_id,
                                   agent_id=self.source.agent_id, prompt_id=prompt,
                                   keep_raw=self.keep_raw, unterminated=unterminated)

    def gives(self, raw: bytes) -> bool:
        """Whether a line can give a kept record or change one (end a request, so set an
        older one's `final`). A line that can't matters only by the turn it may start,
        and that reaches only the lines newer than it. Always true without a filter."""
        if self.wanted is None:
            return True
        for kind in self.wanted:
            markers = claude.MARKER_BYTES.get(kind)
            if markers is None or any(marker in raw for marker in markers):
                return True
        return b'"turn_duration"' in raw

    def run(self, segment: list[tuple[bytes, bool, int]],
            newest: int = 0) -> list[Record]:
        """One run of lines (newest first) whose oldest line sets the turn, or that
        starts the file. Returns its records, newest first.

        `newest` is the place in the run of its newest line that `gives`; the lines
        newer than it are not decoded: they give no kept record, and the turn they may
        start reaches no line that does."""
        lines = []
        prompt = None
        for raw, unterminated, offset in reversed(segment[newest:]):
            if self.wanted is not None and not claude.needs_decode(raw, self.wanted):
                continue
            before = prompt
            request, recs, prompt = self._map(raw, None, offset, prompt, unterminated=unterminated)
            if request is not None and _unnumbered(request.request_id):
                request, recs, prompt = self._map(raw, self.numbers.number(offset),
                                                  offset, before, unterminated=unterminated)
            lines.append((request, recs))
        out: list[Record] = []
        for request, recs in reversed(lines):
            if request is not None:
                if request.request_id not in self.seen:
                    self.seen.add(request.request_id)
                    out.append(replace(request, final=self.ended_newer))
                self.ended_newer = True
            elif recs and recs[0].raw_kind == "system/turn_duration":
                self.ended_newer = True
            out.extend(reversed(recs))
        return out

    def first(self, raw: bytes, *, unterminated: bool) -> tuple[Record, ...]:
        request, recs, _ = self._map(raw, 1, 0, None, unterminated=unterminated)
        out = list(recs)
        if request is not None:
            out.insert(0, request)
        return tuple(out)

    def records(self, lines: Iterator) -> Iterator[Record]:
        """The records of `lines` (newest first), a run at a time.

        A line that can't give a kept record (`gives`), read while no newer line of the
        run can either, is not looked at for the turn it starts: that turn would reach
        no line that gives a record, and the older lines map the same in either run. So
        a long tool result after a session's newest request is not decoded at all."""
        segment: list = []
        newest = None                    # the run's newest line that gives a kept record
        for item in lines:
            segment.append(item)
            if newest is None:
                if not self.gives(item[0]):
                    continue
                newest = len(segment) - 1
            if _claude_anchor(item[0]):
                yield from self.run(segment, newest)
                segment = []
                newest = None
        if segment:
            yield from self.run(segment, len(segment) if newest is None else newest)


class _AuditBack:
    """Cowork `audit.jsonl` lines, newest first, to records, newest first."""

    def __init__(self, source: Source, wanted: frozenset[str] | None, *, keep_raw: bool,
                 numbers: _LineNumbers):
        self.source = source
        self.wanted = wanted
        self.keep_raw = keep_raw
        self.numbers = numbers
        self.seen: set[str] = set()
        self.ended_newer = False

    def _map(self, raw: bytes, at_line: int | None, offset: int, prompt: str | None,
             *, unterminated: bool):
        return cowork.audit_line_records(raw, position={"line": at_line, "offset": offset},
                                         session_id=self.source.session_id,
                                         agent_id=self.source.agent_id, prompt_id=prompt,
                                         keep_raw=self.keep_raw, unterminated=unterminated)

    def run(self, segment: list[tuple[bytes, bool, int]]) -> list[Record]:
        lines = []
        prompt = None
        for raw, unterminated, offset in reversed(segment):
            before = prompt
            pending, recs, prompt = self._map(raw, None, offset, prompt,
                                              unterminated=unterminated)
            if pending is not None and _unnumbered(pending[4]):
                pending, recs, prompt = self._map(raw, self.numbers.number(offset), offset,
                                                  before, unterminated=unterminated)
            lines.append((pending, recs))
        out: list[Record] = []
        for pending, recs in reversed(lines):
            if pending is not None:
                req_id = pending[4]
                if req_id not in self.seen:
                    self.seen.add(req_id)
                    out.append(cowork.audit_build_request(pending, final=self.ended_newer))
                self.ended_newer = True
            out.extend(reversed(recs))
        return out

    def first(self, raw: bytes, *, unterminated: bool) -> tuple[Record, ...]:
        pending, recs, _ = self._map(raw, 1, 0, None, unterminated=unterminated)
        out = list(recs)
        if pending is not None:
            out.insert(0, cowork.audit_build_request(pending, final=True))
        return tuple(out)

    def records(self, lines: Iterator) -> Iterator[Record]:
        segment: list = []
        for item in lines:
            segment.append(item)
            if cowork.is_audit_turn_start(item[0], agent_id=self.source.agent_id) is not None:
                yield from self.run(segment)
                segment = []
        if segment:
            yield from self.run(segment)


class _CodexBack:
    """Codex lines, newest first, to records, newest first, each run mapped forward from
    the state after line 1.

    The rule: a backward read gives a request the provider a forward read gives it, or
    `UNKNOWN`, never another. A `thread_settings_applied` line sets the provider for every
    line after it, and a run that does not start right after line 1 may have one before
    it that the read has not met. So line 1's provider holds only for the run that starts
    at line 2; any other run starts with the provider unknown, and learns it from a
    settings line inside the run.
    """

    def __init__(self, source: Source, wanted: frozenset[str] | None, *, keep_raw: bool,
                 numbers: _LineNumbers, start: codex.State):
        self.source = source
        self.wanted = wanted
        self.keep_raw = keep_raw
        self.numbers = numbers
        self.start = start
        self.cut = replace(start, provider=UNKNOWN)

    def _map(self, raw: bytes, at_line: int | None, offset: int, state: codex.State,
             *, unterminated: bool):
        return codex.line_records(raw, position={"line": at_line, "offset": offset}, state=state,
                                  agent_id=self.source.agent_id, keep_raw=self.keep_raw,
                                  unterminated=unterminated)

    def run(self, segment: list[tuple[bytes, bool, int]], state: codex.State) -> list[Record]:
        lines = []
        for raw, unterminated, offset in reversed(segment):
            if self.wanted is not None and not codex.needs_decode(raw, self.wanted,
                                                                  legacy=state.legacy):
                continue
            before = state
            recs, state = self._map(raw, None, offset, state, unterminated=unterminated)
            if any(r.kind == "request" and _unnumbered(r.request_id) for r in recs):
                recs, state = self._map(raw, self.numbers.number(offset), offset, before,
                                        unterminated=unterminated)
            lines.append(recs)
        out: list[Record] = []
        for recs in reversed(lines):
            out.extend(reversed(recs))
        return out

    def records(self, lines: Iterator) -> Iterator[Record]:
        pending = _Pushback(iter(lines))
        while True:
            segment: list = []
            anchored = False
            for item in pending:
                segment.append(item)
                if _codex_anchor(item[0]):
                    anchored = True
                    break
            if not segment:
                return
            state = self.start if pending.at_start() else self.cut
            if anchored and state.legacy:
                # A legacy request skips a repeat of the previous `token_count`, which can
                # sit before the turn: read back to it for the state, and hand the lines
                # read on the way to the next run.
                looked = []
                for item in pending:
                    looked.append(item)
                    if _codex_token_count(item[0]):
                        _, state = self._map(item[0], None, item[2], state, unterminated=False)
                        break
                pending.push(looked)
            yield from self.run(segment, state)


def _filtered(records: Iterable[Record], wanted: frozenset[str] | None) -> Iterator[Record]:
    if wanted is None:
        yield from records
    else:
        for record in records:
            if record.kind in wanted:
                yield record


def _loads_forward(src: Source, end: int, *, keep_raw: bool) -> list[Record]:
    """A file's skill loads up to `end`, read forward, newest first by position. A load
    needs every line before it (the ids read so far, a held call, a fork's opening line,
    Codex's skill list), so a backward read takes them from a forward one."""
    try:
        handle = open(src.path, "rb")
    except OSError as exc:
        raise _cannot(src, exc) from exc
    loads = list(_file_records(src, handle, end, frozenset({"skill_load"}),
                               keep_raw=keep_raw))
    loads.sort(key=lambda r: r.at.get("offset", 0), reverse=True)
    return loads


def _merged(loads: list[Record], others: Iterator[Record]) -> Iterator[Record]:
    """Loads (newest first) placed among a backward read's records by their offset, each
    load ahead of the records of its own line."""
    at = 0
    for record in others:
        offset = record.at.get("offset")
        while at < len(loads) and offset is not None \
                and loads[at].at.get("offset", 0) >= offset:
            yield loads[at]
            at += 1
        yield record
    yield from loads[at:]


def _muse_provider_before(src: Source, *, window_start: int, block: int,
                          fallback: Any) -> Any:
    """The Muse provider in force at `window_start`: the newest provider line before
    it, or `fallback` (the header's provider) when there is none.

    The scan reads backward in `block`-byte blocks and stops at the first
    `run.model.configured` or `runtime.session.metadata` line whose record names a
    provider, so in a session whose runs configure their model it stops just before
    the window; only a session with no such line before the window is scanned back
    to its start, where the fallback applies anyway.
    """
    if window_start <= 0:
        return fallback
    try:
        scan = read_back(src.path, block=block, limit=window_start,
                         end=window_start, offsets=True)
    except OSError as exc:
        raise _cannot(src, exc) from exc
    try:
        for raw, _unterminated, _offset in scan:
            if b"run.model.configured" not in raw \
                    and b"runtime.session.metadata" not in raw:
                continue
            try:
                entry = json.loads(raw)
            except (UnicodeDecodeError, json.JSONDecodeError):
                continue
            if not isinstance(entry, dict) \
                    or entry.get("payload_type") not in (
                        "run.model.configured", "runtime.session.metadata"):
                continue
            payload = entry.get("payload")
            record = payload.get("record") if isinstance(payload, dict) else None
            provider = record.get("provider_id") if isinstance(record, dict) else None
            if isinstance(provider, str):
                return provider
    finally:
        scan.close()
    return fallback


def _file_back(src: Source, *, end: int | None, wanted: frozenset[str] | None,
               block: int, limit: int, read_head: bool, keep_raw: bool) -> Back:
    if src.harness in (MUSE, GROK, ANTIGRAVITY, PI, COPILOT, CHAT):
        try:
            reader = read_back(src.path, block=block, limit=limit, end=end, offsets=True)
        except OSError as read_exc:
            raise _cannot(src, read_exc) from read_exc
        header = _Once(_lazy_header(src, reader.stat.st_dev, reader.stat.st_ino, reader.size))
        numbers = _LineNumbers(src, reader.size)
        back = Back(src.harness, header, iter(()), () if read_head else None,
                    closer=reader.close)

        def simple_stream() -> Iterator[Record]:
            try:
                lines = list(reader)
                provider = None
                if src.harness == MUSE and reader.ended != START:
                    # The limit stopped before line 1, so the mapper never meets
                    # the lines that name the provider; seed it with the provider
                    # in force at the window's first line.
                    fallback = header.get().extra.get("provider_id")
                    provider = _muse_provider_before(
                        src, window_start=min(
                            (offset for _raw, _unterminated, offset in lines),
                            default=0),
                        block=block, fallback=fallback) if lines else fallback
                mapper = _mapper(src, keep_raw=keep_raw, wanted=wanted,
                                 provider=provider)
                mapped: list[Record] = []
                for raw, unterminated, offset in reversed(lines):
                    mapped.extend(mapper.feed(raw, line=numbers.number(offset),
                                              offset=offset, unterminated=unterminated))
                mapped.extend(mapper.finish())
                yield from _filtered(reversed(mapped), wanted)
                back.ended = reader.ended
            except OSError as exc:
                raise _cannot(src, exc) from exc
            finally:
                reader.close()

        back._records = simple_stream()
        return back
    _refuse_compressed(src)
    if wanted is not None and "skill_load" in wanted:
        return _file_back_loads(src, end=end, wanted=wanted, block=block, limit=limit,
                                read_head=read_head, keep_raw=keep_raw)
    codex_file = src.harness == CODEX
    try:
        reader = read_back(src.path, block=block, limit=limit, read_head=read_head or codex_file,
                           end=end, offsets=True)
    except OSError as read_exc:
        raise _cannot(src, read_exc) from read_exc
    header = _Once(_lazy_header(src, reader.stat.st_dev, reader.stat.st_ino, reader.size))
    numbers = _LineNumbers(src, reader.size)
    first: tuple[Record, ...] | None = None
    tail: tuple[Record, ...] = ()
    # Line 1 is unterminated only when it is the whole file and ends without a newline.
    first_open = reader.first is not None and 0 < reader.size == len(reader.first)
    if codex_file:
        state = codex.State(session_id=src.session_id) if src.session_id is not None \
            else codex.State()
        line_one: list[Record] = []
        if reader.first is not None and reader.first.strip():
            line_one, state = codex.line_records(
                reader.first, position={"line": 1, "offset": 0}, state=state,
                agent_id=src.agent_id, keep_raw=keep_raw, unterminated=first_open)
        mapper: Any = _CodexBack(src, wanted, keep_raw=keep_raw, numbers=numbers, start=state)
        if read_head:
            first = tuple(_filtered(line_one, wanted)) if reader.first is not None else None
        else:
            tail = tuple(_filtered(reversed(line_one), wanted))
    elif cowork.is_audit_source(src):
        audit_mapper = _AuditBack(src, wanted, keep_raw=keep_raw, numbers=numbers)
        mapper = audit_mapper
        if read_head and reader.first is not None:
            first = tuple(_filtered(audit_mapper.first(
                reader.first, unterminated=first_open), wanted)) \
                if reader.first.strip() else ()
    else:
        claude_mapper = _ClaudeBack(src, wanted, keep_raw=keep_raw, numbers=numbers)
        mapper = claude_mapper
        if read_head and reader.first is not None:
            first = tuple(_filtered(claude_mapper.first(
                reader.first, unterminated=first_open), wanted)) \
                if reader.first.strip() else ()

    back = Back(src.harness, header, iter(()), first, closer=reader.close)

    def stream() -> Iterator[Record]:
        try:
            yield from _filtered(mapper.records(reader), wanted)
            if tail and reader.ended == START:
                yield from tail
            back.ended = reader.ended
        except OSError as exc:
            raise _cannot(src, exc) from exc
        finally:
            reader.close()

    back._records = stream()
    return back


def _file_back_loads(src: Source, *, end: int | None, wanted: frozenset[str], block: int,
                     limit: int, read_head: bool, keep_raw: bool) -> Back:
    """`_file_back` for a read that asks for skill loads: the other kinds backward as
    always, the loads from a forward read of the whole file, merged by position."""
    others = wanted - {"skill_load"}
    back = _file_back(src, end=end, wanted=others or frozenset({"request"}), block=block,
                      limit=limit, read_head=read_head, keep_raw=keep_raw)
    size = end
    if size is None:
        try:
            size = os.stat(src.path).st_size
        except OSError as exc:
            back.close()
            raise _cannot(src, exc) from exc
    try:
        loads = _loads_forward(src, size, keep_raw=keep_raw)
    except BaseException:
        back.close()
        raise
    inner = back._records
    if not others:
        if back.first is not None:
            back.first = ()
        back.close()
        back._records = iter(loads)
        back.ended = START
        return back
    back._records = _merged(loads, inner)
    return back


def records_back(source: Any, *, kinds: Iterable[str] | None = None, block: int = BLOCK,
                 limit: int = BACK_LIMIT, read_head: bool = False, keep_raw: bool = False) -> Back:
    """The source's records, newest first, read backward from its end in `block`-byte
    reads up to `limit` bytes (`read_back`'s read), each request key once, from its newest
    line.

    A Claude request's `final` is true when a newer line belongs to another request or ends
    the turn. A Muse request carries the provider a whole read gives it even when `limit`
    stops the read before line 1: the seed is the newest provider line before the window
    (the head's metadata line, or a later model-configured line), with the header's
    provider when there is none.
    With `read_head`, line 1 is read first and its records are `Back.first`. An
    unterminated last line that does not decode is a `malformed` record with
    `unterminated` true. An OpenCode session is read whole, in one read transaction, and
    its records come in the exact reverse of a forward read's order. Raises Unreadable
    when the source cannot be opened or read.

    Skill loads come only when `kinds` names `skill_load`. A load needs every line
    before it, so a file's loads are read forward over the whole file, past `limit`, and
    placed newest first among the other records by their offset; each comes once, as a
    whole forward read gives it, `at` with its line number.
    """
    src, bound = unpack(source)
    wanted = _wanted(kinds)
    if src.harness == OPENCODE:
        return _opencode_back(src, wanted, read_head=read_head, keep_raw=keep_raw)
    return _file_back(src, end=bound, wanted=wanted, block=block, limit=limit, read_head=read_head,
                      keep_raw=keep_raw)


def _opencode_back(src: Source, wanted: frozenset[str] | None, *, read_head: bool,
                   keep_raw: bool) -> Back:
    oc = _opencode()
    session_id = _require_session(src)
    with oc.Snapshot(src.path) as snap:
        row = snap.session(session_id)
        snap.require("message", "part")
        agent_id = snap._agent_id(session_id)
        skill_loads = wanted is not None and "skill_load" in wanted
        messages = [list(_filtered(oc.message_records(message, snap._parts(message[0]),
                                                      agent_id=agent_id,
                                                      keep_raw=keep_raw,
                                                      skill_loads=skill_loads), wanted))
                    for message in snap._messages(session_id)]
    first = None
    if read_head:
        first = tuple(messages.pop(0)) if messages else ()
    out = [record for recs in reversed(messages) for record in reversed(recs)]
    return Back(OPENCODE, _Once(value=opencode_header(src, row)), iter(out), first,
                ended=oc.BACK_ENDED)


def last_request(source: Any, *, synthetic: bool = False, limit: int = BACK_LIMIT,
                 block: int = BLOCK) -> LastRequest:
    """The newest request on the source's own chain: its input tokens are the session's
    current prompt size.

    The rule: on any source it is that source's own newest request. On a main transcript
    the own chain is the lines that are not sidechain; on a subagent's file (`agent_id`
    set), where every line is sidechain, it is every line. On a Copilot source it is the
    lines of the agent the source names, a helper's never the session's. A synthetic request (Claude
    Code's `<synthetic>`) is passed over unless `synthetic` is true. OpenCode's is the
    session's newest request whose step has finished, since an open step has no tokens
    yet. The read is backward only, and stops at the first request it takes. A Claude
    line newer than that request that can hold no request (a long tool result, say) is
    passed over without being decoded; the answer is the one a read decoding every line
    gives.
    """
    src, bound = unpack(source)
    if src.harness == OPENCODE:
        oc = _opencode()
        session_id = _require_session(src)
        with oc.Snapshot(src.path) as snap:
            row = snap.session(session_id)
            found = snap.last_request(session_id)
        return LastRequest(found, None if found is not None else oc.BACK_ENDED,
                           _Once(value=opencode_header(src, row)))
    back = _file_back(src, end=bound, wanted=frozenset({"request"}), block=block,
                      limit=limit, read_head=False, keep_raw=False)
    own_chain_only = src.agent_id is None
    with back:
        for record in back:
            if own_chain_only and record.sidechain is True:
                continue
            if record.synthetic is True and not synthetic:
                continue
            return LastRequest(record, None, back._header)
    return LastRequest(None, back.ended, back._header)


class ContextSize(NamedTuple):
    """A size a source's own chain gives (`last_context`, `first_context`): `tokens`,
    the size its harness wrote, cached tokens included (None when the read found none);
    `time`, the time of the record it stands on; `holds_output`, True where the size holds
    the output of the model call too (Grok Build's); and `ended`, how a read that found
    none ended, as `LastRequest.ended` says (None when it found one)."""

    tokens: int | None
    time: Any
    holds_output: bool
    ended: str | None


def _sized(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _own(src: Source, record: Any, *, synthetic: bool) -> bool:
    """Whether a record is on the source's own chain, as `last_request` takes one."""
    if src.agent_id is None and record.sidechain is True:
        return False
    return not (record.synthetic is True and not synthetic)


def _grok_context(src: Source, records: Iterable[Any], ended: Callable[[], str | None],
                  ) -> ContextSize:
    called = False
    for record in records:
        called = True
        if _sized(record.context_tokens):
            return ContextSize(record.context_tokens, record.time, holds_output=True,
                               ended=None)
    if called:
        raise Unreadable(f"{src.path}: its tool calls carry no size")
    return ContextSize(None, None, holds_output=True, ended=ended())


def _request_context(src: Source, request: Any) -> ContextSize:
    if not _sized(request.input_tokens):
        raise Unreadable(f"{src.path}: its request {request.request_id} gives no input "
                         "count")
    return ContextSize(request.input_tokens, request.time, holds_output=False, ended=None)


def last_context(source: Any, *, limit: int = BACK_LIMIT, block: int = BLOCK
                 ) -> ContextSize:
    """The newest size the source's own chain gives. On Grok Build it is the newest tool
    call's `context_tokens` (`holds_output` true), the size of the model call that made
    it, since Grok writes a request only when a turn ends, as a sum over the turn. On
    every other harness it is the input count of the request `last_request` gives.

    Raises Unreadable when the source can't be read, when a Grok source has tool calls
    and none carries a size, and when the newest request gives no input count. A source
    with neither gives `tokens` None, with how the read ended."""
    src, bound = unpack(source)
    if src.harness != GROK:
        last = last_request(source, limit=limit, block=block)
        if last.request is None:
            return ContextSize(None, None, holds_output=False, ended=last.ended)
        return _request_context(src, last.request)
    back = _file_back(src, end=bound, wanted=frozenset({"tool_call"}), block=block,
                      limit=limit, read_head=False, keep_raw=False)
    with back:
        return _grok_context(src, back, lambda: back.ended)


def first_context(source: Any) -> ContextSize:
    """The first size the source's own chain gives, read forward: on Grok Build the first
    tool call's `context_tokens`, elsewhere the first request's input count, a
    synthetic request passed over. It raises as `last_context` does."""
    src, _bound = unpack(source)
    wanted = ("tool_call",) if src.harness == GROK else ("request",)
    with records(source, kinds=wanted) as read:
        if src.harness == GROK:
            return _grok_context(src, read, lambda: START)
        for record in read:
            if _own(src, record, synthetic=False):
                return _request_context(src, record)
    return ContextSize(None, None, holds_output=False, ended=START)


# --- the forward cursor --------------------------------------------------------------------

def _encode(obj: dict) -> str:
    text = json.dumps(obj, separators=(",", ":"), sort_keys=True)
    return base64.urlsafe_b64encode(text.encode("utf-8")).rstrip(b"=").decode("ascii")


def _decode(cursor: Any) -> dict | None:
    if not isinstance(cursor, str):
        return None
    try:
        data = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
        obj = json.loads(data)
    except (ValueError, binascii.Error):
        return None
    return obj if isinstance(obj, dict) else None


def _read_cursor(cursor: str | None, harness: str) -> tuple[dict | None, bool]:
    """The cursor's object, and whether the read resets. The version is read first: a
    newer one raises, so a caller keeps what it holds; one that is older, missing or not a
    number, or a cursor for another harness, reads as no cursor, with a reset."""
    if cursor is None:
        return None, False
    obj = _decode(cursor)
    if obj is None:
        return None, True
    version = obj.get("v")
    if isinstance(version, int) and not isinstance(version, bool) \
            and version > CURSOR_VERSION:
        raise Unreadable(NEWER_CURSOR)
    if version != CURSOR_VERSION or isinstance(version, bool) \
            or obj.get("harness") != harness:
        return None, True
    return obj, False


def _count(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _optional_str(value: Any) -> bool:
    return value is None or isinstance(value, str)


def _file_cursor(obj: dict, harness: str) -> dict | None:
    """The file cursor's fields, checked, with `state` decoded for Codex; None when one
    is missing or wrong."""
    ok = (all(_count(obj.get(key)) for key in ("dev", "ino", "size", "offset", "line",
                                                  "fp_len"))
          and obj["offset"] <= obj["size"] and obj["fp_len"] <= min(obj["size"],
                                                                      FINGERPRINT_BYTES)
          and isinstance(obj.get("fp"), str) and isinstance(obj.get("complete"), bool))
    if not ok:
        return None
    if harness == CLAUDE:
        if not (_optional_str(obj.get("prompt_id", 0)) and _optional_str(
                obj.get("open_key", 0))):
            return None
        out = dict(obj)
        out["loads"] = claude.SkillLoads.from_json(obj.get("loads"))
        return out
    if harness == MUSE:
        if not _optional_str(obj.get("provider", 0)):
            return None
        return dict(obj)
    if harness == CHAT:
        return dict(obj) if _optional_str(obj.get("turn_id", 0)) else None
    if harness in (GROK, ANTIGRAVITY, PI):
        return dict(obj)
    if harness == COPILOT:
        turns = obj.get("turns")
        if not (isinstance(obj.get("helpers"), bool) and _optional_str(obj.get("agent", 0))
                and isinstance(turns, list)
                and all(isinstance(pair, list) and len(pair) == 2
                        and _optional_str(pair[0]) and isinstance(pair[1], str)
                        for pair in turns)):
            return None
        return {**obj, "turns": {agent: interaction for agent, interaction in turns}}
    try:
        state = codex.State.from_json(obj.get("state"))
    except (ValueError, TypeError):
        return None
    return {**obj, "state": state}


def records_since(source: Any, cursor: str | None = None, *,
                  kinds: Iterable[str] | None = None, max_bytes: int | None = None,
                  keep_raw: bool = False, helpers: bool = False) -> Batch:
    """The records written since `cursor` (from the start with None), and the cursor to
    hand back next time. sessions stores nothing: the cursor is the caller's to keep.

    A cursor that does not parse, lacks a field, has an older version, or was read for
    another harness or another source reads as None, and the batch has `reset` true; one
    with a newer version raises Unreadable ("cursor from a newer sessions"), so the caller
    keeps what it holds. A cursor the reader cannot trust restarts the read; one it cannot
    understand stops it.

    A file: a batch never hands back a line an earlier batch read, and an append never
    reads as a rewrite. A file smaller than the size the cursor saw, another file at the
    path (its `dev` and `ino`; an `ino` that reads 0 on either side is unknown and leaves
    it to the other checks), or other bytes at its start (a hash over up to its first
    4 KiB) is a rewrite: the read starts over with `reset` true. The file is read through
    the core's `files.open_onward`. An unterminated last line is left for a later call.
    `max_bytes` bounds one call, but a call always reads at least one complete line. With
    nothing new, the call is one stat and one 4 KiB read.

    A Grok or Muse prompt comes with the turn a later line names. A file that ends before
    that line gives a `complete` batch without the prompt and the lines after it, and a
    cursor that points at the prompt, so they come from the call that meets the turn.
    `max_bytes` doesn't end a call while a prompt is held: the call reads on until the
    prompt is released or the file ends. So every call either is `complete` or hands back
    a cursor further on, and a caller that reads until `complete` ends.

    A Claude request no later line has ended comes with `final` false; if a later batch
    reads more lines of it, that batch hands it on again, and if a later batch sees it
    end, `closed` names it. A Codex request is one line and always `final`.

    Skill loads come only when `kinds` names `skill_load`. A load whose outcome or folder
    a later line gives comes with `final` false, and again, whole, from the batch that
    reads that line. The cursor carries what a load needs from the lines before it, so
    a read resumed from a cursor gives the loads a whole read gives. A Claude or Codex
    cursor written by a read that did not ask for loads holds none of that, so a read
    asking for them from it starts over, with `reset` true. A Cowork `audit.jsonl` log
    gives no loads, so its cursor is kept.

    A Muse cursor carries the session's provider, so a resumed batch's requests carry
    the provider a whole read gives; a Muse cursor that holds none starts over, with
    `reset` true.

    A Copilot source reads its agent's lines, or with `helpers` every agent's, as
    `records` does; for every other harness `helpers` changes nothing. Its cursor carries
    each agent's newest `interactionId`, so a batch that starts past a prompt gives its
    records the turn a whole read gives, and it names the agent and whether it read
    every agent: a cursor handed to a read of another agent of the file, or with the
    other `helpers`, starts over, with `reset` true.

    OpenCode: the source is the database, and the session when `session_id` is set (None
    reads the whole database). A batch returns, whole, every message new or changed since
    the cursor; `gone` counts message rows that were read earlier and are gone; the batch
    is always complete, and `max_bytes` does not apply.
    """
    src, bound = unpack(source)
    wanted = _wanted(kinds)
    if max_bytes is not None and (not isinstance(max_bytes, int) or max_bytes < 1):
        raise ValueError(f"max_bytes must be a positive number of bytes, not {max_bytes!r}")
    obj, reset = _read_cursor(cursor, src.harness)
    if src.harness == OPENCODE:
        return _opencode_since(src, obj, reset=reset, wanted=wanted, keep_raw=keep_raw)
    fields = _file_cursor(obj, src.harness) if obj is not None else None
    if obj is not None and fields is None:
        reset = True
    if (fields is not None and src.harness == COPILOT
            and (fields["agent"] != src.agent_id or fields["helpers"] != helpers)):
        # The cursor was read for another agent of the same file, or with the other
        # `helpers`: its offset and turns belong to that read.
        fields, reset = None, True
    if (fields is not None and src.harness == CLAUDE and wanted is not None
            and "skill_load" in wanted and fields["loads"] is None
            and not cowork.is_audit_source(src)):
        # The cursor was read without loads, so it holds none of the state a load needs
        # from the lines before it: the read starts over. An audit log gives no loads, so
        # its cursor never holds any and is kept.
        fields, reset = None, True
    if (fields is not None and src.harness == CODEX and wanted is not None
            and "skill_load" in wanted and not fields["state"].loads_tracked):
        # A cursor read without loads holds none of the load state (skill list, fork
        # flags, open calls). Start at the beginning when a caller first adds the kind.
        fields, reset = None, True
    _refuse_compressed(src)
    mark = None if fields is None else files.Mark(
        fields["dev"], fields["ino"], fields["size"], fields["offset"], fields["fp_len"],
        fields["fp"], 0, "")
    try:
        with files.open_onward(src.path, mark, bound=bound) as onward:
            return _file_since(src, onward, fields, reset=reset, cursor=cursor,
                               wanted=wanted, max_bytes=max_bytes, keep_raw=keep_raw,
                               helpers=helpers)
    except OSError as exc:
        if isinstance(exc, Unreadable):
            raise
        raise _cannot(src, exc) from exc


def _file_since(src: Source, onward: files.Onward, fields: dict | None, *, reset: bool,
                cursor: str | None, wanted: frozenset[str] | None, max_bytes: int | None,
                keep_raw: bool, helpers: bool = False) -> Batch:
    """The batch read onward from the cursor's `fields`, through the core's forward
    reader. The reader checks the file is the one the cursor was read from (its `dev` and
    `ino`, where neither reads 0; its size; the hash of its head) and otherwise reads it
    from the start, with `reset` true."""
    st, end = onward.stat, onward.end
    if fields is not None and not onward.same:
        fields, reset = None, True
    if fields is not None and end == fields["size"] and fields["complete"]:
        return Batch(records=(), cursor=cursor, reset=False, complete=True, closed=(),
                     gone=None, header=None)

    if fields is None:
        number = 0
        mapper = _mapper(src, keep_raw=keep_raw, wanted=wanted, helpers=helpers)
    elif src.harness == CHAT:
        number = fields["line"]
        mapper = _mapper(src, keep_raw=keep_raw, wanted=wanted, prompt_id=fields.get("turn_id"))
    elif src.harness == COPILOT:
        number = fields["line"]
        mapper = _mapper(src, keep_raw=keep_raw, wanted=wanted, helpers=helpers,
                         turns=fields["turns"])
    elif src.harness == CLAUDE:
        number = fields["line"]
        mapper = _mapper(src, keep_raw=keep_raw, wanted=wanted, prompt_id=fields.get("prompt_id"),
                         open_key=fields.get("open_key"), loads=fields["loads"])
    elif src.harness == CODEX:
        number = fields["line"]
        mapper = _mapper(src, keep_raw=keep_raw, wanted=wanted, state=fields["state"])
    elif src.harness == MUSE:
        number = fields["line"]
        mapper = _mapper(src, keep_raw=keep_raw, wanted=wanted,
                         provider=fields.get("provider"))
    else:
        number = fields["line"]
        mapper = _mapper(src, keep_raw=keep_raw, wanted=wanted)

    out: list[Record] = []
    # The loop is the whole cost of a long read, so the per-line steps are bound once.
    # The reader yields complete lines only, leaving one still being written for later.
    feed = mapper.feed
    skip = _skipper(src, mapper, wanted)
    holds = src.harness in (GROK, MUSE)
    lines = onward.lines(max_bytes=max_bytes)
    while True:
        for start, data in lines:
            number += 1
            if skip is not None and skip(data):
                continue
            got = feed(data, line=number, offset=start)
            if got:
                out.extend(got if wanted is None else [r for r in got if r.kind in wanted])
        if onward.complete or not (holds and mapper.held):
            break
        # The bound was met with a prompt held: go on a line at a time until it is released.
        lines = onward.lines(max_bytes=1)
    offset, complete = onward.position, onward.complete
    if holds and mapper.held:
        offset = mapper.held_offset
        number = mapper.held_line - 1
    else:
        out.extend(_filtered(mapper.finish(), wanted))

    yielded = {r.request_id for r in out if r.kind == "request"}
    closed = tuple(key for key in mapper.closed if key not in yielded)
    mark = onward.mark(position=offset)
    new: dict[str, Any] = {
        "v": CURSOR_VERSION, "harness": src.harness, "dev": mark.dev, "ino": mark.ino,
        "size": mark.end, "offset": mark.position, "line": number, "complete": complete,
        "fp_len": mark.head_bytes, "fp": mark.head,
    }
    prompt_ids: tuple[str, ...] = ()
    if src.harness == CLAUDE:
        new["prompt_id"] = mapper.prompt_id
        new["open_key"] = mapper.open_key
        if mapper.loads is not None:
            new["loads"] = mapper.loads.to_json()
        prompt_ids = tuple(mapper.started)
    elif src.harness == CHAT:
        new["turn_id"] = mapper.turn_id
    elif src.harness == CODEX:
        new["state"] = mapper.state.to_json()
    elif src.harness == MUSE:
        new["provider"] = mapper.provider if isinstance(mapper.provider, str) else None
    elif src.harness == COPILOT:
        new["agent"] = src.agent_id
        new["helpers"] = helpers
        new["turns"] = [[agent, interaction] for agent, interaction in mapper.turns.items()]
    return Batch(records=tuple(out), cursor=_encode(new), reset=reset, complete=complete,
                 closed=closed, gone=None,
                 header=_Once(_lazy_header(src, st.st_dev, st.st_ino, end)),
                 prompt_ids=prompt_ids)


def _opencode_since(src: Source, obj: dict | None, *, reset: bool,
                    wanted: frozenset[str] | None, keep_raw: bool) -> Batch:
    oc = _opencode()
    old = None
    if obj is not None:
        old = oc.Cursor.from_dict(obj.get("db"))
        if old is None:
            reset = True
    since = oc.since(src.path, old, session_id=src.session_id, kinds=wanted,
                     keep_raw=keep_raw)
    header = _Once(value=opencode_header(src, since.session)) if since.read else None
    cursor = _encode({"v": CURSOR_VERSION, "harness": OPENCODE,
                      "db": since.cursor.to_dict()})
    return Batch(records=since.records, cursor=cursor, reset=reset or since.reset,
                 complete=True, closed=(), gone=since.gone, header=header)


# --- the window ----------------------------------------------------------------------------

def _same_turn(a: Any, b: Any) -> bool:
    return a is b or (known(a) and known(b) and a == b)


#: The `raw_kind` of an Antigravity user message, its content read or not.
_USER_INPUT = "USER_INPUT"


def opens_turn(record: Record) -> bool | None:
    """Whether a turn begins at `record`, in a session whose records' `turn_id` does not
    mark its turns; None in one whose does, where a turn is a run of one `turn_id`.

    An Antigravity record's `turn_id` is its step number, so a turn of an Antigravity
    session runs from a user message (a `USER_INPUT` record, the `unmapped` one whose
    content can't be read among them) to just before the next: True for that record,
    False for every other, a malformed one or one whose step is unknown included. The
    records before the first user message are a turn of their own. Chat also counts by
    user message, so a backward read cut before a turn's first line still counts it.
    `window` and the turns of `moxi_sessions.view` both count by this."""
    if record.harness == CHAT:
        return record.kind == "message" and record.raw_kind == "message" and record.role == "user"
    if record.harness != ANTIGRAVITY:
        return None
    return record.raw_kind == _USER_INPUT


class _Turns:
    """Records newest first, counted into turns: a turn is a run of one `turn_id`.
    Records whose turn is unknown (a file's opening lines) join the run they fall in and
    count as no turn. In a chat or Antigravity session a turn runs from a user message to just
    before the next (`opens_turn`): read backward, the user message is the last record of
    its turn, and the record before it opens another. Every record there counts in the
    turn it falls in, and the records before the first user message are a turn too."""

    def __init__(self, turns: int):
        self.turns = turns
        self.counted: list[Any] = []
        self.starts: list[int] = []        # where each counted turn's records begin
        self.records: list[Record] = []
        self.current: Any = None
        self.closed = True                 # a turn counted by user message has ended
        self.full = False

    def take(self, record: Record) -> bool:
        """Add the record; False (and nothing added) when it opens a turn past the
        window's."""
        opens = opens_turn(record)
        if opens is not None:
            return self._take_by_message(record, opens=opens)
        turn = record.turn_id
        if self.current is None or not _same_turn(turn, self.current):
            if known(turn) and not any(_same_turn(turn, t) for t in self.counted):
                if len(self.counted) == self.turns:
                    self.full = True
                    return False
                self.counted.append(turn)
                self.starts.append(len(self.records))
            self.current = turn
        self.records.append(record)
        return True

    def _take_by_message(self, record: Record, *, opens: bool) -> bool:
        if self.closed:
            if len(self.counted) == self.turns:
                self.full = True
                return False
            self.counted.append(len(self.counted))
            self.starts.append(len(self.records))
            self.closed = False
        self.records.append(record)
        self.closed = opens
        return True

    def drop_cut_turn(self) -> None:
        """Leave out the oldest turn, which a limit may have cut, when it is not the only
        one."""
        if len(self.counted) > 1:
            del self.records[self.starts[-1]:]
            self.counted.pop()
            self.starts.pop()


def window(source: Any, *, turns: int = 5, before: Any = None,
           limit: int = WINDOW_LIMIT) -> Window:
    """The last `turns` turns of a session as records, oldest first, read backward.

    A turn starts at a Claude user line with a new `promptId`, a Codex turn start, an
    OpenCode or chat user message, or an Antigravity user message (`opens_turn`), and runs to the
    next; an Antigravity session's records before its first user message are a turn of
    their own. `before` (a `Window.before`) reads the
    turns before an earlier window's instead of the last ones. `limit` bounds the bytes a
    file's backward read takes. Raises Unreadable when the source cannot be read, and
    ValueError for a `before` that is not one of this source's positions.
    """
    if not isinstance(turns, int) or isinstance(turns, bool) or turns < 1:
        raise ValueError(f"turns must be 1 or more, not {turns!r}")
    src, bound = unpack(source)
    if src.harness == OPENCODE:
        return _opencode_window(src, turns, before)
    end = bound
    if before is not None:
        if not _count(before):
            raise ValueError(f"before must be a byte offset in a file, not {before!r}")
        end = before if end is None else min(end, before)
    back = _file_back(src, end=end, wanted=None, block=BLOCK, limit=limit, read_head=False,
                      keep_raw=False)
    taken = _Turns(turns)
    with back:
        for record in back:
            if not taken.take(record):
                break
    ended = back.ended
    if not taken.full and ended == LIMIT:
        taken.drop_cut_turn()
    has_earlier = taken.full or ended == LIMIT
    records_ = taken.records
    earliest = min((r.at["offset"] for r in records_), default=None)
    return Window(tuple(reversed(records_)), has_earlier=has_earlier,
                  before=earliest if has_earlier else None, ended=ended, header=back._header)


def typed_title(records: Iterable[Record]) -> str | None:
    """The newest name typed for a session among `records` (oldest first): the title of
    the last `title` marker whose `source` is `custom` and whose title is a string with
    something in it; None when no marker is. A title the harness made up (`ai`) is not
    one."""
    found = None
    for record in records:
        if (isinstance(record, Marker) and record.marker == "title"
                and record.fields.get("source") == "custom"):
            title = record.fields.get("title")
            if isinstance(title, str) and title:
                found = title
    return found


#: The bytes a Claude line must hold to give a typed `title` marker.
_TYPED_TITLE = b'"custom-title"'

#: What `_scan_title` gives when the lines it read cannot settle the answer.
_UNSETTLED = object()


def last_turn_title(source: Any, *, limit: int = WINDOW_LIMIT) -> str | None:
    """The newest name typed for a session in its last turn: `typed_title` of the records
    `window(source, turns=1, limit=limit)` gives, the same answer from less work.

    A Claude transcript is read backward over the window's own lines, but a line is
    decoded only when it can give a typed `title` marker (a `custom-title` line), when
    the `promptId` it writes settles the window's turn or its edge, or where that edge
    falls (`_scan_title`). So the long tool results and replies of a last turn are passed
    over, and a name written after the last turn's newest `promptId` ends the read where
    it stands. Where the lines read cannot settle the answer, the window gives it, as it
    does for every Codex and OpenCode session. Raises Unreadable when the source cannot
    be read.
    """
    src, bound = unpack(source)
    if src.harness != CLAUDE:
        return typed_title(window(source, turns=1, limit=limit).records)
    if cowork.is_audit_source(src):
        try:
            with open(src.path, "rb"):
                pass
        except OSError as exc:
            raise _cannot(src, exc) from exc
        return None
    try:
        reader = read_back(src.path, block=BLOCK, limit=limit, end=bound, offsets=True)
    except OSError as exc:
        raise _cannot(src, exc) from exc
    try:
        found = _scan_title(src, reader)
    except OSError as exc:
        raise _cannot(src, exc) from exc
    finally:
        reader.close()
    if found is _UNSETTLED:
        return typed_title(window(source, turns=1, limit=limit).records)
    return found


def _gives_record(raw: bytes) -> bool:
    """Whether a line surely gives a record, read from its head alone: one whose `type`
    is neither `user` nor `assistant` gives a marker, an `other` or a `malformed` record,
    whatever else it holds. False means the line must be decoded to tell."""
    kind = claude.line_head(raw)[0]
    return kind is None or (isinstance(kind, bytes) and kind not in (b"user", b"assistant"))


def _head_prompt(raw: bytes) -> tuple[str | None, bool]:
    """The `promptId` a Claude line writes for itself (`_own_prompt`), and whether the
    line was decoded to say so.

    A line that holds `"promptId"` once, in its head (`claude.line_head`), is read from
    the head: a string there with something in it is the line's own unless the line does
    not decode, which only decoding it tells, so the answer is not sure. An empty value
    or one that is not a string there is none, sure either way. Any other line holding
    `"promptId"` is decoded."""
    first = raw.find(b'"promptId"')
    if first < 0:
        return None, True
    if raw.find(b'"promptId"', first + 10) < 0:
        prompt = claude.line_head(raw)[1]
        if prompt is None:
            return None, True
        if isinstance(prompt, bytes):
            try:
                return prompt.decode("utf-8"), False
            except UnicodeDecodeError:
                pass
    return _own_prompt(raw), True


def _first_record(run: list[tuple[bytes, bool, int]],
                  mapped: Callable[..., tuple[Any, list[Record], Any]], prompt: str,
                  *, seen_none: bool) -> Any:
    """Whether a run of `prompt` gives a record, its lines newest first: True, False, or
    `_UNSETTLED`. A line that gives only a request gives one when no newer run gave that
    request; `seen_none` says no newer run gave any, else it is unsettled."""
    for raw, unterminated, offset in run:
        if _gives_record(raw):
            return True
        request, records, _ = mapped(raw, offset, prompt, unterminated=unterminated)
        if records:
            return True
        if request is not None:
            return True if seen_none else _UNSETTLED
    return False


def _scan_title(src: Source, lines: Iterable[tuple[bytes, bool, int]]) -> Any:
    """`last_turn_title` over a Claude transcript's lines, newest first: the name, None,
    or `_UNSETTLED`.

    The window's rule, line by line. Its lines fall into runs, each ended (at its oldest)
    by a line that writes its own `promptId`, which is the turn of every record of the
    run; the lines older than the oldest such line read are of no known turn. The
    window's turn is that of its newest record, which comes from the newest run (unless
    that run gives no record), and it runs back to the first record of another known
    turn. So the runs of the window's turn and the lines of no known turn are in it, and
    the first run of another turn that gives a record ends it. A name is looked for in
    each run of the window, newest line first.

    A line whose `promptId` decides the window's turn or ends the window is decoded. One
    that writes the window's turn is read from its head (`_head_prompt`), and decoded
    only when a name older than it would be the answer: if it does not decode, its run
    belongs to the run before it, and the answer is unsettled."""
    def mapped(raw: bytes, offset: int, prompt: str | None, *, unterminated: bool):
        return claude.line_records(raw, position={"line": None, "offset": offset},
                                   session_id=src.session_id, agent_id=src.agent_id,
                                   prompt_id=prompt, unterminated=unterminated)

    def title(run: list, prompt: str | None) -> str | None:
        for raw, unterminated, offset in run:
            if _TYPED_TITLE in raw:
                name = typed_title(mapped(raw, offset, prompt, unterminated=unterminated)[1])
                if name is not None:
                    return name
        return None

    def checked(name: str) -> Any:
        return name if all(_own_prompt(raw) == turn for raw in unsure) else _UNSETTLED

    turn: str | None = None          # the window's turn, once its newest run is read
    unsure: list[bytes] = []         # lines taken to write `turn` from their heads alone
    run: list[tuple[bytes, bool, int]] = []
    for item in lines:
        raw = item[0]
        run.append(item)
        prompt, sure = _head_prompt(raw)
        if prompt is not None and not sure and prompt != turn:
            prompt, sure = _own_prompt(raw), True
        if prompt is None:
            if turn is None:
                # The newest run: a name in it is in the window, whatever its turn.
                name = title([item], None)
                if name is not None:
                    return name
            continue
        if turn is None:
            name = title([item], prompt)
            if name is not None:
                return name
            gives = _first_record(run, mapped, prompt, seen_none=True)
            if gives is not True:
                return _UNSETTLED
            turn = prompt
        elif prompt == turn:
            if not sure:
                unsure.append(raw)
            name = title(run, prompt)
            if name is not None:
                return checked(name)
        else:
            gives = _first_record(run, mapped, prompt, seen_none=False)
            if gives is True:
                return None
            if gives is _UNSETTLED:
                return _UNSETTLED
        run = []
    if turn is None:
        return None
    name = title(run, None)
    return checked(name) if name is not None else None


def _opencode_window(src: Source, turns: int, before: Any) -> Window:
    oc = _opencode()
    session_id = _require_session(src)
    if before is not None and not isinstance(before, str):
        raise ValueError(f"before must be an OpenCode message id, not {before!r}")
    taken = _Turns(turns)
    oldest = None
    with oc.Snapshot(src.path) as snap:
        row = snap.session(session_id)
        snap.require("message", "part")
        agent_id = snap._agent_id(session_id)
        skipping = before is not None
        for message in snap._messages(session_id, newest_first=True):
            if skipping:
                skipping = message[0] != before
                continue
            recs = oc.message_records(message, snap._parts(message[0]),
                                      agent_id=agent_id)
            if not all(taken.take(record) for record in reversed(recs)):
                break
            oldest = message[0]
        if skipping:
            raise ValueError(f"before names no message of session {session_id}: "
                             f"{before!r}")
    return Window(tuple(reversed(taken.records)), has_earlier=taken.full,
                  before=oldest if taken.full else None, ended=oc.BACK_ENDED,
                  header=_Once(value=opencode_header(src, row)))


__all__ = [
    "CURSOR_VERSION", "FINGERPRINT_BYTES", "BLOCK", "BACK_LIMIT", "WINDOW_LIMIT",
    "Read", "Back", "LastRequest", "Batch", "Window", "ContextSize",
    "records", "records_back", "last_request", "last_context", "first_context", "records_since", "window", "typed_title",
    "last_turn_title",
]
