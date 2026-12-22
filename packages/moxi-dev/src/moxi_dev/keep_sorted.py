"""The keep-sorted check: lists that changes add to stay sorted, one entry per line.

A list whose order carries no meaning, and that changes add to, sits between two comment
lines, `keep-sorted start` and `keep-sorted end` (`#` in Python, `//` in TypeScript).
Inside such a block:

- An entry starts on a line at the block's indentation (that of its first line) that does
  not start with a closing bracket. A more-indented line, or a line at the block's
  indentation that starts with a closing bracket, continues the entry above it.
- A comment line at the block's indentation belongs to the entry after it. A blank line,
  or a line less indented than the block, is refused.
- An entry's key is its lines, comments left out, each with its leading and trailing
  whitespace removed, joined with nothing between them. Keys are in strictly increasing
  order by code point, so no two are the same.
- An entry holds one item: its key has no comma outside brackets and string quotes but
  one at its end. Where any entry's key ends with a comma, every entry's does.

An unclosed block, an end with no start and a start inside a block are refused too.

`scan` reads one package directory: every block in its `.py` and `.ts` files, and every
heading of its `README.md` outside code fences, which may not start with a number.
`unguarded` names each package under the repository's `packages/` that holds a block in
a `.py` or `.ts` file and has no `tests/test_keep_sorted.py` to run the check. `check`
is both, and is what a package's own `tests/test_keep_sorted.py` asserts empty. In a
copy of the files that is in no git repository, `check` raises `unittest.SkipTest`, which
pytest reports as a skip.

Files are those git lists (tracked, and untracked but not ignored), read as UTF-8 with
universal newlines. Each hit names the file by its path from the repository's root,
with `/`, and its line.
"""

from __future__ import annotations

import os
import re
import subprocess
import unittest
from dataclasses import dataclass
from pathlib import Path

from .prose import prose_lines

#: Where each fix points.
FIX = "see CONTRIBUTING.md, Lists that changes add to"
#: The test a package carries to run the check over itself.
TEST = "tests/test_keep_sorted.py"

#: The comment that starts a line comment, by file suffix.
_COMMENT = {".py": "#", ".ts": "//"}
_CLOSERS = (")", "]", "}")
_OPENERS = "([{"
_QUOTES = "'\"`"
_HEADING = re.compile(r"^[ \t]{0,3}#{1,6}[ \t]+\d")


@dataclass(frozen=True)
class Hit:
    """One thing the check refuses: the file (from the repository's root, with `/`), its
    line, what is wrong and how to fix it."""

    path: str
    line: int
    what: str
    fix: str

    def __str__(self) -> str:
        return f"{self.path}:{self.line}: keep-sorted: {self.what}; {self.fix}"


def _git(cwd: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=cwd, capture_output=True, check=True)
    return done.stdout.decode("utf-8", "surrogateescape")


def _files(root: Path) -> list[str]:
    listed = _git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard")
    return sorted({p for p in listed.split("\0") if p})


def _top(package_dir: Path) -> tuple[Path, str]:
    """The repository root holding `package_dir`, and `package_dir`'s path from it ("" at
    the root itself), with `/`."""
    up = _git(package_dir, "rev-parse", "--show-cdup").strip()
    prefix = _git(package_dir, "rev-parse", "--show-prefix").strip()
    return package_dir / up if up else package_dir, prefix


def _in_repository(package_dir: Path) -> bool:
    """Whether `package_dir` or a directory above it holds a `.git`, whatever git makes
    of it."""
    package_dir = package_dir.resolve()
    return any(os.path.lexists(at / ".git") for at in (package_dir, *package_dir.parents))


def _read(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _marker(comment: str) -> re.Pattern[str]:
    return re.compile(rf"^\s*{re.escape(comment)}\s*keep-sorted\s+(start|end)\b")


_MARKERS = {suffix: _marker(comment) for suffix, comment in _COMMENT.items()}


def _code(line: str, comment: str) -> str:
    """`line` with a trailing comment cut off, quotes respected."""
    quote = None
    index = 0
    while index < len(line):
        char = line[index]
        if quote:
            if char == "\\":
                index += 1
            elif char == quote:
                quote = None
        elif char in _QUOTES:
            quote = char
        elif line.startswith(comment, index):
            return line[:index]
        index += 1
    return line


def _items(key: str) -> bool:
    """Whether `key` holds more than one item: a comma outside brackets and quotes before
    its end."""
    quote = None
    depth = 0
    index = 0
    while index < len(key):
        char = key[index]
        if quote:
            if char == "\\":
                index += 1
            elif char == quote:
                quote = None
        elif char in _QUOTES:
            quote = char
        elif char in _OPENERS:
            depth += 1
        elif char in _CLOSERS:
            depth -= 1
        elif char == "," and depth <= 0 and index != len(key) - 1:
            return True
        index += 1
    return False


@dataclass
class _Entry:
    line: int
    parts: list[str]

    @property
    def key(self) -> str:
        return "".join(self.parts)


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip())


def _block(path: str, lines: list[tuple[int, str]], comment: str) -> list[Hit]:
    hits = []
    entries: list[_Entry] = []
    indent = None
    for number, line in lines:
        if not line.strip():
            hits.append(Hit(path, number, "a blank line inside a block",
                            f"remove it, or end the block above it; {FIX}"))
            continue
        if indent is None:
            indent = _indent(line)
        if _indent(line) < indent:
            hits.append(Hit(path, number, "a line less indented than the block's first",
                            f"indent it as the block, or end the block above it; {FIX}"))
            continue
        stripped = line.strip()
        if stripped.startswith(comment):
            # A comment is no part of any key: at the block's indentation it goes with the
            # entry after it, deeper it continues the entry above.
            continue
        if not entries or (_indent(line) == indent and not stripped.startswith(_CLOSERS)):
            entries.append(_Entry(number, []))
        entries[-1].parts.append(_code(line, comment).strip())
    for entry in entries:
        if _items(entry.key):
            hits.append(Hit(path, entry.line, f"{entry.key!r} holds more than one item",
                            f"put each item on a line of its own; {FIX}"))
    for before, after in zip(entries, entries[1:], strict=False):
        if after.key == before.key:
            hits.append(Hit(path, after.line, f"{after.key!r} is there twice",
                            f"remove one; {FIX}"))
        elif after.key < before.key:
            hits.append(Hit(path, after.line, f"{after.key!r} sorts before {before.key!r}",
                            f"move it up to its sorted place; {FIX}"))
    if any(entry.key.endswith(",") for entry in entries):
        for entry in entries:
            if not entry.key.endswith(","):
                hits.append(Hit(path, entry.line, f"{entry.key!r} has no trailing comma "
                                "where the other entries have one",
                                f"end it with a comma; {FIX}"))
    return hits


def blocks(path: str, text: str, suffix: str) -> list[Hit]:
    """What is wrong with the keep-sorted blocks of `text`, a `.py` or `.ts` file (by
    `suffix`) named `path` in each hit."""
    comment = _COMMENT[suffix]
    marker = _MARKERS[suffix]
    hits = []
    start = None
    lines: list[tuple[int, str]] = []
    for number, line in enumerate(text.split("\n"), 1):
        found = marker.match(line)
        if found is None:
            if start is not None:
                lines.append((number, line))
            continue
        if found.group(1) == "start":
            if start is not None:
                hits.append(Hit(path, number, "a block starts inside another",
                                f"end the first block before this line; {FIX}"))
                continue
            start = number
            lines = []
        elif start is None:
            hits.append(Hit(path, number, "a block ends that never started",
                            f"remove this line, or start the block above; {FIX}"))
        else:
            hits += _block(path, lines, comment)
            start = None
    if start is not None:
        hits.append(Hit(path, start, "a block that never ends",
                        f"end it with a keep-sorted end line; {FIX}"))
    return hits


def headings(path: str, text: str) -> list[Hit]:
    """Each heading of Markdown `text`, outside code fences, that starts with a number."""
    return [Hit(path, number, f"the heading {line.strip()!r} is numbered",
                f"take the number out, so a new section changes no other heading; {FIX}")
            for number, line in prose_lines(text) if _HEADING.match(line)]


def scan(package_dir: Path) -> list[Hit]:
    """Every keep-sorted block in the package at `package_dir` that breaks the rules, and
    every numbered heading in its `README.md`."""
    package_dir = Path(package_dir)
    _root, prefix = _top(package_dir)
    hits = []
    for name in _files(package_dir):
        suffix = Path(name).suffix
        if suffix not in _COMMENT and name != "README.md":
            continue
        text = _read(package_dir / name)
        if text is None:
            continue
        if name == "README.md":
            hits += headings(prefix + name, text)
        if suffix in _COMMENT:
            hits += blocks(prefix + name, text, suffix)
    return hits


def unguarded(repo_root: Path) -> list[Hit]:
    """Each package directory under `packages/` of the repository at `repo_root` that
    holds a keep-sorted block in a `.py` or `.ts` file and no `tests/test_keep_sorted.py`;
    the hit names the first such file and line."""
    repo_root = Path(repo_root)
    files = _files(repo_root)
    present = set(files)
    hits = []
    seen = set()
    for name in files:
        parts = name.split("/")
        suffix = Path(name).suffix
        if len(parts) < 3 or parts[0] != "packages" or suffix not in _MARKERS:
            continue
        package = "/".join(parts[:2])
        if package in seen or f"{package}/{TEST}" in present:
            continue
        text = _read(repo_root / name)
        if text is None:
            continue
        marker = _MARKERS[suffix]
        for number, line in enumerate(text.split("\n"), 1):
            if marker.match(line):
                seen.add(package)
                hits.append(Hit(name, number, f"{package} keeps sorted blocks and has no "
                                f"{TEST} to check them",
                                f"add {package}/{TEST}, as other packages have it; {FIX}"))
                break
    return hits


def check(package_dir: Path) -> list[Hit]:
    """`scan` of the package at `package_dir`, and `unguarded` of the repository holding
    it. Raises `unittest.SkipTest` where neither `package_dir` nor any directory above it
    holds a `.git`: with no repository, git lists no files to read. Where one does and git
    fails, git's failure is raised."""
    package_dir = Path(package_dir)
    if not _in_repository(package_dir):
        raise unittest.SkipTest(f"the files are not in a git repository: {package_dir}")
    root, _prefix = _top(package_dir)
    return scan(package_dir) + unguarded(root)


__all__ = ["FIX", "Hit", "TEST", "blocks", "check", "headings", "scan", "unguarded"]
