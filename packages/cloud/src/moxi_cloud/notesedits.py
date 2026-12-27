"""What a session wrote under a notes clone's `notes/` folder, and what of it goes home.

`read_look` reads a clone once: HEAD and the new lines of its log, the state of each note's
file, the stash, and the commands git stands open in. It changes nothing in the clone but
git's object store, which gets the notes' texts, and it raises `NotCounted` when a git
command or a removal may be running, because the files are then half git's work.

`judge` compares a look with what the watcher remembers of the clone (`Memory`) and changes
`Home`, the texts the watcher saves. Its rule: a text nobody has seen goes home, whoever
brought it. A state home has been past, an older text or no file, goes home only with proof
that the session's hand made it: a look since which HEAD, its log, the stash and git's open
commands show nothing but commits. What home gave up on that proof it gets back when the
hand's change is taken back in the clone. A commit only brings new texts, and never one over
an edit it left out; whether a note goes back or away is judged by its file.

A text replaces only a copy that holds a text it was made from. Otherwise it goes beside,
as `<stem>.copy-<n>.<ext>`, a second copy. The hand writes on what the file has, a commit
takes the file, and git joins a change to the text that stands there. So a commit has in it
what is on its line: its ancestors, and what an amend or a rebase replaced by one of them.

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
#: What the name of a watcher's branch begins with, before the session's id.
BRANCH_PREFIX = "notes-cloud/"
#: A look counts once the index was last written this long before it.
INDEX_STILL_S = 1.0
#: An index lock this old is a left one: no git command runs behind it.
LEFT_LOCK_S = 120.0
#: How long one git call of a look may take, in seconds.
READ_TIMEOUT_S = 60.0
#: The files in a git folder that show a command git stands open in. A squash merge's
#: message is one of them: what it staged waits for a commit.
_SQUASHED = "SQUASH_MSG"
_REVERTING = "REVERT_HEAD"
_REBASE_DIRS = ("rebase-merge", "rebase-apply")
#: The file in which each kind of rebase counts its steps.
_STEP_COUNTS = {"rebase-merge": "msgnum", "rebase-apply": "next"}
_OPEN = ("MERGE_HEAD", "CHERRY_PICK_HEAD", *_REBASE_DIRS, _SQUASHED)
#: Where git keeps the stash entry it made itself of open edits.
_AUTOSTASHES = ("MERGE_AUTOSTASH", *(f"{name}/autostash" for name in _REBASE_DIRS))
#: Where an open command keeps the commit HEAD stood on before it.
_STOOD_ON = (*(f"{name}/orig-head" for name in _REBASE_DIRS), "sequencer/head")
_UNMERGED = frozenset(("DD", "AU", "UD", "UA", "DU", "AA", "UU"))
#: In place of a text's hash: what git left in the file can't be known.
_UNKNOWN = "unknown"
#: What a log line's message begins with, before its first colon, for a commit that is no
#: trace of git's own.
_QUIET_COMMITS = frozenset(("commit", "commit (amend)", "revert"))
_PICK_WORDS = frozenset(("cherry-pick", "revert", "am"))
_MOVE_WORDS = frozenset(("checkout", "clone", "merge", "pull"))
_STEP = re.compile(r" \((start|pick|continue|finish|abort|reword|edit|squash|fixup|reset|merge"
                   r"|exec|break|label|skip)\)(?::|$)")
#: The steps that may put a commit in the place of the one before it.
_JOINING = frozenset(("fixup", "squash", "continue"))
_COMMIT_ID = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
_LEFT_DETACHED = re.compile(r"checkout: moving from [0-9a-f]{40,64} to ")
_COPY = r"\.copy-[0-9]+"
#: What origin's branches hold and ever held, by a clone's common git folder: what it was
#: read from, and each note with each text. Reading it takes git a while.
_ORIGIN_TEXTS: dict[str, tuple[tuple, frozenset[tuple[str, str]]]] = {}


class NotCounted(Exception):
    """A look that doesn't count, with why. The next one is taken as if it hadn't been."""


class OtherClone(Exception):
    """The clone's log no longer holds the last line read: this is another clone."""


# -- the log ------------------------------------------------------------------------------

@dataclass(frozen=True)
class Line:
    """One line of HEAD's log. A side is None where there is no commit. The kinds:

    - `commit`: a commit made from the files;
    - `pick`: a commit git made itself, by a cherry-pick, a revert or `am`;
    - `rebase`: a rebase's own line, with its `step`;
    - `renamed`: one of the two lines a renamed branch gets;
    - `move`: git moved to another commit and left edited files alone;
    - `loose`: any other. Its files may be git's or may have stayed as they were."""

    old: str | None
    new: str | None
    said: str
    kind: str
    step: str = ""
    loose: bool = False
    #: A rebase of the very branch it began on: a finished one, or one that went on from where
    #: the last look saw it stopped.
    same_branch: bool = False

    @property
    def made_commit(self) -> bool:
        return self.kind in ("commit", "pick")

    @property
    def amends(self) -> bool:
        return self.said.startswith("commit (amend):") and not self.stays

    @property
    def stays(self) -> bool:
        return self.old == self.new

    @property
    def left_detached(self) -> bool:
        """Whether git left a detached HEAD here. It then names the commit it left, whole."""
        return _LEFT_DETACHED.match(self.said) is not None


def _sha(raw: str) -> str | None:
    """A commit or blob id, None for the zeros git writes for none."""
    return raw if raw.strip("0") else None


def read_line(raw: bytes) -> Line:
    meta, _, message = raw.decode("utf-8", "replace").partition("\t")
    old, new = map(_sha, meta.split()[:2])
    head, colon, _ = message.partition(":")
    word = head.split(" ")[0]
    if colon and word == "commit":
        return Line(old, new, message, "commit")
    if colon and word in _PICK_WORDS:
        return Line(old, new, message, "pick")
    step = _STEP.search(message)
    if step:
        return Line(old, new, message, "rebase", step[1])
    if message.startswith("Branch: renamed "):
        return Line(old, new, message, "renamed")
    if word in _MOVE_WORDS:
        return Line(old, new, message, "move")
    return Line(old, new, message, "loose", loose=True)


def _follow(commit: str | None, joined: dict[str, str]) -> str | None:
    """The commit that `commit` ended in, through each one that `joined` it."""
    left = dict(joined)
    while commit in left:
        commit = left.pop(commit)
    return commit


def _digest(line: bytes) -> str:
    return hashlib.sha256(line).hexdigest()


def _lines(names: Iterable[str]) -> bytes:
    return "".join(f"{name}\n" for name in names).encode("ascii")


def _first_word(path: Path) -> str | None:
    """What a file in a git folder that names a commit or a branch says."""
    try:
        return (path.read_text(encoding="utf-8", errors="surrogateescape").split() or [None])[0]
    except OSError:
        return None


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
        self._fixed: dict[str, str | None] = {}
        self._parents: dict[str, list[str]] = {}
        self._replaced: dict[str, set[str]] = {}
        self._origin_tips: list[str] | None = None

    def read(self, *args: str, stdin_data: bytes | None = None) -> bytes:
        """git's output; a git that fails or can't run is a look that doesn't count."""
        ran = git.run_bytes(list(args), cwd=self.path, stdin_data=stdin_data,
                            timeout_s=READ_TIMEOUT_S)
        if not ran.ok:
            raise NotCounted(f"git {args[0]} failed ({ran.line()})")
        return ran.out

    def commit(self, ref: str) -> str | None:
        """The commit `ref` names, or None when it names none. git says that with 1."""
        ran = git.run(["rev-parse", "-q", "--verify", f"{ref}^{{commit}}"], cwd=self.path)
        if ran.code not in (0, 1):
            raise NotCounted(ran.line())
        return ran.out or None

    def _parent(self, commit: str, number: int = 1) -> str | None:
        """A parent of `commit`, None when it or the commit isn't there."""
        name = f"{commit}^{number}"
        if name not in self._fixed:
            self._fixed[name] = self.commit(name)
        return self._fixed[name]

    def _tree(self, commit: str | None) -> tuple[dict[str, str], frozenset[str]]:
        if commit is None:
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
        """The notes in `commit`: path to blob id. None holds none."""
        return self._tree(commit)[0]

    def others(self, commit: str | None) -> frozenset[str]:
        """The links and nested repositories under `notes/` in `commit`."""
        return self._tree(commit)[1]

    def parents(self, commit: str) -> list[str]:
        if commit not in self._parents:
            out = self.read("rev-list", "--parents", "-n1", commit, "--").decode("ascii")
            self._parents[commit] = out.split()[1:]
        return self._parents[commit]

    def is_ancestor(self, older: str | None, newer: str | None) -> bool:
        if older is None or newer is None:
            return False
        ran = git.run(["merge-base", "--is-ancestor", older, newer], cwd=self.path)
        if ran.code is None:
            raise NotCounted(ran.line())
        return ran.ok

    def is_on_line(self, older: str | None, newer: str | None) -> bool:
        """Whether `older` is on the line of the commit `newer`: one of its ancestors, or a
        commit that an amend or a rebase of a branch replaced by one on the line, or an
        ancestor of that. What `older` has is then in `newer`."""
        if older is None or newer is None:
            return False
        return self.is_ancestor(older, newer) or older in self._read_replaced(newer)

    def _read_replaced(self, newer: str) -> set[str]:
        """The commits on the line of `newer` that aren't its ancestors."""
        if newer in self._replaced:
            return self._replaced[newer]
        pairs = {(line.old, line.new) for line in map(read_line, self.log_lines() or ())
                 if line.amends or self.is_joined(line)}
        pairs |= {(line.old, line.new) for branch in self.branches()
                  for line in self._ref_log(branch) if line.step == "finish"}
        pairs = {pair for pair in pairs if None not in pair}
        # One call for all of them: a branch amended often has many. What it doesn't name is
        # an ancestor of `newer`.
        parents = {}
        if pairs:
            for row in self.read("rev-list", "--ignore-missing", "--parents", "--stdin",
                                 stdin_data=_lines([*{side for pair in pairs for side in pair},
                                                    f"^{newer}"])).decode("ascii").splitlines():
                commit, *parents[commit] = row.split()
        found: set[str] = set()
        while on_line := {pair for pair in pairs if pair[1] in found or pair[1] not in parents}:
            pairs -= on_line
            todo = [old for old, _ in on_line]
            while todo:
                commit = todo.pop()
                if commit in parents and commit not in found:
                    found.add(commit)
                    todo += parents[commit]
        self._replaced[newer] = found
        return found

    def changes(self, commit: str | None, note: str) -> bool:
        """Whether `commit` changes `note`: its text there isn't its parent's."""
        return commit is not None and (
            self.texts(commit).get(note) != self.texts(self._parent(commit)).get(note))

    def is_joined(self, line: Line) -> bool:
        """Whether a rebase's `line` replaced the commit before it: by a fixup, a squash or
        what was staged where it had stopped for an edit."""
        if line.step not in _JOINING or None in (line.old, line.new) or line.stays:
            return False
        parents = self.parents(line.old)
        return bool(parents) and parents == self.parents(line.new)

    def branches(self) -> dict[str, str]:
        """The session's branches in this clone: whole name to the commit each stands on. The
        watcher's own has all of home, so it says nothing about what the session kept."""
        rows = os.fsdecode(self.read("for-each-ref", "--format=%(refname) %(objectname)",
                                     "refs/heads")).split("\n")[:-1]
        return dict(row.split(" ") for row in rows
                    if not row.startswith(f"refs/heads/{BRANCH_PREFIX}"))

    def ignores_case(self) -> bool:
        return git.run(["config", "--type=bool", "--get", "core.ignorecase"],
                       cwd=self.path).out == "true"

    def is_listed(self) -> bool:
        """Whether the work tree's `.git` is there and git still lists it."""
        if not os.path.lexists(self.path / ".git"):
            return False
        ran = git.run(["worktree", "list", "--porcelain"], cwd=self.common_dir)
        here = os.path.realpath(self.path)
        return ran.ok and any(os.path.realpath(line.removeprefix("worktree ")) == here
                              for line in ran.out.splitlines()
                              if line.startswith("worktree "))

    def log_lines(self) -> list[bytes] | None:
        """The lines of HEAD's log, or None when the clone keeps none."""
        try:
            raw = self.log.read_bytes()
        except OSError:
            return None
        if not raw:
            return None
        if not raw.endswith(b"\n"):
            raise NotCounted("git is writing its log")
        return raw.splitlines()

    def _ref_log(self, ref: str) -> list[Line]:
        """The lines of a branch's or the stash's own log, the newest first."""
        try:
            raw = (self.common_dir / "logs" / ref).read_bytes()
        except OSError:
            return []
        return [read_line(line) for line in reversed(raw.splitlines())]

    # -- the stash

    def stash_entries(self) -> tuple[str, ...]:
        """The stash's entries, the oldest first, and then git's own of open edits."""
        own = [_first_word(self.git_dir / name) for name in _AUTOSTASHES]
        return tuple(filter(None, [
            *(line.new for line in reversed(self._ref_log("refs/stash"))), *own]))

    def stashed(self, entry: str) -> tuple[dict[str, str], dict[str, str], str | None]:
        """A stash entry's notes, those of the commit it was made on, and that commit."""
        stood = self._parent(entry)
        return self.texts(entry) if stood else {}, self.texts(stood), stood

    def stash_holds(self, entry: str, note: str) -> bool:
        """Whether a stash entry holds a change of its own of `note`. Its third parent is
        what it took along of files git doesn't track."""
        texts, before, _ = self.stashed(entry)
        return (texts.get(note) != before.get(note)
                or note in self.texts(self._parent(entry, 3)))

    def stash_text(self, entry: str, note: str) -> str | None:
        """The text a stash entry has of `note`, also of one git doesn't track."""
        untracked = self.texts(self._parent(entry, 3))
        return untracked[note] if note in untracked else self.texts(entry).get(note)

    # -- history

    def origin_tips(self, base: str) -> list[str]:
        """The commits origin's branches stood on as origin had them, and `base`. Where a
        branch's own log ends with pushes from here, that is the commit before them."""
        if self._origin_tips is None:
            tips = {base}
            for row in self.read("for-each-ref", "--format=%(objectname) %(refname) %(symref)",
                                 "refs/remotes/origin").splitlines():
                tip, ref, *alias = os.fsdecode(row).split(" ")
                if any(alias):
                    continue            # another name of a branch that has its own row
                for line in self._ref_log(ref):
                    tip = line.new
                    if line.said != "update by push":
                        break
                    tip = line.old
                if tip and self.commit(tip):
                    tips.add(tip)
            self._origin_tips = sorted(tips)
        return self._origin_tips

    def origin_texts(self, base: str) -> frozenset[tuple[str, str]]:
        """Each note with each text origin's branches or `base` hold or ever held there."""
        try:
            shallow = (self.common_dir / "shallow").read_bytes()
        except OSError:
            shallow = b""
        tips, key = self.origin_tips(base), str(self.common_dir)
        source = (tuple(tips), shallow)
        if _ORIGIN_TEXTS.get(key, (None,))[0] != source:
            _ORIGIN_TEXTS[key] = source, frozenset(
                (note, text) for note, text in self._changes(tips, NOTES_DIR) if text)
        return _ORIGIN_TEXTS[key][1]

    def _changes(self, commits: list[str], pathspec: str) -> list[tuple[str, str | None]]:
        """Each text the commits of `commits`' history gave a path, None for no file, in
        the order of `git log --topo-order`. A merge gives what none of its parents has."""
        raw = self.read("log", "--topo-order", "--full-history", "-c", "--raw", "--root", "-z",
                        "--no-abbrev", "--no-renames", "--no-follow", "--no-show-signature",
                        "--format=", "--stdin", "--", pathspec,
                        stdin_data=_lines(commits)).split(b"\0")
        out = []
        for position, meta in enumerate(raw):
            if meta.lstrip(b"\n").startswith(b":"):
                blob = meta.split(b" ")[-2].decode("ascii")
                out.append((os.fsdecode(raw[position + 1]), _sha(blob)))
        return out

    def brought(self, base: str, tip: str) -> set[tuple[str, str]]:
        """Each note with each text a commit after `base`, up to `tip`, gave it."""
        return {(note, text) for note, text in self._changes([tip, f"^{base}"], NOTES_DIR)
                if text}

    def history(self, commit: str, note: str) -> set[str]:
        """The texts `note` had up to `commit`, read back from there. It goes on from the
        first time each text stood there, so what one was put back over isn't in it, and it
        ends where the note was deleted."""
        texts = [text for _, text in self._changes([commit], f":(literal){note}")]
        if None in texts:
            texts = texts[:texts.index(None)]
        now, out = self.texts(commit).get(note), set()
        position = texts.index(now) if now in texts else 0
        while position < len(texts):
            out.add(texts[position])
            position = len(texts) - texts[::-1].index(texts[position])
        return out

    def new_commits(self, tips: list[str], base: str) -> list[str]:
        """The commits `tips` reach that origin's branches don't, parents first."""
        without = [f"^{tip}" for tip in self.origin_tips(base)]
        return self.read("rev-list", "--reverse", "--topo-order", "--stdin",
                         stdin_data=_lines([*tips, *without])).decode("ascii").split()

    def last_change(self, tip: str, note: str) -> str | None:
        """The commit up to `tip` that gave `note` the state it has there."""
        raw = self.read("rev-list", "-1", tip, "--", f":(literal){note}")
        return raw.decode("ascii").strip() or None

    def old_tip(self, finish: Line) -> str | None:
        """The commit a finished rebase's own branch stood on, by that branch's log."""
        ref = finish.said.rpartition("returning to ")[2].strip()
        if not ref.startswith("refs/heads/"):
            return None
        return next((line.old for line in self._ref_log(ref)
                     if line.step == "finish" and line.new == finish.new), None)


def base_commit(clone: Clone, default_ref: str) -> str:
    """Where the watcher's branch starts: the merge base of the default branch and the
    commit the clone stood on before the session's first commit; where there is none, the
    default branch's tip. A git that can't say which raises `NotCounted`."""
    stood: str | None = "HEAD"
    for raw in clone.log_lines() or ():
        line = read_line(raw)
        if line.made_commit:
            stood = line.old
            break
    tip = clone.commit(default_ref)
    if tip is None:
        raise NotCounted(f"it has no {default_ref}")
    if stood := clone.commit(stood) if stood else None:
        ran = git.run(["merge-base", stood, tip], cwd=clone.path)
        if ran.ok:
            return ran.out.split()[0]
        if ran.code != 1:
            raise NotCounted(f"git merge-base failed ({ran.line()})")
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
    #: The branch HEAD was on, or the one an open rebase moves.
    branch: str | None = None
    #: Each note whose state wasn't HEAD's: path to blob id, None for an absent file.
    differs: dict[str, str | None] = field(default_factory=dict)
    is_first: bool = True
    #: The memory before this one was lost, so the next look has no proof of anything.
    is_recovered: bool = False
    #: The commit HEAD's log begins at, whose texts are known.
    began: str | None = None
    #: The known texts that aren't origin's: per note those a look read, and after a loss
    #: every one the watcher's branch ever held there.
    seen: dict[str, list[str]] = field(default_factory=dict)
    commits_read: list[str] = field(default_factory=list)
    stash: list[str] = field(default_factory=list)
    opens: list[str] = field(default_factory=list)
    #: An open rebase: `before`, HEAD before it, until a look has read that; `tips`, the
    #: commits its lines brought; `own`, how many of them up to its last own line; `left`,
    #: the commit it stands at while a checkout has HEAD elsewhere; and `at`, the number of
    #: the step it stood at.
    rebase: dict | None = None
    #: The command git stands open in: `head`, HEAD before it; the notes before it, as the
    #: commit `last` and what `differs` from it; `had`, per note home's copies and what
    #: home had given up before the first change since; `brought`, per note the texts new
    #: since; `elsewhere`, those written while HEAD had left its rebase; `read`, how many
    #: commits had been read before; `apart`, the notes whose change at the last look was in
    #: the file alone, in a rebase only those HEAD doesn't have; and `brings`, the commit a
    #: merge and the one a pick brings.
    command: dict | None = None
    #: What home gave up for the hand's older text or deletion, per note: the `copy`, the
    #: `texts` it had, in order, what the hand `put` there last, and per text how many
    #: commits had been read `before` the look that gave it up.
    given_up: dict[str, dict] = field(default_factory=dict)
    #: What home got back as a stash was made, per note: the stash's `entries`, the `text`
    #: and what was `given_up`.
    given_back: dict[str, dict] = field(default_factory=dict)
    #: The older texts and absent files that had no proof, for as long as they stand.
    refused: dict[str, str | None] = field(default_factory=dict)
    #: Notes that couldn't be read at a look that wasn't quiet.
    unread: list[str] = field(default_factory=list)
    #: Per note that waited at the last look, the text git had put into its file.
    waited: dict[str, str | None] = field(default_factory=dict)
    #: Per stash entry, for the notes it holds: the texts it was made from, as the look that
    #: first saw it found them.
    stash_from: dict[str, dict[str, list[str]]] = field(default_factory=dict)
    #: Where a clash stood at the last look with no command open, as a stash pop leaves it:
    #: per note, also of those that didn't clash, the text git was merging into HEAD's and
    #: what that was made from.
    popping: dict[str, list[str]] = field(default_factory=dict)
    #: Notes written on a branch that has no commit yet.
    unborn: list[str] = field(default_factory=list)
    #: Notes a sparse checkout hid.
    hidden: list[str] = field(default_factory=list)
    #: The second copies made.
    made: list[str] = field(default_factory=list)

    @classmethod
    def first(cls, clone: Clone, base: str) -> Memory:
        """Of a clone never looked at: what it held where HEAD's log begins."""
        raw = clone.log_lines()
        if raw is None:
            return cls(base=base, head=base, began=base)
        line = read_line(raw[0])
        if line.old or line.made_commit:
            return cls(base=base, head=line.old, began=line.old)
        return cls(base=base, lines=1, last_line=_digest(raw[0]), head=line.new,
                   began=line.new)

    @classmethod
    def recovered(cls, clone: Clone, base: str, tip: str | None,
                  home: Iterable[str]) -> Memory:
        """Of a clone whose memory was lost: `tip` is the last commit of the watcher's
        branch, and `home` the notes home has."""
        seen: dict[str, list[str]] = {}
        for path, text in clone.brought(base, tip) if tip else ():
            for note in {path, copied_from(path)}:
                seen.setdefault(note, []).append(text)
        known = clone.texts(base)
        return replace(cls.first(clone, base), is_recovered=True, began=None, seen=seen,
                       made=sorted(path for path in home
                                   if path not in known and copied_from(path) != path))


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
    is_detached: bool
    #: The branch HEAD is on, by its whole name, or the one an open rebase moves when it ends.
    branch: str | None
    #: The log's new lines, how many it has in all and its last one's hash; `has_log` is
    #: False for a clone that keeps none.
    lines: tuple[Line, ...]
    line_count: int
    last_line: str
    has_log: bool
    stash: tuple[str, ...]
    #: Each note's state: the blob id of its file's text, None where there is no file.
    states: dict[str, str | None]
    #: Notes that aren't in `states`: with git's conflict markers in them or unmerged with no
    #: file, written while they were read, and links and nested repositories.
    unmerged: tuple[str, ...]
    changing: tuple[str, ...]
    not_carried: tuple[str, ...]
    #: Notes that keep their earlier state: the above, and what a left lock says nothing of.
    waits: frozenset[str]
    #: Notes git ignores that home doesn't have.
    ignored: tuple[str, ...]
    #: Notes a sparse checkout hides, which have their index entry's text in `states`.
    hidden: frozenset[str]
    #: Notes whose index entry is assume-unchanged, skip-worktree or unmerged.
    marked: frozenset[str]
    #: Per note in a clash, settled in its file or not, the text git was merging into HEAD's;
    #: None where that side had deleted it.
    merging: dict[str, str | None]
    #: Notes whose file isn't what the index has. One git left there in a clash isn't among them.
    unstaged: frozenset[str]
    #: Notes with a change in the file alone, or untracked: git's index has HEAD's text, or none.
    apart: frozenset[str]
    #: The commands git stands open in, and whether one can be aborted.
    opens: frozenset[str]
    in_command: bool
    #: The commit an open command keeps as the one before it.
    stood_on: str | None
    in_rebase: bool
    #: The branch HEAD itself is on, and the old tip of the one an open rebase moves.
    head_branch: str | None
    moved_from: str | None
    #: The number of the step an open rebase stands at, by its own count.
    rebase_step: str | None
    #: The commits an open merge or rebase brings.
    brings: tuple[str, ...]
    #: The commits an open rebase has yet to replay.
    to_replay: tuple[str, ...]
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


def _read_log(clone: Clone, memory: Memory) -> list[bytes] | None:
    raw = clone.log_lines()
    if memory.lines and (len(raw or ()) < memory.lines
                         or _digest(raw[memory.lines - 1]) != memory.last_line):
        raise OtherClone(str(clone.path))
    return raw


def check_same_clone(clone: Clone, memory: Memory) -> None:
    """Raise `OtherClone` when the log isn't the one `memory` read."""
    _read_log(clone, memory)


def read_look(clone: Clone, memory: Memory, home: Iterable[str]) -> Look:
    """Read `clone` once; `home` names the notes home has. Raises `NotCounted` when the
    reading can't be trusted and `OtherClone` when the log isn't the one `memory` read."""
    now = time.time()
    lock, before = _marks(clone)
    left_lock = lock is not None and now - lock >= LEFT_LOCK_S
    if lock is not None and not left_lock:
        raise NotCounted("a git command is running")
    index = before[3]
    if index is not None and 0 <= now - index[0] / 1e9 < INDEX_STILL_S:
        raise NotCounted("a git command has just run")
    raw_lines = _read_log(clone, memory)
    has_log = raw_lines is not None
    raw_lines = raw_lines or []
    head = before[1]
    there = {name for name in (*_OPEN, _REVERTING) if os.path.lexists(clone.git_dir / name)}
    rebase_dir = next((name for name in _REBASE_DIRS if name in there), None)
    stood_on = next(filter(None, (_first_word(clone.git_dir / name) for name in _STOOD_ON)), None)
    if stood_on is None and "rebase-apply" in there:
        stood_on = clone.commit("ORIG_HEAD")
    brings = [clone.commit(name) for name, is_open in
              (("MERGE_HEAD", "MERGE_HEAD" in there), ("REBASE_HEAD", rebase_dir)) if is_open]
    at = (before[0] or b"").decode("utf-8", "surrogateescape").strip()
    branch = head_branch = at.removeprefix("ref:").strip() if at.startswith("ref:") else None
    if rebase_dir:
        branch = _first_word(clone.git_dir / rebase_dir / "head-name") or branch
    files = _read_files(clone, head, {*home, *memory.differs, *clone.texts(memory.head)},
                        clone.others(head) - clone.others(memory.base), left_lock=left_lock)
    look = Look(
        head=head, is_detached=not at.startswith("ref:"), branch=branch,
        lines=tuple(map(read_line, raw_lines[memory.lines:])),
        line_count=len(raw_lines), last_line=_digest(raw_lines[-1]) if raw_lines else "",
        has_log=has_log, stash=clone.stash_entries(), opens=frozenset(there - {_REVERTING}),
        in_command=bool(there - {_SQUASHED}), stood_on=stood_on,
        in_rebase=rebase_dir is not None, head_branch=head_branch,
        moved_from=rebase_dir and _first_word(clone.git_dir / rebase_dir / "orig-head"),
        rebase_step=rebase_dir and _first_word(
            clone.git_dir / rebase_dir / _STEP_COUNTS[rebase_dir]),
        brings=tuple(filter(None, brings)), to_replay=_read_todo(clone) if rebase_dir else (),
        left_lock=left_lock, **files)
    if _marks(clone) != (lock, before):
        raise NotCounted("a git command ran meanwhile")
    if None in look.states.values() and not clone.is_listed():
        raise NotCounted("the work tree is being removed")
    return look


def _read_todo(clone: Clone) -> tuple[str, ...]:
    """The commits on the list of what an open rebase has yet to do."""
    try:
        rows = (clone.git_dir / "rebase-merge/git-rebase-todo").read_text("utf-8", "replace")
    except OSError:
        return ()
    words = (word for row in rows.splitlines() if not row.startswith("#")
             for word in row.split()[1:3] if _COMMIT_ID.fullmatch(word))
    return tuple(words)


def _read_index(clone: Clone) -> tuple[dict[str, tuple[str, str]], dict[str, str | None]]:
    """The notes whose index entry isn't an ordinary one: git's letter for it and its text.
    And of each note in a clash, the text git was merging into HEAD's, if it had one."""
    out, merging = {}, {}
    for row in clone.read("ls-files", "-v", "-s", "-z", "--", NOTES_DIR).split(b"\0"):
        meta, _, path = row.partition(b"\t")
        if meta and not meta.startswith(b"H"):
            letter, _, blob, stage = meta.decode("ascii").split(" ")
            out[os.fsdecode(path)] = letter, blob
            if stage != "0":
                merging[os.fsdecode(path)] = blob if stage == "3" else None
    return out, merging


def _read_files(clone: Clone, head: str | None, known: set[str], linked: frozenset[str], *,
                left_lock: bool) -> dict:
    """What a `Look` says of the notes' files. git's status only saves reading: a note of
    `known` it doesn't name is read from the disk. `linked` are the links and nested
    repositories the session committed."""
    raw = clone.read("status", "--porcelain", "-z", "--no-renames", "--untracked-files=all",
                     "--ignored=traditional", "--ignore-submodules=none", "--", NOTES_DIR)
    codes: dict[str, str] = {}
    states: dict[str, str | None] = {}
    ignored, unmerged, changing, not_carried = set(), set(), set(), set(linked)
    links: dict[str, bool] = {}
    for row in filter(None, raw.split(b"\0")):
        code, path = row[:2].decode("ascii"), os.fsdecode(row[3:])
        if code == "!!":
            if path not in known and not path.endswith("/"):
                ignored.add(path)
        elif path.endswith("/") or not path.startswith(_PREFIX):
            not_carried.add(path.rstrip("/"))
        else:
            codes[path] = code
    committed, (marked, merging) = clone.texts(head), _read_index(clone)
    hidden = set()
    to_read: dict[str, os.stat_result] = {}
    for path in sorted(committed.keys() | codes.keys() | known):
        code = codes.get(path)
        if path in committed and code is None and path not in marked:
            states[path] = committed[path]
            continue
        if _below_link(clone.path, path, links):
            not_carried.add(path)
            continue
        try:
            found = os.lstat(clone.path / path)
        except OSError:
            found = None
        if found is not None and stat.S_ISDIR(found.st_mode):
            found = None
        if found is None and code in _UNMERGED:
            unmerged.add(path)
        elif found is None and marked.get(path, "H")[0] in ("S", "s"):
            states[path] = marked[path][1]
            hidden.add(path)
        elif found is None:
            states[path] = None
        elif not stat.S_ISREG(found.st_mode):
            not_carried.add(path)
        elif code in _UNMERGED and _has_markers(clone.path / path):
            unmerged.add(path)
        else:
            to_read[path] = found
    blobs = store_files(clone.path, list(to_read))
    for path, found in to_read.items():
        if blobs.get(path) is None or not _same_file(clone.path / path, found):
            changing.add(path)
        else:
            states[path] = blobs[path]
    waits = unmerged | changing | not_carried
    if left_lock:
        waits |= {path for path, text in states.items() if text is None}
    return {
        "states": {path: text for path, text in states.items() if path not in waits},
        "unmerged": tuple(sorted(unmerged)), "changing": tuple(sorted(changing)),
        "not_carried": tuple(sorted(not_carried)), "waits": frozenset(waits),
        "ignored": tuple(sorted(ignored)), "hidden": frozenset(hidden),
        "marked": frozenset(marked),
        "merging": merging,
        "unstaged": frozenset(path for path, code in codes.items()
                              if code[1] in "MD?" and code not in _UNMERGED),
        "apart": frozenset(path for path, code in codes.items() if code[0] in " ?")}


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

def judge(clone: Clone, look: Look, memory: Memory, home: Home) -> tuple[Memory, bool]:
    """Bring home what goes home since the last look. Changes `home.texts`, and returns what
    to remember and whether commits the log brought changed home."""
    return _Judge(clone, look, memory, home).run()


class _Judge:
    def __init__(self, clone: Clone, look: Look, memory: Memory, home: Home):
        self.clone, self.look, self.was, self.home = clone, look, memory, home
        self.head = clone.texts(look.head)
        #: Each note's state at the last look, and now.
        self.before = {**clone.texts(memory.head), **memory.differs}
        self.now = {**look.states, **{note: self.before.get(note) for note in look.waits}}
        self.seen = {note: list(texts) for note, texts in memory.seen.items()}
        self.commits_read = dict.fromkeys(memory.commits_read)
        self.read_before = len(memory.commits_read)
        #: What home had before this look.
        self.home_before = dict(home.texts)
        self.made = {path for path in memory.made if path in home.texts}
        self.given_up, self.given_back = dict(memory.given_up), dict(memory.given_back)
        self.refused = self._still_refused()
        self.unborn = set(memory.unborn)
        self.rebase = dict(memory.rebase) if memory.rebase else None
        self.command = self._open_command()
        self.stash_stood = look.stash == tuple(memory.stash)
        self.added = [entry for entry in look.stash if entry not in memory.stash]
        self.popped = [entry for entry in memory.stash if entry not in look.stash]
        self.is_quiet = (look.has_log and not memory.is_recovered and self.stash_stood
                         and self._only_commits())
        #: The log's new lines, an open or ended rebase as one line, and the commits they
        #: brought, each group with the old tip of the rebase that made it.
        self.steps: list[Line] = []
        self.tips: list[tuple[list[str], str | None]] = []
        #: The commit made from the files a rebase had stopped with at the last look.
        self.went_on_to: str | None = None
        #: Commits by hand inside a rebase, by the commit HEAD stood on then.
        self.within: dict[str, str | None] = {}
        #: An open rebase's lines in this look after its last own one.
        self.after_own: list[Line] = []
        #: The commits that a rebase made which this look saw aborted.
        self.in_aborted: list[str] = []
        #: The command that stood open at the last look.
        self.command_was = memory.command
        #: Each note with each text that commits of this look were the first to have.
        self.fresh: set[tuple[str, str]] = set()
        #: The notes that a commit of this look changed.
        self.touched: set[str] = set()
        #: Whether a change now is part of the open command.
        self.is_commands = True

    def run(self) -> tuple[Memory, bool]:
        look, was = self.look, self.was
        self._read_lines()
        #: What the stash's entries were made from, and what a pop that clashed was merging.
        self.stash_from = self._read_stash_from()
        self.popping = self._read_popping()
        self._undo_aborted()
        opening = self.command is not None and self.was.command is None
        # What was done before the command, in the look that first sees it open, isn't its.
        self.is_commands = not opening and not self._is_elsewhere()
        found = [text for tips, old in self.tips for text in self._read_commits(tips, old)]
        found += self._read_aborted()
        texts_before = dict(self.home.texts)
        self._send_commits(found)
        by_log = self.home.texts != texts_before
        if opening:
            stood = self.clone.texts(self.command["head"])
            self.command["differs"].update({note: stood.get(note) for note in self.touched})
        waits = look.waits | self._read_ignored()
        # Absent notes first, so that a folder's place is free before a file takes it.
        for note in sorted(self.now.keys() | self.before.keys() | self.touched,
                           key=lambda note: (self.now.get(note) is not None, note)):
            if note not in waits:
                self.is_commands = not self._is_elsewhere() and (
                    not opening or note not in look.unstaged)
                self._judge_file(note)
        # However a note was judged, the row names each whose file has a text home hasn't got.
        for note, state in self.now.items():
            if (state not in (None, self.home.texts.get(note)) and note not in waits
                    and not self.home.holder(note, state)):
                self.refused[note] = state
        unread = set() if self.is_quiet else (set(was.unread) & look.waits) | set(look.changing)
        return Memory(
            base=was.base, lines=look.line_count, last_line=look.last_line, head=look.head,
            branch=self._branch(),
            differs={note: state for note, state in self.now.items()
                     if state != self.head.get(note)},
            is_first=False, began=was.began, seen=self.seen,
            commits_read=list(self.commits_read), stash=list(look.stash),
            opens=sorted(look.opens), rebase=self.rebase, command=self.command,
            given_up=self.given_up, given_back=self.given_back, refused=self.refused,
            unread=sorted(unread), waited={note: self._put_by_git(note) for note in look.waits},
            stash_from=self.stash_from, popping=self.popping,
            unborn=[] if look.head else sorted(self.unborn), hidden=sorted(look.hidden),
            made=sorted(path for path in self.made if path in self.home.texts)), by_log

    def _read_ignored(self) -> set[str]:
        """Read the files of notes that home has from a commit of this look and that git
        ignores by now, so that the look didn't. Returns those that aren't read: a link, one
        that can't be read, and one home has nothing of, which git's ignoring keeps out."""
        top = self.clone.path
        there = {note for note in self.touched - self.now.keys()
                 if os.path.islink(top / note) or os.path.isfile(top / note)}
        plain = [note for note in sorted(there) if self.home.family(note)
                 and not os.path.islink(top / note) and not _below_link(top, note, {})]
        self.now.update(store_files(top, plain))
        return there - self.now.keys()

    def _put_by_git(self, note: str) -> str | None:
        """The text git had put into the file of a note that waits."""
        if note in self.look.unmerged:
            return self.head.get(note)
        return self._last(note) if self.is_quiet else None

    # -- what is known

    def _is_known(self, note: str, text: str) -> bool:
        return (text in self.seen.get(note, ())
                or self.clone.texts(self.was.began).get(note) == text
                or (note, text) in self.clone.origin_texts(self.was.base))

    def _note_seen(self, note: str, text: str) -> None:
        self.seen.setdefault(note, []).append(text)
        if self.command and self.is_commands:
            self.command["brought"].setdefault(note, []).append(text)

    def _still_refused(self) -> dict[str, str | None]:
        return {note: state for note, state in self.was.refused.items()
                if self.now.get(note) == state}

    # -- proof

    def _only_commits(self) -> bool:
        """Whether HEAD, its log and git's open commands show nothing but commits since the
        last look."""
        look, position = self.look, self.was.head
        if look.head is None or look.opens != frozenset(self.was.opens):
            return False
        for line in look.lines:
            if line.kind == "renamed":
                continue
            word = line.said.partition(":")[0]
            if line.old != position or not (
                    line.made_commit and word in _QUIET_COMMITS
                    or line.stays and word in ("checkout", "reset")):
                return False
            position = line.new
        return position == look.head

    def _has_proof(self, note: str, state: str | None) -> bool:
        """Whether the session's hand made a state home has been past."""
        look, was = self.look, self.was
        if not self.is_quiet or note in was.unread or note in self.refused:
            return False
        if state is None and (look.left_lock or was.is_first and note in self.head):
            return False
        if self._is_from_head(note, state):
            return False
        for entry in look.stash:            # the same as the last look's
            texts, before, _ = self.clone.stashed(entry)
            if texts.get(note) == state != before.get(note):
                return False
        return True

    def _is_from_head(self, note: str, state: str | None) -> bool:
        """Whether git may have put HEAD's own state of `note` back with no trace: by a reset to
        HEAD, on a detached HEAD also one this look has left again, by a `--skip` of a command
        that stops again at once, or by a merge that fails."""
        look = self.look
        unnoticed = (look.is_detached or look.opens - {_SQUASHED}
                     or any(line.left_detached for line in look.lines))
        return state == self.head.get(note) and bool(
            note in look.marked or unnoticed and note not in self.touched
            or any(line.loose and line.stays for line in look.lines))

    # -- the log

    def _read_lines(self) -> None:
        look, was = self.look, self.was
        lines = [line for line in look.lines if line.kind != "renamed"]
        # A rebase that stood open at the last look went on from there, so what was in the files
        # then is in what it made since. Its first commit was made from them.
        goes_on = self.rebase is not None and not any(
            line.loose or line.step == "start" for line in lines)
        if goes_on and lines and lines[0].old == was.head and (
                lines[0].step == "continue" or lines[0].kind == "commit"):
            self.went_on_to = lines[0].new
        for line in lines:
            if line.step == "start":
                self._quit_rebase()
                self.rebase = {"before": line.old, "tips": [line.new], "own": 1,
                               "left": None}
            elif self.rebase and not self._leaves_rebase(line):
                self._go_on_rebase(line)
            else:
                self._take_line(line)
        if not look.has_log and look.head != was.head:
            self.tips.append(([look.head], None))
        if look.in_rebase and self._is_elsewhere():
            self.rebase = {**self.rebase, "at": look.rebase_step}
        elif self.rebase and look.in_rebase:
            # Its commits are read once it is closed; until then only its files are.
            rebase, last = self.rebase, look.lines[-1] if look.lines else None
            old, new = rebase["before"] or was.head, rebase["tips"][-1]
            self.steps.append(Line(
                old, new, "", "rebase", step="open", loose=last is not None and last.loose,
                same_branch=goes_on and self.clone.is_on_line(old, new)))
            self.rebase = {**rebase, "before": None, "at": look.rebase_step}
        else:
            self._quit_rebase()
        for line in lines:
            if line.loose:
                break
            if line.kind == "commit" and line not in self.steps:
                self.within[line.new] = line.old

    def _leaves_rebase(self, line: Line) -> bool:
        """Whether `line` is no part of the open rebase: a checkout away from the commit it
        stands at, and what follows until HEAD is back there or the rebase goes on. What is done
        then is done as outside a rebase."""
        rebase = self.rebase
        if line.step:
            if self._is_elsewhere():        # it goes on from where HEAD is
                self.rebase = {**rebase, "left": None, "before": line.old}
            return False
        moves = line.said.startswith("checkout:") and not line.stays
        if not self._is_elsewhere():
            if not moves:
                return False
            self.rebase = {**rebase, "left": rebase["tips"][-1], "before": None}
        elif moves and line.new == rebase["left"]:
            self.rebase = {**rebase, "left": None, "before": line.new}
        return True

    def _is_elsewhere(self) -> bool:
        """Whether a rebase stands open and a checkout has HEAD elsewhere."""
        return self.rebase is not None and self.rebase["left"] is not None

    def _branch(self) -> str | None:
        """The branch HEAD is on, or the one an open rebase moves while HEAD is on its line."""
        return self.look.head_branch if self._is_elsewhere() else self.look.branch

    def _take_line(self, line: Line) -> None:
        self.steps.append(line)
        self.tips.append(([line.new], None))

    def _go_on_rebase(self, line: Line) -> None:
        rebase = self.rebase
        tips = [*rebase["tips"], line.new]
        self.after_own.append(line)
        self.rebase = {**rebase, "tips": tips, "own": len(tips) if line.step else rebase["own"]}
        if line.step:
            self.after_own = []
        if line.step not in ("finish", "abort"):
            return
        if line.step == "abort":
            # Without the old commits it went over as they were.
            self.in_aborted += [commit for commit in rebase["tips"][1:]
                                if not self.clone.is_ancestor(commit, line.new)]
        whole = replace(line, old=rebase["before"] or self.was.head)
        if line.step == "finish":
            old = self.clone.old_tip(line)
            self.tips.append((tips, old))
            whole = replace(whole, same_branch=old is not None and old == rebase["before"])
        self.steps.append(whole)
        self.rebase = None

    def _quit_rebase(self) -> None:
        """End a rebase that was quit: at its last own line, or where the last look left it.
        The lines after that are the session's. What it hadn't replayed yet isn't in its
        texts, so they don't replace its branch's."""
        if not self.rebase:
            return
        is_elsewhere = self._is_elsewhere()
        rebase, after, self.rebase, self.after_own = self.rebase, self.after_own, None, []
        if is_elsewhere:        # HEAD is on no line of it
            self.tips.append((rebase["tips"], None))
            return
        tips = rebase["tips"][:len(rebase["tips"]) - len(after)]
        self.steps.append(Line(rebase["before"] or self.was.head, tips[-1], "", "rebase",
                               step="quit"))
        self.tips.append((tips, None))
        for line in after:
            self._take_line(line)

    # -- what a file's text was made from

    def _last(self, note: str) -> str | None:
        """The text the file had at the last look, for what is written into it since."""
        if note in self.was.hidden or self.was.head is None and note not in self.was.unborn:
            return None
        return (self.was.waited[note] if note in self.was.waited else self.before.get(note))

    def _put_there(self, note: str, until: Line | None = None,
                   stood: str | None = None) -> str | None:
        """The text the file had after git's last move, or its last one before the line
        `until`, or when HEAD first `stood` on that commit. None when that can't be known. Git
        carries an open edit only between commits that have the same text of the note: over
        any other move a stash brought it."""
        text, position = self._last(note), self.was.head
        if until is None and self._is_untaken(note):
            text = self.clone.texts(position).get(note)     # what threw the edit away put it there
        for line in self.steps:
            if line.old != position:            # git moved with no line, to another commit
                text, position = self.clone.texts(line.old).get(note), line.old
            if line is until or stood is not None and position == stood:
                break
            position = line.new
            old, new = (self.clone.texts(side).get(note) for side in (line.old, line.new))
            if line.stays:
                if line.loose and self._is_added(note):
                    text = new
            elif line.loose:
                if text != new:                 # git may have put its text there, or not
                    text = self._either(note, text, line) or _UNKNOWN
            elif old != new and (text == old or line.kind in ("commit", "rebase")):
                text = new
            elif old != new and text is not None:
                text = _UNKNOWN
        if until is not None:
            if self._is_added(note, until):
                return self.clone.texts(until.old).get(note)
        elif stood is not None:
            if position != stood:
                return None
        elif self._is_added(note) or position != self.look.head:
            return self.head.get(note)
        return None if text == _UNKNOWN else text

    def _either(self, note: str, text: str | None, line: Line) -> str | None:
        """After a reset to another commit the file has the `text` it had or that commit's.
        Home's text that it was made from in both cases, None when that isn't one."""
        if text in (None, _UNKNOWN) or line.stays or not self.stash_stood:
            return None
        copies = [self._sources(note, [[had]], commit) for had, commit in (
            (text, line.old if text == self.clone.texts(line.old).get(note) else None),
            (self.clone.texts(line.new).get(note), line.new))]
        return self.home.texts[copies[0][0]] if copies[0] and copies[0] == copies[1] else None

    def _is_added(self, note: str, until: Line | None = None) -> bool:
        """Whether this look added a stash entry that holds a change of `note`; with `until`,
        one made before that commit's line."""
        return any(self.clone.stash_holds(entry, note) and (
            until is None or self.clone.is_ancestor(self.clone.stashed(entry)[2], until.old))
                   for entry in self.added)

    def _went_on(self, until: Line | None = None) -> bool:
        """Whether the branch only went on, up to the line `until`, so that the last look's
        text is in what stands there."""
        if not self.stash_stood:
            return False
        position = self.was.head
        for line in self.steps:
            if line.old != position:
                return False
            position = line.new
            if line is until:
                return True
            if not (line.made_commit or line.stays or line.same_branch
                    or line.kind == "move" and not line.said.startswith("checkout:")
                    and self.clone.is_ancestor(line.old, line.new)):
                return False
        return until is not None or position == self.look.head

    def _is_untaken(self, note: str) -> bool:
        """Whether the last look saw an open edit of `note` in a stopped rebase that has gone
        on or ended since, and no commit and no `--continue` took it. git begins no step over
        an open edit and doesn't end a rebase over one, so it was gone before that. A note git
        doesn't know is no such edit: a step leaves its file alone."""
        was = self.was
        if not was.rebase or self._last(note) == self.clone.texts(was.head).get(note):
            return False
        if was.command and note in was.command["apart"]:
            return False
        for line in self.look.lines:
            old, new = (self.clone.texts(side).get(note) for side in (line.old, line.new))
            if line.kind == "commit" and old != new:
                return False
            if line.step:       # a skipped fixup's line says `continue` too, but changes nothing
                return line.step != "abort" and (line.step != "continue" or old == new)
        # A `--skip` that stops again at once writes no line, but the rebase counts its steps.
        stood_at, stands_at = was.rebase.get("at"), self.look.rebase_step
        return None not in (stood_at, stands_at) and stood_at != stands_at

    def _read_stash_from(self) -> dict[str, dict[str, list[str]]]:
        """What each stash entry was made from. An entry takes the file as it is, so its text
        has in it what the file had when the entry was made, where the file shows that it took
        it (`_shows_taken`). An entry may hold a note's staged part alone, or be another work
        tree's. Of two new ones that hold a note nothing tells which took the file."""
        out = {entry: self.was.stash_from[entry] for entry in self.look.stash
               if entry in self.was.stash_from}
        clashing = self._find_clashing()
        for entry in self.added:
            texts, before, stood = self.clone.stashed(entry)
            if self._times_at(stood) > 1:       # which text it took isn't known then
                continue
            made_from = {}
            for note in sorted(texts.keys() | before.keys() | self.now.keys()):
                holders = [new for new in self.added if self.clone.stash_holds(new, note)]
                if holders != [entry] or self._is_committed_after(note, stood):
                    continue
                if entry != clashing and not self._shows_taken(entry, note):
                    continue
                had = [self._put_there(note, stood=stood),
                       *self._joined_by_pop(note, stood, stood)]
                own = (None, before.get(note), self.clone.stash_text(entry, note))
                if had := [text for text in dict.fromkeys(had) if text not in own]:
                    made_from[note] = had
            if made_from:
                out[entry] = made_from
        return out

    def _shows_taken(self, entry: str, note: str) -> bool:
        """Whether the file shows that `entry` took `note` out of it: git puts HEAD's text back
        then, and `git stash apply` the entry's. A merge, a pick or a rebase that has stopped
        since the last look shows it too, as a pop that clashes does: git begins none of them
        over an open edit, a merge and a pick where they change the note."""
        if self.now.get(note) in (self.head.get(note), self.clone.stash_text(entry, note)):
            return True
        if self.look.in_rebase and self.was.command is None:
            return note in self.head
        return self._is_begun_over(note)

    def _is_committed_after(self, note: str, stood: str | None) -> bool:
        """Whether a `git commit` of this look changed `note` after HEAD stood on `stood`. It
        can have taken what the file had, and leaves HEAD's text there as a stash does."""
        return any(line.kind == "commit" and not line.stays
                   and self.clone.texts(line.new).get(note) != self.clone.texts(line.old).get(note)
                   and not self.clone.is_ancestor(line.new, stood) for line in self.look.lines)

    def _times_at(self, commit: str | None) -> int:
        """How often HEAD came to stand on `commit` since the last look, whose place counts."""
        places = [self.was.head]
        for line in self.look.lines:
            places += [side for side in (line.old, line.new) if side != places[-1]]
        return places.count(commit)

    def _applied(self, note: str, text: str | None) -> list[str]:
        """For a text that a stash entry has: what that entry was made from. `git stash apply`
        leaves the entry there."""
        return [had for entry, made_from in self.stash_from.items() if note in made_from
                and self.clone.stash_text(entry, note) == text for had in made_from[note]]

    def _made_from(self, note: str) -> tuple[list[str | None], str | None]:
        """The texts the file's text was made from, and the commit it was made on."""
        if self._is_begun_over(note):
            put_there = self.head.get(note)
            texts = [put_there]
        else:
            put_there = self._put_there(note)
            is_in = self._went_on() and not self._is_untaken(note)
            texts = [self._last(note) if is_in else None, put_there]
        if note not in self.was.hidden:
            brings = [commit for commit in self.look.brings if self._is_brought(commit, note)]
            texts += [self.clone.texts(commit).get(note) for commit in brings]
            if brings or self._popped_into(note):
                texts += self._by_sides(note, [self.look.head, *brings])
        texts += self._popped_into(note)
        texts += self.popping.get(note, [])
        texts += self._popped_back(note)
        texts += self._applied(note, self.now.get(note))
        # In a stopped merge the file may have the other side's text, made in its history.
        sides = (self.look.head,
                 *(self.look.brings[:1] if "MERGE_HEAD" in self.look.opens else ()))
        return texts, next((side for side in sides if put_there is not None
                            and put_there == self.clone.texts(side).get(note)), None)

    def _popped_back(self, note: str, until: Line | None = None) -> list[str | None]:
        """What the stash entries that went away have of `note`, for the file's text or for
        the commit of the line `until`: those git can have joined to what stood there. When in
        the look an entry went, git doesn't tell."""
        if self._is_added(note, until):     # popped and stashed again: it isn't in the file
            return []
        return self._joined_by_pop(note, *(
            (until.old, until.new) if until else (self.look.head, self.look.head)), until)

    def _is_brought(self, commit: str, note: str) -> bool:
        """Whether what `commit`, an open merge's or an open rebase's step's, has of `note` is
        joined to HEAD's. A step brings what its commit changed. What the commit has from those
        before it is there only if a step has brought it: not when that one was skipped, or is
        yet to be replayed. While HEAD is elsewhere it brings nothing."""
        if self._is_elsewhere():
            return "MERGE_HEAD" in self.look.opens and commit == self.look.brings[0]
        if "MERGE_HEAD" in self.look.opens or not self.rebase:
            return True
        if any(self.clone.changes(other, note) and self.clone.is_ancestor(other, commit)
               for other in self.look.to_replay):
            return False
        if self.clone.changes(commit, note):
            return True
        return self.head.get(note) != self.clone.texts(self.rebase["tips"][0]).get(note)

    def _joined_by_pop(self, note: str, stood_on: str | None, made: str | None,
                       until: Line | None = None) -> list[str | None]:
        """The texts that the entries which went away brought to `note` as it was in
        `stood_on`, on the line of `made`: each entry's own, and those it was made from."""
        texts = []
        for entry in self.popped:
            if self._has_stashed(entry, note, stood_on, made) and (
                    not self._is_taken_off(entry, note, made, until)):
                texts += [self.clone.stash_text(entry, note),
                          *self.was.stash_from.get(entry, {}).get(note, ())]
        return texts

    def _is_taken_off(self, entry: str, note: str, made: str | None,
                      until: Line | None) -> bool:
        """Whether a commit of this look off the line of `made` took what an entry that went
        away had of `note`. That is the commit with the entry's very text; where none has it,
        any before the line `until` that git can have joined it to."""
        text = self.clone.stash_text(entry, note)
        lines = [line for line in self.look.lines if line.made_commit and not line.stays
                 and self.clone.texts(line.new).get(note) != self.clone.texts(line.old).get(note)]
        if same := [line for line in lines
                    if text and self.clone.texts(line.new).get(note) == text]:
            return not any(self.clone.is_on_line(line.new, made) for line in same)
        if until in lines:
            lines = lines[:lines.index(until)]
        return any(self._has_stashed(entry, note, line.old, line.new)
                   and not self.clone.is_on_line(line.new, made) for line in lines)

    def _has_stashed(self, entry: str, note: str, stood_on: str | None,
                     made: str | None) -> bool:
        """Whether `note` has in it what a stash entry has of it, once git joined that to the
        text of `stood_on`: the entry was made on that text, or on the line of `made`. On
        another branch git takes only the entry's change."""
        _, before, commit = self.clone.stashed(entry)
        return (before.get(note) == self.clone.texts(stood_on).get(note)
                or self.clone.is_on_line(commit, made))

    def _is_begun_over(self, note: str) -> bool:
        """Whether a merge or a pick that changes `note` has stopped since the last look. git
        refuses to begin one over an open edit of such a note, so an edit that stood in the
        file was gone before, and the text there now wasn't made from it."""
        if self.command is None or note in self.was.hidden or not self._has_begun():
            return False
        head, clone = self.look.head, self.clone
        if "MERGE_HEAD" in self.look.opens and self.look.brings:
            text = clone.texts(self.look.brings[0]).get(note)
            return text != self.head.get(note) and text not in clone.history(head, note)
        picked = clone.commit("CHERRY_PICK_HEAD") if "CHERRY_PICK_HEAD" in self.look.opens else None
        # A pick of a text HEAD has already changes nothing.
        return clone.changes(picked, note) and (
            clone.texts(picked).get(note) != self.head.get(note))

    def _has_begun(self) -> bool:
        """Whether the open command began since the last look, or in a row of picks the pick
        that stands open. An open rebase's steps are `_is_untaken`'s."""
        was = self.was.command
        if was is None:
            return True
        return not self.look.in_rebase and "brings" in was and (
            was["brings"] != self.command["brings"])

    def _find_clashing(self) -> str | None:
        """The stash entry whose pop stands in a clash: the newest that has the texts git was
        merging where the clash stands, one dropped since the last look too."""
        merging = self.look.merging if self.command is None else {}
        for entry in (*reversed(self.look.stash), *reversed(self.popped)) if merging else ():
            texts = self.clone.texts(entry)
            if all(texts.get(note) == text for note, text in merging.items()):
                return entry
        return None

    def _read_popping(self) -> dict[str, list[str]]:
        """Where a stash's pop has clashed, the text the entry has of each note it holds, and
        what that was made from: git merged the others into their files as well. The entry
        counts for a note only as one that went away does. Where no entry has the texts of the
        clash any more, what an earlier look found holds while the clash stands, and what a
        command brought that was quit in its clash."""
        merging = self.look.merging if self.command is None else {}
        if entry := self._find_clashing():
            held = {note: self.clone.stash_text(entry, note) for note in self.now
                    if self.clone.stash_holds(entry, note)}
            had = self.stash_from.get(entry) or self.was.stash_from.get(entry, {})
            return {note: [text, *had.get(note, ())]
                    for note, text in (held | merging).items()
                    if text and self._has_stashed(entry, note, self.look.head, self.look.head)}
        if self.was.command is not None and self.stash_stood:   # a command quit in its clash
            return {note: [text] for note, text in merging.items() if text}
        return {note: list(texts) for note, texts in self.was.popping.items()
                if merging and merging.get(note, texts[0]) == texts[0]}

    def _popped_into(self, note: str, until: Line | None = None) -> list[str]:
        """The text a stash pop clashed with, for one that settles the clash: only commits
        came since, up to the line `until`."""
        for line in self.look.lines:
            if line is until:
                break
            if not line.made_commit:
                return []
        return list(self.was.popping.get(note, ()))

    def _by_sides(self, note: str, commits: Iterable[str | None]) -> list[str]:
        """For a text made of several lines: for each line whose own text of the note home
        hasn't, the text of home's that stands in that line's history."""
        texts = []
        for commit in commits:
            text = self.clone.texts(commit).get(note)
            if commit and text and not self.home.holder(note, text):
                past = self.clone.history(commit, note)
                texts += [held for copy in self.home.family(note)
                          if (held := self.home.texts[copy]) in past][:1]
        return texts

    def _had_before(self, note: str) -> tuple[list[str | None], str | None]:
        """The texts a note had before it was deleted, the newest first, and the last commit
        that has it."""
        given, commit = [], None
        for line in self.steps:
            text = self.clone.texts(line.new).get(note)
            if text is not None:
                commit = line.new
                if text != self.clone.texts(line.old).get(note):
                    given.append(text)
        last = self._last(note)
        if commit is None and self.clone.texts(self.was.head).get(note) == last:
            commit = self.was.head
        return [*reversed(given), last], commit

    # -- the commits

    def _read_commits(self, tips: list[str | None], old_tip: str | None) -> list[_Brought]:
        """What each commit that no look has read gave the notes, parents first."""
        tips = [tip for tip in tips if tip]
        if not tips:
            return []
        by_line = {line.new: line for line in self.look.lines if line.kind == "commit"}
        fresh = self.clone.new_commits(tips, self.was.base)
        # The session's own that it has pushed already count too.
        fresh = [tip for tip in tips if tip in by_line and tip not in fresh] + fresh
        # A commit that a rebase's later step joined with its own is read as that one alone,
        # and one that was amended before the one in its place, whose text has its own in it.
        # An earlier look may have seen that line, while the rebase stood open.
        lines = [read_line(line) for line in self.clone.log_lines() or ()]
        joined = {line.old: line.new for line in lines if self.clone.is_joined(line)}
        amended = {line.new: line.old for line in lines if line.amends}
        # One whose amend was joined is in the joined one as well.
        for new, old in reversed(amended.items()):
            if new in joined:
                joined.setdefault(old, new)
        # What a joined one was made from, the one that joined it was too.
        went_on_to = _follow(self.went_on_to, joined)
        within = {_follow(commit, joined): stood
                  for commit, stood in reversed(self.within.items())} | self.within
        passed_on: dict[str | None, list[Line]] = {}
        for commit in joined:
            if commit in by_line:
                passed_on.setdefault(_follow(commit, joined), []).append(by_line[commit])
        for new, old in amended.items():
            if old in fresh and new in fresh and fresh.index(old) > fresh.index(new):
                fresh.remove(old)
                fresh.insert(fresh.index(new), old)
        out = []
        for commit in fresh:
            if commit in self.commits_read:
                continue
            self.commits_read[commit] = None
            if commit in joined:
                continue
            parents = self.clone.parents(commit)
            texts = self.clone.texts(commit)
            sides = [self.clone.texts(parent) for parent in parents]
            self.touched |= {note for side in sides for note in side if note not in texts}
            for note, text in texts.items():
                before = [side.get(note) for side in sides]
                if text in before:
                    continue
                self.touched.add(note)
                was = [self.clone.texts(amended[commit]).get(note)] if commit in amended else []
                brought = _Brought(note, text, before + was, is_held=self.home.holder(note, text)
                                   is not None)
                if not self._is_known(note, text):
                    self._note_seen(note, text)
                    self.fresh.add((note, text))
                if (note, text) in self.fresh:      # a new one put back is new as well
                    brought.is_new = True
                    line, made_from, stood = by_line.get(commit), list(before), set(before)
                    if line:                    # made from the file, as the session had it
                        made_from = [*self._taken_from(note, line),
                                     *(before if len(parents) > 1 else ()),
                                     self.clone.texts(within.get(commit)).get(note)]
                        stood = {self._put_there(note, line)}
                    for joined_line in passed_on.get(commit, ()):
                        if self.clone.changes(joined_line.new, note):
                            made_from += self._taken_from(note, joined_line)
                    if commit == went_on_to and not self._is_untaken(note):
                        made_from.append(self._last(note))
                    if len(parents) > 1 or old_tip or self._popped_into(note, line):
                        made_from += self._by_sides(note, [*parents, old_tip])
                    if old_tip:
                        # From both: a text the rebase had stopped at may stand beside.
                        made_from.append(self.clone.texts(old_tip).get(note))
                    brought.made_from = [made_from]
                    brought.made_on = next(
                        (parent for parent, had in zip(parents, before, strict=True)
                         if had is not None and had in stood), None)
                out.append(brought)
        return out

    def _read_aborted(self) -> list[_Brought]:
        """What the commits of an aborted rebase gave the notes and a branch still has. It goes
        beside what stood before the rebase, whether a look has seen it or not, and whatever
        another branch has put over it."""
        out, read = [], 0
        for count, commit in enumerate(self.in_aborted, 1):
            sides = [self.clone.texts(parent) for parent in self.clone.parents(commit)]
            for note, text in self.clone.texts(commit).items():
                before = [side.get(note) for side in sides]
                if text in before or not self._keeping(note, text):
                    continue
                read = count
                self.touched.add(note)
                self._put(note, text, [], None)
                if not self._is_known(note, text):
                    self._note_seen(note, text)
                out.append(_Brought(note, text, before, is_held=True))
        # Those before the last one a branch has are on its line.
        self.commits_read.update(dict.fromkeys(self.in_aborted[:read]))
        return out

    def _taken_from(self, note: str, line: Line) -> list[str | None]:
        """The texts of `note` that the commit of a `commit` line was made from, as it took the
        note from the file."""
        return [self._last(note) if self._went_on(line) else None, self._put_there(note, line),
                *self._popped_into(note, line), *self._popped_back(note, line),
                *self._applied(note, self.clone.texts(line.new).get(note))]

    def _send_commits(self, brought: list[_Brought]) -> None:
        """Send home the last of the new texts made from one another; it was made from what
        each of them was made from, and on the commit they were made on."""
        for position, one in enumerate(brought):
            if not one.is_new or self._was_sent(one.note, one.text):
                continue
            after = [other for other in brought[position + 1:]
                     if other.note == one.note and one.text in other.before]
            if any(other.is_new or other.is_held for other in after):
                continue
            if after:       # an older text was put back over it: it goes beside
                self._put(one.note, one.text, [], None)
                continue
            made_from, made_on = list(one.made_from), one.made_on
            todo, done, parents = list(one.before), set(), set(one.before)
            while todo:
                text = todo.pop()
                for other in brought[:position]:
                    if other.note == one.note and other.is_new and other.text == text and (
                            text not in done):
                        done.add(text)
                        made_from += other.made_from
                        made_on = made_on or other.made_on
                        todo += other.before
                        parents.update(other.before)
            left_out = {self.home.holder(one.note, text)
                        for text in self._edits(one.note, parents, brought[position + 1:])
                        if text != one.text}
            if left_out.intersection(self._sources(one.note, made_from, made_on)):
                if self.is_quiet:       # a step on the way to the file's text
                    state = self.now.get(one.note)
                    if state in parents and self.home.holder(one.note, state):
                        # Or taken back by the file alone: new to a later look then.
                        self._forget(one.note, {one.text, *done})
                    continue
                made_from, made_on = [], None
            self._put(one.note, one.text, made_from, made_on)
        for position, one in enumerate(brought):
            texts = [other.text for other in brought[:position]
                     if other.note == one.note and other.is_new]
            if one.text in texts:       # what it was put back over is new to a later look
                self._forget(one.note, {*texts[texts.index(one.text):]} - {one.text})
            elif one.is_held and not one.is_new:
                self._forget_withdrawn(one, brought[:position])

    def _forget(self, note: str, texts: Iterable[str]) -> None:
        """Take texts that never were at home for new when git brings them again."""
        for text in texts:
            if text in self.seen[note] and self.home.holder(note, text) is None:
                self.seen[note].remove(text)

    def _forget_withdrawn(self, back: _Brought, earlier: list[_Brought]) -> None:
        """`back` put a text home has over newer ones of this look. They were never at home, so
        they are new to a later look: git may bring them again."""
        todo = list(back.before)
        while todo:
            text = todo.pop()
            made = [other for other in earlier
                    if other.note == back.note and other.is_new and other.text == text]
            if (made and text in self.seen[back.note]
                    and self.home.holder(back.note, text) is None):
                self.seen[back.note].remove(text)
                todo += [before for other in made for before in other.before]

    def _edits(self, note: str, parents: set[str | None], later: list[_Brought]) -> list[str]:
        """The edits of `note` that a commit of this look may have left out: the one open in
        its file, those the stash entries added in this look hold, and what home had before
        this look, if no parent of the commit has it but the file, HEAD or a later commit of
        this look does."""
        state = self.now.get(note) if note not in self.look.waits else None
        # Where a rebase has stopped, an earlier text than the commit's is a step's: git begins
        # none over an open edit.
        is_open = state != self.head.get(note) and not (
            self.look.in_rebase and state in parents)
        stashed = [self.clone.texts(entry).get(note) for entry in self.added
                   if self.clone.stash_holds(entry, note)]
        here = {state, self.head.get(note), *stashed,
                *(other.text for other in later if other.note == note and not other.is_new)}
        had = [self.home_before[path] for path in self.home.family(note)
               if path in self.home_before]
        return [text for text in (
            state if is_open else None, *stashed,
            *(text for text in had if text in here and text not in parents)) if text]

    def _was_sent(self, note: str, text: str) -> bool:
        """Whether home had HEAD's text of `note` already and has the file's in its place: by
        a pass that ended before it was remembered, or one whose memory was lost."""
        state = self.now.get(note)
        return (text == self.head.get(note) and state not in (None, text)
                and self.home.holder(note, state) is not None
                and (self.was.is_recovered or not self._is_known(note, state)))

    # -- the files

    def _judge_file(self, note: str) -> None:
        state, was = self.now.get(note), self.before.get(note)
        if self._take_back(note, state, was):
            return
        if state == was and note not in self.touched:
            return
        if self.was.command is None and not self.is_commands:
            self.command["differs"][note] = state
        texts, made_on = self._had_before(note) if state is None else self._made_from(note)
        if state is not None and not self._is_known(note, state):
            if (state == self.head.get(note) and note not in self.touched
                    and self.clone.last_change(self.look.head, note) in self.was.commits_read):
                # The text of a commit read before and not sent then: git put it there, over
                # whatever the file had. An open rebase's commits aren't read yet.
                texts, made_on = [], self.look.head
            elif state == self.clone.texts(self.was.head).get(note) != self._last(note):
                # HEAD had this text before the open edit was made, so it has nothing of it.
                texts, made_on = [state], None
            self._put(note, state, [texts], made_on)
            self._note_seen(note, state)
            self.unborn.add(note)
        elif self.home.holder(note, state):
            pass
        else:
            count = len(self.home.texts)
            if self._has_proof(note, state):
                self._put(note, state, [texts], made_on, by_proof=True)
                if state is not None or len(self.home.texts) < count:
                    return
            if state is not None or note in self.home.texts:
                # No proof, or home has nothing of what the file held before it was deleted.
                self.refused[note] = state

    def _take_back(self, note: str, state: str | None, was: str | None) -> bool:
        """Take back at home what git took back in the clone. Returns whether the note needs
        no further judging."""
        texts = self.home.texts
        if self._is_aborted(note, state):
            if state != was:
                self._undo(note)
                # A commit's text that home never had goes home as any new one.
                return state is None or self._is_known(note, state)
            self._put_kept(note)
        up = self.given_up.get(note)
        back = self.given_back.get(note)
        if (up and self.is_quiet and state != was and state in up["texts"]
                and texts.get(up["copy"]) == up["put"]):
            # The same text again, whoever put it there: it and those after it aren't kept.
            self._keep_for_command(note)
            self._place(note, up["copy"], state)
            del self.given_up[note]
            if place := up["texts"].index(state):
                self.given_up[note] = {"copy": up["copy"], "texts": up["texts"][:place],
                                       "put": state, "before": up["before"][:place]}
        elif up and state not in (None, was) and was == up["put"] == texts.get(up["copy"]) and (
                state in up["texts"] or state == self.head.get(note)) and (
                not self.stash_stood or any(line.loose for line in self.look.lines)) and (
                not self._stands_elsewhere(note, was, up["before"][-1])):
            self._keep_for_command(note)
            text = state if state in up["texts"] else up["texts"][0]
            self._place(note, up["copy"], text)
            del self.given_up[note]
            # An entry that holds the hand's change can bring it back.
            entries = [entry for entry in self.added if self.clone.stash_holds(entry, note)
                       and self.clone.stash_text(entry, note) == up["put"]]
            if entries:
                self.given_back[note] = {"entries": entries, "text": text, "given_up": up}
        elif back and state != was and state == back["given_up"]["put"] and (
                texts.get(back["given_up"]["copy"]) == back["text"]
                and any(entry in self.was.stash
                        and self.clone.stashed(entry)[1].get(note) == was
                        for entry in back["entries"])
                and self.look.has_log and self._only_commits()
                and not self._is_from_head(note, state)
                and not (state == self.head.get(note) and any(
                    self.clone.stash_holds(entry, note) for entry in self.added))):
            # The stash brings the hand's change back, which git does as it is only over the
            # text the entry was made on. HEAD's own state may be a reset's or a new entry's.
            self.given_up[note], copy = back["given_up"], back["given_up"]["copy"]
            del self.given_back[note], texts[copy]
            if state is not None:
                texts[copy] = state
            return True
        return False

    def _stands_elsewhere(self, note: str, put: str | None, read_before: int) -> bool:
        """Whether a branch HEAD isn't on has the hand's change, or the old tip of one that an
        open rebase moves: then a reset or a stash didn't take it back. It has the change when it
        has the note as the hand put it, and either HEAD was on it, at that commit, at the last
        look or it has that by a commit read since home gave its text up. One read before is
        another change, and the watcher's own are never read."""
        was_on = self.was.branch
        for line in self.look.lines:
            if line.kind == "renamed" and line.said.startswith(f"Branch: renamed {was_on} to "):
                was_on = line.said.rpartition(" to ")[2].strip()
        tips = [(tip, branch == was_on) for branch, tip in self.clone.branches().items()
                if branch != self._branch()]
        if self.look.moved_from:
            tips.append((self.look.moved_from, True))
        since = {*list(self.commits_read)[read_before:]}
        return any(self.clone.texts(tip).get(note) == put and (
            is_left and tip == self.was.head or self.clone.last_change(tip, note) in since)
            for tip, is_left in tips)

    def _keeping(self, note: str, text: str) -> list[str]:
        """The tips of the branches HEAD isn't on that have `text`."""
        return [tip for branch, tip in self.clone.branches().items()
                if branch != self._branch() and self.clone.texts(tip).get(note) == text]

    # -- a command git stands open in

    def _open_command(self) -> dict | None:
        """The command git stands open in, with what stood before it."""
        look, was = self.look, self.was
        if not look.in_command:
            return None
        # The abort of a merge or a pick leaves these files alone, a rebase's only those of
        # notes git doesn't have.
        apart = sorted(note for note in look.apart
                       if not look.in_rebase or note not in self.head)
        now = {"apart": apart,
               "brings": [self.clone.commit(name) for name in ("MERGE_HEAD", "CHERRY_PICK_HEAD")]}
        if was.command is None:
            return {"head": look.stood_on or look.head, "last": was.head,
                    "differs": dict(was.differs), "had": {}, "brought": {}, "elsewhere": {},
                    "read": self.read_before, **now}
        brought, elsewhere = ({note: list(texts) for note, texts in was.command[key].items()}
                              for key in ("brought", "elsewhere"))
        return {**was.command, "had": dict(was.command["had"]), "brought": brought,
                "elsewhere": elsewhere, **now}

    def _is_aborted(self, note: str, state: str | None) -> bool:
        """Whether a command that changed `note` at home was aborted just now, and its file is
        as it was before it."""
        command = self.was.command
        return (command is not None and self.command is None and note in command["had"]
                and self._only_aborted() and state == self._stood_before(note)
                and not self._is_left(note, state))

    def _is_left(self, note: str, state: str | None) -> bool:
        """Whether the abort left `note`'s file alone, so that the change in it was undone
        by what came after: by a reset, unless the file has a text from before that isn't
        HEAD's. That one only the hand can have put back."""
        return note in self.was.command["apart"] and (
            state != self._stood_before(note) or state == self.head.get(note))

    def _only_aborted(self) -> bool:
        """Whether this look shows nothing after the end of a command that was aborted."""
        return (self.stash_stood and self.look.head == self.was.command["head"]
                and not any(line.made_commit or line.kind == "move" or line.step == "finish"
                            for line in self.look.lines))

    def _stood_before(self, note: str) -> str | None:
        """The state of `note` before the command that stood open at the last look."""
        command = self.command_was
        return (command["differs"][note] if note in command["differs"]
                else self.clone.texts(command["last"]).get(note))

    def _undo_aborted(self) -> None:
        """Where a command was aborted and more was done in the same look, first give home and
        the last look's states back what stood before it, so that the rest is judged as if a
        look had come between. Where another command stands open by now, only a rebase's own
        line tells the abort."""
        command = self.was.command
        if command is None:
            return
        lines = [line for line in self.look.lines if line.kind != "renamed"]
        # A rebase's own line tells its abort whatever that rebase did before in this look.
        ends = next((position for position, line in enumerate(lines)
                     if line.step in ("start", "finish", "abort")), None)
        if ends is None or lines[ends].step != "abort" or lines[ends].new != command["head"]:
            ends = next((position for position, line in enumerate(lines)
                         if line.made_commit or line.kind == "move" or line.step == "finish"
                         or line.new == command["head"] and (line.loose or line.step == "abort")),
                        None)
        if ends is None or not (lines[ends].loose or lines[ends].step == "abort"):
            return
        is_rebases = lines[ends].step == "abort"
        if self.command and not is_rebases:
            return
        since = lines[ends + 1:]
        if self.command:        # the steps of the command that stands open now keep nothing
            begun = self.look.stood_on or self.look.head
            since = since[:max((count for count, line in enumerate(since, 1)
                                if line.new == begun), default=0)]
        for note in self.now.keys() | self.before.keys():
            state, was, stood = self.now.get(note), self.before.get(note), self._stood_before(note)
            had = command["had"].get(note)
            if was == stood and had:
                self._put_kept(note)
            # A plain reset leaves the command's text in the file, a rebase's abort never does.
            if (state == was and not is_rebases or was == stood or self._is_left(note, state)
                    or state == stood and self.command is None and self._only_aborted()):
                continue
            brought = {self.home.texts[path] for path in self.home.family(note)
                       } - {*had["texts"].values()} if had else set()
            kept = {self.clone.texts(line.new).get(note) for line in since} | {
                self.clone.stash_text(entry, note) for entry in self.added
                if self.clone.stash_holds(entry, note)}
            if brought & kept:      # committed after all, or stashed away
                continue
            if had:
                self._undo(note)
            if stood is None or self._is_known(note, stood):
                self.before[note] = stood
        self.home_before = dict(self.home.texts)
        if self.command:
            self._begin_anew(command["head"])

    def _begin_anew(self, head: str) -> None:
        """Judge the command that stands open as one begun since a look right after the abort
        that put HEAD back on `head`."""
        stood = self.clone.texts(head)
        differs = {note: self.before.get(note) for note in self.before.keys() | stood.keys()
                   if self.before.get(note) != stood.get(note)}
        self.was = replace(self.was, command=None)
        self.command = {**self._open_command(), "last": head, "differs": differs}
        # A note that waits in the new command's clash stands as the abort left it.
        self.now.update({note: self.before.get(note) for note in self.look.waits})
        self.refused = self._still_refused()

    def _undo(self, note: str) -> None:
        """Give home back what it had of `note` before the command that was aborted, and leave
        beside it what a branch keeps."""
        had, given, kept = self.was.command["had"][note], self._given(note), self._kept(note)
        for path in self.home.family(note):
            del self.home.texts[path]
        for text in given:      # home lacks it again, so it is new again
            if text not in kept and text in self.seen.get(note, ()):
                self.seen[note].remove(text)
        for path, text in had["texts"].items():
            self._place(note, path, text)
        self.given_up.pop(note, None)
        if had["given_up"]:
            self.given_up[note] = had["given_up"]
        for text in kept:
            self._put(note, text, [], None)

    def _given(self, note: str) -> list[str]:
        """The texts of `note` that the command which stood open gave home."""
        command = self.was.command
        texts = [*command["brought"].get(note, ()),
                 *(self.home.texts[path] for path in self.home.family(note))]
        had = command["had"][note]["texts"].values()
        return [text for text in dict.fromkeys(texts) if text not in had]

    def _kept(self, note: str) -> list[str]:
        """Those of them that a branch keeps, or that were written while HEAD was elsewhere."""
        elsewhere = self.was.command["elsewhere"].get(note, ())
        return [text for text in self._given(note)
                if text in elsewhere or self._keeping(note, text)]

    def _put_kept(self, note: str) -> None:
        """After an abort, bring home what a branch keeps where the note's file didn't go back
        in this look: nothing is taken away there."""
        for text in self._kept(note):
            self._put(note, text, [], None)

    def _keep_for_command(self, note: str) -> None:
        """Before the open command first changes a note at home, keep what home has of it."""
        if self.command and self.is_commands and note not in self.command["had"]:
            self.command["had"][note] = {
                "texts": {path: self.home.texts[path] for path in self.home.family(note)},
                "given_up": self.given_up.get(note)}

    # -- home's copies

    def _sources(self, note: str, made_from: list[list[str | None]],
                 made_on: str | None) -> list[str]:
        """The copies a text was made from: those that hold a text of the first group home
        has one of, else one whose text stands in the history of the commit it was made on."""
        for texts in made_from:
            copies = [copy for text in texts if (copy := self.home.holder(note, text))]
            if copies:
                return copies
        if made_on is None:
            return []
        past = self.clone.history(made_on, note)
        return [copy for copy in self.home.family(note) if self.home.texts[copy] in past][:1]

    def _place(self, note: str, path: str, text: str) -> None:
        """Give a copy a text; where its path can't stand, a new copy of `note` gets it."""
        if path not in self.home.texts and self.home.clash(path) is not None:
            path = self.home.free_path(note)
        if path != note and path not in self.home.base:
            self.made.add(path)
        self.home.texts[path] = text

    def _put(self, note: str, text: str | None, made_from: list[list[str | None]],
             made_on: str | None, *, by_proof: bool = False) -> None:
        """Bring a state home: a text onto the copy it was made from or beside, and an absent
        file as the deletion of the copy that holds what it had."""
        texts = self.home.texts
        self._keep_for_command(note)
        copies = self._sources(note, made_from, made_on)
        if text is None:
            if copies:
                self._give_up(note, copies[0], None)
                del texts[copies[0]]
            elif note not in texts and note in self.home.saved and note not in self.given_up:
                # A pass that ended before it was remembered took it away already.
                self.given_up[note] = {"copy": note, "texts": [self.home.saved[note]],
                                       "put": None, "before": [self.read_before]}
            return
        if self.command and self._is_elsewhere():
            self.command["elsewhere"].setdefault(note, []).append(text)
        if self.home.holder(note, text):
            return
        if copies:
            copy = note if note in copies else copies[0]
        else:
            copy = self.home.free_path(note)
            if copy != note:
                self.made.add(copy)
        if by_proof:
            self._give_up(note, copy, text)
        else:
            self.given_up.pop(note, None)
        texts[copy] = text
        for other in {*copies} - {copy}:        # it was made from these as well
            if other in self.made:
                texts.pop(other, None)

    def _give_up(self, note: str, copy: str, put: str | None) -> None:
        """Keep the text a copy loses to the hand's older text or deletion, after those it
        lost right before."""
        had, up = self.home.texts.get(copy), self.given_up.pop(note, None)
        goes_on = up is not None and up["copy"] == copy and up["put"] == had
        texts, before = (up["texts"], up["before"]) if goes_on else ([], [])
        if had is not None:
            texts, before = [*texts, had], [*before, self.read_before]
        if texts:
            self.given_up[note] = {"copy": copy, "put": put, "texts": texts, "before": before}


@dataclass
class _Brought:
    """A text a commit gave a note, with those its parents have, and for one nobody had seen
    the texts it was made from, in groups, and the commit it was made on."""

    note: str
    text: str
    before: list[str | None]
    #: Home has it already.
    is_held: bool
    is_new: bool = False
    made_from: list[list[str | None]] = field(default_factory=list)
    made_on: str | None = None


__all__ = ["BRANCH_PREFIX", "INDEX_STILL_S", "LEFT_LOCK_S", "NOTES_DIR", "Clone", "Home",
           "Line", "Look", "Memory", "NotCounted", "OtherClone", "base_commit",
           "check_same_clone", "copied_from", "judge", "read_line", "read_look", "store_files"]
