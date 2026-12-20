"""Prepare a first turn for a harness that treats ``@`` paths as attachments.

Only a token that the harness would attach is rewritten. The token is tried inside
backticks first, then inside quotes where it is already in code, and finally without
the leading ``@``. A caller supplies the path lookup so the parser stays testable.

The readings were observed on Claude Code 2.1.332, 2.1.351 and 2.1.353, and Grok
1.0.92, 1.0.96 and 1.0.116. Harnesses not listed in :data:`FINDERS` keep their text
unchanged.
"""

from __future__ import annotations

import errno
import json
import os
import re
import subprocess
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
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
                 at: PathLookup) -> bool:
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
        return not any(item[0] < cand_end for item in finder(snippet, at))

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
    return not any(cand_start <= item[0] < cand_end for item in finder(snippet, at))


def plain(text: str, harness: str, at: PathLookup) -> str:
    """Return ``text`` with every path ``harness`` would attach made plain text."""
    finder = FINDERS.get(harness)
    if finder is None or not text:
        return text
    cache: dict[str, PathKind] = {}

    def cached_at(path: str) -> PathKind:
        if path not in cache:
            cache[path] = at(path)
        return cache[path]

    seen: set[str] = set()
    while True:
        matches = list(finder(text, cached_at))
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
                if _local_clean(text, start, end, candidate, harness, finder, cached_at):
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


@dataclass(frozen=True)
class GitTree:
    """Tracked files and directories from the commit(s) a new worktree starts from.

    ``root`` is the repository's real top-level directory, and ``base`` is the real
    directory the harness resolves relative paths from inside the worktree (``root`` for
    Claude Code, and the launch directory's real path for Grok).
    """

    root: Path
    files: frozenset[str]
    tracked_dir_names: frozenset[str]
    base: Path | None = None

    def kind(self, path: str) -> PathKind:
        """Return the tracked kind of ``path``, or None when not tracked."""
        root_real = os.path.realpath(self.root)
        base_real = os.path.realpath(self.base if self.base is not None else self.root)
        try:
            if os.path.isabs(path):
                target = os.path.realpath(path)
            else:
                target = os.path.normpath(os.path.join(base_real, path))
            relative = os.path.relpath(target, root_real)
        except (OSError, ValueError):
            return None
        if relative in (".", os.curdir):
            return "dir" if self.files or self.tracked_dir_names else None
        if relative == os.pardir or relative.startswith(os.pardir + os.sep):
            return None
        name = relative.replace(os.sep, "/")
        if name in self.files:
            return "file"
        return "dir" if name in self.tracked_dir_names else None


def _run_git(work_dir: str, *args: str,
             timeout_s: float) -> subprocess.CompletedProcess[bytes] | None:
    try:
        return subprocess.run(
            ["git", "-C", work_dir, *args],
            capture_output=True, check=False, timeout=timeout_s,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None


def _resolve_commit(root: str, ref: str, *, timeout_s: float) -> str | None:
    run = _run_git(root, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}",
                   timeout_s=timeout_s)
    if run is None or run.returncode:
        return None
    try:
        commit = os.fsdecode(run.stdout).strip()
    except (UnicodeError, ValueError):
        return None
    return commit or None


def _grok_worktree_refs(words: Sequence[str]) -> tuple[str, ...]:
    refs: list[str] = []
    index = 0
    while index < len(words):
        word = words[index]
        if word == "--":
            break
        if word in ("--worktree-ref", "--ref"):
            if index + 1 < len(words):
                refs.append(words[index + 1])
                index += 2
                continue
        elif word.startswith("--worktree-ref="):
            refs.append(word.split("=", 1)[1])
        elif word.startswith("--ref="):
            refs.append(word.split("=", 1)[1])
        index += 1
    seen: list[str] = []
    for ref in refs:
        if ref and ref not in seen:
            seen.append(ref)
    return tuple(seen) if seen else ("HEAD",)


def _passed_settings_values(words: Sequence[str]) -> list[str]:
    values: list[str] = []
    index = 0
    while index < len(words):
        word = words[index]
        if word == "--":
            break
        if word == "--settings":
            if index + 1 < len(words):
                values.append(words[index + 1])
                index += 2
                continue
        elif word.startswith("--settings="):
            values.append(word.split("=", 1)[1])
        index += 1
    return values


def _parse_settings_source(raw: str, cwd: str, launch_home: str) -> Mapping[str, object] | None:
    text = raw.strip()
    if text.startswith("{"):
        try:
            loaded = json.loads(text)
        except (ValueError, TypeError):
            return None
        return loaded if isinstance(loaded, Mapping) else None
    expanded = launch_home + raw[1:] if raw == "~" or raw.startswith(("~/", "~\\")) else raw
    path = Path(expanded) if os.path.isabs(expanded) else Path(cwd) / expanded
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return None
    return loaded if isinstance(loaded, Mapping) else None


@dataclass(frozen=True)
class _BaseRefRead:
    ref: str | None = None
    uncertain: bool = False


def _extract_base_ref(data: Mapping[str, object]) -> _BaseRefRead | None:
    if "worktree" not in data or data["worktree"] is None:
        return None
    worktree = data["worktree"]
    if not isinstance(worktree, Mapping):
        return _BaseRefRead(uncertain=True)
    if "baseRef" not in worktree or worktree["baseRef"] is None:
        return None
    base_ref = worktree["baseRef"]
    if not isinstance(base_ref, str) or not base_ref.strip():
        return _BaseRefRead(uncertain=True)
    return _BaseRefRead(ref=base_ref.strip())


def _claude_base_ref(root: Path, cwd: str, passed_words: Sequence[str],
                     settings: Mapping[str, object] | None,
                     home: str | None) -> _BaseRefRead:
    for word in passed_words:
        if word == "--":
            break
        if word in ("--setting-sources", "--bare") or word.startswith("--setting-sources="):
            return _BaseRefRead(uncertain=True)

    launch_home = os.fspath(Path.home()) if home is None else home
    if settings is not None:
        found = _extract_base_ref(settings)
        if found is not None:
            return found
    else:
        for raw in reversed(_passed_settings_values(passed_words)):
            parsed = _parse_settings_source(raw, cwd, launch_home)
            if parsed is None:
                return _BaseRefRead(uncertain=True)
            found = _extract_base_ref(parsed)
            if found is not None:
                return found

    config_dir = os.environ.get("CLAUDE_CONFIG_DIR")
    user_settings = (
        Path(config_dir) / "settings.json"
        if config_dir else Path(launch_home) / ".claude" / "settings.json"
    )
    paths = (
        root / ".claude" / "settings.local.json",
        root / ".claude" / "settings.json",
        user_settings,
    )
    for path in paths:
        try:
            raw_text = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            continue
        except OSError:
            return _BaseRefRead(uncertain=True)
        try:
            loaded = json.loads(raw_text)
        except (ValueError, TypeError):
            return _BaseRefRead(uncertain=True)
        if not isinstance(loaded, Mapping):
            return _BaseRefRead(uncertain=True)
        found = _extract_base_ref(loaded)
        if found is not None:
            return found
    return _BaseRefRead()


def _claude_worktree_refs(root: Path, cwd: str, passed_words: Sequence[str],
                          settings: Mapping[str, object] | None,
                          home: str | None, *, timeout_s: float) -> tuple[str, ...]:
    read = _claude_base_ref(root, cwd, passed_words, settings, home)
    if not read.uncertain and read.ref == "head":
        return ("HEAD",)
    if _resolve_commit(str(root), "refs/remotes/origin/HEAD", timeout_s=timeout_s):
        origin_refs: tuple[str, ...] = ("refs/remotes/origin/HEAD",)
    else:
        origin_refs = ("refs/remotes/origin/main", "refs/remotes/origin/master", "HEAD")
    if not read.uncertain and read.ref is None:
        return origin_refs
    candidates: list[str] = []
    if read.ref:
        candidates.append(read.ref)
    for ref in (*origin_refs, "HEAD"):
        if ref not in candidates:
            candidates.append(ref)
    return tuple(candidates)


def git_tree(cwd: str, *, harness: str = "claude",
             passed_words: Sequence[str] = (),
             settings: Mapping[str, object] | None = None,
             home: str | None = None,
             timeout_s: float = 2.0) -> GitTree | None:
    """Read tracked files for a launch that asks its harness for a new worktree.

    Claude Code starts a worktree from origin's default branch unless its
    worktree baseRef setting says head, and resolves relative paths from the
    worktree top. Grok starts from the ref named by ``--worktree-ref`` or its
    ref alias (or ``HEAD`` when omitted) and resolves relative paths from the
    same subfolder inside the worktree. When the commit cannot be told with
    certainty, every candidate commit is read.

    None means git, the repository, or the commit tree could not be read. The
    launch then uses only paths already present in ``cwd``.
    """
    root_run = _run_git(cwd, "rev-parse", "--show-toplevel", timeout_s=timeout_s)
    if root_run is None or root_run.returncode:
        return None
    try:
        root_text = os.fsdecode(root_run.stdout).strip()
    except (UnicodeError, ValueError):
        return None
    if not root_text:
        return None
    root = Path(os.path.realpath(root_text))
    base = root if harness == "claude" else Path(os.path.realpath(cwd))

    refs = (
        _grok_worktree_refs(passed_words)
        if harness == "grok"
        else _claude_worktree_refs(root, cwd, passed_words, settings, home,
                                   timeout_s=timeout_s)
    )
    commits: list[str] = []
    for ref in refs:
        commit = _resolve_commit(str(root), ref, timeout_s=timeout_s)
        if commit is not None and commit not in commits:
            commits.append(commit)
    if not commits:
        return None

    files: set[str] = set()
    read_any = False
    for commit in commits:
        tree_run = _run_git(str(root), "ls-tree", "-rz", "--full-tree", "--name-only",
                            commit, timeout_s=timeout_s)
        if tree_run is None or tree_run.returncode:
            continue
        try:
            names = [os.fsdecode(name) for name in tree_run.stdout.split(b"\0") if name]
        except (UnicodeError, ValueError):
            continue
        read_any = True
        files.update(names)
    if not read_any:
        return None

    tracked_dir_names: set[str] = set()
    for name in files:
        parts = name.split("/")
        tracked_dir_names.update(
            "/".join(parts[:end]) for end in range(1, len(parts)))
    return GitTree(root=root, files=frozenset(files),
                   tracked_dir_names=frozenset(tracked_dir_names), base=base)


def opens_worktree(words: Sequence[str]) -> bool:
    """Whether passed-on ``words`` ask the harness to open a new worktree."""
    for word in words:
        if word == "--":
            break
        if (word in ("--worktree", "-w") or word.startswith("--worktree=")
                or (word.startswith("-w") and len(word) > 2)):
            return True
    return False


def _is_unreadable_oserror(exc: OSError) -> bool:
    if isinstance(exc, PermissionError):
        return True
    if exc.errno in _UNREADABLE_ERRNOS:
        return True
    return getattr(exc, "winerror", None) in _UNREADABLE_WINERRORS


def on_disk(cwd: str, *, home: str | None = None,
            tree: GitTree | None = None) -> PathLookup:
    """Return a lookup for paths a harness reads from ``cwd``.

    A dangling link and a path that exists but cannot be inspected count as files. A
    name the system says cannot exist (invalid characters or too long) does not.
    ``tree`` adds paths from the commit a requested worktree will start from.
    """
    launch_home = os.fspath(Path.home()) if home is None else home

    def at(path: str) -> PathKind:
        expanded = path
        if (path == "~" or path.startswith("~/")
                or (os.name == "nt" and path.startswith("~\\"))):
            expanded = launch_home + path[1:]
        absolute = os.path.abspath(os.path.join(cwd, expanded))
        try:
            if os.path.isdir(absolute):
                if tree is not None and tree.kind(expanded) == "file":
                    return "file"
                return "dir"
            os.lstat(absolute)
            return "file"
        except (FileNotFoundError, NotADirectoryError):
            return tree.kind(expanded) if tree is not None else None
        except OSError as exc:
            return "file" if _is_unreadable_oserror(exc) else None
        except ValueError:
            return None

    return at


def prepare(text: str | None, harness: str, cwd: str, *,
            passed_words: Sequence[str] = (),
            settings: Mapping[str, object] | None = None) -> str | None:
    """Prepare one composed first turn, leaving None and other harnesses alone."""
    if text is None or harness not in FINDERS:
        return text
    tree = (
        git_tree(cwd, harness=harness, passed_words=passed_words, settings=settings)
        if opens_worktree(passed_words) else None
    )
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
