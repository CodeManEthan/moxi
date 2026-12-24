"""Prepare a first turn for a harness that treats ``@`` paths as attachments.

`prepare` makes plain, through `moxi.mentions`, every path the harness would attach. It
looks the paths up in the launch folder and, when the passed-on words ask the harness for
a new worktree, in the commit(s) that worktree starts from (`git_tree`, which reads git
and, for Claude Code, its worktree settings). Harnesses not listed in
`moxi.mentions.FINDERS` keep their text unchanged.
"""

from __future__ import annotations

import json
import os
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from moxi import mentions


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

    def kind(self, path: str) -> mentions.PathKind:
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
            capture_output=True, stdin=subprocess.DEVNULL, check=False,
            timeout=timeout_s,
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


def prepare(text: str | None, harness: str, cwd: str, *,
            passed_words: Sequence[str] = (),
            settings: Mapping[str, object] | None = None) -> str | None:
    """Prepare one composed first turn, leaving None and other harnesses alone."""
    if text is None or harness not in mentions.FINDERS:
        return text
    tree = (
        git_tree(cwd, harness=harness, passed_words=passed_words, settings=settings)
        if opens_worktree(passed_words) else None
    )
    second = tree.kind if tree is not None else None
    return mentions.plain(text, harness, mentions.on_disk(cwd, second=second))


__all__ = [
    "GitTree",
    "git_tree",
    "opens_worktree",
    "prepare",
]
