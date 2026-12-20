"""Prepare a first turn for a harness that treats ``@`` paths as attachments.

Only a token that the harness would attach is rewritten. The token is tried inside
backticks first, then inside quotes where it is already in code, and finally without
the leading ``@``. A caller supplies the path lookup so the parser stays testable.

The readings were observed on Claude Code 2.1.332, 2.1.351 and 2.1.353, and Grok
1.0.92, 1.0.96 and 1.0.116. Harnesses not listed in :data:`FINDERS` keep their text
unchanged.
"""

from __future__ import annotations

import os
import re
import subprocess
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path

PathKind = str | None
PathLookup = Callable[[str], PathKind]

# JavaScript's ``\s`` plus U+0085, which Claude Code's window reads as a line break.
_JS_SPACE = "\t\n\x0b\x0c\r \u0085\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff"
# Grok ends a token at Unicode white space, apart from U+FEFF.
_GROK_SPACE = _JS_SPACE.replace("\ufeff", "")
_CLAUDE = re.compile(
    rf'(?:(?<=[{_JS_SPACE}。、！？])|\A)@(?:"([^"]+)"|([^{_JS_SPACE}]*[A-Za-z0-9_]))'
)
# Grok starts a path after any character but a letter, digit or underscore.
_GROK = re.compile(rf"(?<!\w)@(?=([^{_GROK_SPACE}]+))")
_FENCE = re.compile(r"[ \t]*(?:[-*+>][ \t]+)*(`{3,}|~{3,})(.*)")


def _claude(text: str, at: PathLookup) -> Iterator[tuple[int, int]]:
    for match in _CLAUDE.finditer(text):
        token = match[1] or match[2]
        end = match.end()
        if at(token) or at(token.split("#", 1)[0]):
            while not match[1] and text[end:end + 1] in ("/", "\\"):
                end += 1
            yield match.start(), end


def _grok(text: str, at: PathLookup) -> Iterator[tuple[int, int]]:
    for match in _GROK.finditer(text):
        token = match[1]
        if at(token) == "file" or at(re.sub(r":\d+\Z", "", token)) == "file":
            yield match.start(), match.end(1)


FINDERS: dict[str, Callable[[str, PathLookup], Iterator[tuple[int, int]]]] = {
    "claude": _claude,
    "grok": _grok,
}


def attached(text: str, harness: str, at: PathLookup) -> list[tuple[int, int]]:
    """Return each ``(start, end)`` that ``harness`` would attach in ``text``."""
    finder = FINDERS.get(harness)
    return list(finder(text, at)) if finder is not None else []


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
    return out


def _ways(text: str, start: int, end: int,
          code_ranges: Sequence[tuple[int, int]]) -> Iterator[str]:
    """Yield safe spellings for one token, in the order readers preserve best."""
    token = text[start:end]
    line = text[text.rfind("\n", 0, start) + 1:start]
    quote = "'" if line.count('"') % 2 else '"'
    inside = any(code_start <= start < code_end for code_start, code_end in code_ranges)
    bare = "@" + token[2:-1] if token.startswith('@"') and token.endswith('"') else token
    if not inside and "`" not in token:
        yield f"`{token}`"
    if quote not in bare:
        yield f"{quote}{bare}{quote}"
    yield token[1:]


def plain(text: str, harness: str, at: PathLookup) -> str:
    """Return ``text`` with every path ``harness`` would attach made plain text."""
    position = 0
    while True:
        found = next((item for item in attached(text, harness, at)
                      if item[0] >= position), None)
        if found is None:
            return text
        start, end = found
        way = text[start + 1:end]
        for candidate in _ways(text, start, end, _code_ranges(text)):
            changed = text[:start] + candidate + text[end:]
            if not any(start <= item[0] < start + len(candidate)
                       for item in attached(changed, harness, at)):
                way = candidate
                break
        text = text[:start] + way + text[end:]
        position = start + len(way)


@dataclass(frozen=True)
class GitTree:
    """Files and directories in ``HEAD``, rooted at the repository's top-level dir."""

    root: Path
    files: frozenset[str]
    tracked_dir_names: frozenset[str]

    def kind(self, path: str) -> PathKind:
        """Return the tracked kind of absolute ``path``, or None when not tracked."""
        try:
            relative = os.path.relpath(path, self.root)
        except ValueError:
            return None
        if relative == os.pardir or relative.startswith(os.pardir + os.sep):
            return None
        name = relative.replace(os.sep, "/")
        if name in self.files:
            return "file"
        return "dir" if name in self.tracked_dir_names else None


def git_tree(cwd: str, *, timeout_s: float = 2.0) -> GitTree | None:
    """Read ``HEAD``'s files for a launch that asks its harness for a new worktree.

    None means git, the repository, ``HEAD`` or its tree could not be read. The launch
    then uses only paths already present in ``cwd``.
    """
    try:
        root_run = subprocess.run(
            ["git", "-C", cwd, "rev-parse", "--show-toplevel"],
            capture_output=True, check=False, timeout=timeout_s,
        )
        tree_run = subprocess.run(
            ["git", "-C", cwd, "ls-tree", "-rz", "--name-only", "HEAD"],
            capture_output=True, check=False, timeout=timeout_s,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if root_run.returncode or tree_run.returncode:
        return None
    try:
        root = Path(os.fsdecode(root_run.stdout).strip())
        files = frozenset(os.fsdecode(name) for name in tree_run.stdout.split(b"\0") if name)
    except (UnicodeError, ValueError):
        return None
    tracked_dir_names: set[str] = set()
    for name in files:
        parts = name.split("/")
        tracked_dir_names.update(
            "/".join(parts[:end]) for end in range(1, len(parts)))
    return GitTree(root=root, files=files,
                   tracked_dir_names=frozenset(tracked_dir_names))


def opens_worktree(words: Sequence[str]) -> bool:
    """Whether passed-on ``words`` ask the harness to open a new worktree."""
    return any(word in ("--worktree", "-w") or word.startswith("--worktree=")
               or (word.startswith("-w") and len(word) > 2) for word in words)


def on_disk(cwd: str, *, home: str | None = None,
            tree: GitTree | None = None) -> PathLookup:
    """Return a lookup for paths a harness reads from ``cwd``.

    A dangling link and a path that cannot be inspected count as files. ``tree`` adds
    paths from the commit a requested worktree will start from.
    """
    launch_home = os.fspath(Path.home()) if home is None else home

    def at(path: str) -> PathKind:
        if (path == "~" or path.startswith("~/")
                or (os.name == "nt" and path.startswith("~\\"))):
            path = launch_home + path[1:]
        absolute = os.path.abspath(os.path.join(cwd, path))
        try:
            if os.path.isdir(absolute):
                return "dir"
            os.lstat(absolute)
            return "file"
        except (FileNotFoundError, NotADirectoryError):
            return tree.kind(absolute) if tree is not None else None
        except OSError:
            return "file"
        except ValueError:
            return None

    return at


def prepare(text: str | None, harness: str, cwd: str, *,
            passed_words: Sequence[str] = ()) -> str | None:
    """Prepare one composed first turn, leaving None and other harnesses alone."""
    if text is None or harness not in FINDERS:
        return text
    tree = git_tree(cwd) if opens_worktree(passed_words) else None
    return plain(text, harness, on_disk(cwd, tree=tree))


__all__ = [
    "FINDERS",
    "GitTree",
    "PathKind",
    "PathLookup",
    "attached",
    "git_tree",
    "on_disk",
    "opens_worktree",
    "plain",
    "prepare",
]
