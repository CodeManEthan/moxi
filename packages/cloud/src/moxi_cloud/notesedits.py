"""What a session wrote under a notes clone's `notes/` folder, told apart from what git
put there.

`read_look` reads a clone once: HEAD and the new lines of its log, the notes that differ
from HEAD, the stash, and whether git stands open in a merge, a rebase, a cherry-pick or a
revert. It changes nothing in the clone but git's object store, which gets the notes' texts,
and it raises `NotCounted` when a git command or a removal may be running, because the files
are then half git's work.

`judge` compares a look with what the watcher remembers of the clone (`Memory`) and changes
`Home`, the texts the watcher saves. Its one rule: a note's state, a text or absent, is
git's when something git did since the last look holds that state, and the session's when
nothing does. Only the session's states go home. The clone's file has the last word: a
commit made in the clone goes home, and where the file says something else, the file
decides.

A text replaces only the copy it was made from. One made on an older text goes beside the
newer one, as `<stem>.copy-<n>.<ext>`, a second copy.

A text is named by the id of the blob git would store for the file, so a line ending git
converts on its way in reads as no change, and is sent as git stores it.
"""

from __future__ import annotations

import hashlib
import os
import re
import stat
import time
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from pathlib import Path

from . import git

#: The folder whose files are notes, and the prefix of every note's path.
NOTES_DIR = "notes"
_PREFIX = NOTES_DIR + "/"
#: A look counts once the index was last written this long before it.
INDEX_STILL_S = 1.0
#: An index lock this old is a left one: no git command runs behind it.
LEFT_LOCK_S = 120.0
#: How long one git call of a look may take, in seconds.
READ_TIMEOUT_S = 60.0
#: The files in a git folder that name a commit a command stands open in brings.
_OPEN_HEADS = ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD")
_REBASE_DIRS = ("rebase-merge", "rebase-apply")
_UNMERGED = frozenset(("DD", "AU", "UD", "UA", "DU", "AA", "UU"))
_COMMIT_WORDS = frozenset(("commit", "cherry-pick", "revert", "am"))
_BRACKETS = re.compile(r" \(([^()]*)\)$")
_COPY = r"\.copy-[0-9]+"


class NotCounted(Exception):
    """A look that doesn't count, with why. The next one is taken as if it hadn't been."""


class OtherClone(Exception):
    """The clone's log no longer holds the last line read: this is another clone."""


# -- reading a clone ----------------------------------------------------------------------

class Clone:
    """One work tree and its git folder, read and never changed."""

    def __init__(self, path: str | os.PathLike):
        self.path = Path(path)
        ran = git.run(["rev-parse", "--path-format=absolute", "--git-dir",
                       "--git-common-dir", "--git-path", "logs/HEAD", "--git-path",
                       "index"], cwd=path)
        lines = ran.out.splitlines()
        if not ran.ok or len(lines) != 4:
            raise NotCounted(f"git can't read it ({ran.line()})")
        self.git_dir, self.common_dir, self.log, self.index = map(Path, lines)
        self._trees: dict[str, tuple[dict[str, str], frozenset[str]]] = {}

    def read(self, *args: str, stdin_data: bytes | None = None) -> bytes:
        """git's output; a git that fails or can't run is a look that doesn't count."""
        ran = git.run_bytes(list(args), cwd=self.path, stdin_data=stdin_data,
                            timeout_s=READ_TIMEOUT_S)
        if not ran.ok:
            raise NotCounted(f"git {args[0]} failed ({ran.line()})")
        return ran.out

    def commit(self, ref: str) -> str | None:
        """The commit `ref` names, or None when it names none."""
        ran = git.run(["rev-parse", "-q", "--verify", f"{ref}^{{commit}}"], cwd=self.path)
        if ran.code is None:
            raise NotCounted(ran.line())
        return ran.out or None

    def _tree(self, commit: str | None) -> tuple[dict[str, str], frozenset[str]]:
        if not is_commit(commit):
            return {}, frozenset()
        if commit not in self._trees:
            texts, others = {}, set()
            for row in self.read("ls-tree", "-r", "-z", "--full-tree", commit, "--",
                                 NOTES_DIR).split(b"\0"):
                meta, _, raw = row.partition(b"\t")
                path = os.fsdecode(raw)
                if path.startswith(_PREFIX):
                    mode, _, blob = meta.decode("ascii").split()
                    if mode.startswith("100"):
                        texts[path] = blob
                    else:
                        others.add(path)
            self._trees[commit] = texts, frozenset(others)
        return self._trees[commit]

    def texts(self, commit: str | None) -> dict[str, str]:
        """The notes in `commit`: path to blob id. None and the zero id hold none."""
        return self._tree(commit)[0]

    def others(self, commit: str | None) -> frozenset[str]:
        """The links and nested repositories under `notes/` in `commit`."""
        return self._tree(commit)[1]

    def parents(self, commit: str) -> list[str]:
        out = self.read("rev-list", "--parents", "-n1", commit, "--").decode("ascii")
        return out.split()[1:]

    def is_ancestor(self, older: str, newer: str | None) -> bool:
        return is_commit(newer) and git.run(["merge-base", "--is-ancestor", older, newer],
                                            cwd=self.path).ok

    def ignores_case(self) -> bool:
        return git.run(["config", "--type=bool", "--get", "core.ignorecase"],
                       cwd=self.path).out == "true"

    def stands_open(self, names: Iterable[str]) -> bool:
        return any(os.path.lexists(self.git_dir / name) for name in names)

    def is_listed(self) -> bool:
        """Whether the work tree's `.git` is there and git still lists it."""
        if not os.path.lexists(self.path / ".git"):
            return False
        ran = git.run(["worktree", "list", "--porcelain"], cwd=self.common_dir)
        here = os.path.realpath(self.path)
        return ran.ok and any(os.path.realpath(line.removeprefix("worktree ")) == here
                              for line in ran.out.splitlines()
                              if line.startswith("worktree "))


def is_commit(commit: str | None) -> bool:
    return bool(commit) and set(commit) != {"0"}


@dataclass(frozen=True)
class Line:
    """One line of HEAD's log: its two sides, its `kind` and, for a rebase's own line, its
    `step`, the word in brackets. A kind is `commit`, `merge`, `own`, `move` or `loose`."""

    old: str
    new: str
    kind: str
    step: str = ""


def read_line(raw: bytes) -> Line:
    meta, _, said = raw.partition(b"\t")
    old, new = meta.decode("utf-8", "replace").split()[:2]
    message = said.decode("utf-8", "replace")
    head, _, tail = message.partition(":")
    tail = tail.strip()
    if head.startswith("commit (merge)"):
        return Line(old, new, "merge")
    if head.split(" ")[0] in _COMMIT_WORDS:
        return Line(old, new, "commit")
    if tail.startswith("Merge made by"):
        return Line(old, new, "merge")
    step = _BRACKETS.search(head)
    if step:
        return Line(old, new, "own", step[1])
    if head in ("checkout", "clone") or tail.lower().startswith("fast-forward"):
        return Line(old, new, "move")
    return Line(old, new, "loose")


def _log_lines(clone: Clone) -> list[bytes] | None:
    """The lines of HEAD's log, or None when the clone keeps none."""
    try:
        raw = clone.log.read_bytes()
    except OSError:
        return None
    if not raw:
        return None
    if not raw.endswith(b"\n"):
        raise NotCounted("git is writing its log")
    return raw.splitlines()


def _without_renames(lines: Iterable[Line]) -> tuple[Line, ...]:
    """`lines` without a renamed branch's two, which end where they began: the first has no
    new commit, and the second goes from none back to the first one's old commit."""
    out: list[Line] = []
    for line in lines:
        if (out and is_commit(line.new) and not is_commit(line.old)
                and not is_commit(out[-1].new) and out[-1].old == line.new):
            out.pop()
        else:
            out.append(line)
    return tuple(out)


def _digest(line: bytes) -> str:
    return hashlib.sha256(line).hexdigest()


def base_commit(clone: Clone, default_ref: str) -> str:
    """Where the watcher's branch starts: the merge base of the default branch and the
    commit the clone stood on before the session's first commit, else the default
    branch's tip."""
    stood = "HEAD"
    for raw in _log_lines(clone) or ():
        line = read_line(raw)
        if line.kind == "commit":
            stood = line.old
            break
    if stood == "HEAD" or is_commit(stood):
        ran = git.run(["merge-base", stood, default_ref], cwd=clone.path)
        if ran.ok and ran.out:
            return ran.out.split()[0]
    tip = clone.commit(default_ref)
    if tip is None:
        raise NotCounted(f"it has no {default_ref}")
    return tip


# -- what is remembered -------------------------------------------------------------------

@dataclass
class Memory:
    """What the watcher knows of a clone from its last look that counted. Everything in it
    goes to JSON and back as it is."""

    base: str
    #: How many lines of HEAD's log were read, and the last one's hash.
    lines: int = 0
    last_line: str = ""
    head: str | None = None
    #: The notes that differed from HEAD: path to blob id, None for an absent one.
    differs: dict[str, str | None] = field(default_factory=dict)
    stash: str | None = None
    #: An open rebase: the commit before it, its start and its last own line's commit.
    rebase: dict | None = None
    #: The command git stands open in: HEAD before it, HEAD and what differed at the last
    #: look before it, and per note what home had before the command's first change to it.
    command: dict | None = None
    #: Per note, the states a loose move left behind.
    left_behind: dict[str, list[str | None]] = field(default_factory=dict)
    #: Per note deleted at home: the copy it was, and its text.
    deleted: dict[str, list[str]] = field(default_factory=dict)
    #: Per note, the copy at home its text belongs to, where that isn't the note itself.
    copies: dict[str, str | None] = field(default_factory=dict)
    #: The second copies made.
    made: list[str] = field(default_factory=list)

    @classmethod
    def first(cls, base: str) -> Memory:
        return cls(base=base, head=base)


@dataclass
class Home:
    """The texts the watcher saves, path to blob id: `texts` as they stand and `judge`
    changes them, `base` as the branch started, `saved` as its last commit has them."""

    texts: dict[str, str]
    base: dict[str, str]
    saved: dict[str, str]
    #: Two paths that differ only in case are one file here.
    ignores_case: bool = False

    def family(self, note: str) -> list[str]:
        """The copies of `note` home has: the note itself first, then each second copy."""
        parts = note.split("/")[1:]
        pattern = re.compile(_PREFIX + "/".join(
            f"{re.escape(stem)}(?:{_COPY})?{re.escape(ext)}"
            for stem, ext in map(_split_name, parts)))
        out = [note] if note in self.texts else []
        out += sorted(path for path in self.texts
                      if ".copy-" in path and path != note and pattern.fullmatch(path))
        return out

    def holder(self, note: str, text: str | None) -> str | None:
        """The copy of `note` that holds `text`."""
        if text is None:
            return None
        return next((path for path in self.family(note) if self.texts[path] == text), None)

    def clash(self, path: str) -> int | None:
        """Which part of `path` can't stand because home has a file where its folder would
        be, a folder where it would be, or its name in another case; None when it can."""
        parts = path.split("/")
        same = str.casefold if self.ignores_case else str
        names = {same(name): name for name in self.texts}
        for count in range(2, len(parts)):
            if same("/".join(parts[:count])) in names:
                return count - 1
        below = same(path) + "/"
        other = names.get(same(path))
        if (other is not None and other != path) or any(
                name.startswith(below) for name in names):
            return len(parts) - 1
        return None

    def free_path(self, note: str) -> str:
        """The path a text of `note` that replaces no copy goes to."""
        clash = self.clash(note)
        if clash is None and note not in self.texts:
            return note
        parts = note.split("/")
        position = len(parts) - 1 if clash is None else clash
        stem, ext = _split_name(parts[position])
        count = 2
        while True:
            parts[position] = f"{stem}.copy-{count}{ext}"
            path = "/".join(parts)
            if path not in self.texts and self.clash(path) is None:
                return path
            count += 1


def _split_name(name: str) -> tuple[str, str]:
    """A file name's stem and its ending with the dot; a name with no dot has none."""
    stem, dot, ext = name.rpartition(".")
    return (stem, dot + ext) if stem else (name, "")


def copied_from(path: str) -> str:
    """The note a second copy's name says it is a copy of; any other path is its own."""
    return "/".join(re.sub(_COPY + r"(?=(\.[^.]*)?$)", "", part) for part in path.split("/"))


# -- a look -------------------------------------------------------------------------------

@dataclass(frozen=True)
class Look:
    """One reading of a clone."""

    head: str | None
    #: The log's new lines but a renamed branch's, how many it has in all, its last one's hash and the commit
    #: that one ends at; `has_log` is False for a clone that keeps none.
    lines: tuple[Line, ...]
    line_count: int
    last_line: str
    log_end: str | None
    has_log: bool
    stash: str | None
    #: The notes that differ from HEAD: path to blob id, None for an absent one.
    files: dict[str, str | None]
    #: Notes whose files aren't in `files`: with git's conflict markers in them, and
    #: written while they were read.
    unmerged: tuple[str, ...]
    changing: tuple[str, ...]
    #: Links and nested repositories, which aren't carried.
    not_carried: tuple[str, ...]
    #: The commits an open command brings, for a revert its parents.
    brings: tuple[str, ...]
    in_command: bool
    in_merge: bool
    in_rebase: bool
    #: An index lock older than `LEFT_LOCK_S` is there.
    left_lock: bool


def _marks(clone: Clone) -> tuple:
    """What a git command that runs changes, and since when the index lies still."""
    try:
        lock = os.stat(f"{clone.index}.lock").st_mtime
    except OSError:
        lock = None
    try:
        found = os.stat(clone.index)
        index = (found.st_mtime_ns, found.st_size, found.st_ino)
    except OSError:
        index = None
    try:
        log = clone.log.stat().st_size
    except OSError:
        log = None
    try:
        head = (clone.git_dir / "HEAD").read_bytes()
    except OSError:
        head = None
    return lock, (head, clone.commit("HEAD"), log, index)


def read_look(clone: Clone, memory: Memory) -> Look:
    """Read `clone` once. Raises `NotCounted` when the reading can't be trusted and
    `OtherClone` when the log isn't the one `memory` read."""
    now = time.time()
    lock, before = _marks(clone)
    left_lock = lock is not None and now - lock >= LEFT_LOCK_S
    if lock is not None and not left_lock:
        raise NotCounted("a git command is running")
    index = before[3]
    if index is not None and 0 <= now - index[0] / 1e9 < INDEX_STILL_S:
        raise NotCounted("a git command has just run")
    raw_lines = _log_lines(clone)
    has_log = raw_lines is not None
    raw_lines = raw_lines or []
    if memory.lines and (len(raw_lines) < memory.lines
                         or _digest(raw_lines[memory.lines - 1]) != memory.last_line):
        raise OtherClone(str(clone.path))
    head = before[1]
    files, unmerged, changing, not_carried = _read_files(clone)
    in_rebase = clone.stands_open(_REBASE_DIRS)
    brings = []
    for name in (*_OPEN_HEADS, *(("REBASE_HEAD",) if in_rebase else ())):
        try:
            found = (clone.git_dir / name).read_text(encoding="ascii").split()
        except (OSError, ValueError):
            continue
        for commit in found:
            brings.append(commit)
            if name == "REVERT_HEAD":
                brings += clone.parents(commit)
    look = Look(
        head=head,
        lines=_without_renames(read_line(raw) for raw in raw_lines[memory.lines:]),
        line_count=len(raw_lines), last_line=_digest(raw_lines[-1]) if raw_lines else "",
        log_end=read_line(raw_lines[-1]).new if raw_lines else None,
        has_log=has_log, stash=clone.commit("refs/stash"), files=files, unmerged=unmerged,
        changing=changing, not_carried=not_carried, brings=tuple(brings),
        in_command=clone.stands_open((*_OPEN_HEADS, *_REBASE_DIRS)),
        in_merge=clone.stands_open(("MERGE_HEAD",)), in_rebase=in_rebase,
        left_lock=left_lock)
    if _marks(clone) != (lock, before):
        raise NotCounted("a git command ran meanwhile")
    if None in files.values() and not clone.is_listed():
        raise NotCounted("the work tree is being removed")
    return look


def _read_files(clone: Clone):
    """The notes that differ from HEAD, and those that wait or aren't carried."""
    raw = clone.read("status", "--porcelain", "-z", "--no-renames", "--untracked-files=all",
                     "--ignore-submodules=none", "--", NOTES_DIR)
    files: dict[str, str | None] = {}
    unmerged, changing, not_carried = set(), set(), set()
    to_read: dict[str, os.stat_result] = {}
    links: dict[str, bool] = {}
    for row in filter(None, raw.split(b"\0")):
        code, path = row[:2].decode("ascii"), os.fsdecode(row[3:])
        if path.endswith("/") or _below_link(clone.path, path, links):
            not_carried.add(path.rstrip("/"))
            continue
        if not path.startswith(_PREFIX):
            not_carried.add(path)
            continue
        try:
            found = os.lstat(clone.path / path)
        except OSError:
            found = None
        if found is not None and stat.S_ISDIR(found.st_mode):
            if os.path.lexists(clone.path / path / ".git"):
                not_carried.add(path)
                continue
            found = None
        if found is None:
            files[path] = None
            if code in _UNMERGED:
                unmerged.add(path)
        elif not stat.S_ISREG(found.st_mode):
            not_carried.add(path)
        else:
            to_read[path] = found
            if code in _UNMERGED and _has_markers(clone.path / path):
                unmerged.add(path)
    blobs = store_files(clone.path, [path for path in to_read if path not in unmerged])
    for path, found in to_read.items():
        if path in unmerged:
            continue
        if blobs.get(path) is None or not _same_file(clone.path / path, found):
            changing.add(path)
        else:
            files[path] = blobs[path]
    for path in (*unmerged, *changing, *not_carried):
        files.pop(path, None)
    return files, tuple(sorted(unmerged)), tuple(sorted(changing)), tuple(sorted(not_carried))


def _below_link(top: Path, path: str, seen: dict[str, bool]) -> bool:
    """Whether a folder above `path` is a link, so that the file is another folder's."""
    parts = path.split("/")
    for count in range(1, len(parts)):
        above = "/".join(parts[:count])
        if above not in seen:
            seen[above] = os.path.islink(top / above) or os.path.isjunction(top / above)
        if seen[above]:
            return True
    return False


def _same_file(path: Path, before: os.stat_result) -> bool:
    try:
        now = os.lstat(path)
    except OSError:
        return False
    return ((now.st_size, now.st_mtime_ns, now.st_ino, now.st_mode)
            == (before.st_size, before.st_mtime_ns, before.st_ino, before.st_mode))


def _has_markers(path: Path) -> bool:
    try:
        return any(line.startswith(b"<<<<<<< ") for line in path.read_bytes().splitlines())
    except OSError:
        return True


def store_files(top: Path, paths: list[str], *, convert: bool = True) -> dict[str, str]:
    """Put the text of each file at `paths` under `top`, a work tree's top, in the object
    store, as `git add` would, or with `convert` false its bytes as they are. Returns the
    blob ids by path. A file git can't read is left out."""
    if not paths:
        return {}
    args = ["-c", "core.safecrlf=false", "hash-object", "-w", "--stdin-paths",
            *(() if convert else ("--no-filters",))]
    ran = git.run_bytes(args, cwd=top, timeout_s=READ_TIMEOUT_S,
                        stdin_data=b"".join(_quoted(path) + b"\n" for path in paths))
    found = ran.out.decode("ascii").split()
    if ran.ok and len(found) == len(paths):
        return dict(zip(paths, found, strict=True))
    if len(paths) == 1:
        return {}
    middle = len(paths) // 2
    return {**store_files(top, paths[:middle], convert=convert),
            **store_files(top, paths[middle:], convert=convert)}


def _quoted(path: str) -> bytes:
    """`path` as git reads one from a list of lines: in quotes, each byte that isn't a
    plain character written as an octal number."""
    return b'"' + b"".join(
        bytes((byte,)) if 32 <= byte < 127 and byte not in b'"\\' else b"\\%03o" % byte
        for byte in os.fsencode(path)) + b'"'


# -- the rule -----------------------------------------------------------------------------

def judge(clone: Clone, look: Look, memory: Memory, home: Home,
          held_before: frozenset[str] | None = None) -> tuple[Memory, bool]:
    """Bring home what the session wrote since the last look. Changes `home.texts`, and
    returns what to remember and whether the log's lines alone changed home.

    `held_before` is given after the watcher's memory was lost: every text its branch ever
    held, empty when it has no commit of its own. A line of the log then sends no such text,
    no deletion once the branch has a commit, and no text over a newer one at home."""
    return _Judge(clone, look, memory, home, held_before).run()


class _Judge:
    def __init__(self, clone, look, memory, home, held_before):
        self.clone, self.look, self.was, self.home = clone, look, memory, home
        self.held_before = held_before
        self.copies = dict(memory.copies)
        self.deleted = dict(memory.deleted)
        self.left_behind = {note: list(states) for note, states in memory.left_behind.items()}
        self.made = [path for path in memory.made if path in home.texts]
        self.rebase = memory.rebase
        self.command = memory.command
        #: The commits git's hand moved HEAD to or brought: what they hold is git's.
        self.sources: list[str | None] = []
        self.loose = False
        #: Notes a commit, a merge or a rebase changed: their files are judged again.
        self.touched: set[str] = set()

    # -- home's copies

    def copy_of(self, note: str) -> str | None:
        return self.copies.get(note, note)

    def copy_with(self, note: str, text: str | None, head: str | None) -> str | None:
        """The copy a text git put there belongs to."""
        found = self.home.holder(note, text)
        if found is None and text is not None and note in self.home.texts:
            if (self.home.texts[note] == self.home.base.get(note)
                    and self.clone.is_ancestor(self.was.base, head)):
                return note
        return found

    def send(self, note: str, text: str | None) -> None:
        """Bring one of the session's states home."""
        texts, copy = self.home.texts, self.copy_of(note)
        if text is None:
            if copy is None:
                return
            if copy in texts:
                self.deleted[note] = [copy, texts.pop(copy)]
            elif note not in self.deleted and copy in self.home.saved:
                # A pass that ended before it was remembered took it away already.
                self.deleted[note] = [copy, self.home.saved[copy]]
            return
        self.deleted.pop(note, None)
        found = self.home.holder(note, text)
        if found is None:
            found = copy if copy is not None and copy in texts else self.home.free_path(note)
            if found != note and found not in texts:
                self.made.append(found)
                # A note of that name in the clone isn't where this text came from.
                self.copies.setdefault(found, None)
            texts[found] = text
        self.copies[note] = found

    def give_back(self, note: str) -> None:
        copy, text = self.deleted.pop(note)
        if copy not in self.home.texts and self.home.clash(copy) is None:
            self.home.texts[copy] = text

    def sent_before(self, note: str, text: str | None, commit: str) -> bool:
        """After a loss, whether home got this text of a line's `commit` before, or has
        the one a later commit or the file has in its place."""
        if not self.held_before and (self.held_before is None or text is None):
            return False
        if text is not None and text not in self.held_before:
            since = {self.look.files.get(note), self.clone.texts(self.look.head).get(note)}
            if (not any(self.home.holder(note, each) for each in since)
                    or not self.clone.is_ancestor(commit, self.look.head)):
                return False
        self.copies[note] = self.home.holder(note, text)
        return True

    def made_from(self, note: str, old: str | None) -> str | None:
        """The copy a text made from `old` replaces when nothing is remembered: the one that
        holds `old`, else the note itself while home has it as the base does."""
        same = self.home.texts.get(note) == self.home.base.get(note)
        return self.home.holder(note, old) or (note if same else None)

    # -- the log

    def differing(self, old: str | None, new: str | None) -> list[str]:
        """The notes two commits differ in, those the newer one lacks first, so that a
        folder's place is free before a file takes it."""
        before, after = self.clone.texts(old), self.clone.texts(new)
        others = self.clone.others(new)
        return sorted((note for note in before.keys() | after.keys()
                       if before.get(note) != after.get(note) and note not in others),
                      key=lambda note: (note in after, note))

    def read_lines(self) -> None:
        lines = self.look.lines
        position = 0
        while position < len(lines):
            line = lines[position]
            if line.kind == "own" and line.step == "start":
                self.end_rebase()
                self.rebase = {"before": line.old, "onto": line.new, "tip": line.new}
            if self.rebase is None:
                self.read_one(line)
                position += 1
                continue
            position = self.read_rebase(lines, position)
        if self.rebase is not None and not self.look.in_rebase:
            self.end_rebase()

    def read_rebase(self, lines: tuple[Line, ...], first: int) -> int:
        """Read the open rebase's lines from `first` on; returns where the others go on."""
        rebase = dict(self.rebase)
        after, last_own, ended = first, first - 1, False
        for position in range(first, len(lines)):
            line = lines[position]
            if line.kind == "own":
                if line.step == "start" and position > first:
                    break
                last_own = position
                rebase["tip"] = line.new
                if line.step in ("finish", "abort"):
                    ended = True
                    break
            after = position + 1
        if ended:
            after = last_own + 1
            self.see(lines[first:after])
            self.rebase = None
            # An abort ends at the commit before the start, so it made no text.
            self.merged([rebase["before"], rebase["onto"]], rebase["tip"])
            return after
        self.rebase = rebase
        if after == len(lines) and self.look.in_rebase:
            self.see(lines[first:after])
            return after
        # It was quit: it ended at its last own line.
        self.see(lines[first:last_own + 1])
        self.end_rebase()
        return last_own + 1

    def end_rebase(self) -> None:
        if self.rebase is not None:
            rebase, self.rebase = self.rebase, None
            self.sources.append(rebase["tip"])
            self.merged([rebase["before"], rebase["onto"]], rebase["tip"])

    def see(self, lines: Iterable[Line]) -> None:
        """Take what git put into the files by these lines as git's."""
        for line in lines:
            if line.kind == "loose":
                self.loose = True
            if line.kind != "commit" and (line.old != line.new or line.kind != "move"):
                self.sources.append(line.new)

    def read_one(self, line: Line) -> None:
        self.see((line,))
        if line.kind == "commit":
            before = self.clone.texts(line.old)
            for note in self.differing(line.old, line.new):
                text = self.clone.texts(line.new).get(note)
                if text in self.left_behind.get(note, ()):
                    continue
                self.touched.add(note)
                if not self.sent_before(note, text, line.new):
                    if self.held_before is not None:
                        self.copies[note] = self.made_from(note, before.get(note))
                    self.send(note, text)
        elif line.kind == "merge":
            self.merged(self.clone.parents(line.new), line.new)
        elif line.kind in ("move", "own"):
            for note in self.differing(line.old, line.new):
                self.moved(note, line.new)
        elif is_commit(line.old) and is_commit(line.new):
            differing = self.differing(line.old, line.new)
            before = self.clone.texts(line.old)
            for note in differing:
                states = self.left_behind.setdefault(note, [])
                if before.get(note) not in states:
                    states.append(before.get(note))
            for note in {*differing, *self.was.differs}:
                text = self.clone.texts(line.new).get(note)
                if self.copy_with(note, text, line.new) != self.copy_of(note):
                    self.copies[note] = None

    def moved(self, note: str, commit: str | None) -> None:
        self.copies[note] = self.copy_with(note, self.clone.texts(commit).get(note), commit)

    def merged(self, parents: list[str], result: str) -> None:
        """Send home each text a merge or a rebase made, onto the copy that holds a
        parent's text."""
        sides = [self.clone.texts(parent) for parent in parents]
        for note in self.differing(parents[0] if parents else None, result):
            text = self.clone.texts(result).get(note)
            self.touched.add(note)
            if text is None or any(side.get(note) == text for side in sides[1:]):
                self.moved(note, result)
            elif not self.sent_before(note, text, result):
                found = [self.home.holder(note, side.get(note)) for side in sides]
                found = [copy for copy in found if copy is not None]
                if found:
                    self.copies[note] = note if note in found else found[0]
                else:
                    self.copies[note] = next(
                        (copy for side in sides[1:] if (copy := self.copy_with(
                            note, side.get(note), result)) is not None), None)
                self.send(note, text)

    # -- the files

    def is_gits(self, note: str, state: str | None) -> bool:
        """Whether something git did since the last look holds the note's state."""
        if state is not None:
            return (state in self.left_behind.get(note, ())
                    or any(self.clone.texts(commit).get(note) == state
                           for commit in self.sources))
        if self.look.left_lock or not self.look.has_log:
            return True
        return (any(note not in self.clone.texts(commit) for commit in self.sources)
                or any(self.stash_removed(stash, note)
                       for stash in (self.was.stash, self.look.stash) if stash))

    def stash_removed(self, stash: str, note: str) -> bool:
        if note in self.clone.texts(stash):
            return False
        return note in self.clone.texts(self.clone.parents(stash)[0])

    def run(self) -> tuple[Memory, bool]:
        look, was, clone = self.look, self.was, self.clone
        earlier = {**clone.texts(was.head), **was.differs}
        copies_before = dict(was.copies)
        texts_before = dict(self.home.texts)
        if look.has_log:
            self.read_lines()
        elif look.head != was.head:
            for note in self.differing(was.head, look.head):
                self.moved(note, look.head)
        by_log = self.home.texts != texts_before

        if look.has_log and look.log_end != look.head:
            self.sources.append(None)           # an orphan branch: no line says so
        if any(not is_commit(line.old) for line in look.lines):
            self.sources.append(None)
        self.sources += look.brings
        if look.stash != was.stash:
            self.loose = True
            self.sources.append(look.head)
        closed = self.note_command(earlier)
        if closed is not None:
            self.sources.append(look.head)

        # A file that can't be read for now leaves its note where the lines brought it.
        waiting = {*look.unmerged, *look.changing, *look.not_carried,
                   *(clone.others(look.head) - look.files.keys())}
        if look.left_lock:
            waiting |= {note for note, text in look.files.items() if text is None}
        committed = clone.texts(look.head)
        differs = dict(look.files)
        for note in waiting:
            differs.pop(note, None)
            if note in earlier or note in committed:
                differs[note] = (committed if note in self.touched else earlier).get(note)
        state = {**committed, **differs}
        for note in sorted((earlier.keys() | state.keys()) - waiting,
                           key=lambda note: (state.get(note) is not None, note)):
            self.judge_file(note, state.get(note), earlier.get(note), closed,
                            copies_before)
        remembered = replace(
            was, lines=look.line_count, last_line=look.last_line, head=look.head,
            differs=differs, stash=look.stash, rebase=self.rebase, command=self.command,
            left_behind=self.left_behind, deleted=self.deleted, made=self.made,
            copies={note: copy for note, copy in self.copies.items() if copy != note})
        return remembered, by_log

    def judge_file(self, note, state, earlier, closed, copies_before) -> None:
        if closed is not None and note in closed["had"]:
            before = closed["differs"].get(note, self.clone.texts(closed["last"]).get(note))
            if self.look.head == closed["head"] and state == before:
                self.undo(note, closed["had"][note])
                return
        if self.loose and state is not None and earlier is None and note in self.deleted:
            self.give_back(note)
            self.copies[note] = self.copy_with(note, state, self.look.head)
        if state == earlier and note not in self.touched:
            self.copies[note] = copies_before.get(note, note)
        elif self.is_gits(note, state):
            if state is not None:
                self.copies[note] = self.copy_with(note, state, self.look.head)
        else:
            if self.command is not None and note not in self.command["had"]:
                self.command["had"][note] = {
                    "texts": {path: self.home.texts[path] for path in self.home.family(note)},
                    "copy": copies_before.get(note, note), "deleted": self.deleted.get(note)}
            self.send(note, state)

    # -- a command git stands open in

    def note_command(self, earlier) -> dict | None:
        """Keep the command git stands open in; returns the one that closed since the last
        look."""
        look, open_before = self.look, self.command
        if open_before is not None and look.in_merge and open_before["head"] != look.head:
            open_before = self.command = None       # another merge, begun since
        if not look.in_command:
            self.command = None
            return open_before
        if open_before is None:
            head = self.rebase["before"] if self.rebase else look.head
            self.command = {"head": head, "last": self.was.head,
                            "differs": dict(self.was.differs), "had": {}}
        else:
            self.command = {**open_before, "had": dict(open_before["had"])}
        return None

    def undo(self, note: str, had: dict) -> None:
        for path in self.home.family(note):
            del self.home.texts[path]
        self.home.texts.update(had["texts"])
        self.copies[note] = had["copy"]
        self.deleted.pop(note, None)
        if had["deleted"] is not None:
            self.deleted[note] = had["deleted"]


__all__ = ["INDEX_STILL_S", "LEFT_LOCK_S", "NOTES_DIR", "Clone", "Home", "Line", "Look",
           "Memory", "NotCounted", "OtherClone", "base_commit", "copied_from", "is_commit",
           "judge", "read_line", "read_look", "store_files"]
