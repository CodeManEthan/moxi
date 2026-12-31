"""Formats: the kinds of export file an upload reads, and which format reads each member.

A format is an object with:

* `name`: lower-case letters and digits in words joined by `-`, at most 40 characters,
  unique among the formats;
* `doc`: one line, shown by `moxi sessions upload --formats`;
* `pick(members) -> Pick`, optional: given each member's `(name, size)` and no bytes,
  the members this format reads and the members it skips;
* `claims(member) -> bool`: whether it reads this `Member`, judged from its name, its
  size and its first 64 KiB (`Member.head`) alone;
* `read(member) -> Iterator[MemberSession]`: the sessions in the member, read through
  `member.open()`. Each is a `ChatSession`, `FileSession` or `OpenCodeSession`.

A format writes nothing: `moxi_sessions.uploads` checks, compares, writes and records
what it hands back. The built-in formats (`moxi_sessions.builtin_formats`) come first, in
their own order, then each installed entry point of the group `moxi.sessions.formats`
by its name.

**Which format reads a member** (`route`). Every format's `pick` sees the member list
first. A pick to read wins over a pick to skip, whatever the formats' order: a member
some format picks to read goes to the first such format alone; a member is skipped only
when some format picks it to skip and none picks it to read, and is then never opened.
Every other member is offered to each format's `claims` in order, and the first that
claims it reads it. A member none claims is refused.
"""

from __future__ import annotations

import io
import re
import zipfile
import zlib
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, BinaryIO

from moxi import modules

#: The entry-point group formats are installed under.
GROUP = "moxi.sessions.formats"
#: The entry-point group called with a harness and the session ids an upload, or a pull of
#: cloud sessions, wrote.
STORED_GROUP = "moxi.sessions.stored"
#: How much of a member `claims` sees.
HEAD_BYTES = 65536
#: A format's name, and a chat app's: lower-case words joined by `-`, at most 40 chars.
NAME_RE = re.compile(r"^(?=.{1,40}$)[a-z0-9]+(?:-[a-z0-9]+)*$")

#: The file roles a `FileSession` names for a Claude Code session's files; a Codex
#: file's role is its rollout's name.
MAIN = "main"
SUBAGENT = "subagent"
WORKFLOW = "workflow"


class PastBudget(Exception):
    """An upload read past `uploads.max_read_mib`."""


class Budget:
    """The bytes one upload may still read, counted as it reads."""

    def __init__(self, limit_bytes: int):
        self.limit_bytes = limit_bytes
        self.used = 0

    def take(self, count: int) -> None:
        self.used += count
        if self.used > self.limit_bytes:
            raise PastBudget("past uploads.max_read_mib")

    @property
    def spent(self) -> bool:
        return self.used >= self.limit_bytes


class _Counted(io.RawIOBase):
    """A member's bytes, handing `reached` how far into the member each read got."""

    def __init__(self, raw: BinaryIO, reached: Callable[[int], None]):
        self._raw = raw
        self._reached = reached
        self._at = 0

    def readable(self) -> bool:
        return True

    def readinto(self, buffer) -> int:
        data = self._raw.read(len(buffer))
        if data:
            self._at += len(data)
            self._reached(self._at)
        buffer[:len(data)] = data
        return len(data)

    def close(self) -> None:
        try:
            self._raw.close()
        finally:
            super().close()


class Member:
    """One member of an upload: a file given, a file under a folder given, a zip's file
    member, or a file a page sent.

    * `name`: its name in the upload: a file's name, its path under the folder given
      (`/` between parts), a zip member's path, or the name a page sent. Never a path
      sessions writes to.
    * `size`: its size in bytes, as listed.
    * `position`: its place in the upload's set, from 1.
    * `head`: its first 64 KiB, read once when first asked for.
    * `open()`: a stream of its bytes, counted against the upload's read limit. Each byte
      counts once, however often it is read: a stream counts only the bytes past the
      furthest any stream of this member has read.
    """

    def __init__(self, name: str, size: int, opener: Callable[[], BinaryIO], *,
                 position: int = 0, budget: Budget | None = None, archive: object = None):
        self.name = name
        self.size = size
        self.position = position
        self.archive = archive
        self._opener = opener
        self._budget = budget
        self._head: bytes | None = None
        self._counted = 0

    def open(self) -> BinaryIO:
        return io.BufferedReader(_Counted(self._opener(), self._reached))

    def _reached(self, end: int) -> None:
        """Counts the bytes before `end` that no stream of this member has counted."""
        if self._budget is not None and end > self._counted:
            more, self._counted = end - self._counted, end
            self._budget.take(more)

    @property
    def head(self) -> bytes:
        if self._head is None:
            with self.open() as fh:
                self._head = fh.read(HEAD_BYTES)
        return self._head

    @property
    def base_name(self) -> str:
        """The last part of its name."""
        return self.name.rsplit("/", 1)[-1]

    def __repr__(self) -> str:
        return f"Member(position={self.position}, size={self.size})"


@dataclass(frozen=True)
class Pick:
    """What a format's `pick` chose: member names to `read` and to `skip`."""

    read: frozenset[str] = frozenset()
    skip: frozenset[str] = frozenset()


@dataclass(frozen=True)
class FileSession:
    """A Claude Code or Codex session's files, stored verbatim.

    `files` holds `(file_role, source)` pairs. A role is `main`, `subagent <agent id>` or
    `workflow <workflow id> <agent id>` for Claude Code, and a rollout's name
    (`rollout-<time>-<thread>.jsonl`) for Codex. A source is `bytes` or anything with
    `open()` giving a binary stream (a `Member`). `updated` is the session's own time
    when the format knows it (epoch seconds); sessions takes the newest time the files'
    lines carry first."""

    harness: str
    id: str
    files: tuple[tuple[str, Any], ...]
    updated: float | None = None


@dataclass(frozen=True)
class OpenCodeSession:
    """One `opencode export` object: `info` and `messages`, each `{info, parts}`."""

    export: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ChatSession:
    """One chat and its message objects in Moxi's chat line format."""

    app: str
    id: str
    title: str | None
    created_at: str
    updated_at: str
    messages: Iterable[Mapping[str, Any]]
    dropped_messages: int = 0


#: What a format's `read` yields.
MemberSession = ChatSession | FileSession | OpenCodeSession


def first_line(exc: BaseException) -> str:
    """An exception's message, its first line, or its type's name when it has none or its
    message can't be made."""
    try:
        text = str(exc).strip()
    except Exception:  # noqa: BLE001 - an exception's own __str__ may raise anything
        text = ""
    return text.splitlines()[0] if text else type(exc).__name__


def entry_failure(exc: BaseException) -> str:
    """Why loading or calling an entry point failed (`first_line`): for an
    `ExtensionError`, the error its target's import raised."""
    if isinstance(exc, modules.ExtensionError) and exc.__cause__ is not None:
        exc = exc.__cause__
    return first_line(exc)


#: What reading a member's bytes can raise: the OS's errors, and a zip member's damaged
#: bytes (a bad CRC, a broken deflate stream, a member cut short).
READ_ERRORS = (OSError, EOFError, zipfile.BadZipFile, zlib.error)


def unread(exc: BaseException, what: str = "can't be read") -> str:
    """Why a member can't be read, in words that name no file or path: `what`, then the
    OS's reason for an OS error or that its bytes are damaged for the others of
    `READ_ERRORS`. Any other exception (an encrypted zip member, a packing zipfile
    lacks) gives `what` alone, as does an OS error whose reason can't be read."""
    if isinstance(exc, OSError):
        try:
            return f"{what}: {exc.strerror}" if exc.strerror else what
        except Exception:  # noqa: BLE001 - an installed format's OSError may raise anything
            return what
    if isinstance(exc, READ_ERRORS):
        return f"{what}: its bytes are damaged"
    return what


# --- the formats installed ------------------------------------------------------------------

@dataclass(frozen=True)
class Installed:
    """The formats, in the order they are asked, and each entry point that won't load as
    `(name, why)`."""

    formats: tuple[Any, ...]
    broken: tuple[tuple[str, str], ...] = ()


def _why_bad(obj: Any) -> str | None:
    name = getattr(obj, "name", None)
    if not isinstance(name, str) or not NAME_RE.match(name):
        return "its name isn't lower-case words joined by '-', at most 40 characters"
    if not isinstance(getattr(obj, "doc", None), str):
        return "it has no doc line"
    for method in ("claims", "read"):
        if not callable(getattr(obj, method, None)):
            return f"it has no {method}()"
    pick = getattr(obj, "pick", None)
    if pick is not None and not callable(pick):
        return "its pick isn't callable"
    return None


def installed(entries: Sequence[Any] | None = None) -> Installed:
    """The built-in formats, then each entry point of `moxi.sessions.formats` by name.
    An entry point that won't load, isn't a format, or takes a name already taken is
    left out and named in `broken`. `entries` stands in for the group's entry points."""
    from .builtin_formats import BUILT_IN

    out = list(BUILT_IN)
    names = {fmt.name for fmt in out}
    broken: list[tuple[str, str]] = []
    if entries is None:
        entries = modules.extensions(GROUP)
    for ep in sorted(entries, key=lambda e: e.name):
        try:
            obj = ep.load()
        except Exception as exc:  # noqa: BLE001 - a format that won't load is named
            broken.append((ep.name, f"won't load: {entry_failure(exc)}"))
            continue
        why = _why_bad(obj)
        if why is None and obj.name in names:
            why = f"its name {obj.name} is taken"
        if why is not None:
            broken.append((ep.name, why))
            continue
        names.add(obj.name)
        out.append(obj)
    return Installed(tuple(out), tuple(broken))


def formats() -> tuple[Any, ...]:
    """Every format an upload asks, in order: the built-ins, then the installed ones."""
    return installed().formats


# --- routing ---------------------------------------------------------------------------------

READ = "read"
SKIP = "skip"
REFUSE = "refuse"


@dataclass(frozen=True)
class Route:
    """What becomes of one member: `read` by `fmt`, `skip`ped (by `fmt`'s pick), or
    `refuse`d with `why`."""

    action: str
    fmt: Any = None
    why: str | None = None


def not_readable(fmts: Sequence[Any]) -> str:
    return "not a file Moxi can read (formats: " + ", ".join(f.name for f in fmts) + ")"


def picked(listed: Sequence[tuple[str, int]],
           fmts: Sequence[Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """What every format's `pick` chose from `listed` (`(name, size)` pairs), in `fmts`
    order: the names picked to read and those picked to skip, each with the first format
    that picked it. A pick that raises, or isn't one, picks nothing."""
    listed = tuple(listed)
    names = {name for name, _size in listed}
    to_read: dict[str, Any] = {}
    to_skip: dict[str, Any] = {}
    for fmt in fmts:
        pick = getattr(fmt, "pick", None)
        if pick is None:
            continue
        try:
            chosen = pick(listed)
            reads = [name for name in getattr(chosen, "read", ()) or () if name in names]
            skips = [name for name in getattr(chosen, "skip", ()) or () if name in names]
        except Exception:  # noqa: BLE001 - a pick that raises, or isn't one, picks nothing
            continue
        for name in reads:
            to_read.setdefault(name, fmt)
        for name in skips:
            to_skip.setdefault(name, fmt)
    return to_read, to_skip


def route(members: Sequence[Member], fmts: Sequence[Any], *,
          on_error: Callable[[Member, str], None] | None = None) -> dict[int, Route]:
    """Each member's route by its position: picks first (`picked`), then claims, in `fmts`
    order. A format whose `pick` or `claims` raises, or whose pick isn't one, is passed
    over for that call. A member whose head can't be read, whatever it raises, is refused
    with why."""
    from .claude_ai_export import CLAUDE_AI_EXPORT

    listed = [(m.name, m.size) for m in members]
    archives: dict[object, list[Member]] = {}
    if CLAUDE_AI_EXPORT in fmts:
        for member in members:
            if member.archive is not None:
                archives.setdefault(member.archive, []).append(member)
    to_read: dict[int, Any] = {}
    to_skip: dict[int, Any] = {}
    for fmt in fmts:
        if fmt is CLAUDE_AI_EXPORT:
            for archive in archives.values():
                reads, skips = picked([(m.name, m.size) for m in archive], (fmt,))
                for member in archive:
                    if member.name in reads:
                        to_read.setdefault(member.position, fmt)
                    if member.name in skips:
                        to_skip.setdefault(member.position, fmt)
        else:
            reads, skips = picked(listed, (fmt,))
            for member in members:
                if member.name in reads:
                    to_read.setdefault(member.position, fmt)
                if member.name in skips:
                    to_skip.setdefault(member.position, fmt)
    out: dict[int, Route] = {}
    for member in members:
        if member.position in to_read:
            out[member.position] = Route(READ, to_read[member.position])
            continue
        if member.position in to_skip:
            out[member.position] = Route(SKIP, to_skip[member.position])
            continue
        try:
            member.head  # noqa: B018 - read once here, so a failure refuses the member
        except PastBudget:
            raise
        except Exception as exc:  # noqa: BLE001 - whatever its head raises refuses it alone
            out[member.position] = Route(REFUSE, why=unread(exc))
            continue
        chosen_fmt = None
        for fmt in fmts:
            try:
                if fmt.claims(member):
                    chosen_fmt = fmt
                    break
            except PastBudget:
                raise
            except Exception as exc:  # noqa: BLE001 - a claim that raises claims nothing
                if on_error is not None:
                    on_error(member, f"{fmt.name}: {first_line(exc)}")
        out[member.position] = (Route(READ, chosen_fmt) if chosen_fmt is not None
                                else Route(REFUSE, why=not_readable(fmts)))
    return out


def iter_lines(data: bytes, *, whole: bool) -> Iterator[bytes]:
    """The complete lines of `data`; the last one too when `whole` (the member's end)."""
    lines = data.split(b"\n")
    last = lines.pop()
    yield from (line for line in lines if line.strip())
    if whole and last.strip():
        yield last


__all__ = ["GROUP", "STORED_GROUP", "HEAD_BYTES", "NAME_RE", "MAIN", "SUBAGENT", "WORKFLOW",
           "PastBudget", "Budget", "Member", "Pick", "ChatSession", "FileSession", "OpenCodeSession",
           "MemberSession", "Installed", "installed", "formats", "Route", "picked", "route",
           "READ", "SKIP", "REFUSE", "not_readable", "first_line", "READ_ERRORS", "unread",
           "iter_lines"]
