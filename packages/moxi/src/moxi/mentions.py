"""Mentions: the names in a text that a harness would attach because an ``@`` comes before
them, and the same text written so that the harness reads them as plain text.

`attached(text, harness, lookup)` gives each ``(start, end)`` the harness would attach.
`plain(text, harness, lookup)` gives the text with each of them made plain: the name is
tried inside backticks first, then inside quotes where it is already in code, and finally
without the leading ``@``. `lookup` says whether a path is a ``"file"``, a ``"dir"`` or
neither (None); a caller supplies it, so the reading stays testable. `on_disk(cwd)` gives
the lookup of what a harness started in `cwd` finds on disk, with an optional second
lookup for paths the disk doesn't hold yet.

The readings are those of Claude Code, observed on 2.1.332, 2.1.351 and 2.1.353, and of
Grok, observed on 1.0.92, 1.0.96 and 1.0.116, one reader each in :data:`FINDERS`. A
harness not listed there keeps its text unchanged. No setting, nothing kept between calls
and nothing written; standard library only; nothing in the core imports this module at
start.
"""

from __future__ import annotations

import errno
import os
import re
from collections.abc import Callable, Iterator
from pathlib import Path

PathKind = str | None
PathLookup = Callable[[str], PathKind]

# JavaScript's ``\s`` plus U+0085, which Claude Code's window reads as a line break.
_JS_SPACE = "\t\n\x0b\x0c\r \u0085\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff"
# Grok ends a token at Unicode white space, apart from U+FEFF.
_GROK_SPACE = _JS_SPACE.replace("\ufeff", "")
_JS_SPACE_CHARS = frozenset(
    "\t\n\x0b\x0c\r \u0085\u00a0\u1680\u2028\u2029\u202f\u205f\u3000\ufeff"
    + "".join(chr(code) for code in range(0x2000, 0x200B))
)
_GROK_SPACE_CHARS = _JS_SPACE_CHARS - {"\ufeff"}
_CLAUDE_BOUNDARY_CHARS = _JS_SPACE_CHARS | frozenset("。、！？")
_CLAUDE = re.compile(
    rf'(?:(?<=[{_JS_SPACE}。、！？])|\A)@(?:"([^"]+)"|([^{_JS_SPACE}]*[A-Za-z0-9_]))'
)
# Grok starts a path after any character but a letter, digit or underscore.
_GROK = re.compile(rf"(?<!\w)@(?=([^{_GROK_SPACE}]+))")
_FENCE = re.compile(r"[ \t]*(?:[-*+>][ \t]+)*(`{3,}|~{3,})(.*)")

# Errors that mean a path is present on disk but cannot be inspected.
_UNREADABLE_ERRNOS = frozenset({errno.EACCES, errno.EPERM, errno.EIO})
# Windows error codes for access denied, sharing or lock violation, and unreadable file.
_UNREADABLE_WINERRORS = frozenset({5, 32, 33, 1920})


def _claude(text: str, lookup: PathLookup) -> Iterator[tuple[int, int]]:
    for match in _CLAUDE.finditer(text):
        token = match[1] or match[2]
        end = match.end()
        if lookup(token) or lookup(token.split("#", 1)[0]):
            while not match[1] and text[end:end + 1] in ("/", "\\"):
                end += 1
            yield match.start(), end


def _grok(text: str, lookup: PathLookup) -> Iterator[tuple[int, int]]:
    for match in _GROK.finditer(text):
        token = match[1]
        if lookup(token) == "file" or lookup(re.sub(r":\d+\Z", "", token)) == "file":
            yield match.start(), match.end(1)


FINDERS: dict[str, Callable[[str, PathLookup], Iterator[tuple[int, int]]]] = {
    "claude": _claude,
    "grok": _grok,
}


def attached(text: str, harness: str, lookup: PathLookup) -> list[tuple[int, int]]:
    """Return each ``(start, end)`` that ``harness`` would attach in ``text``."""
    finder = FINDERS.get(harness)
    return list(finder(text, lookup)) if finder is not None else []


def _code_ranges(text: str) -> list[tuple[int, int]]:
    """Return the ranges inside fenced blocks and inline code spans."""
    out: list[tuple[int, int]] = []
    prose: list[list[int]] = []
    position = 0
    fence: str | None = None
    for line in text.splitlines(keepends=True):
        match = _FENCE.match(line)
        if fence:
            out.append((position, position + len(line)))
            if (match and match[1][0] == fence[0] and len(match[1]) >= len(fence)
                    and not match[2].strip()):
                fence = None
        elif match and not (match[1][0] == "`" and "`" in match[2]):
            fence = match[1]
            out.append((position, position + len(line)))
        elif line.strip() and prose and prose[-1][1] == position:
            prose[-1][1] += len(line)
        elif line.strip():
            prose.append([position, position + len(line)])
        position += len(line)
    for start, end in prose:
        runs = [(match.start(), match.end())
                for match in re.finditer("`+", text[start:end])]
        while runs:
            open_start, open_end = runs.pop(0)
            close = next((index for index, run in enumerate(runs)
                          if run[1] - run[0] == open_end - open_start), None)
            if close is not None:
                out.append((start + open_end, start + runs[close][0]))
                runs = runs[close + 1:]
    out.sort()
    return out


def _ways_for(token: str, *, inside: bool, quote: str) -> Iterator[str]:
    """Yield safe spellings for one token, in the order readers preserve best."""
    bare = "@" + token[2:-1] if token.startswith('@"') and token.endswith('"') else token
    if not inside and "`" not in token:
        yield f"`{token}`"
    if quote not in bare:
        yield f"{quote}{bare}{quote}"
    yield token[1:]


def _update_line_quotes(chunk: str, line_quotes: int) -> int:
    newline = chunk.rfind("\n")
    if newline != -1:
        return chunk.count('"', newline + 1)
    return line_quotes + chunk.count('"')


def _local_clean(text: str, start: int, end: int, candidate: str, harness: str,
                 finder: Callable[[str, PathLookup], Iterator[tuple[int, int]]],
                 lookup: PathLookup) -> bool:
    """Whether replacing ``text[start:end]`` with ``candidate`` leaves the span clean."""
    if harness == "grok":
        win_start = start
        while win_start > 0 and text[win_start - 1] not in _GROK_SPACE_CHARS:
            win_start -= 1
        win_end = end
        while win_end < len(text) and text[win_end] not in _GROK_SPACE_CHARS:
            win_end += 1
        prefix = text[win_start:start]
        snippet = prefix + candidate + text[end:win_end]
        cand_end = len(prefix) + len(candidate)
        return not any(item[0] < cand_end for item in finder(snippet, lookup))

    win_start = start
    while win_start > 0 and text[win_start - 1] not in _CLAUDE_BOUNDARY_CHARS:
        win_start -= 1
    if win_start > 0:
        win_start -= 1
    win_end = end
    while win_end < len(text) and text[win_end] not in _JS_SPACE_CHARS:
        win_end += 1
    if '"' in candidate or '"' in text[start:end]:
        next_quote = text.find('"', win_end)
        if next_quote != -1:
            win_end = next_quote + 1
    prefix = text[win_start:start]
    snippet = prefix + candidate + text[end:win_end]
    cand_start = len(prefix)
    cand_end = cand_start + len(candidate)
    return not any(cand_start <= item[0] < cand_end for item in finder(snippet, lookup))


def plain(text: str, harness: str, lookup: PathLookup) -> str:
    """Return ``text`` with every path ``harness`` would attach made plain text."""
    finder = FINDERS.get(harness)
    if finder is None or not text:
        return text
    cache: dict[str, PathKind] = {}

    def cached_lookup(path: str) -> PathKind:
        if path not in cache:
            cache[path] = lookup(path)
        return cache[path]

    seen: set[str] = set()
    while True:
        matches = list(finder(text, cached_lookup))
        if not matches:
            return text
        if text in seen:
            start, end = matches[0]
            text = text[:start] + text[start + 1:end] + text[end:]
            continue
        seen.add(text)

        code_ranges = _code_ranges(text)
        code_index = 0
        parts: list[str] = []
        cursor = 0
        line_quotes = 0

        for start, end in matches:
            if start < cursor:
                continue
            gap = text[cursor:start]
            parts.append(gap)
            line_quotes = _update_line_quotes(gap, line_quotes)
            while code_index < len(code_ranges) and code_ranges[code_index][1] <= start:
                code_index += 1
            inside = (
                code_index < len(code_ranges)
                and code_ranges[code_index][0] <= start < code_ranges[code_index][1]
            )
            quote = "'" if line_quotes % 2 else '"'
            token = text[start:end]
            way: str | None = None
            for candidate in _ways_for(token, inside=inside, quote=quote):
                if _local_clean(text, start, end, candidate, harness, finder, cached_lookup):
                    way = candidate
                    break
            dropped = way is None or way == token[1:]
            if way is None:
                way = token[1:]
            parts.append(way)
            line_quotes = _update_line_quotes(way, line_quotes)
            cursor = end
            if dropped or (
                way.startswith("`")
                and ((start > 0 and text[start - 1] == "`")
                     or text[end:end + 1] == "`")
            ):
                # Re-read from the start after dropping ``@`` or touching another
                # backtick so newly exposed tokens or shifted code spans are checked.
                parts.append(text[cursor:])
                text = "".join(parts)
                break
        else:
            parts.append(text[cursor:])
            text = "".join(parts)


def _is_unreadable_oserror(exc: OSError) -> bool:
    if isinstance(exc, PermissionError):
        return True
    if exc.errno in _UNREADABLE_ERRNOS:
        return True
    return getattr(exc, "winerror", None) in _UNREADABLE_WINERRORS


def on_disk(cwd: str, *, home: str | None = None,
            second: PathLookup | None = None) -> PathLookup:
    """Return a lookup for paths a harness reads from ``cwd``.

    A dangling link and a path that exists but cannot be inspected count as files. A
    name the system says cannot exist (invalid characters or too long) does not.
    ``second``, when given, is asked with the path after a leading ``~`` is replaced by
    the home folder: where the disk has no such name, its answer is the answer, and
    where the disk has a folder, its "file" makes the answer "file".
    """
    launch_home = os.fspath(Path.home()) if home is None else home

    def lookup(path: str) -> PathKind:
        expanded = path
        if (path == "~" or path.startswith("~/")
                or (os.name == "nt" and path.startswith("~\\"))):
            expanded = launch_home + path[1:]
        absolute = os.path.abspath(os.path.join(cwd, expanded))
        try:
            if os.path.isdir(absolute):
                if second is not None and second(expanded) == "file":
                    return "file"
                return "dir"
            os.lstat(absolute)
            return "file"
        except (FileNotFoundError, NotADirectoryError):
            return second(expanded) if second is not None else None
        except OSError as exc:
            return "file" if _is_unreadable_oserror(exc) else None
        except ValueError:
            return None

    return lookup


__all__ = [
    # keep-sorted start
    "FINDERS",
    "PathKind",
    "PathLookup",
    "attached",
    "on_disk",
    "plain",
    # keep-sorted end
]
