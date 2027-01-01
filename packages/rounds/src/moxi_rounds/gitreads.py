"""Reads of a repo's git, as the build states ask them.

`Git(root)` runs plain git in the repo at `root` and answers one question per method:
the top of the work tree `root` is in, which branch is checked out at the root, whether
its work tree holds anything not committed, whether a name is one git takes for a branch,
which commit a branch or a commit's short id is, which of some commits git still has, a
commit's tree, parents and commit date, the oldest commit of a branch's own line past a
base, whether one commit is an ancestor of another,
the merge bases of two, the one commit of several that has the others as ancestors, the
merge that brought a commit onto a branch's first-parent line, the commits of a range,
whether a range holds a commit that is not a merge, the paths two commits differ in
with the lines added and removed in each,
and how many files a commit tracks. It writes nothing.

`remote` runs every git call of rounds that reaches a remote, and gives its answer
whatever it was; `told`, `printed` and `entered` put that answer as its callers tell it.
`make_commit` runs a merge or a commit.

`Git.snapshot()` reads every branch head of the repo once, and gives a `Git` that answers
`branch` from that read and every other question as `Git` does. Branch heads move, so a
snapshot is kept only for one read of many builds (`Snapshots`, one per repo).

git runs with the caller's environment less every `GIT_` variable, so a variable meant
for another repo or another git never steers what is read here. `git_env` gives that
environment, less `PASSED_ENV` too, and every command rounds runs gets its environment
from it: a list of passing checks a caller's shell holds reaches none of them.

Every call goes through `moxi.git.run`, with that environment and with `asks=True`: in a
repo that leaves objects out until they are needed, a read may fetch one, and a filter
may fetch what a checkout writes, so git or ssh may have a question. On Linux and macOS
git runs in a session of its own, with no terminal, so a question reaches the person only
through a window or a helper: an askpass program, an ssh agent, a credential helper. On
Windows git keeps the console and may ask there.

A commit id given to a method comes from a log, where anyone may have typed it, so only a
full hex id is passed to git as a commit; anything else is a commit git does not have.
A range is followed by `--`, so git reads it as commits and never looks for a file of
its name, a look that fails on Windows when the folder and the range pass the path limit.
A git that fails, or gives no answer in `GIT_TIMEOUT_S` seconds, raises `GitError`.
"""

from __future__ import annotations

import errno
import os
import re
import stat
import threading
import time
from collections.abc import Iterable, Mapping, Sequence
from contextvars import ContextVar
from dataclasses import replace
from pathlib import Path

from moxi import git as core_git

from . import kept_rows
from .errors import RoundsError

#: How long one git read gets to answer.
GIT_TIMEOUT_S = 60.0
#: The doctor's deadline, set only in the workers reading sweep candidates.
sweep_deadline: ContextVar[float | None] = ContextVar("sweep_deadline", default=None)


class SweepDeadline(Exception):
    """The doctor stopped waiting for its dry run."""

#: The variable that hands a check the passing checks rounds recorded for its build.
#: Only rounds sets it, on the commands of the call that made the list, so `git_env`
#: drops any value the caller held.
PASSED_ENV = "MOXI_ROUNDS_PASSED"

# A full commit id: SHA-1, or SHA-256 in a repo that uses it.
_ID = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")


class GitError(RoundsError):
    """git could not answer: `argv` is what ran, and the reason says how it failed."""

    def __init__(self, argv: list[str], said: str):
        self.argv = argv
        super().__init__(f"`{' '.join(argv)}` {said}",
                         "check that the repo is there and git can read it")


def git_env() -> dict[str, str]:
    """The environment git, and every command rounds runs, runs in: this process's, less
    every `GIT_` variable and `PASSED_ENV`."""
    return {name: value for name, value in os.environ.items()
            if not name.startswith("GIT_") and name != PASSED_ENV}


def failure(answer: core_git.Answer) -> str:
    """How the call behind `answer` failed, for a sentence that starts with the command:
    "gave no answer in 60 seconds", "could not run: no git is on PATH", "exited 128" and
    the start of git's words."""
    if answer.state == core_git.TIMED_OUT:
        return f"gave no answer in {answer.timeout_s:g} seconds"
    if answer.state == core_git.NOT_RUN:
        missing = isinstance(answer.error, FileNotFoundError)
        return f"could not run: {'no git is on PATH' if missing else answer.error}"
    said = " ".join(answer.err.decode("utf-8", "replace").split())[:200]
    return f"exited {answer.code}" + (f": {said}" if said else "")


def remote(root: str | os.PathLike, *args: str, timeout_s: float,
           extra_env: Mapping[str, str] | None = None) -> core_git.Answer:
    """What came of git run with `args` in the repo at `root`, for a command that reaches
    a remote: in `git_env` with `extra_env` set over it, for at most `timeout_s` seconds,
    any question git or ssh has left to be asked."""
    return core_git.run(root, *args, timeout_s=timeout_s, env=git_env(),
                        extra_env=extra_env, asks=True)


def entered(place: str | os.PathLike, answer: core_git.Answer) -> core_git.Answer:
    """`answer`, or a `NOT_RUN` one with the system's error where git exited 128 and the
    folder `place` it was to run in can't be entered: for a caller that tells a folder that
    is gone from a git that refused. Entering a folder and listing it are two rights, and
    git needs the first alone."""
    if answer.code != 128:
        return answer
    try:
        if not stat.S_ISDIR(os.stat(place).st_mode):
            raise NotADirectoryError(errno.ENOTDIR, os.strerror(errno.ENOTDIR))
        os.stat(os.path.join(place, os.curdir))
    except OSError as exc:
        exc.filename = os.fspath(place)
        return replace(answer, state=core_git.NOT_RUN, code=None, error=exc)
    return answer


def printed(answer: core_git.Answer) -> str:
    """What git printed, its output and then its errors, each stripped, with each line end
    a line feed and bytes that are not UTF-8 replaced."""
    parts = (part.decode("utf-8", "replace").replace("\r\n", "\n").replace("\r", "\n").strip()
             for part in (answer.out, answer.err))
    return "\n".join(part for part in parts if part)


def told(answer: core_git.Answer, verb: str) -> str:
    """What the git command `verb` printed (`printed`), or why it gave no answer."""
    if answer.state == core_git.TIMED_OUT:
        return f"git {verb} gave no answer in {answer.timeout_s:g} seconds"
    if answer.state == core_git.NOT_RUN:
        return f"git could not run: {answer.error}"
    return printed(answer)


def make_commit(root: str | os.PathLike, what: str, *args: str,
                timeout_s: float) -> tuple[int, str]:
    """Run the git command `args`, one that makes a commit, in the repo or worktree at
    `root`: git's own exit code and what it printed (`printed`). One that ran past
    `timeout_s` gives 124 and says so of `what`, as in "the merge". Raises `GitError` when
    git can't run."""
    answer = Git(root).answer(*args, timeout_s=timeout_s)
    if answer.state == core_git.TIMED_OUT:
        return 124, f"{what} gave no answer in {timeout_s:g} seconds"
    if answer.state == core_git.NOT_RUN:
        raise GitError(["git", "-C", str(root), *args], f"could not run: {answer.error}")
    return answer.code, printed(answer)


def is_id(value: object) -> bool:
    """Whether `value` is written as a full commit id."""
    return isinstance(value, str) and _ID.fullmatch(value) is not None


#: Answers only the commit graph decides: a commit's tree, parents, date and file
#: count, and what ranges and ancestries hold. Commits are immutable and addressed by their
#: content, so an answer, once read, always holds, in any repo that holds the commit.
#: It is kept until a branch leaves a commit it names (`_let_go_of_left`), since a long
#: process would else keep every head a branch ever had. Branch positions are not kept:
#: they move. Nor is an answer about a commit the repo lacks: a fetch or an unbundle can
#: bring it. The queue's passes re-read the same graph many times over, and on Windows
#: each read is a git process the suite's bound pays for.
_MEMO: dict = {}
_MEMO_CAP = 100_000
#: Every repo's branch heads as its last snapshot read them, by the repo's root.
_HEADS: dict[str, frozenset[str]] = {}
_heads_lock = threading.Lock()


def _memo(key, make):
    try:
        return _MEMO[key]
    except KeyError:
        value = make()
        if len(_MEMO) >= _MEMO_CAP:
            _MEMO.clear()
        _MEMO[key] = value
        return value


def _let_go_of_left(root: str, heads: Iterable[str]) -> None:
    """Let go of every kept answer that names a commit which was a branch's head at the
    last snapshot of the repo at `root` and is none in `heads`, its heads now. Most
    answers name a target branch's head, and once it moves they are asked of the new one.
    A commit stops being a head once per move, so an answer about it that is still
    wanted is read once more and then kept."""
    now = frozenset(heads)
    with _heads_lock:
        left = _HEADS.get(root, frozenset()) - now
        _HEADS[root] = now
    if not left:
        return
    for key in list(_MEMO):
        if key[0] == root and _names(key[2:], left):
            _MEMO.pop(key, None)


def _names(asked: Iterable, commits: frozenset[str]) -> bool:
    """Whether what a kept answer was `asked` about holds one of `commits`."""
    return any(_names(one, commits) if isinstance(one, tuple) else one in commits
               for one in asked)


class Git:
    """The git of the repo at `root`."""

    def __init__(self, root: str | os.PathLike):
        self.root = Path(root)

    def _run(self, *args: str, ok: tuple[int, ...] = (0,),
             stdin_data: str | None = None,
             timeout_s: float | None = None) -> tuple[int, str]:
        """git's exit code and what it printed, each line end a line feed. Raises
        `UnicodeDecodeError` when that is not UTF-8, so no name is read as another."""
        answer = self._done(args, ok, stdin_data, timeout_s)
        text = answer.out.decode("utf-8")
        return answer.code, text.replace("\r\n", "\n").replace("\r", "\n")

    def _bytes(self, *args: str, ok: tuple[int, ...] = (0,)) -> bytes:
        """What git printed, as the bytes it wrote: for output that names paths or holds
        a commit's own text, which may hold any bytes."""
        return self._done(args, ok).out

    def _done(self, args: Sequence[str], ok: tuple[int, ...],
              stdin_data: str | bytes | None = None,
              timeout_s: float | None = None) -> core_git.Answer:
        """The answer of git run with `args`, fed `stdin_data`. Raises `GitError` when it
        can't run, gives no answer in time or exits other than `ok`."""
        answer = self.answer(*args, timeout_s=timeout_s, stdin_data=stdin_data)
        if answer.code not in ok:
            raise GitError(["git", "-C", str(self.root), *args], failure(answer))
        return answer

    def answer(self, *args: str, timeout_s: float | None = None,
               stdin_data: str | bytes | None = None) -> core_git.Answer:
        """What came of git run with `args` at the root, whatever it was: for a caller
        that tells the failures apart in words of its own. `timeout_s` is `GIT_TIMEOUT_S`
        when None. Inside `kept_rows.recording()` the answer is recorded
        (`kept_rows.GIT`)."""
        limit_s = GIT_TIMEOUT_S if timeout_s is None else timeout_s
        deadline = sweep_deadline.get()
        if deadline is None:
            found = core_git.run(self.root, *args, env=git_env(), stdin_data=stdin_data,
                                 timeout_s=limit_s, asks=True)
        else:
            left_s = deadline - time.monotonic()
            if left_s <= 0:
                raise SweepDeadline
            found = core_git.run(self.root, *args, env=git_env(), stdin_data=stdin_data,
                                 timeout_s=min(limit_s, left_s), grace_s=0, asks=True)
            if found.state == core_git.TIMED_OUT and left_s <= limit_s:
                raise SweepDeadline
        if kept_rows.current() is not None:
            kept_rows.record(kept_rows.GIT, (str(self.root), tuple(args), stdin_data),
                             (found.code, found.out))
        return found

    def _lines(self, *args: str, ok: tuple[int, ...] = (0,)) -> list[str]:
        return self._run(*args, ok=ok)[1].split()

    def branch(self, name: str) -> str | None:
        """The commit the local branch `name` points at, or None when there is no such
        branch."""
        return self._commit(f"refs/heads/{name}")

    def heads(self) -> dict[str, str]:
        """Every local branch, by name, with the commit it points at, in one git read."""
        # A head is what `branch` gives for it: the commit it points at, or the commit
        # an annotated tag it points at names; one that leads to no commit is left out.
        out = self._run("for-each-ref", "--format=%(refname)%00%(objecttype)%00"
                        "%(objectname)%00%(*objecttype)%00%(*objectname)", "refs/heads")[1]
        found = {}
        for line in out.split("\n"):
            parts = line.split("\0")
            if len(parts) != 5 or not parts[0].startswith("refs/heads/"):
                continue
            ref, kind, name, peeled_kind, peeled = parts
            if kind == "commit":
                found[ref[len("refs/heads/"):]] = name
            elif kind == "tag" and peeled_kind == "commit":
                found[ref[len("refs/heads/"):]] = peeled
        return found

    def snapshot(self) -> Git:
        """This repo's git with every branch head read now, once: its `branch` answers
        from that read until the snapshot is dropped, so a branch moved after it is not
        seen. Every other read runs git as this one does. The kept answers about a
        commit that a branch left since the last snapshot go."""
        heads = self.heads()
        _let_go_of_left(str(self.root), heads.values())
        return _Snapshot(self.root, heads)

    def top(self) -> Path | None:
        """The top folder of the work tree the root is in, or None when the root is in
        no work tree (or is not a folder git can enter)."""
        code, out = self._run("rev-parse", "--show-toplevel", ok=(0, 128))
        return Path(out.strip()) if code == 0 and out.strip() else None

    def checked_out(self) -> str | None:
        """The branch checked out at the root, or None when its head is detached."""
        code, out = self._run("symbolic-ref", "--quiet", "HEAD", ok=(0, 1))
        ref = out.strip()
        if code != 0 or not ref.startswith("refs/heads/"):
            return None
        return ref[len("refs/heads/"):]

    def has_changes(self) -> bool:
        """Whether the work tree at the root holds anything not committed: a change to a
        tracked file, staged or not, or a file git neither tracks nor ignores. git takes
        no optional lock for it, so the read leaves the repo's index as it was."""
        _, out = self._run("--no-optional-locks", "status", "--porcelain",
                           "--untracked-files=all")
        return bool(out.strip())

    def has_commit(self) -> bool:
        """Whether the repo holds a commit that any of its refs reaches: False for a
        repo just made, before its first commit."""
        _, out = self._run("rev-list", "--max-count=1", "--all")
        return bool(out.strip())

    def is_branch_name(self, name: str) -> bool:
        """Whether git takes `name` as the name of a branch."""
        if not name or name.startswith("-"):
            return False
        code, _out = self._run("check-ref-format", "--branch", name, ok=(0, 1, 128))
        return code == 0

    def _commit(self, ref: str) -> str | None:
        code, out = self._run("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}",
                              ok=(0, 1))
        return out.strip() if code == 0 and out.strip() else None

    def commit_of(self, prefix: str) -> str | None:
        """The whole id of the one commit whose id starts with the hex `prefix`, or None
        when git holds none, or more than one, by it."""
        if not re.fullmatch(r"[0-9a-fA-F]{4,64}", prefix or ""):
            return None
        return self._commit(prefix.lower())

    def present(self, commits: Iterable[str]) -> tuple[str, ...]:
        """The commits of `commits` that git has, in the order given, each once."""
        wanted = list(dict.fromkeys(one for one in commits if is_id(one)))
        if not wanted:
            return ()
        # Only "git has it" is kept: a commit git lacks now can arrive with a fetch or
        # an unbundle, so an absent one is asked again every time.
        root = str(self.root)
        have = {one for one in wanted if (root, "held", one) in _MEMO}
        asked = [one for one in wanted if one not in have]
        if asked:
            found = self._present(asked)
            for one in found:
                _memo((root, "held", one), lambda: True)
            have |= found
        return tuple(one for one in wanted if one in have)

    def _present(self, wanted: list[str]) -> set[str]:
        _, out = self._run("cat-file", "--batch-check",
                           stdin_data="".join(f"{one}^{{commit}}\n" for one in wanted))
        have = set()
        for line in out.splitlines():
            parts = line.split()
            if len(parts) == 3 and parts[1] == "commit":
                have.add(parts[0])
        return have

    def tree(self, commit: str) -> str:
        """The tree of `commit`."""
        return _memo((str(self.root), "tree", commit),
                     lambda: self._run("rev-parse", "--verify",
                                       f"{commit}^{{tree}}")[1].strip())

    def committed_at(self, commit: str) -> int:
        """When `commit` was committed: its committer date, in seconds since the epoch."""
        # The raw commit object, not git show: a user's config can make git show print a
        # signature check before the date, and nothing decorates `cat-file`.
        return _memo((str(self.root), "committed_at", commit),
                     lambda: self._committed_at(commit))

    def _committed_at(self, commit: str) -> int:
        argv = ["git", "-C", str(self.root), "cat-file", "commit", commit]
        # As bytes: the names and the message may be in any encoding, the date is ASCII.
        out = self._bytes("cat-file", "commit", commit)
        for line in out.split(b"\n"):
            if not line:
                break
            if line.startswith(b"committer "):
                stamp = line.rsplit(b" ", 2)[-2:]
                if len(stamp) == 2 and stamp[0].isdigit():
                    return int(stamp[0])
                break
        raise GitError(argv, "gave a commit with no committer date git could read")

    def oldest_past(self, base: str, head: str) -> str | None:
        """The oldest commit on the first-parent line from `head` that `base` does not
        reach: the first commit made on a branch cut at `base`. None when there is none,
        or when `base` or `head` is a commit git does not have."""
        if set(self.present([base, head])) != {base, head}:
            return None
        return _memo((str(self.root), "oldest_past", base, head),
                     lambda: self._oldest_past(base, head))

    def _oldest_past(self, base: str, head: str) -> str | None:
        found = self._lines("rev-list", "--first-parent", f"{base}..{head}", "--")
        return found[-1] if found else None

    def parents(self, commit: str) -> tuple[str, ...]:
        """The parents of `commit`, the first first."""
        return _memo((str(self.root), "parents", commit),
                     lambda: tuple(self._lines("rev-list", "--parents", "-n", "1",
                                               commit)[1:]))

    def is_ancestor(self, commit: str, of: str) -> bool:
        """Whether `commit` is `of` or an ancestor of it."""
        return _memo((str(self.root), "is_ancestor", commit, of),
                     lambda: self._run("merge-base", "--is-ancestor", commit, of,
                                       ok=(0, 1))[0] == 0)

    def merge_bases(self, one: str, other: str) -> tuple[str, ...]:
        """Every merge base of two commits: none for unrelated histories, more than one
        for a criss-cross."""
        return _memo((str(self.root), "merge_bases", one, other),
                     lambda: tuple(self._lines("merge-base", "--all", one, other,
                                               ok=(0, 1))))

    def newest(self, commits: Iterable[str]) -> str | None:
        """The one commit of `commits` that has all the others as ancestors, or None
        when no one has: they lie on lines that parted. `commits` are commits git has."""
        wanted = list(dict.fromkeys(commits))
        if len(wanted) == 1:
            return wanted[0]
        return _memo((str(self.root), "newest", tuple(wanted)),
                     lambda: self._newest(wanted))

    def _newest(self, wanted: list[str]) -> str | None:
        tips = self._lines("merge-base", "--independent", *wanted) if wanted else []
        return tips[0] if len(tips) == 1 else None

    def bringing_merge(self, commit: str, head: str) -> str | None:
        """The merge that brought `commit` onto the first-parent line from `head`: the
        oldest commit of that line that has `commit` as an ancestor. None when `commit`
        is on that line itself. `commit` is `head` or an ancestor of it."""
        # `--first-parent` with `--ancestry-path` drops a merge whose path to the commit
        # leaves the first-parent line before its last step, so the line and the
        # commit's descendants are read apart and met here.
        return _memo((str(self.root), "bringing_merge", commit, head),
                     lambda: self._bringing_merge(commit, head))

    def _bringing_merge(self, commit: str, head: str) -> str | None:
        descendants = set(self._lines("rev-list", "--ancestry-path", f"{commit}..{head}",
                                      "--"))
        oldest = None
        for one in self._lines("rev-list", "--first-parent", f"{commit}..{head}", "--"):
            if one not in descendants:
                break
            oldest = one
        if oldest is None:
            return None
        return None if self.parents(oldest)[:1] == (commit,) else oldest

    def between(self, start: str, end: str, *, first_parent: bool = False,
                nor: Iterable[str] = ()) -> list[str]:
        """The commits reachable from `end` and not from `start`, newest first; with
        `first_parent`, only those on the first-parent line from `end`; with `nor`, not
        from any of those commits either."""
        key = (str(self.root), "between", start, end, bool(first_parent), tuple(nor))
        return list(_memo(key, lambda: tuple(self._lines(
            "rev-list", *(["--first-parent"] if first_parent else []),
            f"{start}..{end}", *(f"^{one}" for one in nor), "--"))))

    def changed_paths(self, start: str, end: str) -> frozenset[str]:
        """The paths whose content differs between the trees of two commits. A renamed
        file is a change to both its names, and a path is read whatever bytes it holds: a
        name that is UTF-8 as it is, and in one that is not each byte that is not UTF-8
        written as `\\xNN`, so every name can be printed and stored as UTF-8. Such a name
        does not name its file to git or the disk."""
        # diff-tree is plumbing: no diff setting of the user's renames or hides a path.
        return _memo((str(self.root), "changed_paths", start, end),
                     lambda: self._changed_paths(start, end))

    def _changed_paths(self, start: str, end: str) -> frozenset[str]:
        out = self._bytes("diff-tree", "-r", "--name-only", "--no-renames", "-z", start,
                          end)
        return frozenset(one.decode("utf-8", errors="backslashreplace")
                         for one in out.split(b"\0") if one)

    def numstat(self, start: str, end: str) -> dict[str, tuple[int, int] | None]:
        """Each path `changed_paths` gives for the two commits, with the lines added and
        removed in it, or None for a binary file, whose lines git does not count. A path
        is read as `changed_paths` reads it."""
        return _memo((str(self.root), "numstat", start, end),
                     lambda: self._numstat(start, end))

    def _numstat(self, start: str, end: str) -> dict[str, tuple[int, int] | None]:
        out = self._bytes("diff-tree", "-r", "--numstat", "--no-renames", "-z", start,
                          end)
        found: dict[str, tuple[int, int] | None] = {}
        for one in out.split(b"\0"):
            added, _, rest = one.partition(b"\t")
            removed, _, path = rest.partition(b"\t")
            if not path:
                continue
            name = path.decode("utf-8", errors="backslashreplace")
            found[name] = (None if added == b"-" or removed == b"-"
                           else (int(added), int(removed)))
        return found

    def holds_at(self, commit: str, path: str, *, timeout_s: float | None = None) -> bool:
        """Whether `commit` holds a file, a folder or a submodule at `path`
        (`/`-separated, from the repo's top, and never read as a pattern). Raises
        `GitError` when git can't read the commit or its folders."""
        if {".", ".."} & set(path.split("/")):
            return False  # no entry of a commit has such a name
        # `ls-tree` reads the commit's folders and no file's content, which a partial
        # clone may lack. Any output is a yes: with no pattern in play it lists only what
        # is at the path, and git on macOS may spell an accent in it another way.
        return bool(self._done(("--literal-pathspecs", "ls-tree", "--full-tree", "-z",
                                commit, "--", path), (0,), timeout_s=timeout_s).out)

    def file_count(self, commit: str) -> int:
        """How many files `commit` tracks: every entry of its tree and the trees under
        it, a submodule one entry. Each name is read whole, whatever bytes it holds: a
        space, a line break and a byte that isn't ASCII are each part of one name. Raises
        `GitError` for a commit the repo lacks and for anything not a full commit id."""
        return _memo((str(self.root), "file_count", commit),
                     lambda: self._file_count(commit))

    def _file_count(self, commit: str) -> int:
        if not is_id(commit):
            raise GitError(["git", "-C", str(self.root), "ls-tree", commit],
                           "was not run: it was given no full commit id")
        # `-z` ends each name with a NUL, so no byte of a name can split it in two.
        out = self._bytes("ls-tree", "-r", "-z", "--name-only", commit)
        return sum(1 for one in out.split(b"\0") if one)

    def text_at(self, commit: str, path: str) -> str | None:
        """The text of the file `path` (`/`-separated, from the repo's top) at `commit`,
        or None when the commit holds no file there; every line ends in a line feed,
        whatever ends it in the file. Raises `UnicodeDecodeError` when the file is not
        UTF-8 text."""
        out = self._done(("cat-file", "--batch"), (0,), f"{commit}:{path}\n").out
        head, _newline, body = out.partition(b"\n")
        parts = head.split()
        if len(parts) != 3 or parts[1] != b"blob":
            return None
        text = body.removesuffix(b"\n").decode("utf-8")
        return text.replace("\r\n", "\n").replace("\r", "\n")

    def is_file_at(self, commit: str, path: str) -> bool:
        """Whether `commit` holds a file (not a folder) at `path`, read as `text_at`
        reads it."""
        out = self._run("cat-file", "--batch-check", stdin_data=f"{commit}:{path}\n")[1]
        parts = out.split()
        return len(parts) == 3 and parts[1] == "blob"

    def holds_non_merge(self, start: str, end: str) -> bool:
        """Whether a commit that is not a merge is reachable from `end` and not from
        `start`."""
        return _memo((str(self.root), "holds_non_merge", start, end),
                     lambda: bool(self._lines("rev-list", "--no-merges", "-n", "1",
                                              f"{start}..{end}", "--")))


class _Snapshot(Git):
    """The git of the repo at `root`, whose branch heads are `heads` as read once."""

    def __init__(self, root: str | os.PathLike, heads: dict[str, str]):
        super().__init__(root)
        self._heads = heads

    def branch(self, name: str) -> str | None:
        return self._heads.get(name)

    def heads(self) -> dict[str, str]:
        return dict(self._heads)


class Snapshots:
    """One `Git.snapshot()` per repo, read the first time a repo is asked for and kept
    for the life of this object: what one render of a round reads every branch head
    through. A snapshot git could not read is asked again next time."""

    def __init__(self):
        self._made: dict[Path, Git] = {}

    def git(self, root: str | os.PathLike) -> Git:
        """The snapshot of the repo at `root`. Raises `GitError` when git can't read its
        branches."""
        key = Path(root)
        if key not in self._made:
            self._made[key] = Git(key).snapshot()
        return self._made[key]


__all__ = ["GIT_TIMEOUT_S", "PASSED_ENV", "GitError", "Git", "Snapshots", "entered",
           "failure", "git_env", "is_id", "make_commit", "printed", "remote", "told"]
