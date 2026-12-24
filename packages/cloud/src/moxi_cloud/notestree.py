"""The notes watcher's own work tree of a clone, where what a session wrote is saved.

A tree is a linked git work tree of the clone, in cloud's state folder at
`notes-trees/<id>`, on the branch `notes-cloud/<id>`. The clone's files, index, branch, HEAD
and config stay as they are. It holds on disk only the notes that were changed: every other
path is marked skip-worktree in its index, and the index entry stands for the file. A path
loses that mark after its file is written, so a write cut off partway leaves either the
note's old text or its new one, never a missing note.

`make` makes a tree, `find` opens one that is there, `load` reads its notes, `write` changes
them, `retire` marks the tree of a clone that is gone and `remove` takes a tree and its
branch away. A small file in the tree's own git folder names the clone, so a watcher that
lost its state finds the tree again. It is written last: a tree without it was cut off
while it was made, and holds nothing.
"""

from __future__ import annotations

import json
import os
import shutil
import stat
import time
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from . import git, notesedits
from .notesedits import NOTES_DIR

TREES_DIR = "notes-trees"
BRANCH_PREFIX = "notes-cloud/"
#: The file in a tree's git folder that says whose tree it is.
ABOUT_FILE = "moxi-notes-tree.json"
#: What the tree's top `.gitattributes` says: git converts nothing it adds here.
_ATTRIBUTES = "* -text -filter -ident -working-tree-encoding\n"
#: How long one git call that goes through the whole index or many texts may take.
WHOLE_TIMEOUT_S = 60.0


class TreeError(Exception):
    """git couldn't do what a tree needs, with its line."""


@dataclass(frozen=True)
class Tree:
    """A tree at `path`: its git folder, the clone it belongs to with that clone's `mark`
    (`mark_of`), and the commit its branch started at. A `retired` one's clone is gone."""

    path: Path
    git_dir: Path
    clone: str
    mark: str
    base: str
    retired: bool = False

    @property
    def branch_id(self) -> str:
        return self.path.name

    @property
    def branch(self) -> str:
        return BRANCH_PREFIX + self.branch_id


def trees_dir(env=None) -> Path:
    from .notessession import state_dir
    return state_dir(env) / TREES_DIR


def mark_of(path: str | os.PathLike) -> str | None:
    """What tells the clone at `path` from a later one there: "" for a clone with its own
    `.git` folder, whose log says it, and for a linked work tree when git made it. None when
    no clone stands there."""
    dot_git = Path(path) / ".git"
    try:
        if not stat.S_ISREG(os.stat(dot_git).st_mode):
            return ""
        said = dot_git.read_text(encoding="utf-8").strip().removeprefix("gitdir:").strip()
        return str((Path(path) / said / "commondir").stat().st_mtime_ns)
    except (OSError, ValueError):
        return None


def _git(tree_path: Path, *args: str, stdin_data: bytes | None = None) -> bytes:
    ran = git.run_bytes(list(args), cwd=tree_path, stdin_data=stdin_data,
                        timeout_s=WHOLE_TIMEOUT_S)
    if not ran.ok:
        raise TreeError(f"git {args[0]} failed in the watcher's work tree ({ran.line()})")
    return ran.out


def _lines_of(paths) -> bytes:
    return b"".join(os.fsencode(path) + b"\0" for path in paths)


# -- making and finding -------------------------------------------------------------------

def make(clone: notesedits.Clone, env, branch_id: str, base: str, *, mark: str,
         start: str | None = None) -> Tree:
    """Make the tree of `clone`, at its branch's tip when the branch is there, else at
    `start`, a commit that was pushed, else at `base`. What stands at its path is removed."""
    from moxi import files

    path = trees_dir(env) / branch_id
    branch = BRANCH_PREFIX + branch_id
    _discard(path, clone.common_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Forced, for a path or a branch git still lists for a tree that was lost.
    args = ["worktree", "add", "-q", "-f", "--no-checkout"]
    if clone.commit(f"refs/heads/{branch}"):
        args += [str(path), branch]
    else:
        there = clone.commit(f"refs/remotes/origin/{branch}") or start or base
        args += ["--no-track", "-b", branch, str(path), there]
    ran = git.run(args, cwd=clone.common_dir, timeout_s=WHOLE_TIMEOUT_S)
    if not ran.ok:
        raise TreeError(f"the watcher's work tree can't be made ({ran.line()})")
    git_dir = Path(os.fsdecode(_git(path, "rev-parse", "--absolute-git-dir")).rstrip("\r\n"))
    # git gives a new work tree the clone's sparse checkout, which would hide notes here.
    (git_dir / "info" / "sparse-checkout").unlink(missing_ok=True)
    ran = git.run(["config", "--type=bool", "--get", "extensions.worktreeConfig"], cwd=path)
    if ran.code not in (0, 1):
        raise TreeError(f"the watcher's work tree can't be made ({ran.line()})")
    if ran.out == "true":
        _git(path, "config", "--worktree", "core.sparseCheckout", "false")
    _git(path, "read-tree", "HEAD")
    _git(path, "update-index", "-z", "--skip-worktree", "--stdin",
         stdin_data=_git(path, "ls-files", "-z"))
    files.atomic_write(path / ".gitattributes", _ATTRIBUTES)
    tree = Tree(path, git_dir, os.path.realpath(clone.path), mark, base)
    _write_about(tree)
    return tree


def _write_about(tree: Tree) -> None:
    from moxi import files
    about = {key: value for key, value in asdict(tree).items()
             if key not in ("path", "git_dir")}
    files.atomic_write(tree.git_dir / ABOUT_FILE, json.dumps(about).encode("utf-8"))


def find(path: Path) -> Tree | None:
    """The tree at `path`; None when there is none, when its git folder is gone, when it was
    never finished, when it isn't on its branch or when that branch is gone. Raises
    `notesedits.NotCounted` when that can't be told, so that no tree is taken for lost
    because git couldn't run."""
    dot_git = path / ".git"
    try:
        if not stat.S_ISREG(os.lstat(dot_git).st_mode):
            return None
        said = os.fsdecode(dot_git.read_bytes()).rstrip("\r\n").removeprefix("gitdir: ")
        git_dir = Path(os.path.normpath(path / said))
        tree = Tree(path=path, git_dir=git_dir,
                    **json.loads((git_dir / ABOUT_FILE).read_bytes()))
    except (FileNotFoundError, NotADirectoryError, ValueError, TypeError):
        return None
    except OSError as exc:
        raise notesedits.NotCounted(f"the watcher's work tree can't be read ({exc})") from exc
    branch = f"refs/heads/{tree.branch}"
    ran = git.run(["rev-parse", "--symbolic-full-name", "HEAD"], cwd=path)
    if ran.ok:
        return tree if ran.out == branch else None
    # git fails here too when the branch is gone, and says so when it is asked for it.
    if git.run(["rev-parse", "-q", "--verify", branch], cwd=path).code == 1:
        return None
    raise notesedits.NotCounted(f"git can't read the watcher's work tree ({ran.line()})")


def retire(tree: Tree) -> Tree:
    """Mark the tree as one whose clone is gone."""
    tree = replace(tree, retired=True)
    _write_about(tree)
    return tree


def remove(tree: Tree) -> None:
    """Take the tree away, and its branch from the clone's repository."""
    common_dir = notesedits.Clone(tree.path).common_dir
    _discard(tree.path, common_dir)
    git.run(["update-ref", "-d", f"refs/heads/{tree.branch}"], cwd=common_dir)


def _discard(path: Path, common_dir: Path) -> None:
    git.run(["worktree", "remove", "--force", str(path)], cwd=common_dir,
            timeout_s=WHOLE_TIMEOUT_S)
    if os.path.lexists(path):
        shutil.rmtree(path)


def on_disk(path: Path) -> list[str]:
    """The notes that are files in the tree at `path`, read without git. Raises `OSError`
    when a folder can't be read: its notes aren't gone."""
    def unread(exc: OSError) -> None:
        if not isinstance(exc, FileNotFoundError):
            raise exc

    out = []
    for notes_dir, _, names in os.walk(path / NOTES_DIR, onerror=unread):
        for name in names:
            full = Path(notes_dir, name)
            if stat.S_ISREG(os.lstat(full).st_mode):
                out.append(full.relative_to(path).as_posix())
    return sorted(out)


# -- its notes ----------------------------------------------------------------------------

def _entries(tree: Tree) -> dict[str, tuple[bool, str, str]]:
    """The index's notes: path to whether the entry stands for the file, its mode and its
    blob id."""
    out = {}
    for row in filter(None, _git(tree.path, "ls-files", "-s", "-t", "-z", "--",
                                 NOTES_DIR).split(b"\0")):
        meta, _, raw = row.partition(b"\t")
        tag, mode, blob, _ = meta.decode("ascii").split()
        out[os.fsdecode(raw)] = tag == "S", mode, blob
    return out


def load(tree: Tree) -> dict[str, str]:
    """The tree's notes: path to blob id. An entry marked skip-worktree gives its own text,
    whatever is on disk; every other note is its file."""
    entries = _entries(tree)
    files = [path for path in on_disk(tree.path) if not entries.get(path, (False,))[0]]
    texts = notesedits.store_files(tree.path, files, convert=False)
    if len(texts) != len(files):
        raise TreeError("a note in the watcher's work tree can't be read")
    return {**{path: blob for path, (skipped, mode, blob) in entries.items()
               if skipped and mode.startswith("100")}, **texts}


def write(tree: Tree, before: dict[str, str], after: dict[str, str]) -> None:
    """Change the tree's notes from `before`, as `load` gave them, to `after`."""
    _drop_left_lock(tree)
    entries = _entries(tree)
    removed = sorted(before.keys() - after.keys())
    changed = sorted(path for path, blob in after.items() if before.get(path) != blob)
    for path in removed:
        _unlink(tree.path, path)
    if changed:
        _write_files(tree, {path: after[path] for path in changed}, entries)
    marked = [path for path in (*removed, *changed) if entries.get(path, (False,))[0]]
    if marked:
        _git(tree.path, "update-index", "-z", "--no-skip-worktree", "--stdin",
             stdin_data=_lines_of(marked))


def _drop_left_lock(tree: Tree) -> None:
    """Remove an index lock a killed git left here. Only the watcher runs git in the tree."""
    lock = tree.git_dir / "index.lock"
    try:
        if time.time() - lock.stat().st_mtime >= notesedits.LEFT_LOCK_S:
            lock.unlink()
    except OSError:
        pass


def _unlink(top: Path, path: str) -> None:
    """Remove a file and the folders it leaves empty, up to the notes folder."""
    full = top / path
    try:
        full.unlink(missing_ok=True)
    except NotADirectoryError:
        return
    for above in full.parents:
        if above == top / NOTES_DIR or above == top:
            return
        try:
            above.rmdir()
        except OSError:
            return


def _write_files(tree: Tree, texts: dict[str, str], entries) -> None:
    from moxi import files

    out = _git(tree.path, "cat-file", "--batch",
               stdin_data=b"".join(blob.encode("ascii") + b"\n" for blob in texts.values()))
    temp = tree.path / ".moxi-writing"
    position = 0
    for path, blob in texts.items():
        end = out.index(b"\n", position)
        said = out[position:end].decode("ascii").split()
        if len(said) != 3 or said[1] != "blob":
            raise TreeError(f"the text of {path} isn't in the clone's object store")
        begin = end + 1
        position = begin + int(said[2]) + 1
        # Written beside the notes: what a killed write leaves here is no note.
        files.atomic_write(temp, out[begin:position - 1],
                           mode=0o755 if entries.get(path, (False, ""))[1] == "100755"
                           else 0o644)
        full = tree.path / path
        full.parent.mkdir(parents=True, exist_ok=True)
        files.replace(temp, full)


def ever_held(tree: Tree) -> frozenset[str]:
    """Every text a commit on the tree's branch holds or ever held, by blob id."""
    out = _git(tree.path, "rev-list", "--objects", f"refs/heads/{tree.branch}", "--",
               NOTES_DIR)
    return frozenset(line.split(b" ")[0].decode("ascii") for line in out.splitlines())


__all__ = ["ABOUT_FILE", "BRANCH_PREFIX", "TREES_DIR", "Tree", "TreeError", "ever_held",
           "find", "load", "make", "mark_of", "on_disk", "remove", "retire", "trees_dir",
           "write"]
