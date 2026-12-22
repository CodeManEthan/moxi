"""Text checks and the one archive test directories runs before it touches a path.

The core's `moxi.archives` owns the answer test. This module decides which paths are
archive-related, which directory kinds are held, and when a call may touch a path. It
writes nothing in an archive. Comparison and the absolute rule are the core's, by text
alone.
"""

from __future__ import annotations

import os

import moxi.archives as archives
from moxi.archives import ArchiveAnswer, absolute, archive_below, archive_related

#: The session sits under an archive that did not answer, so no directory kind is read.
BLOCKED = ("the session is under an archive that did not answer, so this directory "
           "kind was not read")
#: The session sits under a held archive. Checking the session directory would touch it.
BLOCKED_HELD = ("the session is under a held archive, so no directory kind was read")

_DEVICES = frozenset(
    {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
     *(f"LPT{i}" for i in range(1, 10))})


def answer_wait_s() -> float:
    """How long a command, doctor or `show` waits for archive directories, in seconds."""
    from . import settings

    return float(settings.read()["archives.answer_wait_s"])


def start_wait_s() -> float:
    """How long the start row waits for archive directories, in seconds.

    A negative setting is read as 0."""
    from . import settings

    return max(0.0, float(settings.read()["archives.start_wait_ms"])) / 1000.0


def spelling(text: str, *, system: str | None = None) -> str:
    """`absolute`, `relative` or `invalid` for `text`, by the core's absolute rule.

    A drive-relative path, a rooted path with no drive and a device path are `invalid`.
    A path with no root and no drive is `relative`. `system` is `linux`, `macos` or
    `windows`; None is the running system."""
    if absolute(text, system=system):
        return "absolute"
    name = system
    if name is None:
        name = "windows" if os.name == "nt" else "posix"
    if name == "windows":
        folded = text.replace("/", "\\")
        if folded[:1] == "\\" or (len(folded) >= 2 and folded[1] == ":"):
            return "invalid"
    return "relative"


def expanded_argv(kind) -> list[str]:
    """`kind`'s backup command with `{root}` and `{name}` replaced as plain text."""
    root = str(kind.root)
    return [item.replace("{root}", root).replace("{name}", kind.name) for item in kind.backup]


def argv_problem(kind, archives) -> str | None:
    """The sentence when a local absolute backup argument overlaps an archive, or None.

    `~` inside an argument is not expanded. `archives` are the archive directories, as
    text."""
    for item in expanded_argv(kind):
        if not absolute(item):
            continue
        for archive in archives:
            if archive_related(item, os.fspath(archive)):
                return f"the backup command's {item} overlaps the archive {archive}"
    return None


def overlaps(path, archives) -> bool:
    """Whether `path` is at, below or above any directory in `archives`, by text."""
    text = os.fspath(path)
    return any(archive_related(text, os.fspath(archive)) for archive in archives)


def owned(kind, path) -> tuple[str, tuple[str, ...]] | None:
    """`(archive, names below it)` when `path` is at or below one of `kind`'s archives."""
    text = os.fspath(path)
    for archive in kind.archives:
        names = archive_below(text, os.fspath(archive))
        if names is not None:
            return os.fspath(archive), names
    return None


def join_place(root, place: tuple[str, ...]) -> str:
    """`root` joined with `place`, as text."""
    base = os.fspath(root)
    if not place:
        return os.path.normpath(base)
    return os.path.normpath(os.path.join(base, *place))


def item_parts(item: str) -> tuple[str, ...]:
    """`item`'s parts, split on either separator."""
    return tuple(part for part in item.replace("\\", "/").split("/") if part)


def item_problem(item: object, *, system: str | None = None) -> str | None:
    """Why `item` is not a file name relative to a directory kind's directory, or None.

    On Windows, after the extension and trailing spaces or dots are removed, a part may
    not be a reserved device name. `system` `windows` applies that rule on any machine."""
    if not isinstance(item, str) or item == "":
        return "ITEM must be a non-empty relative path"
    if "\0" in item:
        return "ITEM holds a NUL character"
    name = system or ("windows" if os.name == "nt" else "posix")
    if item[:1] in "/\\" or (name == "windows" and len(item) >= 2 and item[1] == ":"):
        return f"ITEM must be a relative path, not {item!r}"
    parts = item.replace("\\", "/").split("/")
    if any(part in ("", ".", "..") for part in parts):
        return f"ITEM must stay below its directory, not {item!r}"
    if name == "windows":
        if any(":" in part for part in parts):
            return f"ITEM must not hold a colon, not {item!r}"
        for part in parts:
            if _device(part):
                return f"ITEM must not use a Windows device name, not {item!r}"
    return None


def _device(part: str) -> bool:
    stem = part.rstrip(" .")
    dot = stem.rfind(".")
    if dot != -1:
        stem = stem[:dot].rstrip(" .")
    return stem.upper() in _DEVICES


def judge(pairs, *, wait_s: float, fresh: bool = False) -> dict[str, ArchiveAnswer]:
    """Each archive's answer, one wait for all of them.

    `pairs` is `(kind name, archive directory)`. An archive that answers empty after this
    state recorded it holding entries is offline. One that answers with entries is
    recorded. Nothing here writes in the archive."""
    from . import state

    wanted = list(dict.fromkeys(os.fspath(path) for _name, path in pairs))
    if not wanted:
        return {}
    # On the module, so a test hold of moxi.archives.archive_answers applies here.
    raw = archives.archive_answers(wanted, wait_s=wait_s, fresh=fresh)
    seen_at: dict[str, list[str]] = {}
    for name, path in pairs:
        seen_at.setdefault(os.fspath(path), []).append(name)
    out: dict[str, ArchiveAnswer] = {}
    for path in wanted:
        answer = raw[path]
        names = seen_at.get(path, [])
        if answer.ok and answer.empty and any(state.was_seen(name, path) for name in names):
            out[path] = archives.ArchiveAnswer(
                path, ok=False, reason="empty after it held entries", empty=True)
            continue
        if answer.ok and not answer.empty:
            for name in names:
                if not state.was_seen(name, path):
                    state.note_seen(name, path)
        out[path] = answer
    return out


__all__ = ["BLOCKED", "BLOCKED_HELD", "answer_wait_s", "argv_problem", "expanded_argv",
           "item_parts", "item_problem", "join_place", "judge", "owned", "overlaps",
           "spelling", "start_wait_s"]
