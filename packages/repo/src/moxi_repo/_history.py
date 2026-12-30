"""The git hooks' history: what a piece refused and what broke, kept in the repository.

`<common git dir>/moxi-repo/hook-history/<YYYY-MM-DD>.jsonl` holds one JSON line per piece
that refused or broke, one file per UTC day. A file is only added to (`keep`) or removed
whole (`trim`), so writers take no lock: each line is one `moxi.files.append_record`.

A record holds `at` (epoch seconds), `event`, `piece` and `ended` (`refused` or `broke`);
on a refusal, when the piece gave them and they were checked, `reason`, `file` and `line`;
on a break that raised, `error`, the exception's class name; on an auto-commit, `committer`,
the spec's name. Nothing of a file's content or of what a piece printed is kept: the
runner builds each record from what the piece handed over for it (`record`).

A day's file takes no more once it holds `FULL_BYTES`; `read_day` then says when it was
full. Files whose UTC day is more than `TRIM_DAYS` days back are deleted whole.

Only the account that owns the common git dir keeps a history there (`other_owner`). This
module imports the standard library only; `keep` imports `moxi.files` when it writes.
"""

from __future__ import annotations

import os
import re
import time
from pathlib import Path

#: The folder under `<common git dir>/moxi-repo/`.
HISTORY_NAME = "hook-history"
#: How many days a reader shows: today and the 29 before it.
DAYS = 30
#: A file whose UTC day is more than this many days back is deleted.
TRIM_DAYS = 31
#: A day's file takes no more records once it holds this many bytes.
FULL_BYTES = 128 * 1024
#: The longest kept line, committer spec name and exception class name, in characters.
LINE_CHARS = 200
SPEC_CHARS = 512
ERROR_CHARS = 80

_DAY_FILE = re.compile(r"(\d{4}-\d{2}-\d{2})\.jsonl")
_IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
#: A committer spec's name, as the committer's own `_NAME` reads it; written out here so
#: the git hook runner imports nothing of the committer.
_SPEC_NAME = re.compile(r"[a-z0-9][a-z0-9_-]*/[A-Za-z0-9][A-Za-z0-9._-]*")
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")


class OtherOwner(Exception):
    """The common git dir belongs to another account, so nothing is kept there."""


def history_dir(common_dir: str | os.PathLike) -> Path:
    return Path(common_dir) / "moxi-repo" / HISTORY_NAME


def day_of(at: float) -> str:
    """The UTC day of the epoch time `at`, as its file is named."""
    return time.strftime("%Y-%m-%d", time.gmtime(at))  # noqa: MX7 -- a file's name


def other_owner(common_dir: str | os.PathLike) -> bool:
    """True when the common git dir belongs to another account than the one this process
    runs as (Linux and macOS; on Windows, never)."""
    if os.name == "nt" or not hasattr(os, "geteuid"):
        return False
    return os.stat(common_dir).st_uid != os.geteuid()


def _utf8_text(text: str | None) -> str | None:
    if text is not None:
        try:
            text.encode("utf-8")
        except UnicodeEncodeError:
            return None
    return text


def clean_line(text: object) -> str | None:
    """A handed-over line as it is kept: its first line, without control characters, cut
    at `LINE_CHARS`. None when empty or outside UTF-8."""
    if not isinstance(text, str):
        return None
    first = (text.splitlines() or [""])[0]
    first = _utf8_text(_CONTROL.sub("", first).strip())
    return first[:LINE_CHARS] if first else None


def error_kept(name: object) -> str | None:
    """An exception's class name when it is a plain ASCII identifier of at most
    `ERROR_CHARS` characters."""
    if (isinstance(name, str) and name.isascii() and len(name) <= ERROR_CHARS
            and _IDENTIFIER.fullmatch(name)):
        return name
    return None


def committer_kept(name: object) -> str | None:
    """The committer's spec name when it has a spec name's shape."""
    if isinstance(name, str) and len(name) <= SPEC_CHARS and _SPEC_NAME.fullmatch(name):
        return name
    return None


def record(*, at: float, event: str, piece: str, ended: str, reason: str | None = None,
           file: str | None = None, line: str | None = None, error: str | None = None,
           committer: str | None = None) -> dict:
    """One record, holding only the fields that are given and pass their checks."""
    out: dict = {"at": round(at, 3), "event": event, "piece": piece, "ended": ended}
    if ended == "refused":
        reason = _utf8_text(reason)
        if reason is not None:
            out["reason"] = reason
        if file is not None:
            out["file"] = file
        kept = clean_line(line)
        if kept is not None:
            out["line"] = kept
    else:
        kept = error_kept(error)
        if kept is not None:
            out["error"] = kept
    spec = committer_kept(committer)
    if spec is not None:
        out["committer"] = spec
    return out


def keep(common_dir: str | os.PathLike, records: list[dict], *,
         now: float | None = None) -> int:
    """Append `records` to today's file; the number kept. A day whose file holds
    `FULL_BYTES` takes none. The run that makes a day's file trims old ones. Raises
    `OtherOwner` before anything is made when the common git dir is another account's,
    or the first write failure after trying the other records."""
    from moxi import files

    if other_owner(common_dir):
        raise OtherOwner(os.fspath(common_dir))
    now = time.time() if now is None else now
    path = history_dir(common_dir) / f"{day_of(now)}.jsonl"
    made = not path.exists()
    kept = 0
    failure = None
    for item in records:
        try:
            if _size(path) >= FULL_BYTES:
                break
            files.append_record(path, item, max_bytes=None)
        except Exception as exc:  # noqa: BLE001 - try the rest of this run's records
            failure = failure or exc
            continue
        kept += 1
    if made and kept:
        trim(common_dir, now=now)
    if failure is not None:
        raise failure
    return kept


def trim(common_dir: str | os.PathLike, *, now: float | None = None) -> list[str]:
    """Delete each day's file whose UTC day is more than `TRIM_DAYS` days back; the days
    deleted. A file that can't be deleted is left for the next time."""
    now = time.time() if now is None else now
    oldest = day_of(now - TRIM_DAYS * 86400)
    gone = []
    for day, path in _day_files(history_dir(common_dir)):
        if day < oldest:
            try:
                path.unlink()
            except OSError:
                continue
            gone.append(day)
    return gone


def days(common_dir: str | os.PathLike) -> list[str]:
    """The UTC days that have a file, oldest first."""
    return [day for day, _ in _day_files(history_dir(common_dir))]


def read_day(common_dir: str | os.PathLike, day: str) -> tuple[list[dict], float | None]:
    """(the records of the UTC day `day`, oldest first, past a torn line; when its file was
    full, the time of the last record kept, else None)."""
    from moxi import files

    path = history_dir(common_dir) / f"{day}.jsonl"
    found = [item for item in files.read_records(path) if _readable(item)]
    full_at = found[-1]["at"] if found and _size(path) >= FULL_BYTES else None
    return found, full_at


def _readable(item: dict) -> bool:
    return (isinstance(item.get("at"), (int, float)) and isinstance(item.get("piece"), str)
            and item.get("ended") in ("refused", "broke"))


def _day_files(day_dir: Path) -> list[tuple[str, Path]]:
    try:
        names = os.listdir(day_dir)
    except OSError:
        return []
    out = []
    for name in names:
        found = _DAY_FILE.fullmatch(name)
        if found:
            out.append((found.group(1), day_dir / name))
    return sorted(out)


def _size(path: Path) -> int:
    try:
        return os.stat(path).st_size
    except FileNotFoundError:
        return 0
