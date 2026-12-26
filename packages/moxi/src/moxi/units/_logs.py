"""The newest whole lines of a unit's log, for `moxi.units.log_lines`.

Only whole lines leave here, since what reads them may redact them and a secret cut in
two is not seen as one. A file is read at its end, at most `LOG_BYTES_MAX` bytes in all:
the text before the first line end is dropped, unless the read began at the start of a
file nothing came before, and the text after the last line end is dropped, since it may
still be being written. For a log that rolls (`<file>` to `<file>.1`), the two reads are
joined only when the rolled file and current file still form the same pair. The first
line of a rolled file can start mid-line, so it is dropped. A file is opened so that the
writer may roll it meanwhile: on Windows with every share mode (`moxi._win.open_shared`),
since there a file open the ordinary way can't be renamed. A replace over a `<file>.1`
being read still fails there until the read ends, so each file is held for one read only;
the gate's roll waits that long (`moxi.files.replace`).

A journal read (`journal_lines`) gives one line per entry, one more for each line end
inside its message. An entry journald cut at its line limit (`_LINE_BREAK=line-max`) is
one line marked `too_long`. Continuations are tracked per stream, including in the
journal entries before the requested window. A stream with no known line start in
the read is skipped through its next line end.

Colour codes and control characters are taken out after the bytes are decoded as UTF-8,
a bad byte replaced; a tab becomes a space.
"""

from __future__ import annotations

import json
import os
import re
import stat
from pathlib import Path

from ._fence import JOURNAL_MAX
from ._types import LogLine

#: The most lines one read gives.
LOG_LINES_MAX = 400
#: The most bytes read of a unit's log files, all of them together.
LOG_BYTES_MAX = 256 * 1024

_ESCAPES = re.compile(
    r"\x1b\[[0-?]*[ -/]*[@-~]"           # a control sequence: colours, cursor moves
    r"|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)?"  # an operating system command: titles, links
    r"|\x1b[ -/]*[0-~]"                  # any other escape
    r"|\x9b[0-?]*[ -/]*[@-~]")           # a control sequence by its one-byte start
_CONTROLS = re.compile(r"[\x00-\x08\x0a-\x1f\x7f-\x9f]")


class _NotRegular(OSError):
    """A log path that is there but is not a regular file."""


def clean(text: str) -> str:
    """`text` with colour codes and other escapes taken out, a tab as a space, and every
    other control character dropped."""
    return _CONTROLS.sub("", _ESCAPES.sub("", text).replace("\t", " "))


def file_lines(path: Path, older: Path | None,
               count: int) -> tuple[tuple[LogLine, ...], str | None]:
    """The newest `count` whole lines of the log `path`, read on from the end of `older`
    (its rolled half, `<file>.1`, or None for a log that doesn't roll), and the problem,
    if any. A missing `path` with no `older` there is the problem `<path> is not there`."""
    problem = None
    older_before = None
    if older is not None:
        try:
            older_before = _stat_if_present(older)
        except OSError as exc:
            problem = f"{older} could not be read: {exc}"
    try:
        newest = _tail(path, LOG_BYTES_MAX)
    except _NotRegular:
        return (), f"{path} is not a regular file; not read"
    except OSError as exc:
        return (), f"{path} could not be read: {exc}"
    data, at_start = newest[:2] if newest is not None else (b"", True)
    keep_first = at_start and older is None
    if older is not None and at_start and len(data) < LOG_BYTES_MAX and problem is None:
        try:
            rolled = _tail(older, LOG_BYTES_MAX - len(data))
            if newest is None:
                if rolled is not None:
                    data = rolled[0]
                else:
                    problem = f"{path} is not there"
            elif _still_current(path, newest[2]):
                if rolled is None:
                    keep_first = older_before is None and not os.path.lexists(older)
                elif _same_roll(older_before, rolled[2], newest[2]):
                    data = rolled[0] + data
        except _NotRegular:
            problem = f"{older} is not a regular file; not read"
        except OSError as exc:
            problem = f"{older} could not be read: {exc}"
    elif newest is None and problem is None:
        return (), f"{path} is not there"
    end = data.rfind(b"\n")
    start = 0 if keep_first else data.find(b"\n") + 1
    if end < 0 or start > end:
        if len(data) >= LOG_BYTES_MAX:
            problem = (f"{path}: its last line is longer than {LOG_BYTES_MAX // 1024} KiB; "
                       "not read")
        return (), problem
    pieces = data[start:end + 1].decode("utf-8", errors="replace").split("\n")[:-1]
    lines = tuple(LogLine(clean(piece)) for piece in pieces[-count:])
    return lines, problem


def _stat_if_present(path: Path) -> os.stat_result | None:
    try:
        return path.stat()
    except FileNotFoundError:
        return None


def _still_current(path: Path, read: os.stat_result) -> bool:
    """The log still has the file we read, which may have grown since the read."""
    try:
        current = path.stat()
    except OSError:
        return False
    return bool(read.st_ino and os.path.samestat(read, current)
                and current.st_size >= read.st_size)


def _same_roll(before: os.stat_result | None, read: os.stat_result,
               newest: os.stat_result) -> bool:
    """The rolled bytes came from the same file end sampled before reading the current
    log. A roll between reads can put the current file itself at the rolled path."""
    return (before is not None and bool(read.st_ino) and os.path.samestat(before, read)
            and not os.path.samestat(read, newest)
            and (before.st_size, before.st_mtime_ns) == (read.st_size, read.st_mtime_ns))


def _tail(path: Path, most: int) -> tuple[bytes, bool, os.stat_result] | None:
    """The last `most` bytes of the regular file `path`, whether they begin at its
    start, and the descriptor's stat. None when nothing is at `path`. Raises
    `_NotRegular` for anything else at `path` and `OSError` for a failed read."""
    try:
        # Looked at first as well, since Windows doesn't open a directory as a file.
        if not stat.S_ISREG(os.stat(path).st_mode):
            raise _NotRegular(f"{path} is not a regular file")
        if os.name == "nt":
            from .._win import open_shared

            fd = open_shared(path)
        else:
            # Not blocking, so a pipe at `path` doesn't hold the open; it is then refused.
            fd = os.open(path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0))
    except FileNotFoundError:
        return None
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise _NotRegular(f"{path} is not a regular file")
        begin = max(0, info.st_size - most)
        os.lseek(fd, begin, os.SEEK_SET)
        parts, left = [], info.st_size - begin
        while left > 0:
            part = os.read(fd, min(left, 65536))
            if not part:
                raise OSError("the file shrank during the read")
            parts.append(part)
            left -= len(part)
        return b"".join(parts), begin == 0, info
    finally:
        os.close(fd)


def journal_lines(text: str, count: int) -> tuple[LogLine, ...]:
    """The newest `count` lines from the last `count` journal entries, oldest first.
    Earlier entries establish stream boundaries. A full read can begin mid-stream."""
    entries = []
    for raw in text.split("\n"):
        raw = raw.strip()
        if not raw.startswith("{"):
            continue
        try:
            entry = json.loads(raw)
        except ValueError:
            continue
        if isinstance(entry, dict):
            entries.append(entry)
    out: list[LogLine] = []
    cuts: dict[str, bool] = {}
    starts_mid_stream = len(entries) >= JOURNAL_MAX
    window = len(entries) - count
    for place, entry in enumerate(entries):
        stream = entry.get("_STREAM_ID")
        line_break = entry.get("_LINE_BREAK")
        if isinstance(stream, str) and stream:
            goes_on = cuts.get(stream, starts_mid_stream)
            cuts[stream] = line_break not in (None, "nul", "eof")
        elif entry.get("_TRANSPORT") == "stdout" or line_break is not None:
            continue  # A stream fragment without an ID has no known beginning.
        else:
            goes_on = False
        if goes_on or place < window or "MESSAGE" not in entry:
            continue
        if line_break not in (None, "nul", "eof", "line-max"):
            continue  # A PID change splits the line without ending it.
        at = _realtime(entry.get("__REALTIME_TIMESTAMP"))
        message = _message(entry["MESSAGE"])
        if line_break == "line-max" or message is None:
            out.append(LogLine("", at, too_long=True))
            continue
        pieces = message.split("\n")
        if len(pieces) > 1 and pieces[-1] == "":
            pieces.pop()
        out += [LogLine(clean(piece), at) for piece in pieces]
    return tuple(out[-count:])


def _message(value) -> str | None:
    """A journal field's value as text: a string as it is, an array of byte numbers
    decoded as UTF-8 (a bad byte replaced), several values one per line; None for the
    `null` journalctl gives a value too long to print."""
    if isinstance(value, str):
        return value
    if isinstance(value, list) and value and all(
            isinstance(b, int) and not isinstance(b, bool) and 0 <= b <= 255 for b in value):
        return bytes(value).decode("utf-8", errors="replace")
    if isinstance(value, list):
        texts = [_message(v) for v in value]
        return None if any(t is None for t in texts) else "\n".join(texts)
    return None


def _realtime(value) -> float | None:
    """`__REALTIME_TIMESTAMP`, microseconds since the epoch as text, in seconds."""
    if isinstance(value, str) and value.isascii() and value.isdigit():
        return int(value) / 1_000_000
    return None
